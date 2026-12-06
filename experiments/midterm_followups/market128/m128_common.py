"""Shared data preparation for the market-128 test: identical to liquidation_hazard/fit_models.py (rows, transform,
train / test split, weights w, the 20% held-out training traders drawn with seed 5), plus the 128 market columns from
work/market_features.parquet and the fixed-position label from frozen_label/work/frozen_labels.parquet."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
FROZEN = REPO_ROOT + '/experiments/midterm_followups/frozen_label/work/frozen_labels.parquet'
HERE = os.path.dirname(os.path.abspath(__file__))
W = f'{HERE}/work'
sys.path.insert(0, HZ)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, fit_prep, lr_design, transform  # noqa: E402,F401

TARGETS = ['y24', 'y_frozen24']
BAND = (0.01, 0.30)
FAMILIES_MV = ('Volatility and range', 'Activity and flow')


def load(smoke=False):
    rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
    mf = pd.read_parquet(f'{W}/market_features.parquet')
    for k in ['account', 'episode', 'leg_id', 't_src']:
        assert (mf[k].to_numpy() == rows[k].to_numpy()).all(), f'key {k} differs'
    fr = pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24', 'censored', 'frozen_ok'])
    ids = rows.decision_id.to_numpy()
    rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
    assert (rows.decision_id.to_numpy() == ids).all() and rows.y_frozen24.notna().all()
    if smoke:
        keep = np.random.default_rng(1).random(rows.trader.max() + 1) < 0.1
        sel = keep[rows.trader.to_numpy()]
        rows, mf = rows[sel].reset_index(drop=True), mf[sel].reset_index(drop=True)
    meta = json.load(open(f'{W}/feature_meta.json'))
    mcols = [c for c in mf.columns if c.startswith('m_')]
    assert len(mcols) == 128
    mv = [f'm_{c}' for f in FAMILIES_MV for c in meta['families'][f]]
    F = pd.concat([transform(rows), mf[mcols]], axis=1)
    train = (rows.period == 'train').to_numpy()
    test = (rows.period == 'test').to_numpy()
    tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
    trader = rows.trader.to_numpy()
    rng = np.random.default_rng(5)
    tr_traders = np.unique(trader[tr_idx])
    val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
    is_val = np.array([t in val_traders for t in trader[tr_idx]])

    # placebos: the market block permuted across decisions within each period (seed 11); secondary: within period x asset (seed 12)
    def permuted(groups, seed):
        prng = np.random.default_rng(seed)
        src = np.arange(len(rows))
        for g in np.unique(groups):
            ix = np.flatnonzero(groups == g)
            src[ix] = ix[prng.permutation(len(ix))]
        Fp = F.copy()
        Fp[mcols] = F[mcols].to_numpy()[src]
        return Fp, src

    F_pl, src_pl = permuted(rows.period.to_numpy(), 11)
    F_pa, src_pa = permuted((rows.period + '|' + rows.asset).to_numpy(), 12)
    return dict(rows=rows, F=F, F_pl=F_pl, F_pa=F_pa, mcols=mcols, mv=mv, meta=meta, tr_idx=tr_idx, te_idx=te_idx,
                is_val=is_val, w=rows.w.to_numpy(), trader=trader, n_val_traders=len(val_traders), n_tr_traders=len(tr_traders),
                placebo_moved=float(np.mean(src_pl != np.arange(len(rows)))))


def sets(d):
    """name -> (columns, which frame)."""
    M, MV = d['mcols'], d['mv']
    AST = A_COLS + S_COLS + T_COLS
    return {'A': (A_COLS, 'F'), 'A+M': (A_COLS + M, 'F'), 'A+M placebo': (A_COLS + M, 'F_pl'),
            'A+M placebo (period x asset)': (A_COLS + M, 'F_pa'), 'A+Mv': (A_COLS + MV, 'F'),
            'A+S+T': (AST, 'F'), 'A+S+T+M': (AST + M, 'F'), 'A+S+T+M placebo': (AST + M, 'F_pl')}
