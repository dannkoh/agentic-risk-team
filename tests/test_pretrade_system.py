"""The system replay: the stop and its lock, the sizing rungs, the monitor, chance, model inputs and the summary."""
import io
from pathlib import Path
import pickle
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pretrade import system
from pretrade.fast_replay import MINUTE, Replay
from pretrade.rows import ewma_moments, ewma_range_moments, labelled_columns


def increase(t, notional, **record):
    return dict(fill_eligible=True, decision_time_ms=t, leg_id='long', asset='BTC', side=1, kind='increase',
                notional=str(notional), **record)


def liquidation(t):
    return dict(fill_eligible=True, decision_time_ms=t, leg_id='long', asset='BTC', side=1, kind='source_liquidation',
                full_close=True)


def replay(btc, orders, policy, capital=10_000.0):
    opens = np.column_stack([np.asarray(btc, np.float64), np.full(len(btc), 50.0)])
    closes = np.vstack([opens[1:], opens[-1:]])
    return Replay(opens, closes, opens[0], 0, capital, 0.01, 0.005).run(orders, [], policy=policy)


class FakeContext:
    """A breach probability of 2% per unit of leverage after the order."""
    def bar(self, time_ms):
        return 0

    def probability(self, method, books, fees, equity, peak, bar):
        return 0.02 * np.abs(books).sum(axis=1) / equity


class Rungs(unittest.TestCase):
    def test_the_stop_closes_at_the_line_and_admits_nothing_after(self):
        btc = np.full(60, 100.0)
        btc[10:20], btc[20:] = 110.0, 95.0                  # 10,995 at the peak, then 9,495: past the line
        result = replay(btc, [increase(0, 10_000), increase(25 * MINUTE, 1_000)], system.Policy())
        self.assertEqual(result.stopped_ms, 20 * MINUTE)
        self.assertFalse(result.held())
        self.assertEqual((result.refused, result.cut_notional, len(result.states)), (1, 1_000.0, 1))
        self.assertAlmostEqual(result.max_drawdown, 1 - (9_495 - 100 * 95 * 5e-4) / 10_995)
        # Held 10,000 for minutes 0-9 and 11,000 for minutes 10-19, nothing after the stop.
        self.assertAlmostEqual(result.exposure, 10 * 10_000 + 10 * 11_000)
        self.assertIsNone(result.forced_exit_ms)

    def test_as_traded_keeps_the_later_order(self):
        btc = np.full(60, 100.0)
        btc[10:20], btc[20:] = 110.0, 95.0
        result = replay(btc, [increase(0, 10_000), increase(25 * MINUTE, 1_000)], None)
        self.assertIsNone(result.stopped_ms)
        self.assertEqual((len(result.states), result.underwater_adds), (2, 1))

    def test_the_leverage_cap_cuts_an_order_to_twice_equity(self):
        result = replay(np.full(30, 100.0), [increase(0, 30_000)], system.Policy(size=system.leverage_cap))
        self.assertEqual(result.states[0]['notional'], 18_000.0)  # 0.6 is the largest tenth within 2x
        self.assertEqual((result.cut_orders, result.refused, result.kept), (1, 0, [0.6]))
        self.assertAlmostEqual(result.cut_notional, 12_000.0)

    def test_the_real_leverage_cap_holds_the_leg_within_the_cap_on_posted_collateral(self):
        orders = [increase(0, 30_000, collateral_usd='1000'),                 # 30x posted; 20x admits 0.6
                  increase(5 * MINUTE, 30_000, collateral_usd='2000'),        # held 18,000: (18,000 + f 30,000) <= 40,000
                  increase(10 * MINUTE, 30_000)]                              # no collateral on the record: untouched
        result = replay(np.full(30, 100.0), orders, system.Policy(size=system.real_leverage_cap(20.0)))
        self.assertEqual([s['notional'] for s in result.states], [18_000.0, 21_000.0, 30_000.0])
        self.assertEqual((result.cut_orders, result.refused, result.kept), (2, 0, [0.6, 0.7, 1.0]))
        self.assertEqual([name for name, _, _ in system.rungs(None)][3:6],
                         ['real_leverage_cap_10x', 'real_leverage_cap_20x', 'real_leverage_cap_50x'])

    def test_a_recorded_liquidation_closes_what_the_rung_still_held_and_records_it(self):
        btc = np.full(30, 100.0)
        as_traded = replay(btc, [increase(0, 30_000, collateral_usd='1000'), liquidation(5 * MINUTE)], None)
        capped = replay(btc, [increase(0, 30_000, collateral_usd='1000'), liquidation(5 * MINUTE)],
                        system.Policy(size=system.real_leverage_cap(10.0)))
        self.assertEqual((as_traded.liquidations, as_traded.liquidated_notional), (1, 30_000.0))
        self.assertEqual((capped.liquidations, capped.liquidated_notional), (1, 9_000.0))  # 0.3 is the largest tenth within 10x
        refused = replay(btc, [increase(0, 30_000, collateral_usd='1000'), liquidation(5 * MINUTE)],
                         system.Policy(size=system.real_leverage_cap(2.0)))
        self.assertEqual((refused.liquidations, refused.liquidated_notional), (0, 0.0))  # nothing held to liquidate

    def test_the_gate_keeps_the_largest_part_within_gamma(self):
        size = system.gate(FakeContext(), 'xgboost', 0.05)       # leverage 2.5 at most
        result = replay(np.full(30, 100.0), [increase(0, 40_000)], system.Policy(size=size))
        self.assertEqual(result.states[0]['notional'], 24_000.0)

    def test_no_new_risk_more_than_five_percent_down(self):
        btc = np.full(60, 100.0)
        btc[10:] = 94.0                                          # 6% down at 1x, above the line
        result = replay(btc, [increase(0, 10_000), increase(20 * MINUTE, 5_000)],
                        system.Policy(size=system.no_adds_down))
        self.assertEqual((len(result.states), result.refused), (1, 1))
        self.assertIsNone(result.stopped_ms)

    def test_the_monitor_cuts_the_held_book_and_never_adds(self):
        review = system.monitor(FakeContext(), 'xgboost', 0.05)
        result = replay(np.full(200, 100.0), [increase(0, 40_000)], system.Policy(review=review))
        self.assertEqual(result.reviews, 1)                      # at minute 120 only
        self.assertAlmostEqual(result.quantity[0], 240.0)        # 4x cut to 0.6 of the book
        self.assertAlmostEqual(result.monitor_cut, 16_000.0)

    def test_chance_matches_the_gate_rate_and_sizes(self):
        rate, values, probabilities = system.match_chance({0.05: [1.0, 1.0, 0.5, 0.5, 0.0]})[0.05]
        self.assertAlmostEqual(rate, 0.6)
        self.assertAlmostEqual(probabilities[list(values).index(0.5)], 2 / 3)
        self.assertAlmostEqual(probabilities[list(values).index(0.0)], 1 / 3)
        size = system.chance(1.0, np.array([0.5]), np.array([1.0]), np.random.default_rng(0))
        result = replay(np.full(30, 100.0), [increase(0, 10_000)], system.Policy(size=size))
        self.assertEqual(result.states[0]['notional'], 5_000.0)


