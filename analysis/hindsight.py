"""Each rule applied only to the episodes that reach the line as traded: the most perfect episode-level targeting could buy."""
import sys
import numpy as np, pandas as pd
b = pd.read_parquet(sys.argv[1]); f = pd.read_parquet(sys.argv[2])
keep = ['account', 'episode', 'policy', 'reached', 'max_drawdown', 'exposure', 'increases', 'cut_orders', 'loss_usd']
d = pd.concat([b[keep], f[keep]])
base = d[d.policy == 'as_traded'].set_index(['account', 'episode']).drop(columns='policy')
m = base.reached.to_numpy()
n = base.groupby('account').size()
w = np.minimum(1.0, 10 / base.index.get_level_values(0).map(n).to_numpy())
def q(x, p):
    o = np.argsort(x); c = np.cumsum(w[o]) / w.sum(); return float(x[o][np.searchsorted(c, p)])
E0, I0 = base.exposure.sum(), base.increases.sum()
rows = []
for name, g in d[d.policy != 'as_traded'].groupby('policy', sort=False):
    g = g.set_index(['account', 'episode']).drop(columns='policy').loc[base.index]
    for label, x in ((name, g), (name + ' | reaching only', None)):
        if x is None:
            x = base.copy(); x.loc[m, g.columns] = g.loc[m, g.columns].to_numpy()
        dd = x.max_drawdown.to_numpy()
        rows.append(dict(policy=label, reached=np.average(x.reached, weights=w), depth=np.average(np.maximum(dd - .1, 0), weights=w),
                         p99=q(dd, .99), orders_cut=x.cut_orders.sum() / I0, exposure_removed=1 - x.exposure.sum() / E0))
t = pd.DataFrame(rows)
t = t[t.policy.str.contains('reaching') | t.policy.isin(['gross_1x', 'gross_2x', 'lock_2%', 'lock_5%'])].sort_values('orders_cut')
pd.set_option('display.width', 200)
print(t.round(4).to_string(index=False))
