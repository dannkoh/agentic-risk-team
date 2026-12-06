"""Independent verifier recomputation for g4_gate, from the raw per-episode parquet rows and kept-fraction pickles.

Own code (does not import analyze.py or analyze_g4.py). Conventions copied from liquidation_policy/analyze.py:
w = min(1, 10 / trader test-quarter episodes); 200 trader draws (default_rng(0), integers(0, nT, nT)) and 200 calendar-day
draws (default_rng(1), day = start_ms // 86400000); 2.5/97.5 percentiles; report the wider; frontier interpolation
piecewise-linear at the left arm's orders cut inside each draw, NaN outside the frontier's range.
Implementation differs: per-trader and per-day weighted sums, draws = count vectors @ group sums.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob
import json
import pickle

import numpy as np
import pandas as pd

EXP = REPO_ROOT + '/experiments'
LW, VW, GW = f'{EXP}/liquidation_policy/work', f'{EXP}/liquidation_policy/verify/work', f'{EXP}/midterm_followups/g4_gate/work'
OUT = f'{EXP}/midterm_followups/g4_gate/verify'
T0, T1 = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000), int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
Q = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
DENSE = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]
B9 = [100, 75, 50, 30, 20, 15, 10, 7, 5]
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'end_ms', 'liq_events', 'destroyed', 'posted', 'cut_orders', 'cut_notional',
        'increase_orders', 'increase_notional', 'ledger_net', 'refused_orders', 'kept_lt1_orders', 'sized_orders', 'refused']


def rd(pat, keep=None):
    fs = sorted(glob.glob(pat))
    assert len(fs) == 107, (pat, len(fs))
    d = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
    d = d[[c for c in COLS if c in d.columns]]
    return d if keep is None else d[d.arm.map(keep)]


main = rd(f'{LW}/arms_main-*.parquet')
team = rd(f'{LW}/arms_team-*.parquet')
extra = rd(f'{VW}/arms_extra-*.parquet', lambda a: a.startswith('cap_N'))
capx = rd(f'{VW}/arms_capmonx-*.parquet')
g4m = rd(f'{GW}/arms_g4main-*.parquet')
g4t = rd(f'{GW}/arms_g4team-*.parquet')
rows = pd.concat([main, team, extra, capx, g4m[g4m.arm.str.startswith('g4_')], g4t], ignore_index=True)
rows = rows[(rows.start_ms >= T0) & (rows.end_ms <= T1)]
chk = {}
r0 = rows[rows.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
N = len(r0)
chk['n_R0'] = N
idx = pd.MultiIndex.from_frame(r0[['account', 'episode']])
# coverage: every arm has exactly the R0 episodes, once
cov = {}
for a, g in rows.groupby('arm'):
    k = pd.MultiIndex.from_frame(g[['account', 'episode']])
    cov[a] = dict(n=len(g), dup=int(k.duplicated().sum()), same_set=bool(set(k) == set(idx)))
chk['coverage_bad'] = {a: v for a, v in cov.items() if not (v['n'] == N and v['dup'] == 0 and v['same_set'])}
chk['coverage_arms_checked'] = len(cov)
# any episode outside the window in the raw g4 files?
for nm, f in (('g4main', g4m), ('g4team', g4t)):
    chk[f'{nm}_rows_outside_window'] = int(((f.start_ms < T0) | (f.end_ms > T1)).sum())
    chk[f'{nm}_episodes_per_arm'] = f.groupby('arm').size().to_dict()

acc, tc = np.unique(r0.account, return_inverse=True)
nt = np.bincount(tc)
w = np.minimum(1.0, 10.0 / nt[tc])
days, dc = np.unique(r0.start_ms // 86_400_000, return_inverse=True)
g_t, g_d = np.random.default_rng(0), np.random.default_rng(1)
CT = np.array([np.bincount(g_t.integers(0, len(acc), len(acc)), minlength=len(acc)) for _ in range(200)], float)
CD = np.array([np.bincount(g_d.integers(0, len(days), len(days)), minlength=len(days)) for _ in range(200)], float)
chk.update(traders=int(len(acc)), days=int(len(days)), weight_sum=float(w.sum()))


def wsum(v):
    """vector of 401: point, 200 trader draws, 200 day draws of sum(w * v)."""
    v = np.asarray(v, float) * w
    return np.concatenate([[v.sum()], CT @ np.bincount(tc, weights=v, minlength=len(acc)), CD @ np.bincount(dc, weights=v, minlength=len(days))])


ARM = {}


def get(a):
    if a not in ARM:
        g = rows[rows.arm == a].set_index(['account', 'episode']).reindex(idx)
        assert g.destroyed.notna().all(), a
        ARM[a] = g
    return ARM[a]


R0 = get('R0')
ONE = wsum(np.ones(N))
L0, D0, I0, N0 = wsum(R0.liq_events), wsum(R0.destroyed), wsum(R0.increase_orders), wsum(R0.increase_notional)
NET0 = R0.ledger_net.to_numpy(float)

# refused outright, per episode, from kept-fraction pickles (own count)
pos = {k: i for i, k in enumerate(zip(r0.account, r0.episode))}
REF, LT1 = {}, {}


def load_kept(paths):
    for p in paths:
        for arm, lst in pickle.load(open(p, 'rb')).items():
            for a_, e_, kk in lst:
                if (a_, e_) not in pos:
                    continue
                kk = np.asarray(kk, float)
                REF.setdefault(arm, np.full(N, np.nan))[pos[(a_, e_)]] = (kk <= 0).sum()
                LT1.setdefault(arm, np.full(N, np.nan))[pos[(a_, e_)]] = (kk < 1).sum()


load_kept(sorted(glob.glob(f'{GW}/kept_g4main-*.pkl')) + sorted(glob.glob(f'{GW}/kept_g4team-*.pkl')))
g1_from_rerun = REF.pop('g1_q0.1').copy()
LT1.pop('g1_q0.1')
load_kept(sorted(glob.glob(f'{LW}/kept-*.pkl')))
chk['g1_q0.1_refused_rerun_vs_builder_kept_maxabs'] = float(np.nanmax(np.abs(g1_from_rerun - REF['g1_q0.1'])))
chk['kept_missing_episodes'] = {a: int(np.isnan(v).sum()) for a, v in REF.items() if np.isnan(v).any()}
# kept-pickle counts vs engine/parquet columns
kc = {}
for a in [f'g4_q{q}' for q in Q] + [f'g4mon_q{q}' for q in Q]:
    g = get(a)
    kc[a] = dict(lt1_vs_cut_orders=float(np.abs(LT1[a] - g.cut_orders.to_numpy(float)).max()),
                 refused_vs_refused_orders_col=float(np.abs(REF[a] - g.refused_orders.to_numpy(float)).max()))
chk['kept_vs_columns'] = kc
# caps: refused outright from the re-run cap rows (no kept pickles for caps)
for N_ in DENSE:
    g = g4m[g4m.arm == f'cap_N{N_}'].set_index(['account', 'episode']).reindex(idx)
    assert g.refused_orders.notna().all()
    REF[f'cap_N{N_}'] = g.refused_orders.to_numpy(float)
REF['R0'] = np.zeros(N)
REF['mon_m5_15'] = np.zeros(N)
# re-run caps and g1_q0.1 equal the stored rows?
rr = {}
for a in [f'cap_N{n}' for n in DENSE] + ['g1_q0.1']:
    m_ = g4m[g4m.arm == a].set_index(['account', 'episode']).reindex(idx)
    s_ = get(a)
    rr[a] = max(float(np.abs(m_[c].to_numpy(float) - s_[c].to_numpy(float)).max()) for c in ['destroyed', 'liq_events', 'cut_orders', 'cut_notional', 'ledger_net', 'posted'])
chk['rerun_vs_stored_maxabs'] = rr

S = {}


def stats(a):
    if a in S:
        return S[a]
    g = get(a)
    D, P, L = g.destroyed.to_numpy(float), g.posted.to_numpy(float), g.liq_events.to_numpy(float)
    half = ((D >= 0.5 * P) & (P > 0)).astype(float)
    o = dict(liq_avoided=1 - wsum(L) / L0, liq_per_episode=wsum(L) / ONE, destroyed_pct=wsum(D) / D0, destroyed_musd=wsum(D) / 1e6,
             half_lost=wsum(half) / ONE, orders_cut=wsum(g.cut_orders) / I0, notional_clipped=wsum(g.cut_notional) / N0,
             net_vs_R0_musd=wsum(g.ledger_net.to_numpy(float) - NET0) / 1e6,
             refused_share=(wsum(REF[a]) / I0) if a in REF else np.full(401, np.nan))
    S[a] = o
    return o


FAM = {'cap_dense': ['R0'] + [f'cap_N{n}' for n in DENSE], 'cap_b9': ['R0'] + [f'cap_N{n}' for n in B9],
       'capmon_dense': ['mon_m5_15'] + [f'capmon_N{n}' for n in DENSE]}
for gname in ('g1', 'g2', 'g3', 'g4'):
    FAM[gname] = ['R0'] + [f'{gname}_q{q}' for q in Q]
    FAM[f'{gname}mon'] = ['mon_m5_15'] + [f'{gname}mon_q{q}' for q in Q]
for fam in FAM.values():
    for a in fam:
        stats(a)
MEAS = ['liq_avoided', 'destroyed_pct', 'half_lost', 'notional_clipped', 'refused_share', 'net_vs_R0_musd']


def frontier_at(fam, m, xt):
    xs = np.column_stack([S[a]['orders_cut'] for a in FAM[fam]])
    ys = np.column_stack([S[a][m] for a in FAM[fam]])
    out = np.full(401, np.nan)
    for r in range(401):
        o = np.argsort(xs[r], kind='stable')
        x_, y_ = xs[r, o], ys[r, o]
        if x_[0] - 1e-9 <= xt[r] <= x_[-1] + 1e-9:
            out[r] = np.interp(xt[r], x_, y_)
    return out


def ci(v):
    t = [float(np.nanpercentile(v[1:201], 2.5)), float(np.nanpercentile(v[1:201], 97.5))]
    d = [float(np.nanpercentile(v[201:], 2.5)), float(np.nanpercentile(v[201:], 97.5))]
    wd = ('day', d) if (d[1] - d[0]) > (t[1] - t[0]) else ('trader', t)
    return dict(point=float(v[0]), trader=t, day=d, wider=wd[0], ci=wd[1])


def diff(left, fam, m):
    """left: dict of 401-vectors incl. orders_cut; fam frontier interpolated at left orders cut."""
    iv = frontier_at(fam, m, left['orders_cut'])
    return dict(left=float(left[m][0]), frontier=float(iv[0]), diff=ci(left[m] - iv))


def interp_left(fam, xt):
    return {m: frontier_at(fam, m, xt) for m in MEAS} | {'orders_cut': xt}


V = dict(checks=chk)
# reference
V['ref'] = dict(R0_liq_per_episode=float(S['R0']['liq_per_episode'][0]), R0_destroyed_musd=float(S['R0']['destroyed_musd'][0]),
                mon_alone_liq_avoided=float(stats('mon_m5_15')['liq_avoided'][0]),
                cap60=(float(S['cap_N60']['orders_cut'][0]), float(S['cap_N60']['liq_avoided'][0])),
                capmon75=(float(S['capmon_N75']['orders_cut'][0]), float(S['capmon_N75']['liq_avoided'][0])),
                capmon60=(float(S['capmon_N60']['orders_cut'][0]), float(S['capmon_N60']['liq_avoided'][0])),
                g1_q01=(float(S['g1_q0.1']['orders_cut'][0]), float(S['g1_q0.1']['liq_avoided'][0])),
                g1mon_q01=(float(S['g1mon_q0.1']['orders_cut'][0]), float(S['g1mon_q0.1']['liq_avoided'][0])),
                g1_vs_cap_dense=diff(S['g1_q0.1'], 'cap_dense', 'liq_avoided'),
                g1_vs_cap_b9=diff(S['g1_q0.1'], 'cap_b9', 'liq_avoided'))
# arms
V['arms'] = {a: {m: ci(S[a][m]) for m in ['orders_cut'] + MEAS + ['liq_per_episode', 'destroyed_musd']}
             for a in [f'g4_q{q}' for q in Q] + [f'g4mon_q{q}' for q in Q]}
# G4 at its own levels vs cap_dense, g1, g3, g2; g4mon vs capmon_dense, g1mon, g3mon
V['own'] = {}
for q in Q:
    for fam in ('cap_dense', 'g1', 'g3', 'g2'):
        V['own'][f'g4_q{q}|{fam}'] = dict(orders_cut=float(S[f'g4_q{q}']['orders_cut'][0]), **{m: diff(S[f'g4_q{q}'], fam, m) for m in MEAS})
    for fam in ('capmon_dense', 'g1mon', 'g3mon'):
        V['own'][f'g4mon_q{q}|{fam}'] = dict(orders_cut=float(S[f'g4mon_q{q}']['orders_cut'][0]), **{m: diff(S[f'g4mon_q{q}'], fam, m) for m in MEAS})
# at G1's three levels
V['at_g1'] = {}
for q in ('0.1', '0.22', '0.3'):
    xt = S[f'g1_q{q}']['orders_cut']
    g4i = interp_left('g4', xt)
    V['at_g1'][f'g1_q{q}'] = dict(orders_cut=ci(xt), g4_interp={m: ci(g4i[m]) for m in MEAS},
                                  g4_minus_cap={m: diff(g4i, 'cap_dense', m) for m in MEAS},
                                  g1_minus_cap={m: diff(S[f'g1_q{q}'], 'cap_dense', m) for m in MEAS},
                                  g4_minus_g1={m: dict(diff=ci(g4i[m] - S[f'g1_q{q}'][m])) for m in MEAS},
                                  g4_minus_g3={m: diff(g4i, 'g3', m) for m in MEAS})
    xm = S[f'g1mon_q{q}']['orders_cut']
    g4mi = interp_left('g4mon', xm)
    V['at_g1'][f'g1mon_q{q}'] = dict(orders_cut=ci(xm), g4mon_interp={m: ci(g4mi[m]) for m in MEAS},
                                     g4mon_minus_capmon={m: diff(g4mi, 'capmon_dense', m) for m in MEAS},
                                     g4mon_minus_g1mon={m: dict(diff=ci(g4mi[m] - S[f'g1mon_q{q}'][m])) for m in MEAS})
json.dump(V, open(f'{OUT}/v_results.json', 'w'), indent=1, default=float)


def f(d, k=2, s=100):
    c = d['diff'] if 'diff' in d else d
    return f"{c['point'] * s:+.{k}f} [{c['ci'][0] * s:+.{k}f}, {c['ci'][1] * s:+.{k}f}]{c['wider'][0]}"


print(json.dumps(chk, indent=1, default=float)[:4000])
print('REF', json.dumps(V['ref'], default=float))
for a, r in V['arms'].items():
    print(a, ' '.join(f"{m}={r[m]['point'] * (1 if m in ('net_vs_R0_musd', 'liq_per_episode', 'destroyed_musd') else 100):.3f}[{r[m]['ci'][0] * (1 if m in ('net_vs_R0_musd', 'liq_per_episode', 'destroyed_musd') else 100):.3f},{r[m]['ci'][1] * (1 if m in ('net_vs_R0_musd', 'liq_per_episode', 'destroyed_musd') else 100):.3f}]{r[m]['wider'][0]}" for m in r))
for k, r in V['own'].items():
    if np.isnan(r['liq_avoided']['frontier']):
        print(k, f"cut {r['orders_cut'] * 100:.2f} outside")
        continue
    print(k, f"cut {r['orders_cut'] * 100:.2f} liq {r['liq_avoided']['left'] * 100:.2f}/{r['liq_avoided']['frontier'] * 100:.2f} {f(r['liq_avoided'])} | destr {f(r['destroyed_pct'])} | half {f(r['half_lost'])} | notl {f(r['notional_clipped'])} | ref {f(r['refused_share'])} | net {f(r['net_vs_R0_musd'], 3, 1)}")
for k, r in V['at_g1'].items():
    print('AT', k, f"cut {r['orders_cut']['point'] * 100:.2f}")
    for kk, vv in r.items():
        if kk == 'orders_cut':
            continue
        if kk.endswith('interp'):
            print('   ', kk, ' '.join(f"{m}={vv[m]['point'] * (1 if m == 'net_vs_R0_musd' else 100):.3f}" for m in MEAS))
        else:
            print('   ', kk, ' | '.join(f"{m} {f(vv[m], 3 if m == 'net_vs_R0_musd' else 2, 1 if m == 'net_vs_R0_musd' else 100)}" + (f" ({vv[m]['left'] * 100:.2f}/{vv[m]['frontier'] * 100:.2f})" if 'left' in vv[m] and m == 'liq_avoided' else '') for m in MEAS))
