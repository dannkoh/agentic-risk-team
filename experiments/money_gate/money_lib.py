"""Money-aware gate scores on top of liquidation_policy/policy_lib.py (read-only import). See DESIGN.md.

Every score uses the trees fitted on July to September 2024 decisions (liquidation_hazard/work/models.pkl, inputs
position + account and order + trader history, 'A+S+T'), evaluated on the position's state after the order at each
candidate tenth, exactly as the midterm's G1 gate is.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
POLICY_DIR = os.path.join(os.path.dirname(HERE), 'liquidation_policy')
if POLICY_DIR not in sys.path:
    sys.path.insert(0, POLICY_DIR)
import policy_lib as pl   # noqa: E402

WORK = f'{HERE}/work'
TARGET = {'el24': 'y24', 'pep': 'y_ep', 'elep': 'y_ep', 'phalf': 'y_half', 'elhalf': 'y_half'}
TIMES_COLL = {'el24': True, 'pep': False, 'elep': True, 'phalf': False, 'elhalf': True}
SHARE_GATES = ['share', 'shareacct']          # DESIGN.md addendum: predicted share of posted collateral lost
GATES = list(TARGET) + SHARE_GATES


class MoneyScorers:
    def __init__(self, hm):
        self.models = {t: hm.bundle['models'][(t, 'A+S+T', 'hgb')] for t in set(TARGET.values())}
        self.share = None

    def fn(self, gate):
        if gate in SHARE_GATES:
            if self.share is None:
                import pickle
                self.share = pickle.load(open(f'{WORK}/share_model.pkl', 'rb'))['model']
            share, acct = self.share, gate == 'shareacct'

            def score_share(X, raw):
                s = np.clip(share.predict(X), 0.0, 1.0)
                return s * np.asarray(raw['leg_share_acct'], float) if acct else s
            return score_share
        model, times = self.models[TARGET[gate]], TIMES_COLL[gate]

        def score(X, raw):
            p = model.predict_proba(X)[:, 1]
            return p * np.maximum(np.asarray(raw['coll'], float), 0.0) if times else p
        return score


_MS = None


def scorers():
    global _MS
    if _MS is None:
        _MS = MoneyScorers(pl.pctx().hm)
    return _MS


def gate(name, ei, cache, thr):
    """Keep the largest tenth of the order whose score (after the order at that tenth) is <= thr; refuse if none."""
    fn = scorers().fn(name)

    def size(replay, r, k, t, notional):
        cs = pl.candidate_state(replay, r, k, t, notional, ei)
        if cs is None:
            return 1.0
        s = cache.scores(name, fn, *cs)
        ok = np.append(s <= thr, True)
        return float(pl.GRID[np.argmax(ok)])
    return size
