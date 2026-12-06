import glob, sys
import numpy as np, pandas as pd
S = sys.argv[1]
d = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f'{S}/probe/*.parquet'))], ignore_index=True)
H = 3_600_000
n_ep = d.groupby('account')['episode'].nunique()
d['w_ep'] = np.minimum(1.0, 10.0 / d['account'].map(n_ep))
d['t_open'] = d['t'] - d['hours_leg_open'] * H
key = ['account', 'episode', 'leg_id', 'life']
legs = d.groupby(key).agg(t_open=('t_open', 'min'), t_first=('t', 'min'), t_liq=('t_liq_sim', 'first'), w=('w_ep', 'first'),
                          n_orders=('t', 'size'), lev_first=('lev', 'first')).reset_index()
liq = legs[np.isfinite(legs.t_liq)].copy()
# last increase order at or before the liquidation
dd = d[np.isfinite(d.t_liq_sim) & (d.t <= d.t_liq_sim)]
last = dd.groupby(key)['t'].max().rename('t_last')
liq = liq.merge(last, on=key, how='left')
liq['h_from_open'] = (liq.t_liq - liq.t_open) / H
liq['h_from_last'] = (liq.t_liq - liq.t_last) / H
bins = [-1e-9, 1, 6, 24, 72, 24 * 7, np.inf]
labels = ['<1h', '1-6h', '6-24h', '1-3d', '3-7d', '>7d']
print('liquidated leg lifetimes:', len(liq), 'of', len(legs), 'lifetimes; weighted share', round((liq.w.sum() / legs.w.sum()) * 100, 2), '%')
for col in ['h_from_open', 'h_from_last']:
    c = pd.cut(liq[col], bins, labels=labels)
    tab = liq.groupby(c, observed=False)['w'].sum() / liq.w.sum() * 100
    cum = tab.cumsum()
    print(f'\n{col}: weighted % of liquidations (cumulative)')
    for k in labels:
        print(f'  {k:>6}: {tab[k]:5.1f}   cum {cum[k]:5.1f}')
    print('  median hours', round(np.median(liq[col].dropna()), 2), ' weighted median',
          round(np.interp(0.5, (liq.sort_values(col)[ 'w'].cumsum() / liq.w.sum()).values, liq.sort_values(col)[col].values), 2))
# orders: share of orders whose leg is liquidated within 24h vs later vs never
d['liq_any'] = np.isfinite(d.t_liq_sim) & (d.t_liq_sim >= d.t)
d['liq_late'] = d.liq_any & ~d.liq24_sim
w = d.w_ep
print('\norders: weighted % with leg liquidated within 24h:', round((w * d.liq24_sim).sum() / w.sum() * 100, 2),
      ' later in episode:', round((w * d.liq_late).sum() / w.sum() * 100, 2))
# late liquidations: did the trader place another increase order on that leg after this one?
