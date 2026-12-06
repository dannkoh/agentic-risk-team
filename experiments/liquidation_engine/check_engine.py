"""Smoke checks of sim_engine on a few shards: the recorded-liquidation run against the record ledger and the shared
engine's frictionless as-traded rows per episode, the simulated run's liquidation minutes against legs.simulate's
venue_hl per leg, and timing per replay. python -B check_engine.py [n_shards]"""
import glob
import pickle
import sys
import time

import numpy as np
import pandas as pd

import sim_engine as se

n_shards = int(sys.argv[1]) if len(sys.argv) > 1 else 1
c = se.ctx()
paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))[:n_shards]
names = [p.split('episodes-')[1][:-4] for p in paths]
rows_r0r, rows_r0, rows_r0c, leg_rows = [], [], [], []
t0 = time.time()
n = 0
for p, name in zip(paths, names):
    eps = pickle.load(open(p, 'rb'))
    for e in eps:
        recs = se.prepare_records(e, rows=c.rows_for(e, name))
        s = se.replay_episode(e, se.LiqPolicy(recorded=True), recs=recs, late=0)
        rows_r0r.append(dict(account=e['account'], episode=e['episode'], **s))
        s = se.replay_episode(e, None, recs=recs, keep_legs=True)
        for L in s.pop('legs'):
            leg_rows.append(dict(account=e['account'], episode=e['episode'], **L))
        rows_r0.append(dict(account=e['account'], episode=e['episode'], **s))
        n += 1
sec = time.time() - t0
print(f'{n} episodes x 2 replays in {sec:.1f}s ({sec / n / 2 * 1000:.1f} ms per replay incl. record prep)')
r0r, r0 = pd.DataFrame(rows_r0r), pd.DataFrame(rows_r0)
static = pd.concat([pd.read_parquet(f'{se.RC}/work/static-{nm}.parquet') for nm in names])
legs = pd.concat([pd.read_parquet(f'{se.RC}/work/legs-{nm}.parquet') for nm in names])
nf = pd.concat([pd.read_parquet(f'{se.RC}/work/arms_b-{nm}.parquet') for nm in names])
nf = nf[nf.arm == 'as_traded_nf']
m = r0r.merge(static, on=['account', 'episode']).merge(nf[['account', 'episode', 'reached', 'max_drawdown', 'final_equity', 'exposure', 'destroyed']],
                                                        on=['account', 'episode'], suffixes=('', '_nf'))
d = m.destroyed - m.rec_destroyed
print(f'R0r (late=0) vs ledger: destroyed {m.destroyed.sum() / 1e6:.4f}M vs {m.rec_destroyed.sum() / 1e6:.4f}M (shared-engine hybrid {m.destroyed_nf.sum() / 1e6:.4f}M); '
      f'max abs episode diff {d.abs().max():.2f}; episodes differing > $1: {(d.abs() > 1).sum()} of {len(m)}; posted {m.posted.sum() / 1e6:.4f}M vs {m.rec_in_usd.sum() / 1e6:.4f}M')
print(f'R0r vs shared as_traded_nf: reached identical {(m.first_breach_ms.notna() == m.reached).all()}, max |dd diff| {(m.max_drawdown - m.max_drawdown_nf).abs().max():.2e}, '
      f'max |equity diff| {(m.final_equity - m.final_equity_nf).abs().max():.2e}, max |exposure rel diff| {((m.exposure - m.exposure_nf).abs() / m.exposure_nf.clip(lower=1)).max():.2e}')
if (d.abs() > 1).any():
    print(m.loc[d.abs() > 1, ['account', 'episode', 'destroyed', 'rec_destroyed', 'posted', 'rec_in_usd', 'untracked']].to_string())
print(f'R0 (simulated, late=60): destroyed {r0.destroyed.sum() / 1e6:.4f}M = {r0.destroyed.sum() / m.rec_destroyed.sum():.4f} of ledger; liq events {r0.liq_events.sum()} vs recorded {static.liquidations.sum()}; '
      f'episodes with a liquidation {(r0.liq_events > 0).mean():.3f} vs {(static.liquidations > 0).mean():.3f}; untracked legs {r0.untracked.sum()}; posted {r0.posted.sum() / 1e6:.4f}M')
L = pd.DataFrame(leg_rows)
L1 = legs[~legs.carry_in][['account', 'episode', 'leg_id', 'liquidated', 't_liq', 'sim_venue_hl', 'destroyed', 'gap_before_liq']].rename(
    columns={'destroyed': 'ledger_destroyed', 't_liq': 't_liq_rec'}).merge(L[L.life == 0], on=['account', 'episode', 'leg_id'], how='left')
print('legs in parquet (non-carry-in)', len(L1), 'engine lifetimes', len(L), 'first lifetimes matched', L1.closed_by.notna().sum())
mine = L1['t_liq']
both = L1.sim_venue_hl.notna() & mine.notna()
same = (np.abs(L1.sim_venue_hl - mine) <= 60000) & both
print(f'my simulated minute vs legs.simulate venue_hl: both fire {both.sum()}, within 1 min {same.sum()}, only theirs {(L1.sim_venue_hl.notna() & mine.isna()).sum()}, only mine {(L1.sim_venue_hl.isna() & mine.notna()).sum()}')
liq = L1.liquidated.astype(bool)
diffm = (mine - (L1.t_liq_rec // 60000) * 60000) / 60000
w5 = ((diffm.abs() <= 5) & liq).sum(); w60 = ((diffm.abs() <= 60) & liq).sum(); early = ((diffm < -60) & liq).sum()
late = (((diffm > 60) | diffm.isna()) & liq).sum(); false = (~liq & mine.notna()).sum()
print(f'reproduction (unweighted): within5 {w5 / liq.sum():.3f} within60 {w60 / liq.sum():.3f} early {early / liq.sum():.3f} late/never {late / liq.sum():.3f} false {false / (~liq).sum():.4f}')
d2 = (L1.sim_venue_hl - (L1.t_liq_rec // 60000) * 60000) / 60000
print(f'legs.simulate venue_hl, same legs: within5 {((d2.abs() <= 5) & liq).sum() / liq.sum():.3f} within60 {((d2.abs() <= 60) & liq).sum() / liq.sum():.3f} false {(~liq & L1.sim_venue_hl.notna()).sum() / (~liq).sum():.4f}')
L1['cat'] = np.select([liq & (diffm.abs() <= 60), liq & (diffm < -60), liq & ((diffm > 60) | diffm.isna()), ~liq & mine.notna()],
                      ['reproduced', 'early', 'late/never', 'false'], 'no liquidation')
g = L1.groupby('cat').agg(legs=('leg_id', 'size'), ledger_musd=('ledger_destroyed', lambda x: x.sum() / 1e6), engine_musd=('destroyed', lambda x: x.sum() / 1e6),
                          topup_at_liq_musd=('gap_before_liq', lambda x: x.sum() / 1e6))
g['diff_musd'] = g.engine_musd - g.ledger_musd
print(g.round(4).to_string())
print('closed_by counts', L.closed_by.value_counts().to_dict())
