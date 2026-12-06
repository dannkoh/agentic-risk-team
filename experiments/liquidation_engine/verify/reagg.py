"""Independent re-aggregation of headline numbers from the builder's per-episode arms parquet and per-leg R0 rows.
Weights recomputed from the episode pickles (not from static-*.parquet); own bootstrap code. python -B verify/reagg.py"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import pickle

import numpy as np
import pandas as pd

CF = DATA_ROOT + '/cf'
HERE = REPO_ROOT + '/experiments/liquidation_engine'
RC = REPO_ROOT + '/experiments/real_collateral/work'

# weights from the pickles
eps = []
for p in sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl')):
    for e in pickle.load(open(p, 'rb')):
        eps.append((e['account'], e['episode']))
ep = pd.DataFrame(eps, columns=['account', 'episode'])
print('episodes in pickles', len(ep), 'traders', ep.account.nunique())
n = ep.groupby('account').account.transform('size')
ep['w'] = np.minimum(1.0, 10 / n)

main = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/work/arms_main-*.parquet'))], ignore_index=True)
print('arms_main rows', len(main), 'arms', main.arm.nunique(), 'episodes per arm', main.groupby('arm').size().unique())
assert main.groupby('arm').size().nunique() == 1
m = main.merge(ep, on=['account', 'episode'], how='left')
assert m.w.notna().all(), 'arm rows not in pickles'
assert len(m[m.arm == 'R0_as_traded']) == len(ep)

r0 = m[m.arm == 'R0_as_traded'].set_index(['account', 'episode']).sort_index()
w = r0.w.to_numpy()
print(f"R0 destroyed weighted ${w @ r0.destroyed / 1e6:.4f}M; posted ${w @ r0.posted / 1e6:.2f}M; liq/episode {w @ r0.liq_events / w.sum():.4f}; "
      f"episodes with liq {w @ (r0.liq_events > 0) / w.sum():.4f}; unweighted destroyed ${r0.destroyed.sum() / 1e6:.3f}M")
static = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'rec_destroyed', 'rec_in_usd', 'liquidations']) for p in sorted(glob.glob(f'{RC}/static-*.parquet'))]).set_index(['account', 'episode']).sort_index()
assert static.index.equals(r0.index)
print(f"ledger destroyed weighted ${w @ static.rec_destroyed / 1e6:.4f}M; R0/ledger {(w @ r0.destroyed) / (w @ static.rec_destroyed):.4f}; recorded liq/episode {w @ static.liquidations / w.sum():.4f}")

# own bootstrap, seed 0, 200 draws over traders
acc = r0.index.get_level_values(0).to_numpy()
accounts, code = np.unique(acc, return_inverse=True)
rng = np.random.default_rng(0)
counts = np.stack([np.bincount(rng.integers(0, len(accounts), len(accounts)), minlength=len(accounts)) for _ in range(200)])
W = counts[:, code] * w


def ci(f):
    d = np.array([f(x) for x in W])
    return f(w), np.percentile(d, 2.5), np.percentile(d, 97.5)


D0, L0, N0, I0, E0 = r0.destroyed.to_numpy(), r0.liq_events.to_numpy(), r0.increase_notional.to_numpy(), r0.increase_orders.to_numpy(), r0.exposure.to_numpy()
for arm in ['R2_leg_N10', 'R4_m5_15', 'R7b_N20_m5_15', 'R3_g75', 'R8_declared_stop', 'R1_leg_f50', 'R5_first_book']:
    a = m[m.arm == arm].set_index(['account', 'episode']).sort_index()
    assert a.index.equals(r0.index)
    D, L, C, CN, E = a.destroyed.to_numpy(), a.liq_events.to_numpy(), a.cut_orders.to_numpy(), a.cut_notional.to_numpy(), a.exposure.to_numpy()
    dp = ci(lambda x: (x @ D) / (x @ D0))
    la = ci(lambda x: 1 - (x @ L) / (x @ L0))
    oc = ci(lambda x: (x @ C) / (x @ I0))
    nc = ci(lambda x: (x @ CN) / (x @ N0))
    er = ci(lambda x: 1 - (x @ E) / (x @ E0))
    net = ci(lambda x: x @ (a.ledger_net.to_numpy() - r0.ledger_net.to_numpy()) / 1e6)
    print(f"{arm}: destroyed {dp[0]:.1%} [{dp[1]:.1%}, {dp[2]:.1%}]; liq avoided {la[0]:.1%} [{la[1]:.1%}, {la[2]:.1%}]; orders cut {oc[0]:.1%}; "
          f"notional {nc[0]:.1%}; exposure removed {er[0]:.1%}; net vs R0 {net[0]:+.1f} [{net[1]:+.1f}, {net[2]:+.1f}]")

# leg-by-leg: exact-minute agreement and the record-minute firings
legs_me = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/work/legs_R0-*.parquet'))], ignore_index=True)
legs_rc = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'leg_id', 'carry_in', 'simulable', 'liquidated', 't_liq', 'sim_venue_hl', 't_last', 't_open'])
                     for p in sorted(glob.glob(f'{RC}/legs-*.parquet'))], ignore_index=True)
legs_rc = legs_rc[~legs_rc.carry_in & legs_rc.simulable]
first = legs_me[legs_me.life == 0]
J = legs_rc.merge(first[['account', 'episode', 'leg_id', 't_liq', 'closed_by', 'open_ms', 'close_ms']].rename(columns={'t_liq': 't_mine'}), on=['account', 'episode', 'leg_id'], how='left')
both = J.t_mine.notna() & J.sim_venue_hl.notna()
d = (J.t_mine - J.sim_venue_hl)[both]
print(f"both fire {both.sum()}; exactly same ms {(d == 0).sum()}; |diff| <= 1 min {(d.abs() <= 60000).sum()}; engine earlier by 1 min {(d == -60000).sum()}; later by 1 min {(d == 60000).sum()}; other {(d.abs() > 60000).sum()}")
print('engine-only', (J.t_mine.notna() & J.sim_venue_hl.isna()).sum(), 'simulate-only', (J.t_mine.isna() & J.sim_venue_hl.notna()).sum())
# engine liquidations at the minute of the leg's own opening record
same_open_minute = (J.t_mine.notna() & ((J.t_mine // 60000) == (J.open_ms // 60000)))
print('engine liquidations in the minute the leg was opened:', int(same_open_minute.sum()))
