"""Offline failure-mode tests of the real transport/cache/checkpoint pipeline.

Only HTTP is replaced by deterministic stdlib mocks. Raw gzip, atomic files,
Parquet conversion and checkpoint replay run through the implemented pipeline.
"""
from copy import deepcopy
import gzip
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as collector
import gmx_local_store as storage
import gmx_local_v2 as v2


class FakeResponse:
    def __init__(self, payload, status=200, headers=None):
        self.body = payload if isinstance(payload, bytes) else json.dumps(payload, separators=(',', ':')).encode()
        self.status = status
        self.headers = headers or {}
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def read(self, size=-1):
        return self.body[:size] if size >= 0 else self.body


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.task = {'id': 'test-v2-day', 'protocol': 'v2', 'entity': 'positionChanges',
            'table': 'position_events', 'service': 'gmx-squid', 'url': 'https://example.invalid/graphql',
            'dialect': 'squid', 'root_field': 'positionChanges', 'count_field': 'positionChangesConnection',
            'fields': ['id', 'timestamp', 'account', 'sizeInUsd', 'fundingFeeAmount'],
            'where': {'timestamp_gte': 100, 'timestamp_lt': 200}, 'time_field': 'timestamp',
            'start': 100, 'end': 200, 'order_by': 'id_ASC', 'page_size': 2, 'scope': 'test',
            'scalar_types': {'sizeInUsd': 'BigInt', 'fundingFeeAmount': 'BigInt'}}
        self.rows = [{'id': 'a', 'timestamp': 100, 'account': '0xAb',
                      'sizeInUsd': str(2 ** 256 - 1), 'fundingFeeAmount': None},
                     {'id': 'b', 'timestamp': 101, 'account': '0xAb',
                      'sizeInUsd': '-170141183460469231731687303715884105728', 'fundingFeeAmount': '0'},
                     {'id': 'c', 'timestamp': 199, 'account': '0xAb',
                      'sizeInUsd': '999', 'fundingFeeAmount': '123456789012345678901234567890'}]
        self.adapter = types.SimpleNamespace(normalise_row=v2.normalise_row, related_tasks=lambda *_: [])
        self.adapter_patch = patch.object(collector, 'module_for', return_value=self.adapter)
        self.adapter_patch.start()
        self.sleep_patch = patch.object(storage.Store, '_wait_or_stop', lambda store, delay: store._check_stop())
        self.sleep_patch.start()

    def tearDown(self):
        self.sleep_patch.stop()
        self.adapter_patch.stop()
        self.tmp.cleanup()

    def store(self, name, offline=False):
        root = self.base / name
        root.mkdir(exist_ok=True)
        config = {'data_root': str(root), 'minimum_free_bytes': 0, 'reserve_disk_fraction': 0,
                  'maximum_dataset_bytes': 1_000_000_000, 'initial_requests_per_second_per_service': 1}
        (root / 'config.json').write_text(json.dumps(config))
        return storage.Store(root, offline=offline)

    def http(self, request, **kwargs):
        query = json.loads(request.data)['query']
        cursor = re.search(r'id_gt:"([^"]+)"', query)
        cursor = cursor.group(1) if cursor else ''
        size = int(re.search(r'limit:(\d+)', query).group(1))
        rows = [row for row in self.rows if row['id'] > cursor][:size]
        return FakeResponse({'data': {'rows': rows, 'count': {'totalCount': len(self.rows)}}})

    def table_rows(self, store, cp):
        import pyarrow.parquet as pq
        rows = []
        for page in cp['pages']:
            if page['parquet_ref']:
                rows.extend(pq.ParquetFile(store.root / page['parquet_ref']).read().to_pylist())
        return rows

    def test_crash_after_raw_before_checkpoint_resumes_first_page_offline(self):
        live = self.store('single-crash')
        with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http) as http:
            with patch.object(collector, 'commit_page', side_effect=KeyboardInterrupt('simulated process interruption')):
                with self.assertRaises(KeyboardInterrupt):
                    collector.run_graphql(live, self.task, lambda _: None, page_budget=1)
            self.assertEqual(http.call_count, 1)
        self.assertEqual(len(list(live.root.glob('raw/**/*.gz'))), 1)
        self.assertFalse((live.root / live.checkpoint_path(self.task)).exists())
        resumed = self.store('single-crash', offline=True)
        with patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('offline network call')):
            cp, pages = collector.run_graphql(resumed, self.task, lambda _: None, page_budget=1)
        self.assertEqual(pages, 1)
        self.assertEqual(cp['rows'], 2)
        self.assertEqual(cp['cursor'], 'b')
        self.assertEqual(resumed.stats['attempts'], 1)
        self.assertEqual(self.table_rows(resumed, cp)[0]['sizeInUsd'], str(2 ** 256 - 1))

    def test_offline_interrupted_rebuild_matches_uninterrupted_exact_rows(self):
        baseline = self.store('baseline')
        with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http) as http:
            complete, pages = collector.run_graphql(baseline, self.task, lambda _: None)
        self.assertEqual(http.call_count, 3)
        self.assertEqual(pages, 3)
        self.assertTrue(complete['terminal_empty_page'])
        resumed = self.store('rebuild')
        # Seed the complete retained raw cache, just as an offline rebuild would.
        for raw in baseline.root.glob('raw/**/*.gz'):
            target = resumed.root / raw.relative_to(baseline.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw.read_bytes())
        resumed = self.store('rebuild', offline=True)
        with patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('offline network call')):
            # At this point raw and Parquet exist; no cursor checkpoint is durable.
            with patch.object(resumed, 'save_checkpoint', side_effect=KeyboardInterrupt('before cursor commit')):
                with self.assertRaises(KeyboardInterrupt):
                    collector.run_graphql(resumed, self.task, lambda _: None)
            resumed = self.store('rebuild', offline=True)
            recovered, used = collector.run_graphql(resumed, self.task, lambda _: None)
        self.assertEqual(used, 3)
        self.assertEqual(recovered['rows'], complete['rows'])
        self.assertEqual(self.table_rows(resumed, recovered), self.table_rows(baseline, complete))
        self.assertEqual(len(list(resumed.root.glob('tables/**/*.parquet'))), 2)
        self.assertEqual(len(recovered['pages']), 3)
        self.assertEqual(len({row['source_id'] for row in self.table_rows(resumed, recovered)}), 3)
        self.assertEqual(resumed.stats['attempts'], 0)
        with patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('offline network call')):
            collector.verify(resumed, [self.task])

    def test_graphql_partial_data_plus_errors_is_preserved_not_committed(self):
        store = self.store('errors')
        payload = {'data': {'rows': self.rows[:1]}, 'errors': [{'message': 'invalid historical field'}]}
        with patch.object(storage.urllib.request, 'urlopen', return_value=FakeResponse(payload)) as http:
            with self.assertRaises(storage.Deferred):
                collector.run_graphql(store, self.task, lambda _: None)
        self.assertEqual(http.call_count, 1)
        self.assertEqual(store.stats['successful_requests'], 0)
        self.assertEqual(store.stats['failed_attempts'], 1)
        self.assertEqual(store.checkpoint(self.task)['rows'], 0)
        errors = list(store.root.glob('raw/errors/*.gz'))
        self.assertEqual(len(errors), 1)
        envelope = json.loads(gzip.decompress(errors[0].read_bytes()))
        self.assertEqual(json.loads(envelope['body']), payload)
        self.assertFalse(envelope['success'])

    def test_fixed_bounds_duplicate_ids_and_bigints_survive_parquet(self):
        with self.assertRaises(ValueError):
            storage.validate_page(self.task, [dict(self.rows[0], timestamp=200)], '')
        with self.assertRaises(ValueError):
            storage.validate_page(self.task, [self.rows[0], self.rows[0]], '')
        with self.assertRaises(ValueError):
            storage.validate_page(self.task, [self.rows[0]], 'a')
        import pyarrow.parquet as pq
        converted = [v2.normalise_row(self.task, row) for row in self.rows]
        rebuilt = pq.read_table(io.BytesIO(storage.parquet_bytes(converted))).to_pylist()
        self.assertEqual([r['sizeInUsd'] for r in rebuilt], [r['sizeInUsd'] for r in self.rows])
        self.assertEqual([r['fundingFeeAmount'] for r in rebuilt], [None, '0', self.rows[-1]['fundingFeeAmount']])

    def test_missing_promised_count_does_not_mark_complete(self):
        store = self.store('missing-count')
        with patch.object(storage.urllib.request, 'urlopen', return_value=FakeResponse({'data': {'rows': []}})):
            with self.assertRaises((ValueError, storage.Deferred)):
                collector.run_graphql(store, self.task, lambda _: None)
        self.assertNotEqual(store.checkpoint(self.task)['status'], 'complete')

    def test_corrupt_committed_raw_fails_resume(self):
        store = self.store('corrupt-raw')
        with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http):
            cp, _ = collector.run_graphql(store, self.task, lambda _: None, page_budget=1)
        raw = store.root / cp['pages'][-1]['raw_ref']
        raw.write_bytes(raw.read_bytes() + b'corruption')
        with self.assertRaises(ValueError):
            store.checkpoint(self.task)

    def test_same_row_count_parquet_corruption_fails_offline_verification(self):
        store = self.store('corrupt-table')
        with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http):
            cp, _ = collector.run_graphql(store, self.task, lambda _: None)
        import pyarrow.parquet as pq
        path = store.root / cp['pages'][0]['parquet_ref']
        rows = pq.ParquetFile(path).read().to_pylist()
        rows[0]['sizeInUsd'] = '1'
        path.write_bytes(storage.parquet_bytes(rows))
        with self.assertRaises((AssertionError, ValueError)):
            collector.verify(store, [self.task])

    def test_identical_related_task_payload_is_loaded_once(self):
        store = self.store('queue')
        store.save('checkpoints/inventory.json', [self.task])
        store.append('manifests/related-tasks.jsonl', self.task)
        self.assertEqual(collector.load_tasks(store), [self.task])
        changed = deepcopy(self.task)
        changed['where']['timestamp_lt'] = 300
        store.append('manifests/related-tasks.jsonl', changed)
        with self.assertRaises(ValueError):
            collector.load_tasks(store)


