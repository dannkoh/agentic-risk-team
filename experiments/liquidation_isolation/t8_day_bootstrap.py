"""Sensitivity: the key in-band quantities with calendar-time block bootstraps instead of the whole-trader bootstrap.

Liquidations cluster on days of large price moves, so outcomes of different traders are dependent through the common
price path; a trader bootstrap treats them as independent. Here the test rows are resampled by UTC day of the decision
(92 blocks) and, more crudely, by 7-day block (14 blocks), 200 draws each (seed 0). Same point estimates as tests 1-3 and
7; only the intervals change. Writes results/t8_day_bootstrap.csv.
"""
import time

import numpy as np
import pandas as pd
from scipy.special import expit, logit

from iso_common import (BAND, FP, R, SCORES, SRCW, auc_strata, brier_draws, capture_draws, ci, first_passage_rank, load_rows,
                        logit_fit, weighted_bins)

t0 = time.time()
rows = load_rows()
te = rows[rows.period == 'test'].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
y, w = te.y24.to_numpy(float), te.w.to_numpy(float)
pa = te.p_arith.to_numpy()
band = (pa >= BAND[0]) & (pa <= BAND[1])
fp = first_passage_rank(te)
bins20 = weighted_bins(fp, w, 20)
bins_band = weighted_bins(fp[band], w[band], 10)
day = te.t_dec.to_numpy() // 86_400_000
lg = lambda p: logit(np.clip(p, 1e-6, 1 - 1e-6))
M = {k: pt[SCORES[k]].to_numpy() for k in SCORES}
FULL = 'A+S+T HGB'


def block_weights(block, draws=200, seed=0):
    u, code = np.unique(block, return_inverse=True)
    rng = np.random.default_rng(seed)
    c = np.vstack([np.ones(len(u)), np.stack([np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u)) for _ in range(draws)])])
    return c[:, code] * w, len(u)


# mirror band of the full model
o = np.argsort(fp, kind='stable')
cq = np.empty(len(te))
cq[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
q_lo, q_hi = float(cq[band].min()), float(cq[band].max())
s = M[FULL] + np.random.default_rng(3).random(len(te)) * 1e-12
o = np.argsort(s, kind='stable')
cm = np.empty(len(te))
cm[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
mirror = (cm >= q_lo) & (cm <= q_hi)

out = []
for bname, block in (('UTC day', day), ('7-day block', (day - day.min()) // 7)):
    Wm, nb = block_weights(block)
    Wb = Wm[:, band]
    res = {}
    a_f, a_m = auc_strata(fp, y, Wm), auc_strata(M[FULL], y, Wm)
    res['all rows: AUROC full - first-passage'] = a_m - a_f
    res['all rows: Brier skill full vs first-passage'] = 1 - brier_draws(M[FULL], y, Wm) / brier_draws(M[FP], y, Wm)
    for k in ('A HGB', 'A+S HGB', FULL):
        res[f'in band: AUROC {k} - first-passage'] = auc_strata(M[k][band], y[band], Wb) - auc_strata(fp[band], y[band], Wb)
        res[f'in band, 10 bins: within-bin AUROC {k} - first-passage'] = (auc_strata(M[k][band], y[band], Wb, bins_band)
                                                                          - auc_strata(fp[band], y[band], Wb, bins_band))
    res[f'in band, 10 bins: within-bin AUROC {FULL}'] = auc_strata(M[FULL][band], y[band], Wb, bins_band)
    res['all rows, 20 bins: within-bin AUROC full - first-passage'] = auc_strata(M[FULL], y, Wm, bins20) - auc_strata(fp, y, Wm, bins20)
    res['in band: Brier skill full vs first-passage (as shipped)'] = 1 - brier_draws(M[FULL][band], y[band], Wb) / brier_draws(M[FP][band], y[band], Wb)
    X = np.column_stack([np.ones(band.sum()), lg(M[FP][band]), lg(M[FULL][band])])
    beta = np.array([logit_fit(X, y[band], Wb[d]) for d in range(len(Wb))])
    res['in band: encompassing coefficient on logit(full)'] = beta[:, 2]
    Wmi = Wm[:, mirror]
    res['mirror band (selected on full): AUROC full - first-passage'] = auc_strata(M[FULL][mirror], y[mirror], Wmi) - auc_strata(fp[mirror], y[mirror], Wmi)
    c_m = capture_draws(M[FULL][band], y[band], Wb, (0.10, 0.20))
    c_f = capture_draws(fp[band], y[band], Wb, (0.10, 0.20))
    res['in band: capture at 10%, full - first-passage'] = c_m[:, 0] - c_f[:, 0]
    res['in band: capture at 20%, full - first-passage'] = c_m[:, 1] - c_f[:, 1]
    for k, d in res.items():
        out.append(dict(block=bname, blocks=nb, quantity=k, point=float(d[0]), lo=ci(d[1:])[0], hi=ci(d[1:])[1]))
    print(bname, f'{time.time() - t0:.0f}s', flush=True)
df = pd.DataFrame(out)
df.to_csv(f'{R}/t8_day_bootstrap.csv', index=False)
pd.set_option('display.width', 250)
print(df.round(4).to_string())
print(f'total {time.time() - t0:.0f}s')
