"""Quantitative bounds and observed time stay distinct from completion claims."""
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_workload as workload


class Workload(unittest.TestCase):
    def test_conditional_backlog_excludes_split_parents_and_terminal_failures(self):
        result = {'snapshot_utc': workload.iso(3600), 'services': [
            {'service': 'a', 'status_pending': 2, 'status_active': 1, 'status_deferred': 1,
             'status_source_limited': 1, 'status_validation_failed': 1,
             'status_superseded_by_split': 1, 'outstanding_tasks_including_failed': 7},
            {'service': 'b', 'status_pending': 48, 'outstanding_tasks_including_failed': 48}],
            'request_windows': {'3600': {'services': [
                {'service': 'a', 'successful_responses_per_wall_hour': 2},
                {'service': 'b', 'successful_responses_per_wall_hour': 1}]}}}
        scenario = workload.conditional_backlog(result)
        first, second = scenario['services']
        self.assertEqual(first['pending_active_or_deferred_queries'], 4)
        self.assertEqual(first['terminal_unresolved_queries'], 2)
        self.assertEqual(first['superseded_parent_queries_excluded'], 1)
        self.assertAlmostEqual(first['conditional_days_for_pending_queries'], 1 / 12)
        self.assertEqual(second['conditional_days_for_pending_queries'], 2)
        self.assertTrue(scenario['services_run_in_parallel'])
        self.assertIsNone(scenario['full_job_eta_seconds'])
        self.assertFalse(scenario['recovery_guaranteed'])

    def test_missing_or_unusable_throughput_is_unknown_not_zero_duration(self):
        for rate in (None, 0, -1, True, float('nan'), float('inf')):
            result = {'snapshot_utc': workload.iso(3600), 'services': [
                {'service': 's', 'status_pending': 5, 'outstanding_tasks_including_failed': 5}],
                'request_windows': {'3600': {'services': [
                    {'service': 's', 'successful_responses_per_wall_hour': rate}]}}}
            row, = workload.conditional_backlog(result)['services']
            self.assertIsNone(row['conditional_days_for_pending_queries'])
            self.assertIsNone(row['successful_responses_per_wall_hour'])
        result['services'][0].update(status_pending=0, outstanding_tasks_including_failed=0)
        row, = workload.conditional_backlog(result)['services']
        self.assertEqual(row['status'], 'no_pending_queries')
        self.assertEqual(row['conditional_days_for_pending_queries'], 0)
        result['services'][0]['status_pending'] = 1
        with self.assertRaisesRegex(ValueError, 'Inconsistent outstanding'):
            workload.conditional_backlog(result)

    def test_request_windows_clip_intervals_and_deduplicate_finished_recovery(self):
        began = workload.iso(1500)
        start = {'event': 'started', 'attempt_id': 1, 'started_at_utc': began, 'service': 's',
                 'expected_raw_ref': 'raw/v2/orders/time=unknown/a.gz', 'request': {'query': '{page:ordersConnection(first:100){edges{node{id}}}}'}}
        finish = {'event': 'finished', 'attempt_id': 1, 'success': True, 'elapsed_seconds': 200, 'raw_ref': 'r'}
        failure = {'event': 'finished', 'attempt_id': 2, 'success': False, 'elapsed_seconds': 20, 'raw_ref': 'error'}
        second = {**start, 'attempt_id': 2, 'started_at_utc': workload.iso(1900)}
        unmatched = {**start, 'attempt_id': 3, 'started_at_utc': workload.iso(1950)}
        windows, attempts, missing = workload.request_windows([start, finish, finish, second, failure, unmatched], 2000, {'s'}, (400,))
        row, = windows['400']['services']
        self.assertEqual((row['successful_responses'], row['failed_responses']), (1, 1))
        self.assertEqual(row['measured_request_interval_seconds'], 120)
        self.assertEqual(row['unclassified_wall_seconds'], 280)
        self.assertIsNone(row['measured_idle_seconds'])
        self.assertIsNone(row['measured_historical_cooldown_seconds'])
        self.assertEqual(row['unfinished_attempts_started_in_window'], 1)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len(missing), 1)
        self.assertEqual(attempts[0]['mode'], 'connection')

    def test_count_bound_subtracts_all_scope_occurrences_without_claiming_unique_completion(self):
        tasks = {entity: {'id': entity, 'protocol': 'v2', 'entity': entity, 'page_size': 500,
                          'dialect': 'squid', 'url': 'source', 'fields': ['id']} for entity in workload.PRIMARY}
        checkpoints = {entity: {'rows': 100} for entity in workload.PRIMARY}
        caps = {workload.identity_hash({k: t.get(k) for k in ('url', 'entity', 'fields', 'dialect')}): 250 for t in tasks.values()}
        rows = [{'entity': entity, 'asset': 'BTC', 'start': 1, 'end': 2, 'filter_signature': 'a', 'indexed_rows': 1001} for entity in workload.PRIMARY]
        result = workload.primary_bounds({'monthly_strata': rows + rows, 'missing_counts': []}, tasks, checkpoints, caps, 1)
        self.assertEqual(result['distinct_count_strata'], 2)
        self.assertEqual(result['remaining_data_requests_lower_bound'], 8)
        self.assertTrue(all(row['remaining_primary_rows_lower_bound'] == 901 for row in result['entities']))
        self.assertIsNone(result['full_job_eta_seconds'])
        conflict = {**rows[0], 'indexed_rows': 999}
        unknown = workload.primary_bounds({'monthly_strata': rows + [conflict]}, tasks, checkpoints, caps, 1)
        self.assertEqual(unknown['status'], 'unknown_missing_or_conflicting_count_inventory')
        missing_entity = workload.primary_bounds({'monthly_strata': rows[:1]}, tasks, checkpoints, caps, 1)
        self.assertEqual(missing_entity['status'], 'unknown_missing_or_conflicting_count_inventory')

    def test_offline_snapshot_detects_legacy_high_tier_and_retains_partial_tail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'checkpoints/chunks').mkdir(parents=True)
            (root / 'manifests').mkdir()
            task = {'id': 'legacy', 'protocol': 'v2', 'entity': 'positionChanges', 'service': 'gmx-squid',
                    'scope': 'cohort_full_history_study', 'priority': 15, 'dialect': 'squid'}
            added = {**task, 'id': 'added', 'entity': 'claimActions', 'priority': 16, 'source_module': 'gmx_local_v2_accounting'}
            (root / 'checkpoints/inventory.json').write_text(json.dumps([task, added]))
            (root / 'manifests/related-tasks.jsonl').write_bytes(b'{"id":"unfinished')
            with patch.object(socket.socket, 'connect', side_effect=AssertionError('No network')):
                result = workload.report(root, now=2000)
            service, = result['services']
            self.assertEqual(service['legacy_high_priority_full_account_history_tasks'], 1)
            self.assertEqual(service['additional_accounting_high_priority_tasks'], 0)
            self.assertEqual(service['tier1_outstanding_tasks'], 1)
            self.assertEqual(service['bulk_outstanding_tasks'], 1)
            self.assertTrue(result['partial_task_journal_tail_ignored'])
            self.assertIsNone(result['full_job_eta_seconds'])
            with self.assertRaisesRegex(ValueError, 'outside the acquisition'):
                workload.write_report(result, root / 'reports')
            self.assertFalse((root / 'reports').exists())


if __name__ == '__main__':
    unittest.main()
