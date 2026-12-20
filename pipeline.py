"""Create and inspect a dependency-aware game production plan."""
import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import factory

TASKS = (
    ('scope', 'Продюсер', 'Уточнить цель, аудиторию и критерии игры', ()),
    ('design', 'Геймдизайнер', 'Описать механику и управление', ('scope',)),
    ('monetization', 'Специалист по монетизации', 'Подготовить гипотезу монетизации', ('scope',)),
    ('prototype', 'Разработчик Unity', 'Создать игровой прототип', ('design',)),
    ('quality', 'Тестировщик', 'Проверить игру и сборку', ('prototype',)),
    ('playtest', 'Аналитик', 'Провести проверку с игроками и изучить данные', ('quality',)),
    ('decision', 'Продюсер', 'Принять решение по результатам проверки', ('quality', 'monetization', 'playtest')),
    ('release', 'Владелец', 'Принять решение о публикации', ('decision',)),
)


def create(project):
    factory.read_state(project)
    path = project / 'pipeline.json'
    if path.exists():
        raise ValueError('План уже существует; существующие данные сохранены')
    data = {'version': 1, 'tasks': [dict(id=i, role=r, title=t, depends_on=list(d), evidence=None) for i, r, t, d in TASKS]}
    write(path, data)
    return data


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.pipeline-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        os.replace(temp, path)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def load(project):
    factory.read_state(project)
    path = project / 'pipeline.json'
    try: data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError as e: raise ValueError('План ещё не создан') from e
    except (OSError, json.JSONDecodeError) as e: raise ValueError(f'Не удалось прочитать план: {e}') from e
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('tasks'), list):
        raise ValueError('Некорректный план')
    tasks = data['tasks']
    if len(tasks) != len(TASKS) or any(not isinstance(t, dict) for t in tasks): raise ValueError('Некорректный список задач')
    for actual, (tid, role, title, deps) in zip(tasks, TASKS):
        if (actual.get('id'), actual.get('role'), actual.get('title'), actual.get('depends_on')) != (tid, role, title, list(deps)):
            raise ValueError('Структура плана повреждена')
        if actual.get('evidence') is not None and (not isinstance(actual['evidence'], str) or not actual['evidence'].strip()):
            raise ValueError('Некорректное свидетельство')
    return data


def describe(data):
    done = {task['id'] for task in data['tasks'] if task['evidence']}
    result = []
    for task in data['tasks']:
        waiting = [dep for dep in task['depends_on'] if dep not in done]
        status = 'completed' if task['evidence'] else 'waiting' if waiting else 'ready'
        result.append({**task, 'status': status, 'waiting_for': waiting})
    return result


def complete(project, task_id, evidence):
    data = load(project)
    if not isinstance(evidence, str) or not evidence.strip(): raise ValueError('Укажите результат выполнения')
    task = next((t for t in describe(data) if t['id'] == task_id), None)
    if not task: raise ValueError('Задача не найдена')
    if task['status'] == 'completed': raise ValueError('Задача уже завершена')
    if task['waiting_for']: raise ValueError('Сначала завершите зависимости: ' + ', '.join(task['waiting_for']))
    if task_id == 'release': raise ValueError('Решение о публикации принимает владелец отдельно')
    target = next(t for t in data['tasks'] if t['id'] == task_id)
    target.update(evidence=evidence.strip(), completed_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    write(project / 'pipeline.json', data)
    return describe(data)


def main():
    p = argparse.ArgumentParser(description='План разработки игры')
    commands = p.add_subparsers(dest='command', required=True)
    for name in ('create', 'status', 'complete'):
        sub = commands.add_parser(name); sub.add_argument('project', type=Path)
        if name == 'complete': sub.add_argument('task'); sub.add_argument('--evidence', required=True)
    args = p.parse_args()
    try:
        data = create(args.project) if args.command == 'create' else load(args.project)
        tasks = complete(args.project, args.task, args.evidence) if args.command == 'complete' else describe(data)
        print(json.dumps(tasks, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as e: p.exit(2, f'Ошибка: {e}\n')


if __name__ == '__main__': main()
