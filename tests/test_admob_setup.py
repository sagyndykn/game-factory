import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import unity_worker


class AdSetupTest(unittest.TestCase):
    def test_package_added_only_to_temporary_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); source=root/'source'; card=root/'card'; card.mkdir()
            for name in ('Assets','Packages','ProjectSettings'):
                (source/name).mkdir(parents=True)
            manifest=source/'Packages'/'manifest.json'
            manifest.write_text('{"dependencies":{}}',encoding='utf8')
            class Process:
                returncode=0
                def __init__(self,args,**kwargs):
                    log=Path(args[args.index('-logFile')+1]);log.write_text('ok')
                    assembly=log.parent/'Library'/'ScriptAssemblies'/'Assembly-CSharp.dll'
                    assembly.parent.mkdir(parents=True)
                    assembly.write_bytes(b'fixture')
                def __enter__(self): return self
                def __exit__(self,*args): pass
                def poll(self): return 0
                def kill(self): pass
            info={'path':str(source),'version':'6000.6.11f1','admob_test':True}
            with patch.object(unity_worker,'editor',return_value=Path('Unity')), \
                 patch.object(unity_worker.subprocess,'Popen',Process), \
                 patch('writer_windows.lifetime',return_value=nullcontext()):
                dest,_=unity_worker.build(card,1,'[RuntimeInitializeOnLoadMethod] static void X() {}',info,lambda:True)
            self.assertEqual(json.loads(manifest.read_text())['dependencies'],{})
            configured=json.loads((dest/'Packages'/'manifest.json').read_text())
            self.assertEqual(configured['dependencies']['com.google.ads.mobile'],'11.7.0')
            self.assertTrue((dest/'Assets/GameFactory/FactoryRewardedAds.cs').is_file())
