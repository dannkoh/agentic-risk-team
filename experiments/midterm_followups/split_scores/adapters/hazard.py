"""liquidation_hazard/fit_models.py: y24, y_ep, y_half on A, A+S, A+S+T with logistic and trees, plus the one-input
recalibrated barrier probability, and the fixed-position label fitted directly (market128's y_frozen24 fits). Models
fitted on y24 are also scored on the fixed-position label, as the paper's model table does. embargo=True reproduces
fit_models.py embargo: training episodes that end after 2024-09-30 are dropped."""
import os
import sys

import core

sys.path.insert(0, core.HZ)
from hazard_model import CATEGORICAL, SETS, fit_prep, lr_design, transform  # noqa: E402

EMBARGO = False
TARGETS = ('y24', 'y_ep', 'y_half', 'y_frozen24')


def configs():
    out = []
    for t in TARGETS:
        meta = dict(target=t, features='arith_cal', model='logistic', embargo=EMBARGO)
        out.append(dict(tag=f'{t}__arith_cal__logistic', meta=meta, cols=['logit_p_arith']))
        for s, cols in SETS.items():
            for m in ('logistic', 'hgb'):
                out.append(dict(tag=f'{t}__{s}__{m}', meta=dict(target=t, features=s, model=m, embargo=EMBARGO), cols=cols))
    return out


def load(smoke, c):
    rows = core.load_rows()
    if smoke:
        rows = rows[core.smoke_filter(rows)].reset_index(drop=True)
    return dict(rows=rows, F=transform(rows), st=core.Study(rows, embargo=EMBARGO, draws=20 if smoke else 200))


def fit(env, c, smoke):
    rows, F, st, m = env['rows'], env['F'], env['st'], c['meta']
    y = rows[m['target']].to_numpy(float)
    ts = not EMBARGO
    if m['model'] == 'hgb':
        preds, info = core.fit_hgb(st, F, c['cols'], y, CATEGORICAL, cap=150 if smoke else 600, time_split=ts)
    else:
        preds, info = core.fit_lr(st, F, c['cols'], y, fit_prep, lr_design, time_split=ts)
    targets = {m['target']: y}
    if m['target'] == 'y24':
        targets['y_frozen24'] = rows.y_frozen24.to_numpy(float)
    return preds, info, targets
