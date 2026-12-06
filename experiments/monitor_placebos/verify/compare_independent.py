"""Verifier: independent implementation (verify/independent) against the builder's stored rows on the same 12 shards."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ind = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/verify/independent/shard-*.parquet'))])
tags = sorted({os.path.basename(p)[6:11] for p in glob.glob(f'{HERE}/verify/independent/shard-*.parquet')})
old = pd.concat([pd.read_parquet(f'{HERE}/parts/{ph}/shard-{t}.parquet') for ph in ('base', 'random', 'main', 'matched', 'event') for t in tags])
meta = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/base/meta-*.parquet')], ignore_index=True)
n = meta.groupby('account').size(); meta['w'] = np.minimum(1, 10 / meta.account.map(n))   # full-period trader cap
for a in ('stop', 'cppi_g5_T120', 'cppi_g5_T5', 'cppi_g5_T1124', 'size_m1'):
    m = ind[ind.arm == a].merge(old[old.arm == a], on=['account', 'episode'], suffixes=('_i', '_b'))
    out = {f: int((~np.isclose(m[f + '_i'].astype(float), m[f + '_b'].astype(float), rtol=1e-9, atol=1e-7)).sum())
           for f in ('reached', 'max_drawdown', 'monitor_cut', 'reviews', 'exposure', 'ret', 'cut_orders')}
    print(f'{a:14s} episodes {len(m)}; differing episodes per field: {out}')
def wmean(d, col):
    d = d.merge(meta[['account', 'episode', 'w']], on=['account', 'episode']); return float(np.average(d[col].astype(float), weights=d.w))
c = wmean(ind[ind.arm == 'cppi_g5_T120'], 'reached')
mine = [wmean(g, 'reached') for _, g in ind[ind.arm.str.startswith('myrandom')].groupby('arm')]
theirs = [wmean(g, 'reached') for _, g in old[old.arm.str.startswith('random_g5x1_')].groupby('arm')]
print(f'12-shard subset: CPPI g5 reached {100 * c:.2f}%; my random (10 seeds, own RNG) {100 * np.mean(mine):.2f}% '
      f'[{100 * min(mine):.2f}-{100 * max(mine):.2f}] -> gap {100 * (c - np.mean(mine)):+.2f} pp; builder random (20 seeds) '
      f'{100 * np.mean(theirs):.2f}% -> gap {100 * (c - np.mean(theirs)):+.2f} pp')
d9 = lambda g: wmean(g.assign(x=g.max_drawdown >= 0.09), 'x')
print(f'dd>=9%: CPPI {100 * d9(ind[ind.arm == "cppi_g5_T120"]):.2f}%, my random {100 * np.mean([d9(g) for _, g in ind[ind.arm.str.startswith("myrandom")].groupby("arm")]):.2f}%')
