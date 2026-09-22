"""Synthetic native proofs in real temporary Stores; no source calls."""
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
import gmx_local as driver
import gmx_local_header_reuse as reuse
import gmx_local_headers as headers
from gmx_local_store import Store, canonical, digest

URL = 'https://example.invalid/arbitrum'


def make_store(root):
    root = Path(root)
    config = {'data_root': str(root), 'minimum_free_bytes': 0, 'reserve_disk_fraction': 0,
        'maximum_dataset_bytes': 1024**3, 'initial_requests_per_second_per_service': 1000,
        'maximum_request_attempts': 1}
    (root / 'config.json').write_text(json.dumps(config))
    return Store(root)


def make_task(numbers, *, scope='fixture', url=URL, service='arbitrum-public-rpc'):
    task = {'protocol': 'chain', 'source_module': 'gmx_local_headers', 'dialect': 'rpc_headers',
        'entity': 'blockHeaders', 'table': 'block_headers', 'service': service, 'url': url,
        'method': 'POST', 'start': None, 'end': None, 'time_field': 'timestamp', 'scope': scope,
        'blocks': [{'number': n, 'hash': '0x' + format(n, '064x')} if isinstance(n, int) else deepcopy(n) for n in numbers],
        'max_response_bytes': 1048576, 'priority': 15}
    task['id'] = 'chain:blockHeaders:' + digest(canonical(task).encode())
    return task


def native_header(block):
    return {'number': hex(block['number']), 'hash': block['hash'],
        'timestamp': hex(1700000000 + block['number'] % 100),
        'parentHash': '0x' + 'ab' * 32, 'transactions': ['0x' + 'cd' * 32]}


def commit_headers(store, task, *, plan=None, overrides=None, envelope_mutator=None):
    """Factory for root driver tests: authentic fixture CP/raw/Parquet, no HTTP.

    Returns (cp, parsed_new_rows, raw_ref). An optional residual plan must already
    be durably saved to emulate the production request-before-commit ordering.
    """
    effective = reuse.request_task(task, plan) if plan else task
    if effective is None:
        raise ValueError('Factory only commits actual fixture responses')
    request = headers.payload(effective)
    response = [{'jsonrpc': '2.0', 'id': i, 'result': native_header(block)}
                for i, block in enumerate(effective['blocks'], 1)]
    for i, fields in (overrides or {}).items():
        response[i - 1]['result'].update(fields)
    body = canonical(response)
    fingerprint = digest(canonical({'url': task['url'], 'method': 'POST', 'payload': request}).encode())
    env = {'url': task['url'], 'service': task['service'], 'method': 'POST', 'request': request,
        'request_fingerprint': fingerprint, 'success': True, 'status': 200, 'truncated': False,
        'body': body, 'body_sha256': digest(body.encode()), 'response_bytes': len(body.encode())}
    if envelope_mutator:
        envelope_mutator(env)
    raw_ref = 'raw/chain/blockHeaders/time=unknown/' + digest(canonical(env).encode()) + '.jsonl.gz'
    store.write_bytes(raw_ref, gzip.compress(canonical(env).encode(), mtime=0), immutable=True)
    rows = headers.parse(effective, response)
    cp = store.checkpoint(task)
    extra = {'request_blocks': deepcopy(effective['blocks'])} if plan else None
    driver.commit_page(store, task, cp, rows, raw_ref, 'bounded_response', extra)
    cp['status'] = 'available_response_collected'
    cp['coverage'] = reuse.coverage(store, task, plan, rows) if plan else headers.coverage(task, rows)
    store.save_checkpoint(task, cp)
    return cp, rows, raw_ref


class HeaderReuseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = make_store(self.temp.name)
        self.root = self.store.root
        socket_guard = patch.object(socket.socket, 'connect', side_effect=AssertionError('Network forbidden'))
        socket_guard.start()
        self.addCleanup(socket_guard.stop)

    def seed(self, numbers=(1, 2), **kwargs):
        task = make_task(numbers, **kwargs)
        cp, rows, ref = commit_headers(self.store, task)
        return task, cp, rows, ref

    def save_plan(self, task, plan, status='active'):
        cp = self.store.checkpoint(task)
        cp.update(header_reuse_plan=plan, status=status)
        self.store.save_checkpoint(task, cp)
        return cp

    def test_mixed_fixed_plan_preserves_task_and_original_rpc_identity(self):
        source, cp, _, _ = self.seed()
        target = make_task([2, 3], scope='other-parent')
        original = deepcopy(target)
        summary = reuse.initialize(self.store, [source, target], {source['id']: cp})
        self.assertEqual(summary['mixed_pending_batches'], 1)
        self.assertEqual(summary['currently_reusable_pending_references'], 1)
        plan = reuse.prepare_plan(self.store, target)
        self.assertEqual(plan['reused'][0]['source_rpc_id'], 2)
        self.assertEqual(plan['request_blocks'], target['blocks'][1:])
        self.assertEqual(reuse.request_task(target, plan)['id'], target['id'])
        self.save_plan(target, plan)
        result_cp, rows, ref = commit_headers(self.store, target, plan=plan)
        coverage = reuse.verify_checkpoint(self.store, target, result_cp, rows)
        self.assertEqual((coverage['reused_headers'], coverage['newly_collected_headers']), (1, 1))
        self.assertEqual(result_cp['rows'], 1)
        envelope = json.loads(gzip.decompress((self.root / ref).read_bytes()))
        self.assertEqual(envelope['request'], [{'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getBlockByNumber', 'params': ['0x3', False]}])
        self.assertEqual(reuse.parse_page(self.store, target, result_cp['pages'][0], envelope), rows)
        self.assertEqual(target, original)

    def test_fully_reused_has_no_acquisition_page_and_replays_after_restart(self):
        source, cp, _, _ = self.seed()
        target = make_task([2, 1], scope='reverse-order-target')
        reuse.initialize(self.store, [source, target], {source['id']: cp})
        plan = reuse.prepare_plan(self.store, target)
        self.assertIsNone(reuse.request_task(target, plan))
        target_cp = self.save_plan(target, plan)
        target_cp.update(status='available_evidence_reused', coverage=reuse.coverage(self.store, target, plan, []))
        self.store.save_checkpoint(target, target_cp)
        restart = Store(self.root, offline=True)
        with patch.object(restart, 'request', side_effect=AssertionError('No fake fetch')):
            result = reuse.verify_checkpoint(restart, target, target_cp, [])
        self.assertEqual((target_cp['pages'], target_cp['rows']), ([], 0))
        self.assertEqual(result['verified_headers'], 2)
        self.assertEqual(result['mode'], 'reused_only')
        self.assertEqual([r['block_number'] for r in reuse.reused_rows(restart, target, plan)], [2, 1])

    def test_partial_plan_survives_crash_before_response_and_after_commit(self):
        source, cp, _, _ = self.seed()
        target = make_task([2, 3])
        reuse.initialize(self.store, [source, target], {source['id']: cp})
        plan = reuse.prepare_plan(self.store, target)
        target_cp = self.save_plan(target, plan, 'deferred')
        restart = Store(self.root, offline=True)
        pending = reuse.verify_checkpoint(restart, target, target_cp, [])
        self.assertFalse(pending['all_requested_headers_verified'])
        # Another batch may acquire the residual after the plan was persisted;
        # the existing plan and original native request identity do not change.
        third, third_cp, _, _ = self.seed((3,), scope='later-source')
        reuse.initialize(self.store, [source, target, third])
        self.assertIsNone(reuse.request_task(target, reuse.prepare_plan(self.store, target)))
        self.assertEqual(reuse.request_task(target, plan)['blocks'], target['blocks'][1:])
        committed, rows, _ = commit_headers(self.store, target, plan=plan)
        committed['status'] = 'active'
        committed.pop('coverage')
        self.store.save_checkpoint(target, committed)
        self.assertTrue(reuse.verify_checkpoint(restart, target, committed, rows)['all_requested_headers_verified'])

    def test_source_url_and_service_are_not_interchangeable(self):
        source, cp, _, _ = self.seed()
        reuse.initialize(self.store, [source], {source['id']: cp})
        for kwargs in ({'url': 'https://other.invalid'}, {'service': 'other-service'}):
            task = make_task([1], **kwargs)
            self.assertEqual(reuse.prepare_plan(self.store, task)['reused'], [])
        target = make_task([1])
        plan = reuse.prepare_plan(self.store, target)
        other = make_task([1], url='https://other.invalid')
        forged = deepcopy(plan)
        forged.update(task_id=other['id'], task_fingerprint=digest(canonical(other).encode()))
        forged['plan_id'] = digest(canonical({k: v for k, v in forged.items() if k != 'plan_id'}).encode())
        with self.assertRaisesRegex(ValueError, 'URL/service/chain'):
            reuse.reused_rows(self.store, other, forged)

    def test_original_raw_and_parquet_corruption_rejected_on_restart(self):
        for corrupt_part in (False, True):
            with self.subTest(part=corrupt_part), tempfile.TemporaryDirectory() as tmp:
                store = make_store(tmp)
                source = make_task([1])
                cp, _, ref = commit_headers(store, source)
                target = make_task([1], scope='later')
                reuse.initialize(store, [source, target], {source['id']: cp})
                plan = reuse.prepare_plan(store, target)
                path = store.root / (cp['pages'][0]['parquet_parts'][0]['path'] if corrupt_part else ref)
                path.write_bytes(path.read_bytes() + b'corrupt')
                with self.assertRaises(ValueError):
                    reuse.reused_rows(Store(store.root, offline=True), target, plan)

    def test_rehashed_wrong_request_error_and_result_provenance_rejected(self):
        mutations = [lambda e: e.update(url='https://wrong.invalid'),
                     lambda e: e.update(service='wrong-service'),
                     lambda e: e.update(success=False), lambda e: e.update(truncated=True),
                     lambda e: e['request'][0].update(params=['0x2', False]),
                     lambda e: e.update(body_sha256='0' * 64),
                     lambda e: e.update(request_fingerprint='0' * 64)]
        for mutate in mutations:
            with self.subTest(mutate=mutate), tempfile.TemporaryDirectory() as tmp:
                store = make_store(tmp)
                source = make_task([1])
                cp, _, _ = commit_headers(store, source, envelope_mutator=mutate)
                with self.assertRaises(ValueError):
                    reuse.initialize(store, [source], {source['id']: cp})

    def test_conflicting_hash_or_native_result_never_silently_merges(self):
        source, cp, _, _ = self.seed((1,))
        other = make_task([{'number': 1, 'hash': '0x' + 'ef' * 32}], scope='fork')
        cp2, _, _ = commit_headers(self.store, other)
        summary = reuse.initialize(self.store, [source, other])
        self.assertEqual(summary['conflicting_source_heights'], 1)
        with self.assertRaisesRegex(ValueError, 'Conflicting accepted'):
            reuse.prepare_plan(self.store, source)
        with tempfile.TemporaryDirectory() as tmp:
            store = make_store(tmp)
            first, second = make_task([1]), make_task([1], scope='changed-native')
            commit_headers(store, first)
            commit_headers(store, second, overrides={1: {'extraUnverifiedField': 'changed'}})
            reuse.initialize(store, [first, second])
            with self.assertRaisesRegex(ValueError, 'Conflicting accepted'):
                reuse.prepare_plan(store, first)

    def test_plan_missing_overlap_duplicate_wrong_id_and_tampering_fail_closed(self):
        source, cp, _, _ = self.seed()
        target = make_task([2, 3])
        reuse.initialize(self.store, [source, target], {source['id']: cp})
        good = reuse.prepare_plan(self.store, target)
        for mutation in (lambda p: p.update(request_blocks=[]),
                         lambda p: p['reused'].append(deepcopy(p['reused'][0])),
                         lambda p: p['reused'][0].update(source_rpc_id=1),
                         lambda p: p['reused'][0].update(source_result_sha256='0' * 64)):
            plan = deepcopy(good)
            mutation(plan)
            plan['plan_id'] = digest(canonical({k: v for k, v in plan.items() if k != 'plan_id'}).encode())
            with self.assertRaises(ValueError):
                reuse.reused_rows(self.store, target, plan)
        target_cp = self.save_plan(target, good)
        target_cp.update(status='available_response_collected', coverage={})
        with self.assertRaises(ValueError):
            reuse.verify_checkpoint(self.store, target, target_cp, [])

    def test_uncommitted_or_validation_failed_sources_do_not_cover(self):
        source, cp, _, _ = self.seed()
        target = make_task([1], scope='target')
        changed = deepcopy(cp)
        changed['pages'] = []
        changed['rows'] = 0
        self.store.save_checkpoint(source, changed)
        reuse.initialize(self.store, [source, target])
        self.assertEqual(reuse.prepare_plan(self.store, target)['reused'], [])
        self.store.save_checkpoint(source, dict(cp, status='validation_failed'))
        reuse.initialize(self.store, [source, target])
        self.assertEqual(reuse.prepare_plan(self.store, target)['reused'], [])

    def test_only_actual_residual_pages_become_reuse_sources(self):
        source, cp, _, _ = self.seed()
        target = make_task([2, 3])
        reuse.initialize(self.store, [source, target], {source['id']: cp})
        plan = reuse.prepare_plan(self.store, target)
        self.save_plan(target, plan)
        mixed_cp, _, _ = commit_headers(self.store, target, plan=plan)
        reuse.observe_committed(self.store, target, mixed_cp)
        final = make_task([2, 3], scope='last')
        next_plan = reuse.prepare_plan(self.store, final)
        second_source = json.loads((self.root / next_plan['reused'][1]['source_ref']).read_bytes())
        self.assertEqual(second_source['source_task']['id'], target['id'])
        self.assertEqual(second_source['source_page']['request_blocks'], [target['blocks'][1]])
        self.assertEqual(next_plan['reused'][1]['source_rpc_id'], 1)

    def test_exact_large_block_number_and_bounded_cache(self):
        number = (1 << 53) + 1
        source, cp, _, _ = self.seed((number,))
        pending = [make_task([number, number + i], scope=str(i)) for i in range(1, 30)]
        summary = reuse.initialize(self.store, [source] + pending, {source['id']: cp})
        self.assertEqual(summary['accepted_header_locators'], 1)
        self.assertEqual(reuse.prepare_plan(self.store, pending[0])['reused'][0]['number'], number)
        self.assertLessEqual(len(self.store.header_reuse_index.rows_cache), reuse.PAGE_CACHE_SIZE)

    def test_foreign_chain_is_rejected_on_task_and_store(self):
        source, cp, _, _ = self.seed((1,))
        reuse.initialize(self.store, [source], {source['id']: cp})
        for chain in (1, True, '42161'):
            with self.subTest(task_chain=chain), self.assertRaisesRegex(ValueError, 'chain_id'):
                reuse.prepare_plan(self.store, dict(source, chain_id=chain))
        self.store.config['chain_id'] = 1
        with self.assertRaisesRegex(ValueError, 'chain_id'):
            reuse.prepare_plan(self.store, source)

    def test_later_conflict_invalidates_previously_fixed_reuse_plan(self):
        source, cp, _, _ = self.seed((1,))
        target = make_task([1], scope='fixed-before-fork')
        reuse.initialize(self.store, [source, target], {source['id']: cp})
        plan = reuse.prepare_plan(self.store, target)
        fork = make_task([{'number': 1, 'hash': '0x' + 'ef' * 32}], scope='later-fork')
        fork_cp, _, _ = commit_headers(self.store, fork)
        reuse.observe_committed(self.store, fork, fork_cp)
        with self.assertRaisesRegex(ValueError, 'conflicting accepted'):
            reuse.reused_rows(self.store, target, plan)

    def test_index_auxiliary_state_is_bounded_and_failed_work_is_excluded(self):
        self.store.config['header_reuse_maximum_index_entries'] = 1
        tasks = []
        for number in range(1, 12):
            task, _, _, _ = self.seed((number,), scope=str(number))
            tasks.append(task)
        duplicate, _, _, _ = self.seed((1,), scope='duplicate-source')
        tasks.append(duplicate)
        failed = make_task([1], scope='failed-target')
        self.store.save_checkpoint(failed, {'status': 'validation_failed', 'rows': 0, 'pages': []})
        tasks.append(failed)
        summary = reuse.initialize(self.store, tasks)
        state = self.store.header_reuse_index
        self.assertEqual(len(state.members), 1)
        self.assertEqual(len(state.heights), 1)
        self.assertEqual(len(state.source_pages), 1)
        self.assertEqual(len(state.verified), 1)
        self.assertEqual(len(state.rows_cache), 1)
        self.assertEqual(summary['pending_no_page_batches'], 0)
        self.assertEqual(summary['excluded_failed_or_source_limited_batches'], 1)
        self.assertEqual(summary['capacity_skipped_headers'], 10)


if __name__ == '__main__':
    unittest.main()
