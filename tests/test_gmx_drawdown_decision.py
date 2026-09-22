import json
from pathlib import Path
import sys
import unittest
from decimal import Decimal as D

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.drawdown_decision import authenticate_selected_state, completed_history, known_state, position_state, restore_holdings


def event(seq=0, time=60000, leg='a', side=1, before='0', after='2', entry_before='0', entry_after='100', fee='0.1'):
    return dict(event_sequence=seq,time_ms=time,leg_id=leg,asset='BTC',side=side,event_type='instruction',
        quantity_before=before,quantity_after=after,entry_before=entry_before,entry_after=entry_after,
        commission_delta=fee,realised_delta='0',funding_delta='0',source_id=f's{seq}',source_time_ms=time-1)


def account():
    return dict(cash='999.9', equity='989.9', unrealised='-10', realised='0',commission='0.1',funding='0',
        gross='190',initial_margin='19',maintenance_margin='0.95',available_margin='970.9',maintenance_headroom='988.95')


class DecisionTests(unittest.TestCase):
    def test_native_cutoff_preserves_same_time_preinstruction(self):
        rows=[event(),event(1,before='2',after='3',entry_before='100',entry_after='100')]
        before=restore_holdings(rows,0,60000)
        after=restore_holdings(rows,1,60000)
        self.assertEqual(before['a']['qty'],D(2))
        self.assertEqual(after['a']['qty'],D(3))
        self.assertEqual(before['a']['source_ids'],['s0'])

    def test_missing_or_future_journal_fails(self):
        with self.assertRaisesRegex(ValueError,'Missing earlier'):restore_holdings([event(1)],1,60000)
        with self.assertRaisesRegex(ValueError,'Future'):restore_holdings([event(time=60001)],0,60000)
        with self.assertRaisesRegex(ArithmeticError,'continuity'):restore_holdings([event(before='1')],0,60000)

    def test_completed_candles_and_funding_exclude_future(self):
        candles=[dict(symbol='BTCUSDT',open_time_ms=0,completed_at_ms=60000,close_raw='9'),
                 dict(symbol='BTCUSDT',open_time_ms=60000,completed_at_ms=120000,high_raw='FUTURE')]
        funding=[dict(symbol='BTCUSDT',settlement_time_ms=x,funding_rate_raw=str(x)) for x in (0,59999,60000,60001)]
        result=completed_history(candles,funding,60000)
        self.assertEqual(result['assets']['BTC']['completed_candle_count'],1)
        self.assertEqual([r['settlement_time_ms'] for r in result['assets']['BTC']['signed_past_funding']],[0,59999])
        self.assertNotIn('FUTURE',json.dumps(result))

    def test_quantities_costs_and_cash_reconcile(self):
        legs=restore_holdings([event()],0,60000)
        sources={'s0':dict(source_id='s0',source_time_ms=59999)}
        groups,parts=position_state(legs,{'BTC':'95','ETH':'1'},account(),D(1000),D('.1'),D('.005'),60000,sources)
        self.assertEqual(groups[0]['unrealised_pnl'],D(-10))
        self.assertEqual(parts[0]['net_contribution_to_date'],D('-10.1'))
        self.assertEqual(parts[0]['age_ms'],0)
        bad=dict(account(),equity='999')
        with self.assertRaisesRegex(ArithmeticError,'equity'):position_state(legs,{'BTC':'95'},bad,D(1000),D('.1'),D('.005'),60000,sources)

    def test_opposing_positions_stay_separate(self):
        legs=restore_holdings([event(),event(1,leg='b',side=-1,after='-2')],1,60000)
        a=dict(account(),cash='999.8',equity='999.8',unrealised='0',commission='0.2',gross='380',initial_margin='38',
            maintenance_margin='1.9',available_margin='961.8',maintenance_headroom='997.9')
        src={f's{i}':dict(source_time_ms=59999) for i in range(2)}
        groups,parts=position_state(legs,{'BTC':'95'},a,D(1000),D('.1'),D('.005'),60000,src)
        self.assertEqual(len(groups),2)
        self.assertEqual({g['direction'] for g in groups},{'long','short'})
        self.assertEqual(sum(g['dollar_size'] for g in groups),D(380))

    def test_whitelist_drops_future_outcomes_and_pending_instruction(self):
        selection=dict(window_id='w',scenario_id='A_1000',account_address='addr',time_ms=60000,valuation_time_ms=60000,
            running_peak='1000',observation_kind='snapshot',applied_through_event_sequence=0,account=account(),
            observation_convention='Post-loop snapshot',future_max_drawdown='0.99',first_breach_time_ms=120000,
            selection_category='recovery',instruction={'asset':'BTC'})
        config=dict(regimes={'A':dict(initial='0.1',maintenance='0.005')},commission='0.0005',slippage='0')
        state=known_state(selection,config,[event()],{'BTC':'95','ETH':'1'},
            {'s0':dict(source_time_ms=59999)},completed_history([],[],60000))
        blob=json.dumps(state,default=str)
        for term in ('future_max_drawdown','first_breach_time_ms','selection_category','"instruction"'):
            self.assertNotIn(term,blob)
        self.assertEqual(state['drawdown_monitor']['drawdown_fraction'],D('.0101'))
        self.assertEqual(state['drawdown_monitor']['allowances'][0]['signed_remaining_headroom'],D('89.9'))

    def test_already_breached_state_not_manufactured_safe(self):
        selection=dict(window_id='w',scenario_id='A_1000',account_address='addr',time_ms=60000,valuation_time_ms=60000,
            running_peak='2000',observation_kind='snapshot',applied_through_event_sequence=0,account=account(),observation_convention='snapshot')
        config=dict(regimes={'A':dict(initial='.1',maintenance='.005')},commission='.0005',slippage='0')
        with self.assertRaisesRegex(ValueError,'already beyond'):
            known_state(selection,config,[event()],{'BTC':'95','ETH':'1'},{'s0':dict(source_time_ms=59999)},{})

    def test_selected_saved_state_and_cutoff_authenticated(self):
        a=account()
        row=dict(event(),pre_decision_json=json.dumps(dict(account=a,prices={'BTC':'95','ETH':'1'},valuation_time_ms=60000)),
                 _saved_part='part.parquet',_saved_row_index=12)
        sel=dict(observation_kind='pre_instruction',event_sequence=0,valuation_time_ms=60000,time_ms=60000,
                 applied_through_event_sequence=-1,account=a)
        checked,pins=authenticate_selected_state(None,sel,[row],{'BTC':'95','ETH':'1'})
        self.assertEqual(checked['saved_state_location']['row_index'],12)
        with self.assertRaisesRegex(ValueError,'cutoff'):
            authenticate_selected_state(None,dict(sel,applied_through_event_sequence=0),[row],{'BTC':'95','ETH':'1'})
        with self.assertRaisesRegex(ArithmeticError,'selected equity'):
            authenticate_selected_state(None,dict(sel,account=dict(a,equity='1000')),[row],{'BTC':'95','ETH':'1'})

    def test_reopened_age_uses_current_episode(self):
        rows=[event(),event(1,time=120000,before='2',after='0',entry_before='100',entry_after='0'),
              event(2,time=180000,after='1')]
        leg=restore_holdings(rows,2,180000)['a']
        self.assertEqual(leg['first_opened_at_ms'],60000)
        self.assertEqual(leg['opened_at_ms'],180000)


if __name__=='__main__':unittest.main()
