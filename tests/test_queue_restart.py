"""Exercise the real HTTP queue across process death, with an isolated games directory."""
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import factory
import pipeline

SERVER = """
import sys
from pathlib import Path
import dashboard.server as s
s.GAMES = Path(sys.argv[1])
server = s.ThreadingHTTPServer(('127.0.0.1',0), s.Handler)
print(server.server_port, flush=True)
server.serve_forever()
"""


class RestartTest(unittest.TestCase):
    def test_handoff_restart_and_stale_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'demo'
            factory.initialize(p, 'Demo', quiet=True)
            pipeline.create(p)
            (p / 'brief.md').write_text('Three lanes. Replay in one tap.', encoding='utf8')
            def start():
                self.server = subprocess.Popen([sys.executable,'-c',SERVER,tmp], cwd=factory.ROOT,
                                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                self.base = 'http://127.0.0.1:'+self.server.stdout.readline().strip()
                self.token = request('session')['token']
            def stop():
                self.server.kill()
                self.server.wait(timeout=10)
                self.server.stdout.close()
            def request(path, payload=None):
                headers = {'Host':'127.0.0.1:8765'}
                body = None
                if payload is not None:
                    headers.update({'Content-Type':'application/json','X-Factory-Token':self.token})
                    body = json.dumps({'id':'demo',**payload}).encode()
                with urlopen(Request(self.base+'/api/'+path, body, headers),timeout=10) as response:
                    return json.load(response)
            def claim(_):
                try: return request('queue/claim',{'task':'scope'})['attempt']
                except HTTPError as e: return e.code
            start()
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    self.assertCountEqual(pool.map(claim,range(2)), [1,400])
            finally: stop()
            start()
            try:
                self.assertEqual(claim(None),400)
                request('queue/finish',{'task':'scope','attempt':1,'summary':'Approved brief'})
                self.assertEqual(request('queue/local',{})['tasks'][1]['status'],'failed')  # empty template
                assignment = request('queue/claim',{'task':'design','attempt':1})
                self.assertEqual(assignment['attempt'],2)
                upstream = assignment['inputs'][0]
                self.assertEqual((p/upstream['result']).read_text(), 'Three lanes. Replay in one tap.')
                (p/'design.md').write_text('Use one tap to replay.', encoding='utf8')
                with self.assertRaises(HTTPError):
                    request('queue/finish',{'task':'design','attempt':1,'summary':'Late result'})
                request('queue/finish',{'task':'design','attempt':2,'summary':'Rules ready'})
            finally: stop()
            start()
            try:
                tasks = request('plan?id=demo')['tasks']
                self.assertEqual(request('queue/local',{})['tasks'],tasks)
                self.assertEqual(request('office-queue')['tasks'],[dict(t,project='demo') for t in tasks])
                self.assertEqual(tasks[3]['inputs'][0]['result'],'handoffs/design-2.md')
                self.assertEqual(len(list((p/'handoffs').glob('*.md'))),2)
            finally: stop()


if __name__ == '__main__': unittest.main()
