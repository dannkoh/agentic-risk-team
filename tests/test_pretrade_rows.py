"""Hand-checkable frozen-book labels, timing, split boundaries and the formula baseline."""
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pretrade.baselines import breach_tables, formula_probability
from pretrade.rows import (book_mae, book_menu, book_sigma, decision_times, label_comparison, path_closes,
                           path_ratios, peak_breach, sample_books)


def single(closes):
    """One long BTC position: per asset close paths for a (1, 0) book."""
    closes = np.atleast_2d(np.asarray(closes, np.float64))
    return np.array([[1.0, 0.0]] * len(closes)), [closes, np.zeros_like(closes)]


class PathRatios(unittest.TestCase):
    def test_entry_is_next_open_and_path_excludes_decision_bar(self):
        open_ = np.array([100., 200., 200., 200., 200.])
        high = np.array([999., 210., 220., 205., 999.])
        low = np.array([1., 190., 180., 195., 1.])
        close = np.array([1., 202., 196., 199., 1.])
        lows, highs = path_ratios(open_, high, low, np.array([0]), 3)
        # Bar 0 (the decision bar) and bar 4 (after the horizon) must not enter.
        np.testing.assert_allclose(lows[0], [-0.05, -0.10, -0.025], rtol=1e-6)
        np.testing.assert_allclose(highs[0], [0.05, 0.10, 0.025], rtol=1e-6)
        np.testing.assert_allclose(path_closes(open_, close, np.array([0]), 3)[0], [0.01, -0.02, -0.005], rtol=1e-6)


class BookMae(unittest.TestCase):
    def ratios(self):
        btc = (np.array([[-0.01, -0.03]], np.float32), np.array([[0.02, 0.01]], np.float32))
        eth = (np.array([[-0.04, -0.01]], np.float32), np.array([[0.01, 0.05]], np.float32))
        return [btc, eth]

    def test_single_asset_matches_position_mae(self):
        self.assertAlmostEqual(book_mae(np.array([[1.0, 0.0]]), self.ratios())[0], 0.03, places=6)
        self.assertAlmostEqual(book_mae(np.array([[-1.0, 0.0]]), self.ratios())[0], 0.02, places=6)

    def test_two_assets_sum_adverse_extremes_per_bar(self):
        # Long 0.5 BTC, short 0.5 ETH: bar 1 -> 0.5*-0.01 + -0.5*0.01 = -0.01; bar 2 -> -0.015 - 0.025 = -0.04.
        self.assertAlmostEqual(book_mae(np.array([[0.5, -0.5]]), self.ratios())[0], 0.04, places=6)


class PeakBreach(unittest.TestCase):
    def test_gains_given_back_reach_the_raised_boundary(self):
        # Equity at its peak, room 10% (b = 0.1), 10x leverage: delta = 1%. The book rises 0.8%,
        # raising the peak, then falls to -0.3%: equity is below 90% of the new peak.
        weights, closes = single([0.008, -0.003])
        self.assertEqual(peak_breach(weights, closes, [0.01], [10.0], [1, 2])[0].tolist(), [0, 1])
        # The superseded label keeps today's boundary, so it sees only a 0.3% adverse move.
        ratios = [(closes[0], closes[0]), (closes[1], closes[1])]
        self.assertLess(book_mae(weights, ratios)[0], 0.01)

    def test_deep_drawdown_needs_a_large_rally_before_the_peak_matters(self):
        # b = 0.005 at 1x: a new peak needs a (0.1 - 0.005) / 0.9 = 10.6% rally, so a 5% rally changes nothing.
        weights, closes = single([0.05, 0.0, -0.004])
        self.assertEqual(peak_breach(weights, closes, [0.005], [1.0], [3])[0, 0], 0)
        weights, closes = single([0.05, 0.0, -0.006])
        self.assertEqual(peak_breach(weights, closes, [0.005], [1.0], [3])[0, 0], 1)

    def test_entry_fee_uses_up_room(self):
        weights, closes = single([-0.0006])
        self.assertEqual(peak_breach(weights, closes, [0.001], [5.0], [1])[0, 0], 0)
        self.assertEqual(peak_breach(weights, closes, [0.001], [5.0], [1], fee=0.0005)[0, 0], 1)

    def test_longer_horizons_and_bar_extremes_never_lower_the_label(self):
        rng = np.random.default_rng(1)
        n, h = 2000, 30
        weights = sample_books(n, rng)
        closes = [np.cumsum(rng.normal(0, 0.002, (n, h)), axis=1) for _ in range(2)]
        ratios = [(c - np.abs(rng.normal(0, 0.001, (n, h))), c + np.abs(rng.normal(0, 0.001, (n, h)))) for c in closes]
        delta, leverage = rng.uniform(0.0005, 0.01, n), rng.uniform(1, 20, n)
        marks = peak_breach(weights, closes, delta, leverage, [5, 15, 30])
        wicks = peak_breach(weights, closes, delta, leverage, [5, 15, 30], ratios=ratios)
        self.assertTrue(np.all(np.diff(marks, axis=1) >= 0))
        self.assertTrue(np.all(wicks >= marks))


