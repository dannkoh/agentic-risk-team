"""Observer hooks preserve accounting; historical verification is opt-in CLI.

Fixtures check clock/cost mechanics, never a discretionary trading preference.
"""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import resource
import sys
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.accounting_context import accounting_context
from gmx_pilot.data import Market, serial, sha, save_json
from gmx_pilot.engine import Engine
from gmx_pilot.execution_tool import AggregateTradeTape, ExecutionTool
from gmx_pilot.execution_verification import (authenticated_saved_rows, compare_records,
    ordinary_events, rows, verify_file)

D=Decimal
BASE=Path(__file__).resolve().parents[3]
DATA=Path('/Users/daniel/Datasets/gmx-arbitrum')


def instruction(kind='increase',leg='btc',asset='BTC',side=1,**extra):
    return dict(kind=kind,leg_id=leg,asset=asset,side=side,source_id='fixture:'+leg,**extra)


def financial_state(engine):
    return deepcopy(dict(snapshot=engine.snapshot(),legs=engine.legs,journal=engine.journal,fills=engine.fills,
        peak=engine.peak_equity,min_equity=engine.min_equity,max_drawdown=engine.max_drawdown,
        peak_gross=engine.peak_gross,peak_leverage=engine.peak_leverage,peak_initial=engine.peak_initial,
        reconciled=engine.max_reconciliation_error,funding_seen=engine.funding_seen))


class RuntimeHookTests(unittest.TestCase):
    def make(self,*,hooks=True,capital='10000',two_assets=True,mark=None,source_events=()):
        engine=Engine(capital,'.1','.005');engine.mark(0,dict(BTC='100',ETH='50'))
        engine.instruction(instruction(notional='1000'),0)
        if two_assets:engine.instruction(instruction(leg='eth',asset='ETH',side=-1,notional='1000'),0)
        events=[dict(time_ms=60000,kind='mark',prices=mark or dict(BTC='105',ETH='55'))]
        if two_assets:events.append(dict(time_ms=60000,kind='funding',events=[
            dict(asset='BTC',rate='.01',valuation_price='100',source_id='funding:btc'),
            dict(asset='ETH',rate='.01',valuation_price='50',source_id='funding:eth')]))
        events.extend(source_events);observations=[];before=[]
        def observed(t,row,kind):observations.append((t,deepcopy(row),kind))
        def before_source(t,row):before.append(dict(time_ms=t,instruction=row,state=engine.snapshot(),legs=deepcopy(engine.legs)))
        tool=ExecutionTool(engine,account='fixture',run_id='hooks',tape=AggregateTradeTape([],[]),
            start_ms=0,end_ms=120000,events=events,before_source=before_source if hooks else None,
            native_observer=observed if hooks else None)
        return engine,tool,observations,before

    def test_atomic_funding_source_order_and_independent_costs(self):
        events=[dict(time_ms=60000,kind='source',source_sequence=2,
            instruction=instruction(leg='eth',asset='ETH',side=-1,notional='550')),
            dict(time_ms=60000,kind='source',source_sequence=1,
            instruction=instruction('decrease',fraction='.37'))]
        engine,tool,observations,before=self.make(source_events=events)
        baseline,plain,_,_=self.make(hooks=False,source_events=events)
        tool.advance_to(60000);plain.advance_to(60000)
        self.assertEqual(financial_state(engine),financial_state(baseline))
        self.assertEqual(engine.legs['btc']['qty'],D('6.30'))
        self.assertEqual(engine.legs['eth']['qty'],D('-30'))
        self.assertEqual(engine.cash,D('10017.03075'))
        self.assertEqual(engine.snapshot()['commission'],D('1.46925'))
        self.assertEqual(engine.snapshot()['funding'],0)
        funding=[row for _,row,kind in observations if kind=='funding']
        self.assertEqual(len(funding),1)
        self.assertEqual(funding[0]['cash'],9999)
        self.assertEqual(funding[0]['funding'],0)
        self.assertEqual([r['instruction']['leg_id'] for r in before],['btc','eth'])
        self.assertEqual(before[0]['legs']['btc']['qty'],10)
        self.assertEqual(before[1]['legs']['btc']['qty'],D('6.30'))
        self.assertEqual(before[0]['state']['cash'],9999)
        self.assertEqual(before[1]['state']['cash'],D('10017.30575'))
        self.assertEqual(engine.peak_equity,10000)

    def test_maintenance_mark_and_pretrade_hooks_preserve_forced_exit(self):
        event=dict(time_ms=60000,kind='source',instruction=instruction('decrease',full_close=True))
        args=dict(capital='110',two_assets=False,mark=dict(BTC='80',ETH='50'),source_events=[event])
        engine,tool,observations,before=self.make(**args)
        baseline,plain,_,_=self.make(hooks=False,**args)
        tool.advance_to(60000);plain.advance_to(60000)
        self.assertEqual(financial_state(engine),financial_state(baseline))
        self.assertEqual(engine.cash,D('-90.9'))
        self.assertEqual(engine.snapshot()['commission'],D('.9'))
        self.assertEqual(engine.forced_exits,1)
        self.assertEqual(engine.peak_equity,110)
        self.assertEqual(before[0]['legs']['btc']['qty'],0)
        minute=next(row for _,row,kind in observations if kind=='minute_mark')
        self.assertEqual(minute['gross'],800)
        self.assertEqual(minute['equity'],D('-90.5'))
        post=next(row for _,row,kind in observations if kind=='post_maintenance')
        self.assertEqual(post['gross'],0)
        self.assertEqual(post['equity'],D('-90.9'))

    def test_callback_payload_mutation_cannot_change_native_evidence(self):
        event=dict(time_ms=60000,kind='source',instruction=instruction('decrease',fraction='.37'))
        engine,tool,_,_=self.make(source_events=[event])
        baseline,plain,_,_=self.make(hooks=False,source_events=[event])
        def before(t,row):row.update(fraction='1',leg_id='incorrect')
        def observer(t,row,kind):row.update(cash=D('999999'),event_type='incorrect')
        tool.before_source=before;tool.native_observer=observer
        tool.advance_to(60000);plain.advance_to(60000)
        self.assertEqual(financial_state(engine),financial_state(baseline))
        self.assertEqual(tool._events[60000][-1]['instruction']['fraction'],'.37')

    def test_custom_execution_provenance_does_not_change_fill_arithmetic(self):
        engine,tool,_,_=self.make(two_assets=False)
        tool.tape=AggregateTradeTape([dict(asset='BTC',time_ms=101,aggregate_id=1,price='110')],
            [dict(asset='BTC',start_ms=0,end_ms=120000,source_id='fixture',verified=True)])
        tool.execution_label='development_agent_action'
        result=tool.submit(request_id='arbitrary',account='fixture',run_id='hooks',leg_id='btc',
            observation_time_ms=0,submission_time_ms=100,decision_tool_elapsed_ms=100,
            quantity='3.714159',latency_kind='measured_wall_clock')
        self.assertEqual(result['status'],'pending');tool.advance_to(101)
        receipt=tool.status('arbitrary')
        self.assertEqual(D(receipt['fee']),D('3.714159')*D('110')*D('.0005'))
        self.assertEqual(D(receipt['realised_pnl']),D('3.714159')*D('10'))
        self.assertEqual(receipt['latency_kind'],'measured_wall_clock')
        self.assertEqual(engine.journal[-1]['reason'],'development_agent_action')
        self.assertEqual(engine.legs['btc']['qty'],D('6.285841'))


