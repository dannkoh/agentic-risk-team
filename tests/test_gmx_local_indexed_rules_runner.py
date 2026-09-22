"""Real temporary Store plus deterministic HTTP; no production or source writes."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
import gmx_local_indexed_rules_runner as runner
import gmx_local_indexed_rules as adapter
import gmx_local_store as storage
import gmx_local as driver


class Response:
    def __init__(self, value, status=200, headers=None):
        self.body = storage.canonical(value).encode(); self.status = status; self.headers = headers or {}
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, size): return self.body[:size]


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw_path = HERE / 'data/gmx_local_indexed_config_control.json'
        raw = cls.raw_path.read_bytes()
        if storage.digest(raw) != '4b0fd8ba3c7e8c76a9a6d7fd51334132ba138755f818cb4f6e2d516b1726e740':
            raise ValueError('Pinned real indexed control changed')
        env = json.loads(raw)
        if storage.digest(env['body'].encode()) != env['body_sha256']:
            raise ValueError('Pinned control body changed')
        cls.response = json.loads(env['body'])
        cls.task = runner.plan_tasks(116704839, 116704840, event_names=['SetUint'])[0]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.waiter = patch.object(storage.Store, '_wait_or_stop', lambda store, _: store._check_stop())
        self.waiter.start()

    def tearDown(self):
        self.waiter.stop(); self.temp.cleanup()

    def store(self, name='data', offline=False):
        root = self.root / name; root.mkdir(exist_ok=True)
        (root / 'config.json').write_text(json.dumps({'data_root': str(root), 'minimum_free_bytes': 0,
            'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 200000000,
            'maximum_request_attempts': 1, 'initial_requests_per_second_per_service': 1}))
        return storage.Store(root, offline=offline)

    def get(self, response=None, status=200, headers=None):
        value = deepcopy(self.response if response is None else response)
        def http(req, **_):
            self.assertEqual(req.get_method(), 'GET'); self.assertIsNone(req.data)
            return Response(value, status, headers)
        return patch.object(storage.urllib.request, 'urlopen', side_effect=http)

    def offline(self):
        return patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('Offline path requested network'))

    def verify(self, store, task, cp, scheduled=None):
        before = {str(p.relative_to(store.root)): storage.digest(p.read_bytes()) for p in store.root.rglob('*') if p.is_file()}
        with self.offline():
            result = runner.verify_checkpoint(store, task, cp, scheduled_tasks=scheduled)
        after = {str(p.relative_to(store.root)): storage.digest(p.read_bytes()) for p in store.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after, 'Offline verifier wrote a file')
        return result

    def saturated(self):
        raw = deepcopy(self.response['result'][0]); raw['topics'][0] = '0x' + '99' * 32
        return {'status': '1', 'message': 'OK', 'result': [{**raw, 'logIndex': hex(i)} for i in range(1000)]}

    def test_raw_before_checkpoint_crash_offline_resume_matches_uninterrupted(self):
        store = self.store(); task = deepcopy(self.task); original = deepcopy(task)
        with self.get() as http, patch.object(store, 'save_checkpoint', side_effect=KeyboardInterrupt('raw persisted')):
            with self.assertRaises(KeyboardInterrupt): runner.run_indexed(store, task, lambda _: self.fail('No child'))
        self.assertEqual(http.call_count, 1)
        self.assertFalse((store.root / store.checkpoint_path(task)).exists())
        self.assertEqual(len(list(store.root.glob('raw/v2/indexedConfigWrites/time=unknown/*.gz'))), 1)
        resumed = self.store(offline=True)
        with self.offline(): cp, used = runner.run_indexed(resumed, task, lambda _: self.fail('No child'))
        self.assertEqual((cp['status'], cp['rows'], len(cp['pages']), used), ('available_response_collected', 2, 1, 1))
        whole = self.store('uninterrupted')
        with self.get(): full, _ = runner.run_indexed(whole, task, lambda _: None)
        self.assertEqual(cp['pages'][0]['parquet_parts'], full['pages'][0]['parquet_parts'])
        self.assertEqual(task, original)
        self.assertEqual(self.verify(resumed, task, cp)['rows'], 2)
        with self.offline(): repeated, used = runner.run_indexed(resumed, task, lambda _: None)
        self.assertEqual((repeated, used), (cp, 0))

    def test_parquet_before_checkpoint_crash_preserves_orphan_and_reuses_exact_bytes(self):
        store = self.store(); save = store.save_checkpoint
        def interrupt(task, cp):
            if cp['pages']: raise KeyboardInterrupt('Parquet persisted before committed page')
            return save(task, cp)
        with self.get(), patch.object(store, 'save_checkpoint', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt): runner.run_indexed(store, self.task, lambda _: None)
        old = store.checkpoint(self.task); self.assertEqual(old['pages'], [])
        parts = {str(p.relative_to(store.root)): p.read_bytes() for p in store.root.glob('tables/**/*.parquet')}
        self.assertEqual(len(parts), 1)
        resumed = self.store(offline=True)
        with self.offline(): cp, used = runner.run_indexed(resumed, self.task, lambda _: None)
        self.assertEqual((len(cp['pages']), cp['rows'], used), (1, 2, 1))
        for ref, body in parts.items(): self.assertEqual((store.root / ref).read_bytes(), body)
        self.verify(resumed, self.task, cp)

    def test_committed_page_before_terminal_crash_resumes_without_request_or_duplicate_page(self):
        store = self.store(); save = store.save_checkpoint
        def interrupt(task, cp):
            if cp['status'] == 'available_response_collected': raise KeyboardInterrupt('Before terminal checkpoint')
            return save(task, cp)
        with self.get(), patch.object(store, 'save_checkpoint', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt): runner.run_indexed(store, self.task, lambda _: None)
        cp = store.checkpoint(self.task); self.assertEqual((cp['status'], len(cp['pages'])), ('active', 1))
        self.verify(store, self.task, cp)
        resumed = self.store(offline=True)
        with self.offline(): cp, used = runner.run_indexed(resumed, self.task, lambda _: None)
        self.assertEqual((cp['status'], len(cp['pages']), used), ('available_response_collected', 1, 0))
        self.verify(resumed, self.task, cp)

    def test_cap_child_durability_crash_then_resume_no_duplicate_rows_or_tail_request(self):
        task = runner.plan_tasks(116704839, 116704845, event_names=['SetUint'])[0]
        original = deepcopy(task); store = self.store(); children = {}
        def interrupted(child):
            cp = store.checkpoint(task)
            self.assertEqual(cp['status'], 'active'); self.assertEqual(cp['pages'], [])
            self.assertTrue((store.root / cp['indexed_split_plan']['path']).exists())
            if children: raise KeyboardInterrupt('Only one durable child')
            store.append('manifests/related-tasks.jsonl', child); children[child['id']] = child
        with self.get(self.saturated()) as http:
            with self.assertRaises(KeyboardInterrupt): runner.run_indexed(store, task, interrupted)
        self.assertEqual(http.call_count, 1)
        cp = store.checkpoint(task); self.assertEqual((cp['status'], cp['rows'], cp['pages']), ('active', 0, []))
        self.assertEqual(self.verify(store, task, cp)['retained_source_rows'], 1000)
        resumed = self.store(offline=True)
        def enqueue(child):
            if child['id'] not in children:
                resumed.append('manifests/related-tasks.jsonl', child); children[child['id']] = child
        with self.offline(): cp, used = runner.run_indexed(resumed, task, enqueue)
        self.assertEqual((cp['status'], cp['rows'], len(cp['pages']), used), ('superseded_by_split', 0, 0, 0))
        self.assertEqual(len((resumed.root / 'manifests/related-tasks.jsonl').read_text().splitlines()), 2)
        self.assertFalse(list(resumed.root.glob('tables/**/*.parquet')))
        self.assertEqual(task, original)
        self.assertEqual([(t['from_block'], t['to_block_exclusive']) for t in children.values()], [(116704839,116704842),(116704842,116704845)])
        self.verify(resumed, task, cp, children)
        with self.assertRaisesRegex(ValueError, 'inventory required'): runner.verify_checkpoint(resumed, task, cp)
        with self.assertRaisesRegex(ValueError, 'not durably scheduled'):
            runner.verify_checkpoint(resumed, task, cp, scheduled_tasks={})
        changed = deepcopy(children); changed[next(iter(changed))]['url'] += '&page=2'
        with self.assertRaisesRegex(ValueError, 'not durably scheduled'):
            runner.verify_checkpoint(resumed, task, cp, scheduled_tasks=changed)

    def test_cap_single_block_is_explicit_gap_with_raw_and_no_fake_page(self):
        store = self.store()
        with self.get(self.saturated()) as http:
            cp, used = runner.run_indexed(store, self.task, lambda _: self.fail('Single block cannot split'))
        self.assertEqual((http.call_count, cp['status'], cp['rows'], len(cp['pages']), used), (1, 'source_limited', 0, 0, 0))
        self.assertTrue(cp['indexed_coverage']['single_block_saturation'])
        self.assertFalse(cp['indexed_coverage']['source_query_exhausted_below_cap'])
        self.assertEqual(self.verify(store, self.task, cp)['retained_source_rows'], 1000)

    def test_success_empty_is_actual_page_while_http200_application_error_remains_raw_error(self):
        empty = self.store('empty')
        with self.get({'status':'0','message':'No logs found','result':[]}):
            cp, used = runner.run_indexed(empty, self.task, lambda _: None)
        self.assertEqual((cp['status'], cp['rows'], len(cp['pages']), used), ('available_response_collected', 0, 1, 1))
        self.assertTrue(cp['indexed_coverage']['source_reported_empty'])
        self.assertFalse(cp['complete_chain_history']); self.assertFalse(cp['complete_requested_coverage'])
        self.verify(empty, self.task, cp)
        failed = self.store('failed')
        with self.get(runner.ERROR_CONTROL) as http:
            with self.assertRaises(storage.Deferred): runner.run_indexed(failed, self.task, lambda _: None)
        self.assertEqual(http.call_count, 1)
        cp = failed.checkpoint(self.task); self.assertEqual((cp['rows'], cp['pages']), (0, []))
        errors = list(failed.root.glob('raw/errors/*.gz')); self.assertEqual(len(errors), 1)
        self.assertFalse(json.loads(gzip.decompress(errors[0].read_bytes()))['success'])
        self.assertGreater(failed.service_retry_at[adapter.SERVICE], 0)
        self.assertFalse(list(failed.root.glob('raw/v2/indexedConfigWrites/time=unknown/*.gz')))

    def test_shared_cooldown_and_http429_do_not_split_or_advance(self):
        store = self.store(); store.service_retry_at[adapter.SERVICE] = 2**40
        with self.offline():
            with self.assertRaises(storage.Deferred): runner.run_indexed(store, self.task, lambda _: self.fail('No child'))
        self.assertFalse((store.root / store.checkpoint_path(self.task)).exists())
        store.service_retry_at.clear()
        with self.get({'message':'rate limit'},status=429,headers={'Retry-After':'300'}) as http:
            with self.assertRaises(storage.Deferred): runner.run_indexed(store, self.task, lambda _: self.fail('No child'))
        self.assertEqual(http.call_count, 1)
        self.assertEqual(store.checkpoint(self.task)['pages'], [])

    def test_task_identity_url_service_foreign_chain_and_missing_store_branch_fail_before_request(self):
        for key, value in [('from_block',116704838), ('url',self.task['url']+'&page=2'),
                           ('service','other'), ('chain_id',1), ('max_response_bytes',True)]:
            task = deepcopy(self.task); task[key] = value
            with self.offline(), self.assertRaises(ValueError): runner.run_indexed(self.store(key), task, lambda _: None)
        with patch.object(storage, 'response_validation_error', return_value=None), self.offline():
            with self.assertRaisesRegex(ValueError, 'not integrated'):
                runner.run_indexed(self.store('branch'), self.task, lambda _: None)

    def test_forged_body_or_rehashed_wrong_request_and_parquet_corruption_rejected_offline(self):
        store = self.store()
        with self.get(): cp, _ = runner.run_indexed(store, self.task, lambda _: None)
        ref = cp['pages'][0]['raw_ref']; path = store.root / ref; original = path.read_bytes()
        env = json.loads(gzip.decompress(original)); env['url'] += '&page=2'
        forged = gzip.compress((storage.canonical(env)+'\n').encode(),mtime=0); path.write_bytes(forged)
        changed = deepcopy(cp)
        changed['pages'][0]['raw_sha256'] = storage.digest(forged)
        changed['indexed_response_witness']['raw_sha256'] = storage.digest(forged)
        with self.assertRaisesRegex(ValueError, 'binding differs'): runner.verify_checkpoint(store,self.task,changed)
        path.write_bytes(original)
        part = store.root / cp['pages'][0]['parquet_parts'][0]['path']; part.write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'checksum differs'): runner.verify_checkpoint(store,self.task,cp)

    def test_checkpoint_false_completeness_and_invalid_versions_rejected_even_empty(self):
        store = self.store()
        with self.get({'status':'0','message':'No logs found','result':[]}):
            cp, _ = runner.run_indexed(store, self.task, lambda _: None)
        for version in (None, True, 2):
            changed = deepcopy(cp); changed['pages'][0]['indexed_normalization_version'] = version
            with self.assertRaisesRegex(ValueError,'version'): runner.verify_checkpoint(store,self.task,changed)
        changed = deepcopy(cp); changed['complete_chain_history'] = True
        with self.assertRaisesRegex(ValueError,'must not assert'): runner.verify_checkpoint(store,self.task,changed)

    def test_changed_checkpoint_fingerprint_and_zero_page_witness_count_fail_closed(self):
        store = self.store()
        with self.get(self.saturated()):
            cp, _ = runner.run_indexed(store, self.task, lambda _: None)
        changed = deepcopy(cp); changed['task_fingerprint'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            runner.verify_checkpoint(store, self.task, changed)
        changed = deepcopy(cp); changed['indexed_response_witness']['source_rows'] = 999
        with self.assertRaisesRegex(ValueError, 'witness differs'):
            runner.verify_checkpoint(store, self.task, changed)
        changed = deepcopy(cp); changed['status'] = 'available_response_collected'
        with self.assertRaisesRegex(ValueError, 'outcome differs'):
            runner.verify_checkpoint(store, self.task, changed)

    def test_oversized_response_cannot_publish_successful_witness_or_empty_completion(self):
        store = self.store(); task = deepcopy(self.task); task['max_response_bytes'] = 1024
        with self.get() as http:
            with self.assertRaises(storage.Deferred):
                runner.run_indexed(store, task, lambda _: self.fail('No source-cap child without a valid response'))
        self.assertEqual(http.call_count, 1)
        self.assertFalse((store.root / store.checkpoint_path(task)).exists())
        errors = list(store.root.glob('raw/errors/*.gz'))
        self.assertEqual(len(errors), 1)
        error = json.loads(gzip.decompress(errors[0].read_bytes()))
        self.assertTrue(error['truncated']); self.assertFalse(error['success'])

    def test_http200_rate_limit_stops_first_attempt_even_with_normal_global_four(self):
        store = self.store(); store.config['maximum_request_attempts'] = 4
        with self.get({'status':'0','message':'NOTOK','result':'Max rate limit reached'}) as http:
            with self.assertRaises(storage.Deferred) as failure:
                driver.runner_for(self.task)(store,self.task,lambda _:self.fail('No children'))
        self.assertEqual(http.call_count,1)
        saved=json.loads((store.root/'checkpoints/services.json').read_text())
        self.assertGreater(saved[adapter.SERVICE],0)
        self.assertEqual(saved[adapter.SERVICE],failure.exception.retry_at)
        self.assertEqual(len(list(store.root.glob('raw/errors/*.gz'))),1)
        self.assertFalse((store.root/store.checkpoint_path(self.task)).exists())

    def test_production_driver_dispatch_and_offline_verifier_include_zero_page_parent_witness(self):
        import contextlib,io
        store=self.store();parent=runner.plan_tasks(116704839,116704841,event_names=['SetUint'])[0]
        scheduled={parent['id']:parent}
        def enqueue(child):
            if child['id'] not in scheduled:
                store.append('manifests/related-tasks.jsonl',child);scheduled[child['id']]=child
        with self.get(self.saturated()):
            cp,_=driver.runner_for(parent)(store,parent,enqueue)
        self.assertEqual(cp['status'],'superseded_by_split')
        first,second=[t for t in scheduled.values() if t['id']!=parent['id']]
        with self.get():leaf,_=driver.runner_for(first)(store,first,enqueue)
        with self.get({'status':'0','message':'No logs found','result':[]}):
            empty,_=driver.runner_for(second)(store,second,enqueue)
        self.assertEqual(leaf['rows'],2);self.assertEqual(empty['rows'],0)
        with self.offline(),contextlib.redirect_stdout(io.StringIO()):driver.verify(store,list(scheduled.values()))
        result=json.loads((store.root/'reports/offline-verification.json').read_text())
        self.assertEqual((result['pages'],result['rows'],result['indexed_response_witnesses']), (2,2,3))
        self.assertEqual(result['indexed_retained_source_rows'],1002)
        self.assertTrue(result['indexed_source_rows_are_not_unique_across_parent_child_ranges'])
        with self.offline(),self.assertRaisesRegex(ValueError,'not durably scheduled'):
            driver.verify(store,[parent])

    def test_initial_inventory_requires_opt_in_and_explicit_bounds_and_stable_module(self):
        self.assertEqual(adapter.initial_tasks({}),[])
        self.assertEqual(adapter.initial_tasks({'indexed_config_collection':True}),[])
        config={'indexed_config_collection':True,'indexed_config_ranges':[{
            'from_block':116704839,'to_block_exclusive':116704840,'event_names':['SetUint']}]}
        tasks=adapter.initial_tasks(config)
        self.assertEqual(tasks,[self.task])
        self.assertEqual(tasks[0]['source_module'],'gmx_local_indexed_rules')
        self.assertEqual(tasks[0]['priority'],30)
        self.assertIs(driver.module_for(tasks[0]),adapter)
        self.assertEqual(len(runner.plan_tasks(1,2)),5)
        for bad in [{'from_block':1,'to_block_exclusive':2,'url':'https://invalid.example'},
                    {'from_block':True,'to_block_exclusive':2}]:
            with self.assertRaises(ValueError):adapter.initial_tasks({'indexed_config_collection':True,'indexed_config_ranges':[bad]})

    def test_no_invented_native_fields_and_exact_source_values_in_parquet(self):
        import pyarrow.parquet as pq
        store = self.store()
        with self.get(): cp, _ = runner.run_indexed(store, self.task, lambda _: None)
        rows = pq.ParquetFile(store.root / cp['pages'][0]['parquet_parts'][0]['path']).read().to_pylist()
        for row in rows:
            self.assertIsNone(row['indexed_block_hash']); self.assertIsNone(row['indexed_removed'])
            self.assertIsNone(row['timestamp']); self.assertFalse(row['native_log_order_verified'])
            self.assertFalse(row['effective_state_write_verified'])
            self.assertRegex(row['value_raw'],r'^[0-9]+$')
            self.assertEqual(row['source_url'],self.task['url'])
        self.verify(store,self.task,cp)


if __name__ == '__main__': unittest.main()
