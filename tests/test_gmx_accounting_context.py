"""Accounting must remain identical when diagnostic modules share its process."""
from decimal import (Decimal, FloatOperation, Inexact, InvalidOperation, ROUND_FLOOR,
                     ROUND_HALF_EVEN, ROUND_UP, Rounded, getcontext, localcontext)
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from gmx_pilot.data import serial
from gmx_pilot.engine import Engine
from gmx_pilot.execution_tool import AggregateTradeTape, ExecutionTool


def context_state(ctx):
    return (ctx.prec, ctx.rounding, ctx.Emin, ctx.Emax, ctx.capitals, ctx.clamp,
            dict(ctx.flags), dict(ctx.traps))


def action(kind='increase', *, leg='long', side=1, **fields):
    return dict(leg_id=leg, asset='BTC', side=side, kind=kind, **fields)


def ledger_result(engine, time_ms):
    return serial(dict(account=engine.snapshot(), positions=engine.position_rows(time_ms),
                       combined=engine.combined_rows(time_ms), journal=engine.journal,
                       fills=engine.fills, peak_equity=engine.peak_equity,
                       max_drawdown=engine.max_drawdown,
                       max_reconciliation_error=engine.max_reconciliation_error))


def engine_case():
    engine = Engine('10000', '.1', '.005')
    engine.mark(0, {'BTC': '7', 'ETH': '5'})
    engine.instruction(action(notional='100.123456789012345678901234567890123456789'), 1)
    engine.instruction(action(leg='short', side=-1, notional='47.98765432109876543210987654321'), 2)
    engine.mark(100, {'BTC': '8.12345678901234567890123456789', 'ETH': '5'})
    engine.instruction(action(notional='11.98765432109876543210987654321'), 100)
    engine.funding_batch([dict(asset='BTC', rate='.0001234567890123456789',
                              valuation_price='8.01234567890123456789', source_id='settlement')], 110)
    engine.instruction(action('decrease', fraction_numerator_raw='2', fraction_denominator_raw='7'), 120)
    engine.close_leg('short', 130)
    return ledger_result(engine, 130)


def execution_case():
    engine = Engine('10000', '.1', '.005')
    engine.mark(0, {'BTC': '7', 'ETH': '5'})
    engine.instruction(action(notional='100'), 0)
    tape = AggregateTradeTape(
        [dict(asset='BTC', time_ms=150, aggregate_id=1, price='8.1234567890123456789', source_id='first'),
         dict(asset='BTC', time_ms=250, aggregate_id=2, price='9.9876543210987654321', source_id='second')],
        [dict(asset='BTC', start_ms=0, end_ms=120000, verified=True, source_id='fixture')])
    events = [dict(kind='mark', time_ms=60000, prices={'BTC': '10', 'ETH': '5'}),
              dict(kind='funding', time_ms=125, events=[dict(asset='BTC', source_id='funding',
                   rate='.0001234567890123456789', valuation_price='7')])]
    tool = ExecutionTool(engine, account='account', run_id='run', tape=tape,
                         start_ms=0, end_ms=120000, events=events)
    pending = tool.submit(request_id='partial', account='account', run_id='run', leg_id='long',
        observation_time_ms=0, submission_time_ms=100, decision_tool_elapsed_ms=100,
        quantity='3.12345678901234567890123456789012345678901234567890123456789')
    tool.advance_to(150)
    partial = tool.status('partial')
    tool.submit(request_id='close', account='account', run_id='run', leg_id='long',
        observation_time_ms=150, submission_time_ms=150, decision_tool_elapsed_ms=0, full_close=True)
    tool.advance_to(250)
    return dict(pending=pending, partial=partial, close=tool.status('close'),
                ledger=ledger_result(engine, 250))


