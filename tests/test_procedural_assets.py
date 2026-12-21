import json
import unittest
import unity_worker


class ExistingAssetsTest(unittest.TestCase):
    def test_scene_uses_existing_sprite(self):
        payload = {'files': [{'path': 'FactoryGame.cs', 'content': 'RuntimeInitializeOnLoadMethod'}],
                   'scene': {'background': '#102030', 'objects': [
                       {'name': 'Gem', 'x': 0, 'y': 0, 'scale': 1, 'color': '#FFFFFF', 'sprite': 'pack/gem.png'}]}}
        _, scene = unity_worker.parse_response(json.dumps(payload))
        script = unity_worker.scene_builder(scene)
        self.assertIn('Assets/Resources/FactoryLibrary/pack/gem.png', script)
        self.assertNotIn('EncodeToPNG', script)
        for path in ('../gem.png', '/gem.png', 'pack/../../gem.png', 'pack/gem.jpg'):
            payload['scene']['objects'][0]['sprite'] = path
            with self.assertRaises(ValueError):
                unity_worker.parse_response(json.dumps(payload))

    def test_generated_resources_are_rejected(self):
        payload = {'files': [{'path': 'FactoryGame.cs', 'content': 'RuntimeInitializeOnLoadMethod'}],
                   'scene': {'background': '#102030', 'objects': [],
                             'assets': {'sprites': [], 'sounds': [], 'animations': []}}}
        with self.assertRaises(ValueError):
            unity_worker.parse_response(json.dumps(payload))
