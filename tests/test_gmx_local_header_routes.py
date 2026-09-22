"""Offline route, checkpoint, provenance and actual scheduler integration."""
from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as driver
import gmx_local_header_routes as routes
import gmx_local_header_reuse as reuse
import gmx_local_headers as headers
from gmx_local_queue import WorkQueue
from gmx_local_store import Store, Deferred, canonical, digest
from test_gmx_local_header_reuse import make_store, make_task, native_header

URL = 'https://independent.invalid/rpc'
SERVICE = 'independent-rpc'


class Response:
    status = 200
    headers = {}
    def __init__(self, value, finished=lambda:None):
        self.body = canonical(value).encode();self.finished = finished
    def read(self, maximum):return self.body[:maximum]
    def __enter__(self):return self
    def __exit__(self, *_):self.finished()


def approve(store, *, shards=None):
    proof = {'endpoint':URL, 'provider_service':SERVICE, 'chain_id':42161,
             'method':'eth_getBlockByNumber', 'maximum_tested_batch_items':20,
             'all_requested_number_hashes_verified':True, 'all_response_ids_exact':True,
             'full_native_control_result_equal_to_original':True,
             'original_provider':make_task([1])['url']}
    body = canonical(proof).encode();ref = 'approvals/provider.json'
    store.write_bytes(ref,body,immutable=True)
    spec = {'name':'independent', 'url':URL, 'service':SERVICE, 'maximum_batch_items':20,
            'approval_ref':ref, 'approval_sha256':digest(body)}
    store.config.update(header_evidence_reuse=True, approved_header_routes=[spec],
                        header_route_shards=shards or ['independent'])
    routes.initialize(store)
    return spec


