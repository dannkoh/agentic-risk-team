"""Liquidation-hazard model: feature definitions, transforms and a predict() helper for use inside the engine.

The model scores one risk-increasing decision on one GMX leg: the probability that the venue liquidates that leg
within 24 hours (primary label), given (A) the arithmetic of the leg after the order, (S) the state of the order and
account and (T) the trader's development-period history. Fitted models live in work/models.pkl (written by
fit_models.py); feature_spec.json documents every input.

Use inside a replay (the learned-policy agent):

    from hazard_model import HazardModel, arithmetic
    hm = HazardModel()                       # loads work/models.pkl once
    feats = arithmetic(S=held_notional_after_order, coll=collateral_after_order, C=posted_so_far, E=entry_after_order,
                       P=current_price, side=+1, protocol='v2', sigma_min=ewma_sigma_of_minute_log_returns,
                       order_notional=order_notional, order_fee=fee_paid, hold_rate_day=holding_cost_per_day_fraction)
    feats.update(state_features)             # keys listed in STATE_RAW (see feature_spec.json); missing -> NaN
    feats.update(trait_features)             # keys listed in TRAIT_RAW; missing (no history) -> NaN
    p = hm.predict(feats)                    # default: HistGradientBoosting on A+S+T, probability of y24
    p = hm.predict(feats, features='A', model='logistic')

predict() accepts one dict, a list of dicts or a DataFrame of raw features and returns a float / array.
"""
import os
import pickle

import numpy as np
import pandas as pd
from scipy.special import logit
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.environ.get('HZ_MODELS', f'{HERE}/work/models.pkl')
V1_POSITION_FEE, V2_POSITION_FEE, V1_LIQUIDATION_FEE_USD = 0.001, 0.0007, 5.0
HORIZON_MIN = 1440

# raw inputs (what build_rows.py writes and what a caller supplies)
ARITH_RAW = ['C', 'S', 'coll', 'lev', 'buffer', 'rem_S', 'dist', 'sigma_day', 'dist_sigma', 'p_arith', 'fee_rate',
             'fee_close_rate', 'hold_rate_day', 'order_notional', 'order_vs_S']
STATE_RAW = ['asset_eth', 'side_long', 'protocol_v1', 'order_kind', 'volatile_collateral', 'hour', 'weekday', 'open_legs',
             'acct_coll', 'leg_share_acct', 'is_add', 'unreal_ret', 'adds_so_far', 'hours_in_episode', 'hours_leg_open',
             'legs_in_decision']
TRAIT_RAW = ['t_n_prev', 't_share_liq', 't_share_half', 't_med_lev', 't_med_posted', 't_share_adds_losing',
             't_adds_per_episode', 't_eps_per_week', 't_hours_since_prev']

# model columns (after transform), by group
A_COLS = ['log_C', 'log_S', 'log_lev', 'buffer', 'log_rem_S', 'log_dist', 'log_sigma_day', 'log_dist_sigma', 'logit_p_arith',
          'fee_rate', 'fee_close_rate', 'hold_rate_day', 'log_notional', 'order_vs_S']
S_COLS = ['asset_eth', 'side_long', 'protocol_v1', 'order_kind', 'volatile_collateral', 'hour', 'weekday', 'open_legs',
          'log_acct_coll', 'leg_share_acct', 'is_add', 'unreal_ret', 'log1p_adds_so_far', 'log1p_hours_in_episode',
          'log1p_hours_leg_open', 'legs_in_decision']
T_COLS = ['log1p_t_n_prev', 't_share_liq', 't_share_half', 'log_t_med_lev', 'log_t_med_posted', 't_share_adds_losing',
          't_adds_per_episode', 't_eps_per_week', 'log1p_t_hours_since_prev']
SETS = {'A': A_COLS, 'A+S': A_COLS + S_COLS, 'A+S+T': A_COLS + S_COLS + T_COLS}
GROUPS = {'A': A_COLS, 'S': S_COLS, 'T': T_COLS}
CATEGORICAL = {'order_kind', 'hour', 'weekday'}             # HGB native categoricals; one-hot in the logistic model
ONEHOT = {'hour': 24, 'weekday': 7, 'order_kind': 3}


def _log(x, lo=1e-4):
    return np.log(np.clip(np.asarray(x, float), lo, None))


