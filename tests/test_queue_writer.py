"""Test the paid boundary through the same loopback endpoints as the dashboard."""
import json
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import dashboard.server as server
import factory
import pipeline
import queue_writer


class WriterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / 'pilot'
        factory.initialize(self.project, 'Pilot', quiet=True)
        pipeline.create(self.project)
        self.doc = self.project / 'brief.md'
        self.doc.write_text('Игрок выбирает один цвет.', encoding='utf8')
        for mocked in [patch.object(server,'GAMES',self.project.parent),
                       patch.object(queue_writer,'budget',return_value=5),
                       patch.object(queue_writer,'executable',return_value=Path(sys.executable))]:
            mocked.start()
            self.addCleanup(mocked.stop)
        self.http = server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        threading.Thread(target=self.http.serve_forever,daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def send(self, endpoint, **fields):
        req = Request(f'http://127.0.0.1:{self.http.server_port}/api/queue/'+endpoint,
                      json.dumps(dict(id='pilot', **fields)).encode(),
                      headers={'Host':'127.0.0.1:8765','X-Factory-Token':server.TOKEN,'Content-Type':'application/json'})
        try:
            with urlopen(req,timeout=5) as res:
                return res.status,json.load(res)
        except HTTPError as exc:
            return exc.code,json.load(exc)

    def until(self, task, state):
        for _ in range(100):
            row = next(t for t in pipeline.describe(pipeline.load(self.project)) if t['id']==task)
            if row['status']==state:
                return row
            time.sleep(.02)
        self.fail('Task did not reach '+state)

    def test_single_consent_one_run_and_handoff(self):
        with patch.object(queue_writer,'invoke',return_value='# Карточка\nИгрок сопоставляет цвета.') as invoke:
            code,preview = self.send('preview',task='scope')
            self.assertEqual(code,200)
            self.assertIn('один цвет',preview['prompt'])
            self.assertEqual(self.send('execute',task='scope',ticket=preview['ticket'])[0],400)
            with patch.object(queue_writer,'budget',return_value=None):
                self.assertEqual(self.send('execute',task='scope',approved=True,ticket=preview['ticket'])[0],400)
            invoke.assert_not_called()
            def launch(_):
                return self.send('execute',task='scope',approved=True,ticket=preview['ticket'])[0]
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(pool.map(launch,range(2)),[202,400])
            row = self.until('scope','completed')
            self.assertEqual((self.project/row['result']).read_bytes(), self.doc.read_bytes())
            code,second = self.send('preview',task='design')
            self.assertEqual(code,200)
            self.assertIn('сопоставляет цвета',second['prompt'])
            self.assertEqual(self.send('execute',task='design',approved=True,ticket=preview['ticket'])[0],400)
            invoke.assert_called_once()

    def test_stale_preview_failure_and_retry(self):
        with patch.object(queue_writer,'invoke',side_effect=ValueError('CLI unavailable')) as invoke:
            _,prev = self.send('preview',task='scope')
            self.doc.write_text('Changed',encoding='utf8')
            self.assertEqual(self.send('execute',task='scope',approved=True,ticket=prev['ticket'])[0],400)
            invoke.assert_not_called()
            _,prev = self.send('preview',task='scope')
            self.assertEqual(self.send('execute',task='scope',approved=True,ticket=prev['ticket'])[0],202)
            row = self.until('scope','failed')
            self.assertIsNone(row['result'])
            self.assertEqual(self.doc.read_text(encoding='utf8'),'Changed')
            self.assertEqual(self.send('execute',task='scope',approved=True,ticket=prev['ticket'])[0],400)
            self.assertEqual(self.send('preview',task='release')[0],400)
            invoke.assert_called_once()
    def test_transport_reads_utf8_result_and_cancels(self):
        import subprocess
        process = subprocess.Popen
        script = """import pathlib,sys,json
data = sys.stdin.buffer.read()
target = pathlib.Path(sys.argv[sys.argv.index('-o')+1])
target.write_text(json.dumps(dict(status='ready',document=data.decode('utf8'))),encoding='utf8')
"""
        def offline(args, **kwargs):
            self.assertIn('--ignore-user-config',args)
            self.assertIn('read-only',args)
            self.assertNotIn('--oss',args)
            return process([sys.executable,'-c',script,*args[1:]],**kwargs)
        with patch.object(queue_writer.subprocess,'Popen',side_effect=offline):
            self.assertEqual(queue_writer.invoke('offline','Готовый документ',lambda: True),'Готовый документ\n')
            script = "import sys,time; sys.stdin.buffer.read(); time.sleep(15)"
            with self.assertRaisesRegex(ValueError,'остановлена'):
                queue_writer.invoke('offline','task',lambda: False)
    def test_prototype_consent_and_handoff(self):
        pipeline.complete(self.project,'scope','brief done')
        pipeline.complete(self.project,'design','design done')
        info = {'path':str(self.project.parent/'unity'), 'version':'6000.6.11f1', 'manifest_sha256':'a'}
        unity = Path(info['path'])
        unity.mkdir()
        log = unity/'compile.log'
        with patch.object(queue_writer.unity_worker,'prepare',return_value=info), \
             patch.object(queue_writer.unity_worker,'build',return_value=(unity,log)) as build, \
             patch.object(queue_writer,'invoke',return_value='[RuntimeInitializeOnLoadMethod] void Start() {}') as invoke:
            code, preview = self.send('preview',task='prototype')
            self.assertEqual(code,200)
            self.assertEqual(self.send('execute',task='prototype',ticket=preview['ticket'])[0],400)
            invoke.assert_not_called()
            self.assertEqual(self.send('execute',task='prototype',ticket=preview['ticket'],approved=True)[0],202)
            self.until('prototype','completed')
            result = next(t for t in pipeline.describe(pipeline.load(self.project)) if t['id']=='quality')
            self.assertEqual(result['status'],'ready')
            report = (self.project/result['inputs'][0]['result']).read_text(encoding='utf8')
            self.assertIn(str(unity.resolve()),report)
            self.assertIn('ожидает тестировщика',report)
            build.assert_called_once()
    def test_failed_compile_keeps_quality_waiting(self):
        pipeline.complete(self.project,'scope','brief done')
        pipeline.complete(self.project,'design','design done')
        info = {'path':str(self.project.parent/'unity'), 'version':'6000.6.11f1','manifest_sha256':'a'}
        with patch.object(queue_writer.unity_worker,'prepare',return_value=info), \
             patch.object(queue_writer.unity_worker,'build',side_effect=ValueError('compile failed')), \
             patch.object(queue_writer,'invoke',return_value='bad code'):
            _, preview = self.send('preview',task='prototype')
            self.assertEqual(self.send('execute',task='prototype',ticket=preview['ticket'],approved=True)[0],202)
            self.until('prototype','failed')
            quality = next(t for t in pipeline.describe(pipeline.load(self.project)) if t['id']=='quality')
            self.assertEqual(quality['status'],'waiting')
    def test_repair_after_failed_quality_requires_new_consent(self):
        pipeline.complete(self.project,'scope','brief done')
        pipeline.complete(self.project,'design','design done')
        pipeline.claim(self.project,'prototype')
        (self.project/'prototype.md').write_text('first prototype',encoding='utf8')
        pipeline.finish(self.project,'prototype',1,'first build')
        folder=self.project/'unity-attempts'/'1'/'Assets'/'GameFactory'
        folder.mkdir(parents=True)
        (folder/'FactoryGame.cs').write_text('RuntimeInitializeOnLoadMethod old',encoding='utf8')
        pipeline.claim(self.project,'quality')
        pipeline.finish(self.project,'quality',1,'Board expected 2; got 1',failure=True)
        info={'path':str(self.project.parent/'unity'),'version':'6000.6.11f1','manifest_sha256':'x'}
        result=self.project.parent/'copy'; result.mkdir()
        generated=json.dumps({'files':[{'path':'FactoryGame.cs','content':'RuntimeInitializeOnLoadMethod fixed'},
                                       {'path':'Board.cs','content':'class Board {}'}]})
        with patch.object(queue_writer.unity_worker,'prepare',return_value=info), \
             patch.object(queue_writer.unity_worker,'build',return_value=(result,result/'log')) as build, \
             patch.object(queue_writer,'invoke',return_value=generated) as invoke:
            status,preview=self.send('preview',task='prototype')
            self.assertEqual(status,200)
            self.assertIn('Board expected 2',preview['prompt'])
            self.assertIn('RuntimeInitializeOnLoadMethod old',preview['prompt'])
            self.assertEqual(self.send('execute',task='prototype',ticket=preview['ticket'])[0],400)
            invoke.assert_not_called()
            self.assertEqual(self.send('execute',task='prototype',ticket=preview['ticket'],approved=True)[0],202)
            updated=self.until('prototype','completed')
            self.assertEqual(updated['attempt'],2)
            quality=next(t for t in pipeline.describe(pipeline.load(self.project)) if t['id']=='quality')
            self.assertEqual(quality['status'],'ready')
            self.assertEqual(quality['inputs'][0]['result'],'handoffs/prototype-2.md')
            assignment=pipeline.claim(self.project,'quality',quality['attempt'])
            self.assertEqual(assignment['attempt'],2)
            self.assertEqual(assignment['inputs'][0]['result'],'handoffs/prototype-2.md')
            self.assertEqual(self.send('execute',task='prototype',ticket=preview['ticket'],approved=True)[0],400)
            build.assert_called_once()
    def test_generated_project_requires_assets_and_passes_spec(self):
        pipeline.complete(self.project,'scope','brief done')
        pipeline.complete(self.project,'design','design done')
        unity=self.project.parent/'unity'; unity.mkdir()
        info={'path':str(unity),'version':'6000.6.11f1','manifest_sha256':'a','generated':True}
        generated=json.dumps({'files':[{'path':'FactoryGame.cs','content':'RuntimeInitializeOnLoadMethod'}],
            'scene':{'background':'#112233','objects':[{'name':'Gem','x':0,'y':0,'scale':1,'color':'#FFFFFF','sprite':'Tile'}],
            'assets':{'sprites':[{'name':'Tile','shape':'circle','color':'#FF0000'}],
                      'animations':[{'name':'Pulse','target':'Gem','preset':'pulse'}],
                      'sounds':[{'name':'Chime','frequency':440,'duration':0.2}]}}})
        with patch.object(queue_writer.unity_worker,'prepare',return_value=info), \
             patch.object(queue_writer.unity_worker,'build',return_value=(unity,unity/'log')) as build, \
             patch.object(queue_writer,'invoke',return_value=generated):
            _,preview=self.send('preview',task='prototype')
            self.assertEqual(self.send('execute',task='prototype',ticket=preview['ticket'],approved=True)[0],202)
            self.until('prototype','completed')
            self.assertEqual(build.call_args.args[2],generated)
            quality=next(t for t in pipeline.describe(pipeline.load(self.project)) if t['id']=='quality')
            self.assertEqual(quality['status'],'ready')
            self.assertIn('FactoryGenerated', (self.project/quality['inputs'][0]['result']).read_text(encoding='utf8'))
