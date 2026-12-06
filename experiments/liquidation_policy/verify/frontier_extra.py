"""Verifier: verify/frontier_extra.csv - the added arms (caps N = 60, 40, 25, 17, 12; embargo gates g1e / g2e; dense
cap + monitor) with the four cost and three harm measures and trader / day intervals, same definitions as analyze.py."""
import glob
import numpy as np
import pandas as pd

cols = ['account', 'episode', 'arm', 'start_ms', 'destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional', 'increase_orders',
        'increase_notional', 'exposure', 'policy_closes', 'policy_trims']
m = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob('work/arms_main-*.parquet'))], ignore_index=True)
xs = [pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob(f'verify/work/arms_{s}-*.parquet'))], ignore_index=True) for s in ('extra', 'capmonx')]
df = pd.concat([m[m.arm == 'R0']] + xs, ignore_index=True)
ep = df[df.arm == 'R0'][['account', 'episode', 'start_ms']].sort_values(['account', 'episode']).reset_index(drop=True)
key = pd.MultiIndex.from_frame(ep[['account', 'episode']])
w = np.minimum(1.0, 10.0 / ep.groupby('account').episode.transform('size').to_numpy())
tr, dy = pd.factorize(ep.account)[0], pd.factorize(ep.start_ms // 86_400_000)[0]
rt, rd = np.random.default_rng(0), np.random.default_rng(1)
W = np.vstack([w, np.array([np.bincount(rt.integers(0, tr.max() + 1, tr.max() + 1), minlength=tr.max() + 1)[tr] for _ in range(200)]) * w,
               np.array([np.bincount(rd.integers(0, dy.max() + 1, dy.max() + 1), minlength=dy.max() + 1)[dy] for _ in range(200)]) * w])
g0 = df[df.arm == 'R0'].set_index(['account', 'episode']).reindex(key)
out = []
for a, g in df.groupby('arm'):
    if a == 'R0':
        continue
    g = g.set_index(['account', 'episode']).reindex(key)
    assert g.destroyed.notna().all(), a
    v = dict(orders_cut=W @ g.cut_orders.to_numpy() / (W @ g0.increase_orders.to_numpy()),
             notional_clipped=W @ g.cut_notional.to_numpy() / (W @ g0.increase_notional.to_numpy()),
             exposure_removed=1 - W @ g.exposure.to_numpy() / (W @ g0.exposure.to_numpy()),
             episodes_closed_or_trimmed=W @ ((g.policy_closes > 0) | (g.policy_trims > 0)).to_numpy(float) / W.sum(1),
             liq_avoided=1 - W @ g.liq_events.to_numpy() / (W @ g0.liq_events.to_numpy()),
             destroyed_pct=W @ g.destroyed.to_numpy() / (W @ g0.destroyed.to_numpy()),
             half_lost=W @ ((g.destroyed >= 0.5 * g.posted) & (g.posted > 0)).to_numpy(float) / W.sum(1))
    fam = 'capmon_extra' if a.startswith('capmon') else ('cap_extra' if a.startswith('cap') else a.split('_')[0] + '_embargo')
    par = a.split('_N')[1] if '_N' in a else a.split('_q')[1]
    row = dict(family=fam, arm=a, parameter=par)
    for k, x in v.items():
        row[k] = x[0]
        row[f'{k}_lo'], row[f'{k}_hi'] = np.percentile(x[1:201], [2.5, 97.5])
        row[f'{k}_day_lo'], row[f'{k}_day_hi'] = np.percentile(x[201:], [2.5, 97.5])
    out.append(row)
pd.DataFrame(out).to_csv('verify/frontier_extra.csv', index=False)
print(pd.DataFrame(out)[['family', 'arm', 'orders_cut', 'notional_clipped', 'liq_avoided', 'destroyed_pct', 'half_lost']].round(4).to_string())
