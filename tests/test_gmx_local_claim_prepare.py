"""Offline claim preparation with authentic bindings and scratch-only publication."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_claim_prepare as prepare
import gmx_local_transfer_prepare as sources
import gmx_local_transactions as transactions
from gmx_local import analysis_rows
from gmx_local_store import canonical, graphql_payload, parquet_bytes
from test_gmx_local_claim_delivery import ACCOUNT, receipt
import test_gmx_local_transfer_prepare as transfer_fixtures


class ClaimPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = transfer_fixtures.ScratchStore(Path(self.temp.name) / 'source')
        self.output = Path(self.temp.name) / 'claim-output'
        self.receipt = receipt((1 << 256) - 1)

    def reference(self, receipts=None):
        values = receipts if receipts is not None else [self.receipt]
        calls = [{'jsonrpc': '2.0', 'id': i+1, 'method': 'eth_getTransactionReceipt',
                  'params': [row['transactionHash']]} for i, row in enumerate(values)]
        body = canonical([{'jsonrpc': '2.0', 'id': i+1, 'result': row} for i, row in enumerate(values)]).encode()
        root = Path(self.store.config['reference_root'])
        (root / 'receipt.response').write_bytes(body)
        request = {'url': transactions.RPC_URL, 'payload': calls, 'complete': True,
            'status': 200, 'response_file': 'receipt.response', 'bytes': len(body)}
        raw = canonical(request).encode()
        (root / 'receipt.request.json').write_bytes(raw)
        return (('receipt.request.json', prepare.sha(raw), prepare.sha(body), 'v2'),)

    def acquisition(self, native=None, suffix='a'):
        return transfer_fixtures.TransferPreparationTests.acquisition(self, native, suffix)

    def cohort(self, accounts=(ACCOUNT,)):
        body = parquet_bytes([{'account_canonical': a} for a in accounts])
        relative = 'tables/cohort/' + prepare.sha(body) + '.parquet'
        self.store.write_bytes(relative, body)
        self.store.save(prepare.COHORT, {'status': 'partial-observed-account-inventory',
            'selection_rule': 'observed-decision-activity',
            'accounts_table': {'path': relative, 'sha256': prepare.sha(body), 'rows': len(accounts)}})

    def actions(self, rows, suffix='a', cursor=None):
        task = {'id': 'v2:claimActions:' + suffix, 'protocol': 'v2', 'entity': 'claimActions',
            'table': 'charges_and_claims', 'dialect': 'squid', 'root_field': 'claimActions',
            'url': 'https://gmx.squids.live/gmx-synthetics-arbitrum:prod/api/graphql',
            'fields': sorted({k for r in rows for k in r}), 'where': {'timestamp_gte': 1, 'timestamp_lt': 1000},
            'time_field': 'timestamp', 'start': 1, 'end': 1000, 'scope': 'test-observed-actions',
            'order_by': 'id_ASC', 'page_size': 500}
        payload = graphql_payload(task, cursor, 100)
        body = canonical({'data': {'rows': rows}}).encode()
        raw_ref = 'raw/claims/' + suffix + '.jsonl.gz'
        envelope = {'success': True, 'status': 200, 'method': 'POST', 'url': task['url'],
            'request': payload, 'request_fingerprint': prepare.sha(canonical({'url': task['url'], 'method': 'POST', 'payload': payload}).encode()),
            'body': body.decode(), 'body_sha256': prepare.sha(body), 'response_bytes': len(body)}
        raw = gzip.compress(canonical(envelope).encode(), mtime=0)
        self.store.write_bytes(raw_ref, raw)
        part = parquet_bytes(analysis_rows(task, rows, raw_ref))
        relative = 'tables/claims/' + suffix + '.parquet'
        self.store.write_bytes(relative, part)
        cp = {'task_fingerprint': prepare.sha(canonical(task).encode()), 'status': 'active',
            'pages': [{'raw_ref': raw_ref, 'raw_sha256': prepare.sha(raw), 'rows': len(rows),
                'cursor_before': cursor, 'parquet_parts': [{'path': relative, 'sha256': prepare.sha(part), 'rows': len(rows)}]}]}
        self.store.save(self.store.checkpoint_path(task), cp)
        return task

    def action(self, n, account=ACCOUNT, event='ClaimFunding', **extra):
        return {'id': f'action-{n:03}', 'account': account, 'transactionHash': '0x' + f'{n:064x}',
                'eventName': event, 'timestamp': n + 1, **extra}

    def table(self, manifest, table):
        import pyarrow.parquet as pq
        return [row for part in manifest['files'] if part['table'] == table
                for row in pq.ParquetFile(self.output / part['path']).read(use_threads=False).to_pylist()]

    def run_prepare(self, tasks=(), **kwargs):
        # Even accidental writes/requests through the source Store fail the test.
        with (patch.object(self.store, 'write_bytes', side_effect=AssertionError('source write')),
              patch.object(self.store, 'save', side_effect=AssertionError('source save'))):
            return prepare.prepare(self.store, tasks, self.output, **kwargs)

    def test_separate_designation_zero_tables_restart_and_receipt_conflict(self):
        designated=receipt((1<<256)-1,receiver='0x'+'dd'*20)
        zero=receipt(0,receiver='0x'+'ee'*20)
        zero['transactionHash']='0x'+'33'*32
        for log in zero['logs']:log['transactionHash']=zero['transactionHash']
        with patch.object(sources,'REFERENCE_SOURCES',self.reference([designated,designated,zero])):
            result=self.run_prepare()
            self.assertEqual(result['summary']['eligible_direct_recipient_links'],0)
            self.assertEqual(result['summary']['eligible_designated_receiver_links'],1)
            self.assertEqual(result['summary']['designated_receiver_occurrences'],2)
            self.assertEqual(result['summary']['unconflicted_zero_claim_observations'],1)
            self.assertEqual(result['summary']['zero_claim_occurrences'],1)
            row=self.table(result,'designated_receiver_links')[0]
            self.assertEqual(row['amount_raw'],str((1<<256)-1))
            self.assertFalse(row['account_cash_flow_verified'])
            self.assertEqual(self.run_prepare(),result)
            conflicting=receipt(7,receiver='0x'+'dd'*20)
            task,_,_=self.acquisition(conflicting,'designation-conflict')
            updated=self.run_prepare([task])
            self.assertEqual(updated['summary']['conflicting_receipt_transactions'],1)
            self.assertEqual(updated['summary']['eligible_designated_receiver_links'],0)
            self.assertEqual(updated['summary']['unconflicted_zero_claim_observations'],1)
            self.assertEqual(updated['summary']['eligible_direct_recipient_links'],0)

    def test_exact_link_occurrences_idempotence_and_no_full_cash_claim(self):
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference([self.receipt, self.receipt])):
            result = self.run_prepare()
            self.assertEqual(result['summary']['links'], 1)
            self.assertEqual(result['summary']['occurrences'], 2)
            self.assertEqual(result['summary']['receipt_variants'], 1)
            self.assertEqual(result['summary']['receipt_occurrences'], 2)
            self.assertEqual(result['summary']['eligible_direct_recipient_links'], 1)
            link = self.table(result, 'links')[0]
            self.assertEqual(link['amount_raw'], str((1 << 256) - 1))
            self.assertFalse(result['complete_account_cash_flows'])
            self.assertFalse(link['position_allocation_verified'])
            self.assertFalse(link['beneficial_control_verified'])
            self.assertFalse(link['canonical_header_verified'])
            self.assertEqual(result['summary']['complete_wallet_cash_deliveries'], 0)
            self.assertEqual(result['network_requests'], 0)
            self.assertEqual(self.run_prepare(), result)
            self.assertNotIn('source_raw_json', link)

    def test_append_deduplicates_native_links_and_conflict_suppresses_all_versions(self):
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            first = self.run_prepare()
            task, _, _ = self.acquisition()
            with patch.object(prepare.delivery, 'match_receipt', wraps=prepare.delivery.match_receipt) as match:
                second = self.run_prepare([task])
                self.assertEqual(match.call_count, 1)  # Prior source was not decoded again.
            self.assertEqual(second['summary']['links'], 1)
            self.assertEqual(second['summary']['occurrences'], 2)
            alternate = receipt(17)
            task2, _, _ = self.acquisition(alternate, 'b')
            third = self.run_prepare([task, task2])
            self.assertEqual(third['summary']['links'], 2)
            self.assertEqual(third['summary']['conflicting_receipt_transactions'], 1)
            self.assertEqual(third['summary']['eligible_direct_recipient_links'], 0)
            self.assertEqual(self.table(third, 'conflicts')[0]['resolution'], 'unresolved_no_version_selected')
            for part in first['files']:
                self.assertIn(part, third['files'])
                self.assertEqual(sources.file_hash(self.output / part['path']), part['sha256'])

    def test_ambiguous_routed_failed_and_missing_matches_are_explicit_gaps(self):
        ambiguous = receipt(); extra = deepcopy(ambiguous['logs'][0]); extra['logIndex'] = '0x2'; ambiguous['logs'].insert(0, extra)
        routed = receipt(receiver='0x' + 'dd' * 20)
        absent = receipt(); absent['logs'].pop(0)
        failed = receipt(); failed.update(status='0x0', logs=[])
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference([ambiguous, routed, absent, failed])):
            result = self.run_prepare()
            reasons = {r['reason'] for r in self.table(result, 'gaps')}
            self.assertEqual(reasons, {'multiple_matching_transfer_logs', 'receiver_differs_from_account',
                'matching_transfer_not_present_in_receipt', 'failed_receipt_no_delivery_classification'})
            self.assertEqual(result['summary'].get('links', 0), 0)

    def test_request_binding_and_source_corruption_cannot_advance_pointer(self):
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            self.run_prepare()
            pointer = (self.output / prepare.POINTER).read_bytes()
            task, raw_ref, _ = self.acquisition()
            cp = json.loads((self.store.root / self.store.checkpoint_path(task)).read_text())
            envelope = json.loads(gzip.decompress((self.store.root / raw_ref).read_bytes()))
            envelope['request'][0]['params'] = ['0x' + 'ff' * 32]
            raw = gzip.compress(canonical(envelope).encode(), mtime=0)
            self.store.write_bytes(raw_ref, raw)
            cp['pages'][0]['raw_sha256'] = prepare.sha(raw)
            self.store.save(self.store.checkpoint_path(task), cp)
            with self.assertRaisesRegex(ValueError, 'binding'): self.run_prepare([task])
            self.assertEqual((self.output / prepare.POINTER).read_bytes(), pointer)

    def test_publication_failure_replays_same_immutable_delta_and_forbids_source_output(self):
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            self.run_prepare()
            pointer = (self.output / prepare.POINTER).read_bytes()
            task, _, _ = self.acquisition()
            real = prepare._atomic
            def fail(root, relative, body, **kwargs):
                if relative == prepare.POINTER: raise RuntimeError('injected pointer failure')
                return real(root, relative, body, **kwargs)
            with patch.object(prepare, '_atomic', side_effect=fail), self.assertRaisesRegex(RuntimeError, 'pointer failure'):
                self.run_prepare([task])
            self.assertEqual((self.output / prepare.POINTER).read_bytes(), pointer)
            result = self.run_prepare([task])
            self.assertEqual(result['summary']['occurrences'], 2)
            for root in (self.store.root, self.store.root / 'forbidden', self.store.config['reference_root']):
                with self.assertRaisesRegex(ValueError, 'separate'):
                    prepare.prepare(self.store, [], root)

    def test_candidates_are_cohort_claimfunding_only_exact_capped_and_kind_deduplicated(self):
        self.cohort()
        known = self.action(1); known['transactionHash'] = self.receipt['transactionHash']
        rows = [known] + [self.action(i) for i in range(2, 32)]
        rows += [self.action(32, account='0x' + 'ff' * 20), self.action(33, event='SettleFundingFeeExecuted')]
        rows += [{**self.action(4), 'id': 'overlap-id', 'blockNumber': '16', 'blockHash': '0x' + '11' * 32}]
        action_task = self.actions(rows)
        scheduled_receipt = transactions.tasks({}, [{'transaction_hash': self.action(2)['transactionHash'], 'reason': 'claim_missing_receipt'}])[0]
        scheduled_transaction = transactions.tasks({}, [{'transaction_hash': self.action(3)['transactionHash'], 'reason': 'setting_writer_calldata'}])[0]
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            result = self.run_prepare([action_task, scheduled_receipt, scheduled_transaction])
            tickets = result['missing_receipt_candidates']
            self.assertEqual(len(tickets), 20)
            self.assertEqual(len({t['transaction_hash'] for t in tickets}), 20)
            self.assertEqual(tickets[0]['transaction_hash'], self.action(3)['transactionHash'])
            self.assertNotIn(self.action(2)['transactionHash'], {t['transaction_hash'] for t in tickets})
            self.assertEqual(result['summary']['missing_unscheduled_receipt_transactions'], 29)
            anchor = next(t for t in tickets if t['transaction_hash'] == self.action(4)['transactionHash'])
            self.assertEqual(anchor['expected_block_number'], 16)
            self.assertEqual(anchor['expected_block_hash'], '0x' + '11' * 32)
            self.assertFalse(anchor['native_block_anchor_verified'])
            self.assertEqual(anchor['cohort_observation_count'], 2)
            self.assertTrue(anchor['source_sha256'])
            self.assertTrue(json.loads(anchor['cohort_proof_json'])['accounts_table']['sha256'])
            self.assertEqual(len(transactions.tasks({}, tickets)), 1)
            self.assertEqual(len(self.table(result, 'missing_receipt_candidates')), 20)

    def test_cohort_growth_uses_compact_old_actions_without_redecoding(self):
        self.cohort()
        outsider = '0x' + 'dd' * 20
        task = self.actions([self.action(9, account=outsider)])
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            before = self.run_prepare([task])
            self.assertEqual(before['missing_receipt_candidates'], [])
            self.cohort((ACCOUNT, outsider))
            with patch.object(prepare, '_claim_rows', side_effect=AssertionError('redecoding old actions')):
                after = self.run_prepare([task])
            self.assertEqual(after['summary']['new_source_inputs'], 0)
            self.assertEqual(len(after['missing_receipt_candidates']), 1)

    def test_conflicting_indexed_native_anchors_produce_gap_not_a_ticket(self):
        self.cohort()
        row = self.action(7, blockNumber='16')
        task = self.actions([row, {**row, 'id': 'conflicting-anchor', 'blockNumber': '17'}])
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            result = self.run_prepare([task])
            self.assertEqual(result['missing_receipt_candidates'], [])
            conflict = self.table(result, 'candidate_conflicts')[0]
            self.assertEqual(json.loads(conflict['block_numbers_json']), [16, 17])
            self.assertEqual(len(json.loads(conflict['anchor_proofs_json'])), 2)
            self.assertEqual(result['summary']['examined_conflicting_candidate_transactions'], 1)

    def test_disk_reserve_and_sqlite_allowance_block_publication(self):
        self.store.config['claim_prepare_max_temp_bytes'] = 8192
        self.store.config['reserve_disk_fraction'] = 0.2
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            with patch.object(prepare.shutil, 'disk_usage', return_value=SimpleNamespace(total=100000, free=25000)):
                with self.assertRaisesRegex(RuntimeError, 'reserve'): self.run_prepare()
            self.assertFalse((self.output / prepare.POINTER).exists())
            self.store.config['claim_prepare_max_output_bytes'] = 8192
            self.store.config['claim_prepare_max_temp_bytes'] = 16384
            with self.assertRaisesRegex(RuntimeError, 'allowance'): self.run_prepare()
            self.assertFalse((self.output / prepare.POINTER).exists())
            self.store.config['claim_prepare_max_output_bytes'] = 1024**2
            self.store.config['claim_prepare_max_temp_bytes'] = 8192
            # Main SQLite is capped at one 4096-byte page, too small for its index.
            import sqlite3
            with self.assertRaisesRegex(sqlite3.DatabaseError, 'full'): self.run_prepare()
            self.assertFalse((self.output / prepare.POINTER).exists())
            self.assertFalse(list(self.output.glob('.claim-index-*')))

    def test_claim_parquet_and_query_tampering_rejected_even_with_rehashed_checkpoint(self):
        self.cohort()
        task = self.actions([self.action(2)])
        with patch.object(sources, 'REFERENCE_SOURCES', self.reference()):
            cp_path = self.store.root / self.store.checkpoint_path(task)
            cp = json.loads(cp_path.read_text()); part = cp['pages'][0]['parquet_parts'][0]
            data = parquet_bytes([{'account_canonical': ACCOUNT, 'transactionHash': self.action(4)['transactionHash']}])
            self.store.write_bytes(part['path'], data); part['sha256'] = prepare.sha(data)
            self.store.save(self.store.checkpoint_path(task), cp)
            with self.assertRaisesRegex(ValueError, 'normalization'): self.run_prepare([task])
            task = self.actions([self.action(2)], suffix='new')
            cp_path = self.store.root / self.store.checkpoint_path(task)
            cp = json.loads(cp_path.read_text()); page = cp['pages'][0]
            envelope = json.loads(gzip.decompress((self.store.root / page['raw_ref']).read_bytes()))
            envelope['request']['query'] = envelope['request']['query'].replace('timestamp_lt:1000', 'timestamp_lt:2000')
            raw = gzip.compress(canonical(envelope).encode(), mtime=0)
            self.store.write_bytes(page['raw_ref'], raw); page['raw_sha256'] = prepare.sha(raw)
            self.store.save(self.store.checkpoint_path(task), cp)
            with self.assertRaisesRegex(ValueError, 'binding'): self.run_prepare([task])

    def test_readonly_cli_snapshot_ignores_unfinished_tail_without_repair(self):
        task = self.actions([self.action(2)])
        self.store.save('config.json', self.store.config)
        self.store.save('checkpoints/inventory.json', [task])
        other = transactions.tasks({}, [{'transaction_hash': self.action(9)['transactionHash'],
                                        'reason': 'claim_missing_receipt'}])[0]
        body = (canonical(task) + '\n' + canonical(other) + '\n' + '{"unfinished":').encode()
        self.store.write_bytes('manifests/related-tasks.jsonl', body)
        store, tasks = prepare.readonly_snapshot(self.store.root)
        self.assertEqual({t['id'] for t in tasks}, {task['id'], other['id']})
        self.assertFalse(hasattr(store, 'request'))
        self.assertFalse(hasattr(store, 'save'))
        self.assertEqual((self.store.root / 'manifests/related-tasks.jsonl').read_bytes(), body)


if __name__ == '__main__': unittest.main()
