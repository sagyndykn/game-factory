"""Curated free assets with pinned archives and retained license evidence."""
import hashlib
import io
import json
import re
import shutil
import stat
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import factory

MIRROR = 'https://raw.githubusercontent.com/bill2432/kenney-2d-mirror/0bad91b963b136b84068c03b000397c38b8c9390/packs/'
CATALOG = {
 'platformer': {'title':'New Platformer Pack', 'tags':'2d platformer character tiles блоки персонажи платформер', 'url':MIRROR+'new-platformer-pack.zip', 'source':'https://kenney.nl/assets/new-platformer-pack', 'sha256':'553b907f3f0e505ab65f56f245ccaff3123c8fe3f3a0dfce9373b996bfc18cc2', 'extensions':['.png']},
 'ui': {'title':'UI Pack', 'tags':'2d interface ui buttons кнопки интерфейс', 'url':MIRROR+'ui-pack.zip', 'source':'https://kenney.nl/assets/ui-pack', 'sha256':'a8a14a234911eb648c062622915c93e79e94e97cb7f9f375a70f6617f1174318', 'extensions':['.png']},
 'ui_audio': {'title':'UI Audio', 'tags':'audio sound effects sfx interface звук клики', 'url':'https://codeload.github.com/Calinou/kenney-ui-audio/zip/8c3d81b9159d058c444f89d12d518276b0b09345', 'source':'https://kenney.nl/assets/ui-audio', 'sha256':'2f7e2036e35e983fd9459a805d25f96bb95d169edf07368d70253810abf13207', 'extensions':['.wav']},
 'puzzle': {'title':'Puzzle Pack 2 — плитки', 'tags':'puzzle blocks tiles 2d головоломка блоки плитки', 'url':'https://codeload.github.com/S3M1TR4SH/asset-library/zip/d93498e585d33ca7d30d6881e4a29cb44a80d155', 'source':'https://kenney.nl/assets/puzzle-pack-2', 'sha256':'59d6e55c4229e6f87df033d1fb6e10bd368e334a0daa312fe8ecb9520e030b51', 'extensions':['.png'], 'prefix':'sprites/kenney-puzzle-pack-2/', 'license_path':'sprites/kenney-puzzle-pack-2/License.txt', 'creator':'Kenney'},
 'calm_music': {'title':'JRPG Pack 4 — музыка', 'tags':'music loop спокойная музыка мелодия audio', 'url':'https://codeload.github.com/S3M1TR4SH/asset-library/zip/d93498e585d33ca7d30d6881e4a29cb44a80d155', 'source':'https://opengameart.org/content/jrpg-pack-4-calm', 'sha256':'59d6e55c4229e6f87df033d1fb6e10bd368e334a0daa312fe8ecb9520e030b51', 'extensions':['.ogg'], 'prefix':'audio/music/juhani-junkala/', 'license_path':'audio/music/juhani-junkala/INFO.txt', 'allow':['peaceful_days.ogg','a_place_i_call_home.ogg'], 'license_author_note':True, 'creator':'Juhani Junkala'},
 'blocky_characters': {'title':'Blocky Characters — модели и анимации', 'tags':'3d model character animation fbx модель персонажи анимация', 'url':'https://codeload.github.com/Vuena/free-low-poly-characters-cc0/zip/2c7dcbfcbbc7ebd977e2713c8effc4a635acd363', 'source':'https://github.com/Vuena/free-low-poly-characters-cc0', 'sha256':'2e28419c94c9ca1fd1479aa7bd37aec5a9a2aed6dbf8459de585cd88d48c2a72', 'extensions':['.fbx','.png'], 'prefix':'Unity/', 'license_path':'LICENSE.txt', 'preserve_names':True, 'creator':'Vuena'},
}
LOCK = threading.Lock()
MAX_ARCHIVE = 25 * 1024 * 1024
MAX_UNPACKED = 100 * 1024 * 1024


def search(query=''):
    if not isinstance(query,str) or len(query)>100: raise ValueError('Недопустимый поисковый запрос')
    words = query.casefold().split()
    return [{'id':key,'title':item['title'],'tags':item['tags'],'license':'CC0-1.0','source':item['source']} for key,item in CATALOG.items()
            if all(w in (item['title']+' '+item['tags']).casefold() for w in words)]


