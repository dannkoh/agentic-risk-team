"""Verifier: where do the episodes a monitor 'keeps off the line' end up? Max drawdown, under the monitor, of episodes that
reach the line under the stop alone but not under the monitor (trader-capped shares)."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
meta = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/base/meta-*.parquet')], ignore_index=True)
n = meta.groupby('account').size(); meta['w'] = np.minimum(1, 10 / meta.account.map(n))
def arm(phase, a):
    d = pd.concat([pd.read_parquet(p, filters=[('arm', '=', a)]) for p in glob.glob(f'{HERE}/parts/{phase}/shard-*.parquet')])
    return d.merge(meta[['account', 'episode', 'w']], on=['account', 'episode']).set_index(['account', 'episode']).sort_index()
stop = arm('base', 'stop')
bins = [0, 0.05, 0.07, 0.08, 0.09, 0.095, 0.0999, 1]
for ph, a in (('base', 'cppi_g5_T120'), ('random', 'random_g5x1_s0'), ('main', 'const_q0.97'), ('main', 'size_m1'),
              ('main', 'cushion_M50'), ('event', 'cppi_g5_T5')):
    d = arm(ph, a).reindex(stop.index)
    saved = stop.reached & ~d.reached
    newly = ~stop.reached & d.reached
    w = d.w[saved]
    h = pd.cut(d.max_drawdown[saved], bins, right=False)
    dist = (w.groupby(h, observed=False).sum() / w.sum() * 100).round(1)
    print(f'{a}: saved {100 * (d.w * saved).sum() / d.w.sum():.2f}% of episodes, newly reached {100 * (d.w * newly).sum() / d.w.sum():.2f}%; '
          f'monitor max dd of saved: median {np.median(d.max_drawdown[saved]):.4f};', dict(zip([str(x) for x in dist.index], dist.values)))
