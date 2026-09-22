"""Consequential availability, source-coverage and shared-reader failures."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.data import sha
from gmx_pilot.market_feature_specs import FEATURES as CURRENT_FEATURES, catalogue as current_catalogue
from gmx_pilot.shared_market_features import SharedMarketFeatures
MINUTE,HOUR,DAY=60_000,3_600_000,86_400_000

# This fixture intentionally freezes the earlier store contract independently of
# the installed catalogue. Updating feature definitions must not reinterpret it.
LEGACY_NAMES={
    'minute':['close_1m','log_return_15m','realized_variation_1h'],
    'hour':['log_return_1h','log_return_24h','log_return_7d','sma_separation_24h_7d',
            'sma_separation_change_24h','distance_sma_7d','realized_variation_24h',
            'variance_ratio_24h_7d','downside_variation_share_24h','range_location_24h',
            'range_location_7d','distance_from_high_24h','quote_volume_1h',
            'relative_quote_volume_1h','trade_count_1h','taker_buy_quote_imbalance_1h'],
    'day':['distance_sma_50d'],
    'funding':['last_settled_funding_rate','settled_funding_sum_24h'],
    'pair':['eth_btc_correlation_7d','eth_on_btc_beta_7d','eth_minus_btc_log_return_24h']}
FEATURES=[dict(name=name,cadence=cadence,default=name not in {
    'sma_separation_change_24h','distance_sma_7d','downside_variation_share_24h',
    'range_location_7d','trade_count_1h','eth_on_btc_beta_7d','eth_minus_btc_log_return_24h'},
    update_interval_ms={'minute':MINUTE,'hour':HOUR,'day':DAY,'pair':HOUR,'funding':None}[cadence])
    for cadence,names in LEGACY_NAMES.items() for name in names]


def catalogue():
    return dict(features=FEATURES,market='binance_usdm_perpetual_trade',price_family='perpetual trade price')


def make_store(root, *, missing_hour=False, funding_gap=False, catalog=None):
    catalog=deepcopy(catalogue() if catalog is None else catalog)
    definitions=catalog['features']
    files = []
    for symbol in ('BTCUSDT', 'ETHUSDT', 'ETH_BTC'):
        cadences = tuple(dict.fromkeys(d['cadence'] for d in definitions if (d['cadence']=='pair')==(symbol=='ETH_BTC')))
        for cadence in cadences:
            names = [d['name'] for d in definitions if d['cadence'] == cadence]
            times = {'minute': [MINUTE, 2*MINUTE, 3*MINUTE],
                     'hour': [HOUR] if missing_hour else [HOUR, 2*HOUR],
                     'four_hour':[4*HOUR,8*HOUR], 'week':[4*DAY,11*DAY],
                     'day': [DAY, 2*DAY], 'pair': [HOUR, 2*HOUR],
                     'funding': [i*8*HOUR+5 for i in range(5)]}[cadence]
            rows = []
            for index, end in enumerate(times):
                row = dict(symbol=symbol, end_ms=end, source_gap=False)
                for name in names:
                    row[name], row[name+'__reason'] = (index+1)/1000, None
                if cadence == 'funding':
                    row.update(interval_hours=8.)
                rows.append(row)
            path = root/symbol/(cadence+'.parquet')
            path.parent.mkdir(parents=True, exist_ok=True)
            pq.write_table(pa.Table.from_pylist(rows), path, row_group_size=2)
            files.append(dict(symbol=symbol, cadence=cadence, path=str(path.relative_to(root)),
                sha256=sha(path), bytes=path.stat().st_size, rows=len(rows), first_ms=times[0], last_ms=times[-1]))
    intervals = ([dict(start_ms=0, end_ms=12*HOUR), dict(start_ms=20*HOUR, end_ms=3*DAY)]
                 if funding_gap else [dict(start_ms=0, end_ms=3*DAY)])
    manifest = dict(status='complete', end_ms=max(3*DAY,max(item['last_ms'] for item in files)), catalogue=catalog, files=files,
        source_manifest=dict(path='/fixture/canonical.json', sha256='synthetic'),
        funding_coverage={symbol:intervals for symbol in ('BTCUSDT', 'ETHUSDT')})
    (root/'manifest.json').write_text(json.dumps(manifest))
    return manifest


class SharedMarketReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_declared_delay_and_completed_boundaries_exclude_future_values(self):
        make_store(self.root)
        reader = SharedMarketFeatures(self.root, availability_delay_ms=100)
        before = reader.read('BTCUSDT', observation_time_ms=2*MINUTE+99, columns=['close_1m'])
        after = reader.read('BTCUSDT', observation_time_ms=2*MINUTE+100, columns=['close_1m'])
        a, b = [r['groups']['minute']['rows'][0] for r in (before, after)]
        self.assertEqual(a['observed_at_ms'], MINUTE)
        self.assertEqual(b['observed_at_ms'], 2*MINUTE)
        self.assertEqual(b['available_at_ms'], 2*MINUTE+100)
        history = reader.read('BTCUSDT', observation_time_ms=2*MINUTE+99,
            start_ms=MINUTE, end_ms=4*MINUTE, columns=['close_1m'])
        self.assertEqual(len(history['groups']['minute']['rows']), 1)
        self.assertTrue(history['groups']['minute']['coverage']['future_excluded'])

    def test_missing_current_hour_does_not_carry_old_feature_as_current(self):
        make_store(self.root, missing_hour=True)
        reader = SharedMarketFeatures(self.root)
        result = reader.read('BTCUSDT', observation_time_ms=2*HOUR,
                             columns=['log_return_24h'])['groups']['hour']['rows'][0]
        self.assertEqual(result['status'], 'stale')
        self.assertEqual(result['age_ms'], HOUR)
        self.assertIsNone(result['values']['log_return_24h'])
        self.assertEqual(result['missing']['log_return_24h'], 'stale_source_coverage')
        historical = reader.read('BTCUSDT', observation_time_ms=2*HOUR,
            start_ms=HOUR, end_ms=2*HOUR+1, columns=['log_return_24h'])
        self.assertEqual(historical['groups']['hour']['coverage']['missing_cadence_rows'], 1)

    def test_funding_sum_moves_with_decision_clock_and_preserves_actual_ms(self):
        make_store(self.root)
        reader = SharedMarketFeatures(self.root)
        def read(at):
            return reader.read('BTCUSDT', observation_time_ms=at,
                columns=['last_settled_funding_rate', 'settled_funding_sum_24h'])['groups']['funding']['rows'][0]
        before = read(DAY+4)
        after = read(DAY+6)
        self.assertEqual(before['latest_settlement_ms'], 16*HOUR+5)
        self.assertEqual(after['latest_settlement_ms'], DAY+5)
        self.assertAlmostEqual(before['values']['settled_funding_sum_24h'], .006)
        self.assertAlmostEqual(after['values']['settled_funding_sum_24h'], .009)
        self.assertEqual(after['settlement_events_in_window'], 3)
        self.assertEqual(after['latest_settlement_age_ms'], 1)
        # At32h+4 the first8h+5 event is still in the window; at+6 it is out.
        self.assertAlmostEqual(read(32*HOUR+4)['values']['settled_funding_sum_24h'], .009)
        self.assertAlmostEqual(read(32*HOUR+6)['values']['settled_funding_sum_24h'], .012)

    def test_funding_source_hole_is_unknown_sum_not_zero_or_complete_history(self):
        make_store(self.root, funding_gap=True)
        reader = SharedMarketFeatures(self.root)
        row = reader.read('BTCUSDT', observation_time_ms=DAY+6,
            columns=['last_settled_funding_rate', 'settled_funding_sum_24h'])['groups']['funding']['rows'][0]
        self.assertEqual(row['values']['last_settled_funding_rate'], .004)
        self.assertIsNone(row['values']['settled_funding_sum_24h'])
        self.assertEqual(row['missing']['settled_funding_sum_24h'], 'source_gap')

    def test_all_supported_features_remain_accessible_but_default_is_compact(self):
        make_store(self.root)
        reader = SharedMarketFeatures(self.root)
        one = reader.snapshot(2*HOUR)
        two = reader.snapshot(2*HOUR)
        self.assertEqual(one, two)
        self.assertNotIn('trade_count_1h', one['assets']['BTC']['hour']['values'])
        history = reader.read('BTCUSDT', observation_time_ms=2*HOUR, columns=['trade_count_1h'])
        self.assertIn('trade_count_1h', history['groups']['hour']['rows'][0]['values'])
        self.assertEqual(len(reader.catalog()['features']), len(FEATURES))
        self.assertNotIn('files', json.dumps(one))

    def test_exclusive_funding_coverage_end_is_not_a_known_settlement_instant(self):
        make_store(self.root)
        reader = SharedMarketFeatures(self.root)
        row = reader.read('BTCUSDT', observation_time_ms=3*DAY,
            columns=['settled_funding_sum_24h'])['groups']['funding']['rows'][0]
        self.assertIsNone(row['values']['settled_funding_sum_24h'])
        self.assertEqual(row['missing']['settled_funding_sum_24h'], 'source_gap')

    def test_replaced_input_invalidates_cached_values(self):
        make_store(self.root)
        reader = SharedMarketFeatures(self.root)
        reader.snapshot(2*HOUR)
        path = self.root/'BTCUSDT/hour.parquet'
        table = pq.read_table(path)
        pq.write_table(table, path, compression='none')
        with self.assertRaisesRegex(ValueError, 'changed'):
            reader.snapshot(2*HOUR)

    def test_catalogue_columns_and_symbol_selection_cannot_silently_change(self):
        make_store(self.root)
        reader = SharedMarketFeatures(self.root)
        for symbol, columns in [('BTCUSDT', ['eth_btc_correlation_7d']),
                                ('ETH_BTC', ['close_1m']), ('BTCUSDT', ['invented'])]:
            with self.subTest(symbol=symbol, columns=columns), self.assertRaises(ValueError):
                reader.read(symbol, observation_time_ms=HOUR, columns=columns)

    def test_all128_slots_are_default_with_pair_values_referenced_once(self):
        make_store(self.root,catalog=current_catalogue())
        reader=SharedMarketFeatures(self.root)
        snapshot=reader.snapshot(2*HOUR)
        layout=snapshot['feature_layout']
        self.assertEqual(layout['per_asset_vector_width'],128)
        self.assertEqual(len(layout['asset_specific_columns']),120)
        self.assertEqual(len(layout['shared_pair_columns']),8)
        self.assertEqual(layout['compact_distinct_values'],248)
        self.assertEqual(layout['materialized_matrix_shape'],[2,128])
        for asset in ('BTC','ETH'):
            asset_names={name for group in snapshot['assets'][asset].values() for name in group['values']}
            pair_names={name for group in snapshot['cross_asset'].values() for name in group['values']}
            self.assertEqual(len(asset_names),120)
            self.assertFalse(asset_names & pair_names)
            self.assertEqual(asset_names|pair_names,set(layout['ordered_vector_columns']))

    def test_week_uses_monday_anchor_and_four_hour_has_exact_boundary(self):
        make_store(self.root,catalog=current_catalogue())
        reader=SharedMarketFeatures(self.root,availability_delay_ms=100)
        week_name=next(d['name'] for d in CURRENT_FEATURES if d['cadence']=='week')
        four_name=next(d['name'] for d in CURRENT_FEATURES if d['cadence']=='four_hour')
        def one(name,at,cadence):
            return reader.read('BTCUSDT',observation_time_ms=at,columns=[name])['groups'][cadence]['rows'][0]
        self.assertIsNone(one(week_name,4*DAY+99,'week')['observed_at_ms'])
        self.assertEqual(one(week_name,4*DAY+100,'week')['observed_at_ms'],4*DAY)
        self.assertEqual(one(week_name,10*DAY,'week')['status'],'available')
        self.assertEqual(one(week_name,11*DAY+100,'week')['observed_at_ms'],11*DAY)
        self.assertEqual(one(week_name,18*DAY+100,'week')['status'],'stale')
        self.assertEqual(one(four_name,8*HOUR+99,'four_hour')['observed_at_ms'],4*HOUR)
        self.assertEqual(one(four_name,8*HOUR+100,'four_hour')['observed_at_ms'],8*HOUR)
        history=reader.read('BTCUSDT',observation_time_ms=18*DAY+100,start_ms=4*DAY,end_ms=18*DAY+1,columns=[week_name])
        self.assertEqual(history['groups']['week']['coverage']['expected_cadence_rows'],3)
        self.assertEqual(history['groups']['week']['coverage']['missing_cadence_rows'],1)

    def test_manifest_cadence_conflict_and_bad_week_alignment_are_rejected(self):
        manifest=make_store(self.root,catalog=current_catalogue())
        definitions=manifest['catalogue']['features']
        next(d for d in definitions if d['cadence']=='week')['alignment_offset_ms']=0
        (self.root/'manifest.json').write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,'cadence'):
            SharedMarketFeatures(self.root)


if __name__ == '__main__':
    unittest.main()
