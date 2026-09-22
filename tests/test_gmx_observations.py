"""Observation boundaries and independently calculated accounting examples.

These are deterministic software fixtures, not additional historical accounts.
"""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.data import Market, sha
from gmx_pilot.engine import Engine
from gmx_pilot.observations import ObservationService, SharedMarketHistory

D = Decimal


def history_fixture():
    candles = {'BTC': {}, 'ETH': {}}
    for asset in candles:
        for number, close in enumerate(('100', '110', '121', '500000')):
            t = number*60000
            candles[asset][t] = dict(open_time_ms=t, completed_at_ms=t+60000,
                open=D(close), close=D(close), base_volume=str(number+1),
                quote_volume=str((number+1)*100), source_id=f'{asset}:{t}', source_ref='fixture')
    funding = [dict(asset='BTC', time_ms=100000, rate='.001', source_id='past'),
               dict(asset='BTC', time_ms=200000, rate='.9', source_id='future')]
    return Market(candles, funding)


def instruction(leg='btc', asset='BTC', side=1, kind='increase', **kwargs):
    return dict(leg_id=leg, asset=asset, side=side, kind=kind, source_id=leg+':source', **kwargs)


def ledger_fixture():
    engine = Engine('10000', '.1', '.005')
    engine.mark(0, {'BTC': '100', 'ETH': '50'})
    engine.instruction(instruction(notional='1000', source_time_ms=0), 0)
    engine.instruction(instruction('eth', 'ETH', -1, notional='1000', source_time_ms=0), 0)
    return engine


def service(engine=None, **extra):
    return ObservationService(engine or ledger_fixture(), SharedMarketHistory(history_fixture()),
        account='account', run_id='run', scenario='A_10000', policy='fixture', **extra)


