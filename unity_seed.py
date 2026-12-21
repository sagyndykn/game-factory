"""Create a clean local Unity starting project without invoking a model."""
import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
from contextlib import closing, nullcontext
from pathlib import Path

import factory
import unity_project
import unity_worker

ROOT = Path(__file__).resolve().parent


def editors():
    root = Path(os.environ.get('UNITY_HUB_EDITORS', r'C:\Program Files\Unity\Hub\Editor'))
    result = []
    if root.is_dir():
        for path in root.iterdir():
            if path.is_dir() and re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+[a-z][0-9]+', path.name):
                try:
                    unity_worker.editor(path.name)
                    result.append(path.name)
                except ValueError:
                    pass
    return sorted(result, reverse=True)


def connect(card):
    db = sqlite3.connect(card/'seed.sqlite', timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS seeds(id TEXT PRIMARY KEY, status TEXT, message TEXT, version TEXT)')
    return db


def latest(card):
    factory.read_state(card)
    with closing(connect(card)) as db:
        row = db.execute('SELECT * FROM seeds ORDER BY rowid DESC LIMIT 1').fetchone()
    return dict(row) if row else None


def recover(card):
    if not (card/'seed.sqlite').is_file():
        return
    with closing(connect(card)) as db, db:
        db.execute("UPDATE seeds SET status='failed', message='Панель остановилась во время создания. Можно начать новую попытку.' WHERE status='running'")


def start(card, version, ads):
    factory.read_state(card)
    if type(ads) is not bool or version not in editors():
        raise ValueError('Выберите установленную версию Unity и режим рекламы')
    executable = unity_worker.editor(version)
    if (card/'unity-project.json').exists():
        raise ValueError('Unity-проект уже подключён')
    seed_id = secrets.token_hex(8)
    with closing(connect(card)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM seeds WHERE status='running'").fetchone():
            raise ValueError('Создание проекта уже выполняется')
        if (card/'unity-project.json').exists():
            raise ValueError('Unity-проект уже подключён')
        db.execute("INSERT INTO seeds VALUES(?,'running',NULL,?)", (seed_id, version))

    def run():
        directory = card/'unity-seeds'/seed_id
        try:
            seeds = card/'unity-seeds'
            if seeds.exists() and (seeds.is_symlink() or seeds.resolve() != card.resolve()/'unity-seeds'):
                raise ValueError('Недопустимый каталог проектов')
            directory.mkdir(parents=True, exist_ok=False)
            for part in ('Assets/Editor','Packages','ProjectSettings'):
                (directory/part).mkdir(parents=True, exist_ok=True)
            (directory/'Packages'/'manifest.json').write_text(
                json.dumps({'dependencies':{'com.unity.modules.imageconversion':'1.0.0'}}), encoding='utf8')
            (directory/'ProjectSettings'/'ProjectVersion.txt').write_text('m_EditorVersion: '+version+'\n', encoding='utf8')
            (directory/'Assets'/'Editor'/'FactorySeed.cs').write_bytes((ROOT/'factory'/'unity'/'FactorySeedEditor.cs').read_bytes())
            log = directory/'seed.log'
            args = [str(executable),'-batchmode','-nographics','-quit','-projectPath',str(directory.resolve()),
                    '-executeMethod','FactorySeed.Create','-logFile',str(log.resolve())]
            with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                try:
                    guard = nullcontext()
                    if os.name == 'nt':
                        from writer_windows import lifetime
                        guard = lifetime(proc)
                    with guard:
                        code = proc.wait(timeout=900)
                    if code:
                        raise ValueError('Unity вернул код '+str(code))
                finally:
                    if proc.poll() is None:
                        proc.kill()
            if not (directory/'Assets/Scenes/Main.unity').is_file() or not (directory/'Assets/Resources/FactorySquare.png').is_file():
                raise ValueError('Unity не создал сцену или ресурс')
            unity_project.configure(card, str(directory.resolve()), ads)
            status, message = 'completed', 'Созданы проект, стартовая сцена и базовый ресурс'
        except Exception as exc:
            status, message = 'failed', str(exc)[:700]+'; журнал: '+str((directory/'seed.log').resolve())
        with closing(connect(card)) as db, db:
            db.execute('UPDATE seeds SET status=?,message=? WHERE id=?',(status,message,seed_id))

    threading.Thread(target=run,daemon=True).start()
    return {'id':seed_id}
