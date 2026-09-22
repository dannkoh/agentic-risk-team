"""Interrupted-runtime fixtures; not historical accounts or policy evidence."""
from copy import deepcopy
from decimal import Decimal, localcontext
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.engine import Engine
from gmx_pilot.evidence import EvidenceStore
from gmx_pilot.execution_tool import ExecutionTool, AggregateTradeTape
from gmx_pilot.runtime_state import (encode,decode,execution_checkpoint,restore_execution,
                                     ReviewSchedule,HistoryWriter)


def make_tool():
    engine=Engine('10000','.1','.005')
    engine.mark(0,{'BTC':'100','ETH':'50'})
    engine.instruction(dict(leg_id='btc',asset='BTC',side=1,kind='increase',notional='1000',source_id='open'),0)
    tape=AggregateTradeTape([dict(asset='BTC',time_ms=201,aggregate_id=1,price='110',source_id='fixture')],
        [dict(asset='BTC',start_ms=0,end_ms=120000,verified=True,source_id='fixture')])
    events=[dict(time_ms=90,kind='funding',events=[dict(asset='BTC',rate='.01',valuation_price='100',source_id='funding')]),
            dict(time_ms=150,kind='source',instruction=dict(leg_id='btc',asset='BTC',side=1,kind='decrease',fraction='.5',source_id='partial')),
            dict(time_ms=60000,kind='mark',prices={'BTC':'100','ETH':'50'})]
    return ExecutionTool(engine,account='a',run_id='r',tape=tape,start_ms=0,end_ms=120000,events=events)


class CheckpointTests(unittest.TestCase):
    def test_tagged_json_roundtrip_preserves_decimal_keys_sets_and_precision(self):
        value={('BTC',123):[Decimal('0.123456789012345678901234567890123456789'),
                             {'funding-key',42}, {'type':'scalar','value':'ordinary source data'}],
               None:(True,False,None,'001',1.25)}
        with localcontext() as context:
            context.prec=4
            restored=decode(json.loads(json.dumps(encode(value))))
        self.assertEqual(restored,value)
        self.assertIsInstance(restored[('BTC',123)][0],Decimal)

    def test_invalid_nonfinite_checkpoint_values_and_unknown_types_fail(self):
        for value in (Decimal('NaN'),Decimal('Infinity'),float('inf')):
            with self.subTest(value=value),self.assertRaises(ValueError):encode(value)
        for value in ({'type':'code','value':'run me'}, {'type':'scalar','value':{}},
                      {'type':'decimal','value':'NaN'}, {'value':'x'}):
            with self.subTest(value=value),self.assertRaises(ValueError):decode(value)

    def test_restart_pending_reduction_matches_uninterrupted_money_and_request_identity(self):
        uninterrupted=make_tool()
        request=dict(request_id='chosen-arbitrary-size',account='a',run_id='r',leg_id='btc',
            observation_time_ms=0,submission_time_ms=100,decision_tool_elapsed_ms=100,
            additional_execution_delay_ms=50,quantity='0.73129')
        uninterrupted.submit(**request)
        uninterrupted.advance_to(100)
        checkpoint=json.loads(json.dumps(execution_checkpoint(uninterrupted)))
        resumed=restore_execution(make_tool(),checkpoint)
        self.assertEqual(resumed.status(request['request_id'])['status'],'pending')
        self.assertNotIn('execution_price',resumed.status(request['request_id']))
        for tool in (uninterrupted,resumed):tool.advance_to(60000)
        self.assertEqual(resumed.engine.snapshot(),uninterrupted.engine.snapshot())
        self.assertEqual(resumed.engine.journal,uninterrupted.engine.journal)
        self.assertEqual(resumed.engine.fills,uninterrupted.engine.fills)
        self.assertEqual(resumed.engine.peak_equity,uninterrupted.engine.peak_equity)
        self.assertEqual(resumed.status(request['request_id']),uninterrupted.status(request['request_id']))
        self.assertEqual(resumed.engine.legs['btc']['funding'],Decimal('-10'))
        self.assertEqual(resumed.engine.legs['btc']['qty'],Decimal('4.26871'))
        before=len(resumed.engine.fills)
        self.assertEqual(resumed.submit(**request)['status'],'filled')
        resumed.advance_to(60000)
        self.assertEqual(len(resumed.engine.fills),before)

    def test_failed_restore_does_not_partially_replace_live_ledger(self):
        original=make_tool();different=make_tool()
        different.engine.mark(1,{'BTC':'150','ETH':'50'})
        damaged=execution_checkpoint(different)
        damaged['tool']={'type':'corrupt','value':[]}
        before=execution_checkpoint(original)
        with self.assertRaises(ValueError):restore_execution(original,damaged)
        self.assertEqual(execution_checkpoint(original),before)
        damaged=execution_checkpoint(different);damaged['run_id']='other'
        with self.assertRaises(ValueError):restore_execution(original,damaged)
        damaged=execution_checkpoint(different)
        ledger=decode(damaged['engine']);ledger.pop('cash');damaged['engine']=encode(ledger)
        with self.assertRaisesRegex(ValueError,'accounting state'):restore_execution(original,damaged)
        self.assertEqual(execution_checkpoint(original),before)


