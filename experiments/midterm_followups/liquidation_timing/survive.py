"""Scoring-quarter leg lifetimes (as traded, simulator liquidations): does surviving the first hours or day make a
position safe? Exposure ends at the simulated liquidation or the trader's recorded full close, whichever is first.
Weights: each trader counts as at most ten episodes."""
import glob, sys
import numpy as np, pandas as pd
S = sys.argv[1]
H = 3_600_000
p = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f'{S}/probe/*.parquet'))], ignore_index=True)
p = p[p.life == 0]
n_ep = p.groupby('account')['episode'].nunique()
p['w'] = np.minimum(1.0, 10.0 / p['account'].map(n_ep))
p['t_open'] = p['t'] - p['hours_leg_open'] * H
legs = p.groupby(['account', 'episode', 'leg_id']).agg(t_open=('t_open', 'min'), t_liq=('t_liq_sim', 'first'), w=('w', 'first'),
                                                         lev=('lev', 'first'), dist=('dist', 'first')).reset_index()
r = pd.concat([pd.read_parquet(f, columns=['leg_id', 'kind', 'full_close', 't_dec', 'post_size', 'account', 'episode'])
               for f in sorted(glob.glob(f'{S}/records/*.parquet'))])
r = r[r.leg_id.isin(set(legs.leg_id))]
closed = r[(r.post_size.fillna(0) <= 0) | r.full_close | (r.kind == 'source_liquidation')]
t_close = closed.groupby('leg_id')['t_dec'].min().rename('t_close')
t_lastrec = r.groupby('leg_id')['t_dec'].max().rename('t_lastrec')
legs = legs.merge(t_close, on='leg_id', how='left').merge(t_lastrec, on='leg_id', how='left')
legs['liq'] = np.isfinite(legs.t_liq)
end_close = legs.t_close.fillna(legs.t_lastrec)
legs['t_end'] = np.where(legs.liq, np.minimum(legs.t_liq, end_close.fillna(np.inf)), end_close)
legs.loc[legs.liq, 't_end'] = legs.loc[legs.liq, 't_liq']          # a liquidation ends the lifetime when it happens
legs['h_end'] = (legs.t_end - legs.t_open) / H
legs = legs[np.isfinite(legs.h_end) & (legs.h_end >= 0)]
W = legs.w
print(f'lifetimes {len(legs)}, liquidated {legs.liq.sum()} (weighted {(W*legs.liq).sum()/W.sum():.1%})')
print('weighted share of lifetimes still open after h hours, and what happens to those still open:')
print(f"{'h':>5} {'open':>7} {'liq. later':>11} {'liq. next 24h':>14} {'hazard per 24h held':>20}")
rows = []
for h in [0, 1, 6, 24, 48, 72, 168]:
    at = legs[legs.h_end > h]
    w = at.w
    later = (w * at.liq).sum() / w.sum()
    nxt = (w * (at.liq & (at.h_end <= h + 24))).sum() / w.sum()
    # hazard: liquidations in (h, h+24] per position-day held in that window
    held = np.clip(at.h_end - h, 0, 24) / 24
    haz = (w * (at.liq & (at.h_end <= h + 24))).sum() / (w * held).sum()
    print(f'{h:>5} {w.sum()/W.sum():>7.1%} {later:>11.1%} {nxt:>14.1%} {haz:>20.1%}')
    rows.append(dict(h=h, open=w.sum()/W.sum(), liq_later=later, liq_next24=nxt, hazard_per_day=haz))
pd.DataFrame(rows).to_csv(f'{S}/survive.csv', index=False)
# by leverage at opening: does survival protect the high-leverage legs too?
legs['levband'] = pd.cut(legs.lev, [0, 10, 25, 50, np.inf], labels=['<=10x', '10-25x', '25-50x', '>50x'])
print('\nshare liquidated later, among lifetimes still open after 0h / 24h, by leverage at opening:')
for b, g in legs.groupby('levband', observed=True):
    out = []
    for h in [0, 24]:
        at = g[g.h_end > h]
        out.append(f'{(at.w*at.liq).sum()/at.w.sum():6.1%} of {at.w.sum():8.0f}')
    print(f'  {b:>7}: {out[0]}   ->   {out[1]}')
