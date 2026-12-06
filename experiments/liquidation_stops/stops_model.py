"""Liquidation-hazard model with the trader's knowable commitments (O block): feature definitions, transform and a
predict() helper compatible with hazard_model.HazardModel.

The A, S and T blocks are those of ../liquidation_hazard (hazard_model.py here is a verbatim copy). The O block adds,
at the decision, the GMX V2 stop-loss / take-profit orders resting on the position and the trader's earlier use of
stops and collateral top-ups (build_features.py documents every column). Fitted models live in work/models.pkl
(written by fit_models.py).

    from stops_model import StopsHazardModel
    hm = StopsHazardModel()                   # loads work/models.pkl once
    raw = dict(**arithmetic_features, **state_features, **trait_features, **order_features)   # keys: ARITH_RAW, STATE_RAW, TRAIT_RAW, ORDER_RAW
    p = hm.predict(raw)                       # default: HistGradientBoosting on A+S+T+O, probability of y24
    p = hm.predict(raw, features='A+S+T+O', model='logistic')
    p = hm.predict(raw, features='A+S+T')     # the hazard model refitted here (identical to ../liquidation_hazard)

Order inputs for a V1 leg, or when the order book is unknown, are NaN (HGB handles them natively, the logistic model
through missing indicators). For a V2 leg with no resting order: o_sl_live = o_tp_live = o_sl_before_liq = 0,
o_n_live_dec = 0, o_sl_trig_dist = o_sl_ratio = NaN.
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hazard_model as hz  # noqa: E402
from hazard_model import A_COLS, CATEGORICAL, ONEHOT, S_COLS, T_COLS, fit_prep, lr_design  # noqa: E402,F401

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = f'{HERE}/work/models.pkl'
ARITH_RAW, STATE_RAW, TRAIT_RAW = hz.ARITH_RAW, hz.STATE_RAW, hz.TRAIT_RAW
ORDER_RAW = ['o_sl_live', 'o_sl_trig_dist', 'o_sl_before_liq', 'o_sl_ratio', 'o_tp_live', 'o_n_live_dec',
             'o_t_share_sl', 'o_t_n_topup', 'o_t_share_topup']
O_COLS = ['o_sl_live', 'o_sl_trig_dist', 'o_sl_before_liq', 'o_sl_ratio', 'o_tp_live', 'log1p_o_n_live_dec',
          'o_t_share_sl', 'log1p_o_t_n_topup', 'o_t_share_topup']
O_POSITION = O_COLS[:6]
O_TRADER = O_COLS[6:]
SETS = {'A': A_COLS, 'A+S': A_COLS + S_COLS, 'A+S+T': A_COLS + S_COLS + T_COLS, 'A+S+T+O': A_COLS + S_COLS + T_COLS + O_COLS,
        'A+O': A_COLS + O_COLS}
GROUPS = {'A': A_COLS, 'S': S_COLS, 'T': T_COLS, 'O': O_COLS}


def transform(raw):
    """Raw feature frame -> model columns of all four groups (missing raw columns give NaN columns)."""
    d = raw if isinstance(raw, pd.DataFrame) else pd.DataFrame(raw if isinstance(raw, list) else [raw])
    F = hz.transform(d)
    d = d.reindex(columns=sorted(set(d.columns) | set(ORDER_RAW)))
    for c in ['o_sl_live', 'o_sl_before_liq', 'o_tp_live', 'o_t_share_sl', 'o_t_share_topup']:
        F[c] = d[c].astype(float).to_numpy()
    F['o_sl_trig_dist'] = np.clip(d.o_sl_trig_dist.astype(float).to_numpy(), -0.05, 1.0)
    F['o_sl_ratio'] = np.clip(d.o_sl_ratio.astype(float).to_numpy(), -1.0, 5.0)
    F['log1p_o_n_live_dec'] = np.log1p(np.clip(d.o_n_live_dec.astype(float).to_numpy(), 0, None))
    F['log1p_o_t_n_topup'] = np.log1p(np.clip(d.o_t_n_topup.astype(float).to_numpy(), 0, None))
    return F.replace([np.inf, -np.inf], np.nan)


class StopsHazardModel(hz.HazardModel):
    """Same interface as hazard_model.HazardModel; adds the feature sets 'A+S+T+O' (default) and 'A+O'."""

    def __init__(self, path=MODELS):
        super().__init__(path)

    def predict(self, raw, features='A+S+T+O', model='hgb', target='y24'):
        F = transform(raw)
        cols = SETS[features]
        m = self.bundle['models'][(target, features, model)]
        if model == 'hgb':
            p = m.predict_proba(F[cols].to_numpy(float))[:, 1]
        else:
            p = m['model'].predict_proba(lr_design(F, cols, m['prep']))[:, 1]
        return float(p[0]) if len(p) == 1 and not isinstance(raw, (pd.DataFrame, list)) else p
