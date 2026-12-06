import pandas as pd, numpy as np, glob, sys
n = int(sys.argv[1])
names = [f'{i:05d}' for i in range(1, n + 1)]
ind = pd.concat([pd.read_parquet(f'verify/work/indep-{s}.parquet') for s in names])
st = pd.concat([pd.read_parquet(f'work/static-{s}.parquet') for s in names])
arms = pd.concat([pd.read_parquet(f'work/arms_a-{s}.parquet') for s in names])
stop = arms[arms.arm == 'stop'][['account', 'episode', 'destroyed', 'stopped_ms', 'cut_orders', 'increase_orders', 'max_drawdown']]
m = ind.merge(st, on=['account', 'episode']).merge(stop, on=['account', 'episode'], suffixes=('', '_b'))
print('episodes', len(ind), len(m))
for a, b in [('destroyed_at', 'rec_destroyed'), ('posted', 'rec_in_usd'), ('destroyed_stop', 'destroyed')]:
    x, y = m[a].to_numpy(), m[b].to_numpy()
    rel = np.abs(x - y) / np.maximum(np.maximum(np.abs(x), np.abs(y)), 1)
    print(f'{a} vs {b}: totals {x.sum()/1e6:.4f} / {y.sum()/1e6:.4f} M; corr {np.corrcoef(x, y)[0,1]:.5f}; share of episodes within 1%: {(rel < .01).mean():.3f}; within 5%: {(rel<.05).mean():.3f}')
print('stopped_ms identical', (m.stopped_ms.fillna(-1) == m.stopped_ms_b.fillna(-1)).mean(), 'cut identical', (m.cut == m.cut_orders).mean())
m['d'] = m.destroyed_at - m.rec_destroyed
print(m.sort_values('d')[['account', 'episode', 'destroyed_at', 'rec_destroyed', 'posted', 'rec_in_usd', 'v1']].head(5).to_string())
print(m.sort_values('d')[['account', 'episode', 'destroyed_at', 'rec_destroyed', 'posted', 'rec_in_usd', 'v1']].tail(5).to_string())
