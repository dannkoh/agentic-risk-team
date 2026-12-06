"""Verifier: share of acted reviews (trader-capped) that fall in episodes reaching the line under the stop alone."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
meta = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/base/meta-*.parquet')], ignore_index=True)
n = meta.groupby('account').size(); meta['w'] = np.minimum(1, 10 / meta.account.map(n))
def arm(phase, a):
    return pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'arm', 'reached', 'acted', 'reviews'], filters=[('arm', '=', a)])
                      for p in glob.glob(f'{HERE}/parts/{phase}/shard-*.parquet')]).merge(meta[['account', 'episode', 'w']], on=['account', 'episode'])
bad = arm('base', 'stop')[['account', 'episode', 'reached']].rename(columns={'reached': 'bad'})
for ph, a in (('base', 'cppi_g5_T120'), ('random', 'random_g5x1_s0'), ('random', 'random_g5x1_s11'), ('main', 'size_m1'),
              ('main', 'cushion_M50'), ('event', 'cppi_g5_T5')):
    d = arm(ph, a).merge(bad, on=['account', 'episode'])
    print(f'{a:16s} acted share in stop-reaching episodes {100 * (d.w * d.acted * d.bad).sum() / (d.w * d.acted).sum():.1f}%  '
          f'held-book reviews share {100 * (d.w * d.reviews * d.bad).sum() / (d.w * d.reviews).sum():.1f}%  '
          f'acted/review rate {100 * (d.w * d.acted).sum() / (d.w * d.reviews).sum():.3f}%')