def transform(raw):
    """Raw feature frame -> model columns (all three groups; missing raw columns give NaN columns)."""
    d = raw if isinstance(raw, pd.DataFrame) else pd.DataFrame(raw if isinstance(raw, list) else [raw])
    d = d.reindex(columns=sorted(set(d.columns) | set(ARITH_RAW) | set(STATE_RAW) | set(TRAIT_RAW)))
    F = pd.DataFrame(index=d.index)
    F['log_C'] = _log(d.C, 1e-6)
    F['log_S'] = _log(d.S, 1e-6)
    F['log_lev'] = _log(d.lev)
    F['buffer'] = np.clip(d.buffer.astype(float), -5, 20)
    F['log_rem_S'] = _log(d.rem_S)
    F['log_dist'] = _log(d.dist)
    F['log_sigma_day'] = _log(d.sigma_day, 1e-5)
    F['log_dist_sigma'] = _log(d.dist_sigma, 1e-3)
    F['logit_p_arith'] = logit(np.clip(d.p_arith.astype(float), 1e-6, 1 - 1e-6))
    F['fee_rate'] = np.clip(d.fee_rate.astype(float), 0, 0.02)
    F['fee_close_rate'] = d.fee_close_rate.astype(float)
    F['hold_rate_day'] = d.hold_rate_day.astype(float)
    F['log_notional'] = _log(d.order_notional, 1e-6)
    F['order_vs_S'] = np.clip(d.order_vs_S.astype(float), 0, 1)
    for c in ['asset_eth', 'side_long', 'protocol_v1', 'order_kind', 'volatile_collateral', 'hour', 'weekday', 'open_legs',
              'leg_share_acct', 'is_add', 'legs_in_decision']:
        F[c] = d[c].astype(float)
    F['log_acct_coll'] = _log(d.acct_coll, 1e-6)
    F['unreal_ret'] = np.clip(d.unreal_ret.astype(float), -1, 1)
    F['log1p_adds_so_far'] = np.log1p(np.clip(d.adds_so_far.astype(float), 0, None))
    F['log1p_hours_in_episode'] = np.log1p(np.clip(d.hours_in_episode.astype(float), 0, None))
    F['log1p_hours_leg_open'] = np.log1p(np.clip(d.hours_leg_open.astype(float), 0, None))
    F['log1p_t_n_prev'] = np.log1p(np.clip(d.t_n_prev.astype(float), 0, None))
    for c in ['t_share_liq', 't_share_half', 't_share_adds_losing', 't_adds_per_episode', 't_eps_per_week']:
        F[c] = d[c].astype(float)
    F['log_t_med_lev'] = _log(d.t_med_lev)
    F['log_t_med_posted'] = _log(d.t_med_posted, 1e-6)
    F['log1p_t_hours_since_prev'] = np.log1p(np.clip(d.t_hours_since_prev.astype(float), 0, None))
    return F.replace([np.inf, -np.inf], np.nan)


def arithmetic(S, coll, C, E, P, side, protocol, sigma_min, order_notional, order_fee=None, hold_rate_day=0.0):
    """Arithmetic features of a leg after an order (same formulas as build_rows.py).

    S: size (USD notional) after the order; coll: collateral in the position after the order (USD); C: collateral the
    trader has posted into the leg so far (USD, incl. this order); E: average entry after the order; P: current price;
    side: +1 long / -1 short; protocol: 'v1' or 'v2'; sigma_min: EWMA sigma of minute log returns (60-minute
    half-life, closes up to the previous minute); order_notional / order_fee: this order's notional and position fee.
    """
    v1 = protocol == 'v1'
    fee_close_rate = V1_POSITION_FEE if v1 else V2_POSITION_FEE
    fee_close = fee_close_rate * S
    pnl = side * S * (P / E - 1)
    remaining = coll + pnl - fee_close
    thr = V1_LIQUIDATION_FEE_USD if v1 else max(0.005 * S, 1.0)
    P_liq = E * (1 - side * (coll - fee_close - thr) / S)
    dist = side * (P - P_liq) / P
    sig_day = sigma_min * np.sqrt(HORIZON_MIN)
    p_arith = 1.0 if dist <= 0 else float(2 * norm.cdf(-dist / sig_day))
    return dict(C=C, S=S, coll=coll, lev=S / C, buffer=remaining / C, rem_S=remaining / S, dist=dist, sigma_day=sig_day,
                dist_sigma=dist / sig_day, p_arith=max(p_arith, 1e-6), fee_rate=(order_fee / order_notional) if order_fee is not None else fee_close_rate,
                fee_close_rate=fee_close_rate, hold_rate_day=hold_rate_day, order_notional=order_notional, order_vs_S=order_notional / S)


def lr_design(F, cols, prep):
    """Design matrix of the logistic model from transformed columns, with the stored standardization."""
    blocks = []
    for c in cols:
        x = F[c].to_numpy(float)
        if c in ONEHOT:
            v = np.nan_to_num(x, nan=-1).astype(int)
            blocks.append(np.eye(ONEHOT[c] + 1)[np.clip(v, -1, ONEHOT[c] - 1) + 1][:, 1:])
            continue
        p = prep[c]
        z = (np.clip(x, p['lo'], p['hi']) - p['mu']) / p['sd']
        if p['missing']:
            blocks.append(np.isnan(z)[:, None].astype(float))
        blocks.append(np.nan_to_num(z)[:, None])
    return np.hstack(blocks)


def fit_prep(F, cols):
    prep = {}
    for c in cols:
        if c in ONEHOT:
            continue
        x = F[c].to_numpy(float)
        lo, hi = np.nanpercentile(x, [0.5, 99.5])
        xc = np.clip(x, lo, hi)
        prep[c] = dict(lo=float(lo), hi=float(hi), mu=float(np.nanmean(xc)), sd=float(np.nanstd(xc) or 1.0),
                       missing=bool(np.isnan(x).any()))
    return prep


class HazardModel:
    def __init__(self, path=MODELS):
        with open(path, 'rb') as f:
            self.bundle = pickle.load(f)

    def available(self):
        return sorted(self.bundle['models'])

    def predict(self, raw, features='A+S+T', model='hgb', target='y24'):
        F = transform(raw)
        cols = SETS[features]
        m = self.bundle['models'][(target, features, model)]
        if model == 'hgb':
            p = m.predict_proba(F[cols].to_numpy(float))[:, 1]
        else:
            p = m['model'].predict_proba(lr_design(F, cols, m['prep']))[:, 1]
        return float(p[0]) if len(p) == 1 and not isinstance(raw, (pd.DataFrame, list)) else p
