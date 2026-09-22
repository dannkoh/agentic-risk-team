"""Offline native audit regression and exact declarative accounting queries."""
from collections import Counter
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_v2 as v2
import gmx_local_v2_accounting as accounting
from gmx_local_store import graphql_payload, parquet_bytes

DATA = Path('/Users/daniel/Datasets/gmx-arbitrum')


@unittest.skipUnless((DATA / 'config.json').is_file(), 'Verified handoff fixture is unavailable')
class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = json.loads((DATA / 'config.json').read_text())
        self.config['v2_schema_path'] = str(DATA / 'manifests/schemas/v2-preflight/schema.json.gz')
        self.config['data_root'] = self.tmp.name
        self.reference = Path(self.config['reference_root'])
        self.config['study_end_exclusive_utc'] = '2023-08-31T00:00:00Z'
        self.config['followup_end_exclusive_utc'] = '2023-09-01T00:00:00Z'
        self.followup = v2._epoch(self.config['followup_end_exclusive_utc'])
        bound = Path(self.tmp.name) / f'checkpoints/blocks/{self.followup}.json'
        bound.parent.mkdir(parents=True)
        bound.write_text(json.dumps({'timestamp': self.followup, 'block': 25001}))
        self.account = '0xD0FA2ebEAc5E1B5876ce2754100E9009Fc0bD4fc'

    def tearDown(self): self.tmp.cleanup()

    def test_account_queries_are_bounded_and_do_not_exclude_other_markets(self):
        tasks = accounting.account_tasks(self.config, [self.account, self.account.lower()])
        graph = [t for t in tasks if t['dialect'] == 'squid']
        self.assertEqual(Counter(t['entity'] for t in graph),
            {'claimActions': 3, 'multichainFundingSendEvents': 3, 'multichainSamechainFundingEvents': 3})
        for task in graph:
            self.assertEqual(set(task['where']), {'account_in', 'timestamp_gte', 'timestamp_lt'})
            self.assertEqual(set(task['where']['account_in']), {self.account, self.account.lower()})
            query = graphql_payload(task, 'previous')['query']
            self.assertIn('id_gt:"previous"', query)
            self.assertIn('totalCount', query)
            self.assertEqual(task['source_module'], accounting.MODULE)
        native = [t for t in tasks if t['dialect'] == 'rpc_logs']
        self.assertEqual(len(native), 6)
        for task in native:
            self.assertEqual(len(task['topics'][-1]), 1)  # canonical address topics
            self.assertIsNone(task['topics'][1])  # retain newer named events at this address

    def test_funding_receives_use_verified_ids_and_keep_unknown_delivery(self):
        send = accounting._graph_task(self.config, 'multichainFundingSendEvents', {'account_in': [self.account]},
                                       v2._epoch('2023-07-01T00:00:00Z'), self.followup)
        native = json.loads((self.reference / accounting.SOURCE_FILES[5]).read_text())['rows']
        receives = json.loads((self.reference / accounting.SOURCE_FILES[6]).read_text())['data']['rows']
        related = accounting.related_tasks(send, native)
        self.assertEqual(len(related), 1)
        task = related[0]
        self.assertEqual(set(task['where']['id_in']), {r['id'] for r in receives})
        self.assertIsNone(task['start'])
        self.assertIsNone(task['time_field'])
        row = deepcopy(receives[0])
        row.update(isDeliveryError=None, deliveredTimestamp=None, receivedAmount=str(2 ** 255 + 7))
        result = accounting.normalise_row(task, row)
        self.assertIsNone(result['isDeliveryError'])
        self.assertIsNone(result['delivered_before_followup'])
        self.assertEqual(result['receivedAmount'], str(2 ** 255 + 7))
        self.assertIsNone(result['source_timestamp_seconds'])
        self.assertIn('{page:', accounting.connection_payload(task)['query'])

    def test_all_retained_native_events_decode_and_serialize_exactly(self):
        import pyarrow.parquet as pq
        report = accounting.describe(self.config)
        self.assertEqual(report['native_logs_verified'], 388)
        self.assertEqual(report['funding_receive_join_ids_verified'], 97)
        self.assertEqual(set(accounting.ABI_SIGNATURES.values()), {2, 3, 4})
        task = accounting._native_task(self.config, 'accountingAddressEvents',
            [list(accounting.ABI_SIGNATURES)], 0, self.followup)
        logs = [log for receipt in json.loads((self.reference / accounting.SOURCE_FILES[3]).read_text())
                for log in receipt['logs'] if log['address'].lower() == accounting.EMITTER]
        rows = []
        for log in logs:
            block = int(log['blockNumber'], 16)
            accounting.validate_logs(task, [log], block, block + 1)
            row = accounting.normalize_log(task, log)
            self.assertIsNone(row['timestamp'])
            self.assertEqual(row['blockNumber_hex'], log['blockNumber'])
            self.assertEqual(row['blockNumber'], block)
            self.assertEqual(json.loads(row['event_fields_raw_json']), accounting.decode_event(log)['items'])
            rows.append(row)
        body = parquet_bytes(rows)
        decoded = pq.read_table(io.BytesIO(body)).to_pylist()
        self.assertEqual(len(decoded), 388)
        for before, after in zip(rows, decoded):
            self.assertEqual(before['event_fields_raw_json'], after['event_fields_raw_json'])
            self.assertEqual(before['blockNumber'], after['blockNumber'])
        bad = deepcopy(logs[0]); bad['topics'][1] = '0x' + '00' * 32
        with self.assertRaisesRegex(ValueError, 'Event-name'): accounting.decode_event(bad)

    def test_block_buckets_are_page_independent_deduplicated_and_frozen(self):
        a = accounting.block_tasks(self.config, [{'block': 11000}, {'block': '12000'}, {'blockNumber': '0x5dc0'}])
        b = accounting.block_tasks(self.config, [{'block': 15000}, {'block': 25000}])
        self.assertEqual([t['id'] for t in a], [t['id'] for t in b])
        self.assertEqual([(t['from_block'], t['to_block_exclusive']) for t in a], [(10000, 20000), (20000, 25001)])
        self.assertEqual(a[0]['initial_block_span'], 10000)
        self.assertNotIn(accounting.hexhash(b'PositionIncrease'), a[0]['topics'][1])
        self.assertEqual(accounting.related_tasks(a[0], [{'block': 12000}]), [])
        for invalid in (True, -1, '1.0', '+1', 1.5, 25001):
            with self.assertRaises(ValueError): accounting.block_tasks(self.config, [{'block': invalid}])

    def test_claim_normalization_reuses_existing_source_identity_and_fields(self):
        task = next(t for t in accounting.account_tasks(self.config, [self.account]) if t['entity'] == 'claimActions')
        row = {'id': 'claim', 'account': self.account, 'timestamp': task['start'],
               'eventName': 'ClaimFunding', 'amounts': [str(2 ** 255)], 'marketAddresses': [],
               'tokenAddresses': [], 'tokenPrices': [], 'isLongOrders': [], 'transactionHash': '0x' + '11' * 32}
        self.assertEqual(accounting.normalise_row(task, row), v2.normalise_row(task, row))
        self.assertEqual(accounting.normalise_row(task, row)['source_identity'], '42161:v2:claimActions:claim')


if __name__ == '__main__': unittest.main()
