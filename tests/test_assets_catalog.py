import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import assets_catalog
import factory


def fixture(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as z:
        for name, content in entries.items(): z.writestr(name, content)
    return data.getvalue()


class AssetCatalogTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.card = Path(self.temp.name)/'card'
        factory.initialize(self.card, 'Test', quiet=True)
        self.license = 'CC0 https://creativecommons.org/publicdomain/zero/1.0/ commercial use'

    def spec(self, data):
        return {'title':'Test', 'tags':'puzzle', 'url':'https://example.test/a.zip',
                'source':'https://example.test', 'sha256':hashlib.sha256(data).hexdigest(), 'extensions':['.png']}

    def test_import_is_idempotent_and_copied_to_unity(self):
        data=fixture({'License.txt':self.license, 'sprites/tile 1.png':b'png'})
        with patch.dict(assets_catalog.CATALOG, {'test':self.spec(data)}, clear=True), patch.object(assets_catalog, 'fetch', return_value=data) as fetch:
            self.assertEqual(assets_catalog.search('puzzle')[0]['id'],'test')
            self.assertEqual(assets_catalog.install(self.card,'test')['count'],1)
            assets_catalog.install(self.card,'test')
            fetch.assert_called_once()
            dest=Path(self.temp.name)/'unity';(dest/'Assets').mkdir(parents=True)
            assets_catalog.copy_to_unity(self.card,dest)
            pack=dest/'Assets/Resources/FactoryLibrary/test'
            self.assertEqual(len(list(pack.glob('*.png'))),1)
            self.assertEqual(json.loads((pack/'SOURCE.json').read_text(encoding='utf8'))['license'],'CC0-1.0')
            self.assertEqual((pack/'LICENSE.txt').read_text(encoding='utf8'),self.license)

    def test_rejects_unverified_license_and_paths(self):
        for entries in ({'License.txt':'CC-BY-NC', 'image.png':b'x'},
                        {'License.txt':self.license, '../escape.png':b'x'},
                        {'image.png':b'x'}):
            data=fixture(entries)
            with patch.dict(assets_catalog.CATALOG, {'test':self.spec(data)},clear=True), patch.object(assets_catalog,'fetch',return_value=data):
                with self.assertRaises(ValueError): assets_catalog.install(self.card,'test')
                self.assertFalse((self.card/'asset-library/test').exists())

    def test_recommendations_use_only_design_evidence(self):
        self.assertFalse(assets_catalog.recommend(self.card)['has_design'])
        (self.card/'design.md').write_text('# Дизайн\n- Правила: Платформер с прыжками\n- Интерфейс: кнопки и звуки\n- Стиль: 2D и 3D персонаж и музыка\n', encoding='utf8')
        result = assets_catalog.recommend(self.card)
        self.assertEqual({item['id'] for item in result['recommendations']}, {'platformer','ui','ui_audio','calm_music','blocky_characters'})
        self.assertEqual(result['missing'], [])
        (self.card/'design.md').write_text('- Правила: 3D платформер', encoding='utf8')
        self.assertNotIn('platformer', {item['id'] for item in assets_catalog.recommend(self.card)['recommendations']})
        (self.card/'design.md').write_text('- Правила: Головоломка с блоками', encoding='utf8')
        result = assets_catalog.recommend(self.card)
        self.assertEqual([x['id'] for x in result['recommendations']], ['puzzle'])
        self.assertEqual(result['missing'], [])

    def test_only_selected_pack_files_are_imported(self):
        data=fixture({'root/sprites/License.txt':self.license,
                      'root/sprites/block.png':b'\x89PNG\r\n\x1a\nfixture',
                      'root/other/hidden.png':b'\x89PNG\r\n\x1a\nother'})
        spec=self.spec(data)
        spec.update(prefix='sprites/', license_path='sprites/License.txt')
        with patch.dict(assets_catalog.CATALOG, {'test':spec},clear=True), patch.object(assets_catalog,'fetch',return_value=data):
            self.assertEqual(assets_catalog.install(self.card,'test')['count'],1)
            metadata=json.loads((self.card/'asset-library/test/SOURCE.json').read_text(encoding='utf8'))
            self.assertEqual(list(metadata['files'].values()), ['sprites/block.png'])

    def test_bad_media_signature_is_rejected(self):
        data=fixture({'root/sprites/License.txt':self.license, 'root/sprites/block.png':b'not a png'})
        spec=self.spec(data);spec.update(prefix='sprites/',license_path='sprites/License.txt')
        with patch.dict(assets_catalog.CATALOG, {'test':spec},clear=True), patch.object(assets_catalog,'fetch',return_value=data):
            with self.assertRaises(ValueError): assets_catalog.install(self.card,'test')
            self.assertFalse((self.card/'asset-library/test').exists())

    def test_rejects_changed_archive_and_unknown_pack(self):
        data=fixture({'License.txt':self.license,'image.png':b'x'})
        spec=self.spec(data);spec['sha256']='0'*64
        with patch.dict(assets_catalog.CATALOG, {'test':spec},clear=True), patch.object(assets_catalog,'fetch',return_value=data):
            with self.assertRaises(ValueError): assets_catalog.install(self.card,'test')
            with self.assertRaises(ValueError): assets_catalog.install(self.card,'other')
