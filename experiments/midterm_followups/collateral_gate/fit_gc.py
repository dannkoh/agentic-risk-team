"""GC: HistGradientBoosting on A+S+T for y24, refitted on the training rows with weights w x coll (collateral in the
position after the order, USD), rescaled so the training weights sum to the same total as w. Everything else is
liquidation_hazard/fit_models.py's procedure verbatim: rows.parquet, period == 'train' (episodes starting
2024-07-01 .. 2024-09-30; NOT embargoed, as the builder's models.pkl), 20% of training traders held out with
np.random.default_rng(5) for choosing the number of iterations (staged weighted log loss on the held-out traders,
weighted by the same collateral weights; it = max(argmin + 1, 10)), then refit on all training rows; same HGB
parameters (learning_rate 0.05, max_leaf_nodes 15, min_samples_leaf 100, l2 1.0, native categoricals order_kind / hour /
weekday, no internal early stopping, random_state 0, max_iter 600).

Check: the same code with plain w must reproduce the builder's ('y24', 'A+S+T', 'hgb') (iterations, val log loss,
test predictions) - written to work/fit_gc_check.json.

Thresholds for GC: weighted quantile (weights w, not the collateral weights: the cut share is a share of decisions,
as for G1) of the GC score on liquidation_hazard/work/rows_train.parquet at 1 - q, q in CUT_LEVELS.

OMP_NUM_THREADS=3 python -B fit_gc.py -> work/gc_model.pkl, work/thresholds_gc.json, work/fit_gc_check.json
"""
import json
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cg_lib as cg                                                                         # noqa: E402
from hazard_model import ARITH_RAW, CATEGORICAL, SETS, STATE_RAW, TRAIT_RAW, transform     # noqa: E402

HAZ = cg.pl.HAZ_DIR
t0 = time.time()
rows = pd.read_parquet(f'{HAZ}/work/rows.parquet')
F = transform(rows)
train = (rows.period == 'train').to_numpy()
test = (rows.period == 'test').to_numpy()
tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
w_all = rows.w.to_numpy()
w_tr = w_all[tr_idx]
trader = rows.trader.to_numpy()
rng = np.random.default_rng(5)
tr_traders = np.unique(trader[tr_idx])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in trader[tr_idx]])
y = rows.y24.to_numpy(float)
coll_tr = rows.coll.to_numpy(float)[tr_idx]
assert np.isfinite(coll_tr).all() and (coll_tr > 0).all(), 'coll must be positive on training rows'
wc_tr = w_tr * coll_tr
wc_tr = wc_tr * (w_tr.sum() / wc_tr.sum())
print(f'train rows {len(tr_idx):,} ({len(tr_traders):,} traders, {len(val_traders):,} held out), test rows {len(te_idx):,}', flush=True)


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


