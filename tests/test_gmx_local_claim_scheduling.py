"""Bounded cash-evidence work shares the existing source executor fairly."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as driver
from gmx_local_parallel import run_services
from gmx_local_queue import WorkQueue, dispatch_page_budget, is_claim_receipt, priority
from gmx_local_store import Store


def claim(name='claim', service='rpc'):
    return {'id': name, 'service': service, 'protocol': 'shared', 'entity': 'transactionReceipts',
            'source_module': 'gmx_local_transactions', 'dialect': 'rpc_transactions',
            'evidence_kind': 'receipt', 'evidence_tickets': [{'reason': 'claim_missing_receipt'}], 'priority': 14}


class ClaimScheduling(unittest.TestCase):
    def test_only_pure_claim_receipts_enter_separate_bulk_group_without_mutation(self):
        item = claim()
        original = deepcopy(item)
        self.assertTrue(is_claim_receipt(item))
        self.assertEqual(priority(item), 30)
        for changed in ({'evidence_kind': 'transaction'}, {'dialect': 'squid'}, {'evidence_tickets': []},
                        {'evidence_tickets': [{'reason': 'claim_missing_receipt'}, {'reason': 'custody_missing_receipt'}]}):
            self.assertFalse(is_claim_receipt({**item, **changed}))
            self.assertEqual(priority({**item, **changed}), 14)
        self.assertEqual(priority({**item, 'priority': 1}), 1)
        queue = WorkQueue([item])
        self.assertEqual(queue.services(), {'rpc'})
        with self.assertRaises(IndexError): queue.popleft({'rpc'})
        self.assertIs(queue.popleft(), item)
        self.assertFalse(queue)
        self.assertEqual(item, original)

    def test_large_history_backlogs_yield_to_claims_and_preserve_representative_allowance(self):
        representatives = [{'id': f'rep-{i:03}', 'priority': 14, 'service': 'rpc'} for i in range(30)]
        ordinary = [{'id': f'ordinary-{i:05}', 'priority': 30, 'service': 'rpc'} for i in range(1000)]
        accounting = [{'id': f'accounting-{i:05}', 'priority': 16, 'service': 'rpc',
                       'source_module': 'gmx_local_v2_accounting'} for i in range(1000)]
        claims = [claim(f'claim-{i}') for i in range(8)]
        tasks = [*representatives, *ordinary, *accounting, *claims]
        originals = deepcopy(tasks)
        q = WorkQueue(tasks, representative_batches_before_bulk=2)
        selected = [q.popleft()['id'] for _ in range(18)]
        self.assertEqual([selected[i] for i in (2, 5, 8, 11, 14, 17)],
                         ['ordinary-00000', 'accounting-00000', 'claim-0',
                          'ordinary-00001', 'accounting-00001', 'claim-1'])
        self.assertEqual(tasks, originals)

    def test_ineligible_claims_do_not_consume_bulk_turn_or_block_refilled_claims(self):
        old, fresh = claim('old'), claim('fresh')
        ordinary = {'id': 'ordinary', 'priority': 30, 'service': 'rpc'}
        q = WorkQueue([old, ordinary])
        self.assertIs(q.popleft(eligible=lambda t: t is not old), ordinary)
        q.append(fresh)
        self.assertIs(q.popleft(), fresh)
        self.assertEqual(q.last_bulk_group, {'rpc': 'claims'})

    def test_config_page_quantum_applies_to_serial_and_parallel_without_query_changes(self):
        config = {'id': 'settings', 'protocol': 'v2', 'entity': 'configWrites', 'table': 'risk_parameters',
                  'source_module': 'gmx_local_rules', 'dialect': 'rpc_logs', 'service': 'rpc', 'priority': 13}
        ordinary = {'id': 'history', 'protocol': 'v1', 'entity': 'vaultLogs', 'table': 'position_events',
                    'dialect': 'rpc_logs', 'service': 'rpc', 'priority': 30}
        originals = deepcopy([config, ordinary])
        for workers in (1, 2):
            with self.subTest(workers=workers), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / 'config.json').write_text(json.dumps({'data_root': folder, 'minimum_free_bytes': 0,
                    'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 100000000,
                    'parallel_service_workers': workers, 'automatic_account_expansion': False}))
                store = Store(root)
                budgets = []
                def runner(store, task, enqueue, budget):
                    budgets.append((task['id'], budget))
                    cp = {'status': 'complete', 'rows': 0, 'pages': []}
                    store.save_checkpoint(task, cp)
                    return cp, 0
                with store.lock(), patch.object(driver, 'run_logs', side_effect=runner):
                    driver.run(store, [config, ordinary])
                self.assertEqual(budgets, [('settings', 1), ('history', 8)])
        self.assertEqual([config, ordinary], originals)
        self.assertEqual(dispatch_page_budget({**config, 'source_module': 'another'}), 8)

    def test_auxiliary_refill_drains_workers_and_continues_without_primary_activity(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'config.json').write_text(json.dumps({'data_root': folder, 'minimum_free_bytes': 0,
                'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 100000000}))
            store = Store(root)
            tasks = [claim('first', 'rpc'), {'id': 'peer', 'service': 'peer', 'priority': 30}]
            states, known = {}, {t['id']: t for t in tasks}
            queue = WorkQueue(tasks)
            active, dirty, refills, completed = set(), [False], [], []
            barrier = threading.Barrier(2)
            def enqueue(task):
                known[task['id']] = task
                tasks.append(task)
                queue.append(task)
            def runner(store, task, enqueue, budget):
                with store.state_lock: active.add(task['id'])
                if task['id'] != 'refilled': barrier.wait(timeout=5)
                with store.state_lock:
                    active.remove(task['id'])
                    completed.append(task['id'])
                    if task['id'] == 'first': dirty[0] = True
                cp = {'status': 'complete', 'pages': [], 'rows': 0}
                store.save_checkpoint(task, cp)
                return cp, 0
            def refill():
                self.assertEqual(active, set())
                refills.append(True)
                enqueue(claim('refilled'))
                dirty[0] = False
            with store.lock():
                run_services(store, tasks, states, known, queue, enqueue,
                    SimpleNamespace(register=lambda *_: None), runner_for=lambda _: runner,
                    refresh_discovery=lambda: self.fail('No primary activity discovery needed'),
                    discovery_due=lambda *_: False, snapshot=lambda _: {'accepted_rows': 0,
                        'accepted_pages': 0, 'queue_counts': {}}, workers=2,
                    auxiliary_due=lambda: dirty[0], refresh_auxiliary=refill)
            self.assertEqual(refills, [True])
            self.assertEqual(set(completed), {'first', 'peer', 'refilled'})


if __name__ == '__main__':
    unittest.main()
