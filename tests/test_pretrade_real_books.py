"""Real-book decision states from a hand-built replay journal."""
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pretrade.real_books import decision_states, real_rows, running_peak_before
from pretrade.rows import path_closes, peak_breach

MINUTE = 60_000


def journal_row(seq, minute, event_type='instruction', kind='increase', status='accepted', commission=0.0,
                equity=10_000.0, btc_long=0.0, btc_short=0.0, eth_long=0.0, eth_short=0.0):
    return dict(event_sequence=seq, time_ms=minute * MINUTE, event_type=event_type, kind=kind, status=status,
                commission_delta=commission, equity=equity, btc_long_notional=btc_long, btc_short_notional=btc_short,
                eth_long_notional=eth_long, eth_short_notional=eth_short, window_id='w1', scenario_id='s1')


class RealBooks(unittest.TestCase):
    def test_first_increase_uses_pre_fill_equity_and_starting_peak(self):
        # 10,000 capital; a 50,000 long BTC fill costs 25 commission and leaves equity 9,975.
        journal = pd.DataFrame([journal_row(0, 1, commission=25.0, equity=9_975.0, btc_long=50_000.0)])
        state = decision_states(journal, pd.DataFrame(dict(time_ms=[], equity=[])), 10_000.0).iloc[0]
        self.assertAlmostEqual(state['equity_before'], 10_000.0)
        self.assertAlmostEqual(state['peak_before'], 10_000.0)
        self.assertAlmostEqual(state['room'], 0.1)          # (10,000 - 9,000) / 10,000
        self.assertAlmostEqual(state['leverage'], 5.0)
        self.assertAlmostEqual(state['delta'], 0.02)
        self.assertAlmostEqual(state['fee'], 0.0005)
        self.assertEqual((state['w_btc'], state['w_eth']), (1.0, 0.0))

    def test_peak_counts_earlier_gains_but_not_the_snapshot_taken_after_the_decision(self):
        journal = pd.DataFrame([journal_row(0, 1, equity=10_000.0, btc_long=20_000.0),
                                journal_row(1, 30, commission=10.0, equity=11_990.0, btc_long=20_000.0,
                                            eth_short=20_000.0)])
        # Equity rose to 12,500 at minute 20, fell to 12,000 by minute 30; the snapshot at minute 30
        # comes after the instruction and must not count.
        snapshots = pd.DataFrame(dict(time_ms=[10 * MINUTE, 20 * MINUTE, 30 * MINUTE],
                                      equity=[11_000.0, 12_500.0, 99_999.0]))
        states = decision_states(journal, snapshots, 10_000.0)
        second = states.iloc[1]
        self.assertAlmostEqual(second['peak_before'], 12_500.0)
        self.assertAlmostEqual(second['equity_before'], 12_000.0)
        self.assertAlmostEqual(second['room'], (12_000 - 0.9 * 12_500) / 12_000)
        self.assertAlmostEqual(second['w_btc'], 0.5)
        self.assertAlmostEqual(second['w_eth'], -0.5)

    def test_only_accepted_increases_with_room_and_net_exposure_are_kept(self):
        journal = pd.DataFrame([
            journal_row(0, 1, status='rejected', btc_long=0.0),
            journal_row(1, 2, kind='decrease', status='filled', btc_long=0.0),
            journal_row(2, 3, event_type='funding', kind=None, status='posted'),
            journal_row(3, 4, btc_long=10_000.0, btc_short=10_000.0),        # hedged legs, zero net
            journal_row(4, 5, equity=9_500.0, btc_long=30_000.0)])
        states = decision_states(journal, pd.DataFrame(dict(time_ms=[], equity=[])), 10_000.0)
        self.assertEqual(states['event_sequence'].tolist(), [4])
        self.assertEqual(states.attrs['dropped'], dict(after_first_breach=0, flat_net_book=1, at_or_below_boundary=0))

    def test_decisions_after_the_first_breach_are_dropped_even_after_recovery(self):
        journal = pd.DataFrame([journal_row(0, 1, equity=10_000.0, btc_long=30_000.0),
                                journal_row(1, 9, equity=9_800.0, btc_long=30_000.0)])
        # Equity touched 9,000 (90% of the 10,000 peak) at minute 5, then recovered to 9,800.
        snapshots = pd.DataFrame(dict(time_ms=[5 * MINUTE, 7 * MINUTE], equity=[9_000.0, 9_800.0]))
        states = decision_states(journal, snapshots, 10_000.0)
        self.assertEqual(states['event_sequence'].tolist(), [0])
        self.assertEqual(states.attrs['dropped']['after_first_breach'], 1)

    def market(self, n=600, start='2023-12-31 20:00'):
        rng = np.random.default_rng(4)
        end = pd.date_range(start, periods=n, freq='1min', tz='UTC') + pd.Timedelta(minutes=1)
        frames = {}
        for asset, level in (('btc', 40_000.0), ('eth', 2_000.0)):
            close = level * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
            open_ = np.concatenate([[level], close[:-1]])
            frames[asset] = pd.DataFrame(dict(open=open_, close=close, high=np.maximum(open_, close) * 1.0005,
                                              low=np.minimum(open_, close) * 0.9995))
        returns = np.column_stack([np.log(frames[a]['close']).diff().fillna(0).to_numpy() for a in ('btc', 'eth')])
        market = dict(btc_feature=rng.normal(size=n).astype(np.float32), eth_feature=rng.normal(size=n).astype(np.float32))
        return dict(btc=frames['btc'], eth=frames['eth'], candle_end=end, market=market, returns=returns,
                    valid=np.ones(n, bool))

    def test_real_rows_place_decisions_and_label_from_the_next_open(self):
        inputs = self.market()
        end_ms = inputs['candle_end'].asi8 // 1_000_000
        # Bar 30 closes in 2023 (train) with its 60-minute path inside 2023; bar 230 straddles New Year.
        states = pd.DataFrame(dict(time_ms=[end_ms[30], end_ms[200], end_ms[400]], w_btc=[1.0, 0.5, -1.0],
                                   w_eth=[0.0, -0.5, 0.0], room=[0.1, 0.05, 0.02], leverage=[10.0, 5.0, 2.0],
                                   fee=[0.0005, 0.0, 0.0002], window_id=['a', 'b', 'c'], scenario_id=['s', 's', 's']))
        frame = real_rows(inputs, states, [15, 60])
        self.assertEqual(frame['window_id'].tolist(), ['a', 'c'])
        self.assertEqual(frame['split'].tolist(), ['train', 'validation'])
        self.assertEqual(frame.attrs['dropped'], dict(no_bar_or_inputs=0, crosses_block=1))
        first = frame.iloc[0]
        self.assertEqual(first['decision_index'], 30)
        closes = [path_closes(inputs[a]['open'].to_numpy(), inputs[a]['close'].to_numpy(), np.array([30]), 60)
                  for a in ('btc', 'eth')]
        expected = peak_breach(np.array([[1.0, 0.0]]), closes, [0.01], [10.0], [15, 60], fee=0.0005)[0]
        self.assertEqual([first['y_h15'], first['y_h60']], expected.tolist())
        self.assertAlmostEqual(first['delta'], 0.01, places=6)

    def test_running_peak_is_exclusive_and_ordered(self):
        journal = pd.DataFrame([journal_row(0, 5, equity=10_500.0), journal_row(1, 5, equity=10_200.0)])
        snapshots = pd.DataFrame(dict(time_ms=[4 * MINUTE, 5 * MINUTE], equity=[10_300.0, 11_000.0]))
        peak, breached = running_peak_before(journal, snapshots, 10_000.0)
        np.testing.assert_allclose(peak, [10_300.0, 10_500.0])
        self.assertFalse(breached.any())


if __name__ == '__main__':
    unittest.main()
