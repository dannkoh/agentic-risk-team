import sys
import numpy as np, pandas as pd
b = pd.read_parquet(sys.argv[1]); f = pd.read_parquet(sys.argv[2])
keep = ['account', 'episode', 'policy', 'reached', 'max_drawdown', 'exposure', 'increases', 'cut_orders', 'loss_usd']
d = pd.concat([b[keep], f[keep]])
base = d[d.policy == 'as_traded'].set_index(['account', 'episode'])
fb = d[d.policy == 'first_book'].set_index(['account', 'episode']).loc[base.index]
m = base.reached.to_numpy()
ceil = base.copy()
ceil.loc[m, fb.columns] = fb.loc[m, fb.columns].to_numpy()
ceil = ceil.reset_index().assign(policy='hindsight: first book, reaching eps only')
d = pd.concat([d, ceil])
n = base.groupby('account').size()
def q(x, w, p):
    o = np.argsort(x); c = np.cumsum(w[o]) / w.sum(); return float(x[o][np.searchsorted(c, p)])
E0 = base.exposure.sum(); I0 = base.increases.sum()
rows = []
for name, g in d.groupby('policy', sort=False):
    w = np.minimum(1.0, 10 / g['account'].map(n).to_numpy()); dd = g.max_drawdown.to_numpy()
    rows.append(dict(policy=name, reached=np.average(g.reached, weights=w), depth=np.average(np.maximum(dd - .1, 0), weights=w),
                     p99=q(dd, w, .99), loss_musd=g.loss_usd.sum() / 1e6, orders_cut=g.cut_orders.sum() / I0,
                     exposure_removed=1 - g.exposure.sum() / E0))
t = pd.DataFrame(rows).sort_values('orders_cut')
pd.set_option('display.width', 200)
print(t.round(4).to_string(index=False))
