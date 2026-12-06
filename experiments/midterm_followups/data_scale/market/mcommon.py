"""Shared data preparation for the market features at 1x / 2x / 5x training data.

Rows, transform, train / test split, weights w and the 20% held-out training traders (seed 5) are exactly those of
liquidation_hazard/fit_models.py scale=<s>: training rows are period == 'train' with an episode start on or after the
scale's first training day (read from $HZ_WORK/models_scale<s>.pkl, row counts asserted equal). The 128 market columns
come from $MKT_WORK/market_features.parquet (build_market.py) and the fixed-position label from
$FROZEN_ALL/frozen_labels.parquet (frozen_label/label.py on every row).

Placebo: the market block permuted across decisions within each period (seed 11), as in market128.
"""
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, f'{EXP}/liquidation_hazard')
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, fit_prep, lr_design, transform  # noqa: E402,F401

HZ_WORK, MKT_WORK, FROZEN_ALL = os.environ['HZ_WORK'], os.environ['MKT_WORK'], os.environ['FROZEN_ALL']
TARGETS = ['y24', 'y_frozen24']
BAND = (0.01, 0.30)
SETS = ['A+S+T', 'A+S+T+M', 'A+S+T+M placebo']


def bundle(scale):
    return pickle.load(open(f'{HZ_WORK}/models_scale{scale:g}.pkl', 'rb'))


def load(scale, smoke=False):
    b = bundle(scale)
    rows = pd.read_parquet(f'{HZ_WORK}/rows.parquet')
    train = ((rows.period == 'train') & (rows.start_ms >= b['train_start_ms'])).to_numpy()
    test = (rows.period == 'test').to_numpy()
    assert train.sum() == b['train_rows'] and test.sum() == b['test_rows'], 'rows differ from the scale fit'
    sel = np.flatnonzero(train | test)
    mf = pd.read_parquet(f'{MKT_WORK}/market_features.parquet').set_index('row')
    assert np.isin(sel, mf.index.to_numpy()).all(), 'market features missing for some selected rows'
    mf = mf.loc[sel]
    rows = rows.iloc[sel].reset_index(drop=True)
    mf = mf.reset_index(drop=True)
    for k in ['account', 'episode', 'leg_id', 't_src']:
        assert (mf[k].to_numpy() == rows[k].to_numpy()).all(), f'key {k} differs'
    fr = pd.read_parquet(f'{FROZEN_ALL}/frozen_labels.parquet', columns=['decision_id', 'leg_id', 'y_frozen24', 'censored', 'frozen_ok'])
    ids = rows.decision_id.to_numpy()
    rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
    assert (rows.decision_id.to_numpy() == ids).all() and rows.y_frozen24.notna().all()
    if smoke:
        s = rows.trader.to_numpy() % 10 == 0            # the same traders at every scale
        rows, mf = rows[s].reset_index(drop=True), mf[s].reset_index(drop=True)
    mcols = [c for c in mf.columns if c.startswith('m_')]
    assert len(mcols) == 128
    F = pd.concat([transform(rows), mf[mcols].astype(float)], axis=1)
    train = (rows.period == 'train').to_numpy()
    tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(~train)
    trader = rows.trader.to_numpy()
    rng = np.random.default_rng(5)                      # fit_models' draw: same validation traders as models_scale<s>
    tr_traders = np.unique(trader[tr_idx])
    val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
    is_val = np.array([t in val_traders for t in trader[tr_idx]])

    prng = np.random.default_rng(11)
    src = np.arange(len(rows))
    per = rows.period.to_numpy()
    for g in np.unique(per):
        ix = np.flatnonzero(per == g)
        src[ix] = ix[prng.permutation(len(ix))]
    F_pl = F.copy()
    F_pl[mcols] = F[mcols].to_numpy()[src]
    return dict(rows=rows, F=F, F_pl=F_pl, mcols=mcols, tr_idx=tr_idx, te_idx=te_idx, is_val=is_val, w=rows.w.to_numpy(),
                trader=trader, n_val_traders=len(val_traders), n_tr_traders=len(tr_traders), train_start_ms=b['train_start_ms'],
                placebo_moved=float(np.mean(src != np.arange(len(rows)))))


def sets(d):
    """name -> (columns, which frame)."""
    AST = A_COLS + S_COLS + T_COLS
    return {'A+S+T': (AST, 'F'), 'A+S+T+M': (AST + d['mcols'], 'F'), 'A+S+T+M placebo': (AST + d['mcols'], 'F_pl')}
