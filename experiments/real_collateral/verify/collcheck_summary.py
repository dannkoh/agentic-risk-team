"""Verifier: the independent collateral / declared-or-collateral stop at phi = 50% against the builder's coll_50 / both_50."""
import glob
import numpy as np
import pandas as pd

ind = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob('verify/work/indep-*.parquet'))], ignore_index=True)
cc = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob('verify/work/collcheck-*.parquet'))], ignore_index=True)
arms = pd.concat([pd.read_parquet(p) for s in 'bc' for p in sorted(glob.glob(f'work/arms_{s}-*.parquet'))], ignore_index=True)
d = ind.merge(cc, on=['account', 'episode', 'n_liq'])
d['w'] = np.minimum(1.0, 10 / d.groupby('account').account.transform('size'))
w = d.w.to_numpy(); D0 = d.destroyed_at.to_numpy(); nl = d.n_liq.to_numpy().astype(float)
for arm, b in (('coll', 'coll_50'), ('both', 'both_50')):
    x = d.merge(arms[arms.arm == b][['account', 'episode', 'stopped_ms']].rename(columns={'stopped_ms': 'b_stop'}), on=['account', 'episode'])
    same = (x[f'{arm}_stopped'].fillna(-1) == x.b_stop.fillna(-1)).to_numpy()
    print(f'{arm} 50% (mine): destroyed {w @ d[f"{arm}_destroyed"] / (w @ D0):.3f} of as traded; liquidations avoided {w @ d[f"{arm}_avoided"] / (w @ nl):.3f}; '
          f'orders cut {w @ d[f"{arm}_cut"] / (w @ d[f"{arm}_inc"]):.3f}; stopped {np.average(d[f"{arm}_stopped"].notna(), weights=w):.3f}; '
          f'stop minute identical to builder {np.average(same, weights=w):.4f} (unweighted {same.mean():.4f})')