# Explicit keywords keep the suggestions predictable and avoid model requests.
RECOMMENDATIONS = {
    'platformer': ('платформер', 'platformer', 'прыжк', 'jumping', 'side scroller'),
    'ui': ('интерфейс', 'кнопк', 'меню', 'interface', 'button', 'menu', 'hud'),
    'ui_audio': ('звук', 'аудио', 'sound', 'audio', 'sfx', 'щелч'),
    'puzzle': ('головолом', 'puzzle', 'block blast', 'блок', 'три в ряд', 'match-3'),
    'calm_music': ('музык', 'music', 'мелод', 'soundtrack'),
    'blocky_characters': ('3d', 'трехмер', 'трёхмер', 'модел', 'model', 'анимац', 'animation', 'animated'),
}
MISSING_CATEGORIES = {
    # Empty until a requested category lacks a suitable catalog entry.
}


def recommend(card):
    factory.read_state(card)
    path = Path(card)/'design.md'
    if not path.is_file(): return {'recommendations':[], 'missing':[], 'has_design':False}
    with path.open('rb') as stream:
        raw = stream.read(65537)
    if len(raw)>65536: raise ValueError('Сократите дизайн до 64 КБ')
    design = raw.decode('utf-8-sig')
    # Empty headings in the initial template are not evidence for an asset.
    substantive = []
    for line in design.splitlines():
        line = line.strip()
        if not line or line.startswith('#'): continue
        if line.startswith('-') and ':' in line:
            line = line.partition(':')[2].strip()
        if line: substantive.append(line)
    text = ' '.join(substantive).casefold()
    if not text: return {'recommendations':[], 'missing':[], 'has_design':False}
    def matches(words):
        return [word for word in words if re.search(r'(?<![\w])'+re.escape(word), text)]
    recommendations=[]
    for key, words in RECOMMENDATIONS.items():
        found=matches(words)
        if key in ('platformer', 'puzzle') and matches(('3d', 'трехмер', 'трёхмер')) and not matches(('2d', 'двухмер')):
            continue
        if key == 'blocky_characters' and matches(('2d', 'двухмер')) and not matches(('3d', 'трехмер', 'трёхмер')):
            continue
        if found and key in CATALOG:
            recommendations.append({'id':key,'title':CATALOG[key]['title'],'reason':'В дизайне найдено: '+', '.join(found[:3])})
    missing=[name for name, words in MISSING_CATEGORIES.items() if matches(words)]
    return {'recommendations':recommendations,'missing':missing,'has_design':True}


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent':'GameFactory/1.0'})
    with urllib.request.urlopen(req, timeout=30) as response:
        if response.geturl() != url: raise ValueError('Неожиданная переадресация источника')
        data = response.read(MAX_ARCHIVE+1)
    if len(data)>MAX_ARCHIVE: raise ValueError('Архив слишком большой')
    return data


