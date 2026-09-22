"""Measured/reflection mechanics fixtures; no policy, wording or lesson targets."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.engine import Engine
from gmx_pilot.execution_tool import AggregateTradeTape, ExecutionTool
from gmx_pilot.runtime_state import execution_checkpoint
from gmx_pilot.reflection import ledger_measurement_state, measure_period, replay_alternative

D=Decimal


def fixture(events=()):
    tape=AggregateTradeTape([
        dict(asset='BTC',time_ms=101,aggregate_id=1,price='110',source_id='fixture:1'),
        dict(asset='BTC',time_ms=201,aggregate_id=2,price='120',source_id='fixture:2'),
        dict(asset='BTC',time_ms=60101,aggregate_id=3,price='105',source_id='fixture:3')],
        [dict(asset='BTC',start_ms=0,end_ms=120000,verified=True,source_id='fixture')])
    native=[dict(kind='mark',time_ms=60000,prices={'BTC':'105','ETH':'50'}),*events]
    def factory():
        engine=Engine('10000','.1','.005');engine.mark(0,{'BTC':'100','ETH':'50'})
        return ExecutionTool(engine,account='a',run_id='r',tape=tape,start_ms=0,end_ms=120000,events=native)
    tool=factory()
    tool.engine.instruction(dict(leg_id='btc',asset='BTC',side=1,kind='increase',notional='1000',source_id='open'),0)
    return tool,factory


class MeasurementTests(unittest.TestCase):
    def test_period_changes_reconcile_and_keep_explicit_units_and_incomplete_followup(self):
        tool,_=fixture()
        before=ledger_measurement_state(tool.engine)
        tool.engine.mark(100,{'BTC':'110','ETH':'50'})
        tool.engine._reduce(tool.engine.legs['btc'],D('.123'),101,'intervention','fixture')
        after=ledger_measurement_state(tool.engine)
        m=measure_period(before,after,start_ms=0,end_ms=101,requested_end_ms=1000,
                         available_at_ms=200,provenance='deterministic_fixture')
        self.assertEqual(D(m['account_changes']['equity']),D('99.93235'))
        self.assertEqual(D(m['account_changes']['commission']),D('.06765'))
        self.assertEqual(D(m['account_changes']['realised']),D('12.3'))
        self.assertEqual(D(m['account_changes']['unrealised']),D('87.7'))
        self.assertEqual(D(m['equity_change_reconciliation_error']),0)
        self.assertEqual(m['period']['missing_followup_ms'],899)
        self.assertEqual(m['units']['account_changes'],'USDT')
        self.assertNotIn('forecast_target',m)

    def test_future_endpoint_and_inconsistent_accounting_rejected(self):
        tool,_=fixture();before=ledger_measurement_state(tool.engine)
        with self.assertRaises(ValueError):
            measure_period(before,before,start_ms=0,end_ms=101,requested_end_ms=101,
                           available_at_ms=100,provenance='observed_policy_ledger')
        corrupt=dict(before,equity='10001')
        with self.assertRaises(ArithmeticError):
            measure_period(before,corrupt,start_ms=0,end_ms=100,requested_end_ms=100,
                           available_at_ms=100,provenance='observed_policy_ledger')


class AlternativeReplayTests(unittest.TestCase):
    def test_arbitrary_reduction_then_funding_and_original_unchanged(self):
        funding=dict(kind='funding',time_ms=150,events=[dict(asset='BTC',rate='.001',valuation_price='110',source_id='fund')])
        tool,factory=fixture([funding]);checkpoint=execution_checkpoint(tool)
        original=deepcopy(checkpoint)
        result=replay_alternative(factory,checkpoint,[dict(kind='reduce',leg_id='btc',quantity='1.237',
            decision_tool_elapsed_ms=100,request_id='arbitrary')],available_until_ms=200,requested_end_ms=200)
        self.assertEqual(execution_checkpoint(tool),original)
        self.assertEqual(checkpoint,original)
        receipt=result['actions'][0]['receipt']
        self.assertEqual(receipt['status'],'filled')
        self.assertEqual(receipt['execution_time_ms'],101)
        self.assertEqual(D(receipt['filled_quantity']),D('1.237'))
        self.assertEqual(D(receipt['fee']),D('.068035'))
        self.assertEqual(D(result['positions'][0]['qty']),D('8.763'))
        self.assertEqual(D(result['measurements']['account_changes']['funding']),D('-.96393'))
        self.assertFalse(result['observed_historical_outcome'])
        self.assertEqual(result['provenance'],'alternative_action_replay')
        self.assertFalse(result['incomplete_followup'])

    def test_close_vs_hold_are_supported_without_forcing_either(self):
        tool,factory=fixture();checkpoint=execution_checkpoint(tool)
        held=replay_alternative(factory,checkpoint,[dict(kind='hold')],available_until_ms=60100,requested_end_ms=60100)
        closed=replay_alternative(factory,checkpoint,[dict(kind='close',leg_id='btc',offset_ms=100)],
                                  available_until_ms=60100,requested_end_ms=60100)
        self.assertEqual(D(held['positions'][0]['qty']),D(10))
        self.assertEqual(D(closed['positions'][0]['qty']),D(0))
        self.assertEqual(closed['actions'][0]['receipt']['execution_time_ms'],101)
        self.assertEqual(held['actions'][0]['status'],'hold')

    def test_future_fill_and_native_event_are_not_exposed(self):
        source=dict(kind='source',time_ms=60000,instruction=dict(leg_id='btc',asset='BTC',side=1,
                    kind='increase',notional='999',source_id='future_source'))
        tool,factory=fixture([source]);checkpoint=execution_checkpoint(tool)
        result=replay_alternative(factory,checkpoint,[dict(kind='close',leg_id='btc',offset_ms=200)],
                                  available_until_ms=200,requested_end_ms=90000)
        receipt=result['actions'][0]['receipt']
        self.assertEqual(receipt['status'],'pending_followup')
        self.assertNotIn('execution_price',receipt)
        self.assertNotIn('execution_time_ms',receipt)
        self.assertEqual(result['measured_end_ms'],200)
        self.assertTrue(result['incomplete_followup'])
        self.assertEqual(result['measurements']['period']['missing_followup_ms'],89800)
        self.assertFalse(any(row.get('source_id')=='future_source' for row in result['event_refs']))
        self.assertEqual(D(result['positions'][0]['qty']),D(10))

    def test_unavailable_future_tape_error_does_not_become_known_rejection(self):
        tool,factory=fixture();checkpoint=execution_checkpoint(tool)
        result=replay_alternative(factory,checkpoint,[dict(kind='close',leg_id='btc',
            decision_tool_elapsed_ms=200000)],available_until_ms=100,requested_end_ms=100)
        receipt=result['actions'][0]['receipt']
        self.assertEqual(receipt['status'],'pending_followup')
        self.assertEqual(receipt['error_code'],'eligible_quote_unresolved')
        self.assertNotIn('completed_at_ms',receipt)
        self.assertNotIn('execution_time_ms',receipt)
        self.assertEqual(D(result['positions'][0]['qty']),D(10))
        self.assertTrue(result['execution_followup_incomplete'])

    def test_already_pending_request_is_preserved_as_context(self):
        tool,factory=fixture()
        tool.submit(request_id='existing',account='a',run_id='r',leg_id='btc',observation_time_ms=0,
            submission_time_ms=100,decision_tool_elapsed_ms=100,quantity='1.137')
        checkpoint=execution_checkpoint(tool)
        result=replay_alternative(factory,checkpoint,[],available_until_ms=101,requested_end_ms=101)
        self.assertEqual(result['settings']['inherited_pending_request_ids'],['existing'])
        self.assertEqual(result['inherited_pending_receipts'][0]['status'],'filled')
        self.assertEqual(D(result['positions'][0]['qty']),D('8.863'))
        self.assertEqual(tool.status('existing')['status'],'pending')

    def test_duplicate_requests_do_not_double_execute_and_conflict_stays_error(self):
        tool,factory=fixture();checkpoint=execution_checkpoint(tool)
        action=dict(kind='reduce',leg_id='btc',quantity='1.137',request_id='repeat',offset_ms=100)
        result=replay_alternative(factory,checkpoint,[action,dict(action),dict(action,quantity='2')],
                                  available_until_ms=101,requested_end_ms=101)
        self.assertEqual(len([r for r in result['event_refs'] if r['event_type']=='intervention']),1)
        self.assertEqual(D(result['positions'][0]['qty']),D('8.863'))
        self.assertEqual(result['actions'][2]['receipt']['error_code'],'request_id_conflict')

    def test_invalid_quantity_returns_adapter_error_and_later_native_state_still_advances(self):
        tool,factory=fixture();checkpoint=execution_checkpoint(tool)
        result=replay_alternative(factory,checkpoint,[dict(kind='reduce',leg_id='btc',quantity='11')],
                                  available_until_ms=60000,requested_end_ms=60000)
        self.assertEqual(result['actions'][0]['receipt']['error_code'],'quantity_exceeds_holding')
        self.assertEqual(D(result['positions'][0]['qty']),D(10))
        self.assertEqual(D(result['after']['unrealised']),D(50))

    def test_native_end_caps_measurement_and_outside_actions_are_not_evaluated(self):
        tool,factory=fixture();checkpoint=execution_checkpoint(tool)
        result=replay_alternative(factory,checkpoint,[dict(kind='close',leg_id='btc',offset_ms=200000)],
                                  available_until_ms=300000,requested_end_ms=250000)
        self.assertEqual(result['measured_end_ms'],119999)
        self.assertIn('exclusive_native_coverage_end',result['missing_followup_reasons'])
        self.assertEqual(result['actions'][0]['status'],'not_evaluated')
        self.assertEqual(D(result['positions'][0]['qty']),D(10))

    def test_ineligible_checkpoint_cannot_replay(self):
        tool,factory=fixture();tool.advance_to(100)
        with self.assertRaises(ValueError):
            replay_alternative(factory,execution_checkpoint(tool),[],available_until_ms=99,requested_end_ms=500)


if __name__=='__main__':
    unittest.main()
