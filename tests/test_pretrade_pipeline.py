"""End-to-end baselines, MLP and evaluation on small synthetic rows.

Needs xgboost and torch; skipped where they are not installed.
"""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pretrade.rows import EWMA_HALF_LIVES, HORIZONS, ROOM_RANGE, sample_books

AVAILABLE = all(importlib.util.find_spec(name) for name in ('torch', 'xgboost'))


def synthetic_rows(folder, seed=0):
    """Rows whose breach risk rises with a volatility feature and leverage, and falls with room."""
    rng = np.random.default_rng(seed)
    market = ['btc_return_vol_20', 'btc_rsi_14', 'eth_atr_normalized_14', 'eth_cci_20', 'pair_return_corr_20',
              'btc_log1p_volume']
    parts, row_id = {}, 0
    for name, start, n in (('train', '2023-01-01', 3000), ('validation', '2024-01-01', 1000),
                           ('development_test', '2024-07-01', 1000)):
        weights = sample_books(n, rng)
        room = rng.uniform(*ROOM_RANGE, n)
        leverage = np.exp(rng.uniform(0, np.log(20), n))
        fee = 0.0005 * rng.uniform(0.05, 1, n)
        delta = room / leverage
        sigma = np.exp(rng.normal(np.log(8e-4), 0.4, n))
        frame = pd.DataFrame({f: rng.normal(size=n).astype(np.float32) for f in market})
        frame['btc_return_vol_20'] = np.log(sigma).astype(np.float32)
        steps = np.abs(rng.normal(size=(n, len(HORIZONS)))) * sigma[:, None] * np.sqrt(np.diff([0, *HORIZONS]))
        loss = np.cumsum(steps, axis=1) + fee[:, None] + 0.002 * leverage[:, None] * room[:, None]
        frame = frame.assign(
            row_id=np.arange(row_id, row_id + n), split=name,
            decision_time=pd.date_range(start, periods=n, freq='37min', tz='UTC'), decision_index=np.arange(n),
            w_btc=weights[:, 0].astype(np.float32), w_eth=weights[:, 1].astype(np.float32),
            room=room.astype(np.float32), leverage=leverage.astype(np.float32),
            log_leverage=np.log(leverage).astype(np.float32), fee=fee.astype(np.float32),
            delta=delta.astype(np.float32), log_delta=np.log(delta).astype(np.float32),
            log_delta_over_sigma=np.log(delta / sigma).astype(np.float32),
            log_delta_over_sigma_range=np.log(delta / (1.1 * sigma)).astype(np.float32))
        for k, h in enumerate(HORIZONS):
            frame[f'y_h{h}'] = (loss[:, k] >= delta).astype(np.int8)
        for hl in EWMA_HALF_LIVES:
            frame[f'book_sigma_close_hl{hl}'] = (sigma * rng.uniform(0.8, 1.2, n)).astype(np.float32)
            frame[f'book_sigma_range_hl{hl}'] = (sigma * rng.uniform(0.9, 1.1, n)).astype(np.float32)
        frame.to_parquet(Path(folder) / f'rows_{name}.parquet')
        parts[name], row_id = frame, row_id + n
    manifest = dict(horizons_minutes=list(HORIZONS), ewma_half_lives=list(EWMA_HALF_LIVES), market_features=market)
    (Path(folder) / 'manifest.json').write_text(json.dumps(manifest))
    return parts


@unittest.skipUnless(AVAILABLE, 'needs torch and xgboost')
class Pipeline(unittest.TestCase):
    def test_baselines_mlp_and_evaluation_agree_on_rows(self):
        from pretrade import baselines, evaluate, mlp
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            parts = synthetic_rows(folder)
            # A real-book-like extra set: development rows tagged with replay windows, plus sealed rows to skip.
            real = pd.concat([parts['development_test'].assign(window_id=lambda f: f['row_id'] % 5),
                              parts['train'].head(50).assign(split='sealed_test', window_id=9)], ignore_index=True)
            real.to_parquet(folder / 'real.parquet')
            extra = [f'real={folder / "real.parquet"}']
            baselines.run(folder, folder / 'baselines', threads=2, seed=0, table_paths=20_000, extra=extra)
            mlp.run(folder, folder / 'mlp', threads=2, seed=0, quick=True, extra=extra)
            real_report = evaluate.evaluate(
                [folder / 'baselines/scores_real.parquet', folder / 'mlp/scores_real.parquet'], folder / 'real-eval',
                seed=0, blocks=dict(day=('1D', 10), group=('column:window_id', 10)), split='development_test')
            scored = pd.read_parquet(folder / 'baselines/scores_real.parquet')
            self.assertEqual(len(scored), len(parts['development_test']))   # sealed rows are never scored
            self.assertEqual(sorted(scored['window_id'].unique()), [0, 1, 2, 3, 4])
            self.assertIn('group', real_report['results'][60]['methods']['B3_xgboost']['brier_skill_95ci'])

            # Real train/validation books join training with the same total weight as the sampled books.
            mixed = pd.concat([real, parts['train'].head(300).assign(window_id=7),
                               parts['validation'].head(100).assign(window_id=8)], ignore_index=True)
            mixed.to_parquet(folder / 'mixed.parquet')
            notes = baselines.run(folder, folder / 'baselines-mixed', threads=2, seed=0, table_paths=20_000,
                                  train_extra=folder / 'mixed.parquet')
            self.assertEqual(notes['training_rows']['train'], dict(rows=3300, real=300))
            mlp_notes = mlp.run(folder, folder / 'mlp-mixed', threads=2, seed=0, quick=True,
                                train_extra=folder / 'mixed.parquet')
            self.assertEqual(mlp_notes['training_rows']['validation'], dict(rows=1100, real=100))
            report = evaluate.evaluate([folder / 'baselines/scores.parquet', folder / 'mlp/scores.parquet'],
                                       folder / 'evaluation', seed=0, blocks=dict(day=('1D', 20), week=('7D', 10)))

            scores = pd.read_parquet(folder / 'mlp/scores.parquet')
            np.testing.assert_array_equal(scores['row_id'], parts['development_test']['row_id'])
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