def install(card, pack_id):
    factory.read_state(card)
    if not isinstance(pack_id,str) or pack_id not in CATALOG: raise ValueError('Набор не найден в каталоге')
    spec = CATALOG[pack_id]
    with LOCK:
        root = Path(card)/'asset-library'
        if root.is_symlink() or (root.exists() and root.resolve() != Path(card).resolve()/'asset-library'):
            raise ValueError('Недопустимая папка ресурсов')
        target = root/pack_id
        if target.exists(): return {'id':pack_id,'status':'installed'}
        try: data = fetch(spec['url'])
        except (OSError, urllib.error.URLError) as exc: raise ValueError('Не удалось скачать набор: '+str(exc)) from exc
        if hashlib.sha256(data).hexdigest() != spec['sha256']: raise ValueError('Контрольная сумма архива не совпадает')
        try: archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc: raise ValueError('Источник вернул не архив ZIP') from exc
        with archive:
            entries = archive.infolist()
            if len(entries)>5000 or sum(x.file_size for x in entries)>MAX_UNPACKED: raise ValueError('Архив слишком большой')
            for item in entries:
                name=item.filename
                if '\\' in name or name.startswith('/') or any(p in ('.','..') for p in PurePosixPath(name).parts) or ':' in name or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError('Недопустимый путь в архиве')
            # Catalog entries identify one license and one folder inside mixed archives.
            def relative(entry):
                parts=PurePosixPath(entry.filename).parts
                return '/'.join(parts[1:]) if spec.get('prefix') else entry.filename
            if spec.get('license_path'):
                licenses=[x for x in entries if relative(x)==spec['license_path']]
            else:
                licenses=[x for x in entries if PurePosixPath(x.filename).name.lower()=='license.txt']
            if not licenses or any(x.file_size>32768 for x in licenses): raise ValueError('Лицензия набора не найдена')
            license_text=archive.read(licenses[0]).decode('utf-8-sig',errors='strict')
            lower=license_text.casefold()
            if 'cc0' not in lower:
                raise ValueError('Не подтверждена лицензия CC0')
            if spec.get('license_author_note'):
                if 'released under cc0 creative commons license' not in lower or 'juhani junkala' not in lower:
                    raise ValueError('Не подтверждена лицензия музыкального набора')
            elif 'creativecommons.org/publicdomain/zero/1.0' not in lower or 'commercial' not in lower:
                raise ValueError('Не подтверждена лицензия CC0 для коммерческого использования')
            files=[x for x in entries if not x.is_dir() and PurePosixPath(x.filename).suffix.lower() in spec['extensions']
                   and (not spec.get('prefix') or relative(x).startswith(spec['prefix']))
                   and (not spec.get('allow') or PurePosixPath(x.filename).name in spec['allow'])]
            if spec.get('allow') and {PurePosixPath(x.filename).name for x in files} != set(spec['allow']):
                raise ValueError('Не найдены все проверенные файлы набора')
            if not files: raise ValueError('В архиве нет подходящих файлов')
            root.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.import-',dir=root) as tmp:
                stage=Path(tmp)/pack_id; stage.mkdir()
                file_sources = {}
                for entry in files:
                    # Flatten names and add the original path hash to avoid collisions on Windows.
                    base=re.sub(r'[^A-Za-z0-9_-]+','_',PurePosixPath(entry.filename).stem).strip('_')[:48] or 'asset'
                    suffix=PurePosixPath(entry.filename).suffix.lower()
                    name=PurePosixPath(entry.filename).name if spec.get('preserve_names') else base+'_'+hashlib.sha256(entry.filename.encode()).hexdigest()[:12]+suffix
                    if not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9]+',name): raise ValueError('Недопустимое имя ресурса')
                    content=archive.read(entry)
                    if spec.get('prefix') and ((suffix=='.png' and not content.startswith(b'\x89PNG\r\n\x1a\n')) or (suffix=='.ogg' and not content.startswith(b'OggS')) or (suffix=='.fbx' and not content.startswith(b'Kaydara FBX Binary  \x00\x1a\x00'))):
                        raise ValueError('Формат файла не соответствует расширению')
                    if (stage/name).exists(): raise ValueError('Имена ресурсов повторяются')
                    (stage/name).write_bytes(content)
                    file_sources[name] = relative(entry)
                (stage/'LICENSE.txt').write_text(license_text,encoding='utf8')
                metadata={'id':pack_id,'title':spec['title'],'creator':spec.get('creator','Kenney'),'license':'CC0-1.0','source':spec['source'],
                          'download':spec['url'],'archive_sha256':spec['sha256'],'retrieved_at':datetime.now(timezone.utc).isoformat(),
                          'count':len(files),'files':file_sources,'note':'License checked against pinned archive; review rights before release.'}
                (stage/'SOURCE.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf8')
                stage.rename(target)
    return {'id':pack_id,'status':'installed','count':len(files)}


def installed(card):
    root=Path(card)/'asset-library'
    if root.is_symlink(): raise ValueError('Недопустимая папка ресурсов')
    return [key for key in CATALOG if (root/key/'SOURCE.json').is_file() and (root/key/'LICENSE.txt').is_file()]


def copy_to_unity(card, destination):
    root=Path(card)/'asset-library'
    selected=installed(card)
    if not selected: return
    library=Path(destination)/'Assets'/'Resources'/'FactoryLibrary'
    if library.is_symlink(): raise ValueError('Недопустимая папка Unity')
    library.mkdir(parents=True,exist_ok=True)
    for key in selected:
        source=root/key
        if source.is_symlink() or any(p.is_symlink() or getattr(p.stat(follow_symlinks=False),'st_file_attributes',0)&0x400 for p in source.rglob('*')):
            raise ValueError('Папка ресурсов содержит ссылку')
        target=library/key
        if target.exists(): raise ValueError('В Unity уже есть папка набора: '+key)
        shutil.copytree(source,target)
