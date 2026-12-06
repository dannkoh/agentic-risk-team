import sys, numpy as np, pandas as pd
a = pd.read_parquet(sys.argv[1]); b = pd.read_parquet(sys.argv[2])
k = ['account', 'episode', 'convention', 'policy']
m = a.merge(b, on=k, suffixes=('_a', '_b'))
print('rows a', len(a), 'rows b', len(b), 'merged', len(m))
for c in [c for c in a.columns if c not in k and c in b.columns]:
    x, y = m[c + '_a'], m[c + '_b']
    if x.dtype.kind in 'fi' and y.dtype.kind in 'fi':
        diff = np.abs(x.astype(float) - y.astype(float))
        rel = diff / np.maximum(np.abs(y.astype(float)), 1.0)
        print(f'{c:16s} n_diff={int((diff > 0).sum()):7d} max_abs={diff.max():.3g} max_rel={rel.max():.3g}')
    else:
        print(f'{c:16s} n_diff={int((x != y).sum()):7d}')