def fit_hgb(cols, y, wt):
    """fit_models.fit_hgb with the training weight vector passed in (wt aligned with tr_idx)."""
    X = F[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                  categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
    a, b = tr_idx[~is_val], tr_idx[is_val]
    m = HistGradientBoostingClassifier(max_iter=600, **params).fit(X[a], y[a], sample_weight=wt[~is_val])
    losses = [wlogloss(y[b], p[:, 1], wt[is_val]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=wt)
    return m.predict_proba(X[te_idx])[:, 1], m, dict(iterations=it, val_logloss=float(min(losses)))


def kish(w):
    return float(w.sum() ** 2 / (w ** 2).sum())


cols = SETS['A+S+T']
p_gc, m_gc, info_gc = fit_hgb(cols, y, wc_tr)
print('GC fitted', info_gc, f'{time.time() - t0:.0f}s', flush=True)
wstats = dict(column='coll (post-order collateral in the position, USD)', rescale=float(w_tr.sum() / (w_tr * coll_tr).sum()),
              sum_w=float(w_tr.sum()), sum_wc=float(wc_tr.sum()), kish_ess_w=kish(w_tr), kish_ess_wc=kish(wc_tr),
              top1pct_rows_share_of_wc=float(np.sort(wc_tr)[::-1][:len(wc_tr) // 100].sum() / wc_tr.sum()),
              top10pct_rows_share_of_wc=float(np.sort(wc_tr)[::-1][:len(wc_tr) // 10].sum() / wc_tr.sum()),
              y24_rate_w=float(np.average(y[tr_idx], weights=w_tr)), y24_rate_wc=float(np.average(y[tr_idx], weights=wc_tr)),
              val_rows=int(is_val.sum()), val_kish_ess_wc=kish(wc_tr[is_val]))
pickle.dump(dict(model=m_gc, cols=cols, fit=info_gc, weights=wstats), open(cg.GC_PATH, 'wb'))

# ---------- thresholds (training rows only) ----------
rt = pd.read_parquet(f'{HAZ}/work/rows_train.parquet')
assert len(rt) == len(tr_idx) and np.array_equal(rt.coll.to_numpy(), rows.coll.to_numpy()[tr_idx]) and np.array_equal(rt.w.to_numpy(), w_tr)
raw_cols = ARITH_RAW + STATE_RAW + TRAIT_RAW
d = {c: rt[c].to_numpy(float) for c in raw_cols}
Xf = cg.pl.fast_transform(d)
s_gc = m_gc.predict_proba(Xf)[:, 1]
assert np.abs(s_gc - m_gc.predict_proba(F[cols].to_numpy(float)[tr_idx])[:, 1]).max() < 1e-12
th = {'gc': {q: cg.wquantile(s_gc, rt.w.to_numpy(), 1 - float(q)) for q in cg.LEVELS}}
json.dump(dict(cut_levels=cg.CUT_LEVELS, source='liquidation_hazard/work/rows_train.parquet, GC score, weights w', thresholds=th,
               fit=info_gc, weights=wstats), open(f'{cg.WORK}/thresholds_gc.json', 'w'), indent=1)
print('GC thresholds', th, flush=True)

# ---------- check: the same procedure with plain w reproduces the builder's G1 model ----------
p_w, m_w, info_w = fit_hgb(cols, y, w_tr)
bundle = pickle.load(open(f'{HAZ}/work/models.pkl', 'rb'))
stored = [f for f in bundle['fits'] if f['target'] == 'y24' and f['features'] == 'A+S+T' and f['model'] == 'hgb'][0]
pt = pd.read_parquet(f'{HAZ}/work/preds_test.parquet')
g1 = bundle['models'][('y24', 'A+S+T', 'hgb')]
p_stored = g1.predict_proba(F[cols].to_numpy(float)[te_idx])[:, 1]
check = dict(refit_with_w=info_w, stored=stored, maxabs_test_pred_vs_stored_model=float(np.abs(p_w - p_stored).max()),
             maxabs_test_pred_vs_preds_test=float(np.abs(p_w - pt['p_y24_A+S+T_hgb'].to_numpy()).max()) if len(pt) == len(te_idx) else None,
             reproduces=bool(info_w['iterations'] == stored['iterations'] and np.abs(p_w - p_stored).max() < 1e-9))
print('check', check, flush=True)


# ---------- descriptive (test rows; nothing here chooses anything) ----------
def wauc(score, yy, ww):
    o = np.argsort(score, kind='stable')
    s, yy, ww = score[o], yy[o], ww[o]
    u, inv = np.unique(s, return_inverse=True)
    pos = np.bincount(inv, ww * yy, len(u))
    neg = np.bincount(inv, ww * (1 - yy), len(u))
    below = np.cumsum(neg) - neg
    return float((pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()))


Xte = F[cols].to_numpy(float)[te_idx]
yte, wte, cte = y[te_idx], w_all[te_idx], rows.coll.to_numpy(float)[te_idx]
gh = bundle['models'][('y_half', 'A+S+T', 'hgb')].predict_proba(Xte)[:, 1]
yh = rows.y_half.to_numpy(float)[te_idx]
desc = {}
for nm, sc in (('G1', p_stored), ('GC', p_gc), ('GH', gh), ('GE', p_stored * np.maximum(cte, 0))):
    desc[nm] = dict(auroc_y24_w=wauc(sc, yte, wte), auroc_y24_w_coll=wauc(sc, yte, wte * cte), auroc_yhalf_w=wauc(sc, yh, wte),
                    wlogloss_y24_w=wlogloss(yte, sc, wte) if nm != 'GE' else None,
                    wlogloss_y24_w_coll=wlogloss(yte, sc, wte * cte) if nm != 'GE' else None)
check['test_descriptive'] = desc
json.dump(check, open(f'{cg.WORK}/fit_gc_check.json', 'w'), indent=1)
print(json.dumps(desc, indent=1))
print('done', f'{time.time() - t0:.0f}s', flush=True)
