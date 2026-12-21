"""Read local development-build events from one USB device."""
import json
import re
import subprocess
import sqlite3
from contextlib import closing
from datetime import datetime

import unity_android
import factory

NAMES = {'round_start','round_finish','round_replay','reward_offered','reward_accepted','reward_granted',
         'ad_impression','ad_paid_test'}


def summarize(raw):
    if len(raw) > 1_000_000:
        raise ValueError('Файл событий превышает 1 МБ')
    try:
        lines = raw.decode('utf-8-sig').splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError('Файл событий имеет неверную кодировку') from exc
    sessions = {}
    for line in lines:
        try:
            event = json.loads(line)
            if set(event) != {'session','sequence','time','name'} or not re.fullmatch(r'[0-9a-f]{32}',event['session']):
                raise ValueError()
            if event['name'] not in NAMES or type(event['sequence']) is not int or event['sequence'] < 1:
                raise ValueError()
            datetime.fromisoformat(event['time'].replace('Z','+00:00'))
            bucket = sessions.setdefault(event['session'],{})
            previous = bucket.get(event['sequence'])
            if previous is not None and previous != event:
                raise ValueError()
            bucket[event['sequence']] = event
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ValueError('Неверная запись событий; отчёт не создан') from exc
    totals = dict.fromkeys(NAMES,0)
    for bucket in sessions.values():
        for name in {event['name'] for event in bucket.values()}:
            totals[name] += 1
    return {'sessions':len(sessions),'events':totals,'records':sum(map(len,sessions.values())),
            'revenue':None,'kind':'development'}


def collect(card):
    if not unity_android.DEVICE_LOCK.acquire(blocking=False):
        raise ValueError('Другая проверка на устройстве уже выполняется')
    try:
        row = unity_android.latest(card)
        if not row or row['status'] != 'completed' or row['device_status'] != 'completed':
            raise ValueError('Сначала установите тестовый APK и проверьте запуск')
        package = row['package']
        if not re.fullmatch(r'com\.gamefactory\.test\.p[0-9a-f]{16}',package):
            raise ValueError('Неверный идентификатор тестовой сборки')
        adb = unity_android.adb_for(card)
        flags = getattr(subprocess,'CREATE_NO_WINDOW',0)
        try:
            result = subprocess.run([adb,'devices'],capture_output=True,text=True,timeout=15,check=True,creationflags=flags)
            devices = [line.split()[0] for line in result.stdout.splitlines()[1:]
                       if len(line.split()) == 2 and line.split()[1] == 'device']
            if len(devices) != 1:
                raise ValueError('Подключите и авторизуйте ровно одно Android-устройство')
            path = '/sdcard/Android/data/'+package+'/files/factory-events.jsonl'
            response = subprocess.run([adb,'-s',devices[0],'exec-out','run-as',package,
                                       'head','-c','1000001',path],
                                      capture_output=True,timeout=30,check=True,creationflags=flags)
        except (OSError,subprocess.SubprocessError) as exc:
            raise ValueError('Не удалось прочитать события тестовой сборки через ADB') from exc
        result = summarize(response.stdout)
        result['build'] = row['id']
        with closing(connection(card)) as db, db:
            db.execute('INSERT INTO snapshots(data) VALUES(?)',(json.dumps(result),))
        return result
    finally:
        unity_android.DEVICE_LOCK.release()


def connection(card):
    factory.read_state(card)
    db = sqlite3.connect(card/'cohorts.sqlite', timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
    return db


def latest(card):
    with closing(connection(card)) as db:
        row = db.execute('SELECT data FROM snapshots ORDER BY id DESC LIMIT 1').fetchone()
    return json.loads(row[0]) if row else None
