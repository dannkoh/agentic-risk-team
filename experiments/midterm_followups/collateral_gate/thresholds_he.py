"""Thresholds of GH (y_half HGB A+S+T) and GE (G1 probability x coll), fixed from the training rows only:
weighted quantile (weights w) of each score on liquidation_hazard/work/rows_train.parquet at 1 - q, q in CUT_LEVELS
(thresholds.py's rule). Also recomputes G1's thresholds as a check against liquidation_policy/work/thresholds.json, and
checks GH's fast-transform score against HazardModel.predict on the test rows.

python -B thresholds_he.py -> work/thresholds_he.json
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cg_lib as cg                                                     # noqa: E402
from hazard_model import ARITH_RAW, STATE_RAW, TRAIT_RAW               # noqa: E402

pl = cg.pl
pc_hm = pl.HazardModel()
sc = pl.Scorers(pc_hm)
half = pc_hm.bundle['models'][('y_half', 'A+S+T', 'hgb')]
raw_cols = ARITH_RAW + STATE_RAW + TRAIT_RAW
rt = pd.read_parquet(f'{pl.HAZ_DIR}/work/rows_train.parquet')
d = {c: rt[c].to_numpy(float) for c in raw_cols}
X = pl.fast_transform(d)
w = rt.w.to_numpy()
g1 = sc.g1(X, d)
s = {'gh': half.predict_proba(X)[:, 1], 'ge': g1 * cg.at_stake(d), 'g1': g1}
th = {n: {q: cg.wquantile(v, w, 1 - float(q)) for q in cg.LEVELS} for n, v in s.items()}
b = json.load(open(f'{pl.WORK}/thresholds.json'))['thresholds']['g1']
chk = dict(g1_vs_builder_thresholds_maxabs=max(abs(th['g1'][q] - b[q]) for q in cg.LEVELS))
te = pd.read_parquet(f'{pl.HAZ_DIR}/work/rows_test.parquet')
dt = {c: te[c].to_numpy(float) for c in raw_cols}
chk['gh_fast_vs_predict_test_maxabs'] = float(np.abs(half.predict_proba(pl.fast_transform(dt))[:, 1]
                                                     - pc_hm.predict(te[raw_cols], features='A+S+T', model='hgb', target='y_half')).max())
chk['train_rows'] = int(len(rt))
chk['train_start_max'] = str(pd.Timestamp(rt.start_ms.max(), unit='ms', tz='UTC'))
chk['coll_train_min'] = float(rt.coll.min())
out = dict(cut_levels=cg.CUT_LEVELS, source='liquidation_hazard/work/rows_train.parquet (episodes starting 2024-07-01..2024-09-30), weighted by w',
           thresholds={'gh': th['gh'], 'ge': th['ge']}, g1_recomputed=th['g1'], checks=chk)
json.dump(out, open(f'{cg.WORK}/thresholds_he.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
