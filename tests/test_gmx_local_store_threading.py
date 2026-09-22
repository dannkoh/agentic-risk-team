"""Real Store files with mocked HTTP: concurrency, capacity and cooperative stop."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_store as storage


class Response:
    def __init__(self, value=None, status=200, headers=None):
        self.body = storage.canonical(value if value is not None else
            {'jsonrpc': '2.0', 'id': 1, 'result': '0x123'}).encode()
        self.status, self.headers = status, headers or {}
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, maximum): return self.body[:maximum]


class StoreThreadingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        config = {'data_root': str(self.root), 'minimum_free_bytes': 0,
            'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 100_000_000,
            'initial_requests_per_second_per_service': 20}
        (self.root / 'config.json').write_text(json.dumps(config))
        self.store = storage.Store(self.root)
        self.payload = {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_blockNumber', 'params': []}

    def tearDown(self): self.temp.cleanup()

    def task(self, service):
        return {'id': service, 'protocol': 'chain', 'entity': 'blockNumbers',
            'dialect': 'rpc_logs', 'start': None, 'service': service,
            'url': 'https://' + service + '.invalid/rpc', 'max_response_bytes': 1024}

    def journal(self):
        return storage.read_journal(self.root / 'manifests/requests.jsonl', self.store)

    def assert_released(self):
        self.assertEqual(self.store._reservations, {})
        self.assertEqual(self.store._cache_locks, {})

    def test_independent_services_overlap_without_holding_state_lock(self):
        entered = {name: threading.Event() for name in ('alpha', 'beta')}
        release = threading.Event()
        observed_ids = []
        def http(request, **kwargs):
            service = request.host.split('.')[0]
            with self.store.state_lock:
                starts = [row for row in self.journal() if row['event'] == 'started']
                own = next(row for row in starts if row['service'] == service)
                observed_ids.append(own['attempt_id'])
                counters = storage.read_json(self.root / 'checkpoints/counters.json')
                self.assertGreaterEqual(counters['attempts'], own['attempt_id'])
            entered[service].set()
            self.assertTrue(release.wait(3))
            return Response()
        with patch.object(storage.urllib.request, 'urlopen', side_effect=http):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(self.store.request, self.task(name), self.payload)
                           for name in entered]
                try:
                    self.assertTrue(all(event.wait(2) for event in entered.values()))
                    self.assertTrue(self.store.state_lock.acquire(timeout=0.5))
                    try: self.store.save('work/during-network.json', {'ok': True})
                    finally: self.store.state_lock.release()
                finally: release.set()
                results = [future.result(timeout=3) for future in futures]
        self.assertEqual(sorted(observed_ids), [1, 2])
        self.assertEqual(self.store.stats['successful_requests'], 2)
        self.assertEqual(self.store.stats['transferred_bytes'], len(Response().body) * 2)
        self.assertEqual(len([row for row in self.journal() if row['event'] == 'finished']), 2)
        self.assertTrue(all((self.root / reference).exists() for _, reference in results))
        self.assert_released()

    def test_same_service_serializes_and_preserves_start_pacing(self):
        first_entered, release, second_entered = (threading.Event() for _ in range(3))
        starts = []
        def http(request, **kwargs):
            starts.append(time.monotonic())
            if len(starts) == 1:
                first_entered.set()
                self.assertTrue(release.wait(3))
            else: second_entered.set()
            return Response()
        with patch.object(storage.urllib.request, 'urlopen', side_effect=http):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(self.store.request, self.task('alpha'), self.payload)
                try:
                    self.assertTrue(first_entered.wait(2))
                    different = dict(self.payload, params=['different-request'])
                    second = pool.submit(self.store.request, self.task('alpha'), different)
                    self.assertFalse(second_entered.wait(0.01))
                finally: release.set()
                first.result(timeout=3)
                second.result(timeout=3)
        self.assertEqual(len(starts), 2)
        self.assertGreaterEqual(starts[1] - starts[0], 0.045)
        self.assert_released()

    def test_identical_physical_cache_is_written_once_across_service_aliases(self):
        entered, release = threading.Event(), threading.Event()
        task = self.task('alpha')
        alias = dict(task, service='alias')
        def http(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(3))
            return Response()
        with patch.object(storage.urllib.request, 'urlopen', side_effect=http) as transport:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(self.store.request, task, self.payload)
                try:
                    self.assertTrue(entered.wait(2))
                    second = pool.submit(self.store.request, alias, self.payload)
                finally: release.set()
                one, two = first.result(timeout=3), second.result(timeout=3)
        self.assertEqual(one, two)
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(self.store.stats['cache_hits'], 1)
        self.assert_released()

    def test_inflight_capacity_cannot_be_promised_to_another_worker(self):
        reserve = 1024 * 2 + 1024 * 1024
        self.store.allowance = self.store.logical_bytes + reserve + 64 * 1024
        entered, release = threading.Event(), threading.Event()
        def http(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(3))
            return Response()
        with patch.object(storage.urllib.request, 'urlopen', side_effect=http) as transport:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(self.store.request, self.task('alpha'), self.payload)
                try:
                    self.assertTrue(entered.wait(2))
                    second = pool.submit(self.store.request, self.task('beta'), self.payload)
                    with self.assertRaises(storage.DiskReserveError): second.result(timeout=2)
                    with self.assertRaises(storage.DiskReserveError):
                        self.store.write_bytes('work/overbooked.bin', b'x' * (70 * 1024))
                finally: release.set()
                _, reference = first.result(timeout=3)
        self.assertTrue((self.root / reference).exists())
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(self.store.stats['attempts'], 1)
        self.assert_released()
        with self.assertRaisesRegex(RuntimeError, 'fixture'):
            with self.store.reserve_capacity(1024): raise RuntimeError('fixture')
        self.assert_released()

    def test_stop_interrupts_pacing_and_retry_waits(self):
        for stage in ('pacing', 'retry'):
            with self.subTest(stage=stage):
                self.store.stop_requested.clear()
                waiting = threading.Event()
                original_wait = self.store.stop_requested.wait
                def observed_wait(delay):
                    waiting.set()
                    return original_wait(delay)
                if stage == 'pacing':
                    self.store.last_service_start['alpha'] = time.monotonic() + 60
                else: self.store.last_service_start.clear()
                with patch.object(self.store.stop_requested, 'wait', side_effect=observed_wait):
                    with patch.object(storage.urllib.request, 'urlopen', return_value=Response(status=503)) as transport:
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            future = pool.submit(self.store.request, self.task('alpha'), self.payload)
                            self.assertTrue(waiting.wait(2))
                            self.store.stop_requested.set()
                            with self.assertRaises(storage.CollectionStopped): future.result(timeout=1)
                self.assertEqual(transport.call_count, 0 if stage == 'pacing' else 1)
                self.assert_released()
        finished = [row for row in self.journal() if row['event'] == 'finished']
        self.assertEqual(len(finished), 1)
        self.assertEqual(finished[0]['status'], 503)
        self.assertTrue((self.root / finished[0]['raw_ref']).exists())

    def test_stop_during_http_finishes_raw_commit_and_stops_cached_reads(self):
        entered, release = threading.Event(), threading.Event()
        def http(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(3))
            return Response()
        with patch.object(storage.urllib.request, 'urlopen', side_effect=http) as transport:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(self.store.request, self.task('alpha'), self.payload)
                try:
                    self.assertTrue(entered.wait(2))
                    self.store.stop_requested.set()
                finally: release.set()
                parsed, reference = future.result(timeout=3)
            with self.assertRaises(storage.CollectionStopped):
                self.store.request(self.task('alpha'), self.payload)
        envelope = json.loads(gzip.decompress((self.root / reference).read_bytes()))
        self.assertTrue(envelope['success'])
        self.assertEqual(json.loads(envelope['body']), parsed)
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(len([row for row in self.journal() if row['event'] == 'finished']), 1)
        self.assert_released()

    def test_concurrent_atomic_writes_and_journals_have_exact_capacity_accounting(self):
        def write(index):
            with self.store.state_lock:
                self.store.save('work/shared.json', {'index': index, 'body': 'x' * index})
                self.store.append('manifests/parallel.jsonl', {'index': index})
        with ThreadPoolExecutor(max_workers=8) as pool: list(pool.map(write, range(80)))
        last = storage.read_json(self.root / 'work/shared.json')
        self.assertEqual(last['body'], 'x' * last['index'])
        rows = storage.read_journal(self.root / 'manifests/parallel.jsonl', self.store)
        self.assertEqual(sorted(row['index'] for row in rows), list(range(80)))
        self.assertEqual(list(self.root.rglob('*.tmp')), [])
        self.assertEqual(self.store.logical_bytes, storage.disk_usage(self.root)[0])

    def test_exhausted_network_errors_cool_down_service_but_graphql_timeouts_do_not(self):
        with patch.object(self.store, '_wait_or_stop', side_effect=lambda _: self.store._check_stop()):
            with patch.object(storage.urllib.request, 'urlopen', side_effect=socket.timeout('network fixture')) as transport:
                with self.assertRaises(storage.Deferred) as caught:
                    self.store.request(self.task('alpha'), self.payload)
                self.assertEqual(transport.call_count, 4)
                self.assertGreater(caught.exception.retry_at, time.time())
                with self.assertRaises(storage.Deferred):
                    self.store.request(self.task('alpha'), self.payload)
                self.assertEqual(transport.call_count, 4)
            with patch.object(storage.urllib.request, 'urlopen', return_value=Response()):
                self.store.request(self.task('beta'), self.payload)
            graph = dict(self.task('gamma'), dialect='squid')
            error = Response({'errors': [{'message': 'query timeout fixture'}]})
            with patch.object(storage.urllib.request, 'urlopen', return_value=error) as transport:
                with self.assertRaises(storage.Deferred):
                    self.store.request(graph, {'query': '{rows:items{id}}'})
                self.assertEqual(transport.call_count, 4)
        deadlines = storage.read_json(self.root / 'checkpoints/services.json')
        self.assertGreater(deadlines['alpha'], time.time())
        self.assertNotIn('gamma', deadlines)
        self.assertEqual(len(list((self.root / 'raw/errors').glob('*.gz'))), 8)
        self.assertEqual(self.store.stats['attempts'], 9)
        self.assert_released()


if __name__ == '__main__': unittest.main()
