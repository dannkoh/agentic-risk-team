"""Smoke check: every smoke shard present, the check arm g1chk_q0.15 equals liquidation_policy/work/arms_main g1_q0.15
row for row (all numeric fields), every arm covers every episode of the shard. Exit 1 on failure.
python -B smoke_check.py TAG"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import os
import sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
tag = sys.argv[1]
files = sorted(glob.glob(f'{HERE}/work/smoke/arms_cgate_{tag}-*.parquet'))
assert len(files) >= 2, files
worst = 0.0
for f in files:
    sh = f.rsplit('-', 1)[1].replace('.parquet', '')
    a = pd.read_parquet(f)
    m = pd.read_parquet(f'{REPO_ROOT}/experiments/liquidation_policy/work/arms_main-{sh}.parquet')
    n_ep = (m.arm == 'R0').sum()
    assert (a.groupby('arm').size() == n_ep).all(), (sh, a.groupby('arm').size())
    x = a[a.arm == 'g1chk_q0.15'].set_index(['account', 'episode'])
    y = m[m.arm == 'g1_q0.15'].set_index(['account', 'episode']).reindex(x.index)
    num = [c for c in x.columns if x[c].dtype.kind in 'fib' and c in y.columns and c != 'seed']
    d = max(float(np.nanmax(np.abs(x[c].astype(float).to_numpy() - y[c].astype(float).to_numpy()))) if len(x) else 0.0 for c in num)
    assert y.destroyed.notna().all()
    worst = max(worst, d)
    print(sh, 'episodes', n_ep, 'arms', a.arm.nunique(), 'check-arm max abs diff', d, flush=True)
print('SMOKE', 'PASS' if worst == 0.0 else 'FAIL', worst, flush=True)
sys.exit(0 if worst == 0.0 else 1)
