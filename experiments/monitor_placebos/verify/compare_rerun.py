"""Verifier: compare verify/rerun rows (builder code re-run) with the stored parts rows, field by field."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
new = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/verify/rerun/shard-*.parquet'))])
tags = sorted({os.path.basename(p)[6:11] for p in glob.glob(f'{HERE}/verify/rerun/shard-*.parquet')})
old = []
for ph in ('base', 'random', 'main', 'matched', 'event'):
    for t in tags:
        d = pd.read_parquet(f'{HERE}/parts/{ph}/shard-{t}.parquet'); old.append(d[d.arm.isin(new.arm.unique())])
old = pd.concat(old)
m = new.merge(old, on=['account', 'episode', 'arm'], suffixes=('_new', '_old'), how='outer', indicator=True)
print('rows new', len(new), 'old', len(old), m._merge.value_counts().to_dict())
fields = [c[:-4] for c in m.columns if c.endswith('_new')]
for a, g in m.groupby('arm'):
    bad = {}
    for f in fields:
        x, y = g[f + '_new'], g[f + '_old']
        if x.dtype.kind in 'fc':
            ne = ~(np.isclose(x.astype(float), y.astype(float), rtol=1e-12, atol=1e-9) | (x.isna() & y.isna()))
        else:
            ne = ~((x == y) | (x.isna() & y.isna()))
        if ne.sum():
            bad[f] = int(ne.sum())
    print(f'{a:16s} episodes {len(g)}  mismatching fields: {bad if bad else "none"}')
