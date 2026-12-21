import json
import tempfile
import unittest
from pathlib import Path

import unity_project


class UnityProjectTest(unittest.TestCase):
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
            config.write_text(json.dumps({'path':str(card)}), encoding='utf8')
            with self.assertRaises(ValueError):
                unity_project.inspect(card)
            config.write_text(json.dumps({'path':'relative'}), encoding='utf8')
            with self.assertRaises(ValueError):
                unity_project.inspect(card)
