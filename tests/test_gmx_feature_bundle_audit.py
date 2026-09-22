"""Consequential audit classifications use fixtures, not historical claims."""
import math
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.feature_bundle_audit import scan_values, expected_simple_features, audit_source_overlap
from gmx_pilot.data import sha


class FeatureAuditTests(unittest.TestCase):
    def test_missingness_crosses_batches_without_becoming_warmup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fixture.parquet'
            table = pa.table(dict(
                candle_end_utc=pa.array([i * 60_000_000_000 for i in range(1, 9)], type=pa.timestamp('ns', tz='UTC')),
                a=pa.array([None, None, 2.0, 3.0, None, math.nan, math.inf, -math.inf]),
                b=pa.array([None] * 8, type=pa.float64()),
                c=pa.array([1.0] * 8),
            ))
            pq.write_table(table, path, row_group_size=3)
            result = scan_values(path, ['a', 'b', 'c'], batch_size=2)
            a, b, c = (result['features'][name] for name in ('a', 'b', 'c'))
            self.assertEqual(a['nulls'], 3)
            self.assertEqual(a['leading_unavailable_rows'], 2)
            self.assertEqual(a['unavailable_after_first_finite'], 4)
            self.assertEqual(a['nans'], 1)
            self.assertEqual(a['positive_infinities'], 1)
            self.assertEqual(a['negative_infinities'], 1)
            self.assertEqual(a['later_unavailable_examples_ms'], [300000, 360000, 420000, 480000])
            self.assertEqual(b['leading_unavailable_rows'], 8)
            self.assertEqual(b['unavailable_after_first_finite'], 0)
            self.assertEqual(c['finite_values'], 8)
            self.assertEqual(result['complete_rows'], 0)
            self.assertEqual(result['incomplete_intervals'], [dict(first_ms=60000, last_ms=480000, rows=8,
                first_utc='1970-01-01T00:01:00+00:00', last_utc='1970-01-01T00:08:00+00:00')])

    def test_gaps_and_available_rows_split_incomplete_intervals(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fixture.parquet'
            pq.write_table(pa.table(dict(
                candle_end_utc=pa.array([60_000_000_000, 120_000_000_000, 180_000_000_000, 300_000_000_000], type=pa.timestamp('ns', tz='UTC')),
                a=pa.array([None, 2.0, None, None]))), path)
            result = scan_values(path, ['a'], batch_size=2)
            self.assertEqual([v['rows'] for v in result['incomplete_intervals']], [1, 1, 1])
            self.assertEqual(result['first_complete_ms'], 120000)
            self.assertEqual(result['complete_rows'], 1)

    def test_sma_window_is_candles_and_uses_no_later_prices(self):
        rows = [dict(completed_at_ms=(i + 1) * 60000, close=float(i + 1), open=float(i + 1),
            high=float(i + 1), low=float(i + 1), volume=0, trade_count=0) for i in range(101)]
        result = expected_simple_features(rows, 99)
        self.assertAlmostEqual(result['sma_distance_100'], 100 / 50.5 - 1)
        rows[-1]['close'] = 99999
        self.assertEqual(result, expected_simple_features(rows, 99))

    def test_source_overlap_detects_flat_export_and_null_disagreement(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundle = root / 'bundle'
            bundle.mkdir()
            files = []
            for symbol in ('BTCUSDT', 'ETHUSDT'):
                source, features = [], []
                for i, close in enumerate((100., 102., 101.)):
                    previous = (100., 100., 102.)[i]
                    stamp, volume = (i + 1) * 60000, float(i + 1)
                    source.append(dict(completed_at_ms=stamp, source_ref='fixture.csv', source_row_number=i + 1,
                        open_raw=str(close), high_raw=str(close), low_raw=str(close), close_raw=str(close),
                        base_volume_raw=str(volume), trade_count=i + 1, taker_buy_base_volume_raw=str(volume)))
                    features.append(dict(candle_end_utc=stamp * 1000000,
                        log_return_1=math.log(close / previous), candle_body=0., candle_range=0.,
                        log1p_volume=math.log1p(volume), log1p_trade_count=math.log1p(i + 1),
                        taker_buy_imbalance_1=1.))
                if symbol == 'BTCUSDT':
                    features[1]['log1p_volume'] = 0.
                    features[1]['taker_buy_imbalance_1'] = None
                path = root / f'market_data/tables/candles/symbol={symbol}/interval=1m/year=2021/month=09/test.parquet'
                path.parent.mkdir(parents=True)
                pq.write_table(pa.Table.from_pylist(source), path)
                files.append(dict(path=str(path.relative_to(root)), sha256=sha(path)))
                table = pa.Table.from_pylist(features)
                table = table.set_column(0, 'candle_end_utc', table['candle_end_utc'].cast(pa.timestamp('ns', tz='UTC')))
                pq.write_table(table, bundle / f'{symbol}-features.parquet')
            manifest = root / '_control/manifests/binance-files.json'
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps(dict(files=files)))
            result = audit_source_overlap(bundle, root)
            btc, eth = result['series']
            self.assertEqual(btc['compared_rows'], 2)
            self.assertEqual(btc['differing_rows'], 1)
            self.assertEqual(btc['features']['log1p_volume']['failures'], 1)
            self.assertEqual(btc['features']['taker_buy_imbalance_1']['failures'], 1)
            self.assertEqual(eth['differing_rows'], 0)


if __name__ == '__main__':
    unittest.main()
