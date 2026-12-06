import sys
import numpy as np, pandas as pd
d = pd.read_parquet(sys.argv[1])
base = d[d.policy == 'as_traded'].set_index(['account', 'episode'])
n = base.groupby('account').size()
w_of = lambda f: np.minimum(1.0, 10 / f['account'].map(n).to_numpy())

def q(x, w, p):
    o = np.argsort(x); c = np.cumsum(w[o]) / w.sum(); return float(x[o][np.searchsorted(c, p)])

print('episodes', len(base), 'traders', len(n), 'multi-decision episodes', round(float(np.average(base.decisions > 1, weights=w_of(base.reset_index()))), 3))
rows = []
for name, g in d.groupby('policy', sort=False):
    w = w_of(g); dd = g.max_drawdown.to_numpy()
    rows.append(dict(policy=name, reached=np.average(g.reached, weights=w), depth=np.average(np.maximum(dd - .1, 0), weights=w),
                     p90=q(dd, w, .9), p99=q(dd, w, .99), exch_liq=np.average(g.forced, weights=w),
                     loss_usd_total=g.loss_usd.sum() / 1e6, exposure_vs_traded=g.exposure.sum(),
                     orders_cut=g.cut_orders.sum() / max(1, g.increases.sum())))
t = pd.DataFrame(rows)
t['exposure_vs_traded'] = 1 - t.exposure_vs_traded / t.exposure_vs_traded.iloc[0]
pd.set_option('display.width', 200)
print(t.round(4).to_string(index=False))

b = base.reset_index(); w = w_of(b)
fb = d[d.policy == 'first_book'].set_index(['account', 'episode']).loc[base.index].reset_index()
print('\nreached as traded, by number of decisions in the episode (weighted share of all line reaches):')
for lo, hi in ((1, 1), (2, 3), (4, 10), (11, 10**9)):
    m = (b.decisions >= lo) & (b.decisions <= hi)
    print(f'  {lo}-{hi}: episodes {np.average(m, weights=w):.3f}  share of reaches {w[m & b.reached] .sum() / w[b.reached].sum():.3f}'
          f'  reach rate {np.average(b.reached[m], weights=w[m]):.3f}')
gone = b.reached & ~fb.reached
print('as-traded reaches removed by first_book:', round(w[gone].sum() / w[b.reached].sum(), 3),
      ' depth removed:', round(1 - np.average(np.maximum(fb.max_drawdown - .1, 0), weights=w) / np.average(np.maximum(b.max_drawdown - .1, 0), weights=w), 3))
print('\ncold start: share of as-traded line reaches by earlier episodes of the account (all periods):')
for lo, hi in ((0, 0), (1, 2), (3, 9), (10, 10**9)):
    m = (b.prior >= lo) & (b.prior <= hi)
    print(f'  prior {lo}-{hi}: episodes {np.average(m, weights=w):.3f}  share of reaches {w[m & b.reached].sum() / w[b.reached].sum():.3f}  reach rate {np.average(b.reached[m], weights=w[m]):.3f}')
