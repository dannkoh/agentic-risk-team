"""Consumer wiring, source alignment and account separation.

The small provider is a contract fixture. Numerical calculations and actual
data integration are independently checked by the shared-layer tests/audit.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.data import Market, sha
from gmx_pilot.engine import Engine
from gmx_pilot.model_runtime import tool_definitions
from gmx_pilot.monitor_runtime import AccountRuntime
from gmx_pilot.observations import ObservationService, SharedMarketHistory


class Provider:
    def __init__(self, manifest, delay=0):
        self.availability_delay_ms = delay
        self.provenance = dict(source_manifest=dict(path=str(manifest), sha256=sha(manifest)))
        self.reads = []

    def snapshot(self, at, assets=None):
        return dict(market_observation_id=f'fixture:{at}', observation_time_ms=at,
                    assets=dict(BTC=dict(values=dict(example_return=0.01))),
                    scope='account-independent fixture')

    def read(self, symbol, **kwargs):
        self.reads.append(dict(symbol=symbol, **kwargs))
        return deepcopy(self.reads[-1])

    def catalog(self):
        return dict(features=[dict(name='example_return', unit='fraction')])


class SharedMarketConsumerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manifest = self.root/'_control/manifests/binance-files.json'
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_text(json.dumps(dict(files=[])))
        self.provider = Provider(self.manifest)
        self.market = Market({'BTC': {}, 'ETH': {}}, [])

    def tearDown(self):
        self.temp.cleanup()

    def history(self, **kwargs):
        return SharedMarketHistory(self.market, canonical_root=self.root,
            shared_feature_reader=self.provider, **kwargs)

    def test_snapshot_same_for_monitor_pretrade_and_other_account_without_ledger_mutation(self):
        history = self.history()
        first, second = Engine('10000', '.1', '.005'), Engine('20000', '.1', '.005')
        for engine in (first, second):
            engine.mark(180000, {'BTC': '100', 'ETH': '50'})
        kwargs = dict(history=history, scenario='A_10000', policy='fixture', clock=lambda: 180000)
        one = ObservationService(first, account='first', run_id='first', **kwargs)
        two = ObservationService(second, account='second', run_id='second', **kwargs)
        before = deepcopy(first.snapshot())
        request = dict(leg_id='btc', asset='BTC', side=1, kind='increase', notional='1000',
                       source_id='arriving', source_sequence=1, decision_time_ms=180000)
        monitor, pretrade, other = one.observe(180000), one.pre_trade(request, 180000), two.observe(180000)
        self.assertEqual(monitor['market'], pretrade['market'])
        self.assertEqual(monitor['market'], other['market'])
        self.assertNotEqual(monitor['account']['equity'], other['account']['equity'])
        self.assertNotIn('source_instruction', monitor)
        self.assertEqual(pretrade['source_instruction']['source_id'], 'arriving')
        self.assertTrue(pretrade['hypothetical']['accepted'])
        self.assertEqual(first.snapshot(), before)
        self.assertFalse(any(k in monitor['market'] for k in ('account', 'positions', 'hypothetical')))

    def test_source_mismatch_cannot_be_hidden_by_matching_symbols(self):
        self.provider.provenance['source_manifest']['sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'canonical replay source'):
            self.history()

    def test_missing_source_identity_and_mismatched_delay_fail(self):
        with self.assertRaisesRegex(ValueError, 'same availability delay'):
            self.history(availability_delay_ms=1)
        with self.assertRaisesRegex(ValueError, 'canonical replay source'):
            SharedMarketHistory(self.market, shared_feature_reader=self.provider)
        with self.assertRaisesRegex(ValueError, 'cannot be mixed'):
            self.history(feature_reader=object())

    def test_tools_bind_reads_to_runtime_clock_and_allow_caller_selected_history(self):
        history = self.history()
        runtime = SimpleNamespace(history=history, now=180000)
        result = AccountRuntime._tool(runtime, 'market_features', dict(asset='ETH_BTC',
            start_ms=-10000000, end_ms=9999999, columns=['arbitrary_supported_column']))
        self.assertEqual(result['observation_time_ms'], 180000)
        self.assertEqual(result['start_ms'], -10000000)
        self.assertEqual(result['end_ms'], 9999999)
        self.assertEqual(result['columns'], ['arbitrary_supported_column'])
        self.assertEqual(result['symbol'], 'ETH_BTC')
        latest = AccountRuntime._tool(runtime, 'market_features', dict(asset='BTC'))
        self.assertEqual(latest['symbol'], 'BTCUSDT')
        self.assertIsNone(latest['start_ms'])
        self.assertEqual(AccountRuntime._tool(runtime, 'feature_catalog', {}), self.provider.catalog())

    def test_market_settlements_are_exposed_without_future_rates(self):
        history = SharedMarketHistory(Market({'BTC': {}, 'ETH': {}}, [
            dict(asset='BTC', time_ms=100, rate='.0001', source_id='settled'),
            dict(asset='BTC', time_ms=201, rate='.99', source_id='future')]))
        runtime = SimpleNamespace(history=history, now=200)
        result = AccountRuntime._tool(runtime, 'funding_history', dict(asset='BTC', start_ms=0, end_ms=999))
        self.assertEqual([r['source_id'] for r in result['rows']], ['settled'])
        self.assertTrue(result['future_excluded'])
        self.assertIn('not account payments', result['meaning'])

    def test_tools_available_during_review_and_reflection_without_fixed_columns(self):
        for reflection in (False, True):
            tools = {row['name']: row for row in tool_definitions(reflection)}
            self.assertTrue({'feature_catalog', 'market_features', 'funding_history', 'indicators', 'market_history'} <= tools.keys())
            self.assertEqual(tools['market_features']['parameters']['required'], ['asset'])
            self.assertNotIn('enum', tools['market_features']['parameters']['properties']['columns']['items'])

    def test_requested_current_state_keeps_configured_legacy_calculation_window(self):
        market = Market({'BTC': {}, 'ETH': {}}, [])
        history = SharedMarketHistory(market)
        engine = Engine('10000', '.1', '.005')
        observations = ObservationService(engine, history, account='a', run_id='r',
            scenario='A_10000', policy='fixture', clock=lambda: 180000)
        runtime = SimpleNamespace(observations=observations, now=180000,
                                  config=dict(indicator_lookback_minutes=120))
        state = AccountRuntime._tool(runtime, 'current_state', {})
        self.assertEqual(state['market']['BTC']['indicators']['settings']['lookback_minutes'], 120)


if __name__ == '__main__':
    unittest.main()
