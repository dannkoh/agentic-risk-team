"""Verifier: independent recomputation of headline numbers from the stored per-episode rows (no summarize.py code)."""
import glob, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
meta = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/base/meta-*.parquet')], ignore_index=True)
print('meta rows', len(meta), 'unique', meta[['account','episode']].drop_duplicates().shape[0], 'traders', meta.account.nunique())
print('inc_notional<=0:', (meta.inc_notional <= 0).sum(), 'capital<=0:', (meta.capital <= 0).sum())
print('start range', pd.to_datetime(meta.start_ms.min(), unit='ms'), pd.to_datetime(meta.start_ms.max(), unit='ms'),
      'end max', pd.to_datetime(meta.end_ms.max(), unit='ms'))
n = meta.groupby('account').size()
meta['w'] = np.minimum(1, 10 / meta.account.map(n))
def rows(phase, arms=None):
    d = pd.concat([pd.read_parquet(p) for p in glob.glob(f'{HERE}/parts/{phase}/shard-*.parquet')], ignore_index=True)
    if arms is not None: d = d[d.arm.isin(arms)]
    return d.merge(meta[['account','episode','w','inc_notional']], on=['account','episode'], how='inner', validate='m:1')
base = rows('base')
def wq(x, w, q):
    o = np.argsort(x, kind='stable'); c = np.cumsum(w[o]) / w.sum(); return x[o][min(np.searchsorted(c, q), len(x)-1)]
asx = base[base.arm=='as_traded'].set_index(['account','episode'])
def summ(d):
    w = d.w.to_numpy(); dd = d.max_drawdown.to_numpy()
    e = d.set_index(['account','episode'])
    exp_rm = 1 - (e.w*e.exposure).sum() / (asx.w*asx.exposure).reindex(e.index).sum()
    return dict(n=len(d), reached=np.average(d.reached, weights=w), depth=np.average(np.maximum(dd-0.1,0), weights=w),
                p99=wq(dd, w, 0.99), orders_cut=(w*d.cut_orders).sum()/(w*d.increases).sum(), exp_removed=exp_rm,
                acted=np.average(d.acted, weights=w), sold_share=np.average(d.monitor_cut/d.inc_notional, weights=w),
                sold_cap=np.average(d.monitor_cut/d.capital, weights=w), ret=np.average(d.ret, weights=w))
out = {}
for a in ['as_traded','stop','cppi_g1_T120','cppi_g5_T120','cppi_g20_T120']:
    out[a] = summ(base[base.arm==a])
r = rows('random')
r['grp'] = r.arm.str.replace(r'_s\d+$','',regex=True)
for g, d in r.groupby('grp'):
    per = [summ(x) for _, x in d.groupby('arm')]
    out[g] = {k: np.mean([p[k] for p in per]) for k in per[0]}
    out[g]['seed_range'] = (min(p['reached'] for p in per), max(p['reached'] for p in per), len(per))
m = rows('main')
for a, d in m.groupby('arm'):
    out[a] = summ(d)
for ph in ('event','matched','fast_placebo'):
    for a, d in rows(ph).groupby('arm'):
        out[a] = summ(d)
df = pd.DataFrame(out).T
pd.set_option('display.width', 250); pd.set_option('display.max_rows', 100)
print(df.to_string(float_format=lambda v: f'{v:.5f}'))
df.to_pickle(f'{HERE}/verify/recompute.pkl')
# matched on sold_cap: constant trim family
def interp(fam, axis, x):
    pts = sorted((out[f][axis], out[f]['reached']) for f in fam)
    xs, ys = zip(*pts); return np.interp(x, xs, ys)
c5 = out['cppi_g5_T120']
CONST = ['stop'] + [f'const_q{q}' for q in (0.99,0.97,0.95,0.9,0.8,0.7,0.5)]
RAND = ['stop'] + [f'random_g5x{x}' for x in (1,2,4,8)]
SIZE = ['stop'] + [f'size_m{m:g}' for m in (3,2,1.5,1,0.5)]
for name, fam in (('const', CONST), ('random', RAND), ('size', SIZE)):
    for ax in ('sold_cap','sold_share','acted','exp_removed'):
        if name == 'const' and ax == 'acted': continue
        print(name, ax, 'cppi5 - family =', round(100*(c5['reached'] - interp(fam, ax, c5[ax])), 3))
