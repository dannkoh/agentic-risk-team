"""Verifier: per-episode comparison of verify/independent_replay.py output with the builder's parts/.

Usage: python -B verify/compare.py VERIFY_PARQUET parts
"""
import glob
import sys

import numpy as np
import pandas as pd

v = pd.read_parquet(sys.argv[1])
cols = ['account', 'episode', 'arm', 'reached', 'max_dd', 'final_equity', 'exposure', 'removed_within', 'stops',
        'cut_orders', 'increases', 'monitor_cut', 'ends_above0', 'capital']
b = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob(f'{sys.argv[2]}/arms-*.parquet'))])
b = b[~b.arm.str.startswith('base_')]
key = ['account', 'episode', 'arm']
m = v.merge(b, on=key, how='left', validate='one_to_one')
assert m['max_dd_y'].notna().all() if 'max_dd_y' in m else m['max_dd'].notna().all()
pairs = [('reached_x', 'reached_y'), ('max_dd_x', 'max_dd_y'), ('final', 'final_equity'), ('exposure_x', 'exposure_y'),
         ('within', 'removed_within'), ('stops_x', 'stops_y'), ('cut', 'cut_orders'), ('inc', 'increases'),
         ('mon', 'monitor_cut')]
print('episodes', m[['account', 'episode']].drop_duplicates().shape[0])
for arm, g in m.groupby('arm'):
    out = []
    for a, c in pairs:
        x, y = g[a].astype(float).to_numpy(), g[c].astype(float).to_numpy()
        tol = 1e-9 * np.maximum(1, np.abs(y)) if a not in ('within',) else 1e-6 * np.maximum(1, g['exposure_y'].abs().to_numpy())
        bad = ~((np.abs(x - y) <= tol) | (np.isnan(x) & np.isnan(y)))
        out.append(f'{c}:{bad.sum()}')
    print(f'{arm:>22}', ' '.join(out))
# exposure reconstruction check
print('gsum vs exposure, worst rel err (non-forced):',
      float((np.abs(v.gsum - v.exposure) / np.maximum(v.exposure, 1e-9))[~v.forced].max()))
t = m[m.arm == 'as_traded']
x, y = t.ends_above.astype(float), t.ends_above0.astype(float)
print('ends_above mismatches', int((x != y).sum()), 'of', len(t))
