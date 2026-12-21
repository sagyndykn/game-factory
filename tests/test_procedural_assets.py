import json
import tempfile
import unittest
import wave
from pathlib import Path

import unity_worker
import procedural_assets


def example():
    return {'files':[{'path':'FactoryGame.cs','content':'RuntimeInitializeOnLoadMethod'}],
            'scene':{'background':'#102030','objects':[{'name':'Gem','x':0,'y':0,'scale':1,'color':'#FFFFFF','sprite':'Jewel'}],
                     'assets':{'sprites':[{'name':'Jewel','shape':'diamond','color':'#00CCFF'}],
                               'animations':[{'name':'Shine','target':'Gem','preset':'pulse'}],
                               'sounds':[{'name':'Pickup','frequency':800,'duration':0.2}]}}}


class AssetTest(unittest.TestCase):
    def test_generated_formats_and_scene(self):
        _,scene=unity_worker.parse_response(json.dumps(example()))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'Generated'
            procedural_assets.write(scene['assets'],path)
            self.assertEqual((path/'Jewel.png').read_bytes()[:8],b'\x89PNG\r\n\x1a\n')
            with wave.open(str(path/'Pickup.wav'),'rb') as sound:
                self.assertEqual(sound.getframerate(),22050)
                self.assertEqual(sound.getnframes(),4410)
            script=unity_worker.scene_builder(scene)
            self.assertIn('FactoryGenerated/Jewel.png',script)
            self.assertIn('FactoryGenerated/Shine.anim',script)
            self.assertIn('AddComponent<Animation>()',script)
            with self.assertRaises(ValueError):
                procedural_assets.write(scene['assets'],path)

    def test_invalid_assets_fail(self):
        for field,value in [('name','../escape'),('shape','unknown'),('color','#xyzxyz')]:
            data=example()
            data['scene']['assets']['sprites'][0][field]=value
            with self.assertRaises(ValueError): unity_worker.parse_response(json.dumps(data))
        data=example()
        data['scene']['assets']['sounds'][0]['duration']=float('nan')
        with self.assertRaises(ValueError): unity_worker.parse_response(json.dumps(data))
        data=example()
        data['scene']['assets']['animations'][0]['target']='Missing'
        with self.assertRaises(ValueError): unity_worker.parse_response(json.dumps(data))
