"""Verifier: recompute every headline number of model_capacity from the per-row predictions, with code written
independently of score.py / extra.py (sklearn roc_auc_score for AUROC, sklearn LogisticRegression without a penalty for
the calibration slope). Conventions as analyze.py / fit_models.py: weights w; 200 draws resampling whole traders
(seed 0) and 200 resampling calendar days of the episode start (seed 1) on the test rows, the wider 95% interval
reported; validation rows use seeds 2 / 3 (the builder's choice; validation is not in analyze.py).
Usage: python -B v_score.py [cap3000]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
MC = os.path.dirname(HERE)
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
TAG = '_cap3000' if 'cap3000' in sys.argv[1:] else ''
NB = 200
DAY = 86_400_000
MODELS = ['arith_cal', 'logistic', 'hgb_leaf100', 'hgb_leaf500', 'hgb_leaf5690', 'const']
TREES = ['hgb_leaf100', 'hgb_leaf500', 'hgb_leaf5690']

te = pd.read_parquet(f'{MC}/work/preds_test{TAG}.parquet')
va = pd.read_parquet(f'{MC}/work/preds_val{TAG}.parquet')
raw = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['decision_id', 'period', 'w', 'y24', 'trader', 'start_ms', 'p_arith'])
# coverage and alignment checks against the raw rows
rt = raw[raw.period == 'test'].reset_index(drop=True)
assert len(te) == len(rt) and (te.decision_id.to_numpy() == rt.decision_id.to_numpy()).all()
assert np.array_equal(te.w.to_numpy(), rt.w.to_numpy()) and np.array_equal(te.y24.to_numpy(), rt.y24.to_numpy())
assert te.start_ms.max() < pd.Timestamp('2025-01-01').value // 10**6
tr_raw = raw[raw.period == 'train']
prev_tr = float(np.average(tr_raw.y24, weights=tr_raw.w))
te['p_const'] = prev_tr
va['p_const'] = prev_tr


def boot_counts(units, seed):
    _, code = np.unique(units, return_inverse=True)
    n = code.max() + 1
    g = np.random.default_rng(seed)
    return np.stack([np.bincount(g.integers(0, n, n), minlength=n)[code] for _ in range(NB)]).astype(float)


def weight_rows(d, s_t, s_d):
    w = d.w.to_numpy(float)
    Ct = boot_counts(d.trader.to_numpy(), s_t)
    Cd = boot_counts(d.start_ms.to_numpy() // DAY, s_d)
    return np.vstack([w[None], Ct * w, Cd * w])        # row 0 point, 1..200 trader, 201..400 day


WT = weight_rows(te, 0, 1)
WV = weight_rows(va, 2, 3)


def one(p, y, wts):
    pc = np.clip(p, 1e-6, 1 - 1e-6)
    out = np.empty((len(wts), 3))
    for i, ww in enumerate(wts):
        out[i, 0] = roc_auc_score(y, pc, sample_weight=ww) if np.ptp(pc) > 0 else np.nan
        out[i, 1] = np.sum(ww * -(y * np.log(pc) + (1 - y) * np.log(1 - pc))) / ww.sum()
        out[i, 2] = np.sum(ww * (pc - y) ** 2) / ww.sum()
    return out


def slope(p, y, wts):
    pc = np.clip(p, 1e-6, 1 - 1e-6)
    z = np.log(pc / (1 - pc))[:, None]
    s = np.empty(len(wts))
    for i, ww in enumerate(wts):
        m = LogisticRegression(penalty=None, max_iter=2000, tol=1e-10).fit(z, y, sample_weight=ww)
        s[i] = m.coef_[0, 0]
    return s


y_te, y_va = te.y24.to_numpy(float), va.y24.to_numpy(float)
band = ((te.p_arith >= 0.01) & (te.p_arith <= 0.30)).to_numpy()
jobs = []
for k in MODELS:
    jobs.append(('test', 'all', k, te[f'p_{k}'].to_numpy(), y_te, WT))
    jobs.append(('val', 'all', k, va[f'p_{k}'].to_numpy(), y_va, WV))
    if k != 'const':
        jobs.append(('test', 'band', k, te[f'p_{k}'].to_numpy()[band], y_te[band], WT[:, band]))
res = Parallel(n_jobs=10)(delayed(one)(j[3], j[4], j[5]) for j in jobs)
S = {(j[0], j[1], j[2]): r for j, r in zip(jobs, res)}
cal_jobs = [(sp, k) for sp in ('test', 'val') for k in MODELS if k != 'const']
cres = Parallel(n_jobs=10)(delayed(slope)((te if sp == 'test' else va)[f'p_{k}'].to_numpy(), y_te if sp == 'test' else y_va,
                                          WT if sp == 'test' else WV) for sp, k in cal_jobs)
CAL = dict(zip(cal_jobs, cres))


def summ(v):
    t = np.percentile(v[1:NB + 1], [2.5, 97.5])
    d = np.percentile(v[NB + 1:], [2.5, 97.5])
    wide, which = (d, 'day') if d[1] - d[0] > t[1] - t[0] else (t, 'trader')
    return dict(point=float(v[0]), lo=float(wide[0]), hi=float(wide[1]), wider=which,
                trader=[float(t[0]), float(t[1])], day=[float(d[0]), float(d[1])])


out = dict(tag=TAG or 'cap600', prev_train=prev_tr, test_rows=len(te), val_rows=len(va),
           prev_test=float(np.average(y_te, weights=te.w)), prev_val=float(np.average(y_va, weights=va.w)))
M = ['auroc', 'logloss', 'brier']
for sp in ('test', 'val'):
    for k in MODELS:
        for j, m in enumerate(M):
            out[f'{sp}|{k}|{m}'] = summ(S[(sp, 'all', k)][:, j])
        if k not in ('arith_cal', 'const'):
            out[f'{sp}|{k}|brier_skill_vs_arith_cal'] = summ(1 - S[(sp, 'all', k)][:, 2] / S[(sp, 'all', 'arith_cal')][:, 2])
        if k != 'const':
            out[f'{sp}|{k}|cal_slope'] = summ(CAL[(sp, k)])
for h in TREES:
    for sp in ('test', 'val'):
        for j, m in enumerate(M):
            out[f'{sp}|{h}-logistic|d_{m}'] = summ(S[(sp, 'all', h)][:, j] - S[(sp, 'all', 'logistic')][:, j])
    out[f'test_band|{h}-logistic|d_auroc'] = summ(S[('test', 'band', h)][:, 0] - S[('test', 'band', 'logistic')][:, 0])
for k in MODELS:
    out[f'gap|{k}|logloss'] = summ(S[('test', 'all', k)][:, 1] - S[('val', 'all', k)][:, 1])
for h in TREES:
    dd = (S[('test', 'all', h)][:, 1] - S[('test', 'all', 'logistic')][:, 1]) - (S[('val', 'all', h)][:, 1] - S[('val', 'all', 'logistic')][:, 1])
    out[f'gap|{h}-logistic|logloss'] = summ(dd)
dd = (S[('test', 'all', 'hgb_leaf5690')][:, 1] - S[('test', 'all', 'hgb_leaf100')][:, 1]) - \
     (S[('val', 'all', 'hgb_leaf5690')][:, 1] - S[('val', 'all', 'hgb_leaf100')][:, 1])
out['gap|hgb_leaf5690-hgb_leaf100|logloss'] = summ(dd)
json.dump(out, open(f'{HERE}/v_score{TAG}.json', 'w'), indent=1)
for k, v in out.items():
    if isinstance(v, dict):
        print(f"{k:45s} {v['point']:+.4f} [{v['lo']:+.4f}, {v['hi']:+.4f}] {v['wider']}")
    else:
        print(k, v)
