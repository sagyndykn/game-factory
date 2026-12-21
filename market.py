"""Collect public mobile game signals and prepare evidence-linked concepts."""
import json
import re
import secrets
import tempfile
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

import factory
import pipeline

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'market-data'
GAMES = ROOT / 'games'
CHARTS = {'free': ('topfreeapplications', 'Бесплатные игры'), 'grossing': ('topgrossingapplications', 'Самые кассовые игры')}
COUNTRIES = {
    'kz': 'Казахстан', 'uz': 'Узбекистан', 'kg': 'Кыргызстан', 'tj': 'Таджикистан',
    'tm': 'Туркменистан', 'ru': 'Россия', 'by': 'Беларусь', 'am': 'Армения',
    'az': 'Азербайджан', 'md': 'Молдова', 'ua': 'Украина', 'ge': 'Грузия',
    'us': 'США', 'ca': 'Канада', 'mx': 'Мексика', 'br': 'Бразилия', 'ar': 'Аргентина',
    'gb': 'Великобритания', 'de': 'Германия', 'fr': 'Франция', 'es': 'Испания',
    'it': 'Италия', 'pl': 'Польша', 'tr': 'Турция', 'sa': 'Саудовская Аравия',
    'ae': 'ОАЭ', 'eg': 'Египет', 'za': 'ЮАР', 'in': 'Индия', 'id': 'Индонезия',
    'jp': 'Япония', 'kr': 'Южная Корея', 'cn': 'Китай', 'au': 'Австралия',
}
LIMIT = 50
RULES = {
    'blocks': (r'\b(blocks?|block puzzle|brick puzzle)\b', 'блоки и фигуры'),
    'sorting': (r'\b(sort(?:ing)?|organize|organise|tidy|organizing)\b', 'сортировка и порядок'),
    'merge': (r'\b(merge|merging)\b', 'объединение предметов'),
    'matching': (r'\b(match[- ]?3|match three|matching tiles|match tiles|matching puzzle)\b', 'сопоставление элементов'),
    'runner': (r'\b(endless run|runner|endless running|running game|run and collect)\b', 'раннеры'),
    'puzzle': (r'\b(puzzle|puzzles)\b', 'головоломки'),
}
DESCRIPTION_RULES = {
    'blocks': r'\b(?:block puzzles?|brick puzzles?|place (?:the )?(?:blocks|shapes)|(?:drag|fit|arrange) (?:the )?blocks|block[- ]?blast)\b',
    'sorting': r'\b(?:sort(?:ing)? (?:items|objects|goods|colors|colours|tiles|blocks|goods)|tidy (?:up|room|house)|organi[sz](?:e|ing) (?:your |the )?(?:room|house|items))\b',
    'merge': r'\b(?:merge|merging)\b',
    'matching': r'\b(?:match[- ]?3|match three|matching tiles|match (?:the )?tiles|matching puzzle)\b',
    'runner': r'\b(?:endless run|runner|endless running|running game|run and collect)\b',
    'puzzle': r'\b(?:puzzle|puzzles)\b',
}
LOCAL_RULES = {
    'blocks': r'\b(?:блоки|блоков|блоками|блоктарды орналастыр)\b',
    'sorting': r'\b(?:сортировка|сортируй|сортировать|заттарды сұрыпта)\b',
    'merge': r'\b(?:объединяй предметы|объединение предметов|слияние предметов|заттарды біріктір)\b',
    'matching': r'\b(?:три в ряд|три-в-ряд|найди пару|үш қатарынан)\b',
    'runner': r'\b(?:раннер|бесконечный бег)\b',
    'puzzle': r'\b(?:головоломка|головоломки|басқатырғыш)\b',
}
CONCEPTS = {
    'blocks': ('Каскад мастерской', 'Размещайте фигуры, очищайте ряды и создавайте цепные реакции падающими деталями.', 'Игрок строит рекорд без таймера; материалы после очистки украшают небольшую мастерскую.'),
    'sorting': ('Уютная доставка', 'Раскладывайте посылки на полках ограниченного размера, освобождая место для новых.', 'Каждая короткая партия заканчивается украшением одного уголка почтовой лавки.'),
    'merge': ('Остров после шторма', 'Объединяйте одинаковые находки, чтобы восстановить маленький остров.', 'На каждом поле ограничено число ходов; итог игрок видит в восстановленном пейзаже.'),
    'matching': ('Сад созвездий', 'Соединяйте одинаковые символы на компактном поле, открывая новые дорожки.', 'Результат партии складывается в небольшую карту ночного сада.'),
    'runner': ('Маршрут курьера', 'Меняйте дорожки, собирайте посылки и выбирайте безопасный путь к финишу.', 'На финише игрок открывает одну часть собственного маленького городка.'),
    'puzzle': ('Фонарики во дворе', 'Переставляйте элементы, чтобы соединить все фонари в короткой головоломке.', 'Каждый решённый уровень постепенно освещает маленький двор.'),
}
SPECS = {
    'blocks': {'rules': 'Перетаскивать фигуры на сетку; заполненные линии удаляются, оставшиеся клетки падают и могут создать цепную реакцию.', 'end': 'Партия заканчивается, когда ни одну доступную фигуру нельзя разместить.', 'prototype': 'Одна сетка, набор фигур, корректное размещение, очистка и падение, очки, рекорд, повтор.'},
    'sorting': {'rules': 'Перетаскивать посылки на ограниченные полки; полная группа освобождает место для следующих предметов.', 'end': 'Партия заканчивается, когда новые посылки нельзя разместить.', 'prototype': 'Одно поле полок, три вида посылок, размещение и очистка, очки, рекорд, повтор.'},
    'merge': {'rules': 'Соединять одинаковые находки в предмет следующего уровня и выполнять цель поля.', 'end': 'Уровень заканчивается при достижении цели или исчерпании ходов.', 'prototype': 'Одно поле, три уровня предметов, соединение, ограничение ходов, результат и повтор.'},
    'matching': {'rules': 'Выбирать одинаковые доступные символы, очищать поле и открывать дорожки.', 'end': 'Уровень заканчивается после очистки поля или отсутствия доступных пар.', 'prototype': 'Одно поле, доступность пар, удаление, счёт, подсказка без рекламы, результат и повтор.'},
    'runner': {'rules': 'Менять дорожки, собирать посылки и избегать препятствий до финиша.', 'end': 'Партия заканчивается на финише или после столкновения по правилам прототипа.', 'prototype': 'Три дорожки, свайп, сбор посылок, препятствия, финиш, счёт и повтор.'},
    'puzzle': {'rules': 'Переставлять элементы дорожек, чтобы соединить источник света со всеми фонарями.', 'end': 'Уровень завершается, когда все фонари соединены; игрок может перезапустить поле.', 'prototype': 'Один набор деталей, три небольших поля, проверка соединений и экран результата.'},
}
LIMITATIONS = ['Рейтинги разных стран относятся к одному магазину и не являются независимыми источниками.',
               'Один срез рейтингов App Store отражает позиции в выбранной стране, а не изменение во времени.',
               'Данные iOS не равны спросу, установкам, удержанию или выручке в Google Play.',
               'Словарь английских, русских и отдельных казахских слов ограничен и может пропускать локализованные игры.',
               'Ключевые слова в описаниях приблизительно определяют механику; идеи и монетизация — гипотезы, не прогноз успеха.']


