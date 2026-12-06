"""Model capacity: refit the y24 HGB on A+S+T with larger min_samples_leaf, exactly as liquidation_hazard/fit_models.py
does otherwise, and keep the predictions needed to score validation and test.

Same rows (liquidation_hazard/work/rows.parquet, period train / test), same weights w, same held-out 20% of training
traders (seed 5) for choosing the number of iterations (up to 600, weighted validation log loss, at least 10), same
HGB settings (learning rate 0.05, 15 leaves, L2 1.0, native categoricals, no internal early stopping, random_state 0),
then a refit on all training rows at the chosen iteration count. Leaf sizes: 100 (the existing model, refitted as a
reproduction check), 500, 5,690 (about 5% of the 113,818 fitted training rows). Also refits the logistic on A+S+T and
the one-variable recalibrated arithmetic score (fit_models.fit_lr) to keep their validation predictions.

Nothing from the test quarter enters any choice. Reads liquidation_hazard read-only; writes only into ./work.
Usage: OMP_NUM_THREADS=3 python -B fit.py [smoke] [capN]
  capN: sensitivity with up to N iterations instead of fit_models' 600 (still chosen on the validation traders).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HZ)
from hazard_model import CATEGORICAL, SETS, fit_prep, lr_design, transform  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
W = f'{HERE}/work'
SMOKE = 'smoke' in sys.argv[1:]
CAP = next((int(a[3:]) for a in sys.argv[1:] if a.startswith('cap')), 150 if SMOKE else 600)   # 600 = fit_models
TAG = ('_smoke' if SMOKE else '') + (f'_cap{CAP}' if CAP != (150 if SMOKE else 600) else '')
LEAVES = [100, 500, 5690]
COLS = SETS['A+S+T']
t0 = time.time()
os.makedirs(W, exist_ok=True)

# ---------- identical data preparation to fit_models.py ----------
rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
if SMOKE:
    keep = np.random.default_rng(1).random(rows.trader.max() + 1) < 0.1
    rows = rows[keep[rows.trader.to_numpy()]].reset_index(drop=True)
F = transform(rows)
train = (rows.period == 'train').to_numpy()
test = (rows.period == 'test').to_numpy()
tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
w_all = rows.w.to_numpy()
w_tr, w_te = w_all[tr_idx], w_all[te_idx]
trader = rows.trader.to_numpy()
rng = np.random.default_rng(5)
tr_traders = np.unique(trader[tr_idx])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in trader[tr_idx]])
y = rows['y24'].to_numpy(float)
a_idx, b_idx = tr_idx[~is_val], tr_idx[is_val]
print(f'train rows {len(tr_idx):,} (fit {len(a_idx):,}, validation {len(b_idx):,}; {len(tr_traders):,} traders, '
      f'{len(val_traders):,} held out), test rows {len(te_idx):,}', flush=True)


def wlogloss(yy, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / w.sum())


def fit_lr(cols):
    """fit_models.fit_lr, also returning the validation predictions of the 80% fit at the chosen C."""
    prep = fit_prep(F.iloc[a_idx], cols)
    Xa, Xb = lr_design(F.iloc[a_idx], cols, prep), lr_design(F.iloc[b_idx], cols, prep)
    best, curve = None, []
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[a_idx], sample_weight=w_tr[~is_val])
        pv = m.predict_proba(Xb)[:, 1]
        ll = wlogloss(y[b_idx], pv, w_tr[is_val])
        curve.append(dict(C=C, val_logloss=ll, fit_logloss=wlogloss(y[a_idx], m.predict_proba(Xa)[:, 1], w_tr[~is_val])))
        if best is None or ll < best[0]:
            best = (ll, C, pv, curve[-1]['fit_logloss'])
    prep = fit_prep(F.iloc[tr_idx], cols)
    Xtr = lr_design(F.iloc[tr_idx], cols, prep)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(Xtr, y[tr_idx], sample_weight=w_tr)
    p = m.predict_proba(lr_design(F.iloc[te_idx], cols, prep))[:, 1]
    info = dict(C=best[1], val_logloss=best[0], fit80_logloss=best[3],
                train_logloss=wlogloss(y[tr_idx], m.predict_proba(Xtr)[:, 1], w_tr), n_params=int(Xtr.shape[1] + 1))
    return p, best[2], dict(model=m, prep=prep, cols=cols), info, curve


def fit_hgb(cols, leaf):
    """fit_models.fit_hgb with min_samples_leaf = leaf, also returning validation predictions and the loss curve."""
    X = F[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=leaf, l2_regularization=1.0,
                  categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
    max_iter = CAP
    m = HistGradientBoostingClassifier(max_iter=max_iter, **params).fit(X[a_idx], y[a_idx], sample_weight=w_tr[~is_val])
    staged_v = [p[:, 1] for p in m.staged_predict_proba(X[b_idx])]
    losses = [wlogloss(y[b_idx], p, w_tr[is_val]) for p in staged_v]
    fit_losses = [wlogloss(y[a_idx], p[:, 1], w_tr[~is_val]) for p in m.staged_predict_proba(X[a_idx])]
    it = max(int(np.argmin(losses)) + 1, 10)
    pv = staged_v[it - 1]
    m2 = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    leaves80 = [pr[0].get_n_leaf_nodes() for pr in m._predictors[:it]]
    leaves = [pr[0].get_n_leaf_nodes() for pr in m2._predictors]
    info = dict(iterations=it, cap=max_iter, cap_binds=bool(int(np.argmin(losses)) + 1 == max_iter),
                val_logloss=float(min(losses)), val_logloss_at_it=float(losses[it - 1]), fit80_logloss=float(fit_losses[it - 1]),
                train_logloss=wlogloss(y[tr_idx], m2.predict_proba(X[tr_idx])[:, 1], w_tr),
                mean_leaves_per_tree=float(np.mean(leaves)), mean_leaves_per_tree_80=float(np.mean(leaves80)),
                total_leaves=int(np.sum(leaves)), min_samples_leaf=leaf,
                leaf_share_of_fit80_rows=leaf / len(a_idx), leaf_share_of_train_rows=leaf / len(tr_idx))
    curve = pd.DataFrame(dict(iteration=np.arange(1, max_iter + 1), val_logloss=losses, fit80_logloss=fit_losses))
    return m2.predict_proba(X[te_idx])[:, 1], pv, m2, info, curve


preds_te, preds_val, fits, models, curves = {}, {}, [], {}, []
p, pv, m, info, curve = fit_lr(['logit_p_arith'])
preds_te['arith_cal'], preds_val['arith_cal'], models['arith_cal'] = p, pv, m
fits.append(dict(name='arith_cal', model='logistic', features='arith_cal', **info))
print(f'arith_cal fitted {time.time() - t0:.0f}s {info}', flush=True)
p, pv, m, info, curve = fit_lr(COLS)
preds_te['logistic'], preds_val['logistic'], models['logistic'] = p, pv, m
fits.append(dict(name='logistic', model='logistic', features='A+S+T', **info))
for c in curve:
    curves.append(dict(name='logistic', **c))
print(f'logistic A+S+T fitted {time.time() - t0:.0f}s {info}', flush=True)
for leaf in LEAVES:
    p, pv, m, info, curve = fit_hgb(COLS, leaf)
    nm = f'hgb_leaf{leaf}'
    preds_te[nm], preds_val[nm], models[nm] = p, pv, m
    fits.append(dict(name=nm, model='hgb', features='A+S+T', **info))
    curve.insert(0, 'name', nm)
    curve.to_csv(f'{W}/val_curve_{nm}{TAG}.csv', index=False)
    print(f'{nm} fitted {time.time() - t0:.0f}s {info}', flush=True)

pt = rows.iloc[te_idx][['decision_id', 'trader', 'start_ms', 'w', 'y24', 'p_arith', 't_n_prev']].copy()
for k, v in preds_te.items():
    pt[f'p_{k}'] = v
pt.to_parquet(f'{W}/preds_test{TAG}.parquet')
pvd = rows.iloc[b_idx][['decision_id', 'trader', 'start_ms', 'w', 'y24', 'p_arith', 't_n_prev']].copy()
for k, v in preds_val.items():
    pvd[f'p_{k}'] = v
pvd.to_parquet(f'{W}/preds_val{TAG}.parquet')
pd.DataFrame(fits).to_csv(f'{W}/fits{TAG}.csv', index=False)
pd.DataFrame(curves).to_csv(f'{W}/val_curve_logistic{TAG}.csv', index=False)
with open(f'{W}/models{TAG}.pkl', 'wb') as f:
    pickle.dump(dict(models=models, cols=COLS, fits=fits, smoke=SMOKE, train_rows=int(len(tr_idx)), fit80_rows=int(len(a_idx)),
                     val_rows=int(len(b_idx)), test_rows=int(len(te_idx))), f)
print(f'done {time.time() - t0:.0f}s', flush=True)
