"""Real temporary Store, deterministic HTTP mocks; never use the live dataset."""
from copy import deepcopy
import contextlib
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as collector
import gmx_local_rule_history as rules
import gmx_local_store as storage


class Response:
    def __init__(self, value):
        self.body = storage.canonical(value).encode(); self.status = 200; self.headers = {}
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, size): return self.body[:size]


def row(i):
    return {'hash': '0x' + f'{i:064x}', 'blockHash': '0x' + 'a' * 64, 'blockNumber': str(i),
            'transactionIndex': '1', 'timeStamp': '10', 'from': '0x' + 'b' * 40,
            'to': rules.DATASTORE, 'contractAddress': '', 'input': '0x',
            'value': '0', 'isError': '0', 'txreceipt_status': '1'}


class ExplorerDriverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.base = Path(self.temp.name)
        self.task = {'id': 'v2:directRuleTransactions:driver-fixture', 'protocol': 'v2',
            'source_module': 'gmx_local_rule_history', 'entity': 'directRuleTransactions',
            'table': 'rule_transaction_history', 'dialect': 'explorer_transactions',
            'service': 'arbitrum-blockscout', 'url': rules.BASE_URL, 'method': 'GET',
            'address': rules.DATASTORE, 'start': 0, 'end': 100, 'time_field': 'timeStamp',
            'from_block': 1, 'to_block_exclusive': 100, 'page_size': 2, 'pagination_record_cap': 10000,
            'scope': 'test', 'setters': {}}
        self.requests = []
        self.waiter = patch.object(storage.Store, '_wait_or_stop', lambda store, _: store._check_stop())
        self.waiter.start()

    def tearDown(self):
        self.waiter.stop(); self.temp.cleanup()

    def store(self, name, offline=False):
        root = self.base / name; root.mkdir(exist_ok=True)
        config = {'data_root': str(root), 'minimum_free_bytes': 0, 'reserve_disk_fraction': 0,
                  'maximum_dataset_bytes': 100000000, 'initial_requests_per_second_per_service': 1}
        (root / 'config.json').write_text(json.dumps(config))
        return storage.Store(root, offline=offline)

    def http(self, pages):
        def answer(request, **kwargs):
            params = parse_qs(urlsplit(request.full_url).query); self.requests.append(params)
            self.assertIsNone(request.data); self.assertEqual(request.get_method(), 'GET')
            return Response({'status': '1', 'message': 'OK', 'result': pages[int(params['page'][0]) - 1]})
        return answer

    def verify(self, store, tasks):
        with patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('Offline verification called network')):
            with contextlib.redirect_stdout(io.StringIO()): collector.verify(store, tasks)
        return json.loads((store.root / 'reports/offline-verification.json').read_text())

    def test_interrupted_page_resume_offline_and_byte_exact_verify(self):
        store = self.store('resume'); original = deepcopy(self.task)
        with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http([[row(1), row(2)], [row(3)]])):
            cp, used = collector.run_explorer(store, self.task, lambda _: None, page_budget=1)
            self.assertEqual((cp['rows'], used), (2, 1))
            with patch.object(collector, 'commit_page', side_effect=KeyboardInterrupt('raw before checkpoint')):
                with self.assertRaises(KeyboardInterrupt): collector.run_explorer(store, self.task, lambda _: None)
        self.assertEqual([p['page'] for p in self.requests], [['1'], ['2']])
        resumed = self.store('resume', offline=True)
        with patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('Offline resume called network')):
            cp, used = collector.run_explorer(resumed, self.task, lambda _: None)
        self.assertEqual((cp['status'], cp['rows'], used), ('complete', 3, 1))
        self.assertEqual(cp['cursor']['seen_rows'], 3); self.assertEqual(len(cp['pages']), 2)
        self.assertEqual(self.task, original)
        checked = self.verify(resumed, [self.task]); self.assertEqual((checked['pages'], checked['rows']), (2, 3))

    def test_cap_children_are_durable_before_parent_superseded_and_resume_dedups(self):
        store = self.store('cap'); task = {**self.task, 'pagination_record_cap': 4}
        with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http([[row(1), row(2)], [row(3), row(4)]])):
            cp, used = collector.run_explorer(store, task, lambda _: None, page_budget=2)
        self.assertEqual((cp['status'], cp['rows'], used), ('active', 4, 2))
        self.assertTrue(cp['pages'][-1]['explorer_pagination']['split_required'])
        children = {}
        def interrupted(child):
            if children: raise KeyboardInterrupt('Only first child journaled')
            store.append('manifests/related-tasks.jsonl', child); children[child['id']] = child
        with patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('No cap-tail request allowed')):
            with self.assertRaises(KeyboardInterrupt): collector.run_explorer(store, task, interrupted)
        self.assertEqual(store.checkpoint(task)['status'], 'active')
        def enqueue(child):
            if child['id'] not in children:
                store.append('manifests/related-tasks.jsonl', child); children[child['id']] = child
        resumed = self.store('cap', offline=True)
        with patch.object(storage.urllib.request, 'urlopen', side_effect=AssertionError('No cap-tail request allowed')):
            cp, used = collector.run_explorer(resumed, task, enqueue)
        self.assertEqual((cp['status'], used), ('superseded_by_split', 0))
        self.assertEqual(len(children), 2); self.assertEqual(set(cp['split_children']), set(children))
        self.assertEqual(len((store.root / 'manifests/related-tasks.jsonl').read_text().splitlines()), 2)
        self.assertFalse(cp['complete_chain_history'])
        self.assertEqual(self.verify(resumed, [task] + list(children.values()))['rows'], 4)

    def test_successful_empty_listing_completes_but_http200_error_does_not(self):
        store = self.store('empty')
        with patch.object(storage.urllib.request, 'urlopen', return_value=Response({'status': '0', 'message': 'No transactions found', 'result': []})):
            cp, _ = collector.run_explorer(store, self.task, lambda _: None)
        self.assertEqual((cp['status'], cp['rows']), ('complete', 0))
        self.assertEqual(self.verify(store, [self.task])['pages'], 1)
        failure = self.store('error')
        with patch.object(storage.urllib.request, 'urlopen', return_value=Response({'status': '0', 'message': 'NOTOK', 'result': 'Max rate limit reached'})):
            with self.assertRaises(storage.Deferred): collector.run_explorer(failure, self.task, lambda _: None)
        cp = failure.checkpoint(self.task)
        self.assertEqual((cp['rows'], len(cp['pages'])), (0, 0)); self.assertNotEqual(cp['status'], 'complete')
        errors = list(failure.root.glob('raw/errors/*.gz')); self.assertTrue(errors)
        self.assertFalse(json.loads(gzip.decompress(errors[0].read_bytes()))['success'])

    def test_resolved_checkpoint_bounds_and_query_url_remain_exact(self):
        store = self.store('bounds'); task = {k: v for k, v in self.task.items() if k not in ('from_block', 'to_block_exclusive')}
        original = deepcopy(task)
        cp = store.checkpoint(task); cp.update(from_block=1, to_block_exclusive=4); store.save_checkpoint(task, cp)
        with patch.object(collector, 'first_block_at', side_effect=AssertionError('Bounds already resolved')):
            with patch.object(storage.urllib.request, 'urlopen', side_effect=self.http([[row(1)]])):
                cp, _ = collector.run_explorer(store, task, lambda _: None)
        self.assertEqual((self.requests[0]['startblock'], self.requests[0]['endblock']), (['1'], ['3']))
        self.assertEqual(task, original)
        self.assertEqual(self.verify(store, [task])['rows'], 1)


if __name__ == '__main__': unittest.main()