def reply(payload):
    result = []
    for request in payload:
        number = int(request['params'][0],16)
        block = {'number':number,'hash':'0x'+format(number,'064x')}
        result.append({'jsonrpc':'2.0','id':request['id'],'result':native_header(block)})
    return result


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=make_store(self.tmp.name);self.root=self.store.root

    def test_weighted_shards_are_stable_and_keep_attempts_plans_and_pages_original(self):
        approve(self.store,shards=['independent']*3+['original'])
        observed=Counter()
        for n in range(1,101):
            task=make_task([n]);before=deepcopy(task)
            expected=SERVICE if int(digest(task['id'].encode()),16)%4<3 else task['service']
            self.assertEqual(routes.service(self.store,task,{}),expected);observed[expected]+=1
            for cp in ({'status':'deferred'},{'status':'active'}, {'pages':[{}]}, {'header_reuse_plan':{}}):
                self.assertIsNone(routes.select(self.store,task,cp))
            self.assertEqual(task,before)
        self.assertEqual(set(observed),{SERVICE,make_task([1])['service']})
        task=make_task([999]);routes.service(self.store,task,{})
        with patch.object(routes,'_approval',side_effect=AssertionError('Repeated file validation in hot service lookup')):
            for _ in range(100):routes.service(self.store,task,{})

    def test_three_item_capacity_or_mismatched_proof_rejected_before_checkpoint(self):
        spec=approve(self.store);task=make_task(range(1,21))
        for key,value in [('maximum_batch_items',3),('approval_sha256','0'*64),('service','unproved-provider')]:
            bad={**spec,key:value};self.store.config['approved_header_routes']=[bad]
            with self.assertRaises(ValueError):routes.initialize(self.store)
        self.assertFalse((self.root/self.store.checkpoint_path(task)).exists())

    def test_full_batch_commit_actual_source_url_offline_verify_and_logical_reuse(self):
        approve(self.store);task=make_task(range(1,21));before=deepcopy(task)
        def http(request,**_):
            cp=self.store.checkpoint(task)
            self.assertEqual(cp['header_route']['task_fingerprint'],digest(canonical(task).encode()))
            self.assertEqual(cp['header_reuse_plan']['request_blocks'],task['blocks'])
            self.assertEqual(request.full_url,URL)
            payload=json.loads(request.data);self.assertEqual(payload,headers.payload(task))
            return Response(reply(payload))
        with patch('urllib.request.urlopen',side_effect=http) as request:
            cp,used=driver.run_headers(self.store,task,lambda _:None)
        self.assertEqual(request.call_count,1);self.assertEqual((used,cp['rows']),(1,20));self.assertEqual(task,before)
        self.assertEqual(cp['task_fingerprint'],digest(canonical(before).encode()))
        import pyarrow.parquet as pq
        records=pq.read_table(self.root/cp['pages'][0]['parquet_ref']).to_pylist()
        self.assertEqual({r['source_url'] for r in records},{URL})
        self.assertEqual({r['source_task_id'] for r in records},{task['id']})
        env=json.loads(gzip.decompress((self.root/cp['pages'][0]['raw_ref']).read_bytes()))
        self.assertEqual((env['url'],env['service']),(URL,SERVICE))
        # Replay depends on frozen route proof, not current routing enablement.
        self.store.config.update(approved_header_routes=[],header_route_shards=['original'],header_evidence_reuse=False)
        routes.initialize(self.store)
        with patch('urllib.request.urlopen',side_effect=AssertionError('Offline verify/reuse must not request')):
            self.assertEqual(driver.verify(self.store,[task])['rows'],20)
            self.store.config['header_evidence_reuse']=True
            target=make_task([3,4],scope='another-admitted-parent')
            reuse.initialize(self.store,[task,target])
            reused,used=driver.run_headers(self.store,target,lambda _:None)
            self.assertEqual((used,reused['rows'],reused['coverage']['reused_headers']),(0,0,2))
            self.assertEqual(driver.verify(self.store,[task,target])['rows'],20)

    def test_crash_after_route_save_and_disabled_config_never_requests_original_provider(self):
        approve(self.store);task=make_task([1]);cp=self.store.checkpoint(task)
        routes.prepare(self.store,task,cp)
        self.assertNotIn('header_reuse_plan',cp)
        self.store.config.update(approved_header_routes=[],header_route_shards=['original'],header_evidence_reuse=False)
        routes.initialize(self.store)
        with patch('urllib.request.urlopen',side_effect=AssertionError('No fallback to original endpoint')):
            with self.assertRaisesRegex(Deferred,'no longer approved'):driver.run_headers(self.store,task,lambda _:None)
        self.assertEqual(self.store.checkpoint(task)['header_route'],cp['header_route'])

    def test_committed_routed_page_can_finalize_without_enabled_route_or_new_request(self):
        approve(self.store);task=make_task([1])
        with patch('urllib.request.urlopen',side_effect=lambda request,**_:Response(reply(json.loads(request.data)))),patch.object(reuse,'coverage',side_effect=RuntimeError('crash after durable page')):
            with self.assertRaisesRegex(RuntimeError,'crash'):driver.run_headers(self.store,task,lambda _:None)
        cp=self.store.checkpoint(task);self.assertEqual((cp['status'],len(cp['pages'])),('active',1))
        self.store.config.update(approved_header_routes=[],header_route_shards=['original'],header_evidence_reuse=False)
        routes.initialize(self.store)
        with patch('urllib.request.urlopen',side_effect=AssertionError('Committed page replay must not request')):
            cp,used=driver.run_headers(self.store,task,lambda _:None)
            self.assertEqual((used,cp['status']),(0,'available_response_collected'))
            self.assertEqual(driver.verify(self.store,[task])['rows'],1)

    def test_page_route_or_approval_tampering_blocks_native_replay(self):
        approve(self.store);task=make_task([1])
        with patch('urllib.request.urlopen',side_effect=lambda request,**_:Response(reply(json.loads(request.data)))):
            cp,_=driver.run_headers(self.store,task,lambda _:None)
        page=deepcopy(cp['pages'][0]);page.pop('header_route')
        with self.assertRaisesRegex(ValueError,'lacks its persisted'):routes.page_task(self.store,task,page)
        page=deepcopy(cp['pages'][0]);page['header_route']['url']='https://wrong.invalid'
        with self.assertRaisesRegex(ValueError,'immutable logical task'):routes.page_task(self.store,task,page)
        (self.root/cp['header_route']['approval_ref']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'approval'):driver.verify(self.store,[task])

    def test_queue_services_and_actual_workers_overlap_without_mutating_logical_tasks(self):
        approve(self.store);self.store.config.update(parallel_service_workers=2,maximum_task_retry_cycles_per_run=0,automatic_account_expansion=False)
        original=[make_task([n]) for n in (1,2)];routed=[make_task([n]) for n in (3,4)];tasks=original+routed;before=deepcopy(tasks)
        for task in original:
            cp=self.store.checkpoint(task);cp['status']='active';self.store.save_checkpoint(task,cp)
        active=Counter();peaks=Counter();seen=set();barrier=threading.Barrier(2);lock=threading.Lock()
        def http(request,**_):
            provider=request.full_url
            with lock:
                first=provider not in seen;seen.add(provider);active[provider]+=1
                peaks[provider]=max(peaks[provider],active[provider]);peaks['total']=max(peaks['total'],sum(active.values()))
            if first:barrier.wait(timeout=5)
            def done():
                with lock:active[provider]-=1
            return Response(reply(json.loads(request.data)),done)
        saved=[];save=self.store.save
        def capture(ref,value):
            if ref=='reports/current-task.json' and value.get('status')=='running':saved.append(deepcopy(value))
            return save(ref,value)
        with patch('urllib.request.urlopen',side_effect=http),patch.object(self.store,'save',side_effect=capture):
            pages,chunks=driver.run(self.store,tasks)
        self.assertEqual((pages,chunks),(4,4));self.assertEqual(tasks,before)
        self.assertEqual((peaks[URL],peaks[original[0]['url']],peaks['total']),(1,1,2))
        self.assertTrue(any(set(r['active_service_tasks'])=={SERVICE,original[0]['service']} for r in saved))
        self.assertEqual(driver.verify(self.store,tasks)['rows'],4)

    def test_provider_cooldown_is_separate_and_does_not_reassign_a_saved_route(self):
        approve(self.store);task=make_task([1]);cp=self.store.checkpoint(task);routes.prepare(self.store,task,cp)
        self.store._publish_service_cooldown(SERVICE,time.time()+60)
        with patch('urllib.request.urlopen',side_effect=AssertionError('Provider cooldown must block dispatch')):
            with self.assertRaises(Deferred):driver.run_headers(self.store,task,lambda _:None)
        self.assertEqual(routes.service(self.store,task,self.store.checkpoint(task)),SERVICE)
        other=make_task([2]);other_cp=self.store.checkpoint(other);other_cp['status']='active';self.store.save_checkpoint(other,other_cp)
        with patch('urllib.request.urlopen',side_effect=lambda request,**_:Response(reply(json.loads(request.data)))) as http:
            cp,used=driver.run_headers(self.store,other,lambda _:None)
        self.assertEqual(used,1);self.assertEqual(http.call_args.args[0].full_url,other['url'])

    def test_serial_uses_actual_service_for_cooldown_and_activity_reporting(self):
        approve(self.store);self.store.config.update(parallel_service_workers=1,automatic_account_expansion=False)
        task=make_task([1]);self.store._publish_service_cooldown(task['service'],time.time()+60)
        observed=[];save=self.store.save
        def capture(ref,value):
            if ref=='reports/current-task.json':observed.append(deepcopy(value))
            return save(ref,value)
        with patch('urllib.request.urlopen',side_effect=lambda request,**_:Response(reply(json.loads(request.data)))),patch.object(self.store,'save',side_effect=capture):
            pages,chunks=driver.run(self.store,[task],max_pages=1)
        self.assertEqual((pages,chunks),(1,1))
        self.assertEqual(observed[0]['service'],SERVICE)
        self.assertEqual(observed[0]['logical_service'],task['service'])
        self.assertEqual(observed[-1]['active_service_tasks'],{})


if __name__=='__main__':unittest.main()
