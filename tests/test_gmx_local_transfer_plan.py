"""Scoped transfer anchors preserve provenance and frozen batches on restart."""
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
import gmx_local_transfer_plan as plan
import gmx_local_v2 as v2
from gmx_local_v1 import RPC_URL
from gmx_local_store import Store, canonical, digest, parquet_bytes, read_journal

TOKEN = '0x' + 'aa' * 20
COUNTERPARTY = '0x' + 'bb' * 20


def address(number):
    return '0x' + format(number, '040x')


class TransferPlan(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = {'data_root': str(self.root), 'minimum_free_bytes': 0,
                       'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 1024**3,
                       'initial_requests_per_second_per_service': 1,
                       'study_start_utc': '2023-01-15T00:00:00Z',
                       'study_end_exclusive_utc': '2023-02-15T00:00:00Z',
                       'followup_end_exclusive_utc': '2023-03-10T00:00:00Z'}
        (self.root / 'config.json').write_text(json.dumps(self.config))
        self.store = Store(self.root, offline=True)
        self.store.write_bytes('tables/source.parquet', b'authenticated source fixture', immutable=True)
        self.lo = plan.epoch('2023-01-15T00:00:00Z')
        self.hi = plan.epoch('2023-02-01T00:00:00Z')
        self.stop = plan.epoch(self.config['followup_end_exclusive_utc'])
        network = patch.object(socket.socket, 'connect', side_effect=AssertionError('Network forbidden'))
        network.start()
        self.addCleanup(network.stop)
        mapping = patch.object(v2, 'market_definitions', return_value=[])
        mapping.start()
        self.addCleanup(mapping.stop)

    def boundary(self, timestamp, block):
        refs = []
        for number, observed in ((block,timestamp),(block-1,timestamp-1)):
            request = {'jsonrpc':'2.0','id':1,'method':'eth_getBlockByNumber','params':[hex(number),False]}
            response = {'jsonrpc':'2.0','id':1,'result':{'number':hex(number),'timestamp':hex(observed),
                        'hash':'0x'+format(number,'064x'),'parentHash':'0x'+format(number-1,'064x')}}
            body = canonical(response)
            envelope = {'url':RPC_URL,'method':'POST','request':request,'success':True,'status':200,
                        'truncated':False,'request_fingerprint':digest(canonical({'url':RPC_URL,'method':'POST','payload':request}).encode()),
                        'body':body,'body_sha256':digest(body.encode()),'response_bytes':len(body.encode())}
            ref = f'raw/boundary-{timestamp}-{number}.gz'
            self.store.write_bytes(ref, gzip.compress(canonical(envelope).encode(),mtime=0), immutable=True)
            refs.append(ref)
        self.store.save(f'checkpoints/blocks/{timestamp}.json', {'timestamp': timestamp, 'block': block,
                         'header_ref':refs[0],'preceding_header_ref':refs[1]})
        return refs

    def parquet(self, path, rows):
        raw = parquet_bytes(rows)
        self.store.write_bytes(path, raw, immutable=True)
        return {'path': path, 'sha256': digest(raw), 'rows': len(rows)}

    def source(self, rows, accounts=(1,)):
        part = self.parquet('tables/fixture-positions.parquet', rows)
        cohort = self.parquet('tables/fixture-cohort.parquet', [{'account_canonical': address(n)} for n in accounts])
        self.store.save('manifests/cohort-discovery.json', {'snapshot_id': 'fixture-cohort',
                        'journal_status': 'complete', 'accounts_table': cohort})
        task = {'id': 'fixture-v1-vault', 'protocol': 'v1', 'entity': 'vaultLogs',
                'source_module': 'gmx_local_v1', 'dialect': 'rpc_logs', 'start': self.lo, 'end': self.hi}
        self.store.save_checkpoint(task, {'status': 'active', 'rows': len(rows),
                                         'pages': [{'parquet_parts': [part]}]})
        return task, part, cohort

    def row(self, account=1, **extra):
        return {'account_canonical': address(account), 'collateralToken': TOKEN,
                'abi_status': 'matched-retained-historical-signature', 'source_id': '42161:native:1', **extra}

    def member(self, number):
        return {'protocol': 'v1', 'token': TOKEN, 'counterparty': COUNTERPARTY,
                'account': address(number), 'start': self.lo, 'end': self.hi,
                'from_block': 100, 'to_block_exclusive': 200,
                'evidence_refs': [{'source_ref': 'tables/source.parquet', 'source_sha256': digest(b'authenticated source fixture'),
                                   'source_id': 'native:' + str(number)}],
                'account_role': 'observed_gmx_position_account', 'counterparty_role': 'candidate_v1_vault'}

    def test_scope_month_splits_study_and_followup_cuts_without_inventing_time(self):
        for observed, expected in [
            ('2023-01-14T23:59:59Z', ('2023-01-01T00:00:00Z', '2023-01-15T00:00:00Z')),
            ('2023-01-15T00:00:00Z', ('2023-01-15T00:00:00Z', '2023-02-01T00:00:00Z')),
            ('2023-02-14T23:59:59Z', ('2023-02-01T00:00:00Z', '2023-02-15T00:00:00Z')),
            ('2023-02-15T00:00:00Z', ('2023-02-15T00:00:00Z', '2023-03-01T00:00:00Z')),
            ('2023-03-09T23:59:59Z', ('2023-03-01T00:00:00Z', '2023-03-10T00:00:00Z'))]:
            with self.subTest(observed=observed):
                self.assertEqual(plan.scope_month(self.config, plan.epoch(observed)), tuple(map(plan.epoch, expected)))
        for value in (None, True, '1673740800', -1):
            self.assertIsNone(plan.scope_month(self.config, value))
        with self.assertRaisesRegex(ValueError, 'outside frozen followup'):
            plan.scope_month(self.config, self.stop)

    def test_missing_block_boundary_is_reported_as_gap_without_network(self):
        task, _, _ = self.source([self.row()])
        self.boundary(self.hi, 200)
        with patch.object(self.store, 'request', side_effect=AssertionError('Planner called transport')):
            members, summary = plan.members(self.store, [task])
        self.assertEqual(members, [])
        self.assertEqual(summary['missing_inputs'], {'missing_verified_month_block_boundaries': 1})
        self.assertFalse(summary['complete_cash_history'])
        self.assertEqual(plan.block_bound(self.root, self.lo)[0], None)
        self.assertFalse((self.root / 'manifests/related-tasks.jsonl').exists())

    def test_boundary_requires_retained_proof_and_pins_both_linked_headers(self):
        self.store.save(f'checkpoints/blocks/{self.lo}.json', {'timestamp':self.lo,'block':100})
        self.assertIsNone(plan.block_bound(self.root,self.lo)[0])
        refs = self.boundary(self.lo,100)
        number, proof = plan.block_bound(self.root,self.lo)
        self.assertEqual(number,100)
        self.assertEqual(proof['header_proofs'], [{'source_ref':ref,'source_sha256':digest((self.root/ref).read_bytes())} for ref in refs])
        (self.root/refs[1]).unlink()
        self.assertIsNone(plan.block_bound(self.root,self.lo)[0])

    def test_boundary_rejects_wrong_request_height_hash_linkage_time_and_checksum(self):
        refs = self.boundary(self.lo,100)
        file = self.root/refs[0]; original = file.read_bytes()
        for defect in ('request','height','hash','linkage','time','checksum'):
            with self.subTest(defect=defect):
                env = json.loads(gzip.decompress(original)); body = json.loads(env['body'])
                if defect == 'request': env['request']['params'][0] = hex(99)
                elif defect == 'height': body['result']['number'] = hex(99)
                elif defect == 'hash': body['result']['hash'] = 'not-a-hash'
                elif defect == 'linkage': body['result']['parentHash'] = '0x'+'ff'*32
                elif defect == 'time': body['result']['timestamp'] = hex(self.lo-1)
                env['body'] = canonical(body)
                env['response_bytes'] = len(env['body'].encode())
                env['body_sha256'] = '00'*32 if defect == 'checksum' else digest(env['body'].encode())
                file.write_bytes(gzip.compress(canonical(env).encode(),mtime=0))
                with self.assertRaises(ValueError): plan.block_bound(self.root,self.lo)
        file.write_bytes(original)

    def test_changed_source_task_bounds_reject_checkpoint_before_planning(self):
        task, _, _ = self.source([self.row()])
        task['end'] += 1
        with self.assertRaisesRegex(ValueError,'task fingerprint differs'):
            plan.members(self.store,[task])
        self.assertFalse((self.root/'manifests/related-tasks.jsonl').exists())

    def test_only_cohort_members_with_native_v1_decoder_status_form_anchors(self):
        rows = [self.row(), self.row(), self.row(2), self.row(1, abi_status='unverified-indexer-fields'),
                self.row(1, collateralToken=None)]
        task, part, _ = self.source(rows)
        self.boundary(self.lo, 100); self.boundary(self.hi, 200)
        members, summary = plan.members(self.store, [task])
        self.assertEqual(len(members), 1)
        self.assertEqual(members[0]['account'], address(1))
        self.assertEqual((members[0]['from_block'], members[0]['to_block_exclusive']), (100, 200))
        self.assertEqual(members[0]['evidence_refs'][0]['source_sha256'], part['sha256'])
        self.assertEqual(summary['scanned_rows'], {'v1': 5})
        self.assertEqual(summary['missing_inputs'], {'v1_unverified_decoding': 1, 'eligible_rows_without_collateral_token': 1})
        self.assertFalse(summary['historical_deployment_applicability_verified'])

    def test_v2_anchor_pins_market_mapping_and_actual_source_month_proof(self):
        task, part, _ = self.source([self.row(timestamp=self.lo+10,market=COUNTERPARTY)])
        task.update(protocol='v2',entity='positionChanges',dialect='squid',source_module='gmx_local_v2')
        self.store.save_checkpoint(task, {'status':'active','rows':1,'pages':[{'parquet_parts':[part]}]})
        mapping = [{'id':COUNTERPARTY,'indexToken':TOKEN,'longToken':TOKEN,'shortToken':TOKEN}]
        ref = 'manifests/schemas/v2-preflight/market-status.response.json.gz'
        raw = gzip.compress(canonical({'data':{'markets':mapping}}).encode(),mtime=0)
        self.store.write_bytes(ref,raw,immutable=True)
        self.boundary(self.lo,100); self.boundary(self.hi,200)
        with patch.object(v2,'market_definitions',return_value=mapping):
            members, summary = plan.members(self.store,[task])
        self.assertEqual(len(members),1)
        self.assertEqual((members[0]['start'],members[0]['end']),(self.lo,self.hi))
        expected = {'source_ref':ref,'source_sha256':digest(raw),
                    'evidence_role':'candidate_v2_market_mapping_not_deployment_proof'}
        self.assertIn(expected,members[0]['evidence_refs'])
        self.assertEqual(summary['v2_market_mapping_sources'],[expected])

    def test_corrupt_cohort_or_position_parquet_is_rejected_before_planning(self):
        task, position, cohort = self.source([self.row()])
        for part in (cohort, position):
            file = self.root / part['path']; original = file.read_bytes()
            try:
                file.write_bytes(original + b'corrupted')
                with self.assertRaisesRegex(ValueError, 'source checksum mismatch'):
                    plan.members(self.store, [task])
            finally:
                file.write_bytes(original)

    def test_extension_preserves_frozen_hundred_account_batches_and_adds_only_residual(self):
        self.boundary(self.stop, 300)
        original_members = [self.member(n) for n in range(1, 102)]
        with patch.object(plan, 'members', return_value=(original_members, {})):
            tasks, first = plan.extend(self.store, [])
        self.assertEqual(first['newly_journalled_queries'], 4)
        self.assertEqual(sorted(len(t['accounts']) for t in tasks), [1, 1, 100, 100])
        frozen = deepcopy(tasks)
        expanded = list(reversed(original_members)) + [self.member(n) for n in range(102, 107)]
        with patch.object(plan, 'members', return_value=(expanded, {})):
            tasks, second = plan.extend(self.store, tasks)
        self.assertEqual(second['newly_journalled_queries'], 2)
        self.assertEqual(tasks[:4], frozen)
        self.assertEqual([t['accounts'] for t in tasks[4:]], [[address(n) for n in range(102, 107)]] * 2)
        self.assertEqual(second['journalled_anchor_batches'], 3)
        durable = canonical(read_journal(self.root / 'manifests/related-tasks.jsonl'))
        with patch.object(plan, 'members', return_value=(expanded, {})):
            _, third = plan.extend(self.store, tasks)
        self.assertEqual(third['newly_journalled_queries'], 0)
        self.assertEqual(canonical(read_journal(self.root / 'manifests/related-tasks.jsonl')), durable)

    def test_crash_between_directions_replays_original_anchor_before_new_members(self):
        self.boundary(self.stop, 300)
        first_members = [self.member(n) for n in range(1, 4)]
        append = self.store.append
        written = 0
        def interrupted(path, value):
            nonlocal written
            if path == 'manifests/related-tasks.jsonl':
                self.assertEqual(len(read_journal(self.root / 'manifests/transfer-boundary-anchors.jsonl')), 1)
                if written == 1:
                    raise RuntimeError('Second direction interrupted')
                written += 1
            return append(path, value)
        with patch.object(plan, 'members', return_value=(first_members, {})), patch.object(self.store, 'append', side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError, 'Second direction interrupted'):
                plan.extend(self.store, [])
        durable_tasks = read_journal(self.root / 'manifests/related-tasks.jsonl')
        frozen_anchor_bytes = (self.root / 'manifests/transfer-boundary-anchors.jsonl').read_bytes()
        self.assertEqual(len(durable_tasks), 1)
        frozen_task = deepcopy(durable_tasks[0])
        restart = Store(self.root, offline=True)
        def discover_after_replay(_store, current):
            # Both original directions must already be durable before new cohort discovery.
            persisted = read_journal(self.root / 'manifests/related-tasks.jsonl')
            self.assertEqual(len(persisted), 2)
            self.assertEqual({tuple(t['accounts']) for t in persisted}, {tuple(address(n) for n in range(1, 4))})
            self.assertEqual(len({t['direction'] for t in persisted}), 2)
            self.assertEqual(persisted[0], frozen_task)
            self.assertEqual((self.root / 'manifests/transfer-boundary-anchors.jsonl').read_bytes(), frozen_anchor_bytes)
            return first_members + [self.member(4)], {}
        with patch.object(plan, 'members', side_effect=discover_after_replay):
            tasks, result = plan.extend(restart, durable_tasks)
        self.assertEqual(result['newly_journalled_queries'], 3)
        self.assertEqual(len(tasks), 4)
        self.assertEqual(tasks[0], frozen_task)
        self.assertEqual([t['accounts'] for t in tasks[2:]], [[address(4)], [address(4)]])

    def test_frozen_anchor_identity_and_source_corruption_fail_before_replay_writes(self):
        self.boundary(self.stop,300)
        with patch.object(plan,'members',return_value=([self.member(1)],{})):
            plan.extend(self.store,[])
        journal = self.root/'manifests/transfer-boundary-anchors.jsonl'
        original_journal = journal.read_bytes()
        task_journal = self.root/'manifests/related-tasks.jsonl'
        all_tasks = read_journal(task_journal)
        # Reproduce a crash with only one direction durable.
        task_journal.write_text(canonical(all_tasks[0])+'\n')
        before = task_journal.read_bytes()
        source = self.root/'tables/source.parquet'; original_source = source.read_bytes()
        for defect in ('identity','source'):
            with self.subTest(defect=defect):
                journal.write_bytes(original_journal); source.write_bytes(original_source)
                if defect == 'identity':
                    item = json.loads(original_journal); item['anchor']['from_block'] += 1
                    journal.write_text(canonical(item)+'\n')
                else: source.write_bytes(original_source+b'changed')
                with patch.object(plan,'members',side_effect=AssertionError('Discovery reached after bad anchor')):
                    with self.assertRaisesRegex(ValueError,'identity differs|checksum mismatch'):
                        plan.extend(Store(self.root,offline=True),[all_tasks[0]])
                self.assertEqual(task_journal.read_bytes(),before)


if __name__ == '__main__':
    unittest.main()
