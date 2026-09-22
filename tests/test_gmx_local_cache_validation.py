"""Offline regressions for invalid success-cache bodies and request recovery.

HTTP is mocked; raw files, rejection journals and restart reconciliation use the
real Store implementation. Fixtures do not need a historical dataset or endpoint.
"""
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_store as storage


class FakeResponse:
    status = 200
    headers = {}

    def __init__(self, value):
        self.body = storage.canonical(value).encode()

    def read(self, maximum):
        return self.body[:maximum]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class CacheValidationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        config = {'data_root': str(self.root), 'minimum_free_bytes': 0,
                  'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 1_000_000_000,
                  'initial_requests_per_second_per_service': 1}
        (self.root / 'config.json').write_text(json.dumps(config))
        self.task = {'protocol': 'chain', 'entity': 'blockHeaders',
                     'dialect': 'rpc_headers', 'start': None,
                     'url': 'https://example.invalid/rpc', 'service': 'mock-rpc',
                     'max_response_bytes': 1024}
        self.payload = [{'jsonrpc': '2.0', 'id': 1,
                         'method': 'eth_getBlockByNumber', 'params': ['0x1', False]}]
        self.good = [{'jsonrpc': '2.0', 'id': 1, 'result': {
            'number': '0x1', 'hash': '0x' + '1' * 64, 'timestamp': '0x2',
            'parentHash': '0x' + '0' * 64, 'transactions': []}}]
        self.bad = [{'jsonrpc': '2.0', 'id': 1, 'error': {
            'code': -32000, 'message': 'temporary RPC failure'}}]
        self.sleep_patch = patch.object(storage.Store, '_wait_or_stop', lambda store, delay: store._check_stop())
        self.sleep_patch.start()

    def tearDown(self):
        self.sleep_patch.stop()
        self.temporary.cleanup()

    def test_known_response_shapes_reject_unusable_bodies_without_narrowing_get(self):
        validate = storage.response_validation_error
        for body in (self.bad, [{'id': 1, 'result': None}],
                     [{'id': 2, 'result': self.good[0]['result']}], []):
            with self.subTest(body=body):
                self.assertIsNotNone(validate(self.task, self.payload, body))
        self.assertIsNone(validate(self.task, self.payload, self.good))
        self.assertIsNone(validate({'dialect': 'rpc_logs'},
            {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_blockNumber'},
            {'id': 1, 'result': '0x123'}))
        self.assertIsNone(validate({'dialect': 'http_charts'}, None, [1, 2, 3]))

        graph = {'dialect': 'squid', 'count_field': 'itemsConnection'}
        query = {'query': '{rows:items{id}}'}
        for body in ({'data': {}}, {'data': {'rows': None}},
                     {'data': {'rows': [], 'count': {'totalCount': True}}},
                     {'data': {'rows': [{'id': None}], 'count': {'totalCount': 1}}}):
            with self.subTest(body=body):
                self.assertIsNotNone(validate(graph, query, body))
        self.assertIsNone(validate(graph, query,
            {'data': {'rows': [], 'count': {'totalCount': 0}}}))
        connection_query = {'query': '{page:itemsConnection{}}'}
        self.assertIsNotNone(validate(graph, connection_query,
            {'data': {'page': {}, 'count': {'totalCount': 0}}}))
        self.assertIsNone(validate(graph, connection_query, {'data': {
            'page': {'edges': [], 'pageInfo': {'hasNextPage': False, 'endCursor': None},
                     'totalCount': 0}, 'count': {'totalCount': 0}}}))

    def test_fresh_rpc_batch_error_is_retained_then_retried(self):
        store = storage.Store(self.root)
        with patch.object(storage.urllib.request, 'urlopen',
                          side_effect=[FakeResponse(self.bad), FakeResponse(self.good)]) as transport:
            with store.lock():
                parsed, reference = store.request(self.task, self.payload)
        self.assertEqual(parsed, self.good)
        self.assertEqual(transport.call_count, 2)
        errors = list((self.root / 'raw/errors').glob('*.gz'))
        self.assertEqual(len(errors), 1)
        error = json.loads(gzip.decompress(errors[0].read_bytes()))
        self.assertFalse(error['success'])
        self.assertEqual(json.loads(error['body']), self.bad)
        accepted = json.loads(gzip.decompress((self.root / reference).read_bytes()))
        self.assertTrue(accepted['success'])
        self.assertEqual(store.stats['failed_attempts'], 1)
        self.assertEqual(store.stats['successful_requests'], 1)

    def test_bounded_capability_check_keeps_error_but_does_not_retry(self):
        store = storage.Store(self.root)
        store.config['maximum_request_attempts'] = 1
        with patch.object(storage.urllib.request, 'urlopen', return_value=FakeResponse(self.bad)) as transport:
            with store.lock(), self.assertRaises(storage.Deferred):
                store.request(self.task, self.payload)
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(len(list((self.root / 'raw/errors').glob('*.gz'))), 1)

    def test_known_query_timeout_can_defer_task_without_cooling_whole_service(self):
        store = storage.Store(self.root)
        family = self.task['service'] + ':' + self.task['entity']
        store.config.update(maximum_request_attempts_by_query_family={family:1},
                            task_scoped_transport_timeout_families=[family])
        with patch.object(storage.urllib.request, 'urlopen', side_effect=TimeoutError('The read operation timed out')) as transport:
            with store.lock(), self.assertRaises(storage.Deferred) as raised:
                store.request(self.task, self.payload)
        self.assertIsNotNone(raised.exception.retry_at)
        self.assertEqual(transport.call_count, 1)
        self.assertNotIn(self.task['service'], store.service_retry_at)
        # Explicit provider throttling still cools every request on the service.
        response = FakeResponse({}); response.status = 429; response.headers = {'Retry-After':'10'}
        with patch.object(storage.urllib.request, 'urlopen', return_value=response):
            with store.lock(), self.assertRaises(storage.Deferred):
                store.request(self.task, self.payload)
        self.assertIn(self.task['service'], store.service_retry_at)

    def test_legacy_poison_is_preserved_and_restart_reuses_replacement(self):
        store = storage.Store(self.root)
        fingerprint = storage.digest(storage.canonical({
            'url': self.task['url'], 'method': 'POST', 'payload': self.payload}).encode())
        old_reference = store.raw_folder(self.task) + '/' + fingerprint + '.jsonl.gz'
        original = storage.canonical(self.bad).encode()
        bad_raw = gzip.compress(storage.canonical({
            'request_fingerprint': fingerprint, 'body': original.decode(),
            'body_sha256': storage.digest(original), 'success': True}).encode(), mtime=0)
        store.write_bytes(old_reference, bad_raw, immutable=True)
        with patch.object(storage.urllib.request, 'urlopen',
                          return_value=FakeResponse(self.good)) as transport:
            with store.lock():
                parsed, replacement = store.request(self.task, self.payload)
        self.assertEqual(parsed, self.good)
        self.assertEqual(transport.call_count, 1)
        self.assertNotEqual(old_reference, replacement)
        self.assertEqual((self.root / old_reference).read_bytes(), bad_raw)
        rejected = storage.read_journal(self.root / 'manifests/rejected-cache.jsonl')
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]['raw_sha256'], storage.digest(bad_raw))
        self.assertEqual(rejected[0]['replacement_raw_ref'], replacement)

        recovered = storage.Store(self.root, offline=True)
        with patch.object(storage.urllib.request, 'urlopen',
                          side_effect=AssertionError('Network forbidden after restart')):
            with recovered.lock():
                again, reference = recovered.request(self.task, self.payload)
        self.assertEqual(reference, replacement)
        self.assertEqual(again, self.good)
        self.assertEqual((self.root / old_reference).read_bytes(), bad_raw)
        self.assertEqual(len(storage.read_journal(
            self.root / 'manifests/rejected-cache.jsonl')), 1)

    def test_raw_commit_before_finished_journal_recovers_exact_counters(self):
        store = storage.Store(self.root)
        append = store.append

        def interrupted(relative, value):
            if relative == 'manifests/requests.jsonl' and value.get('event') == 'finished':
                raise RuntimeError('simulated interruption before finished journal')
            return append(relative, value)

        with patch.object(storage.urllib.request, 'urlopen', return_value=FakeResponse(self.good)):
            with store.lock(), patch.object(store, 'append', side_effect=interrupted):
                with self.assertRaisesRegex(RuntimeError, 'simulated interruption'):
                    store.request(self.task, self.payload)
        recovered = storage.Store(self.root, offline=True)
        with patch.object(storage.urllib.request, 'urlopen',
                          side_effect=AssertionError('Network forbidden during recovery')):
            with recovered.lock():
                parsed, _ = recovered.request(self.task, self.payload)
        self.assertEqual(parsed, self.good)
        finished = [row for row in storage.read_journal(self.root / 'manifests/requests.jsonl')
                    if row.get('event') == 'finished']
        self.assertEqual(len(finished), 1)
        self.assertTrue(finished[0]['recovered_after_interruption'])
        self.assertEqual(recovered.stats['attempts'], 1)
        self.assertEqual(recovered.stats['successful_requests'], 1)
        self.assertEqual(recovered.stats['failed_attempts'], 0)
        self.assertEqual(recovered.stats['transferred_bytes'], len(storage.canonical(self.good).encode()))
        self.assertEqual(recovered.stats['interrupted_attempts_without_durable_response'], 0)


if __name__ == '__main__':
    unittest.main()
