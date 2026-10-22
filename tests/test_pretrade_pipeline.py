"""End-to-end baselines, MLP and evaluation on one small synthetic row file.

Needs xgboost and torch; skipped where they are not installed.
"""
import importlib.util
from pathlib import Path
import pickle
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pretrade.rows import EWMA_HALF_LIVES, HORIZONS, ROOM_RANGE, row_layout, sample_books

AVAILABLE = all(importlib.util.find_spec(name) for name in ('torch', 'xgboost'))
MARKET = ['btc_return_vol_20', 'btc_rsi_14', 'eth_atr_normalized_14', 'eth_cci_20', 'pair_return_corr_20',
          'btc_log1p_volume']


def synthetic_rows(path, seed=0):
    """A row file whose breach risk rises with a volatility feature and leverage, and falls with room.

    Laid out like rows_real.parquet: one file, a 'split' column, traders in 'account', and a sealed block.
    """
    rng = np.random.default_rng(seed)
    parts, row_id = {}, 0
    for name, start, n in (('train', '2023-01-01', 3000), ('validation', '2024-01-01', 1000),
                           ('development_test', '2024-07-01', 1000), ('sealed_test', '2025-01-01', 200)):
        weights = sample_books(n, rng)
        room = rng.uniform(*ROOM_RANGE, n)
        leverage = np.exp(rng.uniform(0, np.log(20), n))
        fee = 0.0005 * rng.uniform(0.05, 1, n)
        delta = room / leverage
        sigma = np.exp(rng.normal(np.log(8e-4), 0.4, n))
        frame = pd.DataFrame({f: rng.normal(size=n).astype(np.float32) for f in MARKET})
        frame['btc_return_vol_20'] = np.log(sigma).astype(np.float32)
        steps = np.abs(rng.normal(size=(n, len(HORIZONS)))) * sigma[:, None] * np.sqrt(np.diff([0, *HORIZONS]))
        loss = np.cumsum(steps, axis=1) + fee[:, None] + 0.002 * leverage[:, None] * room[:, None]
        frame = frame.assign(
            row_id=np.arange(row_id, row_id + n), split=name, account=rng.integers(0, 40, n),
            decision_time=pd.date_range(start, periods=n, freq='37min', tz='UTC'), decision_index=np.arange(n),
            w_btc=weights[:, 0].astype(np.float32), w_eth=weights[:, 1].astype(np.float32),
            room=room.astype(np.float32), leverage=leverage.astype(np.float32),
            log_leverage=np.log(leverage).astype(np.float32), fee=fee.astype(np.float32),
            delta=delta.astype(np.float32), log_delta=np.log(delta).astype(np.float32),
            log_delta_over_sigma=np.log(delta / sigma).astype(np.float32),
            log_delta_over_sigma_range=np.log(delta / (1.1 * sigma)).astype(np.float32))
        for k, h in enumerate(HORIZONS):
            frame[f'y_h{h}'] = (loss[:, k] >= delta).astype(np.int8)
            frame[f'y_nofee_h{h}'] = frame[f'y_h{h}']
        for hl in EWMA_HALF_LIVES:
            frame[f'book_sigma_close_hl{hl}'] = (sigma * rng.uniform(0.8, 1.2, n)).astype(np.float32)
            frame[f'book_sigma_range_hl{hl}'] = (sigma * rng.uniform(0.9, 1.1, n)).astype(np.float32)
        parts[name], row_id = frame, row_id + n
    pd.concat(parts.values(), ignore_index=True).to_parquet(path)
    return parts


class Layout(unittest.TestCase):
    def test_layout_comes_from_the_column_names(self):
        columns = ['row_id', 'split', 'w_btc', 'w_eth', 'net_btc', *MARKET, 'y_h60', 'y_h15', 'y_nofee_h60',
                   'y_wick_h60', 'book_sigma_close_hl60', 'book_sigma_close_hl15', 'book_sigma_range_hl60']
        layout = row_layout(columns)
        self.assertEqual(layout['horizons_minutes'], [15, 60])
        self.assertEqual(layout['market_features'], MARKET)
        self.assertEqual(layout['ewma_half_lives'], [15, 60])


