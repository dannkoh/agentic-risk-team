"""Caller-selected completed candles, actual elapsed scales and gap semantics."""
from decimal import Decimal
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.data import Market, sha
from gmx_pilot.observations import SharedMarketHistory

HOUR = 3600000


def minutes():
    return [dict(symbol='BTCUSDT', open_time_ms=n*60000, completed_at_ms=(n+1)*60000,
        open_raw=str(100+n), high_raw=str(102+n), low_raw=str(99+n), close_raw=str(101+n),
        base_volume_raw='1', quote_volume_raw='100', trade_count=2,
        source_id=f'fixture:{n}', source_ref='fixture') for n in range(180)]


class CalculationsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.histories = []

    def tearDown(self):
        for history in self.histories:
            history.close()
        self.temp.cleanup()

    def history(self, rows=None, delay=0):
        path = self.root/'market_data/tables/candles/symbol=BTCUSDT/interval=1m/year=1970/month=01/part.parquet'
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(minutes() if rows is None else rows), path)
        manifest = self.root/'_control/manifests/binance-files.json'
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(dict(files=[dict(path=str(path.relative_to(self.root)), sha256=sha(path))])))
        history = SharedMarketHistory(Market({'BTC': {}, 'ETH': {}}, []), canonical_root=self.root,
                                      availability_delay_ms=delay)
        self.histories.append(history)
        return history

    def test_hourly_ohlc_activity_aggregate_and_unfinished_hour_is_excluded(self):
        h = self.history()
        result = h.history('BTC', HOUR, 4*HOUR, 2*HOUR+30*60000, interval_minutes=60)
        self.assertEqual([r['completed_at_ms'] for r in result['rows']], [HOUR, 2*HOUR])
        first = result['rows'][0]
        self.assertEqual([Decimal(first[k]) for k in ('open', 'high', 'low', 'close')],
                         [Decimal(100), Decimal(161), Decimal(99), Decimal(160)])
        self.assertEqual(Decimal(first['base_volume']), Decimal(60))
        self.assertEqual(Decimal(first['quote_volume']), Decimal(6000))
        self.assertEqual(first['trade_count'], 120)
        self.assertEqual(first['source_coverage']['missing_minutes'], 0)
        self.assertEqual(result['reference']['interval_minutes'], 60)

    def test_delay_applies_to_aggregate_end_and_exact_boundary(self):
        h = self.history(delay=10)
        before = h.history('BTC', HOUR, 3*HOUR, 2*HOUR+9, interval_minutes=60)
        at = h.history('BTC', HOUR, 3*HOUR, 2*HOUR+10, interval_minutes=60)
        self.assertEqual([r['completed_at_ms'] for r in before['rows']], [HOUR])
        self.assertEqual([r['completed_at_ms'] for r in at['rows']], [HOUR, 2*HOUR])

    def test_hourly_calculations_use_hourly_closes_and_elapsed_lookback(self):
        result = self.history().indicators('BTC', 3*HOUR, 120, interval_minutes=60)
        values = result['values']
        self.assertEqual(Decimal(values['return_fraction']), Decimal('.75'))
        self.assertEqual(Decimal(values['sma_close']), Decimal(250))
        self.assertEqual(Decimal(values['close_to_mean_fraction']), Decimal('.12'))
        self.assertEqual(Decimal(values['base_volume_sum']), Decimal(120))
        logs = [math.log(220/160), math.log(280/220)]
        self.assertAlmostEqual(values['log_return_volatility_per_bar'], abs(logs[0]-logs[1])/2)
        self.assertNotIn('log_return_volatility_per_minute', values)
        self.assertEqual(result['settings']['lookback_bars'], 2)
        self.assertEqual(result['settings']['required_completed_closes'], 3)

    def test_missing_minute_does_not_become_a_complete_hour_or_silent_bridge(self):
        rows = minutes()
        del rows[100]
        h = self.history(rows)
        result = h.history('BTC', HOUR, 3*HOUR+1, 3*HOUR, interval_minutes=60)
        partial = result['rows'][1]
        self.assertEqual(partial['source_coverage']['missing_minutes'], 1)
        self.assertIsNone(partial['close'])
        self.assertIsNone(partial['quote_volume'])
        self.assertEqual(result['coverage']['missing_candles'], 1)
        self.assertEqual(result['coverage']['missing_candle_ranges'], [dict(start_ms=2*HOUR, end_ms=3*HOUR, count=1)])
        values = h.indicators('BTC', 3*HOUR, 120, interval_minutes=60)['values']
        self.assertIsNone(values['return_fraction'])
        self.assertIsNone(values['sma_close'])
        self.assertIsNone(values['base_volume_sum'])

    def test_missing_source_field_is_distinct_from_no_activity(self):
        rows = minutes()
        for row in rows:
            row['base_volume_raw'] = '0'
            row['quote_volume_raw'] = '0'
            row['trade_count'] = 0
        rows[80]['quote_volume_raw'] = None
        h = self.history(rows)
        result = h.history('BTC', HOUR, 3*HOUR+1, 3*HOUR, interval_minutes=60)
        self.assertEqual(Decimal(result['rows'][0]['quote_volume']), 0)
        self.assertIsNone(result['rows'][1]['quote_volume'])
        self.assertEqual(result['rows'][1]['source_coverage']['missing_fields'], {'quote_volume': 1})
        self.assertEqual(result['rows'][1]['source_coverage']['missing_minutes'], 0)
        values = h.indicators('BTC', 3*HOUR, 120, interval_minutes=60)['values']
        self.assertEqual(Decimal(values['return_fraction']), Decimal('.75'))
        self.assertEqual(Decimal(values['base_volume_sum']), 0)
        self.assertIsNone(values['quote_volume_sum'])

    def test_average_uses_available_bars_without_discarding_for_longer_return_warmup(self):
        h = self.history()
        values = h.indicators('BTC', 2*HOUR, 120, interval_minutes=60)['values']
        self.assertIsNone(values['return_fraction'])
        self.assertEqual(Decimal(values['sma_close']), Decimal(190))
        self.assertEqual(Decimal(values['base_volume_sum']), Decimal(120))
        missing = h.indicators('BTC', 3*HOUR, 200*1440, interval_minutes=1440)
        self.assertIsNone(missing['values']['sma_close'])
        self.assertEqual(missing['settings']['lookback_bars'], 200)

    def test_invalid_interval_and_fractional_bar_lookback_are_not_silently_rounded(self):
        h = self.history()
        for value in (True, 0, -1, 1.5):
            with self.subTest(interval=value), self.assertRaises(ValueError):
                h.history('BTC', 0, HOUR, HOUR, interval_minutes=value)
        with self.assertRaisesRegex(ValueError, 'whole number of bars'):
            h.indicators('BTC', 3*HOUR, 100, interval_minutes=60)


if __name__ == '__main__':
    unittest.main()
