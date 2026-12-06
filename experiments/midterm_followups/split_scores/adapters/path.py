"""feature_families/path/evaluate.py, the confirm fits only: y24 trees on A, the base path columns and one screened
composite. The experiment's run stopped after the 19th confirm fit (work/evaluate.log), before its final fits, and left no
eval_fits.csv or eval_scores.csv; the trial register lists these 19 with validation log loss only. None was ever scored on
the test quarter, so score_test is False and the test predictions are dropped before anything is written."""
import csv
import sys

import numpy as np
import pandas as pd

import core

sys.path.insert(0, core.HZ)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, transform  # noqa: E402

HERE = f'{core.EXP}/feature_families/path'
KEYS = ['account', 'episode', 'leg_id', 't_src']
N_BASE, N_RUN = 86, 19


def configs():
    with open(f'{HERE}/work/eval_interaction_screen.csv') as f:
        scr = [r for r in csv.DictReader(f) if r['op'] != 'base (reference)' and float(r['screen_gain']) > 0]
    out = []
    for r in scr[:N_RUN]:
        name = f"pathx_{r['op']}__{r['a'].removeprefix('path_')}__{r['b'].removeprefix('path_')}"
        out.append(dict(tag=f'y24__A+path+{name}__hgb', meta=dict(target='y24', features=f'A+path+{name}', model='hgb', embargo=False),
                        name=name, a=r['a'], b=r['b'], op=r['op'], score_test=False))
    return out


def norm(x):
    lo, hi = np.nanpercentile(x, [0.5, 99.5])
    xc = np.clip(x, lo, hi)
    q1, q2, q3 = np.nanpercentile(xc, [25, 50, 75])
    return dict(lo=lo, hi=hi, med=q2, iqr=max(q3 - q1, 1e-9), eps=0.1 * np.nanmean(np.abs(xc)) + 1e-9)


def comp(D, tr_idx, a, b, op):
    xa, xb = D[a].to_numpy(float), D[b].to_numpy(float)
    na, nb = norm(xa[tr_idx]), norm(xb[tr_idx])
    xa, xb = np.clip(xa, na['lo'], na['hi']), np.clip(xb, nb['lo'], nb['hi'])
    if op == 'mul':
        x = xa * xb
    elif op == 'div':
        x = xa / (np.abs(xb) + nb['eps'])
    else:
        x = (xa - na['med']) / na['iqr'] - (xb - nb['med']) / nb['iqr']
    x[~np.isfinite(x)] = np.nan
    return x


def load(smoke, c):
    rows = core.load_rows()
    P = pd.read_parquet(f'{HERE}/features.parquet')
    assert (P[KEYS].to_numpy() == rows[KEYS].to_numpy()).all()
    B = [x for x in P.columns if x.startswith('path_')]
    assert len(B) == N_BASE
    D = pd.concat([transform(rows)[A_COLS + S_COLS + T_COLS], P[B]], axis=1)
    tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
    if 'op' in c:
        D[c['name']] = comp(D, tr_idx, c['a'], c['b'], c['op'])
    if smoke:
        keep = core.smoke_filter(rows)
        rows, D = rows[keep].reset_index(drop=True), D[keep].reset_index(drop=True)
    return dict(rows=rows, D=D, B=B, st=core.Study(rows, draws=20 if smoke else 200))


def fit(env, c, smoke):
    y = env['rows'].y24.to_numpy(float)
    cols = A_COLS + env['B'] + ([c['name']] if 'op' in c else [])
    preds, info = core.fit_hgb(env['st'], env['D'], cols, y, CATEGORICAL, cap=150 if smoke else 600)
    del preds['test'], preds['test_fit80']
    return preds, info, {'y24': y}