@accounting_context
def historical_verification(expanded,root,output):
    """Both hooked paths versus saved real baseline; no data acquisition required."""
    import duckdb
    start=time.perf_counter();pins=[]
    manifest=json.loads((expanded/'run-manifest.json').read_text())
    pins.append(dict(path=str(expanded/'run-manifest.json'),sha256=sha(expanded/'run-manifest.json')))
    for f in manifest['source_artifacts']:
        if f['path'] in ('config.json','segments.json','source_instructions.parquet'):
            pins.append(verify_file(expanded/f['path'],f['sha256']))
    config=json.loads((expanded/'config.json').read_text())
    window=next(w for w in config['windows'] if w['id']=='carry_in')
    segment=next(s for s in json.loads((expanded/'segments.json').read_text()) if s['window_id']=='carry_in')
    con=duckdb.connect()
    instructions=rows(con,'SELECT * FROM read_parquet(?) WHERE window_id=? ORDER BY source_sequence',
        [str(expanded/'source_instructions.parquet'),'carry_in'])
    market=Market.load(root,[window]);events=ordinary_events(window,segment,instructions,market)
    for pin in market.inputs:
        pins.append(dict(pin,path=str(root/pin['path']) if not Path(pin['path']).is_absolute() else pin['path']))
    regressions=[]
    for capital,regime in [('10000','A'),('2500','C')]:
        rates=config['regimes'][regime];engine=Engine(capital,rates['initial'],rates['maintenance'],config['commission'])
        observed=[];before=[];sequence=[]
        def observe(t,row,kind):
            observed.append(dict(time_ms=t,kind=kind,state=row));sequence.append((t,kind))
        def pretrade(t,row):
            if row['decision_time_ms']!=t:raise AssertionError('Pre-source hook time differs from retrospective instruction arrival.')
            before.append(dict(time_ms=t,source_id=row['source_id'],state=engine.snapshot(),
                peak_equity=engine.peak_equity,existing_source_ids=[r.get('source_id') for r in engine.journal]))
            sequence.append((t,'before_source'))
        tool=ExecutionTool(engine,account=window['account'],run_id='hook-audit:'+regime+'_'+capital,
            tape=AggregateTradeTape([],[]),start_ms=window['start_ms'],end_ms=segment['effective_end_ms'],
            events=events,before_source=pretrade,native_observer=observe)
        scenario=regime+'_'+capital
        saved_accounts=authenticated_saved_rows(con,expanded,manifest,'account_snapshots','carry_in',scenario,pins)
        actual=[]
        for saved in saved_accounts:
            tool.advance_to(saved['time_ms']);actual.append(dict(time_ms=tool.current_time_ms,**engine.snapshot()))
        tool.advance_to(segment['effective_end_ms']-1)
        journal=authenticated_saved_rows(con,expanded,manifest,'execution_journal','carry_in',scenario,pins)
        fills=authenticated_saved_rows(con,expanded,manifest,'simulated_fills','carry_in',scenario,pins)
        saved=authenticated_saved_rows(con,expanded,manifest,'scenario_summary','carry_in',scenario,pins)[0]
        metrics=dict(engine.snapshot(),peak_equity=engine.peak_equity,min_equity=engine.min_equity,
            max_drawdown=engine.max_drawdown,peak_gross=engine.peak_gross,peak_leverage=engine.peak_leverage,
            peak_initial=engine.peak_initial,max_reconciliation_error=engine.max_reconciliation_error)
        checks=dict(journal=compare_records(engine.journal,journal),fills=compare_records(engine.fills,fills),
            accounts=compare_records(actual,saved_accounts),final_state_and_extrema=compare_records([metrics],[saved]))
        if len(before)!=sum(e['kind']=='source' for e in events):raise AssertionError('Missing or duplicate pre-source hook.')
        if any(b[0]<a[0] for a,b in zip(sequence,sequence[1:])):raise AssertionError('Observer time regressed.')
        funding_rows=[r for r in engine.journal if r['event_type']=='funding']
        final_funding={r['time_ms']:r for r in funding_rows}
        emitted=[r for r in observed if r['kind']=='funding']
        if len(emitted)!=len(final_funding):raise AssertionError('Funding hook exposes duplicate/intermediate settlement states.')
        if any(r['state']!=final_funding[r['time_ms']] for r in emitted):raise AssertionError('Funding callback is not the final atomic settlement state.')
        result=dict(scenario_id=scenario,window_id='carry_in',pass_=all(c['pass_'] for c in checks.values()),checks=checks,
            pre_source_callbacks=len(before),native_callback_kinds=dict(Counter(r['kind'] for r in observed)),
            pre_source_examples=serial(before[:3]),first_native_examples=serial(observed[:6]),
            chronology_and_atomic_funding_passed=True,
            final_state_and_extrema=serial(metrics),comparison='Exact Decimal equality against authenticated saved outputs, no numerical tolerance.')
        regressions.append(result)
    con.close()
    value=dict(status='passed' if all(r['pass_'] for r in regressions) else 'failed',
        historical_regressions=regressions,elapsed_seconds=time.perf_counter()-start,
        peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        input_files=pins,network_requests=0,
        code=[dict(path=str(p.resolve()),sha256=sha(p)) for p in [Path(__file__),
            Path(__file__).parents[1]/'scripts/gmx_pilot/execution_tool.py',
            Path(__file__).parents[1]/'scripts/gmx_pilot/engine.py',
            Path(__file__).parents[1]/'scripts/gmx_pilot/accounting_context.py',
            Path(__file__).parents[1]/'scripts/gmx_pilot/execution_verification.py']],
        command='PYTHONPATH=scripts '+sys.executable+' tests/test_gmx_execution_runtime_hooks.py --historical',
        scope='Both observer hooks enabled in all calls; no discretionary intervention. Synthetic hook/execution tests are separate from these real historical regressions.')
    save_json(output,value)
    if value['status']!='passed':raise AssertionError('Hooked real baseline differs from saved accounting.')
    return value


if __name__=='__main__':
    if '--historical' in sys.argv:
        value=historical_verification(BASE/'outputs/gmx-accounting-validation/expanded',DATA,
            BASE/'outputs/monitor-system/execution-hooks-verification.json')
        print(json.dumps({k:v for k,v in value.items() if k not in ('input_files','historical_regressions')}))
    else:unittest.main()
