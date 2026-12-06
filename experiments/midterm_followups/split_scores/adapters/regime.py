"""feature_families/regime/evaluate.py: the regime block over A, over A with side and asset, over A+S+T, and shuffled
within period x asset x side. A, A+S+T and y_ep A are the hazard study's fits (same iterations and AUROC to every printed
digit), so they are not refitted. Scored on the experiment's own label only, so no new label meets the test quarter."""
import sys

import numpy as np
import pandas as pd

import core

sys.path.insert(0, core.HZ)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, transform  # noqa: E402

KEYS = ['account', 'episode', 'leg_id', 't_src']
SA = ['side_long', 'asset_eth']
RUNS = [('y24', 'A+R'), ('y24', 'A+sa'), ('y24', 'A+sa+R'), ('y24', 'A+S+T+R'), ('y24', 'A+R placebo'), ('y_ep', 'A+R')]


def configs():
    return [dict(tag=f'{t}__{s.replace(" ", "_")}__hgb', meta=dict(target=t, features=s, model='hgb', embargo=False), name=s) for t, s in RUNS]


def sets(R):
    return {'A+R': A_COLS + R, 'A+sa': A_COLS + SA, 'A+sa+R': A_COLS + SA + R, 'A+S+T+R': A_COLS + S_COLS + T_COLS + R, 'A+R placebo': A_COLS + R}


def load(smoke, c):
    rows = core.load_rows()
    feat = pd.read_parquet(f'{core.EXP}/feature_families/regime/features.parquet')
    for k in KEYS:
        assert (feat[k].to_numpy() == rows[k].to_numpy()).all(), f'key {k} differs'
    R = [x for x in feat.columns if x.startswith('regime_')]
    F = pd.concat([transform(rows), feat[R]], axis=1)
    if c['name'] == 'A+R placebo':
        prng = np.random.default_rng(11)
        grp = (rows.period + '|' + rows.asset + '|' + rows.side.astype(str)).to_numpy()
        src = np.arange(len(rows))
        for g in np.unique(grp):
            ix = np.flatnonzero(grp == g)
            src[ix] = ix[prng.permutation(len(ix))]
        F[R] = F[R].to_numpy()[src]
    if smoke:
        keep = core.smoke_filter(rows)
        rows, F = rows[keep].reset_index(drop=True), F[keep].reset_index(drop=True)
    return dict(rows=rows, F=F, R=R, st=core.Study(rows, draws=20 if smoke else 200))


def fit(env, c, smoke):
    t = c['meta']['target']
    y = env['rows'][t].to_numpy(float)
    preds, info = core.fit_hgb(env['st'], env['F'], sets(env['R'])[c['name']], y, CATEGORICAL, cap=150 if smoke else 600)
    return preds, info, {t: y}
