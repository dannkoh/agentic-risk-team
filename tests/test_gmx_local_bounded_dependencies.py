"""Bounded cached responses enqueue only their own dependency family."""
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
import gmx_local_headers as headers
import gmx_local_recovery as recovery
import gmx_local_transactions as transactions
from gmx_local_store import Store, canonical, digest, read_journal

BLOCK = '0x' + '22' * 32
OTHER_BLOCK = '0x' + '44' * 32
ADDRESS = '0x' + '33' * 20


class BoundedDependencies(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = {'data_root': str(self.root), 'minimum_free_bytes': 0,
                  'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 1024**3,
                  'initial_requests_per_second_per_service': 1}
        (self.root / 'config.json').write_text(json.dumps(config))
        self.store = Store(self.root, offline=True)
        recovery.initialize(self.store, [])
        network = patch.object(socket.socket, 'connect', side_effect=AssertionError('Network forbidden'))
        network.start()
        self.addCleanup(network.stop)

    def cached(self, task, response):
        module = driver.module_for(task)
        request = module.payload(task)
        fingerprint = digest(canonical({'url': task['url'], 'method': task['method'], 'payload': request}).encode())
        body = canonical(response)
        envelope = {'request_fingerprint': fingerprint, 'request': request,
                    'body': body, 'body_sha256': digest(body.encode()), 'success': True}
        ref = self.store.raw_folder(task) + '/' + fingerprint + '.jsonl.gz'
        raw = gzip.compress(canonical(envelope).encode(), mtime=0)
        self.store.write_bytes(ref, raw, immutable=True)
        return ref, raw

    def transaction_batch(self):
        hashes = ['0x' + format(n, '064x') for n in range(1, 4)]
        task = transactions.tasks(self.store.config, [
            {'transaction_hash': value, 'reason': 'setting_writer_calldata'} for value in hashes])[0]
        response = []
        for index, value in enumerate(hashes, 1):
            result = {'hash': value, 'blockHash': BLOCK if index < 3 else OTHER_BLOCK,
                      'blockNumber': '0x7' if index < 3 else '0x9', 'transactionIndex': hex(index),
                      'from': ADDRESS, 'to': ADDRESS, 'input': '0x', 'value': '0x0',
                      'nonce': hex(index), 'gas': '0x5208', 'chainId': '0xa4b1'}
            response.append({'jsonrpc': '2.0', 'id': index, 'result': result})
        return task, response

    def test_cached_headers_do_not_reenter_the_native_log_planner(self):
        task = headers.related_tasks({'service': 'arbitrum-public-rpc', 'url': 'https://example.invalid/rpc'},
                                     [{'blockNumber': '0x7', 'blockHash': BLOCK}])[0]
        response = [{'jsonrpc': '2.0', 'id': 1, 'result': {
            'number': '0x7', 'hash': BLOCK, 'timestamp': '0x64000000',
            'parentHash': '0x' + '00' * 32, 'transactions': []}}]
        ref, raw = self.cached(task, response)
        with patch.object(headers, 'related_tasks', side_effect=AssertionError('Header recursively planned')) as planner:
            cp, used = driver.run_charts(self.store, task, lambda _: self.fail('Header produced a child'))
        planner.assert_not_called()
        self.assertEqual((cp['status'], cp['rows'], used), ('available_response_collected', 1, 1))
        self.assertTrue(cp['coverage']['all_requested_headers_verified'])
        self.assertEqual(cp['pages'][0]['raw_ref'], ref)
        self.assertEqual(cp['pages'][0]['raw_sha256'], digest(raw))
        self.assertEqual((self.root / ref).read_bytes(), raw)
        self.assertEqual(self.store.stats['cache_hits'], 1)
        self.assertFalse((self.root / 'manifests/requests.jsonl').exists())

    def test_cached_transactions_journal_exact_unique_headers_before_parent_commit(self):
        task, response = self.transaction_batch()
        ref, raw = self.cached(task, response)
        children = []
        commit = driver.commit_page
        def enqueue(child):
            self.assertFalse(self.store.checkpoint(task)['pages'])
            self.store.append('manifests/related-tasks.jsonl', child)
            children.append(child)
        def checked_commit(*args, **kwargs):
            durable = read_journal(self.root / 'manifests/related-tasks.jsonl')
            self.assertEqual(durable, children)
            self.assertEqual(len(durable), 1)
            self.assertEqual(durable[0]['blocks'], [{'number': 7, 'hash': BLOCK}, {'number': 9, 'hash': OTHER_BLOCK}])
            self.assertEqual(durable[0]['dialect'], 'rpc_headers')
            return commit(*args, **kwargs)
        with patch.object(driver, 'commit_page', side_effect=checked_commit):
            cp, used = driver.run_charts(self.store, task, enqueue)
        self.assertEqual((cp['status'], cp['rows'], used), ('available_response_collected', 3, 1))
        self.assertEqual((self.root / ref).read_bytes(), raw)
        self.assertEqual(cp['pages'][0]['raw_sha256'], digest(raw))
        self.assertEqual(self.store.stats['cache_hits'], 1)
        self.assertFalse(cp['complete_requested_coverage'])

    def test_failed_child_journal_cannot_commit_parent_cached_page(self):
        task, response = self.transaction_batch()
        ref, raw = self.cached(task, response)
        def interrupted(_):
            raise RuntimeError('Child journal interrupted')
        with self.assertRaisesRegex(RuntimeError, 'Child journal interrupted'):
            driver.run_charts(self.store, task, interrupted)
        self.assertFalse(self.store.checkpoint(task)['pages'])
        self.assertFalse((self.root / 'manifests/files.jsonl').exists())
        self.assertEqual((self.root / ref).read_bytes(), raw)


if __name__ == '__main__':
    unittest.main()