def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')


def clean(value, limit=150):
    if not isinstance(value, str): return ''
    return ' '.join(value.split())[:limit]


def classify(name, summary):
    """Record the short matching expression, not a claim about the game's mechanics."""
    found = {}
    for tag, (title_pattern, _) in RULES.items():
        title_hit = re.search(title_pattern, name, re.IGNORECASE) or re.search(LOCAL_RULES[tag], name, re.IGNORECASE)
        description_hit = re.search(DESCRIPTION_RULES[tag], summary, re.IGNORECASE) or re.search(LOCAL_RULES[tag], summary, re.IGNORECASE)
        hit = title_hit or description_hit
        if hit:
            found[tag] = {'field': 'title' if title_hit else 'description', 'term': clean(hit.group(0), 40)}
    return found


def game_key(url):
    """The same store item may have a different localized URL in each country."""
    match = re.search(r'/id(\d+)(?:[/?]|$)', url)
    return 'id:' + match.group(1) if match else url.split('?')[0]


def get_chart(country, chart):
    kind, title = CHARTS[chart]
    url = f'https://itunes.apple.com/{country}/rss/{kind}/limit={LIMIT}/genre=6014/json'
    with urlopen(Request(url, headers={'User-Agent': 'GameFactoryResearch/1.0', 'Accept': 'application/json'}), timeout=15) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000: raise ValueError('Слишком большой ответ источника')
    payload = json.loads(raw.decode('utf-8'))
    entries = payload.get('feed', {}).get('entry', [])
    if not isinstance(entries, list) or not entries: raise ValueError('Источник не вернул список игр')
    games = []
    for rank, entry in enumerate(entries[:LIMIT], 1):
        if not isinstance(entry, dict): continue
        name = clean(entry.get('im:name', {}).get('label'))
        summary = clean(entry.get('summary', {}).get('label'), 6000)
        links = entry.get('link', [])
        if isinstance(links, dict): links = [links]
        link = next((x.get('attributes', {}).get('href', '') for x in links if isinstance(x, dict) and x.get('attributes', {}).get('rel') == 'alternate'), '')
        parsed = urlsplit(link)
        if not name or parsed.scheme != 'https' or parsed.hostname != 'apps.apple.com': continue
        signals = classify(name, summary)
        games.append({'name': name, 'url': link, 'rank': rank, 'tags': list(signals), 'signals': signals})
    if not games: raise ValueError('Не удалось извлечь проверяемые ссылки на игры')
    return {'id': chart, 'title': title, 'country': country, 'country_name': COUNTRIES[country],
            'url': url, 'retrieved_at': now(), 'games': games}