class WeightedEvaluation(unittest.TestCase):
    def test_the_weight_column_weights_every_score(self):
        from pretrade import evaluate
        rng = np.random.default_rng(1)
        n = 600
        good = np.arange(n) < n // 2                # the method is right on these rows and wrong on the rest
        books = np.array([[1.0, 0.0], [0.5, 0.5], [0.5, -0.5]])[np.arange(n) % 3]
        frame = pd.DataFrame(dict(row_id=np.arange(n), w_btc=books[:, 0], w_eth=books[:, 1],
                                  decision_time=pd.date_range('2024-07-01', periods=n, freq='h', tz='UTC')))
        y60 = rng.integers(0, 2, n)
        for h, y in ((15, y60 * (rng.random(n) < 0.5)), (60, y60)):
            frame[f'y_h{h}'] = y
            frame[f'B2_plus__h{h}'] = np.where(np.arange(n) % 2, 0.05, 0.5)
            frame[f'M__h{h}'] = np.where(good, 0.1 + 0.8 * y, 0.9 - 0.8 * y)
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            frame.to_parquet(folder / 'plain.parquet')
            frame.assign(weight=np.where(good, 1.0, 0.01)).to_parquet(folder / 'weighted.parquet')
            plain = evaluate.evaluate([folder / 'plain.parquet'], folder / 'plain', seed=0, blocks=dict(day=('1D', 5)))
            weighted = evaluate.evaluate([folder / 'weighted.parquet'], folder / 'weighted', seed=0,
                                         blocks=dict(day=('1D', 5)))
        self.assertGreater(plain['results'][60]['methods']['M']['brier'], 0.3)
        self.assertLess(weighted['results'][60]['methods']['M']['brier'], 0.05)
        self.assertLess(weighted['results'][60]['methods']['M']['ece'], plain['results'][60]['methods']['M']['ece'])
        self.assertEqual((plain['row_weights'], weighted['row_weights']), ('none', 'weight column'))


@unittest.skipUnless(AVAILABLE, 'needs torch and xgboost')
class Pipeline(unittest.TestCase):
    def test_baselines_mlp_and_evaluation_agree_on_one_row_file(self):
        from pretrade import baselines, evaluate, mlp
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            rows = folder / 'rows_real.parquet'
            parts = synthetic_rows(rows)
            layout, loaded = baselines.load(rows)
            self.assertEqual(layout['market_features'], MARKET)
            self.assertNotIn('sealed_test', loaded)
            self.assertTrue((loaded['train']['weight'] == 1).all())

            notes = baselines.run(rows, folder / 'baselines', threads=2, seed=0, table_paths=20_000)
            self.assertEqual(notes['block_rows'], dict(train=3000, validation=1000, development_test=1000))
            with open(folder / 'baselines/models.pkl', 'rb') as f:   # what the system replay's gates read
                models = pickle.load(f)
            self.assertEqual(sorted(models['models']), sorted(HORIZONS))
            self.assertEqual(set(models['models'][120]), {'formula', 'xgboost'})
            self.assertEqual(models['layout']['market_features'], MARKET)
            mlp.run(rows, folder / 'mlp', threads=2, seed=0, quick=True)
            scores = [folder / 'baselines/scores.parquet', folder / 'mlp/scores.parquet']
            for path in scores:
                scored = pd.read_parquet(path)   # the development test only; the sealed block is never scored
                np.testing.assert_array_equal(scored['row_id'], parts['development_test']['row_id'])
                self.assertIn('account', scored)

            by_trader = evaluate.evaluate(scores, folder / 'by-trader', seed=0,
                                          blocks=dict(day=('1D', 10), group=('column:account', 10)))
            self.assertIn('group', by_trader['results'][60]['methods']['B3_xgboost']['brier_skill_95ci'])
            report = evaluate.evaluate(scores, folder / 'evaluation', seed=0, blocks=dict(day=('1D', 20), week=('7D', 10)))

            # Only the monotone head guarantees the order; per-horizon baselines may pick different volatilities.
            for name in ('MLP_monotone', 'MLP_monotone_temp'):
                self.assertEqual(report['horizon_order'][name]['share'], 0.0, name)
            for h in HORIZONS:
                methods = report['results'][h]['methods']
                for name in ('B1_arithmetic', 'B2_plus', 'B3_xgboost_formula_inputs', 'B3_xgboost_volatility',
                             'MLP_separate_temp'):
                    self.assertIn(name, methods)
                self.assertIn('brier_skill_95ci', methods['B3_xgboost'])
                self.assertIn('beyond_formula_auroc', methods['B3_xgboost'])
                self.assertIn('B3_xgboost - MLP_monotone_temp', report['results'][h]['pairs'])
                # The synthetic risk is learnable, so the learned and calibrated methods rank better than chance.
                for name in ('B1_arithmetic', 'B2_plus', 'B3_xgboost', 'MLP_monotone_temp'):
                    self.assertGreater(methods[name]['auroc'], 0.6, (h, name))
            self.assertIn('### Horizon 15', (folder / 'evaluation/results.md').read_text())


if __name__ == '__main__':
    unittest.main()
