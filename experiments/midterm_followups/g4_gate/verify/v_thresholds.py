"""Verifier: recompute G4 thresholds from training rows only with HazardModel.predict (not g4lib) and my own weighted
quantile; also check the stored logistic was fitted on training-period rows (n_samples vs train rows)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import sys

import numpy as np
import pandas as pd

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HZ)
from hazard_model import HazardModel, ARITH_RAW, STATE_RAW, TRAIT_RAW  # noqa: E402

SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
hm = HazardModel()
tr = pd.read_parquet(f'{HZ}/work/rows_train.parquet')
out = dict(rows=len(tr), start_max=str(pd.Timestamp(tr.start_ms.max(), unit='ms', tz='UTC')),
           all_before_split=bool((tr.start_ms < SPLIT).all()), periods=tr.period.value_counts().to_dict() if 'period' in tr else None)
p = hm.predict(tr[ARITH_RAW + STATE_RAW + TRAIT_RAW], features='A+S+T', model='logistic')
w = tr.w.to_numpy(float)


def my_wq(x, w, q):
    o = np.argsort(x, kind='mergesort')
    xs, cw = x[o], np.cumsum(w[o])
    i = int(np.flatnonzero(cw >= q * w.sum() - 1e-12 * w.sum())[0]) if (cw >= q * w.sum()).any() else len(x) - 1
    # first index whose cumulative share reaches q (same rule as searchsorted-left on the normalized cumsum)
    j = int(np.searchsorted(cw / w.sum(), q))
    return float(xs[min(j, len(x) - 1)]), float(xs[i])


TH = json.load(open(REPO_ROOT + '/experiments/midterm_followups/g4_gate/work/thresholds_g4.json'))['thresholds']['g4']
res = {}
for q in [0.03, 0.06, 0.10, 0.15, 0.22, 0.30, 0.45, 0.60]:
    a, b = my_wq(p, w, 1 - q)
    res[str(q)] = dict(mine=a, mine_alt=b, stored=TH[str(q)], diff=a - TH[str(q)],
                       train_share_above=float(w[p > a].sum() / w.sum()))
out['thresholds'] = res
m = hm.bundle['models'][('y24', 'A+S+T', 'logistic')]
out['model'] = repr(m['model'])
out['model_n_features'] = int(m['model'].coef_.shape[1])
out['bundle_keys'] = [k for k in hm.bundle if k != 'models']
for k in out['bundle_keys']:
    v = hm.bundle[k]
    if isinstance(v, (str, int, float, dict)) and len(str(v)) < 600:
        out[f'bundle_{k}'] = v
json.dump(out, open(REPO_ROOT + '/experiments/midterm_followups/g4_gate/verify/v_thresholds.json', 'w'), indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
