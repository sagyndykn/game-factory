import json
import tempfile
import unittest
from pathlib import Path

import factory
import pipeline


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'game'
        factory.initialize(self.project, 'Test', quiet=True)
        pipeline.create(self.project)

    def statuses(self):
        return {t['id']: t['status'] for t in pipeline.describe(pipeline.load(self.project))}

    def test_dependency_and_evidence(self):
        self.assertEqual(self.statuses()['scope'], 'ready')
        self.assertEqual(self.statuses()['design'], 'waiting')
        with self.assertRaises(ValueError): pipeline.complete(self.project, 'design', 'unearned')
        with self.assertRaises(ValueError): pipeline.complete(self.project, 'scope', ' ')
        pipeline.complete(self.project, 'scope', 'scope reviewed')
        self.assertEqual(self.statuses()['scope'], 'completed')
        self.assertEqual(self.statuses()['design'], 'ready')
        self.assertEqual(self.statuses()['monetization'], 'ready')
        self.assertEqual(self.statuses()['prototype'], 'waiting')
        with self.assertRaises(ValueError): pipeline.complete(self.project, 'scope', 'again')

    def test_human_release_and_no_overwrite(self):
        for task in ('scope', 'design', 'monetization', 'prototype', 'quality', 'playtest', 'decision'):
            pipeline.complete(self.project, task, 'recorded')
        self.assertEqual(self.statuses()['release'], 'ready')
        with self.assertRaises(ValueError): pipeline.complete(self.project, 'release', 'auto')
        with self.assertRaises(ValueError): pipeline.create(self.project)
        self.assertEqual(self.statuses()['decision'], 'completed')

    def test_invalid_plan_rejected(self):
        path = self.project / 'pipeline.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['tasks'][1]['depends_on'] = []
        path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError): pipeline.load(self.project)

    def test_import_preserves_old_completion_once(self):
        path = self.project / 'pipeline.json'
        old = json.loads(path.read_text(encoding='utf-8'))
        old['tasks'][0].update(evidence='Original brief', completed_at='2026-01-01T12:00:00Z')
        path.write_text(json.dumps(old), encoding='utf-8')
        first = pipeline.describe(pipeline.load(self.project))
        self.assertEqual(first[0]['completed_at'], '2026-01-01T12:00:00Z')
        self.assertEqual(first[1]['inputs'][0]['summary'], 'Original brief')
        old['tasks'][0]['evidence'] = 'Changed after import'
        path.write_text(json.dumps(old), encoding='utf-8')
        self.assertEqual(pipeline.describe(pipeline.load(self.project)), first)


if __name__ == '__main__': unittest.main()
