"""Independent verifier for part (3): day-block (and trader) intervals of the model-table differences, own code and seeds.
Point AUROC checked against sklearn.metrics.roc_auc_score(sample_weight=w); bootstrap AUROC via a rank formula
(weighted Mann-Whitney with ties one half, computed from per-score-group bincounts).
python -B verify/v_model.py -> verify/v_model.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import os

import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
B = 2000
Z80 = norm.ppf(0.975) + norm.ppf(0.8)
d = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
assert d.t_dec.max() < pd.Timestamp('2025-01-01', tz='UTC').value // 10**6
y = d.y24.to_numpy(float)
w = d.w.to_numpy(float)
M = {'hgb': 'p_y24_A+S+T_hgb', 'lrA': 'p_y24_A_logistic', 'fp': 'p_y24_arith_cal_logistic'}
P = {k: d[c].to_numpy(float) for k, c in M.items()}
day = (d.t_dec.to_numpy() // 86_400_000)
day = (day - day.min()).astype(int)
ND = day.max() + 1
tr = pd.factorize(d.account)[0]
NT = tr.max() + 1
G = {k: np.unique(p, return_inverse=True)[1] for k, p in P.items()}


def auc(k, v):
    g = G[k]
    K = g.max() + 1
    pos = np.bincount(g, v * y, minlength=K)
    neg = np.bincount(g, v * (1 - y), minlength=K)
    below = np.cumsum(neg) - neg
    return (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())


def brier(k, v):
    return (v * (P[k] - y) ** 2).sum() / v.sum()


pt = {k: dict(auc=auc(k, w), auc_sklearn=roc_auc_score(y, P[k], sample_weight=w), brier=brier(k, w)) for k in P}


def iid(rng, k):
    return np.stack([np.bincount(rng.integers(0, k, k), minlength=k) for _ in range(B)]).astype(float)


def mbb(rng, k, b):
    nb = -(-k // b)
    out = np.zeros((B, k))
    for r in range(B):
        st = rng.integers(0, k - b + 1, nb)
        out[r] = np.bincount((st[:, None] + np.arange(b)).ravel()[:k], minlength=k)
    return out


SCH = {'day': lambda: iid(np.random.default_rng(7101), ND)[:, day], 'mbb3': lambda: mbb(np.random.default_rng(7102), ND, 3)[:, day],
       'mbb5': lambda: mbb(np.random.default_rng(7103), ND, 5)[:, day]}
res = dict(rows=int(len(d)), days=int(ND), traders=int(NT), points=pt, schemes={})
for s, mk in SCH.items():
    C = mk()
    A = {k: np.empty(B) for k in P}
    Br = {k: np.empty(B) for k in P}
    for r in range(B):
        v = C[r] * w
        for k in P:
            A[k][r] = auc(k, v)
            Br[k][r] = brier(k, v)
    out = {}
    for a, b in (('hgb', 'lrA'), ('lrA', 'fp'), ('hgb', 'fp')):
        da, db = A[a] - A[b], 1 - Br[a] / Br[b]
        out[f'{a}-{b}'] = dict(dAUROC=pt[a]['auc'] - pt[b]['auc'], dAUROC_ci=list(np.percentile(da, [2.5, 97.5])),
                               dAUROC_mde80=float(Z80 * da.std(ddof=1)), brier_skill=1 - pt[a]['brier'] / pt[b]['brier'],
                               bs_ci=list(np.percentile(db, [2.5, 97.5])), bs_mde80=float(Z80 * db.std(ddof=1)))
    res['schemes'][s] = out
    print(s, {k: {kk: (np.round(vv, 4).tolist() if not isinstance(vv, float) else round(vv, 4)) for kk, vv in v.items()} for k, v in out.items()}, flush=True)
# trader scheme (cheap via 2000 draws of trader counts)
C = iid(np.random.default_rng(7104), NT)
A = {k: np.empty(B) for k in P}
Br = {k: np.empty(B) for k in P}
for r in range(B):
    v = C[r][tr] * w
    for k in P:
        A[k][r] = auc(k, v)
        Br[k][r] = brier(k, v)
out = {}
for a, b in (('hgb', 'lrA'), ('lrA', 'fp')):
    out[f'{a}-{b}'] = dict(dAUROC_ci=list(np.percentile(A[a] - A[b], [2.5, 97.5])), bs_ci=list(np.percentile(1 - Br[a] / Br[b], [2.5, 97.5])))
res['schemes']['trader'] = out
print('trader', out)
print({k: {kk: round(vv, 5) for kk, vv in v.items()} for k, v in pt.items()})
json.dump(res, open(f'{HERE}/v_model.json', 'w'), indent=1, default=float)