def market(n=600):
    rng = np.random.default_rng(4)
    end = pd.date_range('2024-07-01', periods=n, freq='1min', tz='UTC') + pd.Timedelta(minutes=1)
    frames = {}
    for asset, level in (('btc', 40_000.0), ('eth', 2_000.0)):
        close = level * np.exp(np.cumsum(rng.normal(0, 0.001, n)))
        open_ = np.concatenate([[level], close[:-1]])
        frames[asset] = pd.DataFrame(dict(open=open_, close=close, high=np.maximum(open_, close) * 1.0005,
                                          low=np.minimum(open_, close) * 0.9995))
    returns = np.column_stack([np.log(frames[a]['close']).diff().fillna(0).to_numpy() for a in ('btc', 'eth')])
    features = dict(btc_feature=rng.normal(size=n).astype(np.float32), pair_return_corr_20=rng.normal(size=n).astype(np.float32))
    return dict(btc=frames['btc'], eth=frames['eth'], candle_end=end, market=features, returns=returns,
                valid=np.ones(n, bool))


class ModelInputs(unittest.TestCase):
    def context(self, inputs):
        ctx = system.Context.__new__(system.Context)
        ctx.columns = list(inputs['market'])
        ctx.market = np.column_stack([inputs['market'][c] for c in ctx.columns])
        highs, lows = [[inputs[a][c].to_numpy() for a in ('btc', 'eth')] for c in ('high', 'low')]
        ctx.moments = {'book_sigma_close_hl60': ewma_moments(inputs['returns'], 60),
                       'book_sigma_range_hl60': ewma_range_moments(highs, lows, inputs['returns'], 60)}
        return ctx

    def test_candidate_books_get_the_inputs_the_models_were_trained_on(self):
        inputs, bar = market(), 300
        # Equity 10,000 with a peak of 10,500 (room 5.5%), holding +15,000 BTC and -5,000 ETH after a $6 fee.
        frame = self.context(inputs).frame(np.array([[15_000.0, -5_000.0]]), np.array([6.0]), 10_000.0, 10_500.0, bar)
        rows = labelled_columns(inputs, np.array([bar]), np.array([0]), np.array([[0.75, -0.25]]), np.array([0.055]),
                                np.array([2.0]), np.array([0.0003]), [15])
        for column in ('w_btc', 'w_eth', 'room', 'leverage', 'log_leverage', 'fee', 'delta', 'log_delta',
                       'book_sigma_close_hl60', 'book_sigma_range_hl60', 'log_delta_over_sigma',
                       'log_delta_over_sigma_range', 'btc_feature', 'pair_return_corr_20'):
            np.testing.assert_allclose(frame[column].iloc[0], rows[column][0], rtol=1e-5, err_msg=column)

    def test_a_flat_book_has_no_risk(self):
        class Model:
            def predict_proba(self, frame):
                return np.column_stack([1 - frame['leverage'] / 10, frame['leverage'] / 10])
        ctx = self.context(market())
        ctx.xgboost = dict(model=Model(), columns=['leverage', 'room'])
        p = ctx.probability('xgboost', np.array([[0.0, 0.0], [20_000.0, 0.0]]), np.zeros(2), 10_000.0, 10_000.0, 300)
        np.testing.assert_allclose(p, [0.0, 0.2])

    def test_the_fast_path_places_every_input_where_predict_proba_reads_it(self):
        columns = ['leverage', 'btc_feature', 'room', 'pair_return_corr_20', 'w_btc']
        weights = np.arange(1, len(columns) + 1, dtype=np.float64)

        class Booster:
            def inplace_predict(self, x, iteration_range, validate_features):
                return x.astype(np.float64) @ weights

        class Model:
            def predict_proba(self, frame):
                score = frame[columns].to_numpy(np.float64) @ weights
                return np.column_stack([1 - score, score])

        ctx = self.context(market())
        ctx.xgboost, ctx.booster, ctx.trees = dict(model=Model(), columns=columns), Booster(), (0, 1)
        position = {c: i for i, c in enumerate(ctx.columns)}
        ctx.market_slots = np.array([j for j, c in enumerate(columns) if c in position])
        ctx.market_sources = np.array([position[c] for c in columns if c in position])
        ctx.account_slots = [(j, c) for j, c in enumerate(columns) if c not in position]
        account = ctx.inputs(np.array([[15_000.0, -5_000.0], [8_000.0, 0.0]]), np.array([6.0, 4.0]), 10_000.0, 10_500.0, 300)
        np.testing.assert_allclose(ctx.predict_xgboost(account, 300, 2), ctx.predict_xgboost(account, 300, 2, fast=False),
                                   rtol=1e-5)

    def test_past_the_line_every_held_book_breaches_without_asking_the_model(self):
        class Model:
            def predict_proba(self, frame):
                raise AssertionError('the model must not see an account past its line')
        ctx = self.context(market())
        ctx.xgboost = dict(model=Model(), columns=['leverage'])
        books = np.array([[0.0, 0.0], [5_000.0, 0.0]])
        np.testing.assert_allclose(ctx.probability('xgboost', books, np.zeros(2), 8_900.0, 10_000.0, 300), [0.0, 1.0])
        np.testing.assert_allclose(ctx.probability('xgboost', books, np.zeros(2), -50.0, 10_000.0, 300), [0.0, 1.0])


