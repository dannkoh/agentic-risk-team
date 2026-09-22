import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_cohort as cohort
from gmx_local_expand import _assigned_batches


class CohortBatchReplayTests(unittest.TestCase):
    def setUp(self):
        self.native = ['0x' + format(value, '040x') for value in (10, 11, 12)]
        self.batch = cohort.account_batches(self.native)[0]

    def task(self, native=None, batch_id=None):
        return {'cohort_batch_id': batch_id or self.batch['batch_id'],
                'cohort_source_spellings': self.native if native is None else native}

    def test_repeated_months_validate_once_and_preserve_pending_assignment(self):
        tasks = [self.task() for _ in range(80)]
        state = {'account_batches': [{**self.batch, 'journal_status': 'pending'}],
                 'planned_query_spellings': []}
        before = copy.deepcopy((state, tasks))
        with patch.object(cohort, 'account_batches', wraps=cohort.account_batches) as batches:
            result, fresh = _assigned_batches(state, tasks, set(self.native))
        self.assertEqual(result, [{**self.batch, 'journal_status': 'pending'}])
        self.assertEqual(fresh, [])
        self.assertEqual(batches.call_count, 3)  # Source, saved assignment, empty additions.
        self.assertEqual((state, tasks), before)

    def test_changed_list_under_existing_id_is_rejected(self):
        changed = self.native[:-1] + ['0x' + 'f' * 40]
        with self.assertRaisesRegex(ValueError, 'batch identity'):
            _assigned_batches({}, [self.task(), self.task(changed)], set(self.native))

    def test_invalid_address_after_valid_duplicate_is_not_cached(self):
        with self.assertRaisesRegex(ValueError, 'address'):
            _assigned_batches({}, [self.task(), self.task(['invalid'])], set(self.native))

    def test_same_members_reordered_are_validated_and_keep_original_assignment(self):
        state = {'planned_query_spellings': self.native}
        result, fresh = _assigned_batches(state, [self.task(), self.task(list(reversed(self.native)))], set(self.native))
        self.assertEqual(result, [{**self.batch, 'journal_status': 'complete'}])
        self.assertEqual(fresh, [])

    def test_new_source_case_variant_is_a_separate_query_spelling(self):
        upper = self.native[0][:-1] + 'A'
        state = {'planned_query_spellings': self.native,
                 'account_batches': [{**self.batch, 'journal_status': 'complete'}]}
        result, fresh = _assigned_batches(state, [self.task(), self.task()], set(self.native) | {upper})
        self.assertEqual(fresh, [upper])
        self.assertEqual({b['batch_id'] for b in result}, {self.batch['batch_id'], cohort.account_batches([upper])[0]['batch_id']})
        self.assertEqual(next(b for b in result if b['batch_id'] == self.batch['batch_id'])['journal_status'], 'complete')

    def test_saved_assignment_conflict_is_still_rejected(self):
        bad = {**self.batch, 'account_in': self.native[:-1]}
        with self.assertRaisesRegex(ValueError, 'conflicting source spellings'):
            _assigned_batches({'account_batches': [bad]}, [self.task(), self.task()], set(self.native))


if __name__ == '__main__':
    unittest.main()
