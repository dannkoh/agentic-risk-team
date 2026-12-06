"""Independent recomputation of headline numbers without sim_engine (own short code; prices and holding-cost
calibration are the real-collateral experiment's, read-only).

1. R0 destroyed per first-lifetime leg from the records and legs.simulate's first venue_hl minute (no engine): a leg
   with a simulated liquidation destroys wallet-in up to that minute minus wallet-out before it minus the V2
   threshold remainder; otherwise the ledger's destroyed. Compared with the engine's legs_R0 rows.
2. R2 leg cap 10x cut decisions recomputed from the records for episodes whose increases all open fresh legs
   (pre_size 0): cut orders and clipped notional per episode must equal the engine's.
3. Own minute-by-minute simulation of capped legs on episodes made only of simple legs (one increase, then nothing or
   one full close): liquidation events and destroyed under R2 10x, compared with the engine's per-episode numbers.
python -B verify/indep.py [n_shards]"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RC = REPO_ROOT + '/experiments/real_collateral'
sys.path.insert(0, RC)
import common as rc                                # noqa: E402
from legs import Calibration                       # noqa: E402

n_shards = int(sys.argv[1]) if len(sys.argv) > 1 else 12
shards = [os.path.basename(p)[len('episodes-'):-4] for p in sorted(glob.glob(f'{rc.CF}/episodes/episodes-*.pkl'))[:n_shards]]
P = rc.DevPrices()
cal = Calibration(f'{RC}/work/calibration.npz')
GRID = np.round(np.arange(10, -1, -1) / 10, 1)
MIN = 60000

rec = pd.concat([pd.read_parquet(f'{RC}/work/records-{s}.parquet') for s in shards], ignore_index=True).sort_values(['account', 'episode', 'item'])
legs = pd.concat([pd.read_parquet(f'{RC}/work/legs-{s}.parquet') for s in shards], ignore_index=True)
me = pd.concat([pd.read_parquet(f'{HERE}/work/legs_R0-{s}.parquet') for s in shards], ignore_index=True)
arms = pd.concat([pd.read_parquet(f'{HERE}/work/arms_main-{s}.parquet') for s in shards], ignore_index=True)
eps = {}
for s in shards:
    for e in pickle.load(open(f'{rc.CF}/episodes/episodes-{s}.pkl', 'rb')):
        eps[(e['account'], e['episode'])] = e
print(f'{len(shards)} shards, {len(eps)} episodes, {len(rec)} records, {len(legs)} legs')

# revealed top-ups / withdrawals per record, as the ledger defines them (gap to the previous record of the leg)
rec['topup'] = 0.0
rec['withdraw'] = 0.0
for (a, ep_, lid), g in rec.groupby(['account', 'episode', 'leg_id'], sort=False):
    prev = None
    for i, r in g.iterrows():
        gap = 0.0
        if prev is not None:
            if r.protocol == 'v2':
                if np.isfinite(r.pre_tok) and np.isfinite(prev.post_tok):
                    d = r.pre_tok - prev.post_tok
                    if abs(d) > 1e-6 * max(abs(r.pre_tok), abs(prev.post_tok), 1e-12):
                        gap = d * r.coll_price
            elif np.isfinite(r.pre_coll) and np.isfinite(prev.post_coll):
                d = r.pre_coll - prev.post_coll
                if abs(d) > 1e-6 * max(abs(r.pre_coll), 1e-9) + 1e-9:
                    gap = d
        rec.at[i, 'topup'], rec.at[i, 'withdraw'] = max(gap, 0.0), max(-gap, 0.0)
        prev = r
rec['win'] = rec.wallet_in.fillna(0) + rec.topup
rec['out'] = rec.proceeds_if_liq_returns + rec.withdraw
rec['k_dec'] = (rec.t_dec // MIN) * MIN

# ---------- 1. R0 destroyed per leg from records + legs.simulate ----------
L = legs[~legs.carry_in & legs.simulable].merge(me[me.life == 0][['account', 'episode', 'leg_id', 'destroyed', 'closed_by', 't_liq', 'wout', 'win']]
                                                 .rename(columns={'destroyed': 'eng_destroyed', 't_liq': 't_eng', 'wout': 'eng_wout', 'win': 'eng_win'}),
                                                 on=['account', 'episode', 'leg_id'], how='left')
grp = {k: g for k, g in rec.groupby(['account', 'episode', 'leg_id'], sort=False)}
ind = np.zeros(len(L))
for j, r in enumerate(L.itertuples()):
    g = grp[(r.account, r.episode, r.leg_id)]
    if np.isnan(r.sim_venue_hl):
        ind[j] = r.destroyed          # ledger (also for recorded-but-never-simulated liquidations: the engine holds them to the end; tiny)
        continue
    tl = r.sim_venue_hl
    applied = g[g.k_dec <= tl]        # records the engine applies before or at the liquidation minute (never a liquidation record)
    applied = applied[applied.kind != 'source_liquidation']
    win = applied.win.sum()
    out = applied.out.sum()
    last_inc = applied[applied.kind == 'increase']
    S = applied.post_size.iloc[-1] if len(applied) else np.nan
    ret = max(0.005 * S, 1.0) if (r.protocol == 'v2' and np.isfinite(S)) else 0.0
    ind[j] = max(win - out - ret, 0.0)
L['ind_destroyed'] = ind
m = L.eng_destroyed.notna()
d = (L.ind_destroyed - L.eng_destroyed)[m]
print(f"[1] legs {m.sum()}: own R0 destroyed ${L.ind_destroyed[m].sum() / 1e6:.4f}M vs engine first-lifetime ${L.eng_destroyed[m].sum() / 1e6:.4f}M (unweighted, {len(shards)} shards); "
      f"legs within $1: {(d.abs() <= 1).mean():.4f}; within 1%: {((d.abs() <= 0.01 * np.maximum(L.eng_destroyed[m], 1))).mean():.4f}; "
      f"engine second lifetimes on these shards ${me[me.life > 0].destroyed.sum() / 1e6:.4f}M")
big = L[m].assign(diff=d).loc[lambda x: x['diff'].abs() > 1].sort_values('diff', key=abs, ascending=False)
print('   largest per-leg differences (own - engine):')
print(big[['leg_id', 'protocol', 'liquidated', 'closed_by', 'ind_destroyed', 'eng_destroyed', 'diff']].head(8).to_string(index=False))

# ---------- 2. R2 10x cut decisions on fresh-only episodes ----------
inc = rec[rec.kind == 'increase'].copy()
inc['dS'] = inc.post_size.fillna(0) - inc.pre_size.fillna(0)
fresh_only = inc.groupby(['account', 'episode']).pre_size.max().le(0)
fresh_eps = fresh_only[fresh_only].index
fi = inc.set_index(['account', 'episode']).loc[fresh_eps].reset_index()
fi = fi[fi.dS > 0]
oc = fi.wallet_in.clip(lower=0).to_numpy()
ok = GRID[None, :] * fi.dS.to_numpy()[:, None] <= 10 * oc[:, None]
ok[:, -1] = True
fi['keep'] = GRID[np.argmax(ok, axis=1)]
fi['cut'] = fi.keep < 1
fi['cut_notional'] = (1 - fi.keep) * fi.notional
mine = fi.groupby(['account', 'episode']).agg(cut=('cut', 'sum'), cutn=('cut_notional', 'sum'), n=('cut', 'size'))
eng = arms[arms.arm == 'R2_leg_N10'].set_index(['account', 'episode']).loc[mine.index]
print(f"[2] fresh-only episodes {len(mine)} ({len(mine) / len(eps):.1%} of episodes), increases {int(mine.n.sum())}: cut orders own {int(mine.cut.sum())} vs engine {int(eng.cut_orders.sum())}; "
      f"episodes with identical cut count {(mine.cut.to_numpy() == eng.cut_orders.to_numpy()).mean():.4f}; clipped notional own ${mine.cutn.sum() / 1e6:.3f}M vs engine ${eng.cut_notional.sum() / 1e6:.3f}M; "
      f"max abs notional diff per episode ${np.abs(mine.cutn.to_numpy() - eng.cut_notional.to_numpy()).max():.2f}")

# ---------- 3. own simulation of capped legs on simple episodes ----------
def leg_is_simple(g):
    kinds = g.kind.tolist()
    return (kinds == ['increase'] or (len(kinds) == 2 and kinds[1] == 'decrease' and bool(g.full_close.iloc[1]))) and g.pre_size.iloc[0] <= 0


simple_eps = []
for (a, ep_), g in rec.groupby(['account', 'episode'], sort=False):
    if all(leg_is_simple(gl) for _, gl in g.groupby('leg_id', sort=False)) and g.leg_id.nunique() >= 1:
        simple_eps.append((a, ep_))
print(f'[3] simple episodes {len(simple_eps)} ({len(simple_eps) / len(eps):.1%})')
V2_FEE, V1_FEE = rc.V2_POSITION_FEE, rc.V1_POSITION_FEE
res = []
for key in simple_eps:
    e = eps[key]
    end_ms = min(e['end_ms'] + 60 * MIN, rc.END_MS)
    k0 = P.index(e['start_ms'])
    n = P.index(end_ms) - k0            # minutes in the window (opens[k0:k0+n])
    liq = 0
    destroyed = 0.0
    for lid, g in rec[(rec.account == key[0]) & (rec.episode == key[1])].groupby('leg_id', sort=False):
        r0 = g.iloc[0]
        dS = r0.post_size - (r0.pre_size if np.isfinite(r0.pre_size) else 0.0)
        wi = max(r0.wallet_in, 0.0)
        ok = GRID * dS <= 10 * wi
        ok[-1] = True
        f = GRID[np.argmax(ok)]
        if f <= 0:
            continue
        S = f * dS
        kd = P.index(r0.t_dec)          # absolute minute index of the decision
        a = rc.ASSETS[r0.asset]
        po = P.opens[kd, a]
        E = r0.entry if (np.isfinite(r0.entry) and r0.entry > 0 and abs(r0.entry / po - 1) <= 0.05) else po
        fee_rate = V1_FEE if r0.protocol == 'v1' else V2_FEE
        C = wi - fee_rate * S           # win = order_coll (no top-up at a first record)
        side = int(r0.side)
        u = rc.ASSETS.get(r0.under) if (r0.protocol == 'v2' and r0.under != 'USD') else None
        uref = P.opens[kd, u] if u is not None else 1.0
        st = dict(protocol=r0.protocol, market=lid.split(':')[2], side=side, token=r0.token, S=S, t=r0.t_dec, efr=np.nan)
        cal.reference(st)
        # window of venue checks: decision minute .. the minute before the full close (which the engine applies first), or the end
        if len(g) == 2:
            kc = P.index(g.iloc[1].t_dec)
            k1 = kc                      # exclusive
        else:
            kc = None
            k1 = k0 + n
        ks = np.arange(kd, k1)
        times = P.first_ms + ks.astype(np.float64) * MIN
        acc = cal.accrued(st, times)
        ph = (P.lows if side > 0 else P.highs)[kd:k1, a]
        pop = P.opens[kd:k1, a]
        cvh = C * (ph / uref if (u is not None and u == a) else (P.opens[kd:k1, u] / uref if u is not None else 1.0))
        cvo = C * (P.opens[kd:k1, u] / uref if u is not None else 1.0)
        fee = fee_rate * S
        rem_h = cvh + side * S * (ph / E - 1) - fee - acc
        rem_o = cvo + side * S * (pop / E - 1) - fee - acc
        if r0.protocol == 'v2':
            thr = max(0.005 * S, 1.0)
            hit = np.flatnonzero(rem_h <= thr)
        else:
            thr = 0.0
            hit = np.flatnonzero(cvh + np.minimum(side * S * (ph / E - 1), 0.0) - fee - acc < rc.V1_LIQUIDATION_FEE_USD)
        if hit.size:
            j = hit[0]
            liq += 1
            ret = max(0.0, min(rem_o[j], thr)) if r0.protocol == 'v2' else 0.0
            destroyed += max(wi - ret, 0.0)
        elif kc is not None:
            r1 = g.iloc[1]
            poc = P.opens[kc, a]
            p = E * (1 + r1.base_pnl / (side * (r1.post_size - r1.pre_size) * -1)) if (np.isfinite(r1.base_pnl) and (r1.post_size - r1.pre_size) < 0) else np.nan
            if not (np.isfinite(p) and abs(p / poc - 1) <= 0.05):
                p = poc
            accc = cal.accrued(st, np.array([P.first_ms + kc * MIN], np.float64))[0]
            cvc = C * (P.opens[kc, u] / uref if u is not None else 1.0)
            # the engine applies a revealed top-up / withdrawal at the close too (rare on simple legs); ignored here
            val = max(cvc + side * S * (p / E - 1) - fee - accc, 0.0)
            destroyed += max(wi - val, 0.0)
        else:
            ke = k0 + n - 1
            acce = cal.accrued(st, np.array([P.first_ms + ke * MIN], np.float64))[0]
            cve = C * (P.opens[ke, u] / uref if u is not None else 1.0)
            val = max(cve + side * S * (P.opens[ke, a] / E - 1) - fee - acce, 0.0)
            destroyed += max(wi - val, 0.0)
    res.append(dict(account=key[0], episode=key[1], liq=liq, destroyed=destroyed))
R = pd.DataFrame(res).set_index(['account', 'episode'])
E2 = arms[arms.arm == 'R2_leg_N10'].set_index(['account', 'episode']).loc[R.index]
E0 = arms[arms.arm == 'R0_as_traded'].set_index(['account', 'episode']).loc[R.index]
print(f"    R2 10x on simple episodes: liquidation events own {int(R.liq.sum())} vs engine {int(E2.liq_events.sum())} (R0 engine {int(E0.liq_events.sum())}); "
      f"episodes with identical count {(R.liq.to_numpy() == E2.liq_events.to_numpy()).mean():.4f}; destroyed own ${R.destroyed.sum() / 1e6:.4f}M vs engine ${E2.destroyed.sum() / 1e6:.4f}M; "
      f"episodes within $1: {(np.abs(R.destroyed.to_numpy() - E2.destroyed.to_numpy()) <= 1).mean():.4f}")
dd = pd.Series(R.destroyed.to_numpy() - E2.destroyed.to_numpy(), index=R.index)
print('    largest destroyed differences (own - engine):', dd.abs().sort_values(ascending=False).head(5).round(2).to_dict())
