"""Secondary diagnostic (training quarter only, no test row is touched): is the market block's gain on the held-out
training traders a date effect? Same HGB procedure as fit.py, but fitted on episodes starting 2024-07-01 .. 2024-08-31
(iterations chosen on the same 20% held-out traders, restricted to those rows), then scored on
(a) the held-out traders' July-August rows (same days as the fit: market features are shared across traders by minute)
(b) every September row (days the fit never saw).
Unweighted bootstrap is not attempted; point estimates only, weighted by w.
Usage: OMP_NUM_THREADS=n python -B timesplit.py -> timesplit.csv
"""
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m128_common import CATEGORICAL, TARGETS, load, sets  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
d = load()
rows, tr_idx, is_val, w = d['rows'], d['tr_idx'], d['is_val'], d['w']
SEP = int(pd.Timestamp('2024-09-01', tz='UTC').timestamp() * 1000)
start = rows.start_ms.to_numpy()[tr_idx]
early, late = start < SEP, start >= SEP
a_idx, b_idx, s_idx = tr_idx[early & ~is_val], tr_idx[early & is_val], tr_idx[late]
FR = {'F': d['F'], 'F_pl': d['F_pl'], 'F_pa': d['F_pa']}
S = sets(d)


def wll(y, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(ww * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / ww.sum())


out = []
for t in TARGETS:
    y = rows[t].to_numpy(float)
    for name in ['A', 'A+M', 'A+M placebo', 'A+Mv']:
        cols, fr = S[name]
        X = FR[fr][cols].to_numpy(float)
        cat = np.array([c in CATEGORICAL for c in cols])
        params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                      categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
        m = HistGradientBoostingClassifier(max_iter=600, **params).fit(X[a_idx], y[a_idx], sample_weight=w[a_idx])
        losses = [wll(y[b_idx], p[:, 1], w[b_idx]) for p in m.staged_predict_proba(X[b_idx])]
        it = max(int(np.argmin(losses)) + 1, 10)
        m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[np.r_[a_idx, b_idx]], y[np.r_[a_idx, b_idx]],
                                                                      sample_weight=w[np.r_[a_idx, b_idx]])
        m_fit = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[a_idx], y[a_idx], sample_weight=w[a_idx])
        pb = m_fit.predict_proba(X[b_idx])[:, 1]          # held-out traders, same days (fit without them)
        ps = m.predict_proba(X[s_idx])[:, 1]              # September, unseen days
        r = dict(target=t, features=name, iterations=it, fit_rows=len(a_idx), heldout_rows=len(b_idx), sept_rows=len(s_idx),
                 heldout_same_days_logloss=wll(y[b_idx], pb, w[b_idx]), heldout_same_days_auroc=float(roc_auc_score(y[b_idx], pb, sample_weight=w[b_idx])),
                 september_logloss=wll(y[s_idx], ps, w[s_idx]), september_auroc=float(roc_auc_score(y[s_idx], ps, sample_weight=w[s_idx])),
                 september_prevalence=float(np.average(y[s_idx], weights=w[s_idx])), september_mean_pred=float(np.average(ps, weights=w[s_idx])))
        out.append(r)
        print(r, flush=True)
pd.DataFrame(out).to_csv(f'{HERE}/timesplit.csv', index=False)
