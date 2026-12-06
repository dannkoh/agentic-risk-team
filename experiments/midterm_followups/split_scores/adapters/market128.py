"""market128/fit.py: the 128 shared market features and their shuffled copies, on y24 and the fixed-position label.
Logistic fits match the published scores only at the published thread setting, OPENBLAS_NUM_THREADS=4, so out/ holds that version
(tools/rerun_m128_blas4.sh); job_core.sbatch sets 1 and would give other values. Trees do not depend on this. See reproduction.md."""
import sys

import numpy as np

import core

sys.path.insert(0, f'{core.EXP}/midterm_followups/market128')
from m128_common import CATEGORICAL, fit_prep, load as m_load, lr_design, sets  # noqa: E402

TARGETS = ('y24', 'y_frozen24')
NAMES = ('A+M', 'A+M placebo', 'A+M placebo (period x asset)', 'A+Mv', 'A+S+T+M', 'A+S+T+M placebo')


def configs():
    return [dict(tag=f'{t}__{s.replace(" ", "_")}__{m}', meta=dict(target=t, features=s, model=m, embargo=False), name=s)
            for t in TARGETS for s in NAMES for m in ('logistic', 'hgb')]


def load(smoke, c):
    d = m_load(smoke)
    st = core.Study(d['rows'], draws=20 if smoke else 200)
    assert np.array_equal(st.is_val, d['is_val']) and np.array_equal(st.te_idx, d['te_idx'])
    return dict(d=d, st=st)


def fit(env, c, smoke):
    d, st, m = env['d'], env['st'], c['meta']
    y = d['rows'][m['target']].to_numpy(float)
    cols, fr = sets(d)[c['name']]
    F = {'F': d['F'], 'F_pl': d['F_pl'], 'F_pa': d['F_pa']}[fr]
    if m['model'] == 'hgb':
        preds, info = core.fit_hgb(st, F, cols, y, CATEGORICAL, cap=150 if smoke else 600)
    else:
        preds, info = core.fit_lr(st, F, cols, y, fit_prep, lr_design)
    return preds, info, {m['target']: y}
