from pathlib import Path
from copy import deepcopy
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_local_queue import WorkQueue, priority


class QueueTests(unittest.TestCase):
    def test_only_dispatched_batches_change_fairness_state(self):
        representative = {'id': 'representative', 'priority': 15, 'service': 'squid'}
        bulk = {'id': 'bulk', 'priority': 30, 'service': 'squid'}
        queue = WorkQueue([representative, bulk], representative_batches_before_bulk=1)
        self.assertEqual(queue.popleft(count_dispatch=False), representative)
        self.assertEqual(queue.representative_batches, {})
        queue.mark_dispatched(representative)
        queue.append(representative)
        self.assertEqual(queue.popleft(count_dispatch=False), bulk)
        self.assertEqual(queue.representative_batches, {'squid': 1})
        self.assertEqual(queue.last_bulk_group, {})
        queue.mark_dispatched(bulk)
        self.assertEqual(queue.representative_batches, {'squid': 0})
        self.assertEqual(queue.last_bulk_group, {'squid': 'ordinary'})

    def test_skipped_entries_do_not_reset_or_consume_representative_allowance(self):
        representatives = [{'id': f'r-{i}', 'priority': 15, 'service': 'squid'} for i in range(8)]
        skipped = [{'id': f'done-{i}', 'priority': p, 'service': 'squid'}
                   for p in (15, 30) for i in range(50)]
        primary = {'id': 'primary', 'priority': 30, 'service': 'squid'}
        accounting = {'id': 'accounting', 'priority': 16, 'service': 'squid',
                      'source_module': 'gmx_local_v2_accounting'}
        tasks = [*representatives, *skipped, primary, accounting]
        original = deepcopy(tasks)
        queue = WorkQueue(tasks, representative_batches_before_bulk=2)
        selected = []
        for _ in range(6):
            task = queue.popleft(eligible=lambda t: not t['id'].startswith('done-'), count_dispatch=False)
            selected.append(task['id'])
            queue.mark_dispatched(task)
        self.assertEqual(selected, ['r-0', 'r-1', 'primary', 'r-2', 'r-3', 'accounting'])
        self.assertEqual(tasks, original)

    def test_future_bulk_does_not_idle_service_and_wins_after_its_deadline(self):
        representatives = [{'id': f'r-{i}', 'priority': 15, 'service': 'squid'} for i in range(6)]
        bulk = {'id': 'bulk', 'priority': 30, 'service': 'squid'}
        queue = WorkQueue([*representatives, bulk], representative_batches_before_bulk=2)
        now, delayed = [100], []
        def eligible(task):
            if task is bulk and now[0] < 103:
                delayed.append(task)
                return False
            return True
        for expected in ('r-0', 'r-1', 'r-2'):
            task = queue.popleft(eligible=eligible, count_dispatch=False)
            self.assertEqual(task['id'], expected)
            queue.mark_dispatched(task)
            now[0] += 1
        self.assertEqual(delayed, [bulk])
        queue.append(delayed.pop())
        self.assertEqual(queue.popleft(eligible=eligible), bulk)

    def test_relationship_backlog_yields_bounded_batches_to_bulk_per_service(self):
        relations = [{'id': str(i), 'priority': 15, 'service': 'squid'} for i in range(50)]
        primary = {'id': 'primary', 'priority': 30, 'service': 'squid'}
        header = {'id': 'header', 'priority': 0, 'service': 'rpc'}
        queue = WorkQueue([*relations, primary, header], representative_batches_before_bulk=2)
        self.assertEqual(queue.popleft(), header)
        for _ in range(3):
            self.assertEqual(queue.popleft()['priority'], 15)
            self.assertEqual(queue.popleft()['priority'], 15)
            self.assertEqual(queue.popleft(), primary)
            queue.append(primary)
        with self.assertRaises(IndexError): queue.popleft({'squid'})
        # The cap never idles a service when no bulk is ready there.
        high_only = WorkQueue(relations, representative_batches_before_bulk=1)
        self.assertEqual(len([high_only.popleft() for _ in relations]), len(relations))

    def test_busy_representative_yields_to_shared_but_stays_before_bulk(self):
        primary = {'id': 'primary', 'priority': 10}
        shared = {'id': 'shared', 'priority': 11}
        bulk = {'id': 'bulk', 'priority': 30}
        queue = WorkQueue([bulk, shared, primary])
        self.assertEqual(queue.popleft(), primary)
        queue.append(primary)
        self.assertEqual(queue.popleft(), shared)
        self.assertEqual(queue.popleft(), primary)
        self.assertEqual(queue.popleft(), bulk)
        self.assertFalse(queue)

    def test_new_dependency_precedes_bulk_without_preempting_ready_sample(self):
        primary = {'id': 'primary', 'priority': 10}
        relation = {'id': 'relation', 'priority': 15}
        queue = WorkQueue([{'id': 'bulk', 'priority': 40}, primary])
        queue.append(relation)
        self.assertEqual(queue.popleft(), primary)
        self.assertEqual(queue.popleft(), relation)

    def test_legacy_carry_in_is_prioritized_without_changing_task(self):
        anchor = {'id': 'anchor', 'protocol': 'v1', 'from_block': 0}
        queue = WorkQueue([{'id': 'bulk', 'protocol': 'v1'}, anchor])
        self.assertEqual(queue.popleft(), anchor)
        self.assertNotIn('priority', anchor)

    def test_accounting_backlog_alternates_with_primary_on_same_service(self):
        primary = {'id': 'primary', 'priority': 30, 'service': 'rpc', 'start': 1700000000}
        accounting = [{'id': f'accounting-{i:05}', 'source_module': 'gmx_local_v2_accounting',
                       'priority': 14, 'service': 'rpc', 'start': 0,
                       'scope': 'observed_activity_bucket_named_accounting_events_not_order_allocated'}
                      for i in range(16000)]
        originals = deepcopy([primary, *accounting])
        queue = WorkQueue([*accounting, primary])
        for _ in range(4):
            self.assertEqual(queue.popleft(), primary)
            queue.append(primary)
            task = queue.popleft()
            self.assertEqual(task['source_module'], 'gmx_local_v2_accounting')
            queue.append(task)
        self.assertEqual([primary, *accounting], originals)

    def test_accounting_demotion_preserves_headers_representatives_and_links(self):
        header = {'id': 'header', 'priority': 0, 'service': 'rpc'}
        representative = {'id': 'sample', 'priority': 10, 'service': 'squid'}
        receive = {'id': 'receive', 'source_module': 'gmx_local_v2_accounting', 'priority': 16,
                   'entity': 'multichainFundingReceiveEvents', 'dialect': 'squid',
                   'where': {'id_in': ['funding-id']}, 'time_field': None, 'service': 'squid'}
        monthly = {'id': 'monthly', 'source_module': 'gmx_local_v2_accounting', 'priority': 16,
                   'scope': 'cohort_accounting_history', 'service': 'squid'}
        original = deepcopy([header, representative, receive, monthly])
        queue = WorkQueue([monthly, receive, representative, header])
        self.assertEqual([queue.popleft()['id'] for _ in range(4)], ['header', 'sample', 'receive', 'monthly'])
        self.assertEqual([header, representative, receive, monthly], original)
        self.assertEqual(priority(monthly), 30)

    def test_only_explicit_bounded_accounting_pilots_keep_high_priority(self):
        pilot = {'id': 'pilot', 'source_module': 'gmx_local_v2_accounting', 'priority': 13,
                 'scope': 'bounded_extension_live_pilot', 'dialect': 'rpc_logs',
                 'from_block': 12000, 'to_block_exclusive': 12001}
        self.assertEqual(priority(pilot), 13)
        self.assertEqual(priority({**pilot, 'to_block_exclusive': 30000}), 30)
        self.assertEqual(priority({**pilot, 'scope': 'candidate_emitter_accounting'}), 30)
        graph = {**pilot, 'dialect': 'squid', 'start': 100000, 'end': 186400}
        self.assertEqual(priority(graph), 13)
        self.assertEqual(priority({**graph, 'end': 186401}), 30)

    def test_excluded_services_and_queue_exhaustion_include_accounting_bulk(self):
        ordinary = {'id': 'ordinary', 'priority': 30, 'service': 'squid'}
        added = {'id': 'accounting', 'priority': 17, 'service': 'rpc',
                 'source_module': 'gmx_local_v2_accounting'}
        queue = WorkQueue([ordinary, added])
        self.assertEqual(queue.services(), {'rpc', 'squid'})
        self.assertEqual(queue.popleft({'squid'}), added)
        self.assertTrue(queue)
        self.assertEqual(queue.services(), {'squid'})
        with self.assertRaises(IndexError): queue.popleft({'squid'})
        self.assertEqual(queue.popleft(), ordinary)
        self.assertFalse(queue)
        self.assertEqual(queue.services(), set())


if __name__ == '__main__':
    unittest.main()
