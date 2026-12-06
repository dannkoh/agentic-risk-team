"""The counterfactual effect of single orders on a replayed episode."""
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pretrade import escalation
from pretrade.fast_replay import MINUTE


class Prices:
    """BTC opens at 100, falls to 95 from minute 10 and is back at 100 from minute 40; no funding."""
    def window(self, start_ms, end_ms):
        btc = np.full(60, 100.0)
        btc[10:40] = 95.0
        opens = np.column_stack([btc, np.full(60, 50.0)])
        return opens, np.vstack([opens[1:], opens[-1:]]), opens[0], []


def order(t, kind, **extra):
    return dict(fill_eligible=True, decision_time_ms=t, leg_id='long', asset='BTC', side=1, kind=kind,
                source_id=f'{kind}{t}', **extra)


class Effects(unittest.TestCase):
    def test_adding_into_a_loser_that_recovers_is_credited_with_its_own_profit(self):
        episode = dict(account='a', episode=0, start_ms=0, end_ms=60 * MINUTE, capital=10_000.0,
                       items=[order(0, 'increase', notional='10000'), order(20 * MINUTE, 'increase', notional='5000'),
                              order(50 * MINUTE, 'decrease', full_close=True)])
        rows = escalation.episode_effects(Prices(), episode, np.random.default_rng(0))
        self.assertEqual(len(rows), 2)
        add = rows[1]
        self.assertTrue(add['leg_open'])
        self.assertAlmostEqual(add['leg_return'], -0.05)
        self.assertEqual(add['earlier_loss_adds'], 0)
        bought = 5_000 / 95
        expected = bought * (100 - 95) - 5_000 * 5e-4 - bought * 100 * 5e-4   # its profit less both commissions
        self.assertAlmostEqual(add['pnl'], expected, places=6)
        self.assertAlmostEqual(add['drawdown'], 5_000 * 5e-4)   # bought at the bottom: only its commission adds
        self.assertEqual(escalation.group_of(pd.DataFrame(rows)).tolist(), ['new leg', 'into a loser, 3% to 10%'])

    def test_the_summary_counts_each_trader_at_most_ten_orders_per_group(self):
        rows = [dict(account='a', leg_open=True, leg_return=-0.05, pnl=-1.0, notional=100.0, drawdown=1.0)] * 30 + \
               [dict(account='b', leg_open=True, leg_return=-0.05, pnl=2.0, notional=100.0, drawdown=0.0)] * 2
        (group,) = escalation.summarize(pd.DataFrame(rows), draws=10)
        self.assertEqual((group['orders'], group['traders']), (32, 2))
        self.assertAlmostEqual(group['lost'], 10 / 12)     # trader a counts as 10 orders, not 30
        self.assertAlmostEqual(group['per_dollar'], (10 * -0.01 + 2 * 0.02) / 12)


if __name__ == '__main__':
    unittest.main()
