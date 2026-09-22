from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_transfers as transfers
from gmx_local_store import parquet_bytes

TOKEN = '0xaf88d065e77c8cc2239327c5edb3a432268e5831'
ACCOUNT = '0x0e3552f96366e5546e3ff8ff285dbeabbc44dfd0'
ESCROW = '0x31ef83a530fde1b38ee9a18093a333d8bbbc40d5'
REFERENCE = Path('/Users/daniel/Datasets/gmx-arbitrum/work/reference-handoff-2026-09-14/agentic-risk-team-handoff/.local/gmx-audit/v2')


def log(sender=ACCOUNT, receiver=ESCROW, amount=1000000000, token=TOKEN, index=4):
    # Selected native receipt Transfer, with setters for invalid-response tests.
    return {'address': token, 'topics': [transfers.TRANSFER_TOPIC, transfers._address_topic(sender), transfers._address_topic(receiver)],
            'data': '0x' + f'{amount:064x}', 'blockNumber': '0xb8b0854',
            'transactionHash': '0x5de8bbfe8f07eacf5943f5e0063e2e0e00b887070e57bddf5f36ae395e4617f6',
            'transactionIndex': '0x2', 'blockHash': '0x2ceeb719207adf8d0408e2b670c4f017e7b6f919fdc1d98dc7d7a30d4f5e3fc0',
            'logIndex': hex(index), 'removed': False}


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.config = {'chain_id': 42161, 'followup_end_exclusive_utc': '2026-09-14T00:00:00Z',
                       'frozen_end_block_exclusive': 504898685}
        self.anchor = {'protocol': 'v2', 'token': TOKEN, 'account': ACCOUNT, 'counterparty': ESCROW,
                       'from_block': 193660000, 'to_block_exclusive': 193670000,
                       'start': 1711238400, 'end': 1711324800,
                       'evidence_refs': [{'source_ref': 'reference/receipts.json', 'source_sha256': 'a' * 64}]}

    def outgoing(self, anchor=None):
        return next(t for t in transfers.tasks(self.config, [anchor or self.anchor]) if t['direction'] == 'account_to_counterparty')

    def test_tasks_are_exact_frozen_directions_and_immutable_with_dedup(self):
        before = deepcopy(self.anchor); planned = transfers.tasks(self.config, [self.anchor])
        self.assertEqual(len(planned), 2)
        for task in planned:
            self.assertEqual(task['address'], TOKEN); self.assertEqual(task['accounts'], [ACCOUNT])
            self.assertEqual(task['counterparty'], ESCROW)
            self.assertEqual(task['from_block'], 193660000); self.assertEqual(task['to_block_exclusive'], 193670000)
            self.assertEqual(len(task['topics']), 3); self.assertNotIn(None, task['topics'])
            self.assertFalse(task['complete_account_cash_flows'])
        self.assertEqual(transfers.tasks(self.config, [self.anchor], planned), [])
        self.assertEqual(self.anchor, before)
        recased = {**self.anchor, 'token': '0x' + TOKEN[2:].upper(), 'accounts': [ACCOUNT, ACCOUNT]}
        recased.pop('account')
        self.assertEqual(transfers.tasks(self.config, [recased]), planned)
        newer = {**self.anchor, 'evidence_refs': [{'source_ref': 'another-proof', 'source_sha256': 'b' * 64}]}
        prior = deepcopy(planned)
        self.assertEqual(transfers.tasks(self.config, [newer], planned), [])
        self.assertEqual(planned, prior)  # Caller journals newer proof separately.
        self.assertEqual(transfers.tasks(self.config, [self.anchor, newer]), transfers.tasks(self.config, [newer, self.anchor]))

    def test_batched_account_or_does_not_expand_token_or_counterparty_scope(self):
        second = '0x' + 'b' * 40
        anchor = {**self.anchor, 'accounts': [second, ACCOUNT]}; anchor.pop('account')
        task = self.outgoing(anchor)
        self.assertIsInstance(task['topics'][1], list); self.assertIsInstance(task['topics'][2], str)
        valid = log(sender=second)
        transfers.validate_logs(task, [valid], 193660000, 193670000)
        row = transfers.normalize_log(task, valid)
        self.assertEqual(row['candidate_accounts'], [second]); self.assertNotIn(ACCOUNT, row['candidate_roles_json'])
        self.assertFalse(row['account_attribution_verified']); self.assertFalse(row['cash_boundary_classification_verified'])
        for foreign in [log(sender='0x' + 'c' * 40), log(receiver=second), log(token='0x' + 'd' * 40)]:
            with self.assertRaises(ValueError): transfers.validate_logs(task, [foreign], 193660000, 193670000)
        invalid = deepcopy(task); invalid['topics'][2] = [invalid['topics'][2]]
        with self.assertRaises(ValueError): transfers.validate_logs(invalid, [], 193660000, 193670000)
        reversed_accounts = {**anchor, 'accounts': list(reversed(anchor['accounts']))}
        self.assertEqual(transfers.tasks(self.config, [anchor]), transfers.tasks(self.config, [reversed_accounts]))

    def test_missing_evidence_wildcards_and_outside_frozen_bounds_rejected(self):
        for changes in [{'token': []}, {'counterparty': transfers.ZERO}, {'account': transfers.ZERO},
                        {'from_block': True}, {'end': 1789344001}, {'to_block_exclusive': 504898686},
                        {'from_block': 193670000}, {'evidence_refs': []},
                        {'evidence_refs': [{'source_ref': 'unhashed'}]}]:
            with self.subTest(changes=changes), self.assertRaises((ValueError, TypeError)):
                transfers.tasks(self.config, [{**self.anchor, **changes}])
        for accounts in [[], [ACCOUNT] * 101, 'all']:
            anchor = {**self.anchor, 'accounts': accounts}; anchor.pop('account')
            with self.assertRaises(ValueError): transfers.tasks(self.config, [anchor])
        with self.assertRaises(KeyError): transfers.tasks({'followup_end_exclusive_utc': self.config['followup_end_exclusive_utc']}, [self.anchor])

    def test_decode_uint256_mint_burn_self_zero_and_parquet_exactness(self):
        cases = [log(amount=(1 << 256) - 1), log(sender=transfers.ZERO), log(receiver=transfers.ZERO),
                 log(sender=ACCOUNT, receiver=ACCOUNT, amount=0)]
        decoded = [transfers.decode_transfer(item) for item in cases]
        self.assertEqual(decoded[0]['amount_raw'], str((1 << 256) - 1))
        self.assertTrue(decoded[1]['is_mint']); self.assertTrue(decoded[2]['is_burn'])
        self.assertTrue(decoded[3]['is_self_transfer']); self.assertTrue(decoded[3]['is_zero_amount'])
        for item, row in zip(cases, decoded):
            self.assertEqual(json.loads(row['source_raw_json']), item)
            self.assertIsNone(row['timestamp']); self.assertIsNone(row['token_decimals'])
            self.assertFalse(row['native_eth_delivery_verified']); self.assertFalse(row['settlement_complete'])
        import pyarrow.parquet as pq
        restored = pq.ParquetFile(io.BytesIO(parquet_bytes(decoded))).read().to_pylist()
        self.assertEqual([r['source_raw_json'] for r in restored], [r['source_raw_json'] for r in decoded])
        self.assertEqual(restored[0]['amount_raw'], str((1 << 256) - 1))
        self.assertEqual(transfers.decode_transfer(log(), protocol='v1')['native_source_id'], transfers.decode_transfer(log(), protocol='v2')['native_source_id'])

    def test_wrong_abi_removed_duplicates_native_bounds_and_conflicts(self):
        task = self.outgoing(); good = log()
        self.assertIsNone(transfers.decode_transfer({**good, 'topics': ['0x' + '0' * 64]}))
        self.assertIsNone(transfers.decode_transfer({**good, 'topics': good['topics'] + ['0x' + '0' * 64], 'data': '0x'}))
        for bad in [{**good, 'data': '0x'}, {**good, 'topics': good['topics'][:2]},
                    {**good, 'blockNumber': 193661012}, {**good, 'transactionHash': '0x123'},
                    {**good, 'topics': [good['topics'][0], '0x' + 'f' * 24 + ACCOUNT[2:], good['topics'][2]]}]:
            with self.assertRaises(ValueError): transfers.decode_transfer(bad)
        removed = {**good, 'removed': True}; self.assertTrue(transfers.decode_transfer(removed)['removed'])
        missing = deepcopy(good); missing.pop('removed'); self.assertIsNone(transfers.decode_transfer(missing)['removed'])
        for values in [[removed], [missing], [good, good], [{**good, 'blockNumber': hex(193670000)}],
                       [good, {**log(index=5), 'blockHash': '0x' + 'c' * 64}]]:
            with self.assertRaises(ValueError): transfers.validate_logs(task, values, 193660000, 193670000)
        with self.assertRaises(ValueError): transfers.validate_logs(task, [], 193659999, 193670000)
        transfers.validate_logs(task, [good], 193660000, 193670000)
        self.assertLessEqual(transfers.adaptive_span(10000, row_count=0, maximum=10000), 10000)

    @unittest.skipUnless(REFERENCE.exists(), 'Frozen handoff is not installed')
    def test_retained_native_transfer_agrees_with_audited_amount_and_parties(self):
        receipts = json.loads((REFERENCE / 'receipts.json').read_text())
        native = next(x for x in receipts[4]['logs'] if int(x['logIndex'], 16) == 4)
        row = transfers.decode_transfer(native, protocol='v2')
        self.assertEqual((row['block_number'], row['transaction_index'], row['log_index']), (193661012, 2, 4))
        self.assertEqual((row['token'], row['sender'], row['receiver'], row['amount_raw']), (TOKEN, ACCOUNT, ESCROW, '1000000000'))
        transfers.validate_logs(self.outgoing(), [native], 193660000, 193670000)
        expected = json.loads((REFERENCE / 'transfers.json').read_text())
        raw_by_key = {(receipt['transactionHash'], int(item['logIndex'], 16)): item for receipt in receipts for item in receipt['logs']}
        for audited in expected:
            got = transfers.decode_transfer(raw_by_key[(audited['tx'], audited['log_index'])])
            self.assertEqual((got['token'], got['sender'], got['receiver'], got['amount_raw']),
                             (audited['token'], audited['from'], audited['to'], str(audited['amount_raw'])))


if __name__ == '__main__': unittest.main()
