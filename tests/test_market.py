import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import market
import pipeline


def chart(country, name):
    return {'id': name, 'title': name, 'url': 'https://example.com/chart', 'retrieved_at': market.now(),
            'games': [{'name': 'Reference', 'url': 'https://apps.apple.com/us/app/example/id1', 'rank': 1, 'tags': ['blocks']}]}


class MarketTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.p1 = patch.object(market, 'DATA', root / 'data'); self.p1.start(); self.addCleanup(self.p1.stop)
        self.p2 = patch.object(market, 'GAMES', root / 'games'); self.p2.start(); self.addCleanup(self.p2.stop)

    def test_evidence_required_and_research_failure(self):
        self.assertEqual(market.ideas_from([{'games': [], 'title': 'x'}]), [])
        with patch.object(market, 'get_chart', side_effect=OSError('offline')):
            with self.assertRaises(ValueError): market.research('us')
        self.assertIsNone(market.latest())
        with self.assertRaises(ValueError): market.research('../../elsewhere')

    def test_approval_is_idempotent_and_never_starts_agents(self):
        with patch.object(market, 'get_chart', side_effect=chart): report = market.research('us')
        self.assertEqual(len(report['ideas']), 1)
        self.assertFalse(market.GAMES.exists())
        with self.assertRaises(ValueError): market.approve('stale', 'blocks')
        with self.assertRaises(ValueError): market.approve(report['id'], 'missing')
        result = market.approve(report['id'], 'blocks')
        self.assertEqual(result['execution'], 'prepared')
        p = market.GAMES / result['project_id']
        self.assertTrue((p / 'brief.md').is_file())
        self.assertTrue((p / 'production-plan.md').is_file())
        self.assertTrue((p / 'monetization.md').is_file())
        self.assertIn('Правила:', (p / 'design.md').read_text(encoding='utf-8'))
        self.assertIn('D1:', (p / 'production-plan.md').read_text(encoding='utf-8'))
        tasks = pipeline.describe(pipeline.load(p))
        self.assertEqual(tasks[0]['status'], 'ready')
        self.assertTrue(all(t['status'] == 'waiting' for t in tasks[1:]))
        self.assertEqual(market.approve(report['id'], 'blocks'), result)
        self.assertEqual(len(list(market.GAMES.iterdir())), 1)

    def test_old_report_and_conflicting_directory(self):
        with patch.object(market, 'get_chart', side_effect=chart): report = market.research('us')
        report['created_at'] = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
        market.write_json(market.DATA / 'latest.json', report)
        with self.assertRaisesRegex(ValueError, 'семи дней'): market.approve(report['id'], 'blocks')
        report['created_at'] = market.now(); market.write_json(market.DATA / 'latest.json', report)
        conflict = market.GAMES / ('idea-' + report['id'] + '-blocks'); conflict.mkdir(parents=True)
        (conflict / 'keep.txt').write_text('keep', encoding='utf-8')
        with self.assertRaises(ValueError): market.approve(report['id'], 'blocks')
        self.assertEqual((conflict / 'keep.txt').read_text(encoding='utf-8'), 'keep')

    def test_partial_research_is_explicit(self):
        def partial(country, name):
            if name == 'grossing': raise OSError('offline')
            return chart(country, name)
        with patch.object(market, 'get_chart', side_effect=partial): report = market.research('us')
        self.assertEqual(len(report['sources']), 1)
        self.assertEqual(len(report['errors']), 1)
        self.assertEqual(report['ideas'][0]['evidence'][0]['name'], 'Reference')

    def test_comparison_requires_previous_day_and_same_country(self):
        source = chart('us', 'free')
        older = {'country': 'us', 'created_at': (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
                 'sources': [{**source, 'games': [{**source['games'][0], 'rank': 12}]}]}
        market.write_json(market.DATA / 'reports' / 'old.json', older)
        comparison = market.compare_history('us', [source], datetime.now(timezone.utc))
        self.assertEqual(comparison['charts'][0]['risers'][0]['from'], 12)
        self.assertEqual(comparison['charts'][0]['risers'][0]['to'], 1)
        self.assertIsNone(market.compare_history('gb', [source], datetime.now(timezone.utc)))
        older['created_at'] = market.now()
        market.write_json(market.DATA / 'reports' / 'old.json', older)
        self.assertIsNone(market.compare_history('us', [source], datetime.now(timezone.utc)))

    def test_classifier_distinguishes_title_and_relevant_description(self):
        self.assertEqual(market.classify('Block Blast', 'A strategy game')['blocks']['field'], 'title')
        self.assertEqual(market.classify('Colour Garden', 'Drag blocks to complete the board')['blocks']['field'], 'description')
        self.assertNotIn('blocks', market.classify('Board Journey', 'Your rivals can block your path'))
        self.assertEqual(market.classify('Tidy Room', '')['sorting']['term'], 'Tidy')
        self.assertEqual(market.classify('Блоки', '')['blocks']['field'], 'title')
        self.assertEqual(market.classify('Ойын', 'Блоктарды орналастыр')['blocks']['field'], 'description')

    def test_multi_country_samples_and_deduplicates_apps(self):
        def regional(country, name):
            link = f'https://apps.apple.com/{country}/app/shared/id111?source=chart'
            game = {'name': 'Block Game', 'url': link, 'rank': 1, 'tags': ['blocks'],
                    'signals': {'blocks': {'field': 'title', 'term': 'Block'}}}
            unique = {'name': 'Another Game', 'url': f'https://apps.apple.com/{country}/app/other/id222',
                      'rank': 2, 'tags': [], 'signals': {}}
            return {'id': name, 'title': name, 'url': 'https://example.com/chart',
                    'retrieved_at': market.now(), 'games': [game, unique]}
        with patch.object(market, 'get_chart', side_effect=regional):
            report = market.research(countries=['us', 'gb'])
        self.assertEqual(report['countries'], ['us', 'gb'])
        self.assertEqual(len(report['sources']), 4)
        idea = report['ideas'][0]
        self.assertEqual(idea['matches'], 1)
        self.assertEqual([(c['code'], c['matches'], c['sample_size']) for c in idea['by_country']],
                         [('us', 1, 2), ('gb', 1, 2)])
        self.assertEqual(idea['evidence'][0]['signal']['term'], 'Block')
        with self.assertRaises(ValueError): market.research(countries=[])
        with self.assertRaises(ValueError): market.research(countries=['us', 'us'])

    def test_partial_country_failure_is_identified(self):
        def partial(country, name):
            if country == 'gb': raise OSError('offline')
            return chart(country, name)
        with patch.object(market, 'get_chart', side_effect=partial):
            report = market.research(countries=['us', 'gb'])
        self.assertEqual(len(report['errors']), 2)
        self.assertEqual({e['country'] for e in report['errors']}, {'gb'})
        self.assertEqual([c['code'] for c in report['ideas'][0]['by_country']], ['us'])

    def test_kazakhstan_signal_takes_priority_and_has_evidence(self):
        def item(n, tag):
            return {'name': tag, 'url': f'https://apps.apple.com/us/app/x/id{n}', 'rank': n, 'tags': [tag]}
        sources = [
            {'country': 'us', 'title': 'free', 'games': [item(1, 'merge'), item(2, 'merge'), item(3, 'blocks')]},
            {'country': 'kz', 'country_name': 'Казахстан', 'title': 'free', 'games': [item(4, 'blocks')]},
        ]
        ideas = market.ideas_from(sources)
        self.assertEqual(ideas[0]['id'], 'blocks')
        self.assertEqual(ideas[0]['evidence'][0]['country'], 'kz')
        self.assertEqual(ideas[1]['id'], 'merge')
        self.assertEqual(market.ideas_from(sources[:1])[0]['id'], 'merge')

    def test_full_catalog_is_accepted(self):
        with patch.object(market, 'get_chart', side_effect=chart):
            report = market.research(countries=list(market.COUNTRIES))
        self.assertEqual(len(report['sources']), 2 * len(market.COUNTRIES))
        self.assertEqual(report['countries'][0], 'kz')

    def test_history_does_not_compare_different_country_sets(self):
        source = {**chart('us', 'free'), 'country': 'us'}
        old = {'country': 'us', 'countries': ['us', 'gb'],
               'created_at': (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(), 'sources': [source]}
        market.write_json(market.DATA / 'reports' / 'old.json', old)
        self.assertIsNone(market.compare_history('us', [source], datetime.now(timezone.utc), ['us']))
        self.assertIsNotNone(market.compare_history('gb', [source], datetime.now(timezone.utc), ['gb', 'us']))


if __name__ == '__main__': unittest.main()
