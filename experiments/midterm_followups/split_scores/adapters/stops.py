"""liquidation_stops/fit_models.py: the resting-order block O, on the same rows and split as hazard."""
import sys

import core

sys.path.insert(0, f'{core.EXP}/liquidation_stops')
from stops_model import CATEGORICAL, SETS, fit_prep, lr_design, transform  # noqa: E402

TARGETS = ('y24', 'y_ep', 'y_half')
NEW = ('A+S+T+O', 'A+O')


def configs():
    return [dict(tag=f'{t}__{s}__{m}', meta=dict(target=t, features=s, model=m, embargo=False), cols=SETS[s])
            for t in TARGETS for s in NEW for m in ('logistic', 'hgb')]


def load(smoke, c):
    rows = core.load_rows(f'{core.EXP}/liquidation_stops/work/rows.parquet')
    if smoke:
        rows = rows[core.smoke_filter(rows)].reset_index(drop=True)
    return dict(rows=rows, F=transform(rows), st=core.Study(rows, draws=20 if smoke else 200))


def fit(env, c, smoke):
    rows, F, st, m = env['rows'], env['F'], env['st'], c['meta']
    y = rows[m['target']].to_numpy(float)
    if m['model'] == 'hgb':
        preds, info = core.fit_hgb(st, F, c['cols'], y, CATEGORICAL, cap=150 if smoke else 600)
    else:
        preds, info = core.fit_lr(st, F, c['cols'], y, fit_prep, lr_design)
    targets = {m['target']: y}
    if m['target'] == 'y24':
        targets['y_frozen24'] = rows.y_frozen24.to_numpy(float)
    return preds, info, targets
