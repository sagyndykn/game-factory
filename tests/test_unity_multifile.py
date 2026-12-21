import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext

import unity_worker


class MultiFileTest(unittest.TestCase):
    def test_validate_and_reject_unsafe_paths(self):
        good = json.dumps({'files':[{'path':'FactoryGame.cs','content':'[RuntimeInitializeOnLoadMethod] void X() {}'},
                                    {'path':'Board.cs','content':'class Board {}'}]})
        self.assertEqual(set(unity_worker.files_from_response(good)),{'FactoryGame.cs','Board.cs'})
        for name in ('../Bad.cs','FactoryTelemetry.cs','sub/Bad.cs','board.cs'):
            unsafe = json.dumps({'files':[{'path':'FactoryGame.cs','content':'RuntimeInitializeOnLoadMethod'},
                                          {'path':'Board.cs','content':'class Board {}'},
                                          {'path':name,'content':'class Evil {}'}]})
            with self.assertRaises(ValueError): unity_worker.files_from_response(unsafe)

    def test_scene_specification_is_bounded(self):
        payload={'files':[{'path':'FactoryGame.cs','content':'RuntimeInitializeOnLoadMethod'}],
                 'scene':{'background':'#132a45','objects':[{'name':'Tile','x':0,'y':1,'scale':1,'color':'#FFAA00'}]}}
        files,scene=unity_worker.parse_response(json.dumps(payload))
        self.assertEqual(scene['objects'][0]['name'],'Tile')
        self.assertIn('GameObject("Tile")',unity_worker.scene_builder(scene))
        payload['scene']['objects'][0]['name']='Bad"); System.Exit(0)'
        with self.assertRaises(ValueError): unity_worker.parse_response(json.dumps(payload))
        payload['scene']['objects'][0]['name']='Tile'
        payload['scene']['objects'][0]['x']=float('nan')
        with self.assertRaises(ValueError): unity_worker.parse_response(json.dumps(payload))

    def test_multiple_files_written_in_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source';card=root/'card';card.mkdir()
            for name in ('Assets','Packages','ProjectSettings'): (source/name).mkdir(parents=True)
            (source/'Packages'/'manifest.json').write_text('{"dependencies":{}}')
            class Proc:
                returncode=0
                def __init__(self,args,**kwargs):
                    log=Path(args[args.index('-logFile')+1]);log.write_text('ok')
                    assembly=log.parent/'Library'/'ScriptAssemblies'/'Assembly-CSharp.dll'
                    assembly.parent.mkdir(parents=True);assembly.write_bytes(b'fixture')
                def __enter__(self): return self
                def __exit__(self,*args): pass
                def poll(self): return 0
                def kill(self): pass
            contents=json.dumps({'files':[{'path':'FactoryGame.cs','content':'RuntimeInitializeOnLoadMethod'},
                                           {'path':'Board.cs','content':'class Board {}'}]})
            with patch.object(unity_worker,'editor',return_value=Path('Unity')), \
                 patch.object(unity_worker.subprocess,'Popen',Proc), \
                 patch('writer_windows.lifetime',return_value=nullcontext()):
                result,_=unity_worker.build(card,1,contents,{'path':str(source),'version':'6'},lambda:True)
            self.assertTrue((result/'Assets/GameFactory/Board.cs').is_file())
            self.assertFalse((source/'Assets/GameFactory').exists())
