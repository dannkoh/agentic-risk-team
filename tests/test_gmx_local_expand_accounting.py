"""Accounting planner upgrade, native reuse and durable interrupted expansion."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_cohort as cohort
import gmx_local_expand as expansion
import gmx_local_v2_accounting as accounting

ACCOUNT = '0x' + '11' * 20
MARKET = '0x' + '22' * 20
OTHER_MARKET = '0x' + '33' * 20


class FakeStore:
    def __init__(self, root):
        import threading
        self.root = Path(root)
        self.state_lock = threading.RLock()
        self.config = {'chain_id': 42161, 'data_root': str(root), 'reference_root': str(root),
            'study_start_utc': '2021-09-13T00:00:00Z', 'study_end_exclusive_utc': '2023-08-31T00:00:00Z',
            'followup_end_exclusive_utc': '2023-09-01T00:00:00Z', 'additional_accounting_collection': True}
        self.fail_append_at = None
        self.append_calls = 0
        self.saved_states = []

    def save(self, relative, value):
        if relative == expansion.STATE_PATH: self.saved_states.append(deepcopy(value))
        self.write_bytes(relative, json.dumps(value).encode())

    def write_bytes(self, relative, body, immutable=False):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if immutable and path.exists():
            assert path.read_bytes() == body
        else:
            path.write_bytes(body)

    def append(self, relative, value):
        self.append_calls += 1
        if self.append_calls == self.fail_append_at: raise RuntimeError('injected interrupted append')
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a') as f: f.write(json.dumps(value) + '\n')


class ExpansionAccountingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = FakeStore(self.tmp.name)
        self.batch = {**cohort.account_batches([ACCOUNT])[0], 'journal_status': 'complete'}
        self.state = {'schema_version': 2, 'planned_query_spellings': [ACCOUNT],
                      'account_batches': [self.batch], 'unrelated_future_marker': 'preserve-me'}
        self.store.save(expansion.STATE_PATH, self.state)

    def tearDown(self): self.tmp.cleanup()

    def state_on_disk(self):
        return json.loads((self.store.root / expansion.STATE_PATH).read_text())

    def native_task(self, market, *, start=None, end=None):
        return {'id': 'native:' + market, 'entity': 'marketAccountingUpdates',
            'source_module': accounting.MODULE, 'protocol': 'v2', 'dialect': 'rpc_logs',
            'url': accounting.RPC_URL, 'address': accounting.EMITTER,
            'start': start if start is not None else expansion.v2._epoch(accounting.START),
            'end': end if end is not None else expansion.v2._epoch(self.store.config['followup_end_exclusive_utc']),
            'topics': [list(accounting.ABI_SIGNATURES), [accounting.hexhash(n.encode()) for n in accounting.MARKET_EVENTS],
                       [accounting._address_topic(market)]]}

    def mocked_inputs(self):
        stack = ExitStack()
        inventory = [{'account_canonical': ACCOUNT, 'source_spellings': [ACCOUNT],
                      'observed_decision_protocols': ['v2'], 'undated_activity_seen': False}]
        patches = [
            patch.object(expansion.v2, 'market_definitions', return_value=[]),
            patch.object(expansion, '_snapshot_inputs', return_value=([], {}, [])),
            patch.object(expansion, '_discover', return_value=(inventory, [], {}, {})),
            patch.object(expansion, '_checksum_function', return_value=(None, {'reason': 'fixture'})),
            patch.object(expansion, '_coverage', return_value=[]),
            patch.object(expansion.cohort, 'account_tasks', side_effect=AssertionError('Old batch must remain complete')),
            patch.object(expansion.cohort, 'exposure_dependencies', return_value={
                'market_ids': [MARKET], 'tokens': [], 'unresolved_market_mappings': []}),
            patch.object(expansion.cohort, 'dependency_tasks', return_value=[]),
            patch.object(expansion.v1, 'graph_tasks', return_value=[]),
            patch.object(expansion, 'oracle_dependency_tasks', return_value=([], {})),
            patch.object(expansion, '_covering_scheduled', side_effect=AssertionError('Native task reached GraphQL helper')),
            patch.object(expansion, 'parquet_bytes', side_effect=lambda rows: json.dumps(rows, sort_keys=True).encode()),
        ]
        for item in patches: stack.enter_context(item)
        return stack

    def test_disabled_gate_preserves_markers_without_calling_adapter(self):
        self.store.config.pop('additional_accounting_collection')
        self.state.update(accounting_planner_version=7, accounting_planned_batch_ids=['old'],
                          accounting_planned_market_ids=[MARKET])
        self.store.save(expansion.STATE_PATH, self.state)
        with self.mocked_inputs(), patch.object(accounting, 'account_tasks') as accounts, patch.object(accounting, 'market_tasks') as markets:
            result = expansion.expand(self.store, [])
        accounts.assert_not_called(); markets.assert_not_called()
        saved = self.state_on_disk()
        self.assertEqual(saved['accounting_planner_version'], 7)
        self.assertEqual(saved['accounting_planned_batch_ids'], ['old'])
        self.assertEqual(saved['accounting_planned_market_ids'], [MARKET])
        self.assertEqual(saved['unrelated_future_marker'], 'preserve-me')
        self.assertEqual(result['accounting_expansion'], {'enabled': False})

    def test_interrupted_existing_batch_upgrade_resumes_without_duplicate_journal(self):
        proposed = [{'id': 'new-claims', 'entity': 'claimActions', 'protocol': 'v2', 'dialect': 'squid'},
                    {'id': 'new-address-logs', 'entity': 'accountingAddressEvents', 'protocol': 'v2', 'dialect': 'rpc_logs'}]
        self.store.fail_append_at = 2
        with self.mocked_inputs(), patch.object(accounting, 'account_tasks', return_value=proposed) as accounts, \
                patch.object(accounting, 'market_tasks', return_value=[self.native_task(MARKET)]) as markets:
            with self.assertRaisesRegex(RuntimeError, 'interrupted append'):
                expansion.expand(self.store, [])
            saved = self.state_on_disk()
            self.assertNotIn('accounting_planner_version', saved)
            self.assertNotIn('accounting_planned_batch_ids', saved)
            self.assertEqual(saved['account_batches'][0]['journal_status'], 'complete')
            self.store.fail_append_at = None
            result = expansion.expand(self.store, [])
            self.assertEqual(result['accounting_tasks_newly_journalled'], 2)
            saved = self.state_on_disk()
            self.assertEqual(saved['accounting_planned_batch_ids'], [self.batch['batch_id']])
            self.assertEqual(saved['accounting_planner_version'], expansion.ACCOUNTING_PLANNER_VERSION)
            self.assertEqual(saved['accounting_planned_market_ids'], [MARKET])
            self.assertEqual(saved['unrelated_future_marker'], 'preserve-me')
            third = expansion.expand(self.store, [])
            self.assertEqual(third['accounting_tasks_newly_journalled'], 0)
            self.assertEqual(accounts.call_count, 2)
            self.assertEqual(markets.call_count, 2)
        journal = [json.loads(line) for line in (self.store.root / 'manifests/related-tasks.jsonl').read_text().splitlines()]
        self.assertEqual([row['id'] for row in journal], ['new-claims', 'new-address-logs', 'native:' + MARKET])

    def test_current_marker_only_skips_previously_planned_batches(self):
        new_batch = {**cohort.account_batches(['0x' + '44' * 20])[0], 'journal_status': 'pending'}
        state = {**self.state, 'accounting_planner_version': expansion.ACCOUNTING_PLANNER_VERSION,
                 'accounting_planned_batch_ids': [self.batch['batch_id']]}
        with patch.object(accounting, 'account_tasks', return_value=[]) as accounts:
            _, _, markers, plan = expansion._accounting_plans(self.store.config, state, [self.batch, new_batch], [], [])
        accounts.assert_called_once_with(self.store.config, new_batch['account_in'])
        self.assertEqual(set(markers['accounting_planned_batch_ids']), {self.batch['batch_id'], new_batch['batch_id']})
        self.assertEqual(plan['account_batches_needing_planning'], [new_batch['batch_id']])
        state['accounting_planner_version'] = 0
        with patch.object(accounting, 'account_tasks', return_value=[]) as accounts:
            expansion._accounting_plans(self.store.config, state, [self.batch, new_batch], [], [])
        self.assertEqual(accounts.call_count, 2)

    def test_native_market_reuse_requires_all_names_and_contiguous_interval(self):
        existing = self.native_task(MARKET)
        missing_name = self.native_task(OTHER_MARKET)
        missing_name['topics'][1] = missing_name['topics'][1][:-1]
        with patch.object(accounting, 'market_tasks', return_value=[{'id': 'new-native'}]) as markets:
            _, shared, markers, plan = expansion._accounting_plans(
                self.store.config, {}, [], [MARKET, OTHER_MARKET], [existing, missing_name])
        markets.assert_called_once_with(self.store.config, [OTHER_MARKET])
        self.assertEqual(shared, [{'id': 'new-native'}])
        self.assertEqual(plan['market_ids_already_covered_by_exact_native_filters'], [MARKET])
        self.assertEqual(markers['accounting_planned_market_ids'], [MARKET, OTHER_MARKET])
        # One block of temporal coverage must not stand in for the entire month.
        existing['end'] -= 1
        with patch.object(accounting, 'market_tasks', return_value=[]) as markets:
            expansion._accounting_plans(self.store.config, {}, [], [MARKET], [existing])
        markets.assert_called_once_with(self.store.config, [MARKET])


if __name__ == '__main__': unittest.main()
