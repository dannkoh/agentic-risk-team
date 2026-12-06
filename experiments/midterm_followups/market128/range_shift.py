"""Diagnostic: share of test decisions whose market value lies outside the training rows' [0.5%, 99.5%] range
(the logistic's clip range, fit_prep), per market column and family. Writes range_shift.csv."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['period', 'asset'])
mf = pd.read_parquet(f'{HERE}/work/market_features.parquet')
fam = {c: f for f, cs in json.load(open(f'{HERE}/work/feature_meta.json'))['families'].items() for c in cs}
tr, te = (rows.period == 'train').to_numpy(), (rows.period == 'test').to_numpy()
out = []
for c in [c for c in mf.columns if c.startswith('m_')]:
    x = mf[c].to_numpy(float)
    lo, hi = np.nanpercentile(x[tr], [0.5, 99.5])
    v = x[te]
    out.append(dict(column=c[2:], family=fam[c[2:]], test_share_outside_train_clip=float(np.mean((v < lo) | (v > hi))),
                    test_share_above=float(np.mean(v > hi)), test_share_below=float(np.mean(v < lo))))
d = pd.DataFrame(out).sort_values('test_share_outside_train_clip', ascending=False)
d.to_csv(f'{HERE}/range_shift.csv', index=False)
print(d.head(25).to_string(index=False))
print(d.groupby('family').test_share_outside_train_clip.agg(['mean', 'max', lambda s: int((s > 0.25).sum())]).to_string())
print('columns with >25% of test rows outside the training clip range:', int((d.test_share_outside_train_clip > 0.25).sum()))
