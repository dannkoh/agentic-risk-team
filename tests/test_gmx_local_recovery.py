"""Durable reason journals survive assignment crashes and later evidence anchors."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_recovery as recovery
import gmx_local_transactions as transactions
from gmx_local_store import Store, canonical, digest, read_journal

TX = '0x' + '11' * 32
BLOCK = '0x' + '22' * 32
ADDRESS = '0x' + '33' * 20


class Recovery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = {'data_root': str(self.root), 'chain_id': 42161, 'minimum_free_bytes': 0,
                  'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 1024**3,
                  'initial_requests_per_second_per_service': 1}
        (self.root / 'config.json').write_text(json.dumps(config))
        self.store = Store(self.root, offline=True)
        self.assigned = []
        recovery.initialize(self.store, [])
        guard = patch.object(socket.socket, 'connect', side_effect=AssertionError('Network forbidden'))
        guard.start()
        self.addCleanup(guard.stop)

    def enqueue(self, task):
        self.store.append('manifests/related-tasks.jsonl', task)
        self.assigned.append(task)

    def test_deployment_seed_retains_source_before_tickets_and_replays_without_duplicates(self):
        import gmx_local_deployment_evidence as deployment
        self.assertEqual(recovery.deployment_tickets(self.store), [])
        self.assertFalse((self.root / 'work/source-bundles').exists())
        self.store.config['deployment_binding_collection'] = True
        self.store.save('config.json', self.store.config)
        original_append = self.store.append
        def append_with_source_check(path, value):
            if path == recovery.JOURNAL:
                retained = self.root / value['source_ref']
                self.assertEqual(digest(retained.read_bytes()), deployment.BUNDLE_SHA256)
            original_append(path, value)
        with patch.object(self.store, 'append', side_effect=append_with_source_check), \
                patch.object(transactions, 'retained_tickets', return_value=[]), \
                patch.object(recovery, 'prepare_retained', return_value=None):
            assigned = recovery.seed(self.store, [])
        self.assertEqual(len(assigned), 2)
        journal = read_journal(self.root / recovery.JOURNAL)
        self.assertEqual(len(journal), 4)
        self.assertEqual({item['reason'] for item in journal},
                         {'deployment_binding_transaction', 'deployment_binding_receipt'})
        source = self.root / journal[0]['source_ref']
        source_time = source.stat().st_mtime_ns
        before = (self.root / recovery.JOURNAL).read_bytes()
        before_tasks = (self.root / 'manifests/related-tasks.jsonl').read_bytes()
        with patch.object(transactions, 'retained_tickets', return_value=[]), \
                patch.object(recovery, 'prepare_retained', return_value=None):
            replayed = recovery.seed(Store(self.root, offline=True),
                                      read_journal(self.root / 'manifests/related-tasks.jsonl'))
        self.assertEqual(replayed, assigned)
        self.assertEqual((self.root / recovery.JOURNAL).read_bytes(), before)
        self.assertEqual((self.root / 'manifests/related-tasks.jsonl').read_bytes(), before_tasks)
        self.assertEqual(source.stat().st_mtime_ns, source_time)

    def test_all_reasons_are_journalled_before_any_task_assignment(self):
        proposals = [{'transaction_hash': TX, 'reason': 'setting_writer_calldata', 'source_ref': 'first'},
                     {'transaction_hash': TX, 'reason': 'setting_write_confirmation', 'source_ref': 'second'}]
        expected = {transactions.ticket(item)['id'] for item in proposals}
        events = []
        append = self.store.append
        def recording_append(path, value):
            events.append(path)
            append(path, value)
        def enqueue(task):
            durable = read_journal(self.root / recovery.JOURNAL)
            self.assertEqual({item['id'] for item in durable}, expected)
            self.enqueue(task)
        with patch.object(self.store, 'append', side_effect=recording_append):
            recovery.journal_tickets(self.store, proposals, enqueue)
        self.assertEqual(events[:2], [recovery.JOURNAL, recovery.JOURNAL])
        self.assertTrue(all(path == 'manifests/related-tasks.jsonl' for path in events[2:]))
        self.assertEqual({task['evidence_kind'] for task in self.assigned}, {'transaction', 'receipt'})

    def test_growing_reasons_keep_global_method_hash_assignments_immutable(self):
        initial = {'transaction_hash': TX, 'reason': 'setting_writer_calldata'}
        recovery.journal_tickets(self.store, [initial], self.enqueue)
        original = deepcopy(self.assigned[0])
        growth = [{'transaction_hash': TX.upper().replace('0X', '0x'), 'reason': 'v1_terminal_request_key', 'source_ref': 'late-terminal'},
                  {'transaction_hash': TX, 'reason': 'setting_writer_calldata', 'source_ref': 'another-writer-observation'},
                  {'transaction_hash': TX, 'reason': 'custody_missing_receipt'},
                  {'transaction_hash': '0x' + '44' * 32, 'reason': 'setting_writer_calldata'}]
        recovery.journal_tickets(self.store, growth + [initial], self.enqueue)
        pairs = [(task['rpc_method'], tx) for task in self.assigned for tx in task['transaction_hashes']]
        self.assertEqual(len(pairs), 3)
        self.assertEqual(len(set(pairs)), len(pairs))
        self.assertEqual(self.assigned[0], original)
        self.assertEqual(len(read_journal(self.root / recovery.JOURNAL)), 5)
        before = canonical(self.assigned)
        recovery.journal_tickets(self.store, growth, self.enqueue)
        self.assertEqual(canonical(self.assigned), before)
        self.assertEqual(len(read_journal(self.root / recovery.JOURNAL)), 5)

    def test_seed_recovers_reason_persisted_before_task_and_restart_does_not_duplicate(self):
        proposal = {'transaction_hash': TX, 'reason': 'custody_missing_receipt'}
        with self.assertRaisesRegex(RuntimeError, 'assignment interrupted'):
            recovery.journal_tickets(self.store, [proposal], lambda task: (_ for _ in ()).throw(RuntimeError('assignment interrupted')))
        durable_before = (self.root / recovery.JOURNAL).read_bytes()
        self.assertEqual(len(read_journal(self.root / recovery.JOURNAL)), 1)
        self.assertFalse((self.root / 'manifests/related-tasks.jsonl').exists())
        restarted = Store(self.root, offline=True)
        with patch.object(transactions, 'retained_tickets', return_value=[]), patch.object(recovery, 'prepare_retained', return_value=None):
            assigned = recovery.seed(restarted, [])
        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0]['transaction_hashes'], [TX])
        self.assertEqual((self.root / recovery.JOURNAL).read_bytes(), durable_before)
        persisted_tasks = (self.root / 'manifests/related-tasks.jsonl').read_bytes()
        next_restart = Store(self.root, offline=True)
        with patch.object(transactions, 'retained_tickets', return_value=[]), patch.object(recovery, 'prepare_retained', return_value=None):
            again = recovery.seed(next_restart, read_journal(self.root / 'manifests/related-tasks.jsonl'))
        self.assertEqual(again, assigned)
        self.assertEqual((self.root / 'manifests/related-tasks.jsonl').read_bytes(), persisted_tasks)
        self.assertEqual((self.root / recovery.JOURNAL).read_bytes(), durable_before)

    def test_late_anchors_validate_preexisting_native_and_normalized_receipt_rows(self):
        recovery.journal_tickets(self.store, [{'transaction_hash': TX, 'reason': 'custody_missing_receipt'}], self.enqueue)
        task = self.assigned[0]
        original_task = deepcopy(task)
        native = {'transactionHash': TX, 'blockHash': BLOCK, 'blockNumber': '0x7', 'transactionIndex': '0x1',
                  'from': ADDRESS, 'to': ADDRESS, 'status': '0x1', 'gasUsed': '0x10',
                  'cumulativeGasUsed': '0x10', 'contractAddress': None, 'logs': []}
        normalized = transactions.normalise_row(task, native)
        original_rows = canonical([native, normalized])
        response = [{'jsonrpc': '2.0', 'id': 1, 'result': native}]
        body = canonical(response)
        raw = gzip.compress(canonical({'body': body, 'body_sha256': digest(body.encode())}).encode(), mtime=0)
        self.store.write_bytes('raw/accepted-receipt.gz', raw, immutable=True)
        self.store.save_checkpoint(task, {'status': 'available_response_collected', 'rows': 1, 'pages': [
            {'raw_ref': 'raw/accepted-receipt.gz', 'raw_sha256': digest(raw), 'rows': 1}]})
        late = {'transaction_hash': TX, 'reason': 'refund_missing_receipt',
                'expected_block_hash': BLOCK, 'expected_block_number': 7, 'expected_to': ADDRESS}
        recovery.journal_tickets(self.store, [late], self.enqueue)
        self.assertEqual(len(self.assigned), 1)  # same receipt fetch; additional reason persisted
        for rows in ([native], [normalized]):
            recovery.validate_tickets(self.store, task, rows)
        with self.assertRaisesRegex(ValueError, 'missing from committed'):
            recovery.validate_tickets(self.store, task, [])
        conflicting = {**late, 'source_ref': 'later-incompatible-anchor', 'expected_block_hash': '0x' + 'ff' * 32}
        with self.assertRaisesRegex(ValueError, 'expected_block_hash'):
            recovery.journal_tickets(self.store, [conflicting], self.enqueue)
        self.assertIn(transactions.ticket(conflicting)['id'], self.store.transaction_tickets)
        for rows in ([native], [normalized]):
            with self.assertRaisesRegex(ValueError, 'expected_block_hash'):
                recovery.validate_tickets(self.store, task, rows)
        self.assertEqual(task, original_task)
        self.assertEqual(canonical([native, normalized]), original_rows)
        self.assertFalse(normalized['canonical_header_verified'])
        self.assertFalse(normalized['settlement_complete'])


    def test_late_anchors_validate_retained_reference_without_inventing_acquisition(self):
        recovery.journal_tickets(self.store, [{'transaction_hash': TX, 'reason': 'custody_missing_receipt'}], self.enqueue)
        task = self.assigned[0]
        native = {'transactionHash': TX, 'blockHash': BLOCK, 'blockNumber': '0x7', 'transactionIndex': '0x1',
                  'from': ADDRESS, 'to': ADDRESS, 'status': '0x1', 'gasUsed': '0x10',
                  'cumulativeGasUsed': '0x10', 'contractAddress': None, 'logs': []}
        self.store.transaction_reference_matches[('receipt', TX)] = {'result': native}
        late = {'transaction_hash': TX, 'reason': 'refund_missing_receipt', 'expected_block_number': 7}
        recovery.journal_tickets(self.store, [late], self.enqueue)
        with self.assertRaisesRegex(ValueError, 'expected_block_number'):
            recovery.journal_tickets(self.store, [{**late, 'expected_block_number': 8}], self.enqueue)
        self.assertEqual(len(self.assigned), 1)
        self.assertFalse((self.root / self.store.checkpoint_path(task)).exists())

    def test_late_anchor_revalidation_rejects_raw_and_body_hash_corruption(self):
        recovery.journal_tickets(self.store, [{'transaction_hash': TX, 'reason': 'custody_missing_receipt'}], self.enqueue)
        task = self.assigned[0]
        native = {'transactionHash': TX, 'blockHash': BLOCK, 'blockNumber': '0x7', 'transactionIndex': '0x1',
                  'from': ADDRESS, 'to': ADDRESS, 'status': '0x1', 'gasUsed': '0x10',
                  'cumulativeGasUsed': '0x10', 'contractAddress': None, 'logs': []}
        body = canonical([{'jsonrpc': '2.0', 'id': 1, 'result': native}])
        envelope = {'body': body, 'body_sha256': digest(body.encode())}
        valid = gzip.compress(canonical(envelope).encode(), mtime=0)
        for corruption in ('raw', 'body'):
            with self.subTest(corruption=corruption):
                changed = valid + b'\0' if corruption == 'raw' else gzip.compress(canonical({**envelope, 'body': body + ' '}).encode(), mtime=0)
                relative = 'raw/corrupted-' + corruption + '.gz'
                self.store.write_bytes(relative, changed, immutable=True)
                expected_raw_hash = digest(valid) if corruption == 'raw' else digest(changed)
                self.store.save_checkpoint(task, {'status': 'available_response_collected', 'rows': 1, 'pages': [
                    {'raw_ref': relative, 'raw_sha256': expected_raw_hash, 'rows': 1}]})
                proposal = {'transaction_hash': TX, 'reason': 'refund_missing_receipt',
                            'expected_block_hash': BLOCK, 'source_ref': corruption}
                with self.assertRaisesRegex(ValueError, 'hash|checksum'):
                    recovery.journal_tickets(self.store, [proposal], self.enqueue)
        self.assertEqual(len(self.assigned), 1)


if __name__ == '__main__':
    unittest.main()
