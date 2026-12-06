"""Part (3): bootstrap intervals for the model-table differences (y24, test rows of liquidation_hazard/work/preds_test.parquet):
  trees A+S+T minus logistic A           (p_y24_A+S+T_hgb vs p_y24_A_logistic)
  logistic A minus recalibrated first passage (p_y24_A_logistic vs p_y24_arith_cal_logistic)
and, for reference, trees A+S+T minus the recalibrated first passage and logistic A+S+T minus logistic A.

Metrics as in liquidation_hazard (fit_models.py / verify/check_fair_baseline.py): weighted AUROC with ties counted one
half, weights w (trader cap of 10 decisions per period, split across legs); Brier = weighted mean of (p - y)^2; Brier
skill of model a over b = 1 - Brier(a) / Brier(b); dAUROC = AUROC(a) - AUROC(b). Paired: both models on the same draw.

Clusters: calendar day of the decision minute t_dec (UTC; 92 days 2024-10-01 .. 2024-12-31), the decision's trader
(9,176), trader x decision-day cells. Schemes, 2,000 draws each: day (iid days, seed 201), mbb3 / mbb5 (moving blocks of
3 / 5 consecutive days, Kunsch, seeds 202 / 203), trader (seed 204, the builder's scheme), twoway (product of trader and
day multiplicities, seeds 205 / 206), cell (seed 207, for the CGM combination V_trader + V_day - V_cell), row (iid
decision rows, seed 208, naive reference). Percentile intervals; MDE80 = 2.8016 x bootstrap SD.

python -B model_table.py [draws] -> work/model_table.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from scipy import stats as sst

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
DAY = 86_400_000
DRAWS = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
CHUNK = 200
Z80 = float(sst.norm.ppf(0.975) + sst.norm.ppf(0.80))

pt = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
y = pt.y24.to_numpy(float)
w = pt.w.to_numpy(float)
assert pt.t_dec.max() < pd.Timestamp('2025-01-01', tz='UTC').value // 10**6     # nothing from the sealed period
MODELS = {'hgb_AST': 'p_y24_A+S+T_hgb', 'lr_A': 'p_y24_A_logistic', 'cal_fp': 'p_y24_arith_cal_logistic',
          'lr_AST': 'p_y24_A+S+T_logistic', 'raw_fp': 'p_y24_arith_raw_formula'}
PRED = {k: pt[c].to_numpy(float) for k, c in MODELS.items()}
COMP = [('hgb_AST', 'lr_A'), ('lr_A', 'cal_fp'), ('hgb_AST', 'cal_fp'), ('lr_AST', 'lr_A')]
tcode = np.unique(pt.account.to_numpy(), return_inverse=True)[1]
day_abs = pt.t_dec.to_numpy() // DAY
dcode = (day_abs - day_abs.min()).astype(int)
NT, ND, n = int(tcode.max() + 1), int(dcode.max() + 1), len(y)
ccode = np.unique(tcode.astype(np.int64) * 1000 + dcode, return_inverse=True)[1]
NC = int(ccode.max() + 1)


def counts_iid(rng, k, B):
    return np.stack([np.bincount(rng.integers(0, k, k), minlength=k) for _ in range(B)]).astype(float)


def counts_mbb(rng, k, b, B):
    nb, out = int(np.ceil(k / b)), np.empty((B, k))
    for r in range(B):
        s = rng.integers(0, k - b + 1, nb)
        out[r] = np.bincount((s[:, None] + np.arange(b)[None, :]).ravel()[:k], minlength=k)
    return out


def cluster_counts(scheme):
    """Returns a function chunk_index -> (B_chunk x n) multiplicities, generated deterministically up front per cluster."""
    if scheme == 'day':
        C = counts_iid(np.random.default_rng(201), ND, DRAWS); return lambda s: C[s][:, dcode]
    if scheme == 'mbb3':
        C = counts_mbb(np.random.default_rng(202), ND, 3, DRAWS); return lambda s: C[s][:, dcode]
    if scheme == 'mbb5':
        C = counts_mbb(np.random.default_rng(203), ND, 5, DRAWS); return lambda s: C[s][:, dcode]
    if scheme == 'trader':
        C = counts_iid(np.random.default_rng(204), NT, DRAWS); return lambda s: C[s][:, tcode]
    if scheme == 'twoway':
        A, Bd = counts_iid(np.random.default_rng(205), NT, DRAWS), counts_iid(np.random.default_rng(206), ND, DRAWS)
        return lambda s: A[s][:, tcode] * Bd[s][:, dcode]
    if scheme == 'cell':
        C = counts_iid(np.random.default_rng(207), NC, DRAWS); return lambda s: C[s][:, ccode]
    if scheme == 'row':
        rng = np.random.default_rng(208)
        C = np.stack([np.bincount(rng.integers(0, n, n), minlength=n) for _ in range(DRAWS)]).astype(np.float32)
        return lambda s: C[s].astype(float)
    raise ValueError(scheme)


SORT = {}
for k, p in PRED.items():
    o = np.argsort(p, kind='mergesort')
    _, st = np.unique(p[o], return_index=True)
    SORT[k] = (o, st)


def wauc_rows(k, W):
    """Weighted AUROC (ties one half) of model k for every row of weights W (rows x n)."""
    o, st = SORT[k]
    Ws, ys = W[:, o], y[o]
    pos = np.add.reduceat(Ws * ys, st, axis=1)
    neg = np.add.reduceat(Ws * (1 - ys), st, axis=1)
    below = np.cumsum(neg, axis=1) - neg
    return (pos * (below + 0.5 * neg)).sum(1) / (pos.sum(1) * neg.sum(1))


def brier_rows(k, W):
    return (W @ (PRED[k] - y) ** 2) / W.sum(1)


def run(scheme):
    get = cluster_counts(scheme)
    A = {k: [] for k in PRED}
    Bs = {k: [] for k in PRED}
    for i in range(0, DRAWS, CHUNK):
        W = get(slice(i, min(i + CHUNK, DRAWS))) * w[None, :]
        for k in PRED:
            A[k].append(wauc_rows(k, W))
            Bs[k].append(brier_rows(k, W))
    return {k: np.concatenate(v) for k, v in A.items()}, {k: np.concatenate(v) for k, v in Bs.items()}


def summ(point, b):
    sd = float(np.std(b, ddof=1))
    return dict(point=float(point), ci=[float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))], sd=sd, mde80=Z80 * sd,
                p_two_sided_normal=float(2 * sst.norm.sf(abs(point) / sd)))


if __name__ == '__main__':
    t0 = time.time()
    W0 = w[None, :]
    AUC0 = {k: float(wauc_rows(k, W0)[0]) for k in PRED}
    BR0 = {k: float(brier_rows(k, W0)[0]) for k in PRED}
    res = dict(rows=int(n), traders=NT, days=ND, cells=NC, draws=DRAWS, weighted_prevalence=float(np.average(y, weights=w)),
               auroc=AUC0, brier=BR0, schemes={}, models=MODELS)
    for scheme in ('day', 'mbb3', 'mbb5', 'trader', 'twoway', 'cell', 'row'):
        A, Bs = run(scheme)
        out = {}
        for a, b in COMP:
            out[f'{a}-{b}|dAUROC'] = summ(AUC0[a] - AUC0[b], A[a] - A[b])
            out[f'{a}-{b}|brier_skill'] = summ(1 - BR0[a] / BR0[b], 1 - Bs[a] / Bs[b])
        for k in PRED:
            out[f'{k}|AUROC'] = summ(AUC0[k], A[k])
            out[f'{k}|brier'] = summ(BR0[k], Bs[k])
        res['schemes'][scheme] = out
        print(scheme, f'{time.time() - t0:.0f}s', ' | '.join(f"{c}: {out[c]['point']:+.4f} [{out[c]['ci'][0]:+.4f}, {out[c]['ci'][1]:+.4f}]"
                                                            for c in ('hgb_AST-lr_A|dAUROC', 'hgb_AST-lr_A|brier_skill', 'lr_A-cal_fp|dAUROC', 'lr_A-cal_fp|brier_skill')), flush=True)
    cg = {}
    for key in res['schemes']['trader']:
        vt, vd, vc = (res['schemes'][s][key]['sd'] ** 2 for s in ('trader', 'day', 'cell'))
        v = vt + vd - vc
        fixed = not (v > 0)
        sd = float(np.sqrt(max(vt, vd) if fixed else v))
        p = res['schemes']['trader'][key]['point']
        cg[key] = dict(point=p, ci=[p - 1.959964 * sd, p + 1.959964 * sd], sd=sd, mde80=Z80 * sd,
                       p_two_sided_normal=float(2 * sst.norm.sf(abs(p) / sd)), nonpositive_fixed=bool(fixed))
    res['schemes']['twoway_cgm'] = cg
    json.dump(res, open(f'{HERE}/work/model_table.json', 'w'), indent=1)
    print('AUROC', {k: round(v, 4) for k, v in AUC0.items()}, 'Brier', {k: round(v, 5) for k, v in BR0.items()})
    print('total', f'{time.time() - t0:.0f}s')
