"""Verifier: compare the 10-shard re-run (verify/work) with the builder's stored outputs (work), row for row."""
import glob, os, pickle, sys
import numpy as np
import pandas as pd
stage = sys.argv[1]
res = {}
for p in sorted(glob.glob(f'verify/work/arms_{stage}-*.parquet')):
    name = os.path.basename(p)
    a = pd.read_parquet(p)
    b = pd.read_parquet(f'work/{name}')
    k = ['account', 'episode', 'arm', 'seed']
    a, b = a.sort_values(k).reset_index(drop=True), b.sort_values(k).reset_index(drop=True)
    assert len(a) == len(b) and (a[k].values == b[k].values).all(), name
    num = [c for c in a.columns if c not in k and pd.api.types.is_numeric_dtype(a[c])]
    mx = 0.0
    worst = None
    for c in num:
        x, y = a[c].to_numpy(float), b[c].to_numpy(float)
        both = np.isnan(x) & np.isnan(y)
        d = np.where(both, 0.0, np.abs(x - y))
        d = np.nan_to_num(d, nan=np.inf)
        if d.max() > mx:
            mx, worst = d.max(), c
    res[name] = (len(a), a.arm.nunique(), mx, worst)
    print(name, len(a), 'rows', a.arm.nunique(), 'arms', 'max abs diff', mx, worst)
if stage == 'main':
    for p in sorted(glob.glob('verify/work/kept-*.pkl')):
        A, B = pickle.load(open(p, 'rb')), pickle.load(open(p.replace('verify/work', 'work'), 'rb'))
        same = A.keys() == B.keys() and all(A[k] == B[k] for k in A)
        print(os.path.basename(p), 'kept identical', same)
    for p in sorted(glob.glob('verify/work/probe-*.parquet')):
        A, B = pd.read_parquet(p), pd.read_parquet(p.replace('verify/work', 'work'))
        print(os.path.basename(p), 'probe identical', A.equals(B))