def ideas_from(sources):
    candidates = []
    sampled = {}
    for source in sources:
        if source.get('country'):
            sampled.setdefault(source['country'], set()).update(game_key(game['url']) for game in source['games'])
    for key, (_, label) in RULES.items():
        matches = {}
        country_matches = {country: set() for country in sampled}
        observations = {country: [] for country in sampled}
        for source in sources:
            for game in source['games']:
                if key not in game['tags']: continue
                identity = game_key(game['url'])
                country = source.get('country')
                if country:
                    country_matches.setdefault(country, set()).add(identity)
                signal = game.get('signals', {}).get(key)
                evidence = {'name': game['name'], 'url': game['url'], 'chart': source['title'],
                            'country': country, 'country_name': source.get('country_name'),
                            'rank': game['rank'], 'signal': signal}
                if country: observations[country].append(evidence)
                existing = matches.get(identity)
                if not existing or (signal and signal.get('field') == 'title' and
                                    (not existing.get('signal') or existing['signal'].get('field') != 'title')):
                    matches[identity] = evidence
        if not matches: continue
        def evidence_order(e):
            return (not e.get('signal') or e['signal'].get('field') != 'title', e['rank'])
        evidence, chosen = [], set()
        for country in sorted(sampled, key=lambda code: code != 'kz'):
            for entry in sorted(observations[country], key=evidence_order):
                identity = game_key(entry['url'])
                if identity not in chosen:
                    evidence.append(entry); chosen.add(identity); break
        for entry in sorted(matches.values(), key=evidence_order):
            identity = game_key(entry['url'])
            if identity not in chosen:
                evidence.append(entry); chosen.add(identity)
        by_country = [{'code': code, 'name': COUNTRIES.get(code, code), 'matches': len(ids),
                       'sample_size': len(sampled[code])}
                      for code, ids in country_matches.items()]
        name, mechanic, twist = CONCEPTS[key]
        candidates.append({'id': key, 'name': name, 'mechanic': mechanic, 'twist': twist, 'signal': label,
                           'matches': len(matches), 'by_country': by_country, 'evidence': evidence[:3],
                           'spec': SPECS[key],
                           'audience': 'Люди, которым нравятся простые мобильные игры и короткие партии; уточнить в тесте.',
                           'hypothesis': 'Игроки поймут правило без длинного обучения и захотят повторить партию.',
                           'monetization': 'Проверить добровольную рекламу за подсказку или продолжение; платное отключение рекламы рассмотреть позже. Сначала проверить интерес без рекламы.',
                           'risks': ['Похожие механики конкурентны; найти собственное визуальное решение.', 'Срез магазина не показывает стоимость привлечения и удержание.', 'Награды и реклама могут ухудшить игровой опыт.'],
                           'plan': [
                               {'role': 'Продюсер', 'task': 'Уточнить аудиторию, гипотезу, ограничения и способ набора игроков.'},
                               {'role': 'Геймдизайнер', 'task': 'Описать правила, управление одним пальцем, игровую петлю и вариант первого теста.'},
                               {'role': 'Разработчик Unity', 'task': 'Собрать вертикальный Android-прототип: основная механика, результат, повтор, звук и сохранение.'},
                               {'role': 'Тестировщик', 'task': 'Проверить основной сценарий, ошибки, управление и производительность на устройствах.'},
                               {'role': 'Специалист по монетизации', 'task': 'Описать гипотезу добровольной рекламы и оценить влияние на игровой опыт без подключения платных услуг.'},
                               {'role': 'Аналитик', 'task': 'Набрать игроков, наблюдать первые сессии, зафиксировать число начал, повторов и возвратов с определёнными знаменателями.'},
                               {'role': 'Продюсер', 'task': 'Сопоставить результаты с заранее заданными критериями и решить: улучшить, повторить тест или остановить.'},
                               {'role': 'Владелец', 'task': 'Рассмотреть расходы, права на материалы, приватность и отдельно принять решение о публикации.'},
                           ]})
    # Broad puzzle mentions are a fallback; specific interaction patterns are more useful.
    has_kz = 'kz' in sampled
    candidates.sort(key=lambda x: (x['id'] == 'puzzle', -(next((c['matches'] for c in x['by_country'] if c['code'] == 'kz'), 0) if has_kz else 0), -x['matches'], list(RULES).index(x['id'])))
    return candidates[:3]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.write-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def compare_history(country, sources, current_time, countries=None):
    wanted = set(countries or [country])
    previous = []
    folder = DATA / 'reports'
    for file in sorted(folder.glob('*.json'), key=lambda x: x.stat().st_mtime, reverse=True)[:100] if folder.exists() else []:
        try:
            report = json.loads(file.read_text(encoding='utf-8'))
            age = (current_time - datetime.fromisoformat(report['created_at'])).total_seconds()
            if set(report.get('countries') or [report.get('country')]) == wanted and 86400 <= age <= 30 * 86400:
                previous.append((report['created_at'], report))
        except (ValueError, TypeError, OSError, KeyError): continue
    if not previous: return None
    _, old = max(previous, key=lambda item: item[0])
    charts = []
    old_sources = {(s.get('country') or old.get('country'), s.get('id')): s for s in old.get('sources', [])}
    for source in sources:
        market = source.get('country') or country
        old_chart = old_sources.get((market, source['id']))
        if not old_chart: continue
        before = {game_key(g['url']): g['rank'] for g in old_chart.get('games', [])}
        gains = []
        new = 0
        for game in source['games']:
            rank = before.get(game_key(game['url']))
            if rank is None: new += 1
            elif rank > game['rank']:
                gains.append({'name': game['name'], 'url': game['url'], 'from': rank, 'to': game['rank']})
        gains.sort(key=lambda g: g['from'] - g['to'], reverse=True)
        charts.append({'title': source['title'], 'country': market,
                       'country_name': COUNTRIES.get(market, market), 'new_entries': new, 'risers': gains[:3]})
    return {'previous_at': old['created_at'], 'charts': charts} if charts else None


