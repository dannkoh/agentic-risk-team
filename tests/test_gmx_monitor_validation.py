"""Independent verifier regressions against deliberately corrupted saved output."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.data import save_json,sha
from gmx_pilot.monitor_runtime import run_accounts
from gmx_pilot.monitor_validation import verify,logical_digests
import test_gmx_monitor_runtime as support


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.fixture=support.RuntimeTests()
        self.fixture.setUp()
        self.root,self.store=self.fixture.root,self.fixture.store
        config=deepcopy(self.fixture.config)
        config.update(daily_reflection=False)
        config['schedule']['interval_ms']=120000
        def response(identifier,messages):
            return (support.function('execute',dict(request_id='reduce',leg_id='btc',quantity='1.237'))
                    if identifier.endswith(':0') else support.function('finish_review',{}))
        factory=self.fixture.factory()
        self.runtime=self.fixture.runtime(support.FixtureModel(handler=response),factory,config)
        result=run_accounts([self.runtime])
        self.fixture.writer.flush(force=True)
        save_json(self.root/'summary.json',dict(result,status='complete',actual_model_run=False,
                  model_usage=dict(actual_model_requests=0)))
        self.mock=patch('gmx_pilot.monitor_validation.ParquetTradeTape',return_value=SimpleNamespace(
            first_after=self.runtime.tool.tape.first_after,close=lambda:None))
        self.mock.start()

    def tearDown(self):
        self.mock.stop()
        self.fixture.tearDown()

    def check(self):
        return verify(self.root,Path('synthetic-coverage-fixture'))

    def rewrite_part(self,family,change):
        part=self.store.connection.execute('SELECT * FROM history_parts WHERE family=?',(family,)).fetchone()
        rows=pq.ParquetFile(part['path']).read().to_pylist()
        change(rows)
        pq.write_table(pa.Table.from_pylist(rows),part['path'],compression='zstd')
        self.store.connection.execute('UPDATE history_parts SET sha256=?,rows=? WHERE path=?',
            (sha(part['path']),len(rows),part['path']))

    def test_valid_saved_accounting_passes_and_tool_errors_are_reported(self):
        review=self.store.connection.execute('SELECT review_id,observation_time_ms FROM reviews').fetchone()
        self.store.record_tool_trace('correctable','r','query',review[1],review[1],{},
            dict(status='error'),review_id=review[0],error='Deterministic invalid query fixture')
        result=self.check()
        self.assertEqual(result['status'],'passed')
        self.assertEqual(result['checks']['persisted_execution_fills'],1)
        self.assertEqual(result['tool_error_count'],1)

    def test_missing_position_cannot_hide_inside_correct_account_totals(self):
        row=self.store.connection.execute('SELECT review_id,full_state_json FROM reviews').fetchone()
        state=json.loads(row[1]);state['positions']=[]
        self.store.connection.execute('UPDATE reviews SET full_state_json=? WHERE review_id=?',
            (json.dumps(state),row[0]))
        with self.assertRaisesRegex(AssertionError,'Individual positions'):
            self.check()

    def test_duplicate_persisted_fill_is_detected_even_with_matching_valid_receipt(self):
        def duplicate(rows):
            extra=deepcopy(next(r for r in rows if json.loads(r['record_json']).get('request_id')))
            extra['record_id']=max(r['record_id'] for r in rows)+100
            rows.append(extra)
        self.rewrite_part('fills',duplicate)
        with self.assertRaisesRegex(AssertionError,'exactly one persisted execution'):
            self.check()

    def test_self_reconciling_outcome_corruption_still_disagrees_with_evidence(self):
        row=self.store.connection.execute('SELECT outcome_id,value_json FROM outcomes').fetchone()
        values=json.loads(row[1])
        for field in ('equity','realised'):
            values[field]=str(Decimal(values[field])+1)
        self.store.connection.execute('UPDATE outcomes SET value_json=? WHERE outcome_id=?',
            (json.dumps(values),row[0]))
        with self.assertRaisesRegex(AssertionError,'Outcome value differs'):
            self.check()

    def test_logical_comparison_preserves_same_run_history_order(self):
        before=logical_digests(self.root)
        def reorder(rows):
            rows[0]['record_id'],rows[1]['record_id']=rows[1]['record_id'],rows[0]['record_id']
        self.rewrite_part('accounts',reorder)
        after=logical_digests(self.root)
        self.assertNotEqual(before['history/accounts'],after['history/accounts'])
        self.assertEqual(before['reviews'],after['reviews'])

    def test_json_formatting_is_not_a_logical_difference(self):
        before=logical_digests(self.root)
        row=self.store.connection.execute('SELECT review_id,full_state_json FROM reviews').fetchone()
        self.store.connection.execute('UPDATE reviews SET full_state_json=? WHERE review_id=?',
            (json.dumps(json.loads(row[1]),indent=4),row[0]))
        self.assertEqual(before,logical_digests(self.root))

    def test_completed_outputs_cannot_leave_unpublished_rows(self):
        self.fixture.writer.append('accounts','r','unpublished',dict(time_ms=self.runtime.now,equity='1'))
        for check in (self.check,lambda:logical_digests(self.root)):
            with self.assertRaisesRegex(AssertionError,'Unflushed history'):
                check()


if __name__=='__main__':
    unittest.main()
