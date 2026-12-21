"""Create and inspect a dependency-aware game production plan."""
import argparse
import json
import os
import tempfile
import sqlite3
from contextlib import contextmanager, closing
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
    fd, temporary = tempfile.mkstemp(dir=project, prefix='.plan-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
        # Publish a fully written seed once, even across concurrent processes.
        try:
            os.link(temporary, path)
        except FileExistsError as exc:
            raise ValueError('План уже существует') from exc
    finally:
        Path(temporary).unlink(missing_ok=True)
    return data


def legacy(project):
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
        status = 'waiting' if waiting else task.get('run_status') or ('completed' if task['evidence'] else 'ready')
        result.append({**task, 'status': status, 'waiting_for': waiting})
    return result


FILES = dict(scope='brief.md', design='design.md', monetization='monetization.md',
             prototype='prototype.md', quality='quality.md', playtest='playtest.md', decision='decision.md')


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


@contextmanager
def transaction(project):
    # The legacy plan is the immutable seed. Queue state lives in SQLite.
    if not (project / 'pipeline.json').is_file():
        raise ValueError('План ещё не создан')
    with closing(sqlite3.connect(project / 'queue.sqlite', timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS plan(id INTEGER PRIMARY KEY, definition TEXT)')
        db.execute("""CREATE TABLE IF NOT EXISTS runs(
            task TEXT, attempt INTEGER, status TEXT, started TEXT, ended TEXT,
            summary TEXT, result TEXT, PRIMARY KEY(task, attempt))""")
        if 'depends_on_attempt' not in {r['name'] for r in db.execute('PRAGMA table_info(runs)')}:
            db.execute('ALTER TABLE runs ADD COLUMN depends_on_attempt INTEGER')
        stored = db.execute('SELECT definition FROM plan WHERE id=1').fetchone()
        if stored:
            seed = json.loads(stored['definition'])
        else:
            seed = legacy(project)
            db.execute('INSERT INTO plan VALUES (1, ?)', (json.dumps(seed, ensure_ascii=False),))
            for t in seed['tasks']:
                if t['evidence']:
                    db.execute("INSERT OR IGNORE INTO runs(task,attempt,status,started,ended,summary,result) VALUES (?,0,'completed',?,?,?,NULL)",
                               (t['id'], t.get('completed_at'), t.get('completed_at'), t['evidence']))
        yield db, seed


def snapshot(db, seed):
    rows = {row['task']: row for row in db.execute('SELECT * FROM runs ORDER BY attempt')}
    for t in seed['tasks']:
        row = rows.get(t['id'])
        if row:
            t.update(attempt=row['attempt'], run_status=row['status'], started_at=row['started'],
                     completed_at=row['ended'], summary=row['summary'], result=row['result'])
            t['evidence'] = row['summary'] if row['status'] == 'completed' else None
            if t['id'] == 'quality' and 'prototype' in rows:
                current = rows['prototype']['attempt']
                checked = row['depends_on_attempt']
                if (checked is not None and checked != current) or (checked is None and current > 1):
                    t.update(run_status=None, evidence=None, summary=None, result=None, completed_at=None)
    for t in seed['tasks']:
        t['expected'] = FILES.get(t['id'])
        t['inputs'] = [dict(task=d, result=rows[d]['result'], summary=rows[d]['summary'])
                       for d in t['depends_on'] if d in rows and rows[d]['status'] == 'completed']
    return seed


def load(project):
    with transaction(project) as (db, seed):
        return snapshot(db, seed)


def select_task(db, seed, task_id):
    task = next((t for t in describe(snapshot(db, seed)) if t['id'] == task_id), None)
    if not task or task_id == 'release':
        raise ValueError('Задача недоступна для автоматического исполнения')
    return task


def claim(project, task_id, previous=0):
    with transaction(project) as (db, seed):
        task = select_task(db, seed, task_id)
        can_repair = task_id == 'prototype' and task['status'] == 'completed' and any(
            item['id'] == 'quality' and item['status'] == 'failed'
            for item in describe(snapshot(db, seed)))
        if (task['status'] not in ('ready', 'failed') and not can_repair) or previous != task.get('attempt', 0):
            raise ValueError('Задача уже занята или версия очереди изменилась')
        attempt = previous + 1
        dependency = None
        if task_id == 'quality':
            row = db.execute("SELECT MAX(attempt) AS n FROM runs WHERE task='prototype' AND status='completed'").fetchone()
            dependency = row['n']
        db.execute("INSERT INTO runs(task,attempt,status,started,depends_on_attempt) VALUES (?,?,'running',?,?)",
                   (task_id, attempt, stamp(), dependency))
        return dict(task=task_id, role=task['role'], attempt=attempt, inputs=task['inputs'],
                    expected=FILES[task_id])


def finish(project, task_id, attempt, summary, *, failure=False, generated=None, original=None):
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError('Укажите краткий результат')
    with transaction(project) as (db, seed):
        task = select_task(db, seed, task_id)
        if task['status'] != 'running' or task['attempt'] != attempt:
            raise ValueError('Попытка уже закрыта или заменена')
        result = None
        if not failure:
            name = FILES[task_id]
            source = project / name
            if source.resolve() != project.resolve() / name or (generated is None and not source.is_file()):
                raise ValueError(f'Отсутствует файл результата {name}')
            if generated is None:
                content = source.read_text(encoding='utf-8')
            else:
                if (source.read_bytes() if source.exists() else None) != original:
                    raise ValueError('Документ изменился во время запуска')
                content = generated
            template = factory.ROOT / 'factory' / 'templates' / name
            if not content.strip() or (template.is_file() and content.strip() ==
                    template.read_text(encoding='utf-8').replace('{name}', factory.read_state(project)['name']).strip()):
                raise ValueError(f'Заполните файл результата {name}')
            folder = project / 'handoffs'
            if folder.resolve() != project.resolve() / 'handoffs':
                raise ValueError('Недопустимый каталог результатов')
            folder.mkdir(exist_ok=True)
            target = folder / f'{task_id}-{attempt}.md'
            # Replace the snapshot atomically, including after a pre-commit crash.
            fd, tmp = tempfile.mkstemp(dir=folder)
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    f.write(content)
                os.replace(tmp, target)
                if generated is not None:
                    with open(tmp, 'x', encoding='utf-8') as draft:
                        draft.write(content)
                    os.replace(tmp, source)
            finally:
                Path(tmp).unlink(missing_ok=True)
            result = target.relative_to(project).as_posix()
        db.execute('UPDATE runs SET status=?, ended=?, summary=?, result=? WHERE task=? AND attempt=?',
                   ('failed' if failure else 'completed', stamp(), summary.strip()[:1000], result, task_id, attempt))


def complete(project, task_id, evidence):
    # Preserve manual attestations from the original CLI without allowing them to claim an active run.
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValueError('Укажите результат выполнения')
    with transaction(project) as (db, seed):
        task = select_task(db, seed, task_id)
        if task['status'] != 'ready':
            raise ValueError('Задача недоступна')
        now = stamp()
        dependency = None
        if task_id == 'quality':
            dependency = db.execute("SELECT MAX(attempt) AS n FROM runs WHERE task='prototype' AND status='completed'").fetchone()['n']
        db.execute("INSERT INTO runs(task,attempt,status,started,ended,summary,depends_on_attempt) VALUES (?,?,'completed',?,?,?,?)",
                   (task_id, task.get('attempt', 0) + 1, now, now, evidence, dependency))
    return describe(load(project))


def run_local(project):
    """Two free workers package the producer's brief and the designer's prepared rules."""
    for task_id, summary in [('scope', 'Карточка передана геймдизайнеру'),
                              ('design', 'Правила переданы разработчику')]:
        tasks = {t['id']: t for t in describe(load(project))}
        task = tasks[task_id]
        if task['status'] == 'completed':
            continue
        if task['status'] != 'ready':
            break
        try:
            assignment = claim(project, task_id)
        except ValueError:
            break  # Another worker reserved the same task.
        attempt = assignment['attempt']
        try:
            for item in assignment['inputs']:
                if item['result']:
                    previous = (project / item['result']).read_text(encoding='utf-8')
                    if not previous.strip():
                        raise ValueError('Входной материал пуст')
                    summary += ' · Получен ' + item['result']
            finish(project, task_id, attempt, summary)
        except (OSError, ValueError) as exc:
            finish(project, task_id, attempt, str(exc), failure=True)
            break
    return describe(load(project))


def main():
    p = argparse.ArgumentParser(description='План разработки игры')
    commands = p.add_subparsers(dest='command', required=True)
    for name in ('create', 'status', 'complete', 'local', 'claim', 'finish', 'fail'):
        sub = commands.add_parser(name); sub.add_argument('project', type=Path)
        if name == 'complete': sub.add_argument('task'); sub.add_argument('--evidence', required=True)
        if name in ('claim', 'finish', 'fail'):
            sub.add_argument('task')
            sub.add_argument('--attempt', type=int, required=name != 'claim', default=0)
            if name != 'claim': sub.add_argument('--summary', required=True)
    args = p.parse_args()
    try:
        data = create(args.project) if args.command == 'create' else load(args.project)
        if args.command == 'claim':
            tasks = claim(args.project, args.task, args.attempt)
        elif args.command in ('finish', 'fail'):
            finish(args.project, args.task, args.attempt, args.summary, failure=args.command == 'fail')
            tasks = describe(load(args.project))
        elif args.command == 'local':
            tasks = run_local(args.project)
        elif args.command == 'complete':
            tasks = complete(args.project, args.task, args.evidence)
        else:
            tasks = describe(data)
        print(json.dumps(tasks, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as e: p.exit(2, f'Ошибка: {e}\n')


if __name__ == '__main__': main()
