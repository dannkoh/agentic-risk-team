"""Header replies must retain exact native request identities on offline replay."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_headers as headers
from gmx_local_store import Deferred


class HeaderEnvelopeTests(unittest.TestCase):
    def setUp(self):
        self.task = headers.related_tasks(
            {'url': 'https://example.invalid/rpc', 'service': 'rpc'},
            [{'blockNumber': hex(n), 'blockHash': '0x' + f'{n:064x}'} for n in (7, 9)])[0]
        self.responses = [{'jsonrpc': '2.0', 'id': i, 'result': {
            'number': hex(block['number']), 'hash': block['hash'],
            'timestamp': hex(1700000000 + block['number']),
            'parentHash': '0x' + f'{block["number"]-1:064x}', 'transactions': []}}
            for i, block in enumerate(self.task['blocks'], 1)]

    def test_reordered_replies_are_joined_by_exact_rpc_id_without_mutation(self):
        original = deepcopy(self.responses)
        rows = headers.parse(self.task, self.responses[::-1])
        self.assertEqual([row['block_number'] for row in rows], [7, 9])
        self.assertEqual([row['block_hash'] for row in rows],
                         [block['hash'] for block in self.task['blocks']])
        self.assertTrue(all(row['header_matches_event_block_hash'] for row in rows))
        self.assertEqual(self.responses, original)

    def test_wrong_or_missing_rpc_version_is_rejected(self):
        for version in (None, '1.0', 2.0, True):
            with self.subTest(version=version):
                response = deepcopy(self.responses)
                if version is None:
                    response[0].pop('jsonrpc')
                else:
                    response[0]['jsonrpc'] = version
                with self.assertRaisesRegex(ValueError, 'JSON-RPC 2.0'):
                    headers.parse(self.task, response)

    def test_bool_float_string_and_missing_ids_do_not_alias_native_integer_ids(self):
        for ident in (True, False, 1.0, '1', None):
            with self.subTest(ident=ident):
                response = deepcopy(self.responses)
                if ident is None:
                    response[0].pop('id')
                else:
                    response[0]['id'] = ident
                with self.assertRaisesRegex(ValueError, 'ID must be an integer'):
                    headers.parse(self.task, response)

    def test_duplicate_and_unrequested_integer_ids_are_rejected(self):
        for ident in (2, 0, -1, 3):
            with self.subTest(ident=ident):
                response = deepcopy(self.responses)
                response[0]['id'] = ident
                with self.assertRaisesRegex(ValueError, 'identity|IDs differ'):
                    headers.parse(self.task, response)

    def test_any_error_key_prevents_a_header_success(self):
        for error in (None, False, {}, {'code': -32000, 'message': 'unavailable'}):
            with self.subTest(error=error):
                response = deepcopy(self.responses)
                response[0]['error'] = error
                with self.assertRaisesRegex(Deferred, 'error or missing header'):
                    headers.parse(self.task, response)

    def test_missing_result_or_reply_remains_unresolved_and_native_mismatch_fails(self):
        for result in (None, [], False):
            with self.subTest(result=result):
                response = deepcopy(self.responses)
                response[0]['result'] = result
                with self.assertRaises(Deferred):
                    headers.parse(self.task, response)
        with self.assertRaises(Deferred):
            headers.parse(self.task, self.responses[:1])
        response = deepcopy(self.responses)
        response[0]['result']['hash'] = '0x' + 'ff'*32
        with self.assertRaisesRegex(ValueError, 'number/hash disagrees'):
            headers.parse(self.task, response)


if __name__ == '__main__':
    unittest.main()
