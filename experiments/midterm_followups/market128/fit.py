"""Fit the liquidation models with and without the 128 market features; keep test predictions.

Procedure identical to liquidation_hazard/fit_models.py (fit_lr / fit_hgb are copied unchanged apart from the frame
argument): HGB learning rate 0.05, 15 leaves, min leaf 100, L2 1.0, native categoricals, no internal early stopping,
random_state 0; iterations (up to 600, at least 10) chosen by weighted log loss on the 20% held-out training traders
(seed 5), then refit on all training rows. Logistic: L2, inputs clipped at the training 0.5/99.5 percentiles,
standardised, missing indicators, one-hot hour / weekday / order kind; C in {0.01, 0.1, 1, 10} chosen on the same
held-out traders, then refit on all training rows. Baseline arith_cal: the logistic on logit_p_arith alone.

Input sets: see m128_common.sets. Placebos use the market block permuted across decisions within each period.
Usage: OMP_NUM_THREADS=n python -B fit.py <target> <hgb|logistic> [smoke]
  -> work/preds_<target>_<model><TAG>.parquet, work/fits_<target>_<model><TAG>.csv,
     work/importance_<target><TAG>.csv (HGB only: family permutation importance on the A+M model, test rows)
"""
import os
import sys
import time
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m128_common import A_COLS, CATEGORICAL, W, fit_prep, load, lr_design, sets  # noqa: E402

TARGET, MODEL = sys.argv[1], sys.argv[2]
SMOKE = 'smoke' in sys.argv[3:]
TAG = '_smoke' if SMOKE else ''
t0 = time.time()
d = load(SMOKE)
rows, tr_idx, te_idx, is_val = d['rows'], d['tr_idx'], d['te_idx'], d['is_val']
w_all = d['w']
w_tr, w_te = w_all[tr_idx], w_all[te_idx]
y = rows[TARGET].to_numpy(float)
FR = {'F': d['F'], 'F_pl': d['F_pl'], 'F_pa': d['F_pa']}
SETS = sets(d)
print(f'{TARGET} {MODEL}: train {len(tr_idx):,} (validation traders {d["n_val_traders"]:,} of {d["n_tr_traders"]:,}), '
      f'test {len(te_idx):,}; market columns {len(d["mcols"])}, Mv {len(d["mv"])}; placebo moved {d["placebo_moved"]:.4f}; '
      f'train prevalence {np.average(y[tr_idx], weights=w_tr):.4f}, test {np.average(y[te_idx], weights=w_te):.4f}', flush=True)


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


def fit_lr(cols, y, Fx):
    a, b = tr_idx[~is_val], tr_idx[is_val]
    prep = fit_prep(Fx.iloc[a], cols)
    Xa, Xb = lr_design(Fx.iloc[a], cols, prep), lr_design(Fx.iloc[b], cols, prep)
    best, nwarn = None, 0
    with warnings.catch_warnings(record=True) as wl:
        warnings.simplefilter('always', ConvergenceWarning)
        for C in (0.01, 0.1, 1.0, 10.0):
            m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[a], sample_weight=w_tr[~is_val])
            ll = wlogloss(y[b], m.predict_proba(Xb)[:, 1], w_tr[is_val])
            if best is None or ll < best[0]:
                best = (ll, C)
        prep = fit_prep(Fx.iloc[tr_idx], cols)
        X = lr_design(Fx.iloc[tr_idx], cols, prep)
        m = LogisticRegression(C=best[1], max_iter=3000).fit(X, y[tr_idx], sample_weight=w_tr)
        nwarn = sum(issubclass(x.category, ConvergenceWarning) for x in wl)
    p = m.predict_proba(lr_design(Fx.iloc[te_idx], cols, prep))[:, 1]
    return p, m, dict(C=best[1], iterations=np.nan, val_logloss=best[0], design_columns=X.shape[1], convergence_warnings=nwarn,
                      n_iter_final=int(m.n_iter_[0]))


def fit_hgb(cols, y, Fx):
    X = Fx[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                  categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
    a, b = tr_idx[~is_val], tr_idx[is_val]
    m = HistGradientBoostingClassifier(max_iter=150 if SMOKE else 600, **params).fit(X[a], y[a], sample_weight=w_tr[~is_val])
    losses = [wlogloss(y[b], p[:, 1], w_tr[is_val]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], m, dict(C=np.nan, iterations=it, val_logloss=float(min(losses)),
                                                      val_logloss_at_600=float(losses[-1]))


fitter = fit_hgb if MODEL == 'hgb' else fit_lr
out = rows.iloc[te_idx][['decision_id', 'leg_id']].reset_index(drop=True)
fits, models = [], {}
if MODEL == 'logistic':
    p, m, info = fit_lr(['logit_p_arith'], y, FR['F'])
    out['arith_cal'] = p
    fits.append(dict(target=TARGET, model='logistic', features='arith_cal', n_features=1, seconds=time.time() - t0, **info))
    print(f'arith_cal: {info}  {time.time() - t0:.0f}s', flush=True)
for name, (cols, fr) in SETS.items():
    t1 = time.time()
    p, m, info = fitter(cols, y, FR[fr])
    out[name] = p
    models[name] = m
    fits.append(dict(target=TARGET, model=MODEL, features=name, n_features=len(cols), seconds=time.time() - t1, **info))
    print(f'{name}: {info} test logloss {wlogloss(y[te_idx], p, w_te):.5f}  {time.time() - t0:.0f}s', flush=True)
out.to_parquet(f'{W}/preds_{TARGET}_{MODEL}{TAG}.parquet', index=False)
pd.DataFrame(fits).to_csv(f'{W}/fits_{TARGET}_{MODEL}{TAG}.csv', index=False)

if MODEL == 'hgb':
    # family permutation importance of the A+M HGB on the test rows (increase in weighted log loss, 5 permutations)
    fam = d['meta']['families']
    cols = SETS['A+M'][0]
    X = d['F'][cols].to_numpy(float)[te_idx]
    model = models['A+M']
    base = wlogloss(y[te_idx], model.predict_proba(X)[:, 1], w_te)
    groups = {'A (position)': A_COLS, 'M: all 128': d['mcols']}
    groups.update({f'M: {f}': [f'm_{c}' for c in cs] for f, cs in fam.items()})
    r2 = np.random.default_rng(3)
    imp = []
    for g, gc in groups.items():
        j = [cols.index(c) for c in gc]
        inc = []
        for _ in range(5):
            Xp = X.copy()
            Xp[:, j] = Xp[r2.permutation(len(Xp))][:, j]
            inc.append(wlogloss(y[te_idx], model.predict_proba(Xp)[:, 1], w_te) - base)
        imp.append(dict(target=TARGET, model='hgb A+M', group=g, n_columns=len(gc), logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
        print(imp[-1], flush=True)
    pd.DataFrame(imp).to_csv(f'{W}/importance_{TARGET}{TAG}.csv', index=False)
print(f'done {time.time() - t0:.0f}s', flush=True)
