"""Deterministic software ledger fixtures, NOT extra historical accounts."""
from copy import deepcopy
from decimal import Decimal, getcontext
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.engine import Engine
from gmx_pilot.execution_tool import AggregateTradeTape, ExecutionTool, ExecutionError
D = Decimal


def tape(rows=((101, 1, '110'), (101, 2, '111'), (201, 3, '120'), (60001, 4, '130')),
         coverage=None, gaps=()):
    return AggregateTradeTape([dict(asset='BTC', time_ms=t, aggregate_id=i, price=p) for t,i,p in rows],
        coverage or [dict(asset='BTC', start_ms=0, end_ms=120000, verified=True, source_id='synthetic_fixture')], gaps)


def instruction(kind='increase', leg='btc', asset='BTC', side=1, **extra):
    return dict(leg_id=leg, asset=asset, side=side, kind=kind, source_id='fixture_source', **extra)


def make(side=1, capital='10000', events=(), prices=None, trades=None, quantity='10'):
    e = Engine(capital, '.1', '.005')
    e.mark(0, prices or {'BTC':'100', 'ETH':'50'})
    e.instruction(instruction(side=side, notional=str(D(quantity)*100)), 0)
    events=list(events)
    if not any(x['kind']=='mark' and x['time_ms']==60000 for x in events):
        events.append(dict(time_ms=60000,kind='mark',prices=prices or {'BTC':'100','ETH':'50'}))
    tool=ExecutionTool(e, account='a', run_id='r', tape=trades or tape(), start_ms=0, end_ms=120000,
                       events=events, source_links={'btc':['gmx:v1:source0']})
    return e, tool


def req(tool, key='q', quantity='4', full_close=False, observed=0, elapsed=100, delay=0, **extra):
    kwargs=dict(request_id=key, account='a', run_id='r', leg_id='btc',
                observation_time_ms=observed, submission_time_ms=observed+elapsed,
                decision_tool_elapsed_ms=elapsed, additional_execution_delay_ms=delay,
                quantity=quantity, full_close=full_close)
    kwargs.update(extra)
    return tool.submit(**kwargs)


class RecordedTapeTests(unittest.TestCase):
    def test_strict_later_timestamp_and_equal_timestamp_id(self):
        t=tape(rows=((101,2,'111'),(101,1,'110'),(201,3,'120')))
        self.assertEqual(t.first_after('BTC',100)['aggregate_id'],1)
        self.assertEqual(t.first_after('BTC',101)['aggregate_id'],3)

    def test_verified_quiet_interval_can_fill_later(self):
        t=tape(rows=((90000,1,'110'),))
        self.assertEqual(t.first_after('BTC',0)['time_ms'],90000)

    def test_unverified_missing_boundary_and_unknown_interval(self):
        with self.assertRaisesRegex(ExecutionError,'explicitly verified'):
            AggregateTradeTape([], [dict(asset='BTC',start_ms=0,end_ms=1,source_id='x')])
        t=tape()
        for asset, at, code in [('ETH',0,'missing_partition'),('BTC',120000,'sample_boundary'),('BTC',110000,'sample_boundary')]:
            with self.assertRaises(ExecutionError) as caught:t.first_after(asset,at)
            self.assertEqual(caught.exception.code,code)
        coverage=[dict(asset='BTC',start_ms=0,end_ms=100,verified=True,source_id='x'),
                  dict(asset='BTC',start_ms=200,end_ms=300,verified=True,source_id='y')]
        t=tape(rows=((201,1,'100'),),coverage=coverage)
        with self.assertRaises(ExecutionError) as caught:t.first_after('BTC',50)
        self.assertEqual(caught.exception.code,'unknown_interval')

    def test_touching_verified_partitions_and_suspect_gap(self):
        coverage=[dict(asset='BTC',start_ms=0,end_ms=100,verified=True,source_id='x'),
                  dict(asset='BTC',start_ms=100,end_ms=300,verified=True,source_id='y')]
        t=tape(rows=((201,1,'100'),),coverage=coverage)
        self.assertEqual(t.first_after('BTC',50)['time_ms'],201)
        t=tape(rows=((201,1,'100'),),gaps=[dict(asset='BTC',start_ms=120,end_ms=130)])
        with self.assertRaises(ExecutionError) as caught:t.first_after('BTC',50)
        self.assertEqual(caught.exception.code,'suspect_gap')

    def test_conflicting_duplicate_trade_id_and_nonfinite_prices(self):
        with self.assertRaises(ExecutionError):tape(rows=((101,1,'100'),(102,1,'100')))
        for p in ('NaN','Infinity','-1','0'):
            with self.subTest(price=p),self.assertRaises(ExecutionError):tape(rows=((101,1,p),))
        self.assertEqual(len(tape(rows=((101,1,'100'),(101,1,'100'))).records['BTC']),1)


