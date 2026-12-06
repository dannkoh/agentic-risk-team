"""Verifier: how much of the in-band "information the formula lacks" is the formula's own volatility input?

Inside the formula's in-band bins the bare distance to the liquidation price (no volatility) ranks 24 h liquidations at
0.680 and the 60-minute EWMA volatility at 0.322 (lower volatility = riskier), against 0.699 for the full model (v_core
V6). This script fits, on the TRAINING rows only (Jul-Sep, hazard weights, nothing from the test quarter), first-passage
scores that let the formula's two inputs enter separately, and asks how much of the full model's in-band gain survives
against them:
  FP+vol logistic : logit P(y24) = a + b logit p_arith + c log sigma_day           (3 parameters)
  FP+vol HGB      : HGB on (logit p_arith, log sigma_day)                          (same hazard settings: 20% validation
                    traders seed 5, iterations chosen there, refit on all training rows)
Evaluation (test, y24, trader-cap weights, own 200-draw trader bootstrap seed 2026, paired): in-band AUROC; within-bin
AUROC inside the formula's 10 in-band bins; within-bin AUROC inside 10 in-band bins of the FP+vol score itself (the fair
isolation against the stronger baseline) and the reverse; in-band encompassing coefficient and out-of-fold log-loss gain
(5-fold by trader, 5 repeats) of the full model over each baseline.
Writes verify/results/v_baseline.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from iso_common import Fitter, transform  # noqa: E402  (hazard fitting procedure, verified bit-identical by the builder)

SRCW = REPO_ROOT + '/experiments/liquidation_hazard/work'
OUT = f'{HERE}/results'
rows = pd.read_parquet(f'{SRCW}/rows.parquet')
F = transform(rows)
tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
te_idx = np.flatnonzero((rows.period == 'test').to_numpy())
te = rows.iloc[te_idx].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
assert (pt.decision_id.to_numpy() == te.decision_id.to_numpy()).all()
Y = rows.y24.to_numpy(float)
y, w = te.y24.to_numpy(float), te.w.to_numpy(float)
pa = te.p_arith.to_numpy(float)
band = (pa >= 0.01) & (pa <= 0.30)
fp = -te.dist_sigma.to_numpy(float)
cal = pt['p_y24_arith_cal_logistic'].to_numpy()
full = pt['p_y24_A+S+T_hgb'].to_numpy()
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
base = {}
info = {}
p, _, inf = fitter.lr(F, ['logit_p_arith', 'log_sigma_day'], Y, te_idx)
base['FP+vol logistic'] = p
info['FP+vol logistic'] = inf
p, _, inf = fitter.hgb(F, ['logit_p_arith', 'log_sigma_day'], Y, te_idx)
base['FP+vol HGB'] = p
info['FP+vol HGB'] = inf
p, _, inf = fitter.lr(F, ['logit_p_arith'], Y, te_idx)
assert np.allclose(p, cal), 'calibrated formula not reproduced'
print(info, flush=True)

trader = te.trader.to_numpy()
ut, tc = np.unique(trader, return_inverse=True)
rng = np.random.default_rng(2026)
B = 200
Wt = np.vstack([w] + [np.bincount(rng.integers(0, len(ut), len(ut)), minlength=len(ut))[tc] * w for _ in range(B)])


def auc(s, yy, ww):
    k = ww > 0
    return roc_auc_score(yy[k], s[k], sample_weight=ww[k])


def pooled(s, yy, ww, strata):
    num = den = 0.0
    for b in np.unique(strata):
        m = strata == b
        P, N = (ww[m] * yy[m]).sum(), (ww[m] * (1 - yy[m])).sum()
        if P > 0 and N > 0:
            num += auc(s[m], yy[m], ww[m]) * P * N
            den += P * N
    return num / den


def eqw_bins(x, ww, k):
    o = np.argsort(x, kind='mergesort')
    c = np.cumsum(ww[o]) - ww[o]
    b = np.empty(len(x), int)
    b[o] = np.minimum(np.floor(c / ww.sum() * k).astype(int), k - 1)
    return b


def ci(v):
    v = np.asarray(v)[1:]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]


def stat(fn):
    a = np.array([fn(Wt[d]) for d in range(B + 1)])
    return a


yb, wb = y[band], w[band]
bins_f = eqw_bins(fp[band], wb, 10)
S = {'formula (-dist/sigma)': fp, 'calibrated formula': cal, **base, 'A logistic': pt['p_y24_A_logistic'].to_numpy(),
     'A HGB': pt['p_y24_A_hgb'].to_numpy(), 'A+S HGB': pt['p_y24_A+S_hgb'].to_numpy(), 'full (A+S+T HGB)': full}
res = dict(fits=info)
draws = {}
for k, s in S.items():
    draws[('band', k)] = stat(lambda W_: auc(s[band], yb, W_[band]))
    draws[('within_formula_bins', k)] = stat(lambda W_: pooled(s[band], yb, W_[band], bins_f))
    draws[('all', k)] = stat(lambda W_: auc(s, y, W_))
    print(k, round(draws[('band', k)][0], 4), round(draws[('within_formula_bins', k)][0], 4), flush=True)
tab = {}
for k in S:
    tab[k] = {q: [float(draws[(q, k)][0])] + ci(draws[(q, k)]) for q in ('all', 'band', 'within_formula_bins')}
    for q in ('band', 'within_formula_bins'):
        for ref in ('formula (-dist/sigma)', 'FP+vol logistic', 'FP+vol HGB'):
            d = draws[(q, 'full (A+S+T HGB)')] - draws[(q, ref)] if k == 'full (A+S+T HGB)' else None
            if d is not None:
                tab[k][f'{q}: full minus {ref}'] = [float(d[0])] + ci(d)
res['auroc'] = tab
# Brier on all rows and in band, as shipped, vs the calibrated formula
for k in base:
    sk_all = stat(lambda W_: 1 - (W_ @ (base[k] - y) ** 2) / (W_ @ (cal - y) ** 2))
    sk_b = stat(lambda W_: 1 - (W_[band] @ (base[k][band] - yb) ** 2) / (W_[band] @ (cal[band] - yb) ** 2))
    full_vs = stat(lambda W_: 1 - (W_ @ (full - y) ** 2) / (W_ @ (base[k] - y) ** 2))
    res[f'brier_skill {k} vs calibrated formula'] = dict(all=[float(sk_all[0])] + ci(sk_all), band=[float(sk_b[0])] + ci(sk_b),
                                                         full_vs_this_all=[float(full_vs[0])] + ci(full_vs))

# fair isolation against the stronger baseline: stratify on the baseline's own in-band score, and the reverse
for k in base:
    jit = np.random.default_rng(9).random(band.sum()) * 1e-13
    bb = eqw_bins(base[k][band] + jit, wb, 10)
    bm = eqw_bins(full[band] + jit, wb, 10)
    a_full = stat(lambda W_: pooled(full[band], yb, W_[band], bb))
    a_base = stat(lambda W_: pooled(base[k][band], yb, W_[band], bb))
    r_base = stat(lambda W_: pooled(base[k][band], yb, W_[band], bm))
    r_full = stat(lambda W_: pooled(full[band], yb, W_[band], bm))
    res[f'within bins of {k}'] = dict(full=[float(a_full[0])] + ci(a_full), baseline_residual=[float(a_base[0])] + ci(a_base),
                                      full_minus_baseline=[float(a_full[0] - a_base[0])] + ci(a_full - a_base),
                                      reverse_baseline_in_full_bins=[float(r_base[0])] + ci(r_base),
                                      reverse_full_residual=[float(r_full[0])] + ci(r_full),
                                      reverse_baseline_minus_full=[float(r_base[0] - r_full[0])] + ci(r_base - r_full))
    print(k, res[f'within bins of {k}'], flush=True)

# encompassing in band over each baseline
lg = lambda p: logit(np.clip(p, 1e-6, 1 - 1e-6))
trb = trader[band]
ub = np.unique(trb)


def oof(X, reps=5, folds=5):
    ll = np.zeros(len(yb))
    for r_ in range(reps):
        f = np.random.default_rng(700 + r_).integers(0, folds, len(ub))[np.searchsorted(ub, trb)]
        p = np.empty(len(yb))
        for k_ in range(folds):
            fit, sc = f != k_, f == k_
            m = LogisticRegression(C=1e10, max_iter=5000, tol=1e-10).fit(X[fit], yb[fit], sample_weight=wb[fit])
            p[sc] = m.predict_proba(X[sc])[:, 1]
        p = np.clip(p, 1e-6, 1 - 1e-6)
        ll += -(yb * np.log(p) + (1 - yb) * np.log(1 - p)) / reps
    return ll


for k in ['calibrated formula'] + list(base):
    X = np.column_stack([lg(S[k][band]), lg(full[band])])
    coef = []
    for d in range(101):
        ww = Wt[d][band]
        kk = ww > 0
        coef.append(float(LogisticRegression(C=1e10, max_iter=5000, tol=1e-10).fit(X[kk], yb[kk], sample_weight=ww[kk]).coef_[0][1]))
    l0, l1 = oof(X[:, :1]), oof(X)
    Wb_ = Wt[:, band]
    g = (Wb_ @ (l0 - l1)) / Wb_.sum(1)
    rel = g / ((Wb_ @ l0) / Wb_.sum(1))
    res[f'encompassing over {k}'] = dict(coef_full=[coef[0]] + ci(coef), oof_ll_gain=[float(g[0])] + ci(g),
                                         oof_ll_gain_rel=[float(rel[0])] + ci(rel))
    print(k, res[f'encompassing over {k}'], flush=True)
json.dump(res, open(f'{OUT}/v_baseline.json', 'w'), indent=1, default=float)
print(json.dumps(res['auroc'], indent=0))
