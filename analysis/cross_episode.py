"""Cross-episode harm on development: serial line reaches, and whether declared capital rises after a bad episode."""
import glob, pickle, sys
import numpy as np, pandas as pd
meta = []
for p in sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl')):
    for e in pickle.load(open(p, 'rb')):
        meta.append(dict(account=e['account'], episode=e['episode'], start_ms=e['start_ms'], end_ms=e['end_ms'], capital=e['capital']))
meta = pd.DataFrame(meta)
b = pd.read_parquet(sys.argv[2]); b = b[b.policy == 'as_traded']
d = meta.merge(b[['account', 'episode', 'reached', 'max_drawdown', 'ret', 'loss_usd']], on=['account', 'episode']).sort_values(['account', 'start_ms'])
DAY = 86_400_000
d['prev_reached'] = d.groupby('account').reached.shift()
d['prev_end'] = d.groupby('account').end_ms.shift()
d['prev_capital'] = d.groupby('account').capital.shift()
d['prev_ret'] = d.groupby('account').ret.shift()
d['gap_h'] = (d.start_ms - d.prev_end) / 3_600_000
# reaches within 30 days of a previous reach by the same trader
reach = d[d.reached]
k = reach.groupby('account').start_ms.transform(lambda s: s.diff().le(30 * DAY))
print('dev line reaches', len(reach), 'share that follow another reach by the same trader within 30 days', round(k.mean(), 3))
per = reach.groupby('account').size()
print('traders with a reach', len(per), 'with >=2', (per >= 2).sum(), 'share of reaches from traders with >=2', round(per[per >= 2].sum() / per.sum(), 3))
print('USD lost in reaching episodes from traders with >=2 reaches', round(reach[reach.account.isin(per[per >= 2].index)].loss_usd.sum() / reach.loss_usd.sum(), 3))
f = d.dropna(subset=['prev_reached'])
f = f.assign(cap_ratio=f.capital / f.prev_capital)
print('\nnext episode, by whether the previous one reached the line (dev pairs only):')
print(f.groupby('prev_reached').agg(pairs=('cap_ratio', 'size'), median_capital_ratio=('cap_ratio', 'median'),
      median_gap_h=('gap_h', 'median'), reentry_24h=('gap_h', lambda g: (g <= 24 + 24).mean()),
      next_reach=('reached', 'mean')).round(3).to_string())
print('\nnext-episode reach rate by previous episode return bucket:')
f['prev_bucket'] = pd.cut(f.prev_ret, [-10, -0.3, -0.1, -0.03, 0, 0.03, 10])
print(f.groupby('prev_bucket', observed=True).agg(pairs=('reached', 'size'), next_reach=('reached', 'mean'),
      median_capital_ratio=('cap_ratio', 'median')).round(3).to_string())
