"""Loopback dashboard and local workflow API."""
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import factory
import market
import pipeline
import queue_writer
import unity_project
import assets_catalog
import unity_seed
import unity_quality
import unity_android
import android_round
import cohorts
import device_events

DIST = ROOT / 'dashboard' / 'dist'
GAMES = ROOT / 'games'
TOKEN = secrets.token_urlsafe(32)
JOBS = {}
LOCK = threading.Lock()
MARKET_LOCK = threading.Lock()
STAGES = factory.STAGES
NAMES = ('Идея', 'Дизайн', 'Прототип', 'Проверка', 'Игровой тест', 'Решение')


def project(slug):
    if not isinstance(slug, str) or not slug or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in slug):
        raise ValueError('Используйте в адресе только a–z, цифры и дефис')
    path = (GAMES / slug).resolve()
    if path.parent != GAMES.resolve():
        raise ValueError('Недопустимый путь')
    return path


def snapshot(path):
    state = factory.read_state(path)
    index = STAGES.index(state['stage'])
    artifact = factory.ARTIFACTS[index]
    file = path / (artifact + '.md')
    text = file.read_text(encoding='utf-8') if file.is_file() else ''
    return {'id': path.name, 'name': state['name'], 'stage': state['stage'], 'stageIndex': index,
            'history': state['history'], 'artifact': artifact, 'content': text, 'prompt': factory.format_prompt(path)}


