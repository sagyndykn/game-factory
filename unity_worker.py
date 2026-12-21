"""Create and compile a disposable Unity copy for a queued prototype."""
import os
import json
import re
import shutil
import subprocess
from pathlib import Path

import unity_project

SCRIPT = 'FactoryGame.cs'


def editor(version):
    base = Path(os.environ.get('UNITY_HUB_EDITORS', r'C:\Program Files\Unity\Hub\Editor'))
    binary = base / version / 'Editor' / ('Unity.exe' if os.name == 'nt' else 'Unity')
    if not binary.is_file():
        raise ValueError('Не найден редактор Unity версии ' + version)
    return binary


def prepare(card):
    info = unity_project.inspect(card)
    editor(info['version'])
    return info


def build(card, attempt, source, info, active):
    if not source.strip() or len(source.encode('utf-8')) > 30000:
        raise ValueError('Некорректный игровой файл')
    if 'RuntimeInitializeOnLoadMethod' not in source:
        raise ValueError('Игровой файл должен запускаться при старте сцены')
    if re.search(r'\bUnityEditor\b', source):
        raise ValueError('Игровой файл не должен содержать код редактора')
    root = Path(info['path'])
    destination = card / 'unity-attempts' / str(attempt)
    if destination.exists():
        raise ValueError('Папка попытки уже существует')
    destination.mkdir(parents=True)
    for name in ('Assets','Packages','ProjectSettings'):
        src = root / name
        for item in src.rglob('*'):
            if item.is_symlink() or getattr(item.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400:
                raise ValueError('Unity-проект содержит ссылку: ' + str(item))
        shutil.copytree(src,destination/name)
    if info.get('admob_test'):
        manifest = destination/'Packages'/'manifest.json'
        settings = json.loads(manifest.read_text(encoding='utf-8-sig'))
        if (destination/'Assets'/'GoogleMobileAds').exists():
            raise ValueError('В исходном проекте уже есть ресурсы рекламного SDK; используйте чистый проект')
        deps = settings.setdefault('dependencies', {})
        if 'com.google.ads.mobile' in deps and deps['com.google.ads.mobile'] != '11.7.0':
            raise ValueError('Найдена другая версия рекламного SDK')
        deps['com.google.ads.mobile'] = '11.7.0'
        registries = settings.setdefault('scopedRegistries', [])
        if any('com.google' in r.get('scopes', []) and r.get('url') != 'https://package.openupm.com' for r in registries):
            raise ValueError('Обнаружен другой реестр com.google')
        if not any(r.get('url') == 'https://package.openupm.com' and 'com.google' in r.get('scopes', []) for r in registries):
            registries.append({'name':'OpenUPM', 'url':'https://package.openupm.com', 'scopes':['com.google']})
        manifest.write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding='utf8')
    target = destination / 'Assets' / 'GameFactory'
    if target.exists():
        raise ValueError('В проекте уже есть Assets/GameFactory')
    target.mkdir()
    (target / SCRIPT).write_text(source,encoding='utf8')
    shutil.copyfile(Path(__file__).resolve().parent/'factory'/'unity'/'FactoryTelemetry.cs',
                    target/'FactoryTelemetry.cs')
    if info.get('admob_test'):
        shutil.copyfile(Path(__file__).resolve().parent/'factory'/'unity'/'FactoryRewardedAds.cs',
                        target/'FactoryRewardedAds.cs')
    log = destination / 'unity-compile.log'
    args = [str(editor(info['version'])), '-batchmode', '-nographics', '-quit',
            '-projectPath', str(destination.resolve()), '-logFile', str(log.resolve())]
    flags = getattr(subprocess,'CREATE_NO_WINDOW',0)
    with subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=flags) as proc:
        try:
            from contextlib import nullcontext
            guard = nullcontext()
            if os.name == 'nt':
                from writer_windows import lifetime
                guard = lifetime(proc)
            with guard:
                import time
                deadline = time.monotonic()+600
                while proc.poll() is None:
                    if not active() or time.monotonic()>deadline:
                        raise ValueError('Проверка прервана или превысила 10 минут')
                    time.sleep(.5)
        finally:
            if proc.poll() is None:
                proc.kill()
        if proc.returncode:
            raise ValueError('Unity вернул код %s. Журнал: %s' % (proc.returncode,log))
    if not log.is_file():
        raise ValueError('Unity не создал журнал компиляции')
    text = log.read_text(encoding='utf-8',errors='replace')
    if re.search(r'error CS\d+|Scripts have compiler errors|Compilation failed',text,re.I):
        raise ValueError('Unity обнаружил ошибки компиляции. Журнал: '+str(log))
    if not (destination / 'Library' / 'ScriptAssemblies' / 'Assembly-CSharp.dll').is_file():
        raise ValueError('Unity не создал сборку скриптов. Журнал: '+str(log))
    return destination, log
