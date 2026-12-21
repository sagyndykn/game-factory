"""Locate and validate a separate Unity project for a production task."""
import hashlib
import json
from pathlib import Path


def inspect(project, data=None):
    root = Path(project).resolve()
    config = root / 'unity-project.json'
    if data is None:
        if not config.is_file():
            raise ValueError('Сначала подключите отдельный Unity-проект в unity-project.json')
        data = json.loads(config.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or not isinstance(data.get('path'), str):
        raise ValueError('Укажите путь в поле path')
    if type(data.get('admob_test', False)) is not bool:
        raise ValueError('admob_test должен быть true или false')
    directory = Path(data['path'])
    if not directory.is_absolute():
        raise ValueError('Путь к Unity-проекту должен быть абсолютным')
    directory = directory.resolve()
    generated = directory.parent == root/'unity-seeds' and directory.name.isalnum()
    if directory == root or (root in directory.parents and not generated) or directory in root.parents:
        raise ValueError('Unity-проект должен находиться отдельно от карточки')
    version_file = directory / 'ProjectSettings' / 'ProjectVersion.txt'
    manifest = directory / 'Packages' / 'manifest.json'
    assets = directory / 'Assets'
    if not version_file.is_file() or not manifest.is_file() or not assets.is_dir():
        raise ValueError('Папка не содержит Unity-проект')
    version = version_file.read_text(encoding='utf-8-sig').splitlines()[0].strip()
    if not version.startswith('m_EditorVersion: '):
        raise ValueError('Не найдена версия редактора Unity')
    return {'path': str(directory), 'version': version.partition(': ')[2], 'admob_test': data.get('admob_test', False), 'generated':generated,
            'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()}


def configure(project, path, admob_test):
    data = {'path': path, 'admob_test': admob_test}
    result = inspect(project, data)
    try:
        with (Path(project)/'unity-project.json').open('x', encoding='utf8') as stream:
            json.dump(data,stream,ensure_ascii=False,indent=2)
    except FileExistsError as exc:
        raise ValueError('Настройки уже существуют; сохраните их перед изменением') from exc
    return result
