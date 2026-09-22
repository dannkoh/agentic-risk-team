"""Offline V1 history fixtures and exact old/new ABI interpretation boundaries."""
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_v1_history as history
from gmx_local_store import parquet_bytes


class V1HistoryTests(unittest.TestCase):
    def setUp(self):
        self.config = {'chain_id': 42161, 'study_start_utc': '2021-09-13T00:00:00Z',
            'study_end_exclusive_utc': '2026-09-13T00:00:00Z',
            'followup_end_exclusive_utc': '2026-09-14T00:00:00Z'}
        self.tasks = history.initial_tasks(self.config)

    def task(self, family):
        return next(task for task in self.tasks if task['contract_family'] == family)

    def fixture(self, layout, values=None):
        values = dict(values or {})
        def value(item):
            if item['name'] in values: return values[item['name']]
            return {'address': '0x' + 'ab' * 20, 'bool': False, 'uint256': str(2 ** 256 - 1),
                    'int256': str(-1), 'bytes32': '0x' + '12' * 32,
                    'address[]': ['0x' + 'ab' * 20, '0x' + 'cd' * 20],
                    'uint256[]': ['0', str(2 ** 256 - 1)]}[item['type']]
        def word(kind, val):
            if kind in ('address', 'bytes32'): return bytes.fromhex(val[2:]).rjust(32, b'\0')
            if kind == 'bool': return int(val).to_bytes(32, 'big')
            return (int(val) % (1 << 256)).to_bytes(32, 'big')
        items = layout['event']['inputs']
        values = {item['name']: value(item) for item in items}
        plain = [item for item in items if not item.get('indexed')]
        topics = [layout['topic']] + ['0x' + word(item['type'], values[item['name']]).hex()
            for item in items if item.get('indexed')]
        heads, tail = [], b''
        for item in plain:
            kind, val = item['type'], values[item['name']]
            if kind.endswith('[]'):
                heads.append((len(plain) * 32 + len(tail)).to_bytes(32, 'big'))
                tail += len(val).to_bytes(32, 'big') + b''.join(word(kind[:-2], v) for v in val)
            else: heads.append(word(kind, val))
        task = self.task(layout['family'])
        log = {'address': task['address'], 'topics': topics, 'data': '0x' + (b''.join(heads) + tail).hex(),
            'blockNumber': '0x64', 'blockHash': '0x' + '11' * 32,
            'transactionHash': '0x' + '22' * 32, 'transactionIndex': '0x1',
            'logIndex': '0x2', 'removed': False}
        return task, log, values

    def test_every_candidate_has_contiguous_full_bounds_and_no_selection_filter(self):
        before = deepcopy(self.config)
        self.assertEqual(len(self.tasks), 252)
        self.assertEqual(len({task['id'] for task in self.tasks}), 252)
        self.assertEqual(history.initial_tasks(self.config), self.tasks)
        self.assertEqual(self.config, before)
        metadata = history.deployment_metadata()
        self.assertEqual(len(metadata), 4)
        for candidate in metadata:
            tasks = sorted((task for task in self.tasks if task['address'] == candidate['address']), key=lambda t: t['start'])
            self.assertEqual(tasks[0]['from_block'], 0)
            self.assertEqual(tasks[0]['start'], 0)
            self.assertEqual(tasks[-1]['end'], 1789344000)
            self.assertTrue(all(a['end'] == b['start'] for a, b in zip(tasks, tasks[1:])))
            self.assertTrue(all('topics' not in task for task in tasks))
            self.assertIsNone(candidate['deployment_block'])
            self.assertFalse(candidate['historical_bytecode_verified'])
            self.assertTrue(candidate['address_sources'])
        self.assertFalse(history.describe()['complete_account_cash_flows'])

    def test_retained_receipt_examples_decode_both_sides_and_preserve_terminal_limits(self):
        rows = []
        fixtures = history.source_bundle()['receipt_fixtures']
        self.assertEqual(len(fixtures), 7)
        for fixture in fixtures:
            log = fixture['log']
            self.assertEqual(fixture['receipt_status'], '0x1')
            self.assertEqual(log['blockHash'], fixture['receipt_block_hash'])
            self.assertEqual(log['transactionHash'], fixture['receipt_transaction_hash'])
            task = dict(self.task(fixture['family']), address=log['address'])
            history.validate_logs(task, [log], 0, 1 << 64)
            row = history.normalise_row(task, log)
            self.assertEqual(row['event_name'], fixture['expected_event_name'])
            self.assertEqual(row['decode_status'], 'decoded_known_event_signature')
            self.assertIsNone(row['timestamp'])
            self.assertEqual(row['data'], log['data'])
            self.assertEqual(row['topics'], log['topics'])
            self.assertEqual(row['blockNumber'], int(log['blockNumber'], 16))
            rows.append(row)
        increase = next(row for row in rows if row['event_name'] == 'ExecuteIncreasePosition')
        self.assertEqual(increase['amountIn'], '2000940986464797594')
        self.assertEqual(increase['sizeDelta'], '103313505387752646077709000000000000')
        self.assertIsNone(increase['request_identity'])
        cancel = next(row for row in rows if row['event_name'] == 'CancelDecreasePosition')
        self.assertEqual(cancel['request_action'], 'cancel')
        self.assertFalse(cancel['cancellation_is_cash_refund_proof'])
        self.assertFalse(cancel['native_refund_verified'])
        self.assertEqual(cancel['request_identity_status'], 'requires_transaction_calldata_join')
        order = next(row for row in rows if row['event_name'] == 'ExecuteIncreaseOrder')
        self.assertFalse(order['isLong'])
        self.assertTrue(increase['isLong'])
        self.assertTrue(order['request_identity'].endswith(':0x361ceaebdb56278c6249763bc36e50a8bff10726:1'))
        import pyarrow.parquet as pq
        rebuilt = pq.read_table(io.BytesIO(parquet_bytes(rows))).to_pylist()
        self.assertEqual([row['sizeDelta'] for row in rebuilt], [row['sizeDelta'] for row in rows])

    def test_all_source_layouts_preserve_dynamic_arrays_and_uint256_without_floats(self):
        layouts = history.source_bundle()['layouts']
        self.assertEqual(len(layouts), 46)
        for layout in layouts:
            with self.subTest(signature=layout['signature']):
                task, log, expected = self.fixture(layout)
                decoded = history.decode_log(task, log)
                self.assertEqual(decoded['fields'], expected)
                self.assertEqual(decoded['name'], layout['event']['name'])
                row = history.normalise_row(task, log)
                self.assertEqual(json.loads(row['event_fields_raw_json']), expected)
                self.assertEqual(row['blockNumber'], 100)
                self.assertFalse(row['full_historical_rule_state_verified'])
                self.assertFalse(row['settlement_complete'])

    def test_old_and_new_create_signatures_keep_source_block_distinct_from_native_block(self):
        layouts = [item for item in history.source_bundle()['layouts']
                   if item['event']['name'] == 'CreateIncreasePosition']
        self.assertEqual(sorted(len(item['event']['inputs']) for item in layouts), [13, 14])
        for layout in layouts:
            task, log, _ = self.fixture(layout, {'blockNumber': '999', 'blockTime': '1660000000', 'index': '7'})
            row = history.normalise_row(task, log)
            self.assertEqual(row['blockNumber'], 100)
            self.assertEqual(row['source_reported_request_block_raw'], '999')
            self.assertEqual(row['source_reported_request_time_raw'], '1660000000')
            self.assertIsNone(row['timestamp'])
            self.assertTrue(row['request_is_candidate_observation'])
            self.assertTrue(row['request_identity'].endswith(':7'))

    def test_configuration_and_update_events_remain_distinct_from_execution_outcomes(self):
        for name, category, action in [('SetMaxGlobalSizes', 'configuration', None),
            ('UpdateMinExecutionFee', 'configuration', None), ('Initialize', 'initialization', None),
            ('UpdateIncreaseOrder', 'request', 'update'), ('CancelSwapOrder', 'request', 'cancel')]:
            layout = next(item for item in history.source_bundle()['layouts'] if item['event']['name'] == name)
            task, log, _ = self.fixture(layout)
            row = history.normalise_row(task, log)
            self.assertEqual(row['event_category'], category)
            self.assertEqual(row['request_action'], action)
            self.assertEqual(row['configuration_write_observed'], category in ('configuration', 'initialization'))
            if category != 'request': self.assertIsNone(row['account'])

    def test_feed_prices_are_not_config_state_and_unknown_deployment_is_not_queued(self):
        layout = next(item for item in history.source_bundle()['layouts'] if item['event']['name'] == 'SetPrice')
        task, log, _ = self.fixture(layout, {'price': '123456789012345678901234567890'})
        row = history.normalise_row(task, log)
        self.assertEqual(row['event_category'], 'oracle_observation')
        self.assertFalse(row['configuration_write_observed'])
        self.assertEqual(row['oracle_price_raw'], '123456789012345678901234567890')
        self.assertIsNone(row['oracle_price_scale'])
        self.assertFalse(any(task['contract_family'] == 'VaultPriceFeed' for task in self.tasks))
        gaps = history.describe()['gaps']
        self.assertIsNone(next(gap for gap in gaps if gap['component'] == 'VaultPriceFeed')['address'])

    def test_unknown_and_malformed_layouts_keep_raw_evidence_without_false_decoding(self):
        layout = next(item for item in history.source_bundle()['layouts'] if item['event']['name'] == 'CreateIncreasePosition')
        task, log, _ = self.fixture(layout)
        malformed = dict(log, data='0x' + '00' * 32 + log['data'][66:])
        history.validate_logs(task, [malformed], 100, 101)
        row = history.normalise_row(task, malformed)
        self.assertEqual(row['decode_status'], 'known_signature_decode_gap')
        self.assertEqual(row['data'], malformed['data'])
        self.assertIsNone(row['account'])
        unknown = dict(log, topics=['0x' + 'ff' * 32])
        self.assertEqual(history.normalise_row(task, unknown)['decode_status'], 'unknown_signature_raw_retained')
        for bad in (dict(log, removed=True), dict(log, address='0x' + '00' * 20), dict(log, blockNumber='0x65')):
            with self.assertRaises(ValueError): history.validate_logs(task, [bad], 100, 101)
        with self.assertRaises(ValueError): history.validate_logs(task, [log, log], 100, 101)


if __name__ == '__main__': unittest.main()
