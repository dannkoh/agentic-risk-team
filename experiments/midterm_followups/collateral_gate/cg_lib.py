"""Collateral-aware gates (shared helpers). Read-only use of liquidation_policy/policy_lib.py and the hazard models.

Three gate families, each scoring a candidate (grid-sized) order on the leg's state after the order, exactly as G1 does
(policy_lib.candidate_state + fast_transform; the largest tenth 1.0 .. 0.1 whose score <= threshold is kept, refuse if none):

  GH  the existing y_half model ('y_half', 'A+S+T', 'hgb') of liquidation_hazard/work/models.pkl: probability that the
      leg ends with >= 50% of its posted collateral destroyed.
  GC  an HGB on A+S+T for y24 refitted on the training rows with weights w x coll (the collateral in the position after
      the order, USD), rescaled to the total of w (fit_gc.py; work/gc_model.pkl).
  GE  expected collateral lost: G1's probability (y24, A+S+T, HGB) x coll (USD), coll floored at zero.

Collateral at stake = ``coll`` (build_rows: post_coll, the collateral in the position after the order; candidate_state:
the same quantity at each candidate tenth). See results.md for why this column and not C (posted so far) or acct_coll.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = f'{HERE}/work'
POL = REPO_ROOT + '/experiments/liquidation_policy'
os.environ.setdefault('LIQ_FIXES', 'AB')
if POL not in sys.path:
    sys.path.insert(0, POL)
import policy_lib as pl          # noqa: E402  (read-only)

se = pl.se
CUT_LEVELS = [0.03, 0.06, 0.10, 0.15, 0.22, 0.30, 0.45, 0.60]      # thresholds.py CUT_LEVELS
LEVELS = [str(q) for q in CUT_LEVELS]                              # '0.03', ..., '0.1', ... as in thresholds.json
FAMS = ('gh', 'gc', 'ge')
GC_PATH = f'{WORK}/gc_model.pkl'


def wquantile(x, w, q):
    """thresholds.py wquantile, verbatim."""
    o = np.argsort(x, kind='stable')
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])


def at_stake(raw):
    """Collateral the position puts at risk after the order (USD), floored at zero."""
    return np.maximum(np.asarray(raw['coll'], float), 0.0)


class CScorers:
    def __init__(self, pc, need_gc=True):
        self.pc = pc
        self.half = pc.hm.bundle['models'][('y_half', 'A+S+T', 'hgb')]
        self.gcm = pickle.load(open(GC_PATH, 'rb'))['model'] if need_gc else None

    def gh(self, X, raw):
        return self.half.predict_proba(X)[:, 1]

    def gc(self, X, raw):
        return self.gcm.predict_proba(X)[:, 1]

    def score(self, fam, cache, raw, key):
        if fam == 'ge':   # reuse G1's cached probability (same cache entry name as policy_lib.gate('g1', ...))
            return cache.scores('g1', self.pc.scorers.g1, raw, key) * at_stake(raw)
        return cache.scores(fam, getattr(self, fam), raw, key)


def gate(fam, ei, cache, thr, cs):
    """policy_lib.gate with a collateral-aware score: keep the largest tenth whose score <= thr; refuse if none."""
    def size(replay, r, k, t, notional):
        c_ = pl.candidate_state(replay, r, k, t, notional, ei)
        if c_ is None:
            return 1.0
        s = cs.score(fam, cache, *c_)
        ok = np.append(s <= thr, True)
        return float(pl.GRID[np.argmax(ok)])
    return size


def thresholds():
    """{fam: {level: threshold}} from work/thresholds_he.json (GH, GE) and work/thresholds_gc.json (GC), whichever exist."""
    out = {}
    for f in ('thresholds_he.json', 'thresholds_gc.json'):
        if os.path.exists(f'{WORK}/{f}'):
            out.update(json.load(open(f'{WORK}/{f}'))['thresholds'])
    return out
