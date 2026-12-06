"""Fix every gate's thresholds BEFORE the replay, from the training quarter only, and check the fast scorers.

Thresholds: for each score (G1 HGB A+S+T, G2 logistic A, G3 raw first-passage probability) the weighted quantile of the
score on the training-quarter decisions (episodes starting 2024-07-01 .. 2024-09-30; liquidation_hazard rows_train,
weights w) at 1 - q, so that a share q of training decisions would be cut at full size, for
q in CUT_LEVELS. No Oct-Dec number is used to choose them.

Check: on every test-quarter decision row (rows_test), fast_transform + the scorers reproduce HazardModel.predict
(G1, G2) and the stored p_arith (G3; G3 is used as log p, unfloored, so that the 47% of weighted training decisions
whose p_arith sits at the stored 1e-6 floor are still ranked by distance / sigma).

python -B thresholds.py  -> work/thresholds.json
"""
import json

import numpy as np
import pandas as pd
from scipy.stats import norm

from policy_lib import HAZ_DIR, WORK, HazardModel, Scorers, fast_transform, SETS
from hazard_model import ARITH_RAW, STATE_RAW, TRAIT_RAW, transform

CUT_LEVELS = [0.03, 0.06, 0.10, 0.15, 0.22, 0.30, 0.45, 0.60]


def wquantile(x, w, q):
    o = np.argsort(x, kind='stable')
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])


def main():
    hm = HazardModel()
    sc = Scorers(hm)
    raw_cols = ARITH_RAW + STATE_RAW + TRAIT_RAW
    out = {'cut_levels': CUT_LEVELS, 'source': 'liquidation_hazard/work/rows_train.parquet (episodes starting 2024-07-01..2024-09-30), weighted by w'}
    checks = {}
    for part in ('train', 'test'):
        rows = pd.read_parquet(f'{HAZ_DIR}/work/rows_{part}.parquet')
        d = {c: rows[c].to_numpy(float) for c in raw_cols}
        X = fast_transform(d)
        F = transform(rows[raw_cols])[SETS['A+S+T']].to_numpy(float)
        same = np.array_equal(np.isnan(X), np.isnan(F)) and np.nanmax(np.abs(X - F)) < 1e-12
        s1 = sc.g1(X, d)
        s2 = sc.g2(X, d)
        s3 = sc.g3(X, d)
        if part == 'test':
            checks_g3 = float(np.abs(np.exp(s3) - np.where(d['dist'] <= 0, 1.0, 2 * norm.sf(d['dist_sigma']))).max())
        if part == 'test':
            p1 = hm.predict(rows[raw_cols], features='A+S+T', model='hgb')
            p2 = hm.predict(rows[raw_cols], features='A', model='logistic')
            pt = pd.read_parquet(f'{HAZ_DIR}/work/preds_test.parquet')
            checks = dict(transform_identical=bool(same), g1_vs_predict_maxabs=float(np.abs(s1 - p1).max()),
                          g2_vs_predict_maxabs=float(np.abs(s2 - p2).max()),
                          g1_vs_preds_test_maxabs=float(np.abs(np.sort(s1) - np.sort(pt['p_y24_A+S+T_hgb'].to_numpy())).max()),
                          g2_vs_preds_test_maxabs=float(np.abs(np.sort(s2) - np.sort(pt['p_y24_A_logistic'].to_numpy())).max()),
                          g3_exp_vs_formula_maxabs=checks_g3,
                          g3_vs_stored_p_arith_maxabs_above_floor=float(np.abs(np.exp(s3) - d['p_arith'])[d['p_arith'] > 1e-6].max()),
                          rows=int(len(rows)))
            print(checks, flush=True)
            continue
        w = rows.w.to_numpy()
        assert same, 'fast_transform differs from hazard_model.transform on training rows'
        out['train_rows'] = int(len(rows))
        out['train_start_max'] = str(pd.Timestamp(rows.start_ms.max(), unit='ms', tz='UTC'))
        out['thresholds'] = {n: {str(q): wquantile(s, w, 1 - q) for q in CUT_LEVELS} for n, s in (('g1', s1), ('g2', s2), ('g3', s3))}
    out['checks'] = checks
    json.dump(out, open(f'{WORK}/thresholds.json', 'w'), indent=1)
    for n, v in out['thresholds'].items():
        print(n, {q: round(t, 5) for q, t in v.items()})


if __name__ == '__main__':
    main()
