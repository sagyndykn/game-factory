import tempfile
import time
import unittest
import zipfile
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import factory
import pipeline
import unity_android


class AndroidTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.card = Path(self.temp.name)/'game'
        factory.initialize(self.card, 'Test', quiet=True)
        pipeline.create(self.card)
        for task in ('scope','design'):
            pipeline.complete(self.card,task,'done')
        pipeline.claim(self.card,'prototype')
        (self.card/'prototype.md').write_text('built',encoding='utf8')
        pipeline.finish(self.card,'prototype',1,'built')
        pipeline.complete(self.card,'quality','tested')
        unity = self.card/'unity-attempts'/'1'
        for name in ('Assets/GameFactory','Packages','ProjectSettings'):
            (unity/name).mkdir(parents=True)
        (unity/'Assets/GameFactory/FactoryGame.cs').write_text('test')
        (unity/'ProjectSettings/ProjectVersion.txt').write_text('m_EditorVersion: 6000.6.11f1')

    def wait(self):
        for _ in range(200):
            row = unity_android.latest(self.card)
            if row and row['status'] != 'running':
                return row
            time.sleep(.02)
        self.fail('build not finished')

    def build_process(self, fail=False):
        class Proc:
            def __init__(self, args, **kwargs):
                self.args = args
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def wait(self, timeout):
                if not fail:
                    with zipfile.ZipFile(self.args[self.args.index('-factoryOutput')+1], 'w') as apk:
                        apk.writestr('AndroidManifest.xml', b'fixture')
                return 1 if fail else 0
            def poll(self): return 0
            def kill(self): pass
        return Proc

    def test_build_and_no_devices(self):
        def fake(cmd,**kwargs):
            if '-factoryOutput' in cmd:
                with zipfile.ZipFile(cmd[cmd.index('-factoryOutput')+1], 'w') as apk:
                    apk.writestr('AndroidManifest.xml', b'fixture')
                return SimpleNamespace(returncode=0)
            return SimpleNamespace(stdout='List of devices attached\n',returncode=0)
        with patch.object(unity_android.unity_worker,'editor',return_value=Path(self.temp.name)/'Unity.exe'), \
             patch.object(Path,'is_dir',return_value=True), \
             patch.object(unity_android.subprocess,'Popen',self.build_process()), \
             patch('writer_windows.lifetime',return_value=nullcontext()), \
             patch.object(unity_android.subprocess,'run',side_effect=fake), \
             patch.object(unity_android,'adb_for',return_value='adb'):
            unity_android.start(self.card)
            row = self.wait()
            self.assertEqual(row['status'],'completed')
            self.assertTrue((self.card/row['apk']).is_file())
            with self.assertRaisesRegex(ValueError,'устройство'):
                unity_android.check_device(self.card)
            self.assertIsNone(unity_android.latest(self.card)['device_status'])

    def test_build_error_has_no_apk(self):
        import subprocess
        with patch.object(unity_android.unity_worker,'editor',return_value=Path(self.temp.name)/'Unity.exe'), \
             patch.object(Path,'is_dir',return_value=True), \
             patch.object(unity_android.subprocess,'Popen',self.build_process(fail=True)), \
             patch('writer_windows.lifetime',return_value=nullcontext()):
            unity_android.start(self.card)
            row = self.wait()
            self.assertEqual(row['status'],'failed')
            self.assertIsNone(row['apk'])

    def test_restart_marks_interrupted_build(self):
        from contextlib import closing
        with closing(unity_android.connection(self.card)) as db, db:
            db.execute("INSERT INTO builds(id,prototype,status,package) VALUES('fixture',1,'running','com.example.fixture')")
        unity_android.recover(self.card)
        self.assertEqual(unity_android.latest(self.card)['status'], 'failed')
    def test_device_install_uses_unique_package(self):
        calls = []
        def fake(cmd, **kwargs):
            calls.append(cmd)
            if '-factoryOutput' in cmd:
                with zipfile.ZipFile(cmd[cmd.index('-factoryOutput')+1], 'w') as apk:
                    apk.writestr('AndroidManifest.xml', b'fixture')
                return SimpleNamespace(stdout='',returncode=0)
            if cmd[-1] == 'devices':
                return SimpleNamespace(stdout='List of devices attached\nserial\tdevice\n',returncode=0)
            if 'monkey' in cmd:
                return SimpleNamespace(stdout='Events injected: 1\n',returncode=0)
            if 'pidof' in cmd:
                return SimpleNamespace(stdout='1234',returncode=0)
            return SimpleNamespace(stdout='Success',returncode=0)
        with patch.object(unity_android.unity_worker,'editor',return_value=Path(self.temp.name)/'Unity.exe'), \
             patch.object(Path,'is_dir',return_value=True), \
             patch.object(unity_android.subprocess,'Popen',self.build_process()), \
             patch('writer_windows.lifetime',return_value=nullcontext()), \
             patch.object(unity_android.subprocess,'run',side_effect=fake), \
             patch.object(unity_android,'adb_for',return_value='adb'):
            unity_android.start(self.card)
            build = self.wait()
            unity_android.check_device(self.card)
            for _ in range(200):
                result = unity_android.latest(self.card)
                if result['device_status'] != 'running':
                    break
                time.sleep(.02)
            self.assertEqual(result['device_status'],'completed')
            self.assertTrue(any('install' in call and '-r' not in call for call in calls))
            self.assertTrue(any(build['package'] in call for call in calls if 'monkey' in call))
