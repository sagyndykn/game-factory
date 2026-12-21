import json
import tempfile
import unittest
from pathlib import Path

import unity_project


class UnityProjectTest(unittest.TestCase):
    def test_configuration_is_validated_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            card = root/'card'
            card.mkdir()
            game = root/'game'
            for name in ('Assets','Packages','ProjectSettings'):
                (game/name).mkdir(parents=True)
            (game/'Packages'/'manifest.json').write_text('{}')
            (game/'ProjectSettings'/'ProjectVersion.txt').write_text('m_EditorVersion: 6000.6.11f1')
            with self.assertRaises(ValueError):
                unity_project.configure(card,'relative',True)
            self.assertFalse((card/'unity-project.json').exists())
            self.assertTrue(unity_project.configure(card,str(game),True)['admob_test'])
            with self.assertRaises(ValueError):
                unity_project.configure(card,str(game),False)
            self.assertTrue(unity_project.inspect(card)['admob_test'])

    def test_validates_project_and_version(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            card = root / 'card'
            card.mkdir()
            game = root / 'game'
            for item in ('Assets', 'Packages', 'ProjectSettings'):
                (game / item).mkdir(parents=True)
            (game / 'Packages' / 'manifest.json').write_text('{}')
            (game / 'ProjectSettings' / 'ProjectVersion.txt').write_text('m_EditorVersion: 6000.6.11f1\n')
            config = card / 'unity-project.json'
            config.write_text(json.dumps({'path':str(game)}), encoding='utf8')
            self.assertEqual(unity_project.inspect(card)['version'], '6000.6.11f1')
            self.assertFalse(unity_project.inspect(card)['admob_test'])
            config.write_text(json.dumps({'path':str(game),'admob_test':True}), encoding='utf8')
            self.assertTrue(unity_project.inspect(card)['admob_test'])
            config.write_text(json.dumps({'path':str(game),'admob_test':'yes'}), encoding='utf8')
            with self.assertRaises(ValueError):
                unity_project.inspect(card)
            config.write_text(json.dumps({'path':str(card)}), encoding='utf8')
            with self.assertRaises(ValueError):
                unity_project.inspect(card)
            config.write_text(json.dumps({'path':'relative'}), encoding='utf8')
            with self.assertRaises(ValueError):
                unity_project.inspect(card)
