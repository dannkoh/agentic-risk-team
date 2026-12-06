"""feature_families/crowding/evaluate.py: the crowding block over A and over A+S+T, and shuffled within period x asset x
side and within UTC day x asset x side. A, A+S+T and y_ep A are the hazard study's fits (same iterations and AUROC to every
printed digit), so they are not refitted. Scored on the experiment's own label only, so no new label meets the test quarter."""
import sys

import numpy as np
import pandas as pd

import core

sys.path.insert(0, core.HZ)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, transform  # noqa: E402

KEYS = ['account', 'episode', 'leg_id', 't_src']
SHUFFLES = ('A+crowding shuffled (period x asset x side)', 'A+crowding shuffled (day x asset x side)')
RUNS = [('y24', 'A+crowding'), ('y24', 'A+S+T+crowding'), ('y_ep', 'A+crowding')] + [('y24', s) for s in SHUFFLES]


def configs():
    return [dict(tag=f'{t}__{s.replace(" ", "_")}__hgb', meta=dict(target=t, features=s, model='hgb', embargo=False), name=s) for t, s in RUNS]


def load(smoke, c):
    rows = core.load_rows()
    fam = pd.read_parquet(f'{core.EXP}/feature_families/crowding/features.parquet')
    assert len(fam) == len(rows) and (fam[KEYS].to_numpy() == rows[KEYS].to_numpy()).all()
    B = [x for x in fam.columns if x.startswith('crowding_')]
    F = transform(rows)
    for x in B:
        F[x] = fam[x].to_numpy(float)
    F = F.replace([np.inf, -np.inf], np.nan)
    # one generator across the two shuffles, in the experiment's order: the second depends on the first
    day = rows.t_src.to_numpy() // 86_400_000
    prng = np.random.default_rng(11)
    Fx = F
    for name, keys in zip(SHUFFLES, ([rows.period.to_numpy(), rows.asset.to_numpy(), rows.side.to_numpy()],
                                     [day, rows.asset.to_numpy(), rows.side.to_numpy()])):
        g = pd.Series(np.arange(len(rows))).groupby(keys).indices
        src = np.arange(len(rows))
        for idx in g.values():
            src[idx] = idx[prng.permutation(len(idx))]
        if c['name'] == name:
            Fx = F.copy()
            Fx[B] = F[B].to_numpy()[src]
    if smoke:
        keep = core.smoke_filter(rows)
        rows, Fx = rows[keep].reset_index(drop=True), Fx[keep].reset_index(drop=True)
    return dict(rows=rows, F=Fx, B=B, st=core.Study(rows, draws=20 if smoke else 200))


def fit(env, c, smoke):
    t, s, B = c['meta']['target'], c['name'], env['B']
    cols = A_COLS + S_COLS + T_COLS + B if s == 'A+S+T+crowding' else A_COLS + B
    y = env['rows'][t].to_numpy(float)
    preds, info = core.fit_hgb(env['st'], env['F'], cols, y, CATEGORICAL, cap=150 if smoke else 600)
    return preds, info, {t: y}
