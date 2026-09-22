"""Responses-shaped deterministic mechanics; no claim of natural agent behaviour."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.data import Market
from gmx_pilot.engine import Engine
from gmx_pilot.evidence import EvidenceStore
from gmx_pilot.execution_tool import AggregateTradeTape,ExecutionTool
from gmx_pilot.monitor_runtime import AccountRuntime,run_accounts
from gmx_pilot.model_runtime import ModelUnavailable
from gmx_pilot.observations import SharedMarketHistory
from gmx_pilot.runtime_state import HistoryWriter

D=Decimal


def function(name,args,elapsed=0):
    return dict(elapsed_ms=elapsed,output=[dict(type='function_call',name=name,
        arguments=json.dumps(args),call_id='fixture-call-'+name)])


class FixtureModel:
    actual_model=False
    def __init__(self,responses=None,handler=None):
        self.responses=responses or []
        self.handler=handler
        self.calls=[]
    def respond(self,identifier,messages,tools,instructions):
        self.calls.append(identifier)
        if self.handler:
            return deepcopy(self.handler(identifier,messages))
        index=int(identifier.rsplit(':',1)[1])
        if index>=len(self.responses):
            return dict(elapsed_ms=0,output=[dict(type='message',role='assistant',
                content=[dict(type='output_text',text='Deterministic fixture finished.')])])
        return deepcopy(self.responses[index])


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.store=EvidenceStore(self.root/'evidence.sqlite')
        self.writer=HistoryWriter(self.store,self.root/'histories')
        candles={asset:{t:dict(open_time_ms=t,completed_at_ms=t+60000,open=D(100),close=D(100),
                              base_volume='1',quote_volume='100',source_id=f'{asset}:{t}')
                         for t in range(-3600000,180000,60000)} for asset in ('BTC','ETH')}
        self.history=SharedMarketHistory(Market(candles,[]))
        self.config=dict(schedule=dict(interval_ms=1000,reflection_anchor_ms=2000),
            execution_delay_ms=100,fixture_tool_elapsed_ms=0,measurement_horizons_ms=[500],
            indicator_lookback_minutes=2,daily_reflection=True)
        self.factories=[]

    def tearDown(self):
        self.history.close()
        self.store.close()
        self.temp.cleanup()

    def factory(self,events=(),*,run_id='r',capital='10000'):
        tape=AggregateTradeTape([dict(asset='BTC',time_ms=t,aggregate_id=i,price=p,source_id='fixture')
            for i,(t,p) in enumerate(((101,'100'),(1301,'110'),(1601,'120'),(2101,'120'),
                                      (60101,'105'),(120101,'95')),1)],
            [dict(asset='BTC',start_ms=0,end_ms=180000,verified=True,source_id='fixture')])
        native=[dict(kind='mark',time_ms=60000,prices={'BTC':'105','ETH':'50'}),
                dict(kind='mark',time_ms=120000,prices={'BTC':'95','ETH':'50'}),*events]
        def create():
            engine=Engine(capital,'.1','.005');engine.mark(0,{'BTC':'100','ETH':'50'})
            engine.instruction(dict(leg_id='btc',asset='BTC',side=1,kind='increase',
                                    notional='1000',source_id='fixture-open'),0)
            tool=ExecutionTool(engine,account='account',run_id=run_id,tape=tape,start_ms=0,end_ms=180000,events=native)
            self.factories.append(tool)
            return tool
        return create

    def runtime(self,model=None,factory=None,config=None):
        return AccountRuntime(tool_factory=factory or self.factory(),history=self.history,store=self.store,
            writer=self.writer,model=model or FixtureModel(),config=config or self.config,
            experiment_id='fixture',policy_id='fixture-policy',scenario_id='A_10000',condition='deterministic_fixture')

    def tool_results(self,name):
        return [json.loads(row[0]) for row in self.store.connection.execute(
            'SELECT result_json FROM tool_traces WHERE tool_name=? ORDER BY started_time_ms,trace_id',(name,))]

    def test_arbitrary_reduction_and_close_evolve_through_source_funding_and_pretrade(self):
        events=[dict(kind='funding',time_ms=1250,events=[dict(asset='BTC',rate='.001',valuation_price='100',source_id='f1')]),
                dict(kind='source',time_ms=1300,instruction=dict(leg_id='btc',asset='BTC',side=1,kind='increase',
                    notional='100',source_id='increase',source_sequence=1,decision_time_ms=1300,source_time_ms=1299)),
                dict(kind='funding',time_ms=1550,events=[dict(asset='BTC',rate='.001',valuation_price='110',source_id='f2')])]
        model=FixtureModel([
            function('execute',dict(request_id='reduce',leg_id='btc',quantity='1.237'),200),
            function('current_state',{},200),
            function('execute',dict(request_id='close',leg_id='btc',full_close=True),100),
            function('current_state',{},200),
            function('finish_review',{})])
        runtime=self.runtime(model,self.factory(events))
        runtime.step()  # scheduled review at 1,000
        for _ in range(5): runtime.step()
        reductions=runtime.tool.status('r:request:reduce')
        closure=runtime.tool.status('r:request:close')
        self.assertEqual(reductions['effective_submission_time_ms'],1300)
        self.assertEqual(reductions['execution_time_ms'],1301)
        self.assertEqual(D(reductions['filled_quantity']),D('1.237'))
        self.assertEqual(closure['execution_time_ms'],1601)
        states=self.tool_results('current_state')
        self.assertEqual(D(states[0]['positions'][0]['qty']),D('9.763'))
        self.assertEqual(states[1]['positions'],[])
        self.assertEqual(D(states[1]['account']['cash']),D('10204.352255'))
        self.assertEqual(D(states[1]['account']['funding']),D('-2.07393'))
        self.assertEqual(D(states[1]['account']['cash_reconciliation_error']),0)
        pre=self.writer.records('pre_trade','r',through_ms=1700)
        self.assertEqual(len(pre),1)
        self.assertEqual(D(pre[0]['before']['positions'][0]['qty']),D(10))
        self.assertEqual(D(pre[0]['before']['account']['funding']),D(-1))
        self.assertEqual(D(pre[0]['hypothetical']['after']['positions'][0]['qty']),D(11))
        self.assertGreater(runtime.tool.engine.peak_equity,runtime.tool.engine.snapshot()['equity'])

    def test_retry_after_clock_advancement_and_restart_does_not_duplicate_pending_fill(self):
        action=dict(request_id='reduce',leg_id='btc',quantity='1.137')
        model=FixtureModel([function('execute',action,200),function('execute',action,100),function('finish_review',{})])
        factory=self.factory();runtime=self.runtime(model,factory)
        runtime.step();runtime.step()
        self.assertEqual(runtime.now,1200)
        self.assertEqual(runtime.tool.status('r:request:reduce')['status'],'pending')
        saved_peak=runtime.tool.engine.peak_equity
        saved_schedule=runtime.schedule.checkpoint()
        restarted=self.runtime(model,factory)
        self.assertEqual(restarted.now,1200)
        self.assertEqual(restarted.tool.engine.peak_equity,saved_peak)
        self.assertEqual(restarted.schedule.checkpoint(),saved_schedule)
        restarted.step();restarted.step()
        restarted.advance(1400)
        fills=[row for row in restarted.tool.engine.fills if row['event_type']=='intervention']
        self.assertEqual(len(fills),1)
        self.assertEqual(D(fills[0]['quantity_delta']),D('-1.137'))
        self.assertEqual(len(restarted.request_arguments),1)
        self.assertEqual(self.store.connection.execute('SELECT COUNT(*) FROM requests').fetchone()[0],1)

    def test_restart_preserves_peak_above_capital_and_consumed_schedule(self):
        config=deepcopy(self.config)
        config['schedule']=dict(interval_ms=70000,reflection_anchor_ms=170000)
        model=FixtureModel([function('execute',dict(request_id='pending',leg_id='btc',quantity='1.137'),200)])
        factory=self.factory()
        runtime=self.runtime(model,factory,config)
        runtime.step();runtime.step();runtime.step()
        self.assertEqual(runtime.now,70200)
        self.assertGreater(runtime.tool.engine.peak_equity,runtime.tool.engine.capital)
        peak=runtime.tool.engine.peak_equity
        schedule=runtime.schedule.checkpoint()
        restarted=self.runtime(model,factory,config)
        self.assertEqual(restarted.now,70200)
        self.assertEqual(restarted.tool.engine.peak_equity,peak)
        self.assertEqual(restarted.schedule.checkpoint(),schedule)
        self.assertEqual(restarted.tool.status('r:request:pending')['status'],'pending')

    def test_model_failure_pauses_durably_without_fabricating_decision_or_retry(self):
        def failure(identifier,messages):
            raise RuntimeError('Simulated provider interruption')
        model=FixtureModel(handler=failure);factory=self.factory()
        runtime=self.runtime(model,factory);runtime.step()
        with self.assertRaisesRegex(RuntimeError,'provider interruption'):
            runtime.step()
        self.assertEqual(runtime.status,'paused')
        self.assertEqual(runtime.tool.receipts,{})
        restarted=self.runtime(model,factory)
        with self.assertRaises(ModelUnavailable):
            restarted.step()
        self.assertEqual(len(model.calls),1)
        self.assertEqual(self.store.connection.execute('SELECT COUNT(*) FROM requests').fetchone()[0],0)

    def test_readonly_sql_and_malformed_execute_fail_without_blocking_correction(self):
        model=FixtureModel([function('query',dict(sql='DELETE FROM reviews')),function('execute',[]),
            function('query',dict(sql='SELECT COUNT(*) AS count FROM reviews')),function('finish_review',{})])
        runtime=self.runtime(model);runtime.step()
        for _ in range(4): runtime.step()
        queries=self.tool_results('query')
        self.assertEqual(queries[0]['status'],'error')
        self.assertEqual(queries[1],[dict(count=1)])
        self.assertEqual(self.tool_results('execute')[0]['status'],'error')
        self.assertEqual(runtime.metrics['tool_calls'],4)
        self.assertIsNone(runtime.session)
        self.assertEqual(len(runtime.tool.receipts),0)

    def test_overlapping_schedule_reviews_are_coalesced_after_delayed_response(self):
        model=FixtureModel([function('finish_review',{},2500)])
        runtime=self.runtime(model);runtime.step();runtime.step()
        self.assertEqual(runtime.now,3500)
        self.assertEqual(sorted(runtime.schedule.pending),[2000,3000])
        runtime.step()
        reason=self.store.connection.execute('SELECT reason_json FROM reviews ORDER BY observation_time_ms DESC LIMIT 1').fetchone()[0]
        reason=json.loads(reason)
        self.assertEqual(reason['requested_times_ms'],[2000,3000])
        self.assertTrue(reason['delayed_or_coalesced'])
        self.assertEqual(runtime.metrics['coalesced_reviews'],1)

    def test_future_case_and_note_refs_rejected_then_eligible_note_and_alternative_replay(self):
        runtime=self.runtime()
        runtime.advance(1000)
        with self.store.transaction():
            runtime._begin('review',dict(reasons=['fixture']))
            earlier=runtime.session['id'];runtime.session=None
            self.store.record_review('future','r',90000,{},dict(account=dict(equity='999999'),positions=[]))
            self.store.add_note('future-note',1,'r','Unseen future fixture.',90000,evidence_refs=['review:future'])
            runtime.advance(2000)
            runtime._begin('reflection',dict(reasons=['daily_reflection']))
            runtime.commit()
        runtime.model=FixtureModel([
            function('case',dict(review_id='future')),
            function('write_note',dict(note_id='bad',revision=1,text='fixture',evidence_refs=['note:future-note:1'])),
            function('case',dict(review_id=earlier)),
            function('alternative_replay',dict(review_id=earlier,actions=[dict(kind='reduce',leg_id='btc',quantity='1.137')],end_ms=5000)),
            function('write_note',dict(note_id='fixture-note',revision=1,text='A deterministic storage fixture.',evidence_refs=['review:'+earlier])),
            function('finish_reflection',{})])
        for _ in range(6): runtime.step()
        self.assertEqual(self.tool_results('case')[0]['status'],'error')
        self.assertEqual(self.tool_results('write_note')[0]['status'],'error')
        self.assertEqual(self.tool_results('case')[1]['review']['review_id'],earlier)
        replay=self.tool_results('alternative_replay')[0]
        self.assertEqual(replay['provenance'],'alternative_action_replay')
        self.assertEqual(replay['measured_end_ms'],2000)
        self.assertTrue(replay['incomplete_followup'])
        self.assertEqual(replay['actions'][0]['receipt']['status'],'filled')
        self.assertEqual(D(runtime.tool.engine.legs['btc']['qty']),D(10))
        with runtime.eligible() as view:
            notes=view.search_notes('deterministic storage')
            self.assertEqual([row['note_id'] for row in notes],['fixture-note'])
            outcomes=view.query("SELECT provenance,alternative_run_id FROM outcomes WHERE measurement='alternative_account_endpoint_changes'")
            self.assertEqual(len(outcomes),1)
            self.assertEqual(outcomes[0]['provenance'],'alternative_replay')
            self.assertIsNotNone(outcomes[0]['alternative_run_id'])
        self.assertEqual(self.store.connection.execute("SELECT COUNT(*) FROM notes WHERE note_id='bad'").fetchone()[0],0)

    def test_complete_fixture_runner_includes_configured_reflection_and_partial_terminal_measurement(self):
        factory=self.factory()
        config=deepcopy(self.config)
        config['schedule']['interval_ms']=120000
        config['measurement_horizons_ms']=[120000]
        def handler(identifier,messages):
            return function('finish_reflection' if ':reflection:' in identifier else 'finish_review',{})
        runtime=self.runtime(FixtureModel(handler=handler),factory,config)
        result=run_accounts([runtime])
        self.assertEqual(runtime.status,'complete')
        self.assertGreaterEqual(runtime.metrics['reflections'],1)
        outcomes=self.store.connection.execute('SELECT * FROM outcomes').fetchall()
        self.assertTrue(any(row['incomplete_follow_up'] for row in outcomes))
        self.assertEqual(result['runs'][0]['time_ms'],179999)
        self.assertEqual(runtime.metrics['reviews'],1)
        self.assertEqual(runtime.metrics['reflections'],1)

    def test_new_note_text_cannot_bypass_none_or_frozen_notes_through_response_traces(self):
        runtime=self.runtime(FixtureModel([function('write_note',dict(note_id='new-note',revision=1,
            text='Deterministic note content that must stay note-gated.')),function('finish_reflection',{})]))
        runtime.advance(2000)
        with self.store.transaction():
            runtime._begin('reflection',dict(reasons=['daily_reflection']))
            runtime.commit()
        runtime.step();runtime.step()
        with runtime.eligible() as view:
            traces=view.query('SELECT tool_name,result_json FROM tool_traces')
            self.assertTrue(any('must stay note-gated' in row['result_json'] for row in traces))
        for options in (dict(learning=False),dict(note_freeze={})):
            with self.store.eligible('r',runtime.now,**options) as view:
                traces=view.query('SELECT tool_name,result_json FROM tool_traces')
                self.assertFalse(any('must stay note-gated' in row['result_json'] for row in traces))
                self.assertFalse(any(row['tool_name']=='write_note' for row in traces))
                self.assertEqual(view.query('SELECT * FROM notes'),[])

    def test_only_current_run_matured_alternatives_enter_runtime_surface(self):
        runtime=self.runtime()
        runtime.advance(2000)
        self.store.register_run('other','fixture','fixture-policy','A_10000','other-account','fixture')
        self.store.register_run('other-alt','fixture','fixture-policy','A_10000','other-account','alternative_replay')
        self.store.record_review('other-review','other',1000,{},dict(account=dict(equity='1'),positions=[]))
        self.store.record_outcome('other-outcome','other',review_id='other-review',measurement='fixture',
            value='1',units='USDT',period_start_ms=1000,period_end_ms=1500,availability_time_ms=1500,
            evidence={},provenance='alternative_replay',alternative_run_id='other-alt')
        runtime.shared_run_ids=['other']
        with runtime.eligible() as view:
            self.assertEqual(len(view.query("SELECT * FROM reviews WHERE review_id='other-review'")),1)
            self.assertEqual(view.query("SELECT * FROM outcomes WHERE outcome_id='other-outcome'"),[])
        runtime.config['shared_alternative_run_ids']=['other-alt']
        with runtime.eligible() as view:
            self.assertEqual(len(view.query("SELECT * FROM outcomes WHERE outcome_id='other-outcome'")),1)

    def test_failed_proposed_note_and_reflection_response_remain_interpretation(self):
        proposal='Deterministic failed proposed interpretation, never a manufactured lesson.'
        runtime=self.runtime(FixtureModel([
            function('write_note',dict(note_id='bad',revision=1,text=proposal,evidence_refs=['review:future'])),
            function('finish_reflection',{})]))
        runtime.advance(2000)
        with self.store.transaction():
            runtime._begin('reflection',dict(reasons=['daily_reflection']))
            runtime.commit()
        runtime.step();runtime.step()
        with runtime.eligible() as view:
            self.assertTrue(any(proposal in row['result_json'] or proposal in row['arguments_json']
                for row in view.query('SELECT * FROM tool_traces')))
        for options in (dict(learning=False),dict(note_freeze={})):
            with self.store.eligible('r',runtime.now,**options) as view:
                self.assertFalse(any(proposal in row['result_json'] or proposal in row['arguments_json']
                    for row in view.query('SELECT * FROM tool_traces')))
        self.assertEqual(self.store.connection.execute("SELECT COUNT(*) FROM notes WHERE note_id='bad'").fetchone()[0],0)


if __name__=='__main__':
    unittest.main()
