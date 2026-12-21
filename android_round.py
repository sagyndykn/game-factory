"""Replay a configured Android interaction sequence and verify game events."""
import json
import re
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from pathlib import Path

import unity_android


def scenario(card, build=None):
    path = card/'round-test.json'
    if path.is_file():
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    else:
        if not build or not re.fullmatch(r'[0-9a-f]{16}', build['id']):
            raise ValueError('Создайте round-test.json со сценарием нажатий')
        source = card/'android-builds'/build['id']/'project'/'Assets'/'GameFactory'/'FactoryGame.cs'
        if not source.is_file():
            raise ValueError('Сценарий нажатий отсутствует')
        first = source.read_text(encoding='utf-8-sig').splitlines()
        if not first or not first[0].startswith('// GF_SCENARIO:'):
            raise ValueError('Создайте round-test.json со сценарием нажатий')
        data = json.loads(first[0].split(':',1)[1].strip())
    if not isinstance(data,dict) or not isinstance(data.get('steps'),list) or not 3 <= len(data['steps']) <= 30:
        raise ValueError('Сценарий должен содержать от 3 до 30 нажатий')
    events = []
    steps = []
    for step in data['steps']:
        if not isinstance(step,dict) or set(step) - {'x','y','expect'}:
            raise ValueError('Неверный шаг сценария')
        x,y = step.get('x'),step.get('y')
        if type(x) not in (int,float) or type(y) not in (int,float) or not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError('Координаты должны быть долями экрана от 0 до 1')
        expected = step.get('expect')
        if expected is not None:
            if expected not in ('START','FINISH','REPLAY'):
                raise ValueError('Неизвестное событие партии')
            events.append(expected)
        steps.append((x,y,expected))
    if events != ['START','FINISH','REPLAY']:
        raise ValueError('Укажите события START, FINISH и REPLAY в этом порядке')
    return steps


def database(card):
    db = unity_android.connection(card)
    db.execute("""CREATE TABLE IF NOT EXISTS rounds(
        id INTEGER PRIMARY KEY AUTOINCREMENT, build TEXT, status TEXT, message TEXT)""")
    return db


def latest(card):
    with closing(database(card)) as db:
        row = db.execute('SELECT * FROM rounds ORDER BY id DESC LIMIT 1').fetchone()
        return dict(row) if row else None


def start(card):
    if not unity_android.DEVICE_LOCK.acquire(blocking=False):
        raise ValueError('Другая проверка на устройстве уже выполняется')
    try:
        return _start(card)
    except BaseException:
        unity_android.DEVICE_LOCK.release()
        raise


def _start(card):
    build = unity_android.latest(card)
    if not build or build['status'] != 'completed' or build['device_status'] != 'completed':
        raise ValueError('Сначала установите и проверьте запуск текущего APK')
    steps = scenario(card, build)
    adb = unity_android.adb_for(card)
    flags = getattr(subprocess,'CREATE_NO_WINDOW',0)

    def command(*args, serial=None):
        cmd = [adb] + (['-s',serial] if serial else []) + list(args)
        return subprocess.run(cmd,capture_output=True,text=True,timeout=30,check=True,
                              creationflags=flags).stdout.strip()

    try:
        device_list = command('devices')
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('Не удалось получить список устройств: '+str(exc)) from exc
    devices = [line.split()[0] for line in device_list.splitlines()[1:]
               if len(line.split()) == 2 and line.split()[1] == 'device']
    if len(devices) != 1:
        raise ValueError('Подключите и авторизуйте ровно одно Android-устройство')
    serial = devices[0]
    with closing(database(card)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM rounds WHERE status='running'").fetchone():
            raise ValueError('Проверка партии уже выполняется')
        active_build = db.execute("SELECT status,device_status FROM builds WHERE id=?",(build['id'],)).fetchone()
        latest_id = db.execute('SELECT id FROM builds ORDER BY rowid DESC LIMIT 1').fetchone()
        if not active_build or not latest_id or latest_id['id'] != build['id'] or active_build['status'] != 'completed' or active_build['device_status'] != 'completed':
            raise ValueError('Состояние устройства изменилось')
        if db.execute("SELECT 1 FROM builds WHERE status='running' OR device_status='running'").fetchone():
            raise ValueError('Другая проверка ещё выполняется')
        attempt = db.execute("INSERT INTO rounds(build,status) VALUES(?,'running')",(build['id'],)).lastrowid

    def run():
        try:
            package = build['package']
            def shell(*args):
                return command('shell',*args,serial=serial)
            display = shell('dumpsys','window','displays')
            matches = re.findall(r'cur=(\d+)x(\d+)', display)
            if not matches:
                matches = re.findall(r'(\d+)x(\d+)', shell('wm','size'))
            if not matches: raise ValueError('Не удалось определить размер экрана')
            width,height = map(int,matches[-1])
            # Restrict logs to a newly launched process and timestamps after this instant.
            shell('am','force-stop',package)
            start_at = shell('date', "'+%m-%d %H:%M:%S.000'")
            output = shell('monkey','-p',package,'-c','android.intent.category.LAUNCHER','1')
            if 'Events injected: 1' not in output: raise ValueError('Приложение не запустилось')
            time.sleep(2)
            pid = shell('pidof',package).strip()
            if not re.fullmatch(r'\d+',pid): raise ValueError('Процесс игры не найден')
            found = []
            cursor = 0
            for x,y,expected in steps:
                focus = shell('dumpsys','window')
                current = next((line for line in focus.splitlines() if 'mCurrentFocus=' in line), '')
                if package not in current:
                    raise ValueError('Игра не находится на переднем плане; проверка остановлена')
                before = command('logcat','-d','-T',start_at,'--pid',pid,'Unity:I','*:S',serial=serial)
                if re.findall(r'GF_ROUND:(START|FINISH|REPLAY)\b',before) != found:
                    raise ValueError('Неожиданное событие до нажатия')
                shell('input','tap',str(min(width-1,int(x*width))),str(min(height-1,int(y*height))))
                if not expected:
                    time.sleep(.5)
                    continue
                deadline = time.monotonic()+20
                while time.monotonic()<deadline:
                    log = command('logcat','-d','-T',start_at,'--pid',pid,'Unity:I','*:S',serial=serial)
                    observed = re.findall(r'GF_ROUND:(START|FINISH|REPLAY)\b',log)
                    if observed[:len(found)] != found:
                        raise ValueError('События партии поступили в неверном порядке')
                    if len(observed)>cursor:
                        if observed[cursor] != expected:
                            raise ValueError('Ожидалось событие '+expected+', получено '+observed[cursor])
                        found.append(expected); cursor += 1
                        break
                    time.sleep(.5)
                else:
                    raise ValueError('Не получено событие '+expected)
            status = 'completed'
            message = 'Получены события START → FINISH → REPLAY от запущенного процесса игры.'
        except Exception as exc:
            status, message = 'failed',str(exc)[:1000]
        try:
            with closing(database(card)) as db, db:
                db.execute('UPDATE rounds SET status=?,message=? WHERE id=?',(status,message,attempt))
        finally:
            unity_android.DEVICE_LOCK.release()
    threading.Thread(target=run,daemon=True).start()
    return {'id':attempt}
