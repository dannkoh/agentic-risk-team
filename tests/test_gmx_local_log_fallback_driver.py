"""Real Store/driver fallback commits, splitting and offline reconstruction.

HTTP is mocked and sockets are prohibited. Every write is in a temporary root.
"""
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
import gmx_local as collector
import gmx_local_log_fallback as fallback
import gmx_local_rules as rules
from gmx_local_store import Store, Deferred, canonical, digest
from test_gmx_local_log_fallback import LOG, NUMBER, STAMP, TRIGGER, URL


class Response:
    def __init__(self, result=None, *, error=None, status=200, headers=None):
        self.status = status
        self.headers = headers or {}
        self.body = canonical({'jsonrpc': '2.0', 'id': 1,
                               **({'error': error} if error is not None else {'result': result})}).encode()

    def __enter__(self): return self
    def __exit__(self, *_): pass
    def read(self, size=-1): return self.body if size < 0 else self.body[:size]


class LogFallbackDriverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = {'data_root': str(self.root), 'minimum_free_bytes': 0, 'reserve_disk_fraction': 0,
                  'maximum_dataset_bytes': 1024**3, 'initial_requests_per_second_per_service': 1000,
                  'maximum_request_attempts': 1, 'exact_block_log_fallback_url': URL}
        (self.root / 'config.json').write_text(json.dumps(config))
        self.store = Store(self.root)
        self.task = {'id': 'driver-config-one-block', 'protocol': 'v2', 'source_module': 'gmx_local_rules',
                     'entity': 'configWrites', 'table': 'risk_parameters', 'dialect': 'rpc_logs',
                     'service': 'arbitrum-public-rpc', 'url': rules.RPC_URL, 'address': rules.EMITTER,
                     'topics': [None, list(rules.EVENT_TOPICS.values())], 'start': STAMP-1, 'end': STAMP+1,
                     'from_block': NUMBER, 'to_block_exclusive': NUMBER+1,
                     'initial_block_span': 1, 'maximum_block_span': 4, 'scope': 'bounded_driver_fixture',
                     'time_field': None}
        self.header = {'number': hex(NUMBER), 'hash': LOG['blockHash'], 'timestamp': hex(STAMP),
                       'parentHash': '0x' + '11' * 32, 'transactions': [LOG['transactionHash']]}
        self.calls, self.children = [], []
        self.fallback_error = None
        self.primary_status = 200
        self.primary_headers = {}
        sockets = patch.object(socket.socket, 'connect', side_effect=AssertionError('Real network forbidden'))
        sockets.start(); self.addCleanup(sockets.stop)

    def http(self, request, **kwargs):
        payload = json.loads(request.data)
        self.calls.append((request.full_url, payload))
        self.assertEqual(request.get_method(), 'POST')
        if request.full_url == rules.RPC_URL and payload['method'] == 'eth_getLogs':
            return Response(error=json.loads(TRIGGER), status=self.primary_status, headers=self.primary_headers)
        if request.full_url == rules.RPC_URL and payload['method'] == 'eth_getBlockByNumber':
            self.assertEqual(payload['params'], [hex(NUMBER), False])
            return Response(self.header)
        if request.full_url == URL and payload['method'] == 'eth_getLogs':
            self.assertEqual(payload['params'], [{'address': self.task['address'], 'topics': self.task['topics'],
                                                 'blockHash': LOG['blockHash']}])
            return Response([deepcopy(LOG)], error=self.fallback_error)
        raise AssertionError('Unexpected source request: ' + canonical(payload))

    def enqueue(self, child):
        # Header dependency is durable before the parent block cursor advances.
        cp = self.store.checkpoint(self.task)
        self.assertEqual(cp['next_block'], NUMBER)
        self.assertEqual(cp['pages'], [])
        self.store.append('manifests/related-tasks.jsonl', child)
        self.children.append(child)

    def envelope(self, ref):
        return json.loads(gzip.decompress((self.root / ref).read_bytes()))

    def assert_one_contiguous_page(self, cp, *, complete=True):
        self.assertEqual(cp['next_block'], NUMBER+1)
        self.assertEqual(cp['cursor'], str(NUMBER+1))
        self.assertEqual(cp['rows'], 1)
        self.assertEqual(len(cp['pages']), 1)
        self.assertEqual(cp['status'], 'complete' if complete else 'active')
        page = cp['pages'][0]
        self.assertEqual((page['from_block'], page['to_block_exclusive']), (NUMBER, NUMBER+1))
        self.assertEqual((page['cursor_before'], page['cursor_after']), ('', str(NUMBER+1)))
        self.assertEqual(page['log_query_strategy'], fallback.STRATEGY)
        self.assertEqual(page['fallback_block_hash'], LOG['blockHash'])
        self.assertEqual(page['fallback_url'], URL)
        self.assertEqual(page['fallback_trigger'], TRIGGER)
        header = (self.root / page['fallback_header_ref']).read_bytes()
        self.assertEqual(page['fallback_header_sha256'], digest(header))
        self.assertEqual(self.envelope(page['fallback_header_ref'])['url'], self.task['url'])
        actual = self.envelope(page['raw_ref'])
        self.assertEqual(actual['url'], URL)
        self.assertEqual(actual['service'], self.task['service'])
        self.assertEqual(actual['request']['params'][0]['topics'], self.task['topics'])
        self.assertNotIn('fromBlock', actual['request']['params'][0])
        self.assertEqual(len(self.children), 1)
        self.assertEqual(self.children[0]['blocks'], [{'number': NUMBER, 'hash': LOG['blockHash']}])
        self.assertEqual(self.children[0]['url'], self.task['url'])
        self.assertEqual(cp['task_fingerprint'], digest(canonical(self.task).encode()))
        self.assertFalse(cp.get('chain_completeness_verified', False))
        self.assertNotIn('complete_historical_rule_inventory', cp)

    def test_single_block_timeout_commits_one_page_and_rebuilds_offline_after_restart(self):
        original = deepcopy(self.task)
        with self.store.lock(), patch('urllib.request.urlopen', side_effect=self.http):
            cp, used = collector.run_logs(self.store, self.task, self.enqueue)
        self.assertEqual(used, 1)
        self.assertEqual(self.task, original)
        self.assert_one_contiguous_page(cp)
        self.assertEqual([(url, payload['method']) for url, payload in self.calls],
                         [(rules.RPC_URL, 'eth_getLogs'), (rules.RPC_URL, 'eth_getBlockByNumber'), (URL, 'eth_getLogs')])
        self.assertEqual(len(list((self.root / 'raw/errors').glob('*.gz'))), 1)
        saved = {p: p.read_bytes() for directory in ('raw', 'tables') for p in (self.root / directory).rglob('*') if p.is_file()}
        restart = Store(self.root, offline=True)
        restart.config.pop('exact_block_log_fallback_url')  # Evidence, not current config, governs replay.
        with restart.lock(), patch.object(restart, 'request', side_effect=AssertionError('Offline verifier requested data')):
            verified = collector.verify(restart, [self.task])
            resumed, used = collector.run_logs(restart, self.task, lambda child: self.fail('Completed task re-enqueued header'))
        self.assertEqual((verified['pages'], verified['rows'], verified['network_requests']), (1, 1, 0))
        self.assertEqual((used, len(resumed['pages'])), (0, 1))
        self.assertEqual({p: p.read_bytes() for p in saved}, saved)

    def test_fallback_deferred_preserves_cursor_then_resume_reuses_header_and_commits_once(self):
        self.fallback_error = {'code': -32000, 'message': 'temporary upstream failure'}
        with self.store.lock(), patch('urllib.request.urlopen', side_effect=self.http):
            with self.assertRaisesRegex(Deferred, 'temporary upstream failure'):
                collector.run_logs(self.store, self.task, self.enqueue)
            cp = self.store.checkpoint(self.task)
            self.assertEqual((cp['next_block'], cp['cursor'], cp['rows'], cp['pages']), (NUMBER, '', 0, []))
            self.assertNotEqual(cp['status'], 'complete')
            self.assertEqual(self.children, [])
            self.assertFalse(list((self.root / 'tables').rglob('*.parquet')))
            self.fallback_error = None
            cp, used = collector.run_logs(self.store, self.task, self.enqueue)
        self.assertEqual(used, 1)
        self.assert_one_contiguous_page(cp)
        self.assertEqual(sum(payload['method'] == 'eth_getBlockByNumber' for _, payload in self.calls), 1)
        self.assertEqual(self.store.stats['cache_hits'], 1)
        self.assertEqual(len(self.calls), 5)

    def test_multi_block_ranges_halve_before_any_exact_block_recovery(self):
        self.task.update(to_block_exclusive=NUMBER+4, initial_block_span=4)
        with self.store.lock(), patch('urllib.request.urlopen', side_effect=self.http), \
                patch.object(fallback, 'recover', wraps=fallback.recover) as recover:
            cp, used = collector.run_logs(self.store, self.task, self.enqueue, page_budget=1)
        self.assertEqual(used, 1)
        self.assert_one_contiguous_page(cp, complete=False)
        numeric = [payload['params'][0] for url, payload in self.calls
                   if url == rules.RPC_URL and payload['method'] == 'eth_getLogs']
        self.assertEqual([(int(q['fromBlock'], 16), int(q['toBlock'], 16)) for q in numeric],
                         [(NUMBER, NUMBER+3), (NUMBER, NUMBER+1), (NUMBER, NUMBER)])
        self.assertEqual([payload['method'] for _, payload in self.calls],
                         ['eth_getLogs', 'eth_getLogs', 'eth_getLogs', 'eth_getBlockByNumber', 'eth_getLogs'])
        self.assertEqual(recover.call_count, 1)
        self.assertEqual(recover.call_args.args[2], NUMBER)
        self.assertEqual(cp['to_block_exclusive'], NUMBER+4)
        self.assertEqual(len(list((self.root / 'raw/errors').glob('*.gz'))), 3)

    def test_http_429_is_not_rerouted_even_if_body_contains_log_timeout(self):
        self.primary_status = 429
        self.primary_headers = {'Retry-After': '30'}
        with self.store.lock(), patch('urllib.request.urlopen', side_effect=self.http):
            with self.assertRaisesRegex(Deferred, 'HTTP 429') as caught:
                collector.run_logs(self.store, self.task, self.enqueue)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], rules.RPC_URL)
        self.assertEqual(caught.exception.retry_at, self.store.service_retry_at[self.task['service']])
        cp = self.store.checkpoint(self.task)
        self.assertEqual((cp['next_block'], cp['rows'], cp['pages']), (NUMBER, 0, []))
        self.assertEqual(self.children, [])
        self.assertEqual(len(list((self.root / 'raw/errors').glob('*.gz'))), 1)


if __name__ == '__main__': unittest.main()
