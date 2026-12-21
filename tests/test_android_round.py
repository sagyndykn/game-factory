import json
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import android_round
import factory


class RoundTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.card = Path(self.temp.name)/'card'
        factory.initialize(self.card,'Test',quiet=True)
        self.scenario = {'steps':[
            {'x':.5,'y':.7,'expect':'START'},
            {'x':.2,'y':.5,'expect':'FINISH'},
            {'x':.5,'y':.8,'expect':'REPLAY'}]}
        (self.card/'round-test.json').write_text(json.dumps(self.scenario))
        with closing(android_round.database(self.card)) as db, db:
            db.execute("INSERT INTO builds(id,prototype,status,package,device_status) VALUES('1234567890abcdef',1,'completed','com.gamefactory.test','completed')")

    def test_invalid_order_and_coordinates(self):
        self.scenario['steps'][0]['x'] = 1.2
        (self.card/'round-test.json').write_text(json.dumps(self.scenario))
        with self.assertRaises(ValueError): android_round.scenario(self.card)
        self.scenario['steps'][0]['x'] = .5
        self.scenario['steps'].reverse()
        (self.card/'round-test.json').write_text(json.dumps(self.scenario))
        with self.assertRaises(ValueError): android_round.scenario(self.card)

    def run_round(self, sequence):
        events = []
        def fake(cmd,**kwargs):
            if cmd[-1]=='devices': value='List of devices attached\nserial\tdevice\n'
            elif 'size' in cmd: value='Physical size: 1080x1920'
            elif 'date' in cmd: value='12-21 12:00:00.000'
            elif 'monkey' in cmd: value='Events injected: 1'
            elif 'pidof' in cmd: value='123'
            elif 'window' in cmd: value='mCurrentFocus=Window com.gamefactory.test/.Main'
            elif 'tap' in cmd:
                events.append(sequence[len(events)])
                value=''
            elif 'logcat' in cmd: value='\n'.join('GF_ROUND:'+x for x in events)
            else: value=''
            return SimpleNamespace(stdout=value,returncode=0)
        with patch.object(android_round.unity_android,'adb_for',return_value='adb'), \
             patch.object(android_round.subprocess,'run',side_effect=fake):
            android_round.start(self.card)
            for _ in range(250):
                row=android_round.latest(self.card)
                if row['status']!='running': return row
                time.sleep(.02)
            self.fail('round test did not finish')

    def test_round_and_replay(self):
        result=self.run_round(['START','FINISH','REPLAY'])
        self.assertEqual(result['status'],'completed')
        self.assertIn('REPLAY',result['message'])

    def test_wrong_order_is_failure(self):
        result=self.run_round(['START','REPLAY','FINISH'])
        self.assertEqual(result['status'],'failed')
        self.assertIn('FINISH',result['message'])
    def test_scenario_from_current_build(self):
        (self.card/'round-test.json').unlink()
        source = self.card/'android-builds'/'1234567890abcdef'/'project'/'Assets'/'GameFactory'/'FactoryGame.cs'
        source.parent.mkdir(parents=True)
        source.write_text('// GF_SCENARIO: '+json.dumps(self.scenario)+'\nclass FactoryGame {}',encoding='utf8')
        build=android_round.unity_android.latest(self.card)
        self.assertEqual([step[2] for step in android_round.scenario(self.card,build)],['START','FINISH','REPLAY'])
        source.write_text('// no scenario\n',encoding='utf8')
        with self.assertRaises(ValueError): android_round.scenario(self.card,build)
