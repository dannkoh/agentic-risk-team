"""Real-account rows: episodes and declared capital, the fast replay against the exact engine, and labels."""
from decimal import Decimal
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx.data import Market
from gmx.ordering import normalize
from gmx.replay import replay_window
from pretrade.accounts import DAY, decision_rows, episodes, label_rows, trader_weights
from pretrade.fast_replay import Replay
from pretrade.rows import path_closes, peak_breach

MINUTE = 60_000
HOUR = 60 * MINUTE
UNIT = 10 ** 30


def order(t, kind, post, notional=0.0, slot='btc-long'):
    return dict(fill_eligible=True, decision_time_ms=t, kind=kind, notional=str(notional), slot=slot,
                post_size_raw=str(int(post * UNIT)))


class Episodes(unittest.TestCase):
    def test_flat_for_a_day_ends_an_episode_and_capital_comes_from_earlier_episodes(self):
        t = 10 * DAY
        rows = [order(t, 'increase', 5_000, 5_000), order(t + 4 * HOUR, 'increase', 10_000, 5_000),
                order(t + 8 * HOUR, 'decrease', 0),
                order(t + 10 * HOUR, 'increase', 2_000, 2_000),          # within 24 h of flat: same episode
                order(t + 23 * HOUR, 'decrease', 0),
                order(t + 3 * DAY, 'increase', 4_000, 4_000), order(t + 3 * DAY + HOUR, 'decrease', 0)]
        first, second = episodes(rows, end_ms=100 * DAY)
        self.assertEqual((first['start_ms'], first['end_reason'], len(first['items'])), (t, 'flat', 5))
        self.assertEqual(first['end_ms'], t + 23 * HOUR + MINUTE)
        self.assertEqual((first['capital'], first['capital_basis']), (5_000.0, 'first_order'))
        self.assertEqual(first['peak_book_usd'], 10_000.0)
        # The second account is sized to the first episode's peak position, known before it starts.
        self.assertEqual((second['capital'], second['capital_basis']), (10_000.0, 'recent_episodes'))
        self.assertTrue(first['flat_start'] and second['flat_start'])

    def test_thirty_idle_days_end_an_episode_and_the_next_starts_holding_a_position(self):
        t = 10 * DAY
        rows = [order(t, 'increase', 1_000, 1_000), order(t + 41 * DAY, 'increase', 3_000, 2_000)]
        first, second = episodes(rows, end_ms=100 * DAY)
        self.assertEqual((first['end_reason'], first['end_ms']), ('idle', t + 30 * DAY))
        self.assertFalse(second['flat_start'])
        self.assertEqual(second['capital'], 1_000.0)
        self.assertEqual(second['end_reason'], 'idle')

    def test_reductions_outside_an_episode_only_update_the_book(self):
        rows = [order(DAY, 'decrease', 0), order(DAY + HOUR, 'increase', 500, 500)]
        (only,) = episodes(rows, end_ms=10 * DAY)
        self.assertEqual(only['start_ms'], DAY + HOUR)
        self.assertEqual(len(only['items']), 1)

    def test_episode_never_ends_after_the_data(self):
        (only,) = episodes([order(DAY, 'increase', 500, 500)], end_ms=5 * DAY)
        self.assertEqual((only['end_ms'], only['end_reason']), (5 * DAY, 'data_end'))


def source(identity, pre, post, time, slot='BTC-long', asset='BTC', side=1, block=None):
    delta = abs(post - pre)
    return dict(window_id='w', account='account', source_id=identity, payload_sha256=identity, protocol='v2',
                asset=asset, side=side, slot=slot, source_time_ms=time, block=block or time, tx_index=None,
                log_index=None, pre_size_raw=str(pre * UNIT), post_size_raw=str(post * UNIT),
                delta_size_raw=str(delta * UNIT), kind='increase' if post > pre else 'decrease',
                full_close=bool(pre > 0 and post == 0), valid=True, issue=None)