class ExecutionLedgerTests(unittest.TestCase):
    def setUp(self):
        self.precision=getcontext().prec
        getcontext().prec=60
    def tearDown(self):getcontext().prec=self.precision

    def test_partial_and_full_long_and_short_reconcile(self):
        for side in (1,-1):
            with self.subTest(side=side):
                e,t=make(side=side)
                pending=req(t)
                self.assertEqual(pending['status'],'pending')
                self.assertNotIn('execution_price',pending)
                self.assertNotIn('execution_time_ms',pending)
                t.advance_to(101)
                r=t.status('q')
                self.assertEqual(r['status'],'filled')
                self.assertEqual(D(r['filled_quantity']),4)
                self.assertEqual(D(r['realised_pnl']),side*40)
                self.assertEqual(D(r['fee']),D('.22'))
                self.assertEqual(e.legs['btc']['qty'],side*6)
                self.assertEqual(e.legs['btc']['entry'],100)
                self.assertEqual(e.snapshot()['equity'],D('9999.28')+side*100)
                self.assertEqual(e.snapshot()['initial_margin'],66)
                self.assertEqual(e.snapshot()['maintenance_margin'],D('3.3'))
                req(t,key='close',quantity=None,full_close=True,observed=101,elapsed=0)
                t.advance_to(201)
                self.assertEqual(e.legs['btc']['qty'],0)
                self.assertEqual(e.legs['btc']['entry'],0)
                self.assertEqual(e.snapshot()['gross'],0)
                self.assertEqual(e.cash,D('9998.92')+side*160)
                self.assertEqual(t.status('close')['constituent_source_links'],['gmx:v1:source0'])
                self.assertEqual(e.max_reconciliation_error,0)

    def test_delays_are_counted_once_and_nonzero_delay_changes_price(self):
        for delay, price in [(0,'110'),(101,'130')]:
            e,t=make()
            p=req(t,delay=delay)
            self.assertEqual(p['effective_submission_time_ms'],100+delay)
            t.advance_to(60001)
            r=t.status('q')
            self.assertEqual(r['execution_price'],price)
            self.assertEqual(r['observation_to_fill_ms'],r['execution_time_ms'])
            self.assertGreater(r['execution_time_ms'],r['effective_submission_time_ms'])

    def test_retries_status_and_conflicts_never_double_charge(self):
        e,t=make()
        p=req(t)
        self.assertEqual(req(t),p)
        t.advance_to(101)
        after=deepcopy((e.legs,e.cash,e.journal,e.fills))
        filled=req(t)
        self.assertEqual(filled['status'],'filled')
        self.assertEqual(req(t,quantity='3')['error_code'],'request_id_conflict')
        self.assertEqual((e.legs,e.cash,e.journal,e.fills),after)
        filled['remaining_position']['qty']='garbage'
        self.assertEqual(t.status('q')['remaining_position']['qty'],'6.0')
        self.assertEqual(t.status('missing')['error_code'],'unknown_request')
        # A receipt remains an immutable historical result after subsequent actions.
        prior=t.status('q')
        req(t,key='later',quantity=None,full_close=True,observed=101,elapsed=0)
        t.advance_to(201)
        self.assertEqual(t.status('q'),prior)

    def test_invalid_quantities_and_identities_are_nonmutating(self):
        e,t=make()
        before=deepcopy((e.legs,e.cash,e.journal,e.fills,t.current_time_ms))
        for i,value in enumerate(('0','-1','NaN','sNaN','Infinity','-Infinity','bad',True,1.1,[],{})):
            with self.subTest(value=value):
                result=req(t,key=f'invalid{i}',quantity=value)
                self.assertEqual(result['status'],'rejected')
                self.assertEqual(result['error_code'],'invalid_quantity')
        for i, extra in enumerate(({'quantity':'11'}, {'leg_id':'unknown'}, {'account':'different'},
                                   {'run_id':'different'}, {'full_close':'yes'}, {'full_close':True},
                                   {'quantity':None}, {'decision_tool_elapsed_ms':True},
                                   {'submission_time_ms':101}, {'observation_time_ms':1},
                                   {'additional_execution_delay_ms':-1}, {'additional_execution_delay_ms':1.2})):
            with self.subTest(extra=extra):self.assertEqual(req(t,key=f'other{i}',**extra)['status'],'rejected')
        self.assertEqual(req(t,key='')['error_code'],'invalid_request_id')
        self.assertEqual((e.legs,e.cash,e.journal,e.fills,t.current_time_ms),before)

    def test_closed_unknown_and_same_id_error_status(self):
        e,t=make()
        e.close_leg('btc',0)
        result=req(t)
        self.assertEqual(result['error_code'],'position_already_closed')
        self.assertEqual(req(t),result)

    def test_pending_source_reduction_revalidates_quantity_and_full_close(self):
        events=[dict(time_ms=150,kind='source',instruction=instruction('decrease',fraction='.8'))]
        for full, expected in [(False,'rejected'),(True,'filled')]:
            e,t=make(events=events)
            req(t,quantity=None if full else '4',full_close=full,elapsed=150)
            t.advance_to(201)
            r=t.status('q')
            self.assertEqual(r['status'],expected)
            if full:self.assertEqual(D(r['filled_quantity']),2)
            else:
                self.assertEqual(r['error_code'],'quantity_exceeds_current_holding')
                self.assertEqual(e.legs['btc']['qty'],2)
                self.assertEqual(len(e.fills),2)

    def test_pending_original_full_close_has_no_extra_execution(self):
        events=[dict(time_ms=150,kind='source',instruction=instruction('decrease',full_close=True))]
        e,t=make(events=events)
        req(t,elapsed=150,quantity=None,full_close=True)
        t.advance_to(201)
        self.assertEqual(t.status('q')['error_code'],'position_closed_while_pending')
        self.assertEqual(len(e.fills),2)
        self.assertEqual(e.legs['btc']['qty'],0)

    def test_reopened_episode_cannot_be_closed_by_old_request(self):
        events=[dict(time_ms=150,kind='source',instruction=instruction('decrease',full_close=True)),
                dict(time_ms=180,kind='source',instruction=instruction(notional='500'))]
        e,t=make(events=events)
        req(t,elapsed=180,quantity=None,full_close=True)
        t.advance_to(201)
        self.assertEqual(t.status('q')['error_code'],'position_episode_changed')
        self.assertEqual(e.legs['btc']['qty'],5)

    def test_funding_during_elapsed_time_uses_current_holdings(self):
        events=[dict(time_ms=50,kind='source',instruction=instruction('decrease',fraction='.5')),
                dict(time_ms=90,kind='funding',events=[dict(asset='BTC',rate='.01',valuation_price='100',source_id='f1')])]
        e,t=make(events=events)
        req(t,quantity=None,full_close=True)
        t.advance_to(101)
        self.assertEqual(e.legs['btc']['funding'],-5)
        self.assertEqual(D(t.status('q')['filled_quantity']),5)
        self.assertEqual([r['event_type'] for r in e.journal],['instruction','instruction','funding','intervention'])
        t.advance_to(60000)
        self.assertEqual(e.legs['btc']['funding'],-5)

    def test_atomic_funding_before_source_and_fill_at_same_timestamp(self):
        events=[dict(time_ms=101,kind='source',instruction=instruction('decrease',fraction='.5')),
                dict(time_ms=101,kind='funding',events=[dict(asset='BTC',rate='.01',valuation_price='100',source_id='f1')])]
        e,t=make(events=events)
        req(t,quantity=None,full_close=True)
        t.advance_to(101)
        self.assertEqual(e.legs['btc']['funding'],-10)
        self.assertEqual([r['event_type'] for r in e.journal],['instruction','funding','instruction','intervention'])
        self.assertEqual(D(t.status('q')['filled_quantity']),5)

    def test_minute_maintenance_while_pending_precedes_request(self):
        events=[dict(time_ms=60000,kind='mark',prices={'BTC':'80','ETH':'50'})]
        e,t=make(capital='110',events=events)
        req(t,elapsed=60000,quantity=None,full_close=True)
        t.advance_to(60001)
        self.assertEqual(t.status('q')['error_code'],'position_closed_while_pending')
        self.assertEqual(e.forced_exits,1)
        self.assertEqual(e.legs['btc']['qty'],0)

    def test_execution_quote_maintenance_precedes_discretionary_reduce(self):
        e,t=make(capital='110',trades=tape(rows=((101,1,'80'),)))
        req(t,quantity=None,full_close=True)
        t.advance_to(101)
        self.assertEqual(t.status('q')['error_code'],'maintenance_closed_at_execution_mark')
        self.assertEqual(e.forced_exits,1)
        self.assertFalse(any(r['event_type']=='intervention' for r in e.journal))

    def test_subsequent_source_reductions_close_remainder_noop_and_admit(self):
        events=[dict(time_ms=150,kind='source',instruction=instruction('decrease',fraction='.5')),
                dict(time_ms=160,kind='source',instruction=instruction('decrease',full_close=True)),
                dict(time_ms=170,kind='source',instruction=instruction('decrease',fraction='.5')),
                dict(time_ms=180,kind='source',instruction=instruction(notional='110'))]
        e,t=make(events=events)
        req(t)
        t.advance_to(200)
        src=[r for r in e.journal if r['event_type']=='instruction']
        self.assertEqual([r['status'] for r in src],['accepted','filled','filled','noop','accepted'])
        self.assertEqual(src[1]['quantity_after'],3)
        self.assertEqual(src[2]['quantity_after'],0)
        self.assertEqual(e.legs['btc']['qty'],1)
        self.assertEqual(e.legs['btc']['simulated_episodes'],2)

    def test_last_other_asset_price_is_explicit_and_peak_not_reset(self):
        e,t=make()
        e.instruction(instruction(leg='eth',asset='ETH',notional='500'),0)
        before=e.peak_equity
        req(t,quantity=None,full_close=True)
        t.advance_to(101)
        r=t.status('q')
        self.assertEqual(r['execution_valuations']['ETH']['price'],'50')
        self.assertEqual(r['execution_valuations']['ETH']['time_ms'],0)
        self.assertEqual(r['execution_valuations']['BTC']['time_ms'],101)
        self.assertTrue(r['mixed_valuation_times'])
        self.assertGreater(e.peak_equity,before)
        self.assertEqual(e.prices['ETH'],50)
        self.assertEqual(D(r['account_state']['boundary']),e.peak_equity*D('.9'))

    def test_missing_tape_is_explicit_without_fallback_or_mutation(self):
        e,t=make(trades=tape(rows=((101,1,'110'),)))
        before=deepcopy((e.legs,e.cash,e.journal,e.fills))
        r=req(t,elapsed=102)
        self.assertEqual(r['error_code'],'sample_boundary')
        self.assertEqual((e.legs,e.cash,e.journal,e.fills),before)
        self.assertEqual(t._pending,[])

    def test_multiple_pending_orders_revalidate_and_stay_deterministic(self):
        e,t=make()
        req(t,key='first',quantity='6')
        req(t,key='second',quantity='6')
        t.advance_to(101)
        self.assertEqual(t.status('first')['status'],'filled')
        self.assertEqual(t.status('second')['error_code'],'quantity_exceeds_current_holding')
        self.assertEqual(e.legs['btc']['qty'],4)

    def test_no_intervention_matches_engine_funding_mark_source_order(self):
        funding=[dict(asset='BTC',rate='.01',valuation_price='99',source_id='f')]
        src=instruction('decrease',fraction='.5')
        events=[dict(time_ms=60000,kind='source',instruction=src),
                dict(time_ms=60000,kind='mark',prices={'BTC':'105','ETH':'50'}),
                dict(time_ms=60000,kind='funding',events=funding)]
        baseline,_=make()
        baseline.funding_batch(funding,60000)
        baseline.mark(60000,{'BTC':'105','ETH':'50'})
        baseline.instruction(src,60000)
        e,t=make(events=events)
        t.advance_to(60000)
        self.assertEqual(e.snapshot(),baseline.snapshot())
        self.assertEqual(e.journal,baseline.journal)
        self.assertEqual(e.fills,baseline.fills)
        self.assertEqual(e.peak_equity,baseline.peak_equity)
        self.assertEqual(e.max_drawdown,baseline.max_drawdown)

    def test_equal_time_cross_asset_requests_follow_local_submission_order(self):
        rows=[dict(asset='BTC',time_ms=101,aggregate_id=10000,price='110'),
              dict(asset='ETH',time_ms=101,aggregate_id=1,price='55')]
        cov=[dict(asset=a,start_ms=0,end_ms=120000,verified=True,source_id='fixture') for a in ('BTC','ETH')]
        e,t=make(trades=AggregateTradeTape(rows,cov))
        e.instruction(instruction(leg='eth',asset='ETH',notional='500'),0)
        req(t,key='btc_first',quantity='1')
        req(t,key='eth_second',quantity='1',leg_id='eth')
        t.advance_to(101)
        self.assertEqual([r['request_id'] for r in e.journal if r['event_type']=='intervention'],
                         ['btc_first','eth_second'])
        second=t.status('eth_second')['execution_valuations']['BTC']
        self.assertEqual(second['price'],'110')
        self.assertEqual(second['time_ms'],101)
        self.assertEqual(second['source'],'aggregate_trade:10000')

    def test_native_coverage_and_complete_calendar_are_enforced(self):
        e,_=make()
        with self.assertRaises(ExecutionError) as caught:
            ExecutionTool(e,account='a',run_id='r',tape=tape(),start_ms=0,end_ms=120000,events=[])
        self.assertEqual(caught.exception.code,'incomplete_minute_calendar')
        t=ExecutionTool(e,account='a',run_id='r',tape=tape(),start_ms=0,end_ms=150,events=[])
        self.assertEqual(req(t,elapsed=110)['error_code'],'native_sample_boundary')
        with self.assertRaises(ExecutionError) as caught:t.advance_to(151)
        self.assertEqual(caught.exception.code,'native_sample_boundary')

    def test_flat_minute_skip_and_prevented_liquidation_keep_original_clock(self):
        events=[dict(time_ms=60000,kind='mark',prices={'BTC':'89','ETH':'50'}),
                dict(time_ms=120000,kind='mark',prices={'BTC':'95','ETH':'50'})]
        e=Engine('110','.1','.005');e.mark(0,{'BTC':'100','ETH':'50'})
        e.instruction(instruction(notional='1000'),0)
        t=ExecutionTool(e,account='a',run_id='r',tape=tape(),start_ms=0,end_ms=180000,events=events)
        req(t,quantity='5')
        t.advance_to(120000)
        # Reducing at110 protects the residual from the later89 mark, so the
        # subsequent minute must still run although a baseline could go flat.
        self.assertEqual(e.legs['btc']['qty'],5)
        self.assertEqual(e.prices['BTC'],95)
        e.close_leg('btc',120000)
        last=e.price_time_ms
        t.advance_to(179999)
        self.assertEqual(e.price_time_ms,last)
        flat=Engine('110','.1','.005');flat.mark(0,{'BTC':'100','ETH':'50'})
        ft=ExecutionTool(flat,account='a',run_id='r',tape=tape(),start_ms=0,end_ms=180000,events=events)
        ft.advance_to(120000)
        self.assertEqual(flat.price_time_ms,0)

    def test_no_future_candidate_in_decision_receipt(self):
        results=[]
        for price in ('110','999999'):
            e,t=make(trades=tape(rows=((101,1,price),)))
            results.append(req(t))
        self.assertEqual(results[0],results[1])


if __name__=='__main__':unittest.main()