class IntegratedTerminationTests(unittest.TestCase):
    setUp = StoreTests.setUp
    tearDown = StoreTests.tearDown
    store = StoreTests.store
    http = StoreTests.http

    def test_explicit_connection_recovers_committed_tail_without_duplicate_rows(self):
        store = self.store('connection-recovery')
        store.config['use_squid_connections'] = True
        self.rows = self.rows[:2]
        with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http):
            cp, used = collector.run_graphql(store, self.task, lambda _: None, page_budget=1)
        self.assertEqual(cp['rows'], 2)
        self.task['time_field'] = None
        # Real keyset task metadata is immutable. This test switches adapter while
        # retaining the same task fingerprint that a real old-list task carries.
        cp['task_fingerprint'] = storage.digest(storage.canonical(self.task).encode())
        store.save_checkpoint(self.task, cp)
        self.adapter.connection_payload = lambda task, cursor, size: {'query': '{page:connection}', 'cursor':cursor}
        self.adapter.connection_page = v2.connection_page
        response = {'data': {'page': {'edges':[{'node':row,'cursor':str(i+1)} for i,row in enumerate(self.rows)],
            'pageInfo': {'hasNextPage':False,'endCursor':'2'}, 'totalCount':2}, 'count':{'totalCount':2}}}
        with patch.object(storage.urllib.request, 'urlopen', return_value=FakeResponse(response)) as http:
            completed, used = collector.run_graphql(store,self.task,lambda _:None)
        self.assertEqual(http.call_count,1)
        self.assertEqual(used,0)
        self.assertEqual(completed['rows'],2)
        self.assertTrue(completed['terminal_connection'])
        self.assertEqual(len(completed['pages']),1)
        # Task time metadata changed for the test only, so restore it for exact
        # offline normalization; witness verification still exercises connection.
        self.task['time_field']='timestamp'
        collector.verify(store,[self.task])

    def test_chart_actual_month_partition_and_interruption_rebuild(self):
        import gmx_local_charts as charts
        store = self.store('charts')
        task = {'id':'chart-test','protocol':'shared','dialect':'http_charts', 'table':'candles',
            'entity':'candles','service':'charts','url':'https://example.invalid/chart',
            'time_field':'bar_start_timestamp','start':1609459200,'end':1614556800,
            'study_start':1609459200,'study_end':1614556800,'source_family':'gmx_http_ohlc',
            'asset':'BTC','period':'1d','period_seconds':86400,'native_timestamp_unit':'milliseconds',
            'price_interpretation':'test','limit':10000,'limitations':[]}
        response = [{'timestamp':stamp*1000,'open':'100','high':'99','low':'90','close':'98'}
                    for stamp in (1612051200,1612137600,1614556800)]
        with patch.object(collector,'module_for',return_value=charts):
            with patch.object(storage.urllib.request,'urlopen',return_value=FakeResponse(response)):
                cp,used=collector.run_charts(store,task,lambda _:None)
            self.assertEqual(used,1)
            self.assertEqual(len(cp['pages'][0]['parquet_parts']),3)
            self.assertEqual(cp['coverage']['cutoff_excluded_rows'],1)
            self.assertEqual(cp['coverage']['flagged_open_rows_retained'],3)
            self.assertFalse(cp['coverage']['requested_candle_interval_covered'])
            cp['status']='active'
            store.save_checkpoint(task,cp)
            with patch.object(storage.urllib.request,'urlopen',side_effect=AssertionError('network')):
                cp,used=collector.run_charts(store,task,lambda _:None)
                self.assertEqual(used,0)
                self.assertEqual(cp['rows'],3)
                collector.verify(store,[task])

    def test_rpc_verifier_rejects_gap_between_committed_ranges(self):
        store=self.store('rpc-gap')
        task={'id':'rpc-gap-task','protocol':'v1','entity':'vaultLogs','table':'v1_vault_events',
              'service':'rpc','url':'https://example.invalid/rpc','dialect':'rpc_logs',
              'address':'0x489ee077994b6658eafa855c308275ead8097c4a',
              'start':100,'end':200,'time_field':'timestamp'}
        cp=store.checkpoint(task)
        cp.update(from_block=0,to_block_exclusive=4,next_block=4)
        adapter=types.SimpleNamespace(validate_logs=lambda *_:None,normalize_log=lambda task,row:row)
        with patch.object(collector,'module_for',return_value=adapter):
            with patch.object(storage.urllib.request,'urlopen',return_value=FakeResponse({'jsonrpc':'2.0','id':1,'result':[]})):
                for lo,hi in [(0,1),(2,4)]:
                    _,ref=store.request(task,{'jsonrpc':'2.0','id':1,'method':'eth_getLogs','params':[{'address':task['address'],'fromBlock':hex(lo),'toBlock':hex(hi-1)}]},method='POST')
                    collector.commit_page(store,task,cp,[],ref,str(hi),{'from_block':lo,'to_block_exclusive':hi})
            cp['status']='complete'
            store.save_checkpoint(task,cp)
            with self.assertRaisesRegex(AssertionError,'Gap or overlap'):
                collector.verify(store,[task])


if __name__ == '__main__':
    unittest.main()