def worker(job, command, prompt, *, visible=False):
    try:
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' and not visible else 0
        proc = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE if prompt is not None else subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                                bufsize=1, creationflags=flags)
        with LOCK:
            job['process'] = proc
        if proc.stdin:
            proc.stdin.write(prompt)
            proc.stdin.close()
        for line in proc.stdout:
            with LOCK:
                job['log'] = (job['log'] + line)[-100000:]
        code = proc.wait()
        with LOCK:
            job.update(status='finished' if code == 0 else 'failed', exitCode=code, process=None)
    except (OSError, ValueError) as exc:
        with LOCK:
            job.update(status='failed', log=job['log'] + '\n' + str(exc), process=None)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def json(self, data, code=200):
        raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(raw)

    def safe_origin(self):
        host = self.headers.get('Host', '')
        origin = self.headers.get('Origin')
        return host in ('127.0.0.1:8765', 'localhost:8765') and (not origin or origin in ('http://127.0.0.1:8765', 'http://localhost:8765', 'http://127.0.0.1:5173', 'http://localhost:5173'))

    def do_GET(self):
        if not self.safe_origin(): return self.json({'error': 'Недопустимый источник'}, 403)
        path = urlparse(self.path).path
        if path == '/api/session': return self.json({'token': TOKEN})
        if path == '/api/office-queue':
            tasks = []
            for plan in sorted(GAMES.glob('*/pipeline.json')):
                try:
                    p = project(plan.parent.name)
                    for task in pipeline.describe(pipeline.load(p)):
                        tasks.append({**task, 'project': p.name})
                except (ValueError, OSError) as exc:
                    return self.json({'error': str(exc)}, 400)
            return self.json({'tasks': tasks})
        if path == '/api/projects':
            result = []
            for p in sorted(GAMES.iterdir()) if GAMES.exists() else []:
                if p.is_dir() and (p / 'factory.json').is_file():
                    try: result.append(snapshot(project(p.name)))
                    except (ValueError, OSError): continue
            return self.json({'projects': result, 'stages': NAMES})
        if path == '/api/plan':
            try:
                p = project(parse_qs(urlparse(self.path).query).get('id', [''])[0])
                if not (p / 'pipeline.json').exists(): return self.json({'tasks': None})
                return self.json({'tasks': pipeline.describe(pipeline.load(p))})
            except (ValueError, OSError) as exc: return self.json({'error': str(exc)}, 400)
        if path == '/api/assets':
            try:
                params = parse_qs(urlparse(self.path).query)
                p = project(params.get('id', [''])[0])
                factory.read_state(p)
                return self.json({'packs': assets_catalog.search(params.get('q', [''])[0]), 'installed': assets_catalog.installed(p), 'suggestions': assets_catalog.recommend(p)})
            except (ValueError, OSError) as exc: return self.json({'error': str(exc)}, 400)
        if path == '/api/unity-project':
            try:
                p = project(parse_qs(urlparse(self.path).query).get('id', [''])[0])
                return self.json(unity_project.inspect(p))
            except (ValueError, OSError, IndexError) as exc:
                return self.json({'error': str(exc)}, 400)
        if path == '/api/unity-seed':
            try:
                p = project(parse_qs(urlparse(self.path).query).get('id', [''])[0])
                return self.json({'seed':unity_seed.latest(p), 'editors':unity_seed.editors()})
            except (ValueError, OSError) as exc: return self.json({'error': str(exc)}, 400)
        if path == '/api/android-build':
            try:
                p = project(parse_qs(urlparse(self.path).query).get('id', [''])[0])
                factory.read_state(p)
                return self.json({'build': unity_android.latest(p)})
            except (ValueError, OSError) as exc:
                return self.json({'error': str(exc)}, 400)
        if path == '/api/android-round':
            try:
                p = project(parse_qs(urlparse(self.path).query).get('id', [''])[0])
                factory.read_state(p)
                return self.json({'round': android_round.latest(p)})
            except (ValueError, OSError) as exc:
                return self.json({'error': str(exc)}, 400)
        if path == '/api/cohorts':
            try:
                p = project(parse_qs(urlparse(self.path).query).get('id', [''])[0])
                return self.json({'cohort': cohorts.latest(p), 'history': cohorts.history(p)})
            except (ValueError, OSError) as exc: return self.json({'error': str(exc)}, 400)
        if path == '/api/cohorts/compare':
            try:
                params = parse_qs(urlparse(self.path).query)
                p = project(params.get('id', [''])[0])
                return self.json({'comparison':cohorts.compare(p,int(params.get('base',[''])[0]),int(params.get('variant',[''])[0]))})
            except (ValueError, OSError) as exc: return self.json({'error': str(exc)}, 400)
        if path == '/api/device-events':
            try:
                p = project(parse_qs(urlparse(self.path).query).get('id', [''])[0])
                return self.json({'events': device_events.latest(p)})
            except (ValueError, OSError) as exc: return self.json({'error': str(exc)}, 400)
        if path == '/api/market':
            try: return self.json({'report': market.latest(), 'countries': market.COUNTRIES})
            except (ValueError, OSError) as exc: return self.json({'error': str(exc)}, 400)
        if path == '/api/jobs':
            with LOCK:
                return self.json({'jobs': [{k: v for k, v in job.items() if k != 'process'} for job in reversed(list(JOBS.values()))]})
        if path.startswith('/api/'): return self.json({'error': 'Не найдено'}, 404)
        return super().do_GET()

    def do_POST(self):
        if not self.safe_origin() or self.headers.get('X-Factory-Token') != TOKEN:
            return self.json({'error': 'Доступ отклонён'}, 403)
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length > 100000: raise ValueError('Слишком большой запрос')
            data = json.loads(self.rfile.read(length).decode('utf-8'))
            path = urlparse(self.path).path
            if path == '/api/create':
                p = project(data.get('id'))
                factory.initialize(p, data.get('name', ''), quiet=True)
                return self.json(snapshot(p))
            if path == '/api/save':
                p = project(data.get('id'))
                state = factory.read_state(p)
                idx = STAGES.index(state['stage'])
                content = data.get('content')
                if not isinstance(content, str) or len(content) > 50000: raise ValueError('Недопустимый текст')
                (p / (factory.ARTIFACTS[idx] + '.md')).write_text(content, encoding='utf-8')
                return self.json(snapshot(p))
            if path == '/api/advance':
                p = project(data.get('id'))
                factory.advance(p, data.get('evidence', ''), quiet=True)
                return self.json(snapshot(p))
            if path == '/api/plan/create':
                p = project(data.get('id'))
                return self.json({'tasks': pipeline.describe(pipeline.create(p))})
            if path == '/api/queue/local':
                return self.json({'tasks': pipeline.run_local(project(data.get('id')))})
            if path == '/api/assets/install':
                return self.json(assets_catalog.install(project(data.get('id')), data.get('pack')))
            if path == '/api/unity-project':
                p = project(data.get('id'))
                factory.read_state(p)
                return self.json(unity_project.configure(p, data.get('path'), data.get('admob_test')))
            if path == '/api/unity-seed':
                return self.json(unity_seed.start(project(data.get('id')), data.get('version'), data.get('admob_test')), 202)
            if path == '/api/queue/test-unity':
                attempt = data.get('attempt', 0)
                if type(attempt) is not int or attempt < 0:
                    raise ValueError('Недопустимый номер попытки')
                return self.json(unity_quality.start(project(data.get('id')), attempt), 202)
            if path == '/api/android/build':
                return self.json(unity_android.start(project(data.get('id'))), 202)
            if path == '/api/android/device':
                return self.json(unity_android.check_device(project(data.get('id'))), 202)
            if path == '/api/android/round':
                return self.json(android_round.start(project(data.get('id'))), 202)
            if path == '/api/cohorts':
                return self.json({'cohort': cohorts.save(project(data.get('id')),data.get('cohort'))}, 201)
            if path == '/api/device-events':
                return self.json({'events': device_events.collect(project(data.get('id')))})
            if path == '/api/queue/preview':
                preview, _ = queue_writer.prepare(project(data.get('id')), data.get('task'))
                return self.json(preview)
            if path == '/api/queue/execute':
                return self.json(queue_writer.start(project(data.get('id')), data.get('task'), data), 202)
            if path == '/api/plan/complete':
                p = project(data.get('id'))
                return self.json({'tasks': pipeline.complete(p, data.get('task'), data.get('evidence'))})
            if path in ('/api/queue/claim', '/api/queue/finish', '/api/queue/fail'):
                p = project(data.get('id'))
                task = data.get('task')
                attempt = data.get('attempt', 0)
                if type(attempt) is not int or attempt < 0:
                    raise ValueError('Недопустимый номер попытки')
                if path.endswith('/claim'):
                    return self.json(pipeline.claim(p, task, attempt))
                pipeline.finish(p, task, attempt, data.get('summary'), failure=path.endswith('/fail'))
                return self.json({'tasks': pipeline.describe(pipeline.load(p))})
            if path == '/api/market/research':
                with MARKET_LOCK: report = market.research(data.get('country', 'us'), data.get('countries'))
                return self.json({'report': report})
            if path == '/api/market/approve':
                if data.get('approved') is not True: raise ValueError('Необходимо явное согласие на выбранную идею')
                with MARKET_LOCK: result = market.approve(data.get('report_id'), data.get('idea_id'))
                return self.json({'result': result, 'report': market.latest()})
            if path == '/api/run':
                p = project(data.get('id'))
                factory.read_state(p)
                exe = data.get('executable', '').strip()
                args = data.get('args', [])
                prompt = data.get('prompt', '').strip()
                if not Path(exe).is_absolute() or not Path(exe).is_file() or Path(exe).suffix.lower() in ('.bat', '.cmd', '.ps1'):
                    raise ValueError('Укажите абсолютный путь к исполняемому файлу; скрипты оболочки не поддерживаются')
                if not isinstance(args, list) or len(args) > 20 or any(not isinstance(a, str) or len(a) > 500 for a in args):
                    raise ValueError('Аргументы должны быть списком строк')
                if not prompt or len(prompt) > 10000: raise ValueError('Задание должно содержать от 1 до 10000 символов')
                jid = secrets.token_hex(4)
                job = {'id': jid, 'project': p.name, 'kind': 'task', 'status': 'running', 'log': '', 'started': time.time(), 'process': None}
                with LOCK: JOBS[jid] = job
                threading.Thread(target=worker, args=(job, [exe, *args], prompt), daemon=True).start()
                return self.json({'id': jid})
            if path == '/api/unity':
                p = project(data.get('id'))
                factory.read_state(p)
                exe = Path(data.get('executable', ''))
                game = Path(data.get('projectPath', ''))
                if not exe.is_absolute() or not exe.is_file() or exe.name.lower() != 'unity.exe':
                    raise ValueError('Укажите абсолютный путь к Unity.exe')
                if not game.is_absolute() or not (game / 'ProjectSettings' / 'ProjectVersion.txt').is_file():
                    raise ValueError('Укажите папку существующего проекта Unity')
                jid = secrets.token_hex(4)
                job = {'id': jid, 'project': p.name, 'kind': 'editor', 'status': 'running', 'log': '', 'started': time.time(), 'process': None}
                with LOCK: JOBS[jid] = job
                threading.Thread(target=worker, args=(job, [str(exe), '-projectPath', str(game), '-logFile', '-'], None), kwargs={'visible': True}, daemon=True).start()
                return self.json({'id': jid})
            if path == '/api/stop':
                with LOCK:
                    job = JOBS.get(data.get('job'))
                    if not job or not job['process']: raise ValueError('Процесс не запущен')
                    if job['kind'] == 'editor': raise ValueError('Закройте редактор в его окне, чтобы сохранить изменения')
                    job['process'].terminate()
                return self.json({'ok': True})
            return self.json({'error': 'Не найдено'}, 404)
        except (ValueError, OSError, TypeError, json.JSONDecodeError) as exc:
            return self.json({'error': str(exc)}, 400)


if __name__ == '__main__':
    for card in GAMES.iterdir() if GAMES.exists() else []:
        if card.is_dir() and (card / 'factory.json').is_file():
            unity_android.recover(card)
            unity_seed.recover(card)
    print('Game Factory: http://127.0.0.1:8765', flush=True)
    ThreadingHTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