def research(country='us', countries=None):
    if countries is None: countries = [country]
    if (not isinstance(countries, list) or not 1 <= len(countries) <= len(COUNTRIES)
            or any(not isinstance(item, str) or item not in COUNTRIES for item in countries)
            or len(set(countries)) != len(countries)):
        raise ValueError(f'Выберите от одной до {len(COUNTRIES)} поддерживаемых стран без повторов')
    country = countries[0]
    sources, errors = [], []
    with ThreadPoolExecutor(max_workers=min(4, len(countries) * len(CHARTS))) as pool:
        requests = {(region, name): pool.submit(get_chart, region, name) for region in countries for name in CHARTS}
        for (region, name), future in requests.items():
            try:
                source = future.result()
                source.setdefault('country', region)
                source.setdefault('country_name', COUNTRIES[region])
                sources.append(source)
            except Exception as exc: errors.append({'source': CHARTS[name][1], 'country': region,
                                                    'country_name': COUNTRIES[region], 'error': clean(str(exc), 180)})
    if not sources: raise ValueError('Источники недоступны; идеи не созданы. Проверьте интернет и повторите исследование.')
    candidates = ideas_from(sources)
    if not candidates: raise ValueError('В доступных данных не найдено подходящих сигналов; идеи не созданы.')
    report = {'version': 1, 'id': secrets.token_hex(6), 'country': country, 'countries': countries,
              'country_name': ', '.join(COUNTRIES[region] for region in countries),
              'created_at': now(), 'sources': sources, 'errors': errors, 'limitations': LIMITATIONS,
              'method': 'Поиск слов и фраз на английском, русском и отдельных фраз на казахском в названиях и описаниях; повторяющиеся игры считаются один раз в каждой стране. Общие головоломки идут последними; остальные идеи при доступных данных Казахстана сортируются по совпадениям в Казахстане, затем по общему числу уникальных игр. Это не прогноз популярности.',
              'ideas': candidates, 'approvals': {}}
    report['comparison'] = compare_history(country, sources, datetime.fromisoformat(report['created_at']), countries)
    write_json(DATA / 'latest.json', report)
    write_json(DATA / 'reports' / (report['id'] + '.json'), report)
    return report


def latest():
    try: return json.loads((DATA / 'latest.json').read_text(encoding='utf-8'))
    except FileNotFoundError: return None