def market(stop, prices):
    """prices(asset, minute) gives the open of each minute; closes equal the next open."""
    candles = {a: {} for a in ('BTC', 'ETH')}
    for asset in candles:
        for m in range(-1, stop // MINUTE + 2):
            candles[asset][m * MINUTE] = dict(open=Decimal(str(prices(asset, m))), close=Decimal(str(prices(asset, m + 1))),
                                              completed_at_ms=(m + 1) * MINUTE, source_id=f'{asset}:{m}')
    return candles


class FastReplayMatchesTheExactEngine(unittest.TestCase):
    def compare(self, rows, prices, capital, funding=(), initial='0.01', stop=240 * MINUTE):
        window = dict(id='w', account='account', start_ms=0, end_ms=stop)
        _, instructions, segments, _ = normalize(rows, [], [window])
        candles = market(stop, prices)
        exact = replay_window(window, segments[0], instructions, Market(candles, list(funding)), str(capital), 'test',
                              dict(initial=initial, maintenance='0.005'))
        n = segments[0]['effective_end_ms'] // MINUTE
        opens = np.array([[float(candles[a][m * MINUTE]['open']) for a in ('BTC', 'ETH')] for m in range(n)])
        closes = np.array([[float(candles[a][m * MINUTE]['close']) for a in ('BTC', 'ETH')] for m in range(n)])
        prior = np.array([float(candles[a][-MINUTE]['close']) for a in ('BTC', 'ETH')])
        fast = Replay(opens, closes, prior, 0, capital, float(initial), 0.005).run(
            instructions, [dict(f, rate=str(f['rate'])) for f in funding], stop_at_forced_exit=False)

        journal = exact['journal']
        snapshots = [(r['time_ms'], float(r['equity'])) for r in exact['accounts']]
        accepted = [(k, r) for k, r in enumerate(journal) if r['event_type'] == 'instruction'
                    and r.get('kind') == 'increase' and r.get('status') == 'accepted']
        self.assertEqual(len(accepted), len(fast.states))
        for (k, r), state in zip(accepted, fast.states):
            before = float(r['equity']) + float(r['commission_delta'])
            peak = max([capital, before] + [e for t, e in snapshots if t < r['time_ms']]
                       + [float(x['equity']) for x in journal[:k]])
            self.assertAlmostEqual(state['equity_before'], before, places=6)
            self.assertAlmostEqual(state['peak_before'], peak, places=6)
            self.assertAlmostEqual(state['net_btc'], float(r['btc_long_notional'] - r['btc_short_notional']), places=6)
            self.assertAlmostEqual(state['net_eth'], float(r['eth_long_notional'] - r['eth_short_notional']), places=6)
        self.assertAlmostEqual(fast.peak, float(exact['summary']['peak_equity']), places=6)
        self.assertEqual(fast.rejections, exact['summary']['rejections'])
        forced = [r['time_ms'] for r in journal if r['event_type'] == 'margin_breach']
        self.assertEqual(fast.forced_exit_ms, forced[0] if forced else None)
        return exact, fast

    def test_trading_with_funding_and_partial_closes(self):
        def prices(asset, m):
            base = 100.0 if asset == 'BTC' else 50.0
            return round(base * (1 + 0.02 * np.sin(m / 9) + 0.0004 * m), 4)
        rows = [source('a', 0, 1_000, 30_000), source('b', 1_000, 3_000, 20 * MINUTE + 5_000),
                source('c', 0, 2_000, 45 * MINUTE + 1_000, slot='ETH-short', asset='ETH', side=-1),
                source('d', 3_000, 1_500, 70 * MINUTE + 2_000),
                source('e', 1_500, 4_000, 130 * MINUTE + 3_000),
                source('f', 2_000, 0, 150 * MINUTE + 4_000, slot='ETH-short', asset='ETH', side=-1)]
        funding = [dict(asset='BTC', time_ms=60 * MINUTE, rate='0.0003', source_id='f1'),
                   dict(asset='ETH', time_ms=120 * MINUTE, rate='-0.0002', source_id='f2')]
        self.compare(rows, prices, capital=1_000.0, funding=funding)

    def test_margin_rejection_and_forced_exit(self):
        def prices(asset, m):
            return (100.0 if asset == 'BTC' else 50.0) * (1 - 0.003 * max(0, m - 60))
        # The trader's second order would take the account past 100x and is refused; the third is not.
        rows = [source('a', 0, 40_000, 30_000), source('b', 40_000, 200_000, 10 * MINUTE + 1_000),
                source('c', 200_000, 250_000, 20 * MINUTE + 1_000)]
        exact, fast = self.compare(rows, prices, capital=1_000.0, initial='0.01')
        self.assertEqual(fast.rejections, 1)
        self.assertIsNotNone(fast.forced_exit_ms)


class EpisodeRecords(unittest.TestCase):
    """What the as-traded replay records per episode besides its equity path."""

    def replay(self, capital):
        # BTC opens at 100, rallies to 110 at minute 10 and falls to 95 at minute 20; GMX liquidates at minute 40.
        btc = np.full(60, 100.0)
        btc[10:20], btc[20:] = 110.0, 95.0
        opens = np.column_stack([btc, np.full(60, 50.0)])
        closes = np.vstack([opens[1:], opens[-1:]])
        leg = dict(fill_eligible=True, leg_id='long', asset='BTC', side=1)
        orders = [dict(leg, decision_time_ms=0, kind='increase', notional='10000'),
                  dict(leg, decision_time_ms=25 * MINUTE, kind='increase', notional='1000'),
                  dict(leg, decision_time_ms=40 * MINUTE, kind='source_liquidation')]
        return Replay(opens, closes, opens[0], 0, capital, 0.01, 0.005).run(orders, [])

    def test_breach_capital_separates_capital_that_breaches_from_capital_that_does_not(self):
        summary = self.replay(10_000.0).summary()
        self.assertIsNotNone(summary['first_breach_ms'])   # 110 to 95 at 1x is a 13.6% fall from the peak
        cut = summary['breach_capital']
        self.assertGreater(cut, 10_000.0)
        self.assertIsNotNone(self.replay(cut - 1.0).first_breach_ms)
        self.assertIsNone(self.replay(cut + 1.0).first_breach_ms)

    def test_gmx_liquidations_and_adds_past_the_line_are_counted(self):
        summary = self.replay(10_000.0).summary()
        self.assertEqual(summary['liquidations'], 1)
        self.assertEqual(summary['underwater_adds'], 1)   # the second order comes after the fall past the line
        self.assertEqual(summary['filled_increases'], 2)


class Rows(unittest.TestCase):
    def test_room_leverage_and_weights_from_states(self):
        states = pd.DataFrame(dict(account='a', episode=0, time_ms=[1, 2, 3, 4],
                                   equity_before=[10_000.0, 9_500.0, 9_000.0, 10_000.0],
                                   peak_before=[10_000.0, 10_000.0, 10_000.0, 10_000.0],
                                   net_btc=[30_000.0, 0.0, 10_000.0, 20_000.0], net_eth=[-10_000.0, 0.0, 0.0, 0.0],
                                   commission=[20.0, 1.0, 1.0, 10.0], notional=1_000.0))
        rows = decision_rows(states)
        self.assertEqual(rows['time_ms'].tolist(), [1, 4])        # flat net book and an account at the boundary
        first = rows.iloc[0]
        self.assertAlmostEqual(first['room'], 0.1)
        self.assertAlmostEqual(first['leverage'], 4.0)
        self.assertAlmostEqual(first['w_btc'], 0.75)
        self.assertAlmostEqual(first['w_eth'], -0.25)
        self.assertAlmostEqual(first['fee'], 20.0 / 40_000.0)
        self.assertEqual(rows.attrs['dropped'], dict(flat_net_book=1, nonpositive_equity=0, at_or_below_boundary=1))
        self.assertEqual(rows.attrs['decisions'], 4)

    def test_orders_in_one_minute_form_one_decision(self):
        states = pd.DataFrame(dict(account=['a', 'a', 'a', 'b'], episode=0, time_ms=[5, 5, 9, 5],
                                   equity_before=[10_000.0, 9_995.0, 9_990.0, 2_000.0],
                                   peak_before=[10_000.0, 10_000.0, 10_000.0, 2_000.0],
                                   net_btc=[10_000.0, 30_000.0, 30_000.0, 1_000.0], net_eth=[0.0, 0.0, 5_000.0, 0.0],
                                   commission=[5.0, 10.0, 2.5, 0.5], notional=[10_000.0, 20_000.0, 5_000.0, 1_000.0]))
        rows = decision_rows(states)
        self.assertEqual(rows.attrs['decisions'], 3)
        self.assertEqual(rows['account'].tolist(), ['a', 'a', 'b'])
        first = rows.iloc[0]
        self.assertEqual((first['time_ms'], first['orders']), (5, 2))
        # The account before the first fill, holding the book after the second.
        self.assertAlmostEqual(first['leverage'], 3.0)
        self.assertAlmostEqual(first['fee'], 15.0 / 30_000.0)
        self.assertAlmostEqual(first['notional'], 30_000.0)

    def test_each_trader_counts_as_at_most_ten_decisions_per_period(self):
        rows = pd.DataFrame(dict(split=['train'] * 23 + ['validation'] * 2, account=['a'] * 20 + ['b'] * 3 + ['a'] * 2))
        weights = trader_weights(rows)
        self.assertAlmostEqual(float(weights[:20].sum()), 10.0, places=5)
        self.assertTrue((weights[20:] == 1).all())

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

    def test_labels_start_at_the_fill_minute_open_and_stay_inside_a_block(self):
        inputs = self.market()
        end_ms = inputs['candle_end'].asi8 // 1_000_000
        # Bar 30 closes in 2023 (train) with its 60-minute path inside 2023; bar 200 straddles New Year.
        states = pd.DataFrame(dict(time_ms=[end_ms[30], end_ms[200], end_ms[400]], w_btc=[1.0, 0.5, -1.0],
                                   w_eth=[0.0, -0.5, 0.0], room=[0.1, 0.05, 0.02], leverage=[10.0, 5.0, 2.0],
                                   fee=[0.0005, 0.0, 0.0002], account=['a', 'b', 'c'], episode=[0, 0, 1]))
        frame = label_rows(inputs, states, [15, 60])
        self.assertEqual(frame['account'].tolist(), ['a', 'c'])
        self.assertEqual(frame['split'].tolist(), ['train', 'validation'])
        self.assertEqual(frame.attrs['dropped'], dict(no_bar_or_inputs=0, crosses_block=1))
        first = frame.iloc[0]
        self.assertEqual(first['decision_index'], 30)
        closes = [path_closes(inputs[a]['open'].to_numpy(), inputs[a]['close'].to_numpy(), np.array([30]), 60)
                  for a in ('btc', 'eth')]
        expected = peak_breach(np.array([[1.0, 0.0]]), closes, [0.01], [10.0], [15, 60], fee=0.0005)[0]
        self.assertEqual([first['y_h15'], first['y_h60']], expected.tolist())


if __name__ == '__main__':
    unittest.main()
