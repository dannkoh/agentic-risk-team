"""collateral_gate/fit_gc.py: y24 trees on A+S+T fitted with weights w x coll, rescaled to the same total. Selection is on
the same collateral weights; scoring here is on w like every other model."""
import numpy as np

import core
from adapters import hazard as _h


def configs():
    return [dict(tag='y24__A+S+T__hgb_collateral_weighted', meta=dict(target='y24', features='A+S+T', model='hgb_collateral_weighted', embargo=False),
                 cols=_h.SETS['A+S+T'])]


load = _h.load


def fit(env, c, smoke):
    rows, st = env['rows'], env['st']
    y = rows.y24.to_numpy(float)
    w, coll = st.w, rows.coll.to_numpy(float)
    wc = w * coll * (w[st.tr_idx].sum() / (w[st.tr_idx] * coll[st.tr_idx]).sum())
    preds, info = core.fit_hgb(st, env['F'], c['cols'], y, _h.CATEGORICAL, w_fit=wc, cap=150 if smoke else 600)
    return preds, info, {'y24': y}
