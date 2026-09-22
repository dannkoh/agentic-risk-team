"""Offline bounded-range recovery for explicit eth_getLogs query timeouts."""
import gzip
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as collector
import gmx_local_store as storage


class Response:
    def __init__(self, value, status=200, headers=None):
        self.body = storage.canonical(value).encode()
        self.status, self.headers = status, headers or {}
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, maximum): return self.body[:maximum]


class LogTimeoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        config = {'data_root': str(self.root), 'minimum_free_bytes': 0,
            'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 100_000_000,
            'initial_requests_per_second_per_service': 1}
        (self.root / 'config.json').write_text(json.dumps(config))
        self.store = storage.Store(self.root)
        self.task = {'id': 'bounded-vault-fixture', 'protocol': 'v1', 'entity': 'vaultLogs',
            'table': 'v1_vault_events', 'dialect': 'rpc_logs', 'start': 1, 'end': 2,
            'service': 'rpc', 'url': 'https://example.invalid/rpc',
            'address': '0x489ee077994b6658eafa855c308275ead8097c4a',
            'initial_block_span': 1000, 'maximum_block_span': 1000, 'max_response_bytes': 1024}
        self.timeout = {'jsonrpc': '2.0', 'id': 1, 'error': {
            'code': -32000, 'message': 'log query timed out'}}
        self.wait_patch = patch.object(self.store, '_wait_or_stop', side_effect=lambda _: self.store._check_stop())
        self.wait_patch.start()

    def tearDown(self):
        self.wait_patch.stop()
        self.temp.cleanup()

    def test_explicit_log_query_timeout_halves_without_advancing_failed_range(self):
        self.store.save_checkpoint(self.task, {'status': 'active', 'rows': 0, 'pages': [],
            'cursor': '', 'from_block': 1000, 'next_block': 1000, 'to_block_exclusive': 1250, 'span': 1000})
        requested = []
        def http(request, **kwargs):
            query = json.loads(request.data)['params'][0]
            lo, hi = int(query['fromBlock'], 16), int(query['toBlock'], 16) + 1
            requested.append((lo, hi))
            if hi - lo > 125: return Response(self.timeout)
            return Response({'jsonrpc': '2.0', 'id': 1, 'result': []})
        with patch.object(storage.urllib.request, 'urlopen', side_effect=http):
            cp, used = collector.run_logs(self.store, self.task, lambda _: None)
        self.assertEqual(requested[:4], [(1000, 1250), (1000, 1250), (1000, 1250), (1000, 1125)])
        # Span halving 1000->500->250->125 can repeat a tail-clamped range;
        # every attempt is durable, and none advances the accepted cursor.
        self.assertEqual(cp['status'], 'complete')
        self.assertEqual(cp['next_block'], 1250)
        self.assertEqual([(page['from_block'], page['to_block_exclusive']) for page in cp['pages']],
                         [(1000, 1125), (1125, 1250)])
        self.assertEqual(used, 2)
        errors = list((self.root / 'raw/errors').glob('*.gz'))
        self.assertEqual(len(errors), 3)
        for error in errors:
            envelope = json.loads(gzip.decompress(error.read_bytes()))
            self.assertEqual(envelope['body'], storage.canonical(self.timeout))
            self.assertFalse(envelope['success'])
        self.assertEqual(self.store.service_retry_at, {})

    def test_one_block_timeout_remains_an_explicit_unadvanced_gap(self):
        self.store.save_checkpoint(self.task, {'status': 'active', 'rows': 0, 'pages': [],
            'cursor': '', 'from_block': 1000, 'next_block': 1000, 'to_block_exclusive': 1001, 'span': 2})
        with patch.object(storage.urllib.request, 'urlopen', return_value=Response(self.timeout)) as transport:
            with self.assertRaises(storage.Deferred) as caught:
                collector.run_logs(self.store, self.task, lambda _: None)
        self.assertTrue(caught.exception.splittable)
        self.assertEqual(transport.call_count, 2)
        cp = self.store.checkpoint(self.task)
        self.assertEqual((cp['span'], cp['next_block'], cp['rows']), (1, 1000, 0))
        self.assertNotEqual(cp['status'], 'complete')

    def test_transport_rate_limit_and_other_method_errors_do_not_split(self):
        cases = [
            ('socket', {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getLogs'}, socket.timeout('fixture'), 4),
            ('429', {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getLogs'},
                Response({'error': 'rate limited'}, 429, {'Retry-After': '60'}), 1),
            ('other_rpc', {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getBlockByNumber'}, Response(self.timeout), 4),
            ('graphql', {'query': '{rows:items{id}}'}, Response({'errors': [{'message': 'query timeout'}]}), 4),
            ('global_rpc', {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getLogs'},
                Response({'jsonrpc': '2.0', 'id': 1, 'error': {'code': -32000, 'message': 'request timed out'}}), 4),
        ]
        for name, payload, response, attempts in cases:
            with self.subTest(name=name):
                task = dict(self.task, service=name, url='https://' + name + '.invalid/rpc',
                            dialect='squid' if name == 'graphql' else 'rpc_logs')
                behavior = {'side_effect': response} if isinstance(response, Exception) else {'return_value': response}
                with patch.object(storage.urllib.request, 'urlopen', **behavior) as transport:
                    with self.assertRaises(storage.Deferred) as caught:
                        self.store.request(task, payload)
                    self.assertFalse(caught.exception.splittable)
                    self.assertEqual(transport.call_count, attempts)


if __name__ == '__main__': unittest.main()
