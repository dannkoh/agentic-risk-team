"""Verifier: independent refit of the y24 A+S+T HGB at several min_samples_leaf values and iteration caps, written
from the fit_models.py specification (not from the builder's fit.py), to check the builder's predictions and the
iteration counts. Uses only the train period for every choice. Writes verify/work_v/*.
Usage: python -B v_refit.py
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HZ)
from hazard_model import CATEGORICAL, SETS, transform  # noqa: E402  (feature definitions only)

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'work_v')
os.makedirs(OUT, exist_ok=True)
t0 = time.time()
raw = pd.read_parquet(f'{HZ}/work/rows.parquet')
F = transform(raw)
cols = SETS['A+S+T']
X = F[cols].to_numpy(float)
y = raw.y24.to_numpy(float)
w = raw.w.to_numpy(float)
per = raw.period.to_numpy()
trader = raw.trader.to_numpy()
tr = np.where(per == 'train')[0]
te = np.where(per == 'test')[0]
# validation traders: 20% of the training traders, rng seed 5 (fit_models convention)
utr = np.unique(trader[tr])
held = np.random.default_rng(5).choice(utr, int(0.2 * len(utr)), replace=False)
val_mask_tr = np.isin(trader[tr], held)
fit_i, val_i = tr[~val_mask_tr], tr[val_mask_tr]
print('rows', len(tr), len(fit_i), len(val_i), len(te), flush=True)
catmask = np.array([c in CATEGORICAL for c in cols])


def ll(yy, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(np.sum(-ww * (yy * np.log(p) + (1 - yy) * np.log1p(-p))) / ww.sum())


def run(leaf, cap):
    kw = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=leaf, l2_regularization=1.0,
              categorical_features=catmask, early_stopping=False, random_state=0)
    m80 = HistGradientBoostingClassifier(max_iter=cap, **kw).fit(X[fit_i], y[fit_i], sample_weight=w[fit_i])
    curve, pv_all = [], []
    for k, pp in enumerate(m80.staged_predict_proba(X[val_i])):
        curve.append(ll(y[val_i], pp[:, 1], w[val_i]))
        pv_all.append(pp[:, 1])
    best = int(np.argmin(curve)) + 1
    n_it = max(best, 10)
    pv = pv_all[n_it - 1]
    mfull = HistGradientBoostingClassifier(max_iter=n_it, **kw).fit(X[tr], y[tr], sample_weight=w[tr])
    pt = mfull.predict_proba(X[te])[:, 1]
    leaves = int(sum(pr[0].get_n_leaf_nodes() for pr in mfull._predictors))
    return dict(leaf=leaf, cap=cap, iterations=n_it, val_logloss=float(curve[n_it - 1]), total_leaves=leaves,
                n_iter_full=int(mfull.n_iter_)), pv, pt


res = []
for leaf, cap in [(100, 600), (500, 600), (5690, 600), (100, 3000), (500, 3000), (5690, 3000)]:
    info, pv, pt = run(leaf, cap)
    res.append(info)
    np.save(f'{OUT}/pv_leaf{leaf}_cap{cap}.npy', pv)
    np.save(f'{OUT}/pt_leaf{leaf}_cap{cap}.npy', pt)
    print(f'{time.time() - t0:.0f}s', info, flush=True)
np.save(f'{OUT}/val_rows.npy', val_i)
np.save(f'{OUT}/test_rows.npy', te)
json.dump(res, open(f'{OUT}/refit_info.json', 'w'), indent=1)
print('done', flush=True)