class Models(unittest.TestCase):
    def test_a_model_file_written_by_the_command_line_still_loads(self):
        # `python -m pretrade.baselines` pickles its calibration class as __main__.Platt.
        from pretrade.baselines import Platt
        raw = pickle.dumps(dict(platt=Platt()), protocol=0).replace(b'pretrade.baselines', b'__main__')
        self.assertIsInstance(system.ModelFile(io.BytesIO(raw)).load()['platt'], Platt)


class Summary(unittest.TestCase):
    def test_each_trader_counts_as_at_most_ten_episodes(self):
        rows = []
        for account, episodes, reached in (('a', 20, True), ('b', 2, False)):
            for e in range(episodes):
                for rung, exposure in (('as_traded', 100.0), ('stop', 50.0)):
                    rows.append(dict(account=account, episode=e, rung=rung, gamma=np.nan, seed=-1,
                                     first_breach_ms=1 if reached else None, max_drawdown=0.15 if reached else 0.02,
                                     forced_exit_ms=None, final_equity=90.0, capital=100.0, exposure=exposure,
                                     cut_orders=0, increase_orders=1, monitor_cut=0.0, liquidations=0))
        report = system.summarize(pd.DataFrame(rows), draws=20)
        stop = next(r for r in report['rungs'] if r['rung'] == 'stop')
        self.assertEqual((stop['liquidations'], stop['liquidated_notional_vs_traded']), (0.0, 0.0))
        self.assertAlmostEqual(stop['reached'], 10 / 12)          # trader a counts as 10 episodes, not 20
        self.assertAlmostEqual(stop['exposure_removed'], 0.5)
        self.assertAlmostEqual(stop['depth'], 10 * 0.05 / 12)
        self.assertEqual((stop['episodes'], stop['traders']), (22, 2))


if __name__ == '__main__':
    unittest.main()
