"""Dated settings get a bounded turn without changing requests or cooldowns."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_local_queue import WorkQueue, bulk_family, dispatch_page_budget, priority


def settings(index=0, service='rpc', **extra):
    return {'id': f'config-{index}', 'source_module': 'gmx_local_rules',
            'entity': 'configWrites', 'dialect': 'rpc_logs', 'service': service,
            'priority': 33, 'start': 1690848000 + index, **extra}


class BulkConfigurationTests(unittest.TestCase):
    def test_large_ordinary_backlog_does_not_postpone_settings(self):
        ordinary = [{'id': f'old-{i:05}', 'priority': 30, 'service': 'rpc'} for i in range(10000)]
        config = settings(); original = deepcopy(config)
        q = WorkQueue([*ordinary, config])
        self.assertEqual(q.popleft(), ordinary[0])
        self.assertIs(q.popleft(), config)
        self.assertEqual(config, original)
        self.assertEqual(dispatch_page_budget(config), 1)

    def test_all_bulk_families_rotate_with_existing_two_to_one_budget(self):
        representatives = [{'id': f'r-{i}', 'priority': 15, 'service': 'rpc', 'dialect': 'rpc_headers'} for i in range(2)]
        ordinary = {'id': 'ordinary', 'priority': 30, 'service': 'rpc'}
        accounting = {'id': 'accounting', 'source_module': 'gmx_local_v2_accounting', 'service': 'rpc'}
        claims = {'id': 'claims', 'source_module': 'gmx_local_transactions', 'dialect': 'rpc_transactions',
                  'evidence_kind': 'receipt', 'evidence_tickets': [{'reason': 'claim_missing_receipt'}], 'service': 'rpc'}
        config = settings(); tasks = [*representatives, ordinary, config, accounting, claims]
        before = deepcopy(tasks); q = WorkQueue(tasks, representative_batches_before_bulk=2); observed = []
        for i in range(24):
            task = q.popleft(count_dispatch=False)
            self.assertEqual(q.representative_batches.get('rpc', 0), i % 3)
            if i % 3 == 2: observed.append(bulk_family(task))
            else: self.assertLess(priority(task), 20)
            q.mark_dispatched(task); q.append(task)
        self.assertEqual(observed, ['ordinary', 'configuration', 'accounting', 'claims'] * 2)
        self.assertEqual(tasks, before)

    def test_delayed_settings_removed_until_deadline_do_not_idle_service(self):
        config = settings(); rep = {'id': 'rep', 'priority': 15, 'service': 'rpc'}
        q = WorkQueue([config, rep], representative_batches_before_bulk=1); delayed = []
        def ready(task):
            if task is config: delayed.append(task); return False
            return True
        self.assertIs(q.popleft(eligible=ready), rep)
        self.assertFalse(q); self.assertEqual(delayed, [config])
        q.append(rep); q.append(delayed.pop())
        self.assertIs(q.popleft(), config)

    def test_terminal_heads_do_not_consume_turns_or_hide_following_settings(self):
        old, live = settings(0), settings(1)
        q = WorkQueue([old, live]); self.assertEqual(q.services(), {'rpc'})
        self.assertIs(q.popleft(eligible=lambda t: t is live, count_dispatch=False), live)
        self.assertEqual(q.last_bulk_group, {})
        q.mark_dispatched(live); self.assertEqual(q.last_bulk_group, {'rpc': 'configuration'})
        self.assertFalse(q); self.assertEqual(q.services(), set())

    def test_service_exclusion_does_not_change_other_service_fairness(self):
        rpc, other = settings(), settings(service='other')
        q = WorkQueue([rpc, other]); self.assertIs(q.popleft({'rpc'}), other)
        self.assertNotIn('rpc', q.last_bulk_group)
        with self.assertRaises(IndexError): q.popleft({'rpc'})
        self.assertIs(q.popleft(), rpc)

    def test_representative_and_urgent_settings_keep_original_tiers(self):
        bulk, rep, urgent = settings(), settings(1, priority=13), settings(2, priority=2)
        q = WorkQueue([bulk, rep, urgent], representative_batches_before_bulk=2)
        self.assertEqual([q.popleft()['id'] for _ in range(3)], [urgent['id'], rep['id'], bulk['id']])
        foreign = settings(source_module='unrelated')
        self.assertEqual(bulk_family(foreign), 'ordinary')


if __name__ == '__main__':
    unittest.main()
