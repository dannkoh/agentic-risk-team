"""Finite input-family fairness without changing source identities or pacing."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_local_queue import WorkQueue, representative_family


def task(family, index=0, service='rpc', **extra):
    fields = {
        'configuration': {'priority': 13, 'source_module': 'gmx_local_rules', 'entity': 'configWrites'},
        'transactions': {'priority': 14, 'dialect': 'rpc_transactions'},
        'headers': {'priority': 15, 'dialect': 'rpc_headers'},
        'other': {'priority': 16},
        'ordinary': {'priority': 30},
        'accounting': {'priority': 16, 'source_module': 'gmx_local_v2_accounting'},
    }[family]
    return {'id': f'{service}-{family}-{index:06}', 'service': service, **fields, **extra}


class RepresentativeFamilyTests(unittest.TestCase):
    def test_large_backlogs_do_not_delay_expired_configuration_retry(self):
        config = task('configuration')
        backlog = [task(family, n) for family in ('transactions', 'headers') for n in range(20000)]
        ordinary, accounting = task('ordinary'), task('accounting')
        q = WorkQueue([config, *backlog, task('other'), ordinary, accounting],
                      representative_batches_before_bulk=2)
        now, delayed = [100], []

        def eligible(t):
            if t is config and now[0] < 101:
                delayed.append(t)
                return False
            return True

        first = q.popleft(eligible=eligible)
        self.assertEqual(representative_family(first), 'transactions')
        now[0] = 101
        self.assertEqual(delayed, [config])
        q.append(delayed.pop())
        selected = []
        for _ in range(5):
            current = q.popleft(eligible=eligible)
            selected.append(current)
            q.append(current)
        # All four ready families receive a turn within four representative
        # dispatches, despite the 40,000-task dependency backlog.
        self.assertEqual([representative_family(t) for t in [first, *selected]
                          if t['priority'] < 20 and t is not accounting][:4],
                         ['transactions', 'headers', 'other', 'configuration'])
        self.assertEqual([t for t in selected if t in (ordinary, accounting)], [ordinary, accounting])

    def test_rotation_preserves_two_to_one_and_bulk_group_alternation(self):
        tasks = [task(family) for family in ('configuration', 'transactions', 'headers', 'other',
                                           'ordinary', 'accounting')]
        original = deepcopy(tasks)
        q = WorkQueue(tasks, representative_batches_before_bulk=2)
        representatives, bulk = [], []
        for index in range(24):
            before = dict(q.representative_last_dispatch)
            current = q.popleft(count_dispatch=False)
            self.assertEqual(q.representative_batches.get('rpc', 0), index % 3)
            if index % 3 == 2:
                bulk.append(current['id'])
            else:
                representatives.append(representative_family(current))
            # Selection alone leaves both counters and family recency intact.
            self.assertEqual(q.representative_last_dispatch, before)
            q.mark_dispatched(current)
            q.append(current)
        self.assertEqual(representatives, ['configuration', 'transactions', 'headers', 'other'] * 4)
        self.assertEqual(bulk, [tasks[4]['id'], tasks[5]['id']] * 4)
        self.assertEqual(tasks, original)

    def test_terminal_family_heads_do_not_consume_turns_or_block_bulk(self):
        skipped = [task('configuration', n) for n in range(100)]
        transaction, header, bulk = task('transactions'), task('headers'), task('ordinary')
        q = WorkQueue([*skipped, transaction, header, bulk], representative_batches_before_bulk=2)
        ready = lambda t: representative_family(t) != 'configuration'
        self.assertEqual(q.popleft(eligible=ready), transaction)
        self.assertEqual(q.popleft(eligible=ready), header)
        self.assertEqual(q.popleft(eligible=ready), bulk)
        self.assertNotIn(('rpc', 'configuration'), q.representative_last_dispatch)
        self.assertFalse(q)
        self.assertEqual(q.services(), set())

    def test_busy_service_and_urgent_work_leave_other_family_rotation_independent(self):
        rpc = [task(family) for family in ('configuration', 'transactions', 'headers')]
        squid = [task('other', n, service='squid') for n in range(2)]
        urgent = task('headers', 9, priority=2)
        q = WorkQueue([*rpc, *squid, urgent])
        self.assertEqual(q.popleft({'rpc'}), squid[0])
        self.assertNotIn(('rpc', 'configuration'), q.representative_last_dispatch)
        self.assertEqual(q.popleft(), urgent)
        self.assertEqual(q.representative_batches.get('rpc', 0), 0)
        self.assertEqual(q.popleft(), rpc[0])
        self.assertEqual(q.popleft({'rpc'}), squid[1])
        self.assertEqual(q.popleft(), rpc[1])
        self.assertEqual(q.popleft(), rpc[2])
        with self.assertRaises(IndexError):
            q.popleft()

    def test_unsubmitted_selection_does_not_advance_family_recency(self):
        config, tx = task('configuration'), task('transactions')
        q = WorkQueue([config, tx])
        self.assertIs(q.popleft(count_dispatch=False), config)
        self.assertEqual(q.representative_last_dispatch, {})
        self.assertEqual(q.representative_batches, {})
        q.append(config)
        self.assertIs(q.popleft(count_dispatch=False), tx)
        q.mark_dispatched(tx)
        q.append(tx)
        self.assertIs(q.popleft(), config)


if __name__ == '__main__':
    unittest.main()
