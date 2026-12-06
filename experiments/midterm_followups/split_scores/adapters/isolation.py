"""liquidation_isolation/t4_placebo.py, the refits: A+S+T on y24 with the S+T block of the training rows shuffled within
formula decile x day, trees for seeds 0, 1, 2 and logistic for seed 0. Test rows keep their own S+T. Iterations and C are
chosen on the shuffled validation rows, and the train, validation and time-split scores here are on shuffled rows too."""
import sys

import numpy as np

import core

sys.path.insert(0, f'{core.EXP}/liquidation_isolation')
from iso_common import CATEGORICAL, S_COLS, SETS, T_COLS, first_passage_rank, fit_prep, lr_design, transform, weighted_bins  # noqa: E402

ST = S_COLS + T_COLS
RUNS = [('hgb', 0), ('logistic', 0), ('hgb', 1), ('hgb', 2)]


def configs():
    return [dict(tag=f'y24__A+S+T_placebo__{m}_seed{s}', meta=dict(target='y24', features='A+S+T placebo', model=f'{m}_seed{s}', embargo=False), kind=m, seed=s)
            for m, s in RUNS]


def shuffle_within(F, rows, idx, cols, seed):
    w, day = rows.w.to_numpy(), rows.t_dec.to_numpy() // 86_400_000
    cell = weighted_bins(first_passage_rank(rows.iloc[idx]), w[idx], 10) * 1000 + (day[idx] - day.min())
    rnd = np.random.default_rng(seed).random(len(idx))
    a = idx[np.lexsort((np.arange(len(idx)), cell))]
    b = idx[np.lexsort((rnd, cell))]
    G = F.copy()
    G.loc[G.index[a], cols] = F[cols].to_numpy()[b]
    return G


def load(smoke, c):
    rows = core.load_rows()
    tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
    Fs = shuffle_within(transform(rows), rows, tr_idx, ST, 1000 + c['seed'])
    if smoke:
        keep = core.smoke_filter(rows)
        rows, Fs = rows[keep].reset_index(drop=True), Fs[keep].reset_index(drop=True)
    return dict(rows=rows, F=Fs, st=core.Study(rows, draws=20 if smoke else 200))


def fit(env, c, smoke):
    y = env['rows'].y24.to_numpy(float)
    if c['kind'] == 'hgb':
        preds, info = core.fit_hgb(env['st'], env['F'], SETS['A+S+T'], y, CATEGORICAL, cap=150 if smoke else 600)
    else:
        preds, info = core.fit_lr(env['st'], env['F'], SETS['A+S+T'], y, fit_prep, lr_design)
    return preds, info, {'y24': y}
