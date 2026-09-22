"""Offline targeted evidence tests; real retained successful setting RPC pair."""
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_transactions as txs
import gmx_local_v1_history as history
from gmx_local_store import parquet_bytes

# Exact first transaction/receipt pair from the retained 036 corroboration response.
# Full source SHA256: bb5258b7759f61a8f2bbae817db61a3a29ba6970c3bedb4940c6ac1cbc9dad12
RETAINED = json.loads(r''' [{"jsonrpc":"2.0","id":1,"result":{"blockHash":"0x9751afdb2f5995e197d94d772a53a5fa5dbc1625b181710a44f63a5dc76ae4f6","blockNumber":"0x66bf12b","from":"0xe7bfff2ab721264887230037940490351700a068","gas":"0x6715a","gasPrice":"0x5f5e100","maxFeePerGas":"0x78b30c4","maxPriorityFeePerGas":"0x0","hash":"0x34dddc072d585dd0fd6818864f751f77be1d35757661d7d78db2e924c9674f73","input":"0xe2a4853a6497f0f2c47edc68f06ede1c06d3475f939eb1a8341362460277bcd8ee7419f4000000000000000000000000000000000000000c9f2c9cd04674edea40000000","nonce":"0x23","to":"0xfd70de6b91282d8017aa4e741e9ae325cab992d8","transactionIndex":"0x4","value":"0x0","type":"0x2","accessList":[],"chainId":"0xa4b1","v":"0x0","r":"0x8b26e21379628bbc01d933943abde5321de15277ae8aebec2b485c50bb710fd6","s":"0x106f8170863fd06344e1f01c4f8751df0e05dfd271419655a6084d932c2f3b51","yParity":"0x0"}},{"jsonrpc":"2.0","id":2,"result":{"blockHash":"0x9751afdb2f5995e197d94d772a53a5fa5dbc1625b181710a44f63a5dc76ae4f6","blockNumber":"0x66bf12b","contractAddress":null,"cumulativeGasUsed":"0x2b4496","effectiveGasPrice":"0x5f5e100","from":"0xe7bfff2ab721264887230037940490351700a068","gasUsed":"0x52702","gasUsedForL1":"0x4605b","l1BlockNumber":"0x10cda06","logs":[],"logsBloom":"0x00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000","status":"0x1","to":"0xfd70de6b91282d8017aa4e741e9ae325cab992d8","transactionHash":"0x34dddc072d585dd0fd6818864f751f77be1d35757661d7d78db2e924c9674f73","transactionIndex":"0x4","type":"0x2"}}] ''')


class TransactionEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.config = {'chain_id': 42161}
        self.tx_hash = RETAINED[0]['result']['hash']

    def task(self, kind='transaction', extra=None):
        reason = 'setting_writer_calldata' if kind == 'transaction' else 'setting_write_confirmation'
        return txs.tasks(self.config, [{'transaction_hash': self.tx_hash, 'reason': reason, **(extra or {})}])[0]

    def response(self, task):
        original = RETAINED[0 if task['evidence_kind'] == 'transaction' else 1]
        return [{**deepcopy(original), 'id': 1}]

    def test_retained_transaction_receipt_exact_identity_and_parquet(self):
        results = []
        for kind in ('transaction', 'receipt'):
            original = RETAINED[0 if kind == 'transaction' else 1]['result']
            task = self.task(kind, {'expected_block_hash': original['blockHash'],
                                   'expected_block_number': original['blockNumber']})
            response = self.response(task)
            self.assertIsNone(txs.response_validation_error(task, txs.payload(task), response))
            rows = txs.parse(task, response)
            row = txs.normalise_row(task, rows[0])
            self.assertEqual(json.loads(row['source_raw_json']), original)
            self.assertEqual(row['transaction_hash'], self.tx_hash)
            self.assertEqual(row['block_number'], 107737387)
            self.assertEqual(row['native_source_id'], f'42161:{kind}:{self.tx_hash}')
            self.assertFalse(row['canonical_header_verified'])
            self.assertFalse(row['settlement_complete'])
            self.assertFalse(row['native_refund_verified'])
            self.assertTrue(txs.coverage(task, rows)['targeted_evidence_response_complete'])
            results.append(row)
        self.assertEqual(results[0]['value_wei_raw'], '0')
        self.assertIsNone(results[0]['receipt_success'])
        self.assertTrue(results[1]['receipt_success'])
        self.assertEqual(results[1]['receipt_log_count'], 0)
        import pyarrow.parquet as pq
        restored = pq.ParquetFile(io.BytesIO(parquet_bytes(results))).read(use_threads=False).to_pylist()
        self.assertEqual([row['source_raw_json'] for row in restored], [row['source_raw_json'] for row in results])

    def test_batch_freezing_reason_dedup_and_growing_inventory(self):
        tickets = [{'transaction_hash': '0x' + format(n, '064x'), 'reason': 'setting_writer_calldata'} for n in range(45)]
        tickets += [dict(tickets[0]), {**tickets[0], 'source_ref': 'a-second-observation'}]
        tasks = txs.tasks(self.config, tickets)
        self.assertEqual([len(t['transaction_hashes']) for t in tasks], [20, 20, 5])
        self.assertEqual(sum(len(t['evidence_tickets']) for t in tasks), 46)
        self.assertEqual(tasks, txs.tasks(self.config, reversed(tickets)))
        before = deepcopy(tasks)
        added = {'transaction_hash': '0x' + 'ff' * 32, 'reason': 'setting_writer_calldata'}
        new_tasks = txs.tasks(self.config, tickets + [added], scheduled_tasks=tasks)
        self.assertEqual(len(new_tasks), 1)
        self.assertEqual(new_tasks[0]['transaction_hashes'], [added['transaction_hash']])
        self.assertEqual(tasks, before)
        self.assertEqual(txs.tasks(self.config, tickets, scheduled_tasks=tasks), [])
        # Receipt and input are distinct evidence requests for the same hash.
        receipt = dict(tickets[0], reason='v1_queue_execution_receipt')
        self.assertEqual(txs.tasks(self.config, [receipt], scheduled_tasks=tasks)[0]['evidence_kind'], 'receipt')
        with self.assertRaises(ValueError):
            txs.ticket({**receipt, 'evidence_kind': 'transaction'})
        for size in (0, 21, True):
            with self.assertRaises(ValueError): txs.tasks({'transaction_evidence_batch_size': size}, tickets)
        with self.assertRaises(ValueError): txs.ticket({'transaction_hash': self.tx_hash, 'reason': 'every_position_row'})

    def test_deployment_evidence_uses_existing_native_identity_checks_without_claiming_a_binding(self):
        for kind in ('transaction', 'receipt'):
            task = txs.tasks(self.config, [{'transaction_hash': self.tx_hash,
                'reason':'deployment_binding_' + kind, 'expected_block_number':107737387}])[0]
            response = self.response(task)
            response[0]['result']['to'] = None
            if kind == 'receipt':
                response[0]['result']['contractAddress'] = history.CONTRACTS[0][0]
            rows = txs.parse(task, response)
            self.assertEqual(task['evidence_kind'], kind)
            self.assertFalse(txs.normalise_row(task, rows[0])['canonical_header_verified'])
            wrong = deepcopy(response)
            wrong[0]['result']['blockNumber'] = '0x1'
            self.assertIsNotNone(txs.response_validation_error(task, txs.payload(task), wrong))
            with self.assertRaises(ValueError):
                txs.ticket({'transaction_hash':self.tx_hash,'reason':'deployment_binding_' + kind,
                            'evidence_kind':'receipt' if kind == 'transaction' else 'transaction'})

    def test_null_errors_wrong_ids_wrong_hashes_and_pending_never_validate(self):
        task = self.task()
        valid = self.response(task)
        bad = [None, {}, [], valid + valid, [{'jsonrpc': '2.0', 'id': 1, 'result': None}],
            [{'jsonrpc': '2.0', 'id': 1, 'error': {'code': -32000, 'message': 'timeout'}}],
            [{**valid[0], 'id': True}], [{**valid[0], 'id': 2}], [{**valid[0], 'id': '1'}]]
        for field, value in [('hash', '0x' + 'ff' * 32), ('blockHash', None), ('blockNumber', None),
            ('chainId', '0x1'), ('transactionIndex', None), ('input', '0xabc'), ('value', '0x00')]:
            item = deepcopy(valid); item[0]['result'][field] = value; bad.append(item)
        for response in bad:
            with self.subTest(response=response):
                self.assertIsNotNone(txs.response_validation_error(task, txs.payload(task), response))
                with self.assertRaises(ValueError): txs.parse(task, response)
        # Successful subsets from failed batches must not become committed pages.
        task2 = txs.tasks(self.config, [{'transaction_hash': self.tx_hash, 'reason': 'setting_writer_calldata'},
            {'transaction_hash': '0x' + 'ff' * 32, 'reason': 'setting_writer_calldata'}])[0]
        self.assertIsNotNone(txs.response_validation_error(task2, txs.payload(task2), valid))

    def test_batch_ids_map_reordered_replies_and_reject_duplicate_ids(self):
        second_hash = '0x' + 'ff' * 32
        task = txs.tasks(self.config, [{'transaction_hash': self.tx_hash, 'reason': 'setting_writer_calldata'},
            {'transaction_hash': second_hash, 'reason': 'setting_writer_calldata'}])[0]
        replies = []
        for entry in txs.payload(task):
            result = deepcopy(RETAINED[0]['result']); result['hash'] = entry['params'][0]
            replies.append({'jsonrpc': '2.0', 'id': entry['id'], 'result': result})
        self.assertEqual([r['hash'] for r in txs.parse(task, list(reversed(replies)))], task['transaction_hashes'])
        replies[1]['id'] = replies[0]['id']
        self.assertIsNotNone(txs.response_validation_error(task, txs.payload(task), replies))

    def test_receipt_status_anchor_and_log_consistency(self):
        task = self.task('receipt')
        valid = self.response(task)
        failed = deepcopy(valid); failed[0]['result']['status'] = '0x0'
        row = txs.normalise_row(task, txs.parse(task, failed)[0])
        self.assertFalse(row['receipt_success'])
        self.assertFalse(row['settlement_complete'])
        for status in (None, '0x2', '1'):
            bad = deepcopy(valid); bad[0]['result']['status'] = status
            self.assertIsNotNone(txs.response_validation_error(task, txs.payload(task), bad))
        anchored = self.task('receipt', {'expected_block_hash': '0x' + 'ff' * 32})
        self.assertIsNotNone(txs.response_validation_error(anchored, txs.payload(anchored), valid))
        base = valid[0]['result']
        # Retained native V1 log, reanchored to the receipt to test shape/identity checks.
        log = deepcopy(history.source_bundle()['receipt_fixtures'][0]['log'])
        for field in ('transactionHash', 'blockHash', 'blockNumber', 'transactionIndex'):
            log[field] = base[field]
        base['logs'] = [log]
        self.assertIsNone(txs.response_validation_error(task, txs.payload(task), valid))
        for field, value in [('transactionHash', '0x' + 'aa' * 32), ('blockHash', '0x' + 'aa' * 32),
            ('blockNumber', '0x1'), ('transactionIndex', '0x1'), ('removed', True)]:
            bad = deepcopy(valid); bad[0]['result']['logs'][0][field] = value
            self.assertIsNotNone(txs.response_validation_error(task, txs.payload(task), bad), field)
        bad = deepcopy(valid); bad[0]['result']['logs'] *= 2
        self.assertIsNotNone(txs.response_validation_error(task, txs.payload(task), bad))

    def test_direct_keys_batch_indices_and_wrappers_are_not_conflated(self):
        selectors = {'0x27b42c0f', '0x0d4d003d', '0x225fc9fd', '0x60a362e2', '0x9a208100', '0xf3883d8b'}
        self.assertEqual(set(txs._selectors()), selectors)
        receiver = 'ab' * 20
        for selector, (_, kind, _, _) in txs._selectors().items():
            raw = deepcopy(RETAINED[0]['result'])
            raw.update(to=sorted(txs.ROUTERS)[0], input=selector + 'ff' * 32 + '00' * 12 + receiver,
                       value='0x' + 'ff' * 32)
            decoded = txs.decode_calldata(raw)
            self.assertEqual(decoded['execution_fee_receiver'], '0x' + receiver)
            if kind == 'bytes32':
                self.assertEqual(decoded['request_key'], '0x' + 'ff' * 32)
                self.assertIsNone(decoded['batch_end_index_raw'])
            else:
                self.assertIsNone(decoded['request_key'])
                self.assertEqual(decoded['batch_end_index_raw'], str(2 ** 256 - 1))
            row = txs.normalise_row(self.task(), raw)
            self.assertEqual(row['value_wei_raw'], str(2 ** 256 - 1))
            raw['to'] = '0x' + 'ab' * 20
            self.assertIsNone(txs.decode_calldata(raw)['request_key'])
            raw['to'] = sorted(txs.ROUTERS)[0]; raw['input'] += '00'
            self.assertEqual(txs.decode_calldata(raw)['calldata_decode_status'], 'known_selector_decode_gap')

    def test_only_scoped_terminal_or_explicit_receipt_gaps_make_tickets(self):
        history_tasks = history.initial_tasks({'study_start_utc': '2021-09-13T00:00:00Z',
            'study_end_exclusive_utc': '2026-09-13T00:00:00Z', 'followup_end_exclusive_utc': '2026-09-14T00:00:00Z'})
        fixture = next(f for f in history.source_bundle()['receipt_fixtures']
            if f['family'] == 'PositionRouter' and f['expected_event_name'] in txs.TERMINALS)
        task = next(t for t in history_tasks if t['address'] == fixture['log']['address'])
        tickets = txs.related_activity_tickets(task, [fixture['log']], self.config)
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0]['evidence_kind'], 'transaction')
        self.assertTrue(tickets[0]['expected_block_hash'])
        # Generic V2 activity or incomplete equity flags never imply receipt fanout.
        row = {'transaction_hash': self.tx_hash, 'settlement_complete': False, 'native_refund_verified': False}
        self.assertEqual(txs.related_activity_tickets({'source_module': 'gmx_local_v2'}, [row], self.config), [])
        row['custody_receipt_missing'] = True
        tickets = txs.related_activity_tickets({'source_module': 'gmx_local_v2'}, [row], self.config)
        self.assertEqual(tickets[0]['reason'], 'custody_missing_receipt')
        row['receipt_evidence_available'] = True
        self.assertEqual(txs.related_activity_tickets({}, [row], self.config), [])
        seeds = txs.retained_tickets(self.config)
        self.assertTrue(seeds)
        self.assertTrue(all(item['evidence_kind'] == 'transaction' for item in seeds))
        self.assertEqual(len({item['id'] for item in seeds}), len(seeds))

    def test_later_reason_anchors_validate_replayed_rows_without_task_mutation(self):
        task = self.task('receipt')
        before = deepcopy(task)
        rows = txs.parse(task, self.response(task))
        normalized = [txs.normalise_row(task, row) for row in rows]
        evidence = {'transaction_hash': self.tx_hash, 'reason': 'custody_missing_receipt',
                    'expected_block_hash': rows[0]['blockHash'], 'expected_to': rows[0]['to']}
        for replay in (rows, normalized):
            checked = txs.validate_ticket_rows([evidence], task, replay)
            self.assertEqual(checked['validated_ticket_count'], 1)
            with self.assertRaises(ValueError):
                txs.validate_ticket_rows([dict(evidence, expected_block_hash='0x' + 'ff' * 32)], task, replay)
        with self.assertRaises(ValueError): txs.validate_ticket_rows([evidence], task, [])
        self.assertEqual(task, before)

    def test_verified_evidence_queues_only_exact_native_headers(self):
        for kind in ('transaction', 'receipt'):
            task = self.task(kind)
            rows = txs.parse(task, self.response(task))
            for replay in (rows, [txs.normalise_row(task, rows[0])]):
                children = txs.related_tasks(task, replay)
                self.assertEqual(len(children), 1)
                child = children[0]
                self.assertEqual(child['dialect'], 'rpc_headers')
                self.assertEqual(child['service'], task['service'])
                self.assertEqual(child['blocks'], [{'number': int(rows[0]['blockNumber'], 16),
                                                    'hash': rows[0]['blockHash']}])
            bad = deepcopy(rows); bad[0]['blockHash'] = None
            with self.assertRaises(ValueError): txs.related_tasks(task, bad)

    def test_conflicting_ticket_anchors_are_not_discarded(self):
        one = {'transaction_hash': self.tx_hash, 'reason': 'setting_write_confirmation', 'expected_block_number': 1}
        with self.assertRaises(ValueError): txs.tasks(self.config, [one, dict(one, expected_block_number=2)])


if __name__ == '__main__': unittest.main()
