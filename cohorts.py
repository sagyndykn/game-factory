"""Local aggregate cohort measurements; no individual player data."""
import json
import math
from contextlib import closing
from datetime import date, datetime, timezone
import sqlite3

import factory

COUNTS = ('started', 'finished', 'replayed', 'd1_eligible', 'd1_returned')
MONEY = ('net_revenue', 'acquisition_cost', 'other_cost')
TEXT = ('build', 'country', 'channel', 'currency')
FIELDS = COUNTS + MONEY + TEXT + ('cohort_date','observation_days')


def validate(data):
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        raise ValueError('Заполните поля одной когорты')
    out = {}
    for key in TEXT:
        value = data[key]
        if not isinstance(value,str) or not value.strip() or len(value.strip()) > 100:
            raise ValueError('Укажите версию, страну, канал и валюту')
        out[key] = value.strip()
    if len(out['country']) != 2 or not out['country'].isascii() or not out['country'].isalpha():
        raise ValueError('Укажите двухбуквенный код страны, например KZ')
    out['country'] = out['country'].upper()
    if len(out['currency']) != 3 or not out['currency'].isascii() or not out['currency'].isalpha():
        raise ValueError('Укажите трёхбуквенный код валюты, например KZT')
    out['currency'] = out['currency'].upper()
    try:
        day = date.fromisoformat(data['cohort_date'])
    except (TypeError,ValueError):
        raise ValueError('Укажите дату когорты в формате ГГГГ-ММ-ДД')
    if day > date.today(): raise ValueError('Дата когорты ещё не наступила')
    out['cohort_date'] = day.isoformat()
    days = data['observation_days']
    if type(days) is not int or not 1 <= days <= 3650:
        raise ValueError('Укажите период наблюдения в днях')
    out['observation_days'] = days
    for key in COUNTS:
        value = data[key]
        if value is not None and (type(value) is not int or value < 0 or value > 100000000):
            raise ValueError('Количество игроков должно быть целым неотрицательным числом')
        out[key] = value
    for key in MONEY:
        value = data[key]
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value < 0 or value > 1e12):
            raise ValueError('Суммы должны быть неотрицательными числами')
        out[key] = value
    for child,parent in [('finished','started'),('replayed','started'),('d1_eligible','started'),('d1_returned','d1_eligible')]:
        if out[child] is not None and out[parent] is not None and out[child] > out[parent]:
            raise ValueError(f'{child} не может превышать {parent}')
    return out


def summarize(d):
    def fraction(numerator, denominator):
        return {'numerator':numerator,'denominator':denominator,
                'percent':round(100*numerator/denominator,1) if numerator is not None and denominator else None}
    start = d['started']
    revenue = d['net_revenue']
    costs = (d['acquisition_cost'],d['other_cost'])
    return {'completion':fraction(d['finished'],start), 'replay':fraction(d['replayed'],start),
            'd1':fraction(d['d1_returned'],d['d1_eligible']),
            'revenue_per_player':round(revenue/start,2) if revenue is not None and start else None,
            'result':round(revenue-sum(costs),2) if revenue is not None and all(x is not None for x in costs) else None}


def connection(project):
    db = sqlite3.connect(project/'cohorts.sqlite',timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS cohorts(id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, data TEXT NOT NULL)')
    return db


def save(project, data):
    factory.read_state(project)
    clean = validate(data)
    with closing(connection(project)) as db, db:
        cursor = db.execute('INSERT INTO cohorts(created_at,data) VALUES(?,?)',
                            (datetime.now(timezone.utc).isoformat(timespec='seconds'),json.dumps(clean,ensure_ascii=False)))
        return {'id':cursor.lastrowid,'data':clean,'metrics':summarize(clean)}


def latest(project):
    factory.read_state(project)
    with closing(connection(project)) as db:
        row = db.execute('SELECT * FROM cohorts ORDER BY id DESC LIMIT 1').fetchone()
    if not row: return None
    data = json.loads(row['data'])
    return {'id':row['id'],'created_at':row['created_at'],'data':data,'metrics':summarize(data)}
