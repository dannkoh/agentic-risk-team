"""Durable-plan key reuse must never suppress missing or failed source queries."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_relations as relations
import gmx_local_v2 as v2


def task(keys, entity='orders', **changes):
    result = {'protocol': 'v2', 'dialect': 'squid', 'entity': entity, 'root_field': entity,
              'url': v2.ENDPOINT, 'fields': ['id', 'amount'], 'where': {relations.KEY_FILTERS[entity]: keys},
              'order_by': 'id_ASC', 'start': None, 'end': None, 'scope': 'related_order_key_records',
              'market_asset_map': {'market': 'BTC'}, 'page_size': 500}
    result.update(changes)
    result['id'] = relations.task_id(result)
    return result


class RelationRegistryTests(unittest.TestCase):
    def test_overlapping_completed_old_batches_reconcile(self):
        left, right = task(['a', 'b']), task(['b', 'c'])
        registry = relations.Registry([left, right], {left['id']: {'status': 'complete'}, right['id']: {'status': 'complete'}})
        proposal = task(['d', 'b', 'a', 'c', 'd'])
        prior = deepcopy(proposal)
        planned = registry.plan(proposal)
        self.assertEqual(planned['new_keys'], ['d'])
        self.assertEqual(planned['covered_keys'], ['a', 'b', 'c'])
        self.assertEqual(proposal, prior)
        residual = planned['task']
        self.assertEqual(residual['id'], 'v2:orders:' + v2._digest({'where': residual['where'], 'fields': residual['fields'], 'url': residual['url']}))
        self.assertEqual({k: v for k, v in residual.items() if k not in ('id', 'where')},
                         {k: v for k, v in proposal.items() if k not in ('id', 'where')})
        # Planning does not reserve. A lost/failed journal write can safely retry.
        self.assertEqual(registry.residual(proposal), residual)
        registry.register(residual)
        self.assertIsNone(registry.residual(proposal))

    def test_failure_removes_only_its_coverage(self):
        left, right = task(['a', 'b']), task(['b', 'c'])
        registry = relations.Registry([left, right])
        registry.set_state(left['id'], {'status': 'validation_failed'})
        self.assertEqual(registry.plan(task(['a', 'b', 'c']))['new_keys'], ['a'])
        registry.set_state(right['id'], {'status': 'deferred', 'retry_at': None})
        self.assertEqual(registry.plan(task(['a', 'b', 'c']))['new_keys'], ['a', 'b', 'c'])
        registry.set_state(right['id'], {'status': 'deferred', 'retry_at': 1})
        self.assertEqual(registry.plan(task(['a', 'b', 'c']))['new_keys'], ['a'])

    def test_exact_keys_endpoint_predicate_and_field_coverage(self):
        old = task(['0xaB', 'long-prefix'])
        registry = relations.Registry([old])
        self.assertEqual(registry.plan(task(['0xab', 'prefix']))['new_keys'], ['0xab', 'prefix'])
        self.assertIsNotNone(registry.residual(task(['0xaB'], url='https://other.example/graphql')))
        self.assertIsNotNone(registry.residual(task(['0xaB'], where={'id_in': ['0xaB'], 'status_eq': 'Executed'})))
        self.assertIsNone(registry.residual(task(['0xaB'], fields=['id'])))
        self.assertIsNotNone(registry.residual(task(['0xaB'], fields=['id', 'amount', 'other'])))
        self.assertIsNotNone(registry.residual(task(['0xaB'], entity='swapInfos')))

    def test_all_supported_relationships_and_invalid_state(self):
        for entity in relations.KEY_FILTERS:
            with self.subTest(entity=entity):
                old = task(['a'], entity)
                registry = relations.Registry([old], {old['id']: {'status': 'validation_failed'}})
                self.assertEqual(registry.plan(task(['a', 'b'], entity))['new_keys'], ['a', 'b'])
                registry.register(old, {'status': 'complete'})
                self.assertEqual(registry.plan(task(['a', 'b'], entity))['new_keys'], ['b'])
        broken = task(['a']); broken['where']['id_in'] = ['b']
        with self.assertRaisesRegex(ValueError, 'ID disagrees'):
            relations.Registry([broken])


if __name__ == '__main__':
    unittest.main()
