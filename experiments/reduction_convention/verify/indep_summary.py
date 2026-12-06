"""Independent recomputation of key numbers from rows.parquet (own weights, own quantile, own bootstrap via trader sums)."""
import sys, numpy as np, pandas as pd
d = pd.read_parquet(sys.argv[1])
d['reached'] = d.reached.astype(float)
n = d[(d.convention=='fraction')&(d.policy=='as_traded')].groupby('account').size()
d['w'] = np.minimum(1.0, 10.0 / d.account.map(n))
d['depth'] = (d.max_drawdown - 0.10).clip(lower=0)

def wq(x, w, q):
    o = np.argsort(x, kind='mergesort'); c = np.cumsum(w[o]); c = c / c[-1]
    return x[o][min(np.searchsorted(c, q), len(x)-1)]

rows = []
for (c, p), g in d.groupby(['convention','policy']):
    w = g.w.to_numpy()
    rows.append(dict(conv=c, arm=p, reached=np.average(g.reached, weights=w), depth=np.average(g.depth, weights=w),
                     p90=wq(g.max_drawdown.to_numpy(), w, .9), p99=wq(g.max_drawdown.to_numpy(), w, .99),
                     usd=(w*g.loss_usd).sum()/1e6, cut=(w*g.cut_orders).sum()/(w*g.increases).sum(),
                     ret=np.average(g.ret, weights=w)))
L = pd.DataFrame(rows).set_index(['arm','conv'])
pd.set_option('display.width', 250)
print((L*[100,100,100,100,1,100,100]).round(3).to_string())
# paired diffs notional - fraction
D = (L.xs('notional', level='conv') - L.xs('fraction', level='conv'))
print('\nnotional - fraction (pp; usd $M)')
print((D*[100,100,100,100,1,100,100]).round(3).to_string())
# own bootstrap for stop+gross_1x reach diff and no_loss_adds orders cut diff: trader-level sums
rng = np.random.default_rng(12345)
traders = np.sort(d.account.unique()); T = len(traders)
def tsum(c, p, col):
    g = d[(d.convention==c)&(d.policy==p)]
    return (g.w*g[col]).groupby(g.account).sum().reindex(traders).to_numpy()
W = (d[(d.convention=='fraction')&(d.policy=='as_traded')].groupby('account').w.sum()).reindex(traders).to_numpy()
draws = [np.bincount(rng.integers(0, T, T), minlength=T) for _ in range(200)]
for p in ['stop+gross_1x', 'gross_1x', 'first_book']:
    a, b = tsum('notional', p, 'reached'), tsum('fraction', p, 'reached')
    s = [(m@a - m@b)/(m@W) for m in draws]
    print(p, 'reach diff pp', round(100*(a.sum()-b.sum())/W.sum(), 4), np.round(100*np.percentile(s, [2.5, 97.5]), 3))
for p in ['no_loss_adds', 'gross_1x']:
    ca, ia = tsum('notional', p, 'cut_orders'), tsum('notional', p, 'increases')
    cb, ib = tsum('fraction', p, 'cut_orders'), tsum('fraction', p, 'increases')
    s = [(m@ca)/(m@ia) - (m@cb)/(m@ib) for m in draws]
    print(p, 'orders cut diff pp', round(100*(ca.sum()/ia.sum()-cb.sum()/ib.sum()), 3), np.round(100*np.percentile(s, [2.5, 97.5]), 3))
