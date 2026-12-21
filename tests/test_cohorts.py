import tempfile
import unittest
from pathlib import Path

import cohorts
import factory


def sample():
    return dict(build='v1',country='KZ',channel='organic',currency='KZT',
                cohort_date='2020-01-01',observation_days=7,
                started=20,finished=15,replayed=8,d1_eligible=10,d1_returned=4,
                net_revenue=None,acquisition_cost=0,other_cost=None)


class CohortTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project=Path(self.temp.name)/'game'
        factory.initialize(self.project,'Game',quiet=True)

    def test_ratios_unknowns_and_history(self):
        result=cohorts.save(self.project,sample())
        self.assertEqual(result['metrics']['completion']['percent'],75)
        self.assertEqual(result['metrics']['replay']['percent'],40)
        self.assertEqual(result['metrics']['d1']['denominator'],10)
        self.assertIsNone(result['metrics']['result'])
        updated=sample(); updated.update(net_revenue=1200,other_cost=300)
        next_entry=cohorts.save(self.project,updated)
        self.assertEqual(next_entry['metrics']['result'],900)
        self.assertEqual(cohorts.latest(self.project)['id'],next_entry['id'])
        self.assertNotEqual(result['id'],next_entry['id'])

    def test_impossible_counts_and_invalid_cost(self):
        data=sample(); data['replayed']=21
        with self.assertRaises(ValueError): cohorts.save(self.project,data)
        data=sample(); data['d1_returned']=11
        with self.assertRaises(ValueError): cohorts.save(self.project,data)
        data=sample(); data['net_revenue']=float('nan')
        with self.assertRaises(ValueError): cohorts.save(self.project,data)
        data=sample(); data['started']=0; data['finished']=0; data['replayed']=0; data['d1_eligible']=0; data['d1_returned']=0
        self.assertIsNone(cohorts.save(self.project,data)['metrics']['completion']['percent'])

    def test_compare_validates_groups_and_keeps_unknowns(self):
        baseline=cohorts.save(self.project,sample())
        data=sample()
        data.update(build='with-reward',replayed=12,finished=10,net_revenue=1000)
        variant=cohorts.save(self.project,data)
        result=cohorts.compare(self.project,baseline['id'],variant['id'])
        self.assertEqual(result['replay_pp'],20)
        self.assertEqual(result['completion_pp'],-25)
        self.assertIsNone(result['revenue_per_player_delta'])
        self.assertIsNone(result['margin_per_player_delta'])
        self.assertEqual(result['d1_pp'],0)
        base_data=sample()
        base_data.update(net_revenue=400,other_cost=100)
        base_with_cost=cohorts.save(self.project,base_data)
        data.update(other_cost=200)
        variant_with_cost=cohorts.save(self.project,data)
        self.assertEqual(cohorts.compare(self.project,base_with_cost['id'],variant_with_cost['id'])['margin_per_player_delta'],25)
        data['country']='US'
        different=cohorts.save(self.project,data)
        with self.assertRaises(ValueError):
            cohorts.compare(self.project,baseline['id'],different['id'])
        with self.assertRaises(ValueError):
            cohorts.compare(self.project,baseline['id'],baseline['id'])
    def test_api_persists_and_validates(self):
        import json
        import threading
        from unittest.mock import patch
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        import dashboard.server as server
        with patch.object(server,'GAMES',self.project.parent):
            http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True)
            thread.start()
            try:
                url=f'http://127.0.0.1:{http.server_port}/api/cohorts'
                headers={'Host':'127.0.0.1:8765','Content-Type':'application/json','X-Factory-Token':server.TOKEN}
                data=json.dumps({'id':'game','cohort':sample()}).encode()
                with urlopen(Request(url,data,headers)) as response:
                    self.assertEqual(response.status,201)
                with urlopen(Request(url+'?id=game',headers={'Host':'127.0.0.1:8765'})) as response:
                    self.assertEqual(json.load(response)['cohort']['metrics']['replay']['percent'],40)
                variant=sample(); variant.update(build='v2',replayed=12)
                with urlopen(Request(url,json.dumps({'id':'game','cohort':variant}).encode(),headers)) as response:
                    self.assertEqual(response.status,201)
                with urlopen(Request(url+'/compare?id=game&base=1&variant=2',headers={'Host':'127.0.0.1:8765'})) as response:
                    self.assertEqual(json.load(response)['comparison']['replay_pp'],20)
                bad=sample(); bad['finished']=21
                with self.assertRaises(HTTPError):
                    urlopen(Request(url,json.dumps({'id':'game','cohort':bad}).encode(),headers))
                self.assertEqual(cohorts.latest(self.project)['id'],2)
            finally:
                http.shutdown()
                http.server_close()
                thread.join()
