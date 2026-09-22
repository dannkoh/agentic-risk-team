"""Automatic queue-drain discovery adopts durable tasks without journalling twice."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as collector
import gmx_local_expand as expansion


def task(identifier, *, scope='decision_market_study', rows=3):
    return {'id': identifier, 'protocol': 'v2', 'entity': 'positionChanges',
            'scope': scope, 'dialect': 'squid', 'service': 'mock-public-source',
            'url': 'https://example.invalid/graphql', 'root_field': 'positionChanges',
            'fields': ['id', 'timestamp'], 'where': {'timestamp_gte': 100, 'timestamp_lt': 200},
            'order_by': 'id_ASC', 'time_field': 'timestamp', 'start': 100, 'end': 200,
            'priority': 10 if scope.startswith('decision_') else 40, 'fixture_rows': rows}


class MemoryStore:
    def __init__(self, root, initial):
        self.root = root
        self.initial = deepcopy(initial)
        self.config = {'automatic_account_expansion': True}
        self.offline = False
        self.service_retry_at = {}
        self.journal = []
        self.saves = []

    def checkpoint_path(self, task):
        return 'checkpoints/' + task['id'] + '.json'

    def append(self, path, value):
        if path != 'manifests/related-tasks.jsonl':
            raise AssertionError('Unexpected journal mutation')
        self.journal.append(deepcopy(value))

    def save(self, path, value):
        self.saves.append((path, deepcopy(value)))

    def load_tasks(self):
        return list({value['id']: value for value in self.initial + self.journal}.values())


class RunExpansionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.primary = task('primary')
        self.startup = task('startup-account', scope='cohort_full_history_study', rows=2)
        self.drain = task('drain-account', scope='cohort_full_history_study', rows=1)
        self.store = MemoryStore(self.root, [self.primary])

    def tearDown(self):
        self.tmp.cleanup()

    def mocks(self, expand, runner):
        stack = ExitStack()
        stack.enter_context(patch.object(expansion, 'expand', side_effect=expand))
        stack.enter_context(patch.object(collector, 'load_tasks', side_effect=lambda store: store.load_tasks()))
        stack.enter_context(patch.object(collector, 'run_graphql', side_effect=runner))
        stack.enter_context(patch.object(collector, 'progress', return_value={}))
        # Zero elapsed time proves queue drain does not require the 900-second or
        # 50K-row periodic threshold. No real waiting or transport is allowed.
        stack.enter_context(patch.object(collector.time, 'monotonic', return_value=0))
        stack.enter_context(patch.object(collector.time, 'sleep', side_effect=AssertionError('Unexpected wait')))
        stack.enter_context(patch('urllib.request.urlopen', side_effect=AssertionError('Unexpected network')))
        stack.enter_context(redirect_stdout(io.StringIO()))
        return stack

    def test_queue_drain_adopts_already_journalled_accounts_exactly_once(self):
        executed, expansion_snapshots = [], []
        def expand(store, tasks):
            expansion_snapshots.append(list(executed))
            new = self.startup if len(expansion_snapshots) == 1 else self.drain if len(expansion_snapshots) == 2 else None
            if new is not None:
                # This is the expander's durable append. The runner must adopt
                # it directly, not enqueue it through another journal append.
                store.append('manifests/related-tasks.jsonl', new)
            return {'canonical_accounts': 2, 'account_tasks_newly_journalled': int(new is not None),
                    'shared_tasks_newly_journalled': 0}
        def runner(store, current, enqueue, page_budget):
            self.assertEqual(page_budget, 8)
            executed.append(current['id'])
            # Rediscovering a task that was already adopted also cannot duplicate
            # its durable journal entry or scheduled execution.
            enqueue(self.startup)
            return {'task_id': current['id'], 'status': 'complete',
                    'rows': current['fixture_rows'], 'pages': []}, 1
        with self.mocks(expand, runner):
            pages, chunks = collector.run(self.store, [self.primary])
        self.assertEqual(executed, ['primary', 'startup-account', 'drain-account'])
        self.assertEqual(expansion_snapshots, [[], ['primary', 'startup-account'],
                                              ['primary', 'startup-account', 'drain-account']])
        self.assertEqual([value['id'] for value in self.store.journal], ['startup-account', 'drain-account'])
        self.assertEqual((pages, chunks), (3, 3))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_queue_drain_without_new_rows_does_not_repeat_expansion(self):
        calls = []
        def expand(*args):
            calls.append(True)
            return {'canonical_accounts': 0, 'account_tasks_newly_journalled': 0, 'shared_tasks_newly_journalled': 0}
        def runner(store, current, enqueue, page_budget):
            return {'task_id': current['id'], 'status': 'complete', 'rows': 0, 'pages': []}, 1
        with self.mocks(expand, runner):
            collector.run(self.store, [self.primary])
        self.assertEqual(len(calls), 1)
        self.assertFalse(self.store.journal)

    def test_bounded_filtered_and_offline_runs_do_not_auto_expand(self):
        cases = [({'max_pages': 1}, False, True), ({'max_chunks': 1}, False, True),
                 ({'entities': ['positionChanges']}, False, True), ({'versions': ['v2']}, False, True),
                 ({}, True, True), ({}, False, False)]
        for kwargs, offline, enabled in cases:
            with self.subTest(kwargs=kwargs, offline=offline, enabled=enabled):
                self.store.offline = offline
                self.store.config['automatic_account_expansion'] = enabled
                def runner(store, current, enqueue, page_budget):
                    return {'task_id': current['id'], 'status': 'complete', 'rows': 3, 'pages': []}, 1
                with self.mocks(lambda *_: self.fail('Unexpected automatic expansion'), runner):
                    collector.run(self.store, [self.primary], **kwargs)
        self.assertFalse(self.store.journal)


if __name__ == '__main__':
    unittest.main()
