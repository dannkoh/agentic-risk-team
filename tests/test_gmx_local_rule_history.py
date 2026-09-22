import copy
import io
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_rule_history as rules

REFERENCE = Path('/Users/daniel/Datasets/gmx-arbitrum/work/reference-handoff-2026-09-14/agentic-risk-team-handoff')
CONFIG = {'reference_root': str(REFERENCE), 'study_start_utc': '2021-09-13T00:00:00Z',
          'study_end_exclusive_utc': '2026-09-13T00:00:00Z', 'followup_end_exclusive_utc': '2026-09-14T00:00:00Z'}


def synthetic(i, block=None):
    return {'id': '0x' + f'{i:064x}', 'hash': '0x' + f'{i:064x}',
            'blockHash': '0x' + 'a' * 64, 'blockNumber': str(block if block is not None else i),
            'transactionIndex': str(i), 'timeStamp': '10', 'from': '0x' + 'b' * 40,
            'to': rules.DATASTORE, 'contractAddress': '', 'input': '0x', 'value': '0',
            'isError': '0', 'txreceipt_status': '1'}


class RulePagingTests(unittest.TestCase):
    def setUp(self):
        self.task = {'id': 'v2:directRuleTransactions:test', 'protocol': 'v2', 'address': rules.DATASTORE,
                     'from_block': 0, 'to_block_exclusive': 100, 'start': 0, 'end': 100,
                     'page_size': 2, 'pagination_record_cap': 4}

    def test_full_cap_never_claims_empty_terminal_and_split_preserves_identity(self):
        before = copy.deepcopy(self.task)
        first = rules.validate_page(self.task, [synthetic(1), synthetic(2)])
        self.assertFalse(first['complete']); self.assertFalse(first['split_required'])
        second = rules.validate_page(self.task, [synthetic(3), synthetic(4)], first['next_cursor'])
        self.assertFalse(second['complete']); self.assertTrue(second['split_required'])
        with self.assertRaises(ValueError): rules.query(self.task, second['next_cursor'])
        children = rules.split_tasks(self.task)
        self.assertEqual([(x['from_block'], x['to_block_exclusive']) for x in children], [(0, 50), (50, 100)])
        self.assertEqual(self.task, before)
        self.assertEqual(rules.normalise_row(children[0], synthetic(4))['native_transaction_id'],
                         rules.normalise_row(self.task, synthetic(4))['native_transaction_id'])
        single = {**self.task, 'from_block': 0, 'to_block_exclusive': 1, 'pagination_record_cap': 2}
        result = rules.validate_page(single, [synthetic(1, 0), synthetic(2, 0)])
        self.assertEqual(result['gap'], 'single_block_explorer_cap'); self.assertEqual(rules.split_tasks(single), [])

    def test_empty_response_requires_success_and_short_page_below_cap(self):
        response = {'status': '0', 'message': 'No transactions found', 'result': []}
        self.assertEqual(rules.parse(self.task, response), [])
        self.assertIsNone(rules.response_validation_error(self.task, None, response))
        self.assertTrue(rules.validate_page(self.task, [])['complete'])
        for bad in [{'status': '0', 'message': 'NOTOK', 'result': 'Max rate limit reached'},
                    {'status': '0', 'message': 'No transactions found', 'result': None},
                    {'status': '1', 'message': 'OK', 'result': '[]'}]:
            self.assertIsNotNone(rules.response_validation_error(self.task, None, bad))
            with self.assertRaises(ValueError): rules.parse(self.task, bad)
        first = rules.validate_page(self.task, [synthetic(1), synthetic(2)])
        last = rules.validate_page(self.task, [synthetic(3)], first['next_cursor'])
        self.assertTrue(last['complete']); self.assertEqual(last['next_cursor']['seen_rows'], 3)

    def test_native_bounds_page_order_and_offset_are_validated(self):
        params = parse_qs(urlsplit(rules.query(self.task)).query)
        self.assertEqual(params['endblock'], ['99']); self.assertEqual(params['sort'], ['asc'])
        page = rules.validate_page(self.task, [synthetic(1), synthetic(2)])
        with self.assertRaises(ValueError): rules.validate_page(self.task, [synthetic(2)], page['next_cursor'])
        with self.assertRaises(ValueError): rules.validate_page(self.task, [synthetic(3)], page['next_cursor'], 1)
        with self.assertRaises(ValueError): rules.validate_page(self.task, [], {'page': 2})
        for bad in [synthetic(100), {**synthetic(1), 'blockNumber': True},
                    {**synthetic(1), 'to': '0x' + 'c' * 40}, {**synthetic(1), 'timeStamp': '100'}]:
            with self.assertRaises(ValueError): rules.validate_page(self.task, [bad])


