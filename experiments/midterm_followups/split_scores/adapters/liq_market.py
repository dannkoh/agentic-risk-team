"""liquidation_market/fit_market.py: the market blocks over the hazard features on y24, y_ep and its own y_frozen24 (Binance
touch within 24 h, censored rows dropped), with the time-shift, day-open and shuffle placebos it refits. Skipped: the
side-mirror placebos (no refit) and A+S (ref) and arith_raw (not fitted there). results/scores_{y24,y_ep}.csv hold no y_frozen24,
day-open or Mdir_long shift 7d row, so those were never scored on the test quarter and keep score_test=False.
Logistic fits with market columns match the published scores only on the Mac that produced them: with the same package versions
the cluster's L-BFGS stops elsewhere (test AUROC off by 1e-4 on A+S+T+Mdir). Run them locally with EXP_ROOT set to the local
experiments folder. HGB matches exactly on both machines."""
import sys

import numpy as np
import pandas as pd

import core

LM = f'{core.EXP}/liquidation_market'
sys.path.insert(0, LM)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, fit_prep, lr_design, transform  # noqa: E402
from market_features import MDIR, MDIR_LONG, MMAG, align, by_symbol_x, shared_x  # noqa: E402

TARGETS = ('y24', 'y_ep', 'y_frozen24')
MIN = 60_000
AST = A_COLS + S_COLS + T_COLS
SETS = {'A': A_COLS, 'A+S+T': AST, 'A+S+T+Mmag': AST + MMAG, 'A+S+T+Mdir': AST + MDIR, 'A+S+T+Mall': AST + MDIR + MMAG,
        'A+Mdir': A_COLS + MDIR, 'A+S+T+Mdir_long': AST + MDIR_LONG}
SHIFT, DAYOPEN, SHUFFLE = 'shift 7d', 'day-open', 'shuffled in day x asset x side'
PLACEBOS = {SHIFT: ('A+S+T+Mdir', 'A+S+T+Mall', 'A+S+T+Mdir_long'), DAYOPEN: ('A+S+T+Mdir',), SHUFFLE: ('A+S+T+Mdir',)}
UNSCORED = {f'A+S+T+Mdir_long | {SHIFT}', f'A+S+T+Mdir | {DAYOPEN}'}
RAW = {SHIFT: 'market_raw_shift7', DAYOPEN: 'market_raw_dayopen'}


def configs():
    out = []

    def add(t, name, m, cols, placebo=None):
        tag = f"{t}__{name.replace(' | ', '_').replace(' ', '_')}__{m}"
        out.append(dict(tag=tag, meta=dict(target=t, features=name, model=m, embargo=False), cols=cols, placebo=placebo,
                        score_test=t != 'y_frozen24' and name not in UNSCORED))

    for t in TARGETS:
        add(t, 'arith_cal', 'logistic', ['logit_p_arith'])
        for s, cols in SETS.items():
            for m in ('logistic', 'hgb'):
                add(t, s, m, cols)
        for pl, names in PLACEBOS.items():
            for s in names:
                for m in ('logistic', 'hgb'):
                    add(t, f'{s} | {pl}', m, SETS[s], pl)
    return out


def read_raw(name, n):
    raw = pd.read_parquet(f'{LM}/work/{name}.parquet')
    assert len(raw) == n and raw.candle_end_ms.max() < core.END_2024, 'market row from the sealed period'
    return raw


def market_block(raw, side, asset_eth):
    xd, mm = by_symbol_x(raw)
    shr = raw[[c for c in raw.columns if c.startswith('sh_')]].rename(columns=lambda c: c[3:])
    xl = shared_x(shr, asset_eth)
    return pd.concat([align(xd, side), mm, align(xl, side)], axis=1)


def shuffled(rows, F):
    cell = pd.Series(list(zip(rows.t_src.to_numpy() // core.DAY, rows.asset.to_numpy(), rows.side.to_numpy())))
    code = pd.factorize(cell)[0]
    rng = np.random.default_rng(13)
    src = np.arange(len(rows))
    order = np.argsort(code, kind='stable')
    for g in np.split(order, np.flatnonzero(np.diff(code[order])) + 1):
        src[g] = g[rng.permutation(len(g))]
    return F[MDIR].to_numpy()[src]


def load(smoke, c):
    rows = pd.read_parquet(f'{core.HZ}/work/rows.parquet')
    n = len(rows)
    pl = c['placebo']
    mraw = read_raw('market_raw', n)
    mpl = read_raw(RAW[pl], n) if pl in RAW else None
    keep = np.ones(n, bool)
    if c['meta']['target'] == 'y_frozen24':
        fz = pd.read_parquet(f'{LM}/work/frozen.parquet').y_frozen24.to_numpy()
        assert len(fz) == n
        keep = np.isfinite(fz)
        assert keep[(rows.period == 'train').to_numpy()].all() and rows.t_dec.to_numpy()[keep].max() + 1439 * MIN < core.END_2024
        rows = rows[keep].reset_index(drop=True)
        rows['y_frozen24'] = fz[keep]
    if smoke:
        k = core.smoke_filter(rows)
        rows = rows[k].reset_index(drop=True)
        keep[np.flatnonzero(keep)[~k]] = False
    mraw = mraw[keep].reset_index(drop=True)
    side, asset_eth = rows.side.to_numpy(float), rows.asset_eth.to_numpy(float)
    F = pd.concat([transform(rows), market_block(mraw, side, asset_eth)], axis=1)
    if pl in RAW:
        M = market_block(mpl[keep].reset_index(drop=True), side, asset_eth)
        cols = MDIR + MMAG + MDIR_LONG if pl == SHIFT else MDIR
        F[cols] = M[cols].to_numpy()
    elif pl == SHUFFLE:
        F[MDIR] = shuffled(rows, F)
    return dict(rows=rows, F=F, st=core.Study(rows, draws=20 if smoke else 200))


def fit(env, c, smoke):
    rows, F, st, m = env['rows'], env['F'], env['st'], c['meta']
    y = rows[m['target']].to_numpy(float)
    if m['model'] == 'hgb':
        preds, info = core.fit_hgb(st, F, c['cols'], y, CATEGORICAL, cap=150 if smoke else 600)
    else:
        preds, info = core.fit_lr(st, F, c['cols'], y, fit_prep, lr_design)
    if not c['score_test']:
        preds = {k: v for k, v in preds.items() if k not in ('test', 'test_fit80')}
    return preds, info, {m['target']: y}
