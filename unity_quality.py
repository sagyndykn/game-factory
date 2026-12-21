"""Run existing Unity Test Framework suites for a queued prototype."""
import os
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from contextlib import nullcontext
from pathlib import Path

import pipeline
import unity_worker


def start(card, previous):
    task = next(t for t in pipeline.describe(pipeline.load(card)) if t['id'] == 'quality')
    prototype = next(t for t in pipeline.describe(pipeline.load(card)) if t['id'] == 'prototype')
    if task['status'] not in ('ready', 'failed') or task.get('attempt', 0) != previous:
        raise ValueError('Задача недоступна или состояние изменилось')
    attempt_id = prototype.get('attempt')
    if not isinstance(attempt_id, int) or attempt_id < 1:
        raise ValueError('Для теста нужна сборка из очереди разработчика')
    directory = card / 'unity-attempts' / str(attempt_id)
    if directory.resolve() != card.resolve() / 'unity-attempts' / str(attempt_id):
        raise ValueError('Недопустимый путь проекта')
    version_file = directory / 'ProjectSettings' / 'ProjectVersion.txt'
    if not version_file.is_file() or not (directory / 'Assets' / 'GameFactory' / unity_worker.SCRIPT).is_file():
        raise ValueError('Файлы прототипа не найдены')
    lines = version_file.read_text(encoding='utf-8-sig').splitlines()
    if not lines or not lines[0].startswith('m_EditorVersion: '):
        raise ValueError('Не найдена версия редактора Unity')
    version = lines[0].partition(': ')[2]
    executable = unity_worker.editor(version)
    target = card / 'quality.md'
    original = target.read_bytes() if target.exists() else None
    attempt = pipeline.claim(card, 'quality', previous)['attempt']

    def run():
        try:
            report = []
            for mode in ('EditMode', 'PlayMode'):
                output = card / 'unity-attempts' / str(attempt_id) / ('tests-' + mode + '-' + str(attempt) + '.xml')
                log = output.with_suffix('.log')
                command = [str(executable), '-batchmode', '-nographics',
                           '-projectPath', str(directory.resolve()), '-runTests',
                           '-testPlatform', mode, '-testResults', str(output.resolve()),
                           '-logFile', str(log.resolve())]
                with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
                    try:
                        guard = nullcontext()
                        if os.name == 'nt':
                            from writer_windows import lifetime
                            guard = lifetime(proc)
                        with guard:
                            deadline = time.monotonic() + 600
                            while proc.poll() is None:
                                tasks = pipeline.describe(pipeline.load(card))
                                current = next(t for t in tasks if t['id'] == 'quality')
                                if current['status'] != 'running' or current['attempt'] != attempt:
                                    raise ValueError('Проверка остановлена')
                                if time.monotonic() > deadline:
                                    raise ValueError('Превышено время проверки')
                                time.sleep(.5)
                    finally:
                        if proc.poll() is None:
                            proc.kill()
                    if proc.returncode:
                        detail = ''
                        if output.is_file() and output.stat().st_size <= 1000000:
                            try:
                                tree = ET.parse(output)
                                detail = '; '.join((node.text or '') for node in tree.findall('.//failure/message')[:3])[:1000]
                            except (ET.ParseError, OSError):
                                pass
                        raise ValueError(f'{mode}: Unity вернул {proc.returncode}; {detail}; отчёт {output}; журнал {log}')
                if not output.is_file():
                    raise ValueError(f'{mode}: Unity не создал отчёт; журнал {log}')
                root = ET.parse(output).getroot()
                if root.tag != 'test-run':
                    raise ValueError(f'{mode}: неизвестный формат отчёта')
                total = int(root.attrib.get('total', 0))
                failed = int(root.attrib.get('failed', 0))
                passed = int(root.attrib.get('passed', 0))
                if root.attrib.get('result') != 'Passed' or failed or total < 1 or passed != total:
                    raise ValueError(f'{mode}: прошло {passed} из {total}, ошибки {failed}; отчёт {output}')
                report.append(f'- {mode}: прошло {passed} из {total}; отчёт {output.resolve()}')
            doc = '# Проверки\n\n' + '\n'.join(report) + '\n- Устройство и APK: не проверены.\n'
            pipeline.finish(card, 'quality', attempt, 'Тесты Unity прошли',
                            generated=doc, original=original)
        except Exception as exc:
            try:
                pipeline.finish(card, 'quality', attempt, str(exc), failure=True)
            except ValueError:
                pass

    threading.Thread(target=run, daemon=True).start()
    return {'attempt': attempt}