class HistoryTests(unittest.TestCase):
    def test_unfinished_and_delayed_candles_never_enter_history(self):
        h = SharedMarketHistory(history_fixture(), availability_delay_ms=1000)
        before = h.history('BTCUSDT', 0, 500000, 180999)
        self.assertEqual([r['completed_at_ms'] for r in before['rows']], [60000, 120000])
        at = h.history('BTC', 0, 500000, 181000, columns=['close'])
        self.assertEqual([r['completed_at_ms'] for r in at['rows']], [60000, 120000, 180000])
        self.assertNotIn('500000', [r['close'] for r in at['rows']])
        self.assertTrue(at['coverage']['future_excluded'])

    def test_returns_volatility_trend_and_volume_are_independent_formulas(self):
        h = SharedMarketHistory(history_fixture())
        result = h.indicators('BTC', 180000, lookback_minutes=2)
        self.assertEqual(D(result['values']['return_fraction']), D('.21'))
        self.assertAlmostEqual(result['values']['log_return_volatility_per_minute'], 0)
        self.assertAlmostEqual(float(result['values']['close_to_mean_fraction']), 121/115.5-1)
        self.assertEqual(result['values']['base_volume_sum'], '5')
        self.assertEqual(result['values']['quote_volume_sum'], '500')
        self.assertEqual(result['insufficient_history_flags'], [])

    def test_missing_minutes_stay_missing_and_summaries_null(self):
        market = history_fixture()
        del market.candles['BTC'][60000]
        h = SharedMarketHistory(market)
        result = h.indicators('BTC', 180000, lookback_minutes=2)
        self.assertEqual(result['coverage']['missing_candles'], 1)
        self.assertIsNone(result['values']['return_fraction'])
        self.assertIsNone(result['values']['quote_volume_sum'])
        self.assertIn('insufficient_contiguous_close_history', result['insufficient_history_flags'])

    def test_missing_volume_does_not_disable_supported_price_calculations(self):
        market = history_fixture()
        for row in market.candles['BTC'].values():
            del row['base_volume']
            del row['quote_volume']
        result = SharedMarketHistory(market).indicators('BTC', 180000, 2)
        self.assertEqual(result['values']['return_fraction'], '0.21')
        self.assertIsNone(result['values']['base_volume_sum'])
        self.assertIn('insufficient_base_volume_history', result['insufficient_history_flags'])

    def test_unsettled_market_funding_is_excluded(self):
        h = SharedMarketHistory(history_fixture())
        result = h.funding_history('BTC', 0, 999999, 150000)
        self.assertEqual([r['source_id'] for r in result['rows']], ['past'])
        self.assertTrue(result['future_excluded'])

    def test_market_funding_waits_for_declared_availability_delay(self):
        h = SharedMarketHistory(history_fixture(), availability_delay_ms=10)
        self.assertEqual(h.funding_history('BTC', 0, 999999, 100009)['rows'], [])
        result = h.funding_history('BTC', 0, 999999, 100010)
        self.assertEqual([r['source_id'] for r in result['rows']], ['past'])
        self.assertEqual(result['availability_delay_ms'], 10)

    def test_arbitrary_columns_and_history_not_fixed_small_subset(self):
        h = SharedMarketHistory(history_fixture())
        result = h.history('BTC', -600000000, 240001, 240000,
                           columns=['source_id', 'close', 'quote_volume'])
        self.assertEqual(len(result['rows']), 4)
        self.assertEqual(set(result['rows'][0]), {'open_time_ms', 'completed_at_ms', 'source_id', 'close', 'quote_volume'})
        self.assertGreater(result['coverage']['missing_candles'], 9000)
        with self.assertRaises(ValueError):
            h.history('BTC', 0, 180001, 180000, columns=['close); DROP TABLE x'])

    def test_canonical_projection_volume_authentication_and_no_future(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'market_data/tables/candles/symbol=BTCUSDT/interval=1m/year=1970/month=01/part.parquet'
            path.parent.mkdir(parents=True)
            rows = []
            for number, price in enumerate(('100', '110', '121', '999999')):
                rows.append(dict(symbol='BTCUSDT', open_time_ms=number*60000, completed_at_ms=(number+1)*60000,
                    open_raw=price, high_raw=price, low_raw=price, close_raw=price,
                    base_volume_raw=str(number+1), quote_volume_raw='100', trade_count=5,
                    source_id=f'source-{number}', source_ref='fixture'))
            pq.write_table(pa.Table.from_pylist(rows), path)
            manifest = root/'_control/manifests/binance-files.json'
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps(dict(files=[dict(path=str(path.relative_to(root)),sha256=sha(path))])))
            h = SharedMarketHistory(Market({'BTC': {}, 'ETH': {}}, []), canonical_root=root)
            result = h.indicators('BTC', 180000, 2)
            self.assertEqual(result['values']['base_volume_sum'], '5')
            self.assertEqual(result['values']['return_fraction'], '0.21')
            self.assertEqual(len(h.history('BTC', 0, 500000, 180000)['rows']), 3)
            with path.open('ab') as stream:
                stream.write(b'changed')
            with self.assertRaisesRegex(ValueError, 'changed'):
                h.history('BTC', 0, 180001, 180000)
            h.close()

    def test_canonical_funding_is_queried_beyond_loaded_account_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'funding_and_fees/funding/tables/symbol=ETHUSDT/year=1970/month=01/part.parquet'
            path.parent.mkdir(parents=True)
            rows = [dict(symbol='ETHUSDT',settlement_time_ms=t,funding_rate_raw=rate,
                    source_id=str(t),source_ref='fixture',associated_price_raw='50',
                    associated_price_source_label='provided',rate_known_before_settlement=False)
                    for t,rate in ((1000,'.001'),(2000,'.7'))]
            pq.write_table(pa.Table.from_pylist(rows),path)
            manifest=root/'_control/manifests/binance-files.json'
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps(dict(files=[dict(path=str(path.relative_to(root)),sha256=sha(path))])))
            h=SharedMarketHistory(Market({'BTC':{},'ETH':{}},[]),canonical_root=root)
            read=h.funding_history('ETH',0,3000,1000)
            self.assertEqual([r['time_ms'] for r in read['rows']],[1000])
            self.assertEqual(read['rows'][0]['rate'],'.001')
            self.assertTrue(read['future_excluded'])
            self.assertEqual(len(read['source_files']),1)
            h.close()
            delayed=SharedMarketHistory(Market({'BTC':{},'ETH':{}},[]),canonical_root=root,availability_delay_ms=10)
            self.assertEqual(delayed.funding_history('ETH',0,3000,1009)['rows'],[])
            self.assertEqual([r['time_ms'] for r in delayed.funding_history('ETH',0,3000,1010)['rows']],[1000])
            delayed.close()


