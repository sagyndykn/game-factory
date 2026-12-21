import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import device_events
import factory


def row(session,seq,name):
    return {'session':session,'sequence':seq,'time':'2026-01-01T12:00:00Z','name':name}


class DeviceEventsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)/'game'
        factory.initialize(self.project,'Test',quiet=True)
        self.build = {'id':'0123456789abcdef','package':'com.gamefactory.test.p0123456789abcdef',
                      'status':'completed','device_status':'completed'}

    def test_summarize_deduplicates_and_keeps_revenue_unknown(self):
        session = 'a'*32
        values = [row(session,1,'round_start'),row(session,2,'reward_offered'),
                  row(session,3,'reward_accepted'),row(session,3,'reward_accepted')]
        raw = ('\n'.join(json.dumps(x) for x in values)).encode()
        report = device_events.summarize(raw)
        self.assertEqual(report['sessions'],1)
        self.assertEqual(report['records'],3)
        self.assertEqual(report['events']['reward_accepted'],1)
        self.assertIsNone(report['revenue'])
        ad = device_events.summarize((json.dumps(row(session,4,'ad_impression'))+'\n'+json.dumps(row(session,5,'ad_paid_test'))).encode())
        self.assertEqual(ad['events']['ad_impression'],1)
        self.assertIsNone(ad['revenue'])

    def test_invalid_and_conflicting_records_fail(self):
        bad = row('a'*32,1,'round_start')
        other = row('a'*32,1,'round_finish')
        with self.assertRaises(ValueError):
            device_events.summarize((json.dumps(bad)+'\n'+json.dumps(other)).encode())
        with self.assertRaises(ValueError):
            device_events.summarize(b'garbage')
        with self.assertRaises(ValueError):
            device_events.summarize(b'x'*1000001)

    def test_collect_uses_debug_package_and_saves_aggregate(self):
        payload = (json.dumps(row('b'*32,1,'round_start'))+'\n').encode()
        calls = []
        def run(args,**kwargs):
            calls.append(args)
            if args[-1] == 'devices':
                return SimpleNamespace(stdout='List of devices attached\nserial\tdevice\n')
            return SimpleNamespace(stdout=payload)
        with patch.object(device_events.unity_android,'latest',return_value=self.build), \
             patch.object(device_events.unity_android,'adb_for',return_value='adb'), \
             patch.object(device_events.subprocess,'run',side_effect=run):
            data=device_events.collect(self.project)
            self.assertEqual(data['events']['round_start'],1)
            self.assertEqual(device_events.latest(self.project),data)
            self.assertIn('run-as',calls[1])
            self.assertNotIn('serial',json.dumps(data))