class ScheduleTests(unittest.TestCase):
    def point(self,schedule,time,equity,gross='100',scheduled=False):
        schedule.observe(time,{'equity':equity,'gross':gross},'fixture',scheduled=scheduled)

    def test_same_time_and_overlapping_review_reasons_coalesce_and_remain_json(self):
        schedule=ReviewSchedule(0,'1000',interval_ms=100)
        self.point(schedule,100,'940')
        schedule.timers(100,{'equity':'940','gross':'100'},'1000')
        self.point(schedule,150,'920')
        schedule.timers(200,{'equity':'920','gross':'100'},'1000')
        review=schedule.take_review(205)
        self.assertEqual(review['requested_times_ms'],[100,150,200])
        self.assertEqual(set(review['reasons']),{'entry','scheduled','deterioration'})
        self.assertTrue(review['delayed_or_coalesced'])
        json.dumps(review)
        self.assertIsNone(schedule.take_review(205))

    def test_recovery_rearms_but_review_closure_and_restart_never_reset_peak(self):
        schedule=ReviewSchedule(0,'1000')
        self.point(schedule,1,'1100')
        self.point(schedule,2,'1034')
        self.assertEqual(schedule.take_review(2)['reasons'],['entry'])
        self.point(schedule,3,'1034')
        self.assertIsNone(schedule.take_review(3))
        checkpoint=json.loads(json.dumps(schedule.checkpoint()))
        resumed=ReviewSchedule(0,'1000');resumed.restore(checkpoint)
        for instance in (schedule,resumed):
            self.point(instance,4,'1034',gross='0')
            self.point(instance,5,'1067',gross='0')
            self.point(instance,6,'1034')
        self.assertEqual(schedule.checkpoint(),resumed.checkpoint())
        self.assertEqual(resumed.peak,Decimal('1100'))
        self.assertEqual(resumed.take_review(6)['reasons'],['entry'])

    def test_scheduled_review_does_not_lower_acknowledged_deterioration(self):
        schedule=ReviewSchedule(0,'1000')
        self.point(schedule,1,'935');schedule.take_review(1)
        self.point(schedule,2,'939',scheduled=True);schedule.take_review(2)
        self.point(schedule,3,'918')
        self.assertIsNone(schedule.take_review(3))
        self.point(schedule,4,'915')
        self.assertEqual(schedule.take_review(4)['reasons'],['deterioration'])

    def test_daily_anchor_is_independent_of_flat_review_suppression(self):
        anchor=3600000
        schedule=ReviewSchedule(0,'1000',reflection_anchor_ms=anchor)
        schedule.timers(anchor,{'equity':'1000','gross':'0'},'1000')
        self.assertEqual(schedule.reflections,[anchor])
        self.assertEqual(schedule.next_reflection,86400000+anchor)
        self.assertIsNone(schedule.take_review(anchor))


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.path=Path(self.directory.name)/'evidence.sqlite'
        self.store=EvidenceStore(self.path)
        self.store.register_run('r','e','p','s','a')
        self.writer=HistoryWriter(self.store,Path(self.directory.name)/'history',batch_rows=1)

    def tearDown(self):
        self.store.close();self.directory.cleanup()

    def row(self,n=1):return {'time_ms':n,'equity':Decimal('1000.123456789123456789')}

    def test_duplicate_after_flush_and_restart_is_not_written_twice(self):
        self.assertTrue(self.writer.append('accounts','r','a1',self.row()))
        self.writer.flush()
        self.store.close();self.store=EvidenceStore(self.path)
        self.writer=HistoryWriter(self.store,Path(self.directory.name)/'history',batch_rows=1)
        self.assertFalse(self.writer.append('accounts','r','a1',self.row()))
        self.writer.flush(force=True)
        rows=self.writer.records('accounts','r',through_ms=2)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['equity'],'1000.123456789123456789')
        with self.assertRaisesRegex(ValueError,'conflicts'):
            self.writer.append('accounts','r','a1',dict(self.row(),equity='9'))

    def test_checkpoint_outbox_key_rollback_is_atomic(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction():
                self.writer.append('accounts','r','a1',self.row())
                self.store.save_checkpoint('r',{'clock_ms':1,'peak':'1100'})
                raise RuntimeError('interrupted')
        self.assertIsNone(self.store.load_checkpoint('r'))
        self.assertEqual(self.writer.records('accounts','r',through_ms=2),[])
        self.assertTrue(self.writer.append('accounts','r','a1',self.row()))

    def test_crash_after_publication_before_manifest_commit_safely_reuses_part(self):
        self.writer.append('accounts','r','a1',self.row())
        with patch('gmx_pilot.runtime_state.sha',side_effect=RuntimeError('interrupted after rename')):
            with self.assertRaises(RuntimeError):self.writer.flush()
        parts=list((Path(self.directory.name)/'history/accounts').glob('*.parquet'))
        self.assertEqual(len(parts),1)
        self.assertEqual(self.store.connection.execute('SELECT COUNT(*) FROM history_outbox').fetchone()[0],1)
        self.writer.flush()
        self.assertEqual(len(self.writer.records('accounts','r',through_ms=2)),1)
        self.assertEqual(len(list(parts[0].parent.glob('*.parquet'))),1)
        self.assertEqual(self.store.connection.execute('SELECT COUNT(*) FROM history_outbox').fetchone()[0],0)

    def test_eligible_history_checks_time_account_and_file_authentication(self):
        self.writer.append('accounts','r','a1',self.row(1))
        self.writer.append('accounts','r','a2',self.row(10))
        self.writer.append('accounts','elsewhere','b1',self.row(1))
        self.writer.flush(force=True)
        self.assertEqual(len(self.writer.records('accounts','r',through_ms=5)),1)
        path=Path(self.store.connection.execute('SELECT path FROM history_parts ORDER BY first_id LIMIT 1').fetchone()[0])
        with path.open('ab') as stream:stream.write(b'changed')
        with self.assertRaisesRegex(ValueError,'checksum'):
            self.writer.records('accounts','r',through_ms=5)

    def test_uncommitted_flush_and_invalid_row_are_rejected(self):
        with self.store.transaction():
            self.writer.append('accounts','r','a1',self.row())
            with self.assertRaisesRegex(ValueError,'transaction commits'):self.writer.flush()
        with self.assertRaises(ValueError):self.writer.append('accounts','r','a2',{'equity':'1000'})
        with self.assertRaises(ValueError):HistoryWriter(self.store,Path(self.directory.name)/'bad',batch_rows=0)


if __name__=='__main__':unittest.main()
