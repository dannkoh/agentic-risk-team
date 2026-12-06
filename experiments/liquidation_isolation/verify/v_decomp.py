"""Verifier: where does the in-band information beyond a volatility-corrected formula come from?

Refits the FP+vol logistic of v_baseline.py (training rows only: logit P = a + b logit p_arith + c log sigma_day, hazard
procedure) and ranks every stored model inside 10 equal-weight in-band bins of it (the fair isolation against the stronger
baseline), with paired contrasts A HGB - FP+vol residual, A+S HGB - A HGB, full - A+S HGB (own trader bootstrap, seed
2026, 200 draws). Also prints the fitted coefficients (sign of the volatility term).
Writes verify/results/v_decomp.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from iso_common import Fitter, transform  # noqa: E402

SRCW = REPO_ROOT + '/experiments/liquidation_hazard/work'
rows = pd.read_parquet(f'{SRCW}/rows.parquet')
F = transform(rows)
tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
te_idx = np.flatnonzero((rows.period == 'test').to_numpy())
te = rows.iloc[te_idx].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
fpv, fitted, inf = fitter.lr(F, ['logit_p_arith', 'log_sigma_day'], rows.y24.to_numpy(float), te_idx)
coef = dict(zip(['logit_p_arith (standardised)', 'log_sigma_day (standardised)'], fitted['model'].coef_[0].tolist()),
            intercept=float(fitted['model'].intercept_[0]), C=inf['C'],
            sd=dict(logit_p_arith=fitted['prep']['logit_p_arith']['sd'], log_sigma_day=fitted['prep']['log_sigma_day']['sd']))
# implied exponent k in p = f(dist / sigma^k): coefficient ratio on raw scales, approximated around the band
print(coef, flush=True)
y, w = te.y24.to_numpy(float), te.w.to_numpy(float)
pa = te.p_arith.to_numpy(float)
band = (pa >= 0.01) & (pa <= 0.30)
yb, wb = y[band], w[band]
trader = te.trader.to_numpy()
ut, tc = np.unique(trader, return_inverse=True)
rng = np.random.default_rng(2026)
B = 200
Wt = np.vstack([w] + [np.bincount(rng.integers(0, len(ut), len(ut)), minlength=len(ut))[tc] * w for _ in range(B)])


def pooled(s, yy, ww, strata):
    num = den = 0.0
    for b in np.unique(strata):
        m = strata == b
        P, N = (ww[m] * yy[m]).sum(), (ww[m] * (1 - yy[m])).sum()
        if P > 0 and N > 0:
            k = ww[m] > 0
            num += roc_auc_score(yy[m][k], s[m][k], sample_weight=ww[m][k]) * P * N
            den += P * N
    return num / den


def eqw_bins(x, ww, k):
    o = np.argsort(x, kind='mergesort')
    c = np.cumsum(ww[o]) - ww[o]
    b = np.empty(len(x), int)
    b[o] = np.minimum(np.floor(c / ww.sum() * k).astype(int), k - 1)
    return b


ci = lambda v: [float(np.percentile(v[1:], 2.5)), float(np.percentile(v[1:], 97.5))]
bins = eqw_bins(fpv[band] + np.random.default_rng(9).random(band.sum()) * 1e-13, wb, 10)
S = {'FP+vol logistic (residual)': fpv, 'formula (-dist/sigma)': -te.dist_sigma.to_numpy(float),
     'A logistic': pt['p_y24_A_logistic'].to_numpy(), 'A HGB': pt['p_y24_A_hgb'].to_numpy(),
     'A+S HGB': pt['p_y24_A+S_hgb'].to_numpy(), 'A+S+T logistic': pt['p_y24_A+S+T_logistic'].to_numpy(),
     'full (A+S+T HGB)': pt['p_y24_A+S+T_hgb'].to_numpy()}
D = {k: np.array([pooled(s[band], yb, Wt[d][band], bins) for d in range(B + 1)]) for k, s in S.items()}
res = dict(coef=coef, within_FPvol_bins={k: [float(v[0])] + ci(v) for k, v in D.items()})
for a, b in (('A HGB', 'FP+vol logistic (residual)'), ('A logistic', 'FP+vol logistic (residual)'), ('A+S HGB', 'A HGB'),
             ('full (A+S+T HGB)', 'A+S HGB'), ('full (A+S+T HGB)', 'FP+vol logistic (residual)'), ('full (A+S+T HGB)', 'A HGB')):
    d = D[a] - D[b]
    res['within_FPvol_bins'][f'{a} - {b}'] = [float(d[0])] + ci(d)
# calendar-day block bootstrap of the key contrasts (UTC day of the decision, seed 2027)
day = te.t_dec.to_numpy() // 86_400_000
ud, dc = np.unique(day, return_inverse=True)
rng = np.random.default_rng(2027)
Wd = np.vstack([w] + [np.bincount(rng.integers(0, len(ud), len(ud)), minlength=len(ud))[dc] * w for _ in range(B)])
Dd = {k: np.array([pooled(S[k][band], yb, Wd[d][band], bins) for d in range(B + 1)])
      for k in ('FP+vol logistic (residual)', 'A HGB', 'A+S HGB', 'full (A+S+T HGB)')}
res['within_FPvol_bins_day_bootstrap'] = {f'{a} - {b}': [float((Dd[a] - Dd[b])[0])] + ci(Dd[a] - Dd[b]) for a, b in
                                          (('full (A+S+T HGB)', 'FP+vol logistic (residual)'), ('A HGB', 'FP+vol logistic (residual)'),
                                           ('A+S HGB', 'A HGB'), ('full (A+S+T HGB)', 'A+S HGB'))}
print(json.dumps(res, indent=0))
json.dump(res, open(f'{HERE}/results/v_decomp.json', 'w'), indent=1, default=float)
