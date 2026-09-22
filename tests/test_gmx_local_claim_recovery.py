"""Automatic bounded claim receipt planning; scratch Store, no RPC/network."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_claim_recovery as claims
import gmx_local_recovery as recovery
import gmx_local_transfer_prepare as sources
import gmx_local_transactions as transactions
from gmx_local_queue import is_claim_receipt
from gmx_local_store import canonical, digest, parquet_bytes, read_journal
import test_gmx_local_claim_prepare as fixtures
from test_gmx_local_claim_delivery import ACCOUNT, receipt
import test_gmx_local_transfer_prepare as transfer_fixtures


class ScratchStore(transfer_fixtures.ScratchStore):
    def __init__(self, root):
        super().__init__(root)
        self.config.update(targeted_transaction_collection=True, claim_receipt_collection=True,
            claim_receipt_outstanding_high_water=2, claim_receipt_outstanding_low_water=0,
            transaction_evidence_batch_size=3)
        self.fail_append = None
        self.fail_after_append = False
        self.fail_save = None

    def append(self, relative, value):
        if self.fail_append == relative and not self.fail_after_append:
            raise RuntimeError('injected append failure')
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('ab') as stream:
            stream.write((canonical(value) + '\n').encode())
        if self.fail_append == relative and self.fail_after_append:
            raise RuntimeError('injected durable append failure')

    def save(self, relative, value):
        if self.fail_save == relative: raise RuntimeError('injected save failure')
        return super().save(relative, value)


class ClaimRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = ScratchStore(Path(self.temp.name) / 'source')
        self.receipt = receipt()
        self.tasks = []
        self.reference_patch = patch.object(sources, 'REFERENCE_SOURCES',
            fixtures.ClaimPreparationTests.reference(self))
        self.reference_patch.start()
        self.addCleanup(self.reference_patch.stop)
        self.cohort()

    def cohort(self, accounts=(ACCOUNT,)):
        return fixtures.ClaimPreparationTests.cohort(self, accounts)

    def action(self, n, **kwargs):
        return fixtures.ClaimPreparationTests.action(self, n, **kwargs)

    def actions(self, rows, suffix='a', accounting=False):
        task = fixtures.ClaimPreparationTests.actions(self, rows, suffix)
        if accounting:
            task['source_module'] = 'gmx_local_v2_accounting'
            path = self.store.root / self.store.checkpoint_path(task)
            cp = json.loads(path.read_text()); cp['task_fingerprint'] = digest(canonical(task).encode())
            self.store.save(self.store.checkpoint_path(task), cp)
        self.tasks.append(task)
        return task

    def initialize(self, replay=False):
        # Reconstruct assignments from durable tasks/reasons as ordinary startup does.
        known = {t['id']: t for t in self.tasks}
        for task in read_journal(self.store.root / 'manifests/related-tasks.jsonl'):
            known[task['id']] = task
        self.tasks = list(known.values())
        recovery.initialize(self.store, self.tasks)
        if replay:
            recovery.journal_tickets(self.store, list(self.store.transaction_tickets.values()), self.enqueue)
        return claims.initialize(self.store, self.tasks)

    def enqueue(self, task):
        known = {t['id']: t for t in self.tasks}
        if task['id'] in known:
            self.assertEqual(known[task['id']], task)
            return
        self.store.append('manifests/related-tasks.jsonl', task)
        self.tasks.append(task)

    def refill(self):
        return claims.refill(self.store, self.tasks, self.enqueue)

    def states(self):
        return {task['id']: json.loads(path.read_text()) for task in self.tasks
            if (path := self.store.root / self.store.checkpoint_path(task)).exists()}

    def claim_batches(self):
        return [task for task in self.tasks if is_claim_receipt(task)]

    def complete(self, task, status='0x1'):
        values = []
        for tx in task['transaction_hashes']:
            native = receipt()
            native.update(transactionHash=tx, logs=[], status=status)
            values.append(native)
        payload = transactions.payload(task)
        body = canonical([{'jsonrpc': '2.0', 'id': i+1, 'result': row} for i, row in enumerate(values)]).encode()
        suffix = digest(task['id'].encode())
        raw_ref = f'raw/receipts/{suffix}.jsonl.gz'
        envelope = {'url': task['url'], 'method': 'POST', 'request': payload, 'success': True,
            'status': 200, 'truncated': False, 'body': body.decode(), 'body_sha256': digest(body),
            'response_bytes': len(body), 'request_fingerprint': digest(canonical({'url': task['url'], 'method': 'POST', 'payload': payload}).encode())}
        raw = gzip.compress(canonical(envelope).encode(), mtime=0)
        self.store.write_bytes(raw_ref, raw)
        rows = transactions.parse(task, json.loads(body))
        normalized = [{**transactions.normalise_row(task, row), 'source_ref': raw_ref,
            'source_task_id': task['id']} for row in rows]
        part = parquet_bytes(normalized); part_ref = f'tables/receipts/{suffix}.parquet'
        self.store.write_bytes(part_ref, part)
        claims.observe_page(self.store, task, rows, raw_ref)
        cp = {'task_fingerprint': digest(canonical(task).encode()), 'status': 'available_response_collected',
            'pages': [{'raw_ref': raw_ref, 'raw_sha256': digest(raw), 'rows': len(rows),
                'parquet_parts': [{'path': part_ref, 'sha256': digest(part), 'rows': len(rows)}]}]}
        self.store.save(self.store.checkpoint_path(task), cp)

    def test_existing_legacy_accounting_and_cohort_filter_then_continuous_refill(self):
        outsider = '0x' + 'dd' * 20
        self.actions([self.action(i) for i in range(1, 19)])
        self.actions([self.action(2), self.action(30, account=outsider),
                      self.action(31, event='SettleFundingFeeExecuted')], 'account', accounting=True)
        self.initialize()
        result = self.refill()
        self.assertEqual((result['new_reason_tickets'], result['new_receipt_batches']), (6, 2))
        self.assertFalse(claims.due(self.store, self.states()))
        for wave in range(3):
            pending = [t for t in self.claim_batches() if self.states().get(t['id'], {}).get('status') != 'available_response_collected']
            self.assertLessEqual(len(pending), 2)
            for task in pending: self.complete(task)
            if wave < 2:
                self.assertTrue(claims.due(self.store, self.states()))
                self.assertEqual(self.refill()['new_receipt_batches'], 2)
        self.assertTrue(claims.due(self.store, self.states()))  # Final status is reported once.
        self.assertEqual(self.refill()['new_receipt_batches'], 0)
        self.assertFalse(claims.due(self.store, self.states()))
        hashes = [tx for t in self.claim_batches() for tx in t['transaction_hashes']]
        self.assertEqual(len(hashes), 18)
        self.assertEqual(len(set(hashes)), 18)
        self.assertNotIn(self.action(30)['transactionHash'], hashes)
        self.assertNotIn(self.action(31)['transactionHash'], hashes)
        self.assertTrue(all(len(t['transaction_hashes']) <= 3 for t in self.claim_batches()))

    def test_precommit_hint_never_assigns_and_does_not_cause_idle_due_loop(self):
        rows = [self.action(1)]
        task = self.actions(rows)
        cp = self.states()[task['id']]
        self.store.save(self.store.checkpoint_path(task), {**cp, 'pages': []})
        self.initialize()
        raw = cp['pages'][0]['raw_ref']
        self.assertTrue(claims.observe_page(self.store, task, rows, raw))
        result = self.refill()
        self.assertEqual(result['new_receipt_batches'], 0)
        self.assertEqual(result['uncommitted_source_hints'], 1)
        self.assertFalse(claims.due(self.store, self.states()))
        self.store.save(self.store.checkpoint_path(task), cp)
        self.initialize()  # Accepted source is recovered even without an in-memory hint.
        self.assertEqual(self.refill()['new_receipt_batches'], 1)
        self.assertEqual(len(read_journal(self.store.root / claims.HINTS)), 1)

    def test_new_committed_page_gets_exact_anchor_proof_before_enqueue(self):
        self.initialize(); self.refill()
        self.assertFalse(claims.due(self.store, self.states()))
        row = self.action(3, blockNumber='16', blockHash='0x' + '11' * 32)
        task = self.actions([row])
        raw = self.states()[task['id']]['pages'][0]['raw_ref']
        claims.observe_page(self.store, task, [row], raw)
        self.assertTrue(claims.due(self.store, self.states()))
        self.refill()
        ticket = self.claim_batches()[0]['evidence_tickets'][0]
        self.assertEqual(ticket['expected_block_number'], 16)
        self.assertEqual(ticket['expected_block_hash'], '0x' + '11' * 32)
        self.assertEqual(ticket['source_ref'], raw)
        self.assertFalse(ticket['native_block_anchor_verified'])
        self.assertFalse(ticket['receipt_delivery_proven'])
        self.assertTrue(json.loads(ticket['compact_observation_part_json'])['sha256'])

    def test_cohort_growth_refilters_existing_compact_rows_without_source_redecode(self):
        outsider = '0x' + 'dd' * 20
        self.actions([self.action(5, account=outsider)])
        self.initialize(); self.assertEqual(self.refill()['new_receipt_batches'], 0)
        self.cohort((ACCOUNT, outsider))
        self.assertTrue(claims.due(self.store, self.states()))
        with patch.object(claims.preparation, '_claim_rows', side_effect=AssertionError('old source redecoded')):
            result = self.refill()
        self.assertEqual(result['new_receipt_batches'], 1)

    def test_retained_acquired_scheduled_receipts_excluded_but_calldata_not_excluded(self):
        known = self.action(4); known['transactionHash'] = self.receipt['transactionHash']
        self.actions([self.action(i) for i in (1, 2, 3, 5)] + [known])
        scheduled = transactions.tasks(self.store.config, [{'transaction_hash': self.action(1)['transactionHash'], 'reason': 'claim_missing_receipt'}])[0]
        calldata = transactions.tasks(self.store.config, [{'transaction_hash': self.action(2)['transactionHash'], 'reason': 'setting_writer_calldata'}])[0]
        acquired = transactions.tasks(self.store.config, [{'transaction_hash': self.action(3)['transactionHash'], 'reason': 'custody_missing_receipt'}])[0]
        self.tasks.extend([scheduled, calldata, acquired])
        # Completion hook needs initialized state; acquired native proof remains authentic.
        recovery.initialize(self.store, self.tasks); claims.initialize(self.store, self.tasks)
        self.complete(acquired, status='0x0')
        self.initialize()
        # Release the preexisting representative batch's pending budget for this assertion.
        self.store.config['claim_receipt_outstanding_low_water'] = 1
        result = self.refill()
        new = [t for t in self.claim_batches() if t['id'] != scheduled['id']]
        self.assertEqual(result['new_reason_tickets'], 2)
        self.assertEqual({tx for t in new for tx in t['transaction_hashes']},
                         {self.action(2)['transactionHash'], self.action(5)['transactionHash']})

    def test_reason_and_task_crash_replay_does_not_duplicate_or_exceed_high_water(self):
        self.actions([self.action(i) for i in range(1, 13)])
        self.initialize()
        self.store.fail_append = 'manifests/related-tasks.jsonl'
        with self.assertRaisesRegex(RuntimeError, 'append failure'): self.refill()
        self.assertEqual(len(read_journal(self.store.root / recovery.JOURNAL)), 6)
        self.store.fail_append = None
        self.initialize(replay=True)
        result = self.refill()
        self.assertEqual(result['new_receipt_batches'], 0)
        self.assertEqual(len(self.claim_batches()), 2)
        self.assertEqual(len(read_journal(self.store.root / recovery.JOURNAL)), 6)
        for task in self.claim_batches(): self.complete(task)
        self.store.fail_save = claims.PROGRESS
        with self.assertRaisesRegex(RuntimeError, 'save failure'): self.refill()
        self.store.fail_save = None
        self.initialize(replay=True)
        self.assertEqual(self.refill()['new_receipt_batches'], 0)
        self.assertEqual(len(self.claim_batches()), 4)
        hashes = [tx for task in self.claim_batches() for tx in task['transaction_hashes']]
        self.assertEqual(len(hashes), len(set(hashes)))

    def test_durable_compact_marker_failure_restart_reuses_one_input(self):
        self.actions([self.action(1)])
        self.store.fail_append = claims.INDEX
        self.store.fail_after_append = True
        with self.assertRaisesRegex(RuntimeError, 'durable append'): self.initialize()
        self.store.fail_append = None
        self.initialize()
        self.assertEqual(len(read_journal(self.store.root / claims.INDEX)), 1)
        self.assertEqual(self.refill()['new_reason_tickets'], 1)

    def test_conflicting_new_anchor_retained_separately_without_duplicate_rpc(self):
        self.actions([self.action(1, blockNumber='16')])
        self.initialize(); self.refill()
        task = self.actions([self.action(1, blockNumber='17')], 'conflict')
        raw = self.states()[task['id']]['pages'][0]['raw_ref']
        claims.observe_page(self.store, task, [self.action(1, blockNumber='17')], raw)
        result = self.refill()
        self.assertEqual(result['new_reason_tickets'], 0)
        self.assertEqual(len(self.claim_batches()), 1)
        conflict = read_journal(self.store.root / claims.CONFLICTS)[0]
        self.assertEqual(conflict['evidence']['blocks'], [16, 17])
        self.assertEqual(result['conflict_observations'], 1)
        self.assertFalse(claims.due(self.store, self.states()))

    def test_new_anchor_for_weak_assignment_is_journalled_and_later_receipt_checked(self):
        self.actions([self.action(1)])
        self.initialize(); self.refill()
        batch = self.claim_batches()[0]
        self.assertIsNone(batch['evidence_tickets'][0]['expected_block_number'])
        task = self.actions([self.action(1, blockNumber='16')], 'strong')
        raw = self.states()[task['id']]['pages'][0]['raw_ref']
        claims.observe_page(self.store, task, [self.action(1, blockNumber='16')], raw)
        report = self.refill()
        self.assertEqual(report['new_material_anchor_tickets'], 1)
        self.assertEqual(report['new_receipt_batches'], 0)
        self.assertEqual(len(self.claim_batches()), 1)
        journal = read_journal(self.store.root / recovery.JOURNAL)
        self.assertEqual(len(journal), 2)
        self.assertEqual(journal[-1]['expected_block_number'], 16)
        self.assertTrue(json.loads(journal[-1]['anchor_proofs_json']))
        self.cohort((ACCOUNT, '0x' + 'dd' * 20))
        self.refill()
        self.assertEqual(len(read_journal(self.store.root / recovery.JOURNAL)), 2)
        native = receipt(); native.update(transactionHash=self.action(1)['transactionHash'], blockNumber='0x11', logs=[])
        rows = transactions.parse(batch, [{'jsonrpc': '2.0', 'id': 1, 'result': native}])
        with self.assertRaisesRegex(ValueError, '[Bb]lock'):
            recovery.validate_tickets(self.store, batch, rows)
        native['blockNumber'] = '0x10'
        rows = transactions.parse(batch, [{'jsonrpc': '2.0', 'id': 1, 'result': native}])
        recovery.validate_tickets(self.store, batch, rows)

    def test_rehashed_compact_forgery_and_changed_original_are_rejected_on_restart(self):
        self.actions([self.action(1)])
        self.initialize()
        entries = read_journal(self.store.root / claims.INDEX)
        part = entries[0]['part']
        import pyarrow.parquet as pq
        rows = pq.ParquetFile(self.store.root / part['path']).read().to_pylist()
        rows[0]['transaction_hash'] = self.action(99)['transactionHash']
        body = claims._compact(rows); part['sha256'] = digest(body); part['bytes'] = len(body)
        self.store.write_bytes(part['path'], body)
        self.store.write_bytes(claims.INDEX, (canonical(entries[0]) + '\n').encode())
        with self.assertRaisesRegex(ValueError, 'authenticated original'): self.initialize()
        self.assertEqual(self.claim_batches(), [])

    def test_changed_original_raw_rehashed_checkpoint_cannot_reuse_prior_index(self):
        task = self.actions([self.action(1)])
        self.initialize()
        cp = self.states()[task['id']]
        page = cp['pages'][0]
        envelope = json.loads(gzip.decompress((self.store.root / page['raw_ref']).read_bytes()))
        response = json.loads(envelope['body'])
        response['data']['rows'][0]['transactionHash'] = self.action(99)['transactionHash']
        body = canonical(response).encode()
        envelope.update(body=body.decode(), body_sha256=digest(body), response_bytes=len(body))
        raw = gzip.compress(canonical(envelope).encode(), mtime=0)
        self.store.write_bytes(page['raw_ref'], raw)
        page['raw_sha256'] = digest(raw)
        self.store.save(self.store.checkpoint_path(task), cp)
        with self.assertRaisesRegex(ValueError, 'disappeared or changed'): self.initialize()
        self.assertEqual(self.claim_batches(), [])

    def test_disabled_and_deferred_backpressure_and_index_capacity(self):
        self.store.config['claim_receipt_collection'] = False
        self.assertEqual(claims.initialize(self.store, []), {'enabled': False})
        self.assertFalse(claims.due(self.store, {}))
        self.store.config['claim_receipt_collection'] = True
        self.actions([self.action(i) for i in range(1, 10)])
        self.initialize(); self.refill()
        for task in self.claim_batches():
            self.store.save(self.store.checkpoint_path(task), {'status': 'deferred', 'retry_at': 9999999999})
        self.assertTrue(claims.due(self.store, self.states()))
        report = self.refill()
        self.assertEqual(report['new_receipt_batches'], 0)
        self.assertEqual(report['status'], 'waiting_for_assigned_receipt_retries')
        self.assertEqual(len(report['deferred_assigned_claim_batches']), 2)
        self.assertTrue(report['updated_at_utc'])
        self.assertFalse(claims.due(self.store, self.states()))
        self.store.config['claim_recovery_max_index_bytes'] = 1
        with self.assertRaisesRegex(RuntimeError, 'memory allowance'): self.initialize()


if __name__ == '__main__': unittest.main()
