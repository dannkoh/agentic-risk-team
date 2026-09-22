"""Exercise real concurrent acquisition, source isolation and durable restart."""
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as collector
from gmx_local_store import Store, Deferred, CollectionStopped, digest, read_json


class Response:
    status = 200
    headers = {}
    def __init__(self, body, finished):
        self.body = json.dumps(body).encode()
        self.finished = finished
    def __enter__(self): return self
    def __exit__(self, *_): self.finished()
    def read(self, size=-1): return self.body[:size] if size >= 0 else self.body


class ParallelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        config = {'data_root':str(self.root), 'minimum_free_bytes':0, 'reserve_disk_fraction':0,
            'maximum_dataset_bytes':1_000_000_000, 'initial_requests_per_second_per_service':1000,
            'parallel_service_workers':2, 'automatic_account_expansion':False}
        (self.root/'config.json').write_text(json.dumps(config))
        self.store = Store(self.root)

    def tearDown(self): self.tmp.cleanup()

    def task(self, name, service, start):
        return {'id':name, 'protocol':'v2', 'entity':'positionChanges', 'table':'position_events',
            'service':service, 'url':'https://' + service + '.invalid/graphql', 'dialect':'squid',
            'root_field':'positionChanges', 'count_field':'positionChangesConnection',
            'fields':['id','timestamp'], 'where':{'timestamp_gte':start,'timestamp_lt':start+1},
            'time_field':'timestamp', 'start':start,'end':start+1,'order_by':'id_ASC',
            'page_size':2,'scope':'test','priority':10}

    def test_skipped_checkpoints_do_not_buy_more_relationship_dispatches(self):
        self.store.config['representative_batches_before_bulk'] = 2
        self.store.config['maximum_task_retry_cycles_per_run'] = 0
        for workers in (1, 2):
            with self.subTest(workers=workers):
                self.store.config['parallel_service_workers'] = workers
                prefix = f'w{workers}-'
                relations = [{**self.task(prefix + f'relation-{i}', 'squid', 1000+i), 'priority': 15}
                             for i in range(8)]
                statuses = ['complete', 'available_response_collected', 'available_evidence_reused', 'validation_failed',
                            'superseded_by_split', 'source_limited', 'deferred']
                skipped = []
                for priority in (15, 30):
                    for i in range(60):
                        task = {**self.task(prefix + f'skipped-{priority}-{i}', 'squid', i), 'priority': priority}
                        skipped.append(task)
                        self.store.save_checkpoint(task, {'status': statuses[i % len(statuses)], 'pages': [], 'rows': 0})
                primary = {**self.task(prefix + 'primary', 'squid', 2000), 'priority': 30}
                accounting = {**self.task(prefix + 'accounting', 'squid', 3000), 'priority': 16,
                              'source_module': 'gmx_local_v2_accounting'}
                dispatched = []
                def runner(store, task, enqueue, budget):
                    dispatched.append(task['id'].removeprefix(prefix))
                    if 'relation-' in task['id']:
                        raise Deferred('fixture relationship timeout')
                    cp = {'status': 'complete', 'pages': [], 'rows': 0}
                    store.save_checkpoint(task, cp)
                    return cp, 0
                with self.store.lock(), patch.object(collector, 'run_graphql', side_effect=runner):
                    collector.run(self.store, [*skipped, *relations, primary, accounting])
                self.assertEqual(dispatched[:6], ['relation-0', 'relation-1', 'primary',
                                                 'relation-2', 'relation-3', 'accounting'])
                self.assertFalse(any(name.startswith('skipped-') for name in dispatched))

    def test_expired_bulk_deadline_is_promoted_while_representatives_remain(self):
        import gmx_local_parallel
        self.store.config['representative_batches_before_bulk'] = 2
        for workers in (1, 2):
            with self.subTest(workers=workers):
                self.store.config['parallel_service_workers'] = workers
                prefix = f'deadline-w{workers}-'
                relations = [{**self.task(prefix + f'relation-{i}', 'squid', 1000+i), 'priority': 15}
                             for i in range(8)]
                bulk = {**self.task(prefix + 'bulk', 'squid', 2000), 'priority': 30}
                now = [time.time()]
                deadline = now[0] + 30
                self.store.save_checkpoint(bulk, {'status': 'active', 'pages': [], 'rows': 0, 'retry_at': deadline})
                clock = SimpleNamespace(time=lambda: now[0], monotonic=time.monotonic, sleep=time.sleep)
                dispatched = []
                def runner(store, task, enqueue, budget):
                    dispatched.append((task['id'].removeprefix(prefix), now[0]))
                    now[0] += 10
                    cp = {'status': 'complete', 'pages': [], 'rows': 0}
                    store.save_checkpoint(task, cp)
                    return cp, 0
                with self.store.lock(), patch.object(collector, 'run_graphql', side_effect=runner), \
                        patch.object(collector, 'time', clock), patch.object(gmx_local_parallel, 'time', clock):
                    collector.run(self.store, [*relations, bulk])
                self.assertEqual([name for name, _ in dispatched[:4]],
                                 ['relation-0', 'relation-1', 'relation-2', 'bulk'])
                self.assertEqual(dispatched[3][1], deadline)

    def test_independent_services_overlap_same_service_serializes_and_rebuilds(self):
        tasks = [self.task('a-first','a',100),self.task('a-second','a',101),self.task('b-first','b',102)]
        active, peak = Counter(), Counter()
        observations = []
        lock = threading.Lock()
        first = set()
        barrier = threading.Barrier(2)
        def http(request, **kwargs):
            service = request.host.split('.')[0]
            query = json.loads(request.data)['query']
            with lock:
                active[service] += 1
                peak[service] = max(peak[service],active[service])
                peak['all'] = max(peak['all'],sum(active.values()))
                wait_for_peer = service not in first
                first.add(service)
            if wait_for_peer: barrier.wait(timeout=5)
            start = int(re.search(r'timestamp_gte:(\d+)',query).group(1))
            rows = [] if 'id_gt:' in query else [{'id':str(start),'timestamp':start}]
            def finish():
                with lock: active[service] -= 1
            return Response({'data':{'rows':rows,'count':{'totalCount':1}}},finish)
        adapter = SimpleNamespace(normalise_row=lambda task,row:dict(row),related_tasks=lambda *_:[])
        with self.store.lock(), patch.object(collector,'module_for',return_value=adapter), patch('urllib.request.urlopen',side_effect=http):
            pages,chunks = collector.run(self.store,tasks)
            self.assertEqual((pages,chunks),(6,3))
            self.assertEqual((peak['a'],peak['b'],peak['all']),(1,1,2))
            for task in tasks:
                cp = self.store.checkpoint(task)
                self.assertEqual(cp['status'],'complete')
                self.assertEqual(cp['rows'],1)
            with patch('urllib.request.urlopen',side_effect=AssertionError('Offline rebuild network call')):
                collector.verify(self.store,tasks)
        journal = [json.loads(line) for line in (self.root/'manifests/requests.jsonl').read_text().splitlines()]
        starts = [row['attempt_id'] for row in journal if row['event']=='started']
        self.assertEqual(sorted(starts),list(range(1,7)))

    def test_service_cooldown_does_not_block_another_service(self):
        tasks = [self.task('a-first','a',100),self.task('a-second','a',101),self.task('b','b',102)]
        starts, counts = [], Counter()
        deadline = [None]
        def runner(store, task, enqueue, budget):
            with store.state_lock:
                starts.append((task['id'],time.time()))
                counts[task['id']] += 1
                if task['id']=='a-first' and counts[task['id']]==1:
                    deadline[0] = time.time()+0.15
                    store.service_retry_at['a'] = deadline[0]
                    raise Deferred('429 fixture',deadline[0])
                cp={'status':'complete','rows':0,'pages':[]}
                store.save_checkpoint(task,cp)
                return cp,0
        with self.store.lock(), patch.object(collector,'run_graphql',side_effect=runner):
            collector.run(self.store,tasks,retry_deferred=True)
        self.assertEqual(counts,{'a-first':2,'a-second':1,'b':1})
        self.assertLess(next(stamp for name,stamp in starts if name=='b'),deadline[0])
        self.assertTrue(all(stamp>=deadline[0] for name,stamp in starts[1:] if name.startswith('a')))

    def test_discovery_waits_for_all_workers_to_finish(self):
        import gmx_local_expand
        self.store.config['automatic_account_expansion']=True
        tasks = [self.task('a','a',100),self.task('b','b',101)]
        active = Counter()
        lock = threading.Lock()
        barrier = threading.Barrier(2)
        expansion_calls=[]
        def expand(store,current):
            with lock:
                self.assertEqual(sum(active.values()),0)
                expansion_calls.append(True)
            return {'canonical_accounts':1,'account_tasks_newly_journalled':0,'shared_tasks_newly_journalled':0}
        def runner(store,task,enqueue,budget):
            with lock: active[task['service']]+=1
            barrier.wait(timeout=5)
            time.sleep(0.01)
            with lock: active[task['service']]-=1
            cp={'status':'complete','rows':1,'pages':[]}
            store.save_checkpoint(task,cp)
            return cp,0
        with self.store.lock(), patch.object(gmx_local_expand,'expand',side_effect=expand), patch.object(collector,'load_tasks',return_value=tasks), patch.object(collector,'run_graphql',side_effect=runner):
            collector.run(self.store,tasks)
        self.assertEqual(len(expansion_calls),2)

    def partial_checkpoint(self,store,task):
        body=b'retained page fixture'
        raw='raw/'+task['id']+'.raw'
        store.write_bytes(raw,body,immutable=True)
        cp={'status':'active','rows':1,'pages':[{'raw_ref':raw,'raw_sha256':digest(body)}]}
        store.save_checkpoint(task,cp)
        return cp

    def test_pages_committed_before_defer_are_counted_and_retained(self):
        tasks=[self.task('a','a',100),self.task('b','b',101)]
        def runner(store,task,enqueue,budget):
            if task['id']=='a':
                self.partial_checkpoint(store,task)
                raise Deferred('task-specific failure')
            cp={'status':'complete','rows':0,'pages':[]}
            store.save_checkpoint(task,cp)
            return cp,0
        with self.store.lock(), patch.object(collector,'run_graphql',side_effect=runner):
            self.assertEqual(collector.run(self.store,tasks),(1,1))
        self.assertEqual(self.store.checkpoint(tasks[0])['rows'],1)
        self.assertEqual(self.store.checkpoint(tasks[0])['status'],'deferred')

    def test_fatal_error_drains_worker_before_releasing_destination_lock(self):
        tasks=[self.task('a','a',100),self.task('b','b',101)]
        began=threading.Event()
        finished=threading.Event()
        def runner(store,task,enqueue,budget):
            if task['id']=='a':
                began.set()
                self.assertTrue(store.stop_requested.wait(5))
                # Destination ownership persists until the last worker commits.
                with self.assertRaisesRegex(RuntimeError,'holds the destination lock'):
                    with Store(self.root).lock(): pass
                self.partial_checkpoint(store,task)
                finished.set()
                raise CollectionStopped('fixture drained')
            self.assertTrue(began.wait(5))
            raise OSError('fatal fixture')
        with self.assertRaisesRegex(OSError,'fatal fixture'):
            with self.store.lock(), patch.object(collector,'run_graphql',side_effect=runner):
                collector.run(self.store,tasks)
        self.assertTrue(finished.is_set())
        self.assertEqual(self.store.checkpoint(tasks[0])['rows'],1)
        with Store(self.root).lock(): pass


if __name__=='__main__': unittest.main()
