import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import factory
import pipeline
import unity_quality


class QualityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.card = Path(self.tmp.name) / 'card'
        factory.initialize(self.card, 'Test', quiet=True)
        pipeline.create(self.card)
        for task in ('scope','design'):
            pipeline.complete(self.card, task, 'done')
        pipeline.claim(self.card, 'prototype')
        (self.card/'prototype.md').write_text('built', encoding='utf8')
        pipeline.finish(self.card, 'prototype', 1, 'built')
        unity = self.card/'unity-attempts'/'1'
        (unity/'ProjectSettings').mkdir(parents=True)
        (unity/'ProjectSettings'/'ProjectVersion.txt').write_text('m_EditorVersion: 6000.6.11f1')
        (unity/'Assets'/'GameFactory').mkdir(parents=True)
        (unity/'Assets'/'GameFactory'/'FactoryGame.cs').write_text('source')

    def wait(self):
        for _ in range(200):
            task = next(t for t in pipeline.describe(pipeline.load(self.card)) if t['id']=='quality')
            if task['status'] != 'running':
                return task
            time.sleep(.02)
        self.fail('Test worker did not finish')

    def execute(self, xml):
        class Proc:
            returncode = 0
            def __init__(self, args, **kwargs):
                Path(args[args.index('-testResults')+1]).write_text(xml, encoding='utf8')
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def poll(self): return 0
            def kill(self): pass
        # Use a null context for the fake process on Windows.
        from contextlib import nullcontext
        with patch.object(unity_quality.unity_worker,'editor',return_value=Path('Unity')), \
             patch.object(unity_quality.subprocess,'Popen',Proc), \
             patch('writer_windows.lifetime',return_value=nullcontext()):
            result = unity_quality.start(self.card, 0)
            self.assertEqual(result['attempt'],1)
            return self.wait()

    def test_pass_handoff(self):
        row = self.execute('<test-run result="Passed" total="1" passed="1" failed="0"/>')
        self.assertEqual(row['status'],'completed')
        self.assertIn('EditMode', (self.card/row['result']).read_text(encoding='utf8'))
        self.assertEqual(next(t for t in pipeline.describe(pipeline.load(self.card)) if t['id']=='playtest')['status'],'ready')

    def test_empty_suite_fails(self):
        row = self.execute('<test-run result="Passed" total="0" passed="0" failed="0"/>')
        self.assertEqual(row['status'],'failed')
        self.assertEqual(next(t for t in pipeline.describe(pipeline.load(self.card)) if t['id']=='playtest')['status'],'waiting')
