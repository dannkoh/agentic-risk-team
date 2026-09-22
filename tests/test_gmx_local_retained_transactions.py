"""Bounded reference matcher preserves original RPC provenance and rejects damage."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_retained_transactions as retained
import gmx_local_transactions as transactions
from test_gmx_local_transactions import RETAINED


class RetainedTransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.response = deepcopy(RETAINED)
        self.hash = self.response[0]['result']['hash']
        self.calls = [{'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getTransactionByHash', 'params': [self.hash]},
                      {'jsonrpc': '2.0', 'id': 2, 'method': 'eth_getTransactionReceipt', 'params': [self.hash]}]
        self.tickets = [{'transaction_hash': self.hash, 'reason': reason} for reason in
                        ('setting_writer_calldata', 'setting_write_confirmation')]
        self.config = {'chain_id': 42161, 'reference_root': str(self.root)}

    def source(self):
        body = json.dumps(self.response).encode()
        (self.root / 'rpc.response').write_bytes(body)
        metadata = {'url': transactions.RPC_URL, 'payload': self.calls, 'complete': True, 'status': 200,
                    'response_file': 'rpc.response', 'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body)}
        raw = json.dumps(metadata).encode()
        (self.root / 'rpc.request.json').write_bytes(raw)
        return (('rpc.request.json', hashlib.sha256(raw).hexdigest()),)

    def test_native_results_original_ids_and_later_ticket_anchors(self):
        with patch.object(retained, 'SOURCES', self.source()):
            result = retained.matches(self.config, self.tickets)
            self.assertEqual(len(result), 2)
            receipt = next(row for row in result if row['evidence_kind'] == 'receipt')
            self.assertEqual(receipt['source_rpc_id'], 2)
            self.assertEqual(receipt['source_response_entry_index'], 1)
            self.assertEqual(receipt['result'], RETAINED[1]['result'])
            self.assertFalse(receipt['network_request_performed'])
            self.assertEqual(retained.matches(self.config, []), [])
            missing = [{'transaction_hash': '0x' + 'ff' * 32, 'reason': 'setting_writer_calldata'}]
            self.assertEqual(retained.matches(self.config, missing), [])
            bad = [dict(self.tickets[0], expected_block_hash='0x' + 'ff' * 32)]
            with self.assertRaises(ValueError): retained.matches(self.config, bad)

    def test_request_and_response_checksum_changes_fail(self):
        sources = self.source()
        with patch.object(retained, 'SOURCES', sources):
            (self.root / 'rpc.response').write_text('[]')
            with self.assertRaisesRegex(ValueError, 'response checksum'): retained.matches(self.config, self.tickets)
        sources = self.source()
        with patch.object(retained, 'SOURCES', sources):
            (self.root / 'rpc.request.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'request checksum'): retained.matches(self.config, self.tickets)

    def test_rehashed_wrong_rpc_identity_and_null_still_fail_native_validation(self):
        for kind in ('wrong_id', 'wrong_hash', 'null', 'error'):
            self.response = deepcopy(RETAINED)
            if kind == 'wrong_id': self.response[1]['id'] = 1
            if kind == 'wrong_hash': self.response[1]['result']['transactionHash'] = '0x' + 'ff' * 32
            if kind == 'null': self.response[1]['result'] = None
            if kind == 'error': self.response[1] = {'jsonrpc': '2.0', 'id': 2, 'error': {'code': -32000}}
            with patch.object(retained, 'SOURCES', self.source()):
                with self.assertRaises(ValueError): retained.matches(self.config, self.tickets)

    def test_real_pinned_reference_matches_seven_pairs_and_three_v1_receipts(self):
        root = Path('/Users/daniel/Datasets/gmx-arbitrum/work/reference-handoff-2026-09-14/agentic-risk-team-handoff')
        if not root.exists(): self.skipTest('Verified original handoff is not installed')
        tickets = []
        for name, _ in retained.SOURCES[:2]:
            request = json.loads((root / name).read_text())
            for call in request['payload']:
                reason = 'setting_writer_calldata' if call['method'] == 'eth_getTransactionByHash' else 'setting_write_confirmation'
                tickets.append({'transaction_hash': call['params'][0], 'reason': reason})
        for item in transactions.retained_tickets({}):
            tickets.append({'transaction_hash': item['transaction_hash'], 'reason': 'refund_missing_receipt',
                            'expected_block_hash': item['expected_block_hash']})
        result = retained.matches({'reference_root': str(root)}, tickets)
        self.assertEqual(len(result), 17)
        self.assertEqual(len({(row['evidence_kind'], row['transaction_hash']) for row in result}), 17)
        self.assertTrue(all(row['source_request_sha256'] and row['source_response_sha256'] for row in result))


if __name__ == '__main__': unittest.main()