def approve(report_id, idea_id):
    report = latest()
    if not report or report.get('id') != report_id: raise ValueError('Исследование устарело. Обновите страницу и выберите актуальную идею.')
    idea = next((x for x in report['ideas'] if x['id'] == idea_id), None)
    if not idea: raise ValueError('Идея не найдена в текущем исследовании')
    if not idea.get('spec') and idea_id in SPECS: idea['spec'] = SPECS[idea_id]
    if idea_id in report['approvals']: return report['approvals'][idea_id]
    stamp = datetime.fromisoformat(report['created_at'])
    if (datetime.now(timezone.utc) - stamp).total_seconds() > 7 * 86400: raise ValueError('Исследование старше семи дней; обновите данные.')
    slug = 'idea-' + report['id'] + '-' + idea_id
    dest = GAMES / slug
    if dest.exists():
        origin = dest / 'idea-origin.json'
        if not origin.is_file() or json.loads(origin.read_text(encoding='utf-8')) != {'report_id': report_id, 'idea_id': idea_id}:
            raise ValueError('Папка назначения уже существует; данные сохранены.')
    else:
        GAMES.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.idea-', dir=GAMES) as temp:
            staging = Path(temp) / 'project'
            factory.initialize(staging, idea['name'], quiet=True)
            refs = '\n'.join(f"- {e['name']} — {e.get('country_name') or report['country_name']}, {e['chart']}, позиция {e['rank']}: {e['url']}" for e in idea['evidence'])
            brief = f"# {idea['name']}\n\n- Платформа: Android, Unity.\n- Аудитория: {idea['audience']}\n- Механика: {idea['mechanic']}\n- Отличие: {idea['twist']}\n- Гипотеза: {idea['hypothesis']}\n- Канал привлечения, бюджет и критерии продолжения: определить до теста.\n\n## Источники исследования\n\n{refs}\n\nДата исследования: {report['created_at']}. Данные iOS не являются прогнозом результатов Android.\n"
            (staging / 'brief.md').write_text(brief, encoding='utf-8')
            (staging / 'design.md').write_text(f"# Дизайн прототипа\n\n- Механика: {idea['mechanic']}\n- Правила: {idea['spec']['rules']}\n- Окончание: {idea['spec']['end']}\n- Отличие: {idea['twist']}\n- Состав первой версии: {idea['spec']['prototype']}\n- Управление: касание или перетаскивание одним пальцем.\n- Не входит в первый тест: магазин и платные подключения.\n", encoding='utf-8')
            (staging / 'monetization.md').write_text(f"# Монетизация\n\n{idea['monetization']}\n\n## Проверка экономики\n\n- Сначала наблюдать интерес без рекламы. Затем отдельно тестировать добровольное вознаграждение и его влияние на возвращение игроков.\n- Учитывать чистую выручку, расходы на рекламу и привлечение; доход на игрока — выручка за выбранный период, делённая на число игроков той же когорты.\n- Данные о цене установки, доходе, удержании и целевых странах пока неизвестны. До получения данных прибыльность оценить нельзя.\n- Расходы и подключение платных услуг требуют решения владельца.\n", encoding='utf-8')
            (staging / 'production-plan.md').write_text('# План производства\n\n' + '\n'.join(f"{i}. **{t['role']}** — {t['task']}" for i, t in enumerate(idea['plan'], 1)) + '\n\n## Проверка и критерии\n\n- До теста определить аудиторию, канал набора, размер выборки, продолжительность и критерии продолжения.\n- Отдельно считать долю завершивших первую партию и долю начавших вторую: числитель — число игроков с событием, знаменатель — число игроков, начавших первую партию.\n- Возврат D1: доля новых игроков выбранной когорты, вернувшихся на следующий день; заранее определить часовой пояс и событие возвращения.\n- Исключить тестовые сессии из продуктовой статистики; на малой выборке выводы считать предварительными.\n- До релиза проверить игру на Android-устройствах, права на ресурсы, приватность, требования магазина и получить решение владельца.\n\n## Риски\n\n' + '\n'.join('- ' + x for x in idea['risks']) + '\n', encoding='utf-8')
            write_json(staging / 'idea-origin.json', {'report_id': report_id, 'idea_id': idea_id})
            pipeline.create(staging)
            os.replace(staging, dest)
    result = {'project_id': slug, 'approved_at': now(), 'execution': 'prepared',
              'next': 'Проект и план подготовлены. Автоматический исполнитель и контроль бюджета не подключены; платные запуски не выполняются.'}
    report['approvals'][idea_id] = result
    write_json(DATA / 'reports' / (report_id + '.json'), report)
    write_json(DATA / 'latest.json', report)
    return result
