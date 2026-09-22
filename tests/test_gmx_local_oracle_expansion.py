"""Offline token/time coverage regressions for growing account dependencies."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_expand as expansion
import gmx_local_oracles as oracles


class OracleExpansionTests(unittest.TestCase):
    def setUp(self):
        self.base = '0x' + '1' * 40
        self.other = '0x' + 'a' * 40
        self.unknown = '0x' + 'f' * 40
        self.config = {'chain_id': 42161, 'reference_root': '/unused-offline-fixture',
                       'study_start_utc': '2021-08-01T00:00:00Z',
                       'study_end_exclusive_utc': '2024-01-01T00:00:00Z',
                       'followup_end_exclusive_utc': '2024-02-01T00:00:00Z'}
        self.metadata = {
            self.base: {'address': self.base, 'symbol': 'BASE', 'token_decimals': 18},
            self.other: {'address': self.other, 'symbol': 'HISTORICAL', 'token_decimals': 6}}
        self.patches = [
            patch.object(oracles, 'requirements', return_value={
                'symbols': {'BASE': [self.metadata[self.base]]}, 'unresolved': []}),
            patch.object(oracles, '_tokens', return_value=self.metadata),
            patch.object(oracles, 'describe', side_effect=lambda config: {
                'sources': [], 'token_inventory': oracles.token_inventory(config)})]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()

    def test_exact_subset_preserves_default_tasks_config_and_unknown_scale(self):
        config_before = deepcopy(self.config)
        default_before = deepcopy(oracles.initial_tasks(self.config))
        selected = oracles.initial_tasks(self.config,
            token_addresses_only=[self.other.upper().replace('0X', '0x'), self.unknown])
        self.assertTrue(selected)
        for task in selected:
            self.assertEqual(set(task['tokens']), {self.other, self.unknown})
            self.assertEqual(len(task['topics'][2]), 2)
            self.assertEqual(task['tokens'][self.other]['token_decimals'], 6)
            self.assertIsNone(task['tokens'][self.unknown]['token_decimals'])
        self.assertEqual(oracles.initial_tasks(self.config), default_before)
        self.assertEqual(self.config, config_before)
        self.assertEqual(oracles.initial_tasks(self.config, token_addresses_only=[]), [])

    def test_growing_cohort_schedules_only_new_token_and_replay_is_empty(self):
        original = oracles.initial_tasks(self.config)
        original_before = deepcopy(original)
        first, report = expansion.oracle_dependency_tasks(
            self.config, original, [self.base, self.other])
        self.assertTrue(first)
        self.assertEqual({task['dependency_token'] for task in first}, {self.other})
        self.assertEqual(report['requested_start'], oracles._epoch('2023-07-01T00:00:00Z'))
        self.assertTrue(report['scheduled_coverage_is_not_extraction'])
        self.assertFalse(report['historical_contract_inventory_complete'])
        first_before = deepcopy(first)
        grown, report = expansion.oracle_dependency_tasks(
            self.config, original + first, [self.base, self.other, self.unknown])
        self.assertTrue(grown)
        self.assertEqual({task['dependency_token'] for task in grown}, {self.unknown})
        self.assertEqual(report['new_tokens_with_unknown_price_scale'], [self.unknown])
        self.assertFalse({task['id'] for task in grown} & {task['id'] for task in original + first})
        repeated, report = expansion.oracle_dependency_tasks(
            self.config, original + first + grown, [self.unknown, self.other, self.base])
        self.assertEqual(repeated, [])
        self.assertEqual(report['uncovered_token_intervals_before_expansion'], [])
        self.assertEqual(original, original_before)
        self.assertEqual(first, first_before)

    def test_partial_scheduled_intervals_only_fill_exact_hole(self):
        template = oracles.initial_tasks(self.config)[0]
        start = oracles._epoch('2023-07-01T00:00:00Z')
        end = oracles._epoch(self.config['followup_end_exclusive_utc'])
        left = oracles._epoch('2023-07-16T12:00:00Z')
        right = oracles._epoch('2023-08-03T18:00:00Z')
        scheduled = [{**template, 'id': 'fixture-left', 'start': start, 'end': left},
                     {**template, 'id': 'fixture-right', 'start': right, 'end': end}]
        before = deepcopy(scheduled)
        added, report = expansion.oracle_dependency_tasks(self.config, scheduled, [self.base])
        self.assertEqual(report['uncovered_token_intervals_before_expansion'], [
            {'token': self.base, 'start': left, 'end': right}])
        intervals = sorted((task['start'], task['end']) for task in added)
        self.assertTrue(intervals)
        self.assertEqual(intervals[0][0], left)
        self.assertEqual(intervals[-1][1], right)
        self.assertTrue(all(prior[1] == following[0] for prior, following in zip(intervals, intervals[1:])))
        self.assertTrue(all(left <= lo < hi <= right for lo, hi in intervals))
        self.assertEqual(scheduled, before)
        repeated, _ = expansion.oracle_dependency_tasks(self.config, scheduled + added, [self.base])
        self.assertEqual(repeated, [])

    def test_other_emitter_or_narrower_signature_does_not_establish_coverage(self):
        default = oracles.initial_tasks(self.config)
        wrong_contract = [{**task, 'address': '0x' + '0' * 40} for task in default]
        added, _ = expansion.oracle_dependency_tasks(self.config, wrong_contract, [self.base])
        self.assertEqual(len(added), len(default))
        narrower = [{**task, 'topics': [oracles.EVENT_LOG1, *task['topics'][1:]]} for task in default]
        added, _ = expansion.oracle_dependency_tasks(self.config, narrower, [self.base])
        self.assertEqual(len(added), len(default))


if __name__ == '__main__':
    unittest.main()
