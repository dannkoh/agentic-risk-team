"""Scratch-only incremental receipt transfer provenance, dedup and publication tests."""
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_transfer_prepare as prepare
import gmx_local_transactions as transactions
from gmx_local_store import canonical, parquet_bytes
from test_gmx_local_transactions import RETAINED

TOPIC = '0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'


class ScratchStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / 'reference').mkdir()
        self.state_lock = threading.RLock()
        self.allowance = 8 * 1024 ** 3
        self.config = {'data_root': str(root), 'reference_root': str(self.root / 'reference'),
                      'maximum_dataset_bytes': self.allowance, 'minimum_free_bytes': 0,
                      'reserve_disk_fraction': 0, 'duckdb_prepare_max_temp_bytes': 16 * 1024**2}
        self.fail_pointer = False

    def guard(self, amount):
        if amount > self.allowance: raise RuntimeError('scratch capacity guard')

    def write_bytes(self, relative, body, immutable=False):
        self.guard(len(body))
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if immutable and path.exists() and path.read_bytes() != body:
            raise ValueError('Immutable scratch output changed')
        path.write_bytes(body)

    def save(self, relative, value):
        if self.fail_pointer and relative == prepare.POINTER: raise RuntimeError('injected pointer publication failure')
        self.write_bytes(relative, (canonical(value) + '\n').encode())

    def checkpoint_path(self, task):
        return 'checkpoints/chunks/' + prepare.sha(task['id'].encode()) + '.json'


class TransferPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ScratchStore(self.tmp.name)
        self.receipt = deepcopy(RETAINED[1]['result'])
        self.log = {key: self.receipt[key] for key in ('transactionHash', 'transactionIndex', 'blockHash', 'blockNumber')}
        self.log.update(address='0x' + 'aa' * 20, topics=[TOPIC, '0x' + '00' * 32,
            '0x' + '00' * 12 + 'bb' * 20], data='0x' + 'ff' * 32, logIndex='0x1', removed=False)
        self.receipt['logs'] = [self.log]

    def reference(self, receipts=None):
        receipts = receipts or [self.receipt]
        calls = [{'jsonrpc': '2.0', 'id': i+1, 'method': 'eth_getTransactionReceipt',
                  'params': [row['transactionHash']]} for i, row in enumerate(receipts)]
        response = [{'jsonrpc': '2.0', 'id': i+1, 'result': row} for i, row in enumerate(receipts)]
        root = Path(self.store.config['reference_root'])
        body = canonical(response).encode()
        (root / 'receipt.response').write_bytes(body)
        request = {'url': transactions.RPC_URL, 'payload': calls, 'complete': True, 'status': 200,
                   'response_file': 'receipt.response', 'bytes': len(body)}
        raw = canonical(request).encode()
        (root / 'receipt.request.json').write_bytes(raw)
        return (('receipt.request.json', prepare.sha(raw), prepare.sha(body), 'v1'),)

    def acquisition(self, receipt=None, suffix='a'):
        receipt = deepcopy(receipt or self.receipt)
        task = transactions.tasks({}, [{'transaction_hash': receipt['transactionHash'], 'reason': 'custody_missing_receipt'}])[0]
        task['id'] += ':' + suffix
        payload = transactions.payload(task)
        body = canonical([{'jsonrpc': '2.0', 'id': 1, 'result': receipt}]).encode()
        raw_ref = 'raw/receipt-' + suffix + '.jsonl.gz'
        envelope = {'url': task['url'], 'method': 'POST', 'request': payload, 'success': True,
            'status': 200, 'truncated': False, 'body': body.decode(), 'body_sha256': prepare.sha(body),
            'response_bytes': len(body), 'request_fingerprint': prepare.sha(canonical({'url':task['url'], 'method':'POST', 'payload':payload}).encode())}
        raw = gzip.compress(canonical(envelope).encode(), mtime=0)
        self.store.write_bytes(raw_ref, raw)
        rows = transactions.parse(task, json.loads(body))
        normalized = [{**transactions.normalise_row(task, row), 'source_ref': raw_ref, 'source_task_id': task['id']} for row in rows]
        part_ref = 'tables/acquisition/transaction_receipts/' + suffix + '.parquet'
        part = parquet_bytes(normalized)
        self.store.write_bytes(part_ref, part)
        checkpoint = {'task_fingerprint': prepare.sha(canonical(task).encode()), 'status': 'available_response_collected',
            'pages': [{'raw_ref': raw_ref, 'raw_sha256': prepare.sha(raw), 'rows': 1,
                       'parquet_parts': [{'path': part_ref, 'sha256': prepare.sha(part), 'rows': 1}]}]}
        self.store.save(self.store.checkpoint_path(task), checkpoint)
        return task, raw_ref, part_ref

    def table(self, manifest, name):
        import pyarrow.parquet as pq
        return [row for part in manifest['files'] if part['table'] == name
                for row in pq.ParquetFile(self.store.root / part['path']).read(use_threads=False).to_pylist()]

    def test_physical_dedup_separate_occurrences_exact_amount_and_no_cash_claim(self):
        with patch.object(prepare, 'REFERENCE_SOURCES', self.reference([self.receipt, self.receipt])):
            result = prepare.prepare(self.store, [])
            self.assertEqual(result['summary']['physical_transfer_identities'], 1)
            self.assertEqual(result['summary']['source_occurrences'], 2)
            transfer = self.table(result, 'transfers')[0]
            self.assertEqual(transfer['amount_raw'], str(2 ** 256 - 1))
            self.assertEqual(transfer['role_candidate'], 'mint_candidate')
            self.assertFalse(transfer['wallet_cash_delivery_verified'])
            self.assertFalse(transfer['native_delivery_verified'])
            self.assertIsNone(transfer['timestamp'])
            self.assertEqual(len({row['occurrence_id'] for row in self.table(result, 'occurrences')}), 2)
            self.assertEqual(prepare.prepare(self.store, []), result)
            self.assertTrue((self.store.root / result['generation_manifest_ref']).exists())

    def test_new_acquired_overlap_and_conflict_preserve_versions_and_source_parts(self):
        with patch.object(prepare, 'REFERENCE_SOURCES', self.reference()):
            before = prepare.prepare(self.store, [])
            task, _, _ = self.acquisition()
            overlap = prepare.prepare(self.store, [task])
            self.assertEqual(overlap['summary']['physical_transfer_versions'], 1)
            self.assertEqual(overlap['summary']['source_occurrences'], 2)
            changed = deepcopy(self.receipt); changed['logs'][0]['data'] = '0x' + '00' * 31 + '01'
            task2, _, _ = self.acquisition(changed, suffix='b')
            result = prepare.prepare(self.store, [task, task2])
            self.assertEqual(result['summary']['physical_transfer_identities'], 1)
            self.assertEqual(result['summary']['physical_transfer_versions'], 2)
            self.assertEqual(result['summary']['conflicting_physical_identities'], 1)
            self.assertEqual(result['summary']['source_occurrences'], 3)
            self.assertEqual(self.table(result, 'conflicts')[0]['resolution'], 'unresolved_no_version_selected')
            acquired = [row for row in self.table(result, 'occurrences') if row['source_kind']=='acquired_receipts']
            self.assertTrue(all(json.loads(row['source_parquet_parts_json']) for row in acquired))
            for part in before['files']:
                self.assertEqual(prepare.file_hash(self.store.root / part['path']), part['sha256'])

    def test_corrupt_committed_parquet_and_changed_raw_identity_do_not_publish(self):
        with patch.object(prepare, 'REFERENCE_SOURCES', self.reference()):
            prepare.prepare(self.store, [])
            pointer = (self.store.root / prepare.POINTER).read_bytes()
            task, raw_ref, part_ref = self.acquisition()
            (self.store.root / part_ref).write_bytes(b'bad parquet')
            with self.assertRaisesRegex(ValueError, 'checksum'): prepare.prepare(self.store, [task])
            self.assertEqual((self.store.root / prepare.POINTER).read_bytes(), pointer)
            task, raw_ref, part_ref = self.acquisition(suffix='new')
            cp_path = self.store.root / self.store.checkpoint_path(task)
            cp = json.loads(cp_path.read_text())
            envelope = json.loads(gzip.decompress((self.store.root / raw_ref).read_bytes()))
            envelope['request'][0]['params'] = ['0x' + 'ff' * 32]
            raw = gzip.compress(canonical(envelope).encode(), mtime=0)
            (self.store.root / raw_ref).write_bytes(raw)
            cp['pages'][0]['raw_sha256'] = prepare.sha(raw)
            self.store.save(self.store.checkpoint_path(task), cp)
            with self.assertRaisesRegex(ValueError, 'binding'): prepare.prepare(self.store, [task])
            self.assertEqual((self.store.root / prepare.POINTER).read_bytes(), pointer)

    def test_publication_failure_restores_allowance_and_replay_is_identical(self):
        with patch.object(prepare, 'REFERENCE_SOURCES', self.reference()):
            prepare.prepare(self.store, [])
            before = (self.store.root / prepare.POINTER).read_bytes()
            task, _, _ = self.acquisition()
            allowance = self.store.allowance
            self.store.fail_pointer = True
            with self.assertRaisesRegex(RuntimeError, 'publication'): prepare.prepare(self.store, [task])
            self.assertEqual(self.store.allowance, allowance)
            self.assertEqual((self.store.root / prepare.POINTER).read_bytes(), before)
            self.store.fail_pointer = False
            result = prepare.prepare(self.store, [task])
            self.assertEqual(result['summary']['source_occurrences'], 2)

    def test_real_receipts_include_all_prior_405_v1_and_126_v2_subset_values(self):
        import pyarrow.parquet as pq
        data_root = Path('/Users/daniel/Datasets/gmx-arbitrum')
        reference = data_root / 'work/reference-handoff-2026-09-14/agentic-risk-team-handoff'
        prior_manifest = data_root / 'manifests/reference-v1-preparation.json'
        if not reference.exists() or not prior_manifest.exists():
            self.skipTest('Verified original handoff/prepared baseline is not installed')
        self.store.config['reference_root'] = str(reference)
        result = prepare.prepare(self.store, [])
        rows = {row['physical_identity']: row for row in self.table(result, 'transfers')}
        self.assertEqual(result['summary']['physical_transfer_identities'], 688)
        self.assertEqual(result['summary']['source_occurrences'], 697)
        self.assertEqual(result['summary']['conflicting_physical_identities'], 0)
        manifest = json.loads(prior_manifest.read_text())
        relative = 'tables/reference_v1/collateral_transfer_observations.parquet'
        path = prepare.checked(data_root, relative, manifest['files'][relative]['sha256'])
        baseline = pq.ParquetFile(path).read(use_threads=False).to_pylist()
        self.assertEqual(len(baseline), 405)
        for expected in baseline:
            actual = rows[expected['native_log_identity']]
            for field in ('token', 'sender', 'receiver', 'amount_raw'):
                self.assertEqual(actual[field], expected[field])
        source = reference / '.local/gmx-audit/v2/transfers.json'
        self.assertEqual(prepare.file_hash(source), '77d7be510e1d4206fce604e34c40086120990a9359e503f88ce95aedb35ff5a5')
        baseline = json.loads(source.read_text())
        self.assertEqual(len(baseline), 126)
        for expected in baseline:
            actual = rows[f"42161:{expected['tx'].lower()}:{expected['log_index']}"]
            self.assertEqual(actual['amount_raw'], str(expected['amount_raw']))
            self.assertEqual((actual['token'], actual['sender'], actual['receiver']),
                             (expected['token'], expected['from'], expected['to']))

    def test_malformed_transfer_gap_retains_raw_and_burn_stays_unverified(self):
        malformed = deepcopy(self.receipt)
        malformed['logs'][0]['data'] = '0x1234'
        burn = deepcopy(self.receipt)
        burn['logs'][0]['topics'][1], burn['logs'][0]['topics'][2] = burn['logs'][0]['topics'][2], burn['logs'][0]['topics'][1]
        burn['logs'][0]['logIndex'] = '0x2'
        with patch.object(prepare, 'REFERENCE_SOURCES', self.reference([malformed, burn])):
            result = prepare.prepare(self.store, [])
            self.assertEqual(result['summary']['undecodable_transfer_occurrences'], 1)
            gap = self.table(result, 'decode_gaps')[0]
            self.assertEqual(json.loads(gap['source_raw_json'])['data'], '0x1234')
            row = self.table(result, 'transfers')[0]
            self.assertEqual(row['role_candidate'], 'burn_candidate')
            self.assertFalse(row['wallet_cash_delivery_verified'])


if __name__ == '__main__': unittest.main()
