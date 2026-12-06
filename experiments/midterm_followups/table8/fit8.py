"""Table 8, tasks 1 and 2: the liquidation model retrained on 2021-2023 with full trader histories and shrunk history
rates, selected on the first half of 2024 by forward-chained blocks with overlapping outcomes purged.

Rows: $HZ_WORK/rows.parquet built from every episode since 2021 with HZ_SPLIT=2024-07-01, so period 'train' is every
episode that starts before the development half-year and 'test' is the development half-year itself (Jul-Dec 2024).
The fixed-position label comes from $FROZEN_ALL/frozen_labels.parquet (frozen_label/label.py on every row).

Selection (validation = the first half of 2024, never the development half-year):
  blocks  Jan-Feb, Mar-Apr, May-Jun 2024. For block [a, b) the model is fitted on every row whose episode ended by a
          and whose 24-hour outcome window closed by a (purge: no training outcome overlaps the block), and scored on the
          rows whose episode starts in [a, b). Each block's weighted log loss is weighted by its total row weight.
  trees   (max leaf nodes, min leaf size) in {(15, 100), (63, 100), (63, 1000)}, learning rate 0.05, L2 1.0, up to 800
          iterations; the configuration and the iteration count with the lowest pooled block loss are chosen.
  logistic C in {0.01, 0.1, 1, 10} (same design as the midterm: clipped, standardised, missing indicators, one-hot).
  history the shrinkage pseudo-count m in {0, 2, 5, 20} for the A+S+T inputs (shrink.py); m = 0 is the midterm's raw rates.
Final fit: the chosen settings refitted on every row whose episode ended, and whose outcome window closed, by 2024-07-01.
Every m is refitted so the selection can be shown; assemble8.py keeps the one chosen on the blocks.

Usage: OMP_NUM_THREADS=n python -B fit8.py <y24|y_frozen24|y_half> <hgb|logistic> [smoke]
  -> $T8_WORK/fit_<target>_<model><TAG>.pkl (models, selection table, development-half-year predictions)
"""
import os
import pickle
import sys
import time
import warnings

import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, f'{EXP}/liquidation_hazard')
sys.path.insert(0, HERE)
from hazard_model import ARITH_RAW, CATEGORICAL, SETS, STATE_RAW, TRAIT_RAW, fit_prep, lr_design, transform  # noqa: E402
import shrink  # noqa: E402

TARGET, MODEL = sys.argv[1], sys.argv[2]
SMOKE = 'smoke' in sys.argv[3:]
TAG = '_smoke' if SMOKE else ''
HZ_WORK, FROZEN_ALL, W = os.environ['HZ_WORK'], os.environ['FROZEN_ALL'], os.environ['T8_WORK']
DAY = 86_400_000
ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
SPLIT = ms('2024-07-01')
BLOCKS = [(ms('2024-01-01'), ms('2024-03-01')), (ms('2024-03-01'), ms('2024-05-01')), (ms('2024-05-01'), SPLIT)]
HGB_CONFIGS = [(15, 100), (63, 100), (63, 1000)]
C_GRID = (0.01, 0.1, 1.0, 10.0)
M_GRID = [0, 5] if SMOKE else shrink.M_GRID
MAX_IT = 60 if SMOKE else 800
if SMOKE:
    HGB_CONFIGS = HGB_CONFIGS[:2]
SPECS = [('A', 0), ('A+S', 0)] + [('A+S+T', m) for m in M_GRID]
os.makedirs(W, exist_ok=True)
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:6.0f}s]', *a, flush=True)


# ---------------------------------------------------------------- data
cols = sorted(set(ARITH_RAW + STATE_RAW + TRAIT_RAW + shrink.NEEDED +
                  ['period', 'start_ms', 'end_ms', 't_src', 'w', 'trader', 'decision_id', 'leg_id', 'y24', 'y_half']))
rows = pd.read_parquet(f'{HZ_WORK}/rows.parquet', columns=cols)
assert (rows.loc[rows.period == 'test', 'start_ms'] >= SPLIT).all() and (rows.loc[rows.period == 'train', 'start_ms'] < SPLIT).all(), \
    'rows.parquet must be built with HZ_SPLIT=2024-07-01'
fr = pd.read_parquet(f'{FROZEN_ALL}/frozen_labels.parquet', columns=['decision_id', 'leg_id', 'y_frozen24'])
n0 = len(rows)
rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
assert len(rows) == n0 and rows.y_frozen24.notna().all(), 'fixed-position label missing for some rows'
if SMOKE:
    rows = rows[rows.trader % 10 == 0].reset_index(drop=True)
y = rows[TARGET].to_numpy(float)
w = rows.w.to_numpy(float)
start, end, tsrc = rows.start_ms.to_numpy(), rows.end_ms.to_numpy(), rows.t_src.to_numpy()
train = (rows.period == 'train').to_numpy()
test = ~train


def purged(T):
    """Training rows whose episode ended, and whose 24-hour outcome window closed, by T."""
    return train & (end <= T) & (tsrc + DAY <= T)


fit_masks = [purged(a) for a, b in BLOCKS]
val_masks = [train & (start >= a) & (start < b) for a, b in BLOCKS]
final_mask = purged(SPLIT)
bw = np.array([w[v].sum() for v in val_masks])
log(f'{TARGET} {MODEL}{TAG}: rows {len(rows):,}; training rows by year',
    pd.Series(pd.to_datetime(start[train], unit='ms').year).value_counts().sort_index().to_dict(),
    '; block fit rows', [int(m.sum()) for m in fit_masks], 'block validation rows', [int(v.sum()) for v in val_masks],
    f'; final fit rows {final_mask.sum():,} (purged {(train & ~final_mask).sum():,}); development half-year rows {test.sum():,}')
