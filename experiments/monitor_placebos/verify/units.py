"""Verifier: is the 'sold x capital' unit driven by a few episodes? Concentration of monitor-sold notional / capital and a
pooled version (sum w*sold / sum w*capital)."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
meta = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/base/meta-*.parquet')], ignore_index=True)
n = meta.groupby('account').size(); meta['w'] = np.minimum(1, 10 / meta.account.map(n))
def arm(phase, a):
    d = pd.concat([pd.read_parquet(p, filters=[('arm', '=', a)]) for p in glob.glob(f'{HERE}/parts/{phase}/shard-*.parquet')])
    return d.merge(meta[['account', 'episode', 'w']], on=['account', 'episode'])
for ph, a in (('base', 'cppi_g5_T120'), ('random', 'random_g5x1_s0'), ('random', 'random_g5x4_s0'), ('main', 'const_q0.97'),
              ('main', 'const_q0.99'), ('main', 'size_m1')):
    d = arm(ph, a); r = (d.monitor_cut / d.capital).to_numpy(); w = d.w.to_numpy()
    o = np.argsort(-r); c = np.cumsum((w * r)[o]) / (w * r).sum(); top = np.searchsorted(np.cumsum(w[o]) / w.sum(), 0.01)
    print(f'{a:16s} mean {np.average(r, weights=w):.3f}  pooled {(w * d.monitor_cut).sum() / (w * d.capital).sum():.3f}  '
          f'top1% episodes carry {100 * c[top]:.0f}%  p99 ratio {np.quantile(r, 0.99):.2f} max {r.max():.1f}  '
          f'mean capped at 5 {np.average(np.minimum(r, 5), weights=w):.3f}')