class AccountingContextTests(unittest.TestCase):
    def assert_context_independent(self, run):
        with localcontext() as ctx:
            ctx.prec = 60
            ctx.rounding = ROUND_HALF_EVEN
            ctx.traps[Inexact] = ctx.traps[Rounded] = False
            expected = run()
        for precision, rounding in ((7, ROUND_FLOOR), (90, ROUND_UP)):
            with self.subTest(precision=precision, rounding=rounding), localcontext() as ctx:
                ctx.prec, ctx.rounding = precision, rounding
                ctx.Emin, ctx.Emax, ctx.clamp = -9, 9, 1
                ctx.traps[Inexact] = ctx.traps[Rounded] = True
                ctx.flags[FloatOperation] = True
                before = context_state(ctx)
                actual = run()
                after = context_state(ctx)
                self.assertEqual(actual, expected)
                self.assertEqual(after, before, 'Accounting changed its caller Decimal context or flags')
        return expected

    def test_engine_account_positions_fills_and_costs_ignore_caller_context(self):
        result = self.assert_context_independent(engine_case)
        self.assertTrue(any(r['event_type'] == 'funding' for r in result['journal']))
        self.assertEqual(len(result['fills']), 5)

    def test_adapter_fraction_receipts_and_pending_funding_ignore_caller_context(self):
        result = self.assert_context_independent(execution_case)
        self.assertEqual(result['partial']['status'], 'filled')
        self.assertEqual(result['close']['status'], 'filled')
        self.assertEqual(result['close']['remaining_position']['qty'], '0')
        self.assertTrue(any(r['event_type'] == 'funding' for r in result['ledger']['journal']))

    def test_baseline_quantity_has_original_sixty_digit_rounding(self):
        with localcontext() as ctx:
            ctx.prec, ctx.rounding = 6, ROUND_UP
            engine = Engine('10000', '.1', '.005')
            engine.mark(0, {'BTC': '7', 'ETH': '5'})
            engine.instruction(action(notional='1'), 1)
            self.assertEqual(str(engine.legs['long']['qty']),
                '0.142857142857142857142857142857142857142857142857142857142857')

    def test_failed_accounting_and_rejected_request_restore_caller_context(self):
        with localcontext() as ctx:
            ctx.prec, ctx.rounding = 7, ROUND_FLOOR
            ctx.traps[InvalidOperation] = False
            ctx.flags[FloatOperation] = True
            before = context_state(ctx)
            engine = Engine('10000', '.1', '.005')
            with self.assertRaises(InvalidOperation):
                engine.mark(0, {'BTC': 'not-a-decimal', 'ETH': '5'})
            self.assertEqual(context_state(ctx), before)
            engine.mark(0, {'BTC': '7', 'ETH': '5'})
            engine.instruction(action(notional='100'), 0)
            tool = ExecutionTool(engine, account='a', run_id='r',
                tape=AggregateTradeTape([], []), start_ms=0, end_ms=1000)
            receipt = tool.submit(request_id='invalid', account='a', run_id='r', leg_id='long',
                observation_time_ms=0, submission_time_ms=0, decision_tool_elapsed_ms=0,
                quantity='not-a-decimal')
            self.assertEqual(receipt['error_code'], 'invalid_quantity')
            self.assertEqual(context_state(ctx), before)

    def test_engine_import_does_not_change_caller_context(self):
        code = """
import json
from decimal import getcontext, ROUND_FLOOR
getcontext().prec = 7
getcontext().rounding = ROUND_FLOOR
before = str(getcontext())
import gmx_pilot.engine
import gmx_pilot.execution_tool
print(json.dumps(dict(unchanged=before == str(getcontext()))))
"""
        result = self.run_python(code)
        self.assertTrue(result['unchanged'])

    def test_trigger_import_order_cannot_change_engine_account_or_fills(self):
        outputs = []
        for names in (('engine', 'monitor_triggers'), ('monitor_triggers', 'engine')):
            code = """
import importlib, json
from decimal import getcontext, ROUND_FLOOR
getcontext().prec = 7
getcontext().rounding = ROUND_FLOOR
for name in %r:
    importlib.import_module('gmx_pilot.' + name)
from gmx_pilot.engine import Engine
from gmx_pilot.data import serial
e = Engine('10000', '.1', '.005')
e.mark(0, {'BTC':'7', 'ETH':'5'})
e.instruction(dict(leg_id='long',asset='BTC',side=1,kind='increase',notional='1'),1)
e.mark(2, {'BTC':'11', 'ETH':'5'})
e.instruction(dict(leg_id='long',asset='BTC',side=1,kind='decrease',fraction_numerator_raw='2',fraction_denominator_raw='7'),2)
print(json.dumps(serial(dict(account=e.snapshot(),fills=e.fills,positions=e.position_rows(2))),sort_keys=True))
""" % (names,)
            outputs.append(self.run_python(code))
        self.assertEqual(outputs[0], outputs[1])

    @staticmethod
    def run_python(code):
        prelude = 'import sys; sys.path.insert(0, %r)\n' % str(SCRIPTS)
        return json.loads(subprocess.check_output([sys.executable, '-c', prelude + code], text=True))


if __name__ == '__main__':
    unittest.main()
