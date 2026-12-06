"""Shared helpers for the skeptic refits. Imports lc.py read-only; nothing here writes outside verify/out."""
import json
import os
import sys
import time

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(f'{HERE}/..'))
import lc  # noqa: E402
core = lc.core
from hazard_model import CATEGORICAL, SETS, fit_prep, lr_design, transform  # noqa: E402

OUTV = f'{HERE}/out'
os.makedirs(OUTV, exist_ok=True)
DAY = core.DAY
Q_END = lc.Q_END
OCT, NOV, DEC = Q_END, Q_END + 31 * DAY, Q_END + 61 * DAY
LC_OUT = f'{HERE}/../out'


def load():
    rows = core.load_rows()
    F = transform(rows)
    st = core.Study(rows, draws=200)
    seen = np.isin(st.trader, st.trader[st.tr_idx])
    bar = st.barrier
    band = lambda ix: (bar[ix] >= core.BAND[0]) & (bar[ix] <= core.BAND[1])
    st.subsets['never_seen'] = lambda ix: ~seen[ix]
    st.subsets['never_seen_band'] = lambda ix: ~seen[ix] & band(ix)
    st.subsets['seen'] = lambda ix: seen[ix]
    st.subsets['oct'] = lambda ix: st.start[ix] < NOV
    st.subsets['nov'] = lambda ix: (st.start[ix] >= NOV) & (st.start[ix] < DEC)
    st.subsets['dec'] = lambda ix: st.start[ix] >= DEC
    return rows, F, st


def ci(v):
    t, d = v[1:201], v[201:401]
    t, d = t[np.isfinite(t)], d[np.isfinite(d)]
    return (*np.percentile(t, [2.5, 97.5]), *np.percentile(d, [2.5, 97.5]), float((t > 0).mean()), float((d > 0).mean()))


def fmt(v):
    c = ci(v)
    return f"{v[0]:+.4f} trader [{c[0]:+.4f},{c[1]:+.4f}] P>0 {c[4]:.2f} | day [{c[2]:+.4f},{c[3]:+.4f}] P>0 {c[5]:.2f}"


def lc_json(tag):
    return json.load(open(f'{LC_OUT}/{tag}.json'))


def hgb_params(cols, leaf=None):
    cat = np.array([c in CATEGORICAL for c in cols])
    p = {**core.HGB, 'categorical_features': cat if cat.any() else None}
    if leaf is not None:
        p['min_samples_leaf'] = leaf
    return p


class Path:
    """One boosted fit to cap; iterations are read from the staged path, since a refit at fewer iterations is the same model
    (no subsampling, early_stopping False). val_ix is scored at every iteration to choose by the same weighted log loss as lc.py."""

    def __init__(self, X, y, w, fit_ix, cap, params):
        self.X, self.y, self.w, self.cap = X, y, w, cap
        self.m = HistGradientBoostingClassifier(max_iter=cap, **params).fit(X[fit_ix], y[fit_ix], sample_weight=w[fit_ix])

    def losses(self, val_ix):
        y, w = self.y, self.w
        return np.array([core.wlogloss(y[val_ix], p[:, 1], w[val_ix]) for p in self.m.staged_predict_proba(self.X[val_ix])])

    def choose(self, val_ix, limit=None):
        L = self.losses(val_ix)
        if limit is not None:
            L = L[:limit]
        return max(int(np.argmin(L)) + 1, 10)

    def predict_at(self, ix, iters):
        """Dict iteration -> probability on ix, for a list of iterations."""
        want, out = set(iters), {}
        for k, p in enumerate(self.m.staged_predict_proba(self.X[ix]), 1):
            if k in want:
                out[k] = p[:, 1].copy()
            if len(out) == len(want):
                break
        return out


def logit_fit(F, cols, y, w, fit_ix, C, prep=None):
    prep = prep or fit_prep(F.iloc[fit_ix], cols)
    m = LogisticRegression(C=C, max_iter=3000).fit(lr_design(F.iloc[fit_ix], cols, prep), y[fit_ix], sample_weight=w[fit_ix])
    return m, prep


def logit_pred(F, cols, m, prep, ix):
    return m.predict_proba(lr_design(F.iloc[ix], cols, prep))[:, 1]


class Log:
    def __init__(self, name):
        self.t0 = time.time()
        self.name = name

    def __call__(self, *a):
        print(f'[{time.time() - self.t0:6.0f}s]', *a, flush=True)
