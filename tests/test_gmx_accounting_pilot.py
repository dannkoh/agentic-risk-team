"""Independent, hand-calculated tests of the bounded pilot's money ledger.

All fixtures are synthetic accounting tests, not extra historical accounts.
They exercise the authorised zero-slippage baseline; no source/network reads.
"""
from copy import deepcopy
from decimal import Decimal, ROUND_FLOOR, localcontext
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.engine import Engine

D = Decimal


def action(identity, leg='btc-long', asset='BTC', side=1, kind='increase',
           notional='100', fraction='1', full_close=False, source_time=1,
           **extra):
    return {'source_id': identity, 'leg_id': leg, 'asset': asset, 'side': side,
            'kind': kind, 'notional': str(notional), 'fraction': str(fraction),
            'full_close': full_close, 'source_time_ms': source_time, **extra}


class AccountingPilotTests(unittest.TestCase):
    def engine(self, capital='1000', initial='0.1', maintenance='0.005',
               commission='0.0005'):
        engine = Engine(capital, initial, maintenance, commission=commission)
        engine.mark(0, {'BTC': '100', 'ETH': '50'})
        return engine

    def leg(self, engine, identity):
        matches = [p for p in engine.position_rows() if p['leg_id'] == identity]
        self.assertEqual(len(matches), 1, 'Constituent identity must remain unique')
        return matches[0]

    def value(self, value):
        return D(str(value))

    def equal_money(self, actual, expected):
        # Exact decimal fixtures do not require a cent-level tolerance.
        self.assertLessEqual(abs(self.value(actual) - D(str(expected))), D('1e-35'))

    def invariant(self, engine, capital):
        s = engine.snapshot()
        self.equal_money(s['equity'], s['cash'] + s['unrealised'])
        self.equal_money(s['cash'], D(capital) + s['realised'] + s['funding'] - s['commission'])
        self.equal_money(s['available_margin'], s['equity'] - s['initial_margin'])
        rows = engine.position_rows()
        self.equal_money(sum((self.value(p['realised']) for p in rows), D(0)), s['realised'])
        self.equal_money(sum((self.value(p['commission']) for p in rows), D(0)), s['commission'])
        self.equal_money(sum((self.value(p['funding']) for p in rows), D(0)), s['funding'])

    def test_opening_debits_commission_not_notional_or_reserved_margin(self):
        e = self.engine()
        e.instruction(action('open', notional='1000'), 60000)
        s = e.snapshot()
        self.equal_money(self.leg(e, 'btc-long')['qty'], '10')
        self.equal_money(self.leg(e, 'btc-long')['entry'], '100')
        self.equal_money(s['cash'], '999.5')
        self.equal_money(s['equity'], '999.5')
        self.equal_money(s['commission'], '.5')
        self.equal_money(s['gross'], '1000')
        self.equal_money(s['initial_margin'], '100')
        self.equal_money(s['maintenance_margin'], '5')
        self.equal_money(s['available_margin'], '899.5')
        self.assertEqual(len(e.fills), 1)
        self.invariant(e, '1000')

    def test_weighted_entry_partial_realisation_and_full_close_hand_fixture(self):
        e = self.engine()
        e.instruction(action('open', notional='100'), 60000)
        e.mark(120000, {'BTC': '200', 'ETH': '50'})
        e.instruction(action('add', notional='200'), 120000)
        self.equal_money(self.leg(e, 'btc-long')['qty'], '2')
        self.equal_money(self.leg(e, 'btc-long')['entry'], '150')
        e.mark(180000, {'BTC': '180', 'ETH': '50'})
        e.instruction(action('partial', kind='decrease', notional='75', fraction='.25'), 180000)
        p, s = self.leg(e, 'btc-long'), e.snapshot()
        for key, expected in {'qty': '1.5', 'entry': '150', 'realised': '15', 'commission': '.195'}.items():
            self.equal_money(p[key], expected)
        for key, expected in {'cash': '1014.805', 'realised': '15', 'unrealised': '45',
                              'equity': '1059.805', 'commission': '.195'}.items():
            self.equal_money(s[key], expected)
        self.invariant(e, '1000')
        e.mark(240000, {'BTC': '140', 'ETH': '50'})
        e.instruction(action('close', kind='decrease', notional='225', full_close=True), 240000)
        s = e.snapshot()
        self.equal_money(self.leg(e, 'btc-long')['qty'], '0')
        for key, expected in {'realised': '0', 'unrealised': '0', 'commission': '.300',
                              'cash': '999.700', 'gross': '0'}.items():
            self.equal_money(s[key], expected)
        self.assertEqual(len(e.fills), 4)
        self.invariant(e, '1000')

    def test_short_reduction_realises_correct_sign_and_keeps_entry(self):
        e = self.engine()
        e.instruction(action('open-short', leg='short', side=-1), 60000)
        e.mark(120000, {'BTC': '80', 'ETH': '50'})
        e.instruction(action('reduce-short', leg='short', side=-1, kind='decrease', fraction='.5'), 120000)
        p, s = self.leg(e, 'short'), e.snapshot()
        self.equal_money(p['qty'], '-.5')
        self.equal_money(p['entry'], '100')
        self.equal_money(s['realised'], '10')
        self.equal_money(s['unrealised'], '10')
        self.equal_money(s['cash'], '1009.93')
        e.mark(180000, {'BTC': '120', 'ETH': '50'})
        e.instruction(action('close-short', leg='short', side=-1, kind='decrease', full_close=True), 180000)
        self.equal_money(e.snapshot()['realised'], '0')
        self.equal_money(e.snapshot()['cash'], '999.9')
        self.invariant(e, '1000')

    def test_constituent_legs_same_direction_and_opposite_direction_do_not_net(self):
        e = self.engine()
        e.instruction(action('a', leg='v1-long'), 60000)
        e.mark(120000, {'BTC': '200', 'ETH': '50'})
        e.instruction(action('b', leg='v2-long'), 120000)
        e.instruction(action('c', leg='v2-short', side=-1), 120000)
        e.mark(180000, {'BTC': '150', 'ETH': '50'})
        rows = e.position_rows()
        self.assertEqual({p['leg_id'] for p in rows}, {'v1-long', 'v2-long', 'v2-short'})
        longs = [p for p in rows if p['asset'] == 'BTC' and p['side'] == 1]
        self.equal_money(sum((self.value(p['qty']) for p in longs), D(0)), '1.5')
        self.equal_money(sum((self.value(p['qty']) * self.value(p['entry']) for p in longs), D(0)), '200')
        self.equal_money(self.leg(e, 'v2-short')['qty'], '-.5')
        self.equal_money(e.snapshot()['gross'], '300')
        self.equal_money(e.snapshot()['unrealised'], '50')
        combined = {(r['asset'], r['side']): r for r in e.combined_rows(180000)}
        self.assertEqual(set(combined), {('BTC', 1), ('BTC', -1)})
        long_group = combined[('BTC', 1)]
        self.assertEqual(set(long_group['constituent_leg_ids']), {'v1-long', 'v2-long'})
        self.equal_money(long_group['qty'], '1.5')
        self.equal_money(long_group['entry_notional'], '200')
        self.equal_money(long_group['marked_notional'], '225')
        self.equal_money(long_group['unrealised'], '25')
        self.equal_money(long_group['price_return_fraction'], '.125')
        self.equal_money(long_group['net_pnl'], '24.90')
        self.equal_money(combined[('BTC', -1)]['net_pnl'], '24.95')
        e.instruction(action('a-half', leg='v1-long', kind='decrease', fraction='.5'), 180000)
        self.equal_money(self.leg(e, 'v1-long')['qty'], '.5')
        self.equal_money(self.leg(e, 'v2-long')['qty'], '.5')
        self.equal_money(self.leg(e, 'v2-short')['qty'], '-.5')
        self.equal_money(e.snapshot()['gross'], '225')
        self.equal_money(e.snapshot()['cash'], '1024.8125')
        self.invariant(e, '1000')

    def test_nine_scenarios_admission_brackets_post_commission_limit(self):
        for capital in ('10000', '50000', '250000'):
            for initial in ('.1', '.05', '.01'):
                with self.subTest(capital=capital, initial=initial), localcontext() as ctx:
                    ctx.prec = 80
                    limit = D(capital) / (D(initial) + D('.0005'))
                    below = limit.quantize(D('.01'), rounding=ROUND_FLOOR)
                    for requested, accepted in [(below, True), (below + D('.01'), False)]:
                        e = self.engine(capital, initial)
                        e.instruction(action('limit', notional=requested), 60000)
                        s = e.snapshot()
                        if accepted:
                            self.assertEqual(len(e.fills), 1)
                            self.equal_money(s['gross'], requested)
                            self.assertGreaterEqual(s['equity'], s['initial_margin'])
                            self.assertLessEqual(s['leverage'], D(1) / D(initial))
                        else:
                            self.assertEqual(len(e.fills), 0)
                            self.equal_money(s['cash'], capital)
                            self.equal_money(s['gross'], 0)
                            self.equal_money(s['commission'], 0)
                        self.invariant(e, capital)

    def test_thousand_notional_ten_capital_fails_one_percent_after_commission(self):
        charged = self.engine('10', '.01')
        charged.instruction(action('example', notional='1000'), 60000)
        self.assertEqual(len(charged.fills), 0)
        self.equal_money(charged.snapshot()['cash'], '10')
        zero_fee_control = self.engine('10', '.01', commission='0')
        zero_fee_control.instruction(action('control', notional='1000'), 60000)
        self.assertEqual(len(zero_fee_control.fills), 1)
        self.equal_money(zero_fee_control.snapshot()['leverage'], '100')

    def test_rejected_increase_still_uses_source_fraction_on_surviving_quantity(self):
        source = [action('first', notional='100', source_size_after='100'),
                  action('second', notional='100', source_size_after='200'),
                  action('reduce', kind='decrease', notional='100', fraction='.5',
                         source_size_before='200', source_size_after='100')]
        preserved = deepcopy(source)
        constrained = self.engine('100', '.5')
        relaxed = self.engine('100', '.1')
        for e in (constrained, relaxed):
            for i, row in enumerate(source, 1):
                e.instruction(row, i * 60000)
        self.assertEqual(source, preserved, 'Simulation must not rewrite source history')
        self.equal_money(self.leg(constrained, 'btc-long')['qty'], '.5')
        self.equal_money(self.leg(relaxed, 'btc-long')['qty'], '1')
        self.equal_money(constrained.snapshot()['commission'], '.075')
        self.assertEqual(len(constrained.fills), 2)
        self.assertEqual(len(relaxed.fills), 3)
        self.invariant(constrained, '100')
        self.invariant(relaxed, '100')

    def test_early_close_then_source_reduction_noop_and_later_increase_fresh(self):
        e = self.engine('100')
        e.instruction(action('first'), 60000)
        e.mark(120000, {'BTC': '110', 'ETH': '50'})
        e.close_leg('btc-long', 120000, reason='synthetic_monitor_close')
        before = e.snapshot().copy()
        fills = len(e.fills)
        e.instruction(action('source-partial', kind='decrease', fraction='.5'), 180000)
        self.assertEqual(e.snapshot(), before)
        self.assertEqual(len(e.fills), fills)
        e.instruction(action('later-increase', notional='50'), 240000)
        self.equal_money(self.leg(e, 'btc-long')['entry'], '110')
        self.assertGreater(self.value(self.leg(e, 'btc-long')['qty']), 0)
        e.instruction(action('terminal', kind='decrease', full_close=True), 300000)
        self.equal_money(self.leg(e, 'btc-long')['qty'], 0)
        self.equal_money(e.snapshot()['realised'], '10')
        self.equal_money(e.snapshot()['cash'], '109.845')
        self.invariant(e, '100')

    def test_flat_reduction_does_not_open_opposite_position_or_charge(self):
        e = self.engine()
        before = e.snapshot().copy()
        e.instruction(action('flat-partial', kind='decrease', fraction='.4'), 60000)
        e.instruction(action('flat-full', kind='decrease', full_close=True), 120000)
        self.assertEqual(e.snapshot(), before)
        self.assertEqual(len(e.fills), 0)
        self.assertTrue(all(self.value(p['qty']) == 0 for p in e.position_rows()))

    def test_source_liquidation_only_closes_matching_leg(self):
        e = self.engine()
        e.instruction(action('btc'), 60000)
        e.instruction(action('eth', leg='eth', asset='ETH'), 60000)
        e.instruction(action('source-liquidation', kind='source_liquidation', full_close=True), 120000)
        self.equal_money(self.leg(e, 'btc-long')['qty'], '0')
        self.equal_money(self.leg(e, 'eth')['qty'], '2')
        self.equal_money(e.snapshot()['gross'], '100')
        self.equal_money(e.snapshot()['cash'], '999.85')
        self.assertEqual(e.snapshot()['forced_exits'], 0)
        self.invariant(e, '1000')

    def test_funding_signs_and_separate_opposite_legs(self):
        e = self.engine()
        e.instruction(action('long', leg='long', notional='200'), 60000)
        e.instruction(action('short', leg='short', side=-1, notional='100'), 60000)
        e.funding('BTC', '.01', '110', 60007, 'positive')
        self.equal_money(self.leg(e, 'long')['funding'], '-2.2')
        self.equal_money(self.leg(e, 'short')['funding'], '1.1')
        self.equal_money(e.snapshot()['cash'], '998.75')
        e.funding('BTC', '-.02', '120', 120005, 'negative')
        self.equal_money(self.leg(e, 'long')['funding'], '2.6')
        self.equal_money(self.leg(e, 'short')['funding'], '-1.3')
        self.equal_money(e.snapshot()['funding'], '1.3')
        self.equal_money(e.snapshot()['cash'], '1001.15')
        self.invariant(e, '1000')

    def test_boundary_funding_precedes_fill_and_millisecond_offset_sees_fill(self):
        # This explicit test event loop follows the authorised clock convention.
        e = self.engine()
        e.funding('BTC', '.01', '100', 60000, 'at-boundary-flat')
        e.mark(60000, {'BTC': '100', 'ETH': '50'})
        e.instruction(action('queued-open', source_time=59999), 60000)
        self.equal_money(e.snapshot()['funding'], '0')
        e.funding('BTC', '.01', '100', 60007, 'seven-ms-after')
        self.equal_money(e.snapshot()['funding'], '-1')
        e.funding('BTC', '0', '100', 120000, 'observed-zero')
        e.instruction(action('queued-close', kind='decrease', full_close=True), 120000)
        before = e.snapshot().copy()
        e.funding('BTC', '.01', '100', 120005, 'five-ms-after-flat')
        self.assertEqual(e.snapshot(), before)
        self.equal_money(e.snapshot()['cash'], '998.9')
        self.invariant(e, '1000')

    def test_repeated_funding_identity_never_posts_twice(self):
        e = self.engine()
        e.instruction(action('open'), 60000)
        e.funding('BTC', '.01', '100', 60007, 'unique-settlement')
        before = e.snapshot().copy()
        try:
            e.funding('BTC', '.01', '100', 60007, 'unique-settlement')
        except ValueError:
            pass  # Explicit duplicate rejection is as safe as an idempotent no-op.
        self.assertEqual(e.snapshot(), before)
        self.equal_money(e.snapshot()['funding'], '-1')

    def test_funding_cash_change_checks_maintenance_immediately(self):
        e = self.engine('11')
        e.instruction(action('open'), 60000)
        e.funding('BTC', '.105', '100', 60007, 'stress-funding')
        s = e.snapshot()
        self.equal_money(s['funding'], '-10.5')
        self.equal_money(s['commission'], '.1')
        self.equal_money(s['gross'], '0')
        self.equal_money(s['cash'], '.4')
        self.assertEqual(s['forced_exits'], 1)
        self.assertFalse(s['exhausted'])
        self.invariant(e, '11')

    def test_same_timestamp_cross_asset_funding_is_atomic_before_maintenance(self):
        outcomes = []
        for reverse in (False, True):
            e = self.engine('2.1', '.01')
            e.instruction(action('long', leg='long', notional='100'), 60000)
            e.instruction(action('short', leg='short', asset='ETH', side=-1, notional='100'), 60000)
            events = [dict(asset='BTC', rate='.02', valuation_price='100', source_id='btc-at-t'),
                      dict(asset='ETH', rate='.02', valuation_price='50', source_id='eth-at-t')]
            e.funding_batch(events[::-1] if reverse else events, 60007)
            self.equal_money(e.snapshot()['cash'], '2')
            self.equal_money(e.snapshot()['funding'], '0')
            self.equal_money(e.snapshot()['gross'], '200')
            self.equal_money(self.leg(e, 'long')['funding'], '-2')
            self.equal_money(self.leg(e, 'short')['funding'], '2')
            self.assertEqual(e.snapshot()['forced_exits'], 0)
            self.assertEqual(len(e.fills), 2)
            self.equal_money(e.max_drawdown, '.1')
            self.invariant(e, '2.1')
            outcomes.append(e.snapshot())
        self.assertEqual(outcomes[0], outcomes[1])

    def test_duplicate_inside_funding_batch_rejected_before_any_posting(self):
        e = self.engine()
        e.instruction(action('open'), 60000)
        before = e.snapshot().copy()
        event = dict(asset='BTC', rate='.01', valuation_price='100', source_id='duplicated')
        with self.assertRaises(ValueError):
            e.funding_batch([event, dict(event)], 60007)
        self.assertEqual(e.snapshot(), before)
        # A failed duplicate batch must not consume the legitimate observation.
        e.funding_batch([event], 60007)
        self.equal_money(e.snapshot()['funding'], '-1')

    def test_raw_fraction_is_not_rounded_to_a_percentage_before_application(self):
        e = self.engine()
        e.instruction(action('open', notional='300'), 60000)
        row = action('third', kind='decrease', fraction='0', notional='100',
                     fraction_numerator_raw='100000000000000000000000000000001',
                     fraction_denominator_raw='300000000000000000000000000000003')
        e.instruction(row, 120000)
        self.equal_money(self.leg(e, 'btc-long')['qty'], '2')
        self.equal_money(e.snapshot()['commission'], '.2')
        self.invariant(e, '1000')

    def test_forced_exit_can_leave_negative_cash_and_exhaustion_is_absorbing(self):
        e = self.engine('10')
        e.instruction(action('open', notional='90'), 60000)
        e.mark(120000, {'BTC': '80', 'ETH': '50'})
        s = e.snapshot()
        self.equal_money(s['realised'], '-18')
        self.equal_money(s['commission'], '.081')
        self.equal_money(s['cash'], '-8.081')
        self.equal_money(s['gross'], '0')
        self.assertEqual(s['forced_exits'], 1)
        self.assertTrue(s['exhausted'])
        self.assertIsNone(s['leverage'])
        before, fills = s.copy(), len(e.fills)
        e.instruction(action('cannot-recapitalise', notional='1'), 180000)
        self.assertEqual(e.snapshot(), before)
        self.assertEqual(len(e.fills), fills)
        self.invariant(e, '10')

    def test_flat_positive_account_does_not_trigger_maintenance_exit(self):
        e = self.engine('10')
        for time in (60000, 120000):
            e.mark(time, {'BTC': '1', 'ETH': '2'})
        self.equal_money(e.snapshot()['cash'], '10')
        self.assertEqual(e.snapshot()['forced_exits'], 0)
        self.assertFalse(e.snapshot()['exhausted'])
        self.assertEqual(len(e.fills), 0)

    def test_source_outcomes_and_future_hlc_are_not_cash_or_fill_inputs(self):
        source = action('same-observed-instruction', notional='100',
                        original_collateral='10', original_realised_pnl='-9999',
                        gmx_fee='123', future_high='999999', future_low='0.01',
                        future_close='0.02', future_volume='9999999')
        altered = {**source, 'original_collateral': '1000000', 'original_realised_pnl': '999999',
                   'gmx_fee': '0', 'future_high': '1', 'future_low': '.00001',
                   'future_close': '99999', 'future_volume': '1'}
        original_copy, altered_copy = deepcopy(source), deepcopy(altered)
        a, b = self.engine(), self.engine()
        a.instruction(source, 60000)
        b.instruction(altered, 60000)
        self.assertEqual(a.snapshot(), b.snapshot())
        for e in (a, b):
            self.equal_money(self.leg(e, 'btc-long')['qty'], '1')
            self.equal_money(self.leg(e, 'btc-long')['entry'], '100')
            self.equal_money(e.snapshot()['cash'], '999.95')
        self.assertEqual(source, original_copy)
        self.assertEqual(altered, altered_copy)
        earlier_a, earlier_b = deepcopy(a.snapshot()), deepcopy(b.snapshot())
        a.funding('BTC', '.01', '100', 120000, 'future-a')
        b.funding('BTC', '-.01', '100', 120000, 'future-b')
        self.assertEqual(earlier_a, earlier_b)
        self.assertNotEqual(a.snapshot()['funding'], b.snapshot()['funding'])


if __name__ == '__main__':
    unittest.main()