log('target rate: train %.4f, development %.4f' % (np.average(y[final_mask], weights=w[final_mask]), np.average(y[test], weights=w[test])))

frames = {}


def frame(m):
    if m not in frames:
        frames[m] = transform(shrink.apply(rows[list(dict.fromkeys(ARITH_RAW + STATE_RAW + TRAIT_RAW + shrink.NEEDED))], m))
    return frames[m]


def wlogloss(yy, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(ww * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / ww.sum())


# ---------------------------------------------------------------- fitting
def hgb(cfg, it):
    leaves, leaf = cfg
    return dict(learning_rate=0.05, max_leaf_nodes=leaves, min_samples_leaf=leaf, l2_regularization=1.0, early_stopping=False,
                random_state=0, max_iter=it)


def select_hgb(cols, F):
    X = F[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    catf = cat if cat.any() else None
    table, curves = [], {}
    for cfg in HGB_CONFIGS:
        curve = np.zeros(MAX_IT)
        for j, (fm, vm) in enumerate(zip(fit_masks, val_masks)):
            m = HistGradientBoostingClassifier(categorical_features=catf, **hgb(cfg, MAX_IT)).fit(X[fm], y[fm], sample_weight=w[fm])
            losses = np.array([wlogloss(y[vm], p[:, 1], w[vm]) for p in m.staged_predict_proba(X[vm])])
            losses = np.concatenate([losses, np.full(MAX_IT - len(losses), losses[-1])])
            curve += bw[j] * losses
            table.append(dict(config=f'{cfg[0]} leaves, min leaf {cfg[1]}', block=j, best_iterations=int(np.argmin(losses)) + 1,
                              best_loss=float(losses.min()), loss_at_max=float(losses[-1])))
        curves[cfg] = curve / bw.sum()
        log(f'  {cfg}: pooled best {curves[cfg].min():.5f} at {int(np.argmin(curves[cfg])) + 1} iterations')
    cfg = min(curves, key=lambda c: curves[c].min())
    it = max(int(np.argmin(curves[cfg])) + 1, 10)
    final = HistGradientBoostingClassifier(categorical_features=catf, **hgb(cfg, it)).fit(X[final_mask], y[final_mask], sample_weight=w[final_mask])
    choice = dict(config=f'{cfg[0]} leaves, min leaf {cfg[1]}', iterations=it, pooled_val_loss=float(curves[cfg][it - 1]),
                  pooled_val_loss_by_config={f'{c[0]}/{c[1]}': float(v.min()) for c, v in curves.items()})
    return final, final.predict_proba(X[test])[:, 1], choice, table


def fit_lr_one(cols, F, fm, C):
    prep = fit_prep(F[fm], cols)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', ConvergenceWarning)
        m = LogisticRegression(C=C, max_iter=3000).fit(lr_design(F[fm], cols, prep), y[fm], sample_weight=w[fm])
    return m, prep


def select_lr(cols, F):
    table, pooled = [], {}
    for C in C_GRID:
        tot = 0.0
        for j, (fm, vm) in enumerate(zip(fit_masks, val_masks)):
            m, prep = fit_lr_one(cols, F, fm, C)
            ll = wlogloss(y[vm], m.predict_proba(lr_design(F[vm], cols, prep))[:, 1], w[vm])
            tot += bw[j] * ll
            table.append(dict(config=f'C={C}', block=j, best_loss=ll))
        pooled[C] = tot / bw.sum()
        log(f'  C={C}: pooled {pooled[C]:.5f}')
    C = min(pooled, key=pooled.get)
    m, prep = fit_lr_one(cols, F, final_mask, C)
    p = m.predict_proba(lr_design(F[test], cols, prep))[:, 1]
    return dict(model=m, prep=prep, cols=cols), p, dict(C=C, pooled_val_loss=float(pooled[C]),
                                                        pooled_val_loss_by_config={str(k): float(v) for k, v in pooled.items()}), table


models, choices, tables = {}, [], []
preds = rows.loc[test, ['decision_id', 'leg_id']].reset_index(drop=True)
if MODEL == 'logistic':
    F0 = frame(0)
    obj, p, ch, tab = select_lr(['logit_p_arith'], F0)
    models[(TARGET, 'arith_cal', 'logistic', 0)] = obj
    preds['arith_cal'] = p
    choices.append(dict(target=TARGET, model='logistic', inputs='arith_cal', m=0, **ch))
    tables += [dict(target=TARGET, model='logistic', inputs='arith_cal', m=0, **r) for r in tab]
for sname, m in SPECS:
    log(f'{TARGET} {MODEL} {sname} m={m}')
    F = frame(m)
    cols_ = SETS[sname]
    obj, p, ch, tab = (select_hgb if MODEL == 'hgb' else select_lr)(cols_, F)
    models[(TARGET, sname, MODEL, m)] = obj
    preds[f'{sname}|m{m}'] = p
    choices.append(dict(target=TARGET, model=MODEL, inputs=sname, m=m, **ch))
    tables += [dict(target=TARGET, model=MODEL, inputs=sname, m=m, **r) for r in tab]
    log(f'  chosen {ch}; development-half-year log loss {wlogloss(y[test], p, w[test]):.5f} (not used for selection)')
pickle.dump(dict(models=models, choices=choices, block_table=tables, preds=preds, blocks=BLOCKS, split=SPLIT,
                 final_rows=int(final_mask.sum()), final_weight=float(w[final_mask].sum()), test_rows=int(test.sum()),
                 smoke=SMOKE), open(f'{W}/fit_{TARGET}_{MODEL}{TAG}.pkl', 'wb'))
log('done')
