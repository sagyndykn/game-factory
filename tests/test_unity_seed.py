import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import factory
import unity_project
import unity_seed


class SeedTest(unittest.TestCase):
    def test_create_and_duplicate_request(self):
        with tempfile.TemporaryDirectory() as folder:
            card=Path(folder)/'card'
            factory.initialize(card,'Game',quiet=True)
            started=threading.Event()
            proceed=threading.Event()
            class Process:
                def __init__(self,args,**kwargs):
                    self.path=Path(args[args.index('-projectPath')+1])
                def __enter__(self): return self
                def __exit__(self,*args): return False
                def wait(self,timeout):
                    started.set()
                    proceed.wait(3)
                    for name in ('Assets/Scenes','Assets/Resources'):
                        (self.path/name).mkdir(parents=True)
                    (self.path/'Assets/Scenes/Main.unity').write_text('scene')
                    (self.path/'Assets/Resources/FactorySquare.png').write_bytes(b'png')
                    return 0
                def poll(self): return 0
                def kill(self): pass
            with patch.object(unity_seed,'editors',return_value=['6000.6.11f1']), \
                 patch.object(unity_seed.unity_worker,'editor',return_value=Path('Unity')), \
                 patch.object(unity_seed.subprocess,'Popen',Process), \
                 patch('writer_windows.lifetime',return_value=nullcontext()):
                try:
                    unity_seed.start(card,'6000.6.11f1',False)
                    self.assertTrue(started.wait(3))
                    with self.assertRaises(ValueError):
                        unity_seed.start(card,'6000.6.11f1',False)
                finally:
                    proceed.set()
                for _ in range(200):
                    result=unity_seed.latest(card)
                    if result['status'] != 'running': break
                    time.sleep(.02)
                self.assertEqual(result['status'],'completed',result)
                info=unity_project.inspect(card)
                self.assertTrue(info['generated'])
                self.assertTrue((Path(info['path'])/'Assets/Scenes/Main.unity').is_file())
                with self.assertRaises(ValueError):
                    unity_seed.start(card,'6000.6.11f1',False)
    def test_restart_marks_incomplete_attempt(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as folder:
            card=Path(folder)/'card'
            factory.initialize(card,'Game',quiet=True)
            with closing(unity_seed.connect(card)) as db, db:
                db.execute("INSERT INTO seeds VALUES('a','running',NULL,'6000.6.11f1')")
            unity_seed.recover(card)
            self.assertEqual(unity_seed.latest(card)['status'],'failed')
