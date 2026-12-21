import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import dashboard.server as server
import market
from test_market import chart


class MarketApiTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for obj, attr, value in [(market, 'DATA', root / 'data'), (market, 'GAMES', root / 'games'), (server, 'GAMES', root / 'games')]:
            p = patch.object(obj, attr, value); p.start(); self.addCleanup(p.stop)
        self.chart = patch.object(market, 'get_chart', side_effect=chart); self.chart.start(); self.addCleanup(self.chart.stop)
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close); self.addCleanup(self.http.shutdown)
        self.base = f'http://127.0.0.1:{self.http.server_port}'

    def post(self, path, data, token=True):
        headers = {'Host': '127.0.0.1:8765', 'Content-Type': 'application/json'}
        if token: headers['X-Factory-Token'] = server.TOKEN
        req = urllib.request.Request(self.base + path, data=json.dumps(data).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as r: return r.status, json.load(r)
        except urllib.error.HTTPError as e: return e.code, json.load(e)

    def test_no_project_until_explicit_consent(self):
        code, result = self.post('/api/market/research', {'country': 'us'})
        self.assertEqual(code, 200)
        report = result['report']
        choice = {'report_id': report['id'], 'idea_id': 'blocks'}
        self.assertEqual(self.post('/api/market/approve', choice)[0], 400)
        self.assertEqual(self.post('/api/market/approve', {**choice, 'approved': True}, token=False)[0], 403)
        self.assertFalse(market.GAMES.exists())
        code, approved = self.post('/api/market/approve', {**choice, 'approved': True})
        self.assertEqual(code, 200)
        self.assertTrue((market.GAMES / approved['result']['project_id'] / 'pipeline.json').is_file())
        self.assertEqual(approved['result']['execution'], 'prepared')

    def test_multiple_countries_and_invalid_selection(self):
        code, result = self.post('/api/market/research', {'countries': ['us', 'gb']})
        self.assertEqual(code, 200)
        self.assertEqual(result['report']['countries'], ['us', 'gb'])
        self.assertEqual(len(result['report']['sources']), 4)
        self.assertEqual(self.post('/api/market/research', {'countries': []})[0], 400)
        self.assertEqual(self.post('/api/market/research', {'countries': ['unknown']})[0], 400)


if __name__ == '__main__': unittest.main()
