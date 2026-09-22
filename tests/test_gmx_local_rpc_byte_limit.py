"""Regression for the retained Arbitrum native log byte-limit response."""
import gzip
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as collector
import gmx_local_store as storage
import test_gmx_local_rpc_timeout as fixtures

Response = fixtures.Response

ERROR = {'jsonrpc': '2.0', 'id': 1, 'error': {
    'code': -32000, 'message': 'logs matched by query exceeds data byte limit of 10000000'}}


class LogByteLimitTests(unittest.TestCase):
    setUp = fixtures.LogTimeoutTests.setUp
    tearDown = fixtures.LogTimeoutTests.tearDown

    def checkpoint(self, lo=136410000, hi=136420000, span=10000):
        self.task.update(initial_block_span=span, maximum_block_span=span)
        self.store.save_checkpoint(self.task, {'status': 'active', 'rows': 0, 'pages': [],
            'cursor': '', 'from_block': lo, 'next_block': lo, 'to_block_exclusive': hi, 'span': span})

    def test_range_splits_then_resumes_without_losing_or_repeating_accepted_blocks(self):
        self.checkpoint()
        requested = []
        def http(request, **kwargs):
            query = json.loads(request.data)['params'][0]
            lo, hi = int(query['fromBlock'], 16), int(query['toBlock'], 16) + 1
            requested.append((lo, hi))
            if hi - lo > 5000:
                self.assertEqual(self.store.checkpoint(self.task)['next_block'], 136410000)
                return Response(ERROR)
            return Response({'jsonrpc': '2.0', 'id': 1, 'result': []})
        with patch.object(storage.urllib.request, 'urlopen', side_effect=http):
            first, used = collector.run_logs(self.store, self.task, lambda _: None, page_budget=1)
        self.assertEqual((used, first['next_block'], len(first['pages'])), (1, 136415000, 1))
        self.assertEqual(requested, [(136410000, 136420000), (136410000, 136415000)])
        errors = list((self.root / 'raw/errors').glob('*.gz'))
        self.assertEqual(len(errors), 1)
        envelope = json.loads(gzip.decompress(errors[0].read_bytes()))
        self.assertEqual(json.loads(envelope['body']), ERROR)
        self.assertFalse(envelope['success'])
        resumed = storage.Store(self.root)
        with patch.object(resumed, '_wait_or_stop', side_effect=lambda _: resumed._check_stop()), \
                patch.object(storage.urllib.request, 'urlopen', side_effect=http):
            final, used = collector.run_logs(resumed, self.task, lambda _: None, page_budget=1)
        self.assertEqual(requested[-1], (136415000, 136420000))
        self.assertEqual((final['status'], final['next_block'], used), ('complete', 136420000, 1))
        self.assertEqual([(p['from_block'], p['to_block_exclusive']) for p in final['pages']],
                         [(136410000, 136415000), (136415000, 136420000)])
        self.assertEqual(resumed.service_retry_at, {})

    def test_single_block_failure_stays_unadvanced_and_not_complete(self):
        self.checkpoint(136410000, 136410001, 1)
        with patch.object(storage.urllib.request, 'urlopen', return_value=Response(ERROR)) as http:
            with self.assertRaises(storage.Deferred) as error:
                collector.run_logs(self.store, self.task, lambda _: None, page_budget=1)
        self.assertTrue(error.exception.splittable)
        self.assertEqual(http.call_count, 1)
        cp = self.store.checkpoint(self.task)
        self.assertEqual((cp['next_block'], cp['pages'], cp['rows']), (136410000, [], 0))
        self.assertNotEqual(cp['status'], 'complete')

    def test_unrelated_native_errors_and_methods_are_not_reclassified(self):
        cases = [
            ('other-method', 'eth_call', ERROR),
            ('wrong-code', 'eth_getLogs', {'jsonrpc': '2.0', 'id': 1, 'error': {
                'code': -32602, 'message': ERROR['error']['message']}}),
            ('generic-bytes', 'eth_getLogs', {'jsonrpc': '2.0', 'id': 1, 'error': {
                'code': -32000, 'message': 'unavailable byte limit information'}}),
            ('missing-state', 'eth_getLogs', {'jsonrpc': '2.0', 'id': 1, 'error': {
                'code': -32000, 'message': 'missing trie node: state is not available'}}),
        ]
        for name, method, response in cases:
            with self.subTest(name=name):
                task = dict(self.task, service=name, url='https://' + name + '.invalid/rpc')
                with patch.object(storage.urllib.request, 'urlopen', return_value=Response(response)) as http:
                    with self.assertRaises(storage.Deferred) as error:
                        self.store.request(task, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': []})
                self.assertFalse(error.exception.splittable)
                self.assertEqual(http.call_count, 1)

    def test_http_rate_limit_preserves_cooldown_and_does_not_split(self):
        task = dict(self.task, service='limited', url='https://limited.invalid/rpc')
        with patch.object(storage.urllib.request, 'urlopen', return_value=Response(ERROR, 429, {'Retry-After': '60'})) as http:
            with self.assertRaises(storage.Deferred) as error:
                self.store.request(task, {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getLogs', 'params': []})
        self.assertFalse(error.exception.splittable)
        self.assertGreater(error.exception.retry_at, 0)
        self.assertEqual(http.call_count, 1)
        self.assertIn('limited', self.store.service_retry_at)


if __name__ == '__main__':
    unittest.main()
