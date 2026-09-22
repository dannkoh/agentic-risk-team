"""A terminal-only connection witness cannot change normal list acquisition."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as driver
import gmx_local_v2 as v2
from gmx_local_store import Store, canonical, digest


class TerminalRecovery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = {'data_root': str(self.root), 'minimum_free_bytes': 0, 'reserve_disk_fraction': 0,
                  'maximum_dataset_bytes': 1024**3, 'initial_requests_per_second_per_service': 1,
                  'squid_terminal_connection_entities': ['swapInfos']}
        (self.root / 'config.json').write_text(json.dumps(config))
        self.store = Store(self.root, offline=True)
        self.task = {'id': 'swap-query', 'protocol': 'v2', 'entity': 'swapInfos', 'table': 'swaps',
                     'dialect': 'squid', 'url': 'https://example.invalid/graphql', 'service': 'squid',
                     'source_module': 'gmx_local_v2', 'root_field': 'swapInfos', 'count_field': 'swapInfosConnection',
                     'fields': ['id'], 'where': {'orderKey_in': ['order']}, 'page_size': 500,
                     'time_field': None, 'start': None, 'order_by': 'id_ASC'}
        self.connection = Mock(side_effect=lambda task, cursor, size: {'query': '{page:swapInfosConnection{}}',
                                                                    'test_cursor': cursor, 'test_limit': size})
        self.module = SimpleNamespace(connection_payload=self.connection, connection_page=v2.connection_page)
        self.pages = []
        previous = ''
        for index, ids in enumerate([['a', 'b'], ['c', 'd']]):
            response = {'data': {'rows': [{'id': x} for x in ids], 'count': {'totalCount': 4}}}
            ref = self.raw('accepted-' + str(index), response)
            self.pages.append({'rows': 2, 'raw_ref': ref, 'raw_sha256': digest((self.root / ref).read_bytes()),
                               'cursor_before': previous, 'cursor_after': ids[-1]})
            previous = ids[-1]
        self.cp = {'task_id': self.task['id'], 'status': 'active', 'cursor': 'd', 'rows': 4,
                   'count_before': 4, 'count_latest': 4, 'pages': deepcopy(self.pages)}
        self.store.save_checkpoint(self.task, self.cp)
        network = patch.object(socket.socket, 'connect', side_effect=AssertionError('Network forbidden'))
        network.start()
        self.addCleanup(network.stop)

    def raw(self, name, response):
        body = canonical(response)
        envelope = {'body': body, 'body_sha256': digest(body.encode()), 'success': True}
        ref = 'raw/' + name + '.jsonl.gz'
        self.store.write_bytes(ref, gzip.compress(canonical(envelope).encode(), mtime=0), immutable=True)
        return ref

    def response(self, ids=('c', 'd'), original=4, remaining=None, has_next=False):
        remaining = len(ids) if remaining is None else remaining
        return {'data': {'page': {'edges': [{'node': {'id': x}, 'cursor': 'native-' + x} for x in ids],
                                 'pageInfo': {'hasNextPage': has_next, 'endCursor': 'native-' + ids[-1] if ids else ''},
                                 'totalCount': remaining}, 'count': {'totalCount': original}}}

    def run_response(self, response):
        ref = self.raw('witness', response)
        with patch.object(driver, 'module_for', return_value=self.module), patch.object(self.store, 'request', return_value=(response, ref)) as request:
            result = driver.run_graphql(self.store, self.task, lambda _: None, page_budget=1)
        return result, request, ref

    def test_matching_last_page_and_false_next_page_publish_witness_without_duplicate_rows(self):
        originals = {page['raw_ref']: (self.root / page['raw_ref']).read_bytes() for page in self.pages}
        (cp, used), request, ref = self.run_response(self.response())
        self.assertEqual(cp['status'], 'complete')
        self.assertTrue(cp['complete_indexed_extraction'])
        self.assertTrue(cp['terminal_connection'])
        self.assertEqual((used, cp['rows'], len(cp['pages'])), (0, 4, 2))
        self.assertEqual(cp['terminal_witness']['raw_ref'], ref)
        self.assertEqual(cp['terminal_witness']['revalidated_page'], 1)
        self.connection.assert_called_once_with(self.task, 'b', 2)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(originals, {path: (self.root / path).read_bytes() for path in originals})

    def test_changed_or_reordered_last_page_ids_never_complete(self):
        for ids in [('c', 'new'), ('d', 'c')]:
            with self.subTest(ids=ids):
                response = self.response(ids=ids)
                ref = self.raw('different-' + ids[-1], response)
                with patch.object(driver, 'module_for', return_value=self.module), patch.object(self.store, 'request', return_value=(response, ref)):
                    with self.assertRaisesRegex(ValueError, 'differs from committed terminal page'):
                        driver.run_graphql(self.store, self.task, lambda _: None, page_budget=1)
                self.assertEqual(self.store.checkpoint(self.task)['status'], 'active')

    def test_has_next_true_never_becomes_a_terminal_witness(self):
        with self.assertRaisesRegex(ValueError, 'contradicts terminal row count'):
            self.run_response(self.response(remaining=3, has_next=True))
        cp = self.store.checkpoint(self.task)
        self.assertEqual(cp['status'], 'active')
        self.assertNotIn('terminal_witness', cp)

    def test_changed_original_count_records_validation_failure(self):
        (cp, used), _, _ = self.run_response(self.response(original=5))
        self.assertEqual(cp['status'], 'validation_failed')
        self.assertEqual((used, cp['rows'], cp['count_before'], cp['count_latest']), (0, 4, 4, 5))
        self.assertNotIn('complete_indexed_extraction', cp)
        self.assertNotIn('terminal_witness', cp)

    def test_not_yet_at_count_keeps_list_strategy_and_requires_later_terminal_check(self):
        cp = self.store.checkpoint(self.task)
        cp['count_before'] = cp['count_latest'] = 5
        # Build a coherent nonterminal source fixture: both saved page counts
        # agree with the initial five-row query, of which four rows are retained.
        for index, page in enumerate(cp['pages']):
            saved = json.loads(gzip.decompress((self.root / page['raw_ref']).read_bytes()))
            response = json.loads(saved['body'])
            response['data']['count']['totalCount'] = 5
            ref = self.raw('pending-count-' + str(index), response)
            page.update(raw_ref=ref, raw_sha256=digest((self.root / ref).read_bytes()))
        self.store.save_checkpoint(self.task, cp)
        response = {'data': {'rows': [{'id': 'e'}], 'count': {'totalCount': 5}}}
        ref = self.raw('list-next-page', response)
        with patch.object(driver, 'module_for', return_value=self.module), patch.object(self.store, 'request', return_value=(response, ref)) as request:
            result, used = driver.run_graphql(self.store, self.task, lambda _: None, page_budget=1)
        self.connection.assert_not_called()
        self.assertIn('{rows:swapInfos(', request.call_args.args[1]['query'])
        self.assertNotIn('{page:', request.call_args.args[1]['query'])
        self.assertEqual((used, result['rows'], len(result['pages'])), (1, 5, 3))
        self.assertEqual(result['status'], 'active')
        self.assertNotIn('complete_indexed_extraction', result)
        self.assertNotIn('terminal_witness', result)


if __name__ == '__main__':
    unittest.main()
