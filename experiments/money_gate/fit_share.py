"""Fit the loss-share model (DESIGN.md addendum): trees predicting destroyed / posted for the position each decision
leaves, on July to September 2024 decisions only, with liquidation_hazard/fit_models.py's settings, validation traders
(seed 5) and iteration choice (weighted squared error here). Scores the scoring quarter for reference only.

python -B fit_share.py -> work/share_model.pkl, work/share_fit.json
"""
import json
import pickle

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score

import money_lib as ml

pl = ml.pl
from hazard_model import CATEGORICAL, SETS, transform   # noqa: E402

rows = pd.read_parquet(f'{pl.HAZ_DIR}/work/rows.parquet')
F = transform(rows)
cols = SETS['A+S+T']
X = F[cols].to_numpy(float)
y = np.clip((rows.destroyed / rows.in_usd).to_numpy(float), 0.0, 1.0)
train, test = (rows.period == 'train').to_numpy(), (rows.period == 'test').to_numpy()
assert rows.start_ms[train].max() < pl.SPLIT
tr_idx, te_idx = np.flatnonzero(train & np.isfinite(y)), np.flatnonzero(test & np.isfinite(y))
w = rows.w.to_numpy()
trader = rows.trader.to_numpy()
rng = np.random.default_rng(5)
tr_traders = np.unique(trader[np.flatnonzero(train)])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in trader[tr_idx]])
cat = np.array([c in CATEGORICAL for c in cols])
params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
              categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
a, b = tr_idx[~is_val], tr_idx[is_val]
m = HistGradientBoostingRegressor(max_iter=600, **params).fit(X[a], y[a], sample_weight=w[a])
mse = [float(np.average((y[b] - np.clip(p, 0, 1)) ** 2, weights=w[b])) for p in m.staged_predict(X[b])]
it = max(int(np.argmin(mse)) + 1, 10)
m = HistGradientBoostingRegressor(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w[tr_idx])
pickle.dump(dict(model=m, cols=cols, iterations=it), open(f'{ml.WORK}/share_model.pkl', 'wb'))
p = np.clip(m.predict(X[te_idx]), 0, 1)
yt, wt = y[te_idx], w[te_idx]
base = np.average(y[tr_idx], weights=w[tr_idx])
out = dict(iterations=it, val_mse=min(mse), train_rows=int(len(tr_idx)), test_rows=int(len(te_idx)),
           test_mse=float(np.average((yt - p) ** 2, weights=wt)), test_mse_constant=float(np.average((yt - base) ** 2, weights=wt)),
           test_auroc_half=float(roc_auc_score(yt >= 0.5, p, sample_weight=wt)),
           test_auroc_half_p_arith=float(roc_auc_score(yt >= 0.5, rows.p_arith.to_numpy()[te_idx], sample_weight=wt)))
out['test_r2'] = 1 - out['test_mse'] / out['test_mse_constant']
json.dump(out, open(f'{ml.WORK}/share_fit.json', 'w'), indent=1)
print(out)