@unittest.skipUnless(REFERENCE.exists(), 'Frozen handoff is not installed')
class RuleReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.description = rules.describe(CONFIG)
        cls.task = {**cls.description['contracts'][0], 'from_block': 107737251,
                    'to_block_exclusive': 504548786, 'start': 0, 'end': 1789344000,
                    'page_size': 1000, 'pagination_record_cap': 10000}
        cls.response = json.loads((REFERENCE / rules.RULES / 'datastore-setup-transactions-page1.json').read_text())
        cls.rows = rules.parse(cls.task, cls.response)

    def test_retained_696_and_27_relevant_writes_exactly_decode(self):
        self.assertEqual(len(self.rows), 696)
        self.assertTrue(rules.validate_page(self.task, self.rows)['complete'])
        by_hash = {r['hash'].lower(): r for r in self.rows}
        relevant = json.loads((REFERENCE / rules.RULES / 'direct-setting-writes.json').read_text())
        self.assertEqual(len(relevant), 27)
        for expected in relevant:
            row = by_hash[expected['transaction_hash']]
            actual = rules.normalise_row(self.task, row)
            args = json.loads(actual['setter_arguments_json'])
            self.assertEqual((args['key'], args['value']), (expected['key'], expected['value']))
            self.assertFalse(actual['direct_successful_write_verified'])
            self.assertIsNone(actual['timestamp'])
        tasks = rules.initial_tasks(CONFIG)
        self.assertEqual(len(tasks), 104)
        self.assertEqual({task['protocol'] for task in tasks if task.get('from_block') == 0}, {'v1','v2'})
        self.assertEqual(len({x['id'] for x in tasks}), len(tasks))
        self.assertTrue(any(t.get('from_block') == 0 and t['protocol'] == 'v1' for t in tasks))
        self.assertTrue(all(t['address'] in [rules.DATASTORE, rules.VAULT] for t in tasks))
        self.assertTrue(all(t['end'] <= 1789344000 for t in tasks))

    def test_successful_direct_write_requires_matching_native_evidence(self):
        records = json.loads((REFERENCE / rules.RULES / 'setting-transaction-corroboration.json').read_text())
        identity, native = next(iter(records.items()))
        row = next(r for r in self.rows if r['hash'].lower() == identity)
        confirmed = rules.confirm_direct_write(self.task, row, native['transaction_response'], native['receipt_response'])
        self.assertTrue(confirmed['direct_successful_write_verified'])
        self.assertEqual(confirmed['receipt_log_count'], 0)  # Real successful silent write.
        self.assertFalse(confirmed['effective_rule_interval_verified'])
        bad = copy.deepcopy(native['receipt_response']); bad['result']['status'] = '0x0'
        self.assertFalse(rules.confirm_direct_write(self.task, row, native['transaction_response'], bad)['direct_successful_write_verified'])
        bad['result']['blockHash'] = '0x' + 'f' * 64
        with self.assertRaises(ValueError): rules.confirm_direct_write(self.task, row, native['transaction_response'], bad)
        tickets = rules.receipt_tickets(self.task, self.rows)
        self.assertEqual(len(tickets), 1314)
        self.assertEqual({x['evidence_kind'] for x in tickets}, {'transaction', 'receipt'})

    def test_abi_precision_and_reference_serialization_without_dataset_writes(self):
        source = next(r for r in self.rows if r['input'].startswith('0xe2a4853a'))
        huge = {**source, 'input': source['input'][:74] + f'{(1 << 255) + 42:064x}'}
        normalized = rules.normalise_row(self.task, huge)
        self.assertEqual(json.loads(normalized['setter_arguments_json'])['value'], str((1 << 255) + 42))
        self.assertEqual(normalized['input'], huge['input'])
        from gmx_local_store import parquet_bytes
        import pyarrow.parquet as pq
        roundtrip = pq.read_table(io.BytesIO(parquet_bytes([normalized]))).to_pylist()[0]
        self.assertEqual(roundtrip['input'], huge['input'])
        self.assertEqual(roundtrip['setter_arguments_json'], normalized['setter_arguments_json'])
        class FakeStore:
            root = Path('/Users/daniel/Datasets/gmx-arbitrum')
            config = CONFIG
            def __init__(self): self.files = {}; self.manifests = {}
            def write_bytes(self, path, body, immutable=False):
                if path in self.files: self.assert_same(path, body)
                self.files[path] = body
            def assert_same(self, path, body):
                if self.files[path] != body: raise AssertionError('Non-idempotent reference output')
            def save(self, path, value): self.manifests[path] = value
        store = FakeStore(); first = rules.prepare_reference(store); second = rules.prepare_reference(store)
        self.assertEqual(first, second); self.assertEqual(first['outputs'][0]['rows'], 696)
        self.assertEqual(len(store.files), 2)
        self.assertFalse(any(p.endswith('.json') or p.startswith('raw/') for p in store.files))


if __name__ == '__main__': unittest.main()
