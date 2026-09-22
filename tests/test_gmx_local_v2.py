"""Focused offline checks for extraction boundaries and exact source semantics."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_v2 as v2


def fixture_schema():
    scalar = lambda name: {'kind': 'SCALAR', 'name': name, 'ofType': None}
    entities = {
        'tradeActions': ('TradeAction', {'id': 'String', 'orderKey': 'String', 'timestamp': 'Int',
            'account': 'String', 'marketAddress': 'String', 'sizeDeltaUsd': 'BigInt'},
            ['marketAddress_in', 'timestamp_gte', 'timestamp_lt']),
        'positionChanges': ('PositionChange', {'id': 'String', 'orderKey': 'String', 'timestamp': 'Int',
            'account': 'String', 'market': 'String', 'sizeInUsd': 'BigInt'},
            ['market_in', 'timestamp_gte', 'timestamp_lt']),
        'orders': ('Order', {'id': 'String', 'account': 'String', 'sizeDeltaUsd': 'BigInt'}, ['id_in']),
        'positionFeesEntities': ('PositionFeesEntity', {'id': 'String', 'orderKey': 'String',
            'type': 'String', 'fundingFeeAmount': 'BigInt'}, ['orderKey_in']),
        'swapInfos': ('SwapInfo', {'id': 'String', 'orderKey': 'String', 'transactionHash': 'String'}, ['orderKey_in']),
        'swapFeesInfos': ('SwapFeesInfo', {'id': 'String', 'transactionHash': 'String'}, ['transactionHash_in']),
        'claimActions': ('ClaimAction', {'id': 'String', 'timestamp': 'Int'},
            ['marketAddresses_containsAny', 'timestamp_gte', 'timestamp_lt']),
        'prices': ('Price', {'id': 'String', 'token': 'String', 'timestamp': 'Int', 'snapshotTimestamp': 'Int',
            'isSnapshot': 'Boolean', 'type': 'String', 'minPrice': 'BigInt'},
            ['token_in', 'type_eq', 'isSnapshot_eq', 'snapshotTimestamp_gte', 'snapshotTimestamp_lt']),
        'fundingRateSnapshots': ('FundingRateSnapshot', {'id': 'String', 'snapshotTimestamp': 'Int'},
            ['marketAddress_in', 'snapshotTimestamp_gte', 'snapshotTimestamp_lt']),
        'fundingBalanceOiSnapshots': ('FundingBalanceOiSnapshot', {'id': 'String', 'snapshotTimestamp': 'Int'},
            ['marketAddress_in', 'snapshotTimestamp_gte', 'snapshotTimestamp_lt']),
        'borrowingRateSnapshots': ('BorrowingRateSnapshot', {'id': 'String', 'snapshotTimestamp': 'Int'},
            ['address_in', 'entityType_eq', 'snapshotTimestamp_gte', 'snapshotTimestamp_lt']),
        'markets': ('Market', {'id': 'String'}, []),
        'marketInfos': ('MarketInfo', {'id': 'String'}, ['marketTokenAddress_in']),
    }
    types = [{'name': 'Query', 'fields': [{'name': field} for entity in entities
                                         for field in (entity, entity + 'Connection')]}]
    for _, (typename, fields, filters) in entities.items():
        types.extend([
            {'name': typename, 'fields': [{'name': name, 'type': scalar(kind)} for name, kind in fields.items()]},
            {'name': typename + 'WhereInput', 'inputFields': [{'name': name} for name in ['id_gt'] + filters]},
            {'name': typename + 'OrderByInput', 'enumValues': [{'name': 'id_ASC'}]},
        ])
    return {'data': {'__schema': {'types': types}}}


class V2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        with gzip.open(self.path / 'schema.json.gz', 'wt') as stream:
            json.dump(fixture_schema(), stream)
        self.markets = [
            {'id': '0x' + '1' * 40, 'indexToken': '0x47904963fc8b2340414262125aF798B9655E58Cd',
             'longToken': '0x2f2a2543B76A4166549F7aaB2e75Bef0aefC5B0f', 'shortToken': '0x' + 'a' * 40},
            {'id': '0x' + '2' * 40, 'indexToken': '0x82aF49447D8a07e3bd95BD0d56f35241523fBab1',
             'longToken': '0x82aF49447D8a07e3bd95BD0d56f35241523fBab1', 'shortToken': '0x' + 'a' * 40},
            # Same WBTC collateral does not make this an eligible BTC index market.
            {'id': '0x' + '3' * 40, 'indexToken': '0x' + '4' * 40,
             'longToken': '0x2f2a2543B76A4166549F7aaB2e75Bef0aefC5B0f', 'shortToken': '0x' + 'a' * 40},
        ]
        with gzip.open(self.path / 'market-status.response.json.gz', 'wt') as stream:
            json.dump({'data': {'markets': self.markets}}, stream)
        self.config = {'chain_id': 42161, 'decision_assets': ['BTC', 'ETH'],
                       'study_start_utc': '2023-07-12T00:00:00Z',
                       'study_end_exclusive_utc': '2023-09-03T00:00:00Z',
                       'followup_end_exclusive_utc': '2023-09-04T00:00:00Z'}
        self.tasks = v2.initial_tasks(self.config, self.path)

    def tearDown(self):
        self.tmp.cleanup()
        v2._schema.cache_clear()

    def task(self, entity):
        return next(task for task in self.tasks if task['entity'] == entity)

    def test_full_daily_inventory_has_no_gaps_or_overlaps(self):
        for asset in ('BTC', 'ETH'):
            rows = sorted((task for task in self.tasks if task['entity'] == 'positionChanges'
                           and task['asset'] == asset), key=lambda task: task['start'])
            self.assertEqual(rows[0]['start'], v2._epoch('2023-07-13T00:00:00Z'))
            self.assertEqual(rows[-1]['end'], v2._epoch(self.config['followup_end_exclusive_utc']))
            self.assertTrue(all(left['end'] == right['start'] for left, right in zip(rows, rows[1:])))
            self.assertTrue(all(row['end'] - row['start'] == 86400 for row in rows))
        self.assertEqual(len(self.tasks), len({task['id'] for task in self.tasks}))
        self.assertEqual([task['id'] for task in self.tasks],
                         [task['id'] for task in v2.initial_tasks(self.config, self.path)])
        self.assertTrue(any(task['scope'] == 'decision_market_followup' for task in self.tasks))

    def test_index_identity_and_unlisted_historical_union(self):
        extra = dict(self.markets[0], id='0x' + '5' * 40, isListed=False)
        older = self.path / 'older.json'
        older.write_text(json.dumps({'data': {'markets': [extra]}}))
        config = dict(self.config, v2_historical_market_paths=[str(older)])
        tasks = v2.initial_tasks(config, self.path)
        btc = next(task for task in tasks if task['entity'] == 'positionChanges' and task['asset'] == 'BTC')
        self.assertEqual(set(btc['where']['market_in']), {'0x' + '1' * 40, '0x' + '5' * 40})
        self.assertNotIn('0x' + '3' * 40, btc['where']['market_in'])
        extra['indexToken'] = '0x' + '6' * 40
        extra['id'] = self.markets[0]['id']
        older.write_text(json.dumps({'data': {'markets': [extra]}}))
        with self.assertRaisesRegex(ValueError, 'mapping conflict'):
            v2.market_definitions(config, self.path)

    def test_related_batch_ids_ignore_input_order_and_have_no_fake_time(self):
        parent = self.task('positionChanges')
        rows = [{'orderKey': '0x' + format(i, '064x')} for i in range(201)]
        first = v2.related_tasks(parent, rows)
        second = v2.related_tasks(parent, list(reversed(rows)) + rows[:1])
        self.assertEqual(first, second)
        other_parent = dict(parent, id='another-page', start=parent['start'] + 86400, priority=99)
        self.assertEqual(first, v2.related_tasks(other_parent, rows))
        self.assertEqual(len(first), 9)
        self.assertTrue(all(task['start'] is None and task['end'] is None
                            and task['time_field'] is None for task in first))
        self.assertTrue(all(len(next(iter(task['where'].values()))) <= 100 for task in first))

    def test_swap_fees_use_transaction_scope_without_order_allocation(self):
        swap = next(task for task in v2.related_tasks(self.task('positionChanges'), [{'orderKey': 'key'}])
                    if task['entity'] == 'swapInfos')
        fee_tasks = v2.related_tasks(swap, [{'id': 'swap1', 'transactionHash': '0xabc'},
                                          {'id': 'swap2', 'transactionHash': '0xabc'}])
        self.assertEqual(len(fee_tasks), 1)
        self.assertEqual(fee_tasks[0]['where'], {'transactionHash_in': ['0xabc']})
        self.assertIn('not_allocated_to_orders', fee_tasks[0]['scope'])
        self.assertIsNone(fee_tasks[0]['time_field'])

    def test_exact_uint256_signed_values_nulls_and_unknown_ordering(self):
        task = self.task('positionChanges')
        row = {'id': '0xabc:19', 'account': '0xAbCd', 'market': self.markets[0]['id'],
               'timestamp': task['start'], 'sizeInUsd': str(2 ** 256 - 1), 'nullableFee': None}
        out = v2.normalise_row(task, row)
        self.assertEqual(out['sizeInUsd'], str(2 ** 256 - 1))
        self.assertIsNone(out['nullableFee'])
        self.assertIsNone(out['log_index'])
        self.assertEqual(out['account'], '0xAbCd')
        self.assertEqual(out['account_canonical'], '0xabcd')
        self.assertEqual(out['decision_asset'], 'BTC')
        self.assertEqual(out['source_timestamp_seconds'], task['start'])
        bad = dict(row, sizeInUsd=1.5)
        with self.assertRaises(ValueError):
            v2.normalise_row(task, bad)
        with self.assertRaises(ValueError):
            v2.normalise_row(task, dict(row, timestamp=task['end']))

    def test_price_snapshot_keeps_observation_and_boundary_distinct(self):
        task = self.task('prices')
        row = {'id': 'snapshot', 'timestamp': task['start'] - 66,
               'snapshotTimestamp': task['start'], 'isSnapshot': True, 'type': 'v2',
               'token': self.markets[1]['indexToken'], 'minPrice': '-123'}
        out = v2.normalise_row(task, row)
        self.assertEqual(out['snapshot_observation_age_seconds'], 66)
        self.assertEqual(out['source_timestamp_seconds'], task['start'] - 66)
        self.assertEqual(out['source_snapshot_timestamp_seconds'], task['start'])
        self.assertEqual(out['minPrice'], '-123')
        self.assertEqual(task['where']['type_eq'], {'__enum__': 'v2'})
        with self.assertRaises(ValueError):
            v2.normalise_row(task, dict(row, isSnapshot=False))

    def test_untimed_order_time_remains_unknown(self):
        related = v2.related_tasks(self.task('positionChanges'), [{'orderKey': 'key'}])
        task = next(task for task in related if task['entity'] == 'orders')
        out = v2.normalise_row(task, {'id': 'key', 'account': '0xAb', 'sizeDeltaUsd': None})
        self.assertIsNone(out['source_timestamp_seconds'])
        self.assertIsNone(out['source_snapshot_timestamp_seconds'])
        self.assertIsNone(out['sizeDeltaUsd'])

    def test_invalid_fixed_bound_and_removed_filter_fail_before_network(self):
        with self.assertRaises(ValueError):
            v2.initial_tasks(dict(self.config, followup_end_exclusive_utc='2023-09-04T12:00:00Z'), self.path)
        task = deepcopy(self.task('positionChanges'))
        task['where']['inventedTimestamp_lt'] = 10
        with self.assertRaises(ValueError):
            v2.validate_task(task, self.path)


if __name__ == '__main__':
    unittest.main()