class LedgerObservationTests(unittest.TestCase):
    def test_multiple_positions_reconcile_without_netting_away_exposure(self):
        engine = ledger_fixture()
        engine.mark(60000, {'BTC': '110', 'ETH': '45'})
        observed = service(engine).observe(60000, review_reason=['scheduled'], lookback_minutes=2)
        state = observed['account']
        self.assertEqual(D(state['cash']), D('9999'))
        self.assertEqual(D(state['equity']), D('10199'))
        self.assertEqual(D(state['gross']), D('2000'))
        self.assertEqual(D(state['net_notional']), D('200'))
        self.assertEqual(D(state['unrealised']), D('200'))
        self.assertEqual(D(state['initial_margin']), D('200'))
        self.assertEqual(D(state['maintenance_margin']), D('10'))
        self.assertEqual(D(state['cash_reconciliation_error']), D(0))
        self.assertEqual(len(observed['positions']), 2)
        self.assertEqual({r['direction'] for r in observed['positions']}, {'long','short'})
        self.assertEqual({r['leg_id'] for r in observed['positions']}, {'btc','eth'})

    def test_arbitrary_reduction_funding_and_close_change_later_inputs(self):
        engine = ledger_fixture()
        engine.mark(60000, {'BTC': '110', 'ETH': '45'})
        engine._reduce(engine.legs['btc'], D('.123'), 61000, 'intervention', 'fixture')
        engine.funding_batch([
            dict(asset='BTC', rate='.001', valuation_price='110', source_id='btc-funding'),
            dict(asset='ETH', rate='.002', valuation_price='45', source_id='eth-funding')], 62000)
        engine.close_leg('eth', 63000)
        observed = service(engine).observe(63000, lookback_minutes=2)
        self.assertEqual(len(observed['positions']), 1)
        self.assertEqual(D(observed['positions'][0]['qty']), D('8.77'))
        self.assertEqual(D(observed['account']['cash']), D('10111.61765'))
        self.assertEqual(D(observed['account']['equity']), D('10199.31765'))
        self.assertEqual(D(observed['account']['funding']), D('.8353'))
        self.assertEqual(D(observed['account']['commission']), D('1.51765'))
        self.assertEqual(D(observed['account']['cash_reconciliation_error']), 0)
        self.assertEqual(len(observed['settled_funding']['postings']), 2)
        self.assertTrue(all(r['time_ms'] <= 63000 for r in observed['settled_funding']['postings']))

    def test_closing_does_not_reset_peak_or_allowance(self):
        engine = ledger_fixture()
        engine.mark(60000, {'BTC': '110', 'ETH': '45'})
        peak = engine.peak_equity
        engine.mark(120000, {'BTC': '95', 'ETH': '55'})
        engine.close_leg('btc', 120001)
        engine.close_leg('eth', 120001)
        observed = service(engine).observe(120001)
        self.assertEqual(observed['positions'], [])
        self.assertEqual(D(observed['account']['peak_equity']), peak)
        self.assertEqual(D(observed['account']['allowance_boundary']), peak*D('.9'))

    def test_pretrade_is_clone_of_actual_current_account_and_preserves_original(self):
        engine = ledger_fixture()
        engine._reduce(engine.legs['btc'], D('.137'), 1000, 'intervention', 'fixture')
        original = deepcopy(engine.__dict__)
        record = service(engine).pre_trade(instruction(notional='500', decision_time_ms=1000,
                    source_time_ms=999, future_outcome='must_not_be_in_input'), 1000)
        self.assertEqual(engine.__dict__, original)
        self.assertEqual(D(record['before']['positions'][0]['qty']), D('8.63'))
        self.assertEqual(D(record['hypothetical']['account_changes']['commission']), D('.25'))
        self.assertEqual(D(record['hypothetical']['account_changes']['gross']), D('500'))
        self.assertEqual(D(record['hypothetical']['account_changes']['equity']), D('-.25'))
        self.assertTrue(record['hypothetical']['accepted'])
        self.assertNotIn('future_outcome', record['source_instruction'])

    def test_pretrade_rejection_has_no_fee_or_state_mutation(self):
        engine = ledger_fixture()
        original = deepcopy(engine.__dict__)
        record = service(engine).pre_trade(instruction(notional='10000000'), 0)
        self.assertEqual(engine.__dict__, original)
        self.assertFalse(record['hypothetical']['accepted'])
        self.assertEqual(D(record['hypothetical']['account_changes']['commission']), 0)
        self.assertEqual(record['hypothetical']['events'][0]['reason'], 'insufficient_initial_margin_after_commission')

    def test_pretrade_cannot_import_a_future_instruction(self):
        s = service()
        with self.assertRaisesRegex(ValueError, 'arrival'):
            s.pre_trade(instruction(notional='100', decision_time_ms=60000), 0)
        with self.assertRaisesRegex(ValueError, 'Source execution'):
            s.pre_trade(instruction(notional='100', source_time_ms=1), 0)

    def test_future_ledger_and_wrong_clock_observations_rejected(self):
        engine = ledger_fixture()
        engine.mark(60000, {'BTC':'100','ETH':'50'})
        with self.assertRaisesRegex(ValueError, 'future ledger marks'):
            service(engine).observe(0)
        with self.assertRaisesRegex(ValueError, 'current evolving ledger time'):
            service(engine, clock=lambda: 60000).observe(60001)
        engine.funding('BTC','.001','100',120000,'future')
        with self.assertRaisesRegex(ValueError, 'future ledger events'):
            service(engine).observe(60000)

    def test_links_only_include_sources_available_by_observation(self):
        s = service(source_links={'btc': [dict(source_id='old_metadata',available_at_ms=0),
                                         dict(source_id='future_metadata',available_at_ms=1),
                                         'untimed_future_source']})
        links = s.observe(0)['positions'][0]['source_links']
        self.assertEqual({r['source_id'] for r in links}, {'btc:source','old_metadata'})

    def test_stress_uses_current_quantities_and_keeps_engine_unchanged(self):
        engine = ledger_fixture()
        engine._reduce(engine.legs['btc'],D('.137'),1000,'intervention','fixture')
        original = deepcopy(engine.__dict__)
        result = service(engine).stress(1000, {'BTC':'-.1','ETH':'.2'})
        self.assertEqual(engine.__dict__, original)
        # BTC: 8.63 * -10 = -86.3; ETH: -20 * +10 = -200.
        self.assertEqual(D(result['after_mark']['account']['unrealised']), D('-286.3'))
        self.assertEqual(D(result['after_mark']['account']['gross']), D('1976.7'))
        self.assertEqual(result['after_maintenance']['account']['forced_exits'], 0)

    def test_stress_reports_maintenance_and_closing_costs_separately(self):
        engine = Engine('100','.05','.005')
        engine.mark(0, {'BTC':'100','ETH':'50'})
        engine.instruction(instruction(notional='1000'), 0)
        result = service(engine).stress(0, {'BTC':'-.099'})
        self.assertEqual(D(result['after_mark']['account']['equity']), D('.5'))
        self.assertEqual(result['after_maintenance']['account']['forced_exits'], 1)
        self.assertEqual(D(result['after_maintenance']['account']['cash']), D('.0495'))
        self.assertEqual(result['after_maintenance']['positions'], [])
        self.assertEqual(D(engine.legs['btc']['qty']), D('10'))


if __name__ == '__main__':
    unittest.main()
