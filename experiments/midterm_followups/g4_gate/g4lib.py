"""G4: the L2 logistic regression on position, state and record (liquidation_hazard bundle model ('y24', 'A+S+T',
'logistic'), C = 0.1) as a fourth sizing gate, alongside G1 (HGB A+S+T), G2 (logistic A) and G3 (first-passage formula).

The score of a candidate order is computed exactly as HazardModel.predict(features='A+S+T', model='logistic') computes
it: policy_lib.fast_transform (identical to hazard_model.transform, checked in liquidation_policy/thresholds.py) ->
hazard_model.lr_design on the A+S+T columns (stored clip / standardization, missing indicators, one-hot hour /
weekday / order_kind) -> the stored LogisticRegression's predict_proba. Nothing here is refitted.

Read-only imports of liquidation_policy/policy_lib.py and liquidation_hazard/hazard_model.py; nothing is modified.
"""
import os
import sys

LP = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'liquidation_policy')
os.environ.setdefault('LIQ_FIXES', 'AB')
if LP not in sys.path:
    sys.path.insert(0, LP)
import numpy as np                                     # noqa: E402
import pandas as pd                                    # noqa: E402

import policy_lib as pl                                # noqa: E402  (read-only)
from hazard_model import SETS, ONEHOT                  # noqa: E402  (read-only)

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = f'{HERE}/work'
COLS = SETS['A+S+T']


class G4Scorer:
    """Score = P(y24) of the A+S+T logistic model on a fast_transform matrix X (columns in SETS['A+S+T'] order)."""

    def __init__(self, hm):
        m = hm.bundle['models'][('y24', 'A+S+T', 'logistic')]
        assert m['cols'] == COLS, 'stored logistic A+S+T columns differ from SETS[A+S+T]'
        self.model, self.prep = m['model'], m['prep']
        self.eye = {c: np.eye(ONEHOT[c] + 1) for c in ONEHOT}
        self.calls = 0

    def design(self, X):
        """hazard_model.lr_design on the columns of X (same order of blocks, same arithmetic)."""
        blocks = []
        for j, c in enumerate(COLS):
            x = X[:, j]
            if c in ONEHOT:
                v = np.nan_to_num(x, nan=-1).astype(int)
                blocks.append(self.eye[c][np.clip(v, -1, ONEHOT[c] - 1) + 1][:, 1:])
                continue
            p = self.prep[c]
            z = (np.clip(x, p['lo'], p['hi']) - p['mu']) / p['sd']
            if p['missing']:
                blocks.append(np.isnan(z)[:, None].astype(float))
            blocks.append(np.nan_to_num(z)[:, None])
        return np.hstack(blocks)

    def __call__(self, X, raw=None):
        self.calls += 1
        return self.model.predict_proba(self.design(np.atleast_2d(X)))[:, 1]


_G4 = None


def g4_scorer():
    global _G4
    if _G4 is None:
        _G4 = G4Scorer(pl.pctx().hm)
    return _G4


def gate4(ei, cache, thr):
    """policy_lib.gate with the G4 score: keep the largest tenth of the order whose score after the order is <= thr;
    refuse if none (same candidate states, same tenths, same per-episode score cache)."""
    fn = g4_scorer()

    def size(replay, r, k, t, notional):
        cs = pl.candidate_state(replay, r, k, t, notional, ei)
        if cs is None:
            return 1.0
        s = cache.scores('g4', fn, *cs)
        ok = np.append(s <= thr, True)
        return float(pl.GRID[np.argmax(ok)])
    return size
