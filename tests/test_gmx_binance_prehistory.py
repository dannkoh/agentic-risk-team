import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from gmx_binance_collect import Collector, candle, ms
from gmx_binance_prehistory import EarlierCollector, history_tasks, merge_files, verify


class EarlierHistoryTests(unittest.TestCase):
    def test_original_collector_report_keeps_earlier_committed_files(self):
        with tempfile.TemporaryDirectory() as folder:
            collector = Collector(folder, workers=1)
            collector.guard = lambda additional=0: None
            earlier = [{'path': 'market_data/earlier.parquet', 'bytes': 1, 'sha256': 'preserved'}]
            coverage = {'market_data/earlier.parquet': {'sha256': 'preserved', 'pagination_verified': True}}
            collector.save('_control/manifests/binance-files.json', {'files': earlier, 'source_coverage': coverage})
            manifest_path = Path(folder) / '_control/manifests/binance-files.json'
            before = manifest_path.read_bytes()
            collector.tasks = []
            collector.report()
            actual = json.loads((Path(folder) / '_control/manifests/binance-files.json').read_text())
            self.assertEqual(actual['files'], earlier)
            self.assertEqual(actual['source_coverage'], coverage)
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_merge_refuses_replacement(self):
        original = [{'path': 'a', 'bytes': 1, 'sha256': 'old'}]
        with self.assertRaisesRegex(ValueError, 'replace'):
            merge_files(original, [{'path': 'a', 'bytes': 1, 'sha256': 'new'}])
        self.assertEqual(merge_files(original, original), original)

    def test_combined_sources_reject_overlapping_observations(self):
        with tempfile.TemporaryDirectory() as folder:
            collector = EarlierCollector(folder, workers=1)
            collector.guard = lambda additional=0: None
            t = ms('2019-09-10')
            files = []
            for identity in ('one', 'two'):
                task = dict(symbol='BTCUSDT', stream='klines', kind='monthly', period='2019-09',
                            start_ms=t, end_ms=t+60000, id=identity, url='source')
                row = candle([str(t), '1', '1', '1', '1', '0', str(t+59999), '0', '0', '0', '0', '0'],
                             task, 'raw', 'digest', 1)
                cp = collector.write_table(task, iter([row]), [])
                files.extend(cp['files'])
            with self.assertRaisesRegex(ValueError, 'overlap'):
                verify(Path(folder).resolve(), files, [], [], {})

    def test_inventory_respects_discovered_sources_and_existing_boundary(self):
        first = {s: {kind: {'first_timestamp_ms': ms(date)} for kind in ('klines', 'fundingRate')}
                 for s, date in [('BTCUSDT', '2019-09-08'), ('ETHUSDT', '2019-11-27')]}
        tasks = history_tasks(first)
        self.assertEqual(len(tasks), 88)
        self.assertTrue(all(task['end_ms'] <= ms('2021-08-01') for task in tasks))
        self.assertEqual(len(set(t['id'] for t in tasks)), len(tasks))

    def test_rest_keeps_original_empty_mark_price_and_exact_settlement_time(self):
        with tempfile.TemporaryDirectory() as folder:
            collector = EarlierCollector(folder, workers=1)
            collector.guard = lambda additional=0: None
            t = ms('2019-09-10') + 5
            raw = {'symbol': 'BTCUSDT', 'fundingTime': t, 'fundingRate': '0.0001', 'markPrice': ''}
            calls = []
            def request(url, limit):
                calls.append(url)
                return json.dumps([raw] if len(calls) == 1 else []).encode(), {'url': url}
            collector.request = request
            task = dict(symbol='BTCUSDT', stream='fundingRate', kind='monthly', period='2019-09',
                        start_ms=ms('2019-09-01'), end_ms=ms('2019-10-01'), id='fixture', url='source')
            files = []
            rows = list(collector.rest_rows(task, files))
            self.assertEqual(rows[0]['settlement_time_ms'], t)
            self.assertIsNone(rows[0]['associated_price_raw'])
            self.assertIsNone(rows[0]['funding_interval_hours_raw'])
            self.assertEqual(parse_qs(urlparse(calls[1]).query)['startTime'], [str(t + 1)])
            import gzip
            envelope = json.loads(gzip.decompress((Path(folder) / files[0]['path']).read_bytes()))
            self.assertEqual(json.loads(envelope['body'])[0]['markPrice'], '')

    def test_rest_rejects_page_regression(self):
        with tempfile.TemporaryDirectory() as folder:
            collector = EarlierCollector(folder, workers=1)
            collector.guard = lambda additional=0: None
            t = ms('2019-09-10')
            row = [t, '1', '1', '1', '1', '0', t + 59999, '0', 0, '0', '0', '0']
            collector.request = lambda url, limit: (json.dumps([row]).encode(), {'url': url})
            task = dict(symbol='BTCUSDT', stream='klines', kind='monthly', period='2019-09',
                        start_ms=t, end_ms=t+120000, id='fixture', url='source')
            with self.assertRaisesRegex(ValueError, 'regress'):
                list(collector.rest_rows(task, []))


if __name__ == '__main__':
    unittest.main()
