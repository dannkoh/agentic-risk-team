"""Real checkpoint/Parquet integration for reused and residual header evidence."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as driver
import gmx_local_headers as headers
import gmx_local_header_reuse as reuse
from gmx_local_store import Store, Deferred


class Response:
    status = 200
    headers = {}
    def __init__(self, value): self.body = json.dumps(value).encode()
    def read(self, maximum): return self.body[:maximum]
    def __enter__(self): return self
    def __exit__(self, *_): return False


class HeaderReuseDriverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'config.json').write_text(json.dumps({
            'data_root': str(self.root), 'chain_id': 42161,
            'minimum_free_bytes': 0, 'reserve_disk_fraction': 0,
            'maximum_dataset_bytes': 1_000_000_000,
            'initial_requests_per_second_per_service': 1000,
            'automatic_account_expansion': False}))
        self.store = Store(self.root)
        self.base = self.task(7, 9)
        with self.store.lock(), patch('urllib.request.urlopen', return_value=Response(self.reply(7, 9))):
            driver.run_charts(self.store, self.base, lambda _: None)
        self.store.config['header_evidence_reuse'] = True

    def tearDown(self): self.tmp.cleanup()

    def task(self, *numbers):
        return headers.related_tasks({'url': 'https://rpc.invalid', 'service': 'rpc'},
            [{'blockNumber': hex(n), 'blockHash': '0x' + f'{n:064x}'} for n in numbers])[0]

    def reply(self, *numbers):
        return [{'jsonrpc': '2.0', 'id': i, 'result': {
            'number': hex(n), 'hash': '0x' + f'{n:064x}', 'timestamp': hex(1700000000+n),
            'parentHash': '0x' + f'{n-1:064x}', 'transactions': []}}
            for i, n in enumerate(numbers, 1)]

    def initialize(self, store, *tasks):
        reuse.initialize(store, [self.base, *tasks])

    def test_fully_reused_task_has_no_synthetic_page_or_network_and_replays(self):
        task = self.task(9)
        with self.store.lock(), patch('urllib.request.urlopen', side_effect=AssertionError('No network')):
            self.initialize(self.store, task)
            cp, used = driver.run_headers(self.store, task, lambda _: None)
            self.assertEqual((cp['status'], used, cp['rows'], cp['pages']),
                             ('available_evidence_reused', 0, 0, []))
            self.assertEqual(cp['coverage']['reused_headers'], 1)
            self.assertTrue(cp['coverage']['all_requested_headers_verified'])
            result = driver.verify(self.store, [self.base, task])
            self.assertEqual((result['pages'], result['rows']), (1, 2))

    def test_mixed_task_only_requests_missing_block_and_preserves_task_identity(self):
        task = self.task(9, 11)
        before = deepcopy(task)
        with self.store.lock(), patch('urllib.request.urlopen', return_value=Response(self.reply(11))) as http:
            self.initialize(self.store, task)
            cp, used = driver.run_headers(self.store, task, lambda _: None)
            requested = json.loads(http.call_args.args[0].data)
            self.assertEqual(requested, headers.payload({**task, 'blocks': task['blocks'][1:]}))
            self.assertEqual(task, before)
            self.assertEqual((cp['rows'], used, cp['coverage']['reused_headers']), (1, 1, 1))
            self.assertEqual(cp['pages'][0]['request_blocks'], task['blocks'][1:])
        with self.store.lock(), patch('urllib.request.urlopen', side_effect=AssertionError('Offline verify')):
            self.assertEqual(driver.verify(self.store, [self.base, task])['rows'], 3)

    def test_committed_residual_page_survives_crash_before_coverage_and_resumes_offline(self):
        task = self.task(9, 11)
        with self.store.lock(), patch('urllib.request.urlopen', return_value=Response(self.reply(11))):
            self.initialize(self.store, task)
            with patch.object(reuse, 'coverage', side_effect=RuntimeError('Crash after durable page')):
                with self.assertRaisesRegex(RuntimeError, 'Crash after durable page'):
                    driver.run_headers(self.store, task, lambda _: None)
        saved = self.store.checkpoint(task)
        self.assertEqual((saved['status'], len(saved['pages'])), ('active', 1))
        restarted = Store(self.root, offline=True)
        restarted.config['header_evidence_reuse'] = True
        with restarted.lock(), patch('urllib.request.urlopen', side_effect=AssertionError('Restart network')):
            self.initialize(restarted, task)
            driver.verify(restarted, [self.base, task])
            cp, used = driver.run_headers(restarted, task, lambda _: None)
            self.assertEqual((used, len(cp['pages']), cp['rows']), (0, 1, 1))
            self.assertTrue(cp['coverage']['all_requested_headers_verified'])
            driver.verify(restarted, [self.base, task])

    def test_pre_request_plan_can_be_verified_and_cannot_be_silently_replanned(self):
        task = self.task(9, 11)
        with self.store.lock():
            self.initialize(self.store, task)
            cp = self.store.checkpoint(task)
            cp['header_reuse_plan'] = reuse.prepare_plan(self.store, task)
            self.store.save_checkpoint(task, cp)
            with patch('urllib.request.urlopen', side_effect=AssertionError('No request while verifying')):
                driver.verify(self.store, [self.base, task])
        restarted = Store(self.root, offline=True)
        restarted.config['header_evidence_reuse'] = True
        with restarted.lock(), patch.object(reuse, 'prepare_plan', side_effect=AssertionError('No replan')):
            self.initialize(restarted, task)
            with self.assertRaises(Deferred):
                driver.run_headers(restarted, task, lambda _: None)
            self.assertEqual(restarted.checkpoint(task)['header_reuse_plan'], cp['header_reuse_plan'])


if __name__ == '__main__': unittest.main()