class LabelComparison(unittest.TestCase):
    def test_edge_values_stored_as_float32_still_group(self):
        n = 400
        rng = np.random.default_rng(5)
        weights = sample_books(n, rng)
        room = rng.uniform(0.005, 0.1, n)
        room[:2] = [0.005 - 1e-9, 0.1 + 1e-9]
        leverage = np.exp(rng.uniform(0, np.log(20), n))
        leverage[:2] = [1 - 1e-7, 20 + 1e-6]
        frame = pd.DataFrame(dict(w_btc=weights[:, 0], w_eth=weights[:, 1], room=room.astype(np.float32),
                                  leverage=leverage.astype(np.float32)))
        for name in ('y', 'y_nofee', 'y_wick', 'y_fixed'):
            frame[f'{name}_h15'] = rng.integers(0, 2, n).astype(np.int8)
        result = label_comparison(frame, [15])[15]
        self.assertEqual(sum(g['rows'] for g in result['by_room'].values()), n)
        self.assertEqual(sum(g['rows'] for g in result['by_leverage'].values()), n)
        self.assertEqual(set(result['by_book']), {'single', 'same_sign', 'hedged'})


class Books(unittest.TestCase):
    def test_gross_weight_is_one(self):
        np.testing.assert_allclose(np.abs(book_menu()).sum(axis=1), 1.0)
        books = sample_books(10_000, np.random.default_rng(0))
        self.assertAlmostEqual((books == 0).any(axis=1).mean(), 0.5, delta=0.02)

    def test_hedged_book_has_lower_sigma(self):
        moments = np.array([[1e-6, 1e-6, 0.8e-6]] * 2)
        sigma = book_sigma(np.array([[0.5, 0.5], [0.5, -0.5]]), moments)
        self.assertLess(sigma[1], sigma[0])


class Splits(unittest.TestCase):
    def test_paths_never_cross_a_split_boundary(self):
        end = pd.date_range('2023-12-31 23:00', periods=180, freq='1min', tz='UTC') + pd.Timedelta(minutes=1)
        index, split = decision_times(end, np.ones(len(end), bool), stride=1, horizon=60)
        boundary = pd.Timestamp('2024-01-01', tz='UTC')
        for t, name in zip(index, split):
            if name == 'train':
                self.assertLessEqual(end[t + 60], boundary)
            else:
                self.assertGreaterEqual(end[t], boundary)


class Formula(unittest.TestCase):
    def frame(self, room, leverage, fee=0.0):
        room, leverage = np.broadcast_arrays(np.asarray(room, float), np.asarray(leverage, float))
        return pd.DataFrame(dict(delta=room / leverage, leverage=leverage, fee=fee))

    def test_agrees_with_the_label_on_gaussian_paths(self):
        rng = np.random.default_rng(2)
        h, sigma, n = 60, 0.001, 20_000
        table = breach_tables([h], paths=100_000, seed=3)[h]
        for room, leverage in ((0.1, 10.0), (0.03, 5.0), (0.08, 20.0)):
            weights, closes = single(np.cumsum(rng.normal(0, sigma, (n, h)), axis=1))
            labels = peak_breach(weights, closes, np.full(n, room / leverage), np.full(n, leverage), [h])
            p = formula_probability(self.frame([room], [leverage]), [sigma], table)[0]
            self.assertAlmostEqual(labels.mean(), p, delta=0.015, msg=(room, leverage))

    def test_more_room_lowers_and_more_leverage_raises_the_probability(self):
        table = breach_tables([60], paths=50_000, seed=4)[60]
        rooms = np.linspace(0.005, 0.1, 20)
        p = formula_probability(self.frame(rooms, 10.0), np.full(20, 0.001), table)
        self.assertTrue(np.all(np.diff(p) <= 0))
        levers = np.linspace(1, 20, 20)
        p = formula_probability(self.frame(0.05, levers), np.full(20, 0.001), table)
        self.assertTrue(np.all(np.diff(p) >= 0))


if __name__ == '__main__':
    unittest.main()
