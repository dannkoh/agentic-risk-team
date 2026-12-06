"""Verifier: independent recomputation of every arm metric and matched comparison of collateral_gate from the raw
per-episode parquet outputs, with liquidation_policy/analyze.py's conventions (w = min(1, 10/n_trader), 200 trader draws
default_rng(0), 200 start-day draws default_rng(1), ratio-of-weighted-sums metrics, piecewise-linear frontier at the arm's
cost per draw, wider CI). Own code; does not import analyze_cgate.py. Writes verify/v_recompute.json."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob, json, os
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); CG = os.path.dirname(HERE)
POL = REPO_ROOT + '/experiments/liquidation_policy'
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000); END = int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
Q = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
CAPD = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]
C = ['account', 'episode', 'arm', 'start_ms', 'end_ms', 'destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional',
     'increase_orders', 'increase_notional', 'exposure', 'ledger_net']
def rd(pat, keep=None):
    fs = sorted(glob.glob(pat)); assert len(fs) == 107, (pat, len(fs))
    out = []
    for f in fs:
        d = pd.read_parquet(f, columns=C)
        out.append(d if keep is None else d[d.arm.isin(keep)])
    return pd.concat(out, ignore_index=True)
main = rd(f'{POL}/work/arms_main-*.parquet', ['R0'] + [f'cap_N{n}' for n in (5, 7, 10, 15, 20, 30, 50, 75, 100)] + [f'g1_q{q}' for q in Q])
extra = rd(f'{POL}/verify/work/arms_extra-*.parquet', [f'cap_N{n}' for n in (60, 40, 25, 17, 12)])
ghge = rd(f'{CG}/work/arms_cgate_ghge-*.parquet'); gc = rd(f'{CG}/work/arms_cgate_gc-*.parquet')
V = {}
R0 = main[main.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
key0 = pd.MultiIndex.from_frame(R0[['account', 'episode']])
assert key0.is_unique
cov = {}
for nm, df in (('ghge', ghge), ('gc', gc)):
    for arm, g in df.groupby('arm'):
        k = pd.MultiIndex.from_frame(g[['account', 'episode']])
        cov[arm] = dict(rows=len(g), unique=bool(k.is_unique), same_set_as_R0=bool(k.sort_values().equals(key0.sort_values())),
                        start_min_ok=bool(g.start_ms.min() >= SPLIT), end_max_ok=bool(g.end_ms.max() <= END),
                        end_max=str(pd.to_datetime(g.end_ms.max(), unit='ms')))
V['coverage'] = cov
V['coverage_all_ok'] = all(c['rows'] == 19421 and c['unique'] and c['same_set_as_R0'] and c['start_min_ok'] and c['end_max_ok'] for c in cov.values())
V['arms_in_cgate'] = sorted(cov)
allr = pd.concat([main, extra, ghge, gc], ignore_index=True)
# weights and draws
acc = R0.account.to_numpy(); ua, tc = np.unique(acc, return_inverse=True)
ntr = np.bincount(tc); w = np.minimum(1.0, 10.0 / ntr[tc])
day = R0.start_ms.to_numpy() // 86_400_000; ud, dc = np.unique(day, return_inverse=True)
rt, rdy = np.random.default_rng(0), np.random.default_rng(1)
CT = np.zeros((200, len(ua))); CD = np.zeros((200, len(ud)))
for i in range(200):
    np.add.at(CT[i], rt.integers(0, len(ua), len(ua)), 1)
for i in range(200):
    np.add.at(CD[i], rdy.integers(0, len(ud), len(ud)), 1)
W = np.concatenate([w[None], CT[:, tc] * w, CD[:, dc] * w])   # 401 x n
V['n_episodes'] = int(len(R0)); V['n_traders'] = int(len(ua)); V['n_days'] = int(len(ud))
def col(arm, c):
    g = allr[allr.arm == arm].set_index(['account', 'episode'])
    assert g.index.is_unique and len(g) == len(R0), arm
    return g.reindex(key0)[c].to_numpy(float)
base = {c: W @ col('R0', c) for c in ('destroyed', 'liq_events', 'increase_orders', 'increase_notional', 'exposure')}
def met(arm):
    s = {c: W @ col(arm, c) for c in ('destroyed', 'liq_events', 'cut_orders', 'cut_notional', 'exposure', 'posted')}
    return dict(liq_avoided=1 - s['liq_events'] / base['liq_events'], destroyed_pct=s['destroyed'] / base['destroyed'],
                orders_cut=s['cut_orders'] / base['increase_orders'], notional_clipped=s['cut_notional'] / base['increase_notional'],
                exposure_removed=1 - s['exposure'] / base['exposure'], posted_musd=s['posted'] / 1e6, destroyed_musd=s['destroyed'] / 1e6,
                liq_per_episode=s['liq_events'] / W.sum(1))
FAM = {'cap_dense': ['R0'] + [f'cap_N{n}' for n in CAPD], 'g1': ['R0'] + [f'g1_q{q}' for q in Q]}
for f in ('gh', 'gc', 'ge'):
    FAM[f] = ['R0'] + [f'{f}_q{q}' for q in Q]
M = {a: met(a) for a in dict.fromkeys(sum(FAM.values(), []))}
def frontier(fam, xm, ym, xt):
    xs = np.stack([M[a][xm] for a in FAM[fam]], 1); ys = np.stack([M[a][ym] for a in FAM[fam]], 1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        o = np.argsort(xs[r], kind='stable')
        if xs[r, o[0]] - 1e-9 <= xt[r] <= xs[r, o[-1]] + 1e-9:
            out[r] = np.interp(xt[r], xs[r, o], ys[r, o])
    return out
pc = lambda v, sl: [float(np.nanpercentile(v[sl], 2.5)), float(np.nanpercentile(v[sl], 97.5))]
TS, DS = slice(1, 201), slice(201, 401)
def cmp(arm, fam, xm, ym):
    d = M[arm][ym] - frontier(fam, xm, ym, M[arm][xm])
    if not np.isfinite(d[0]):
        return None
    t, dd = pc(d, TS), pc(d, DS)
    wv = dd if (dd[1] - dd[0]) > (t[1] - t[0]) else t
    return dict(diff=float(d[0]), ci_t=t, ci_d=dd, ci=wv, which='day' if wv is dd else 'trader')
REF = json.load(open(f'{CG}/results.json'))
# compare every arm point and every matched comparison with results.json
dmax_arm = 0.0; dmax_ci = 0.0
for a in M:
    for m in ('liq_avoided', 'destroyed_pct', 'orders_cut', 'notional_clipped', 'posted_musd'):
        r = REF['arms'][a][m]
        dmax_arm = max(dmax_arm, abs(M[a][m][0] - r['point']))
        dmax_ci = max(dmax_ci, max(abs(x - y) for x, y in zip(pc(M[a][m], TS) + pc(M[a][m], DS), r['ci_trader'] + r['ci_day'])))
V['arm_point_maxabs_vs_builder'] = dmax_arm; V['arm_ci_maxabs_vs_builder'] = dmax_ci
dm = 0.0; dci = 0.0; n_cmp = 0; range_mismatch = 0; which_mismatch = 0
MATCH = {}
for f in ('gh', 'gc', 'ge', 'g1'):
    for q in Q:
        a = f'{f}_q{q}'
        for vs in (('cap_dense',) if f == 'g1' else ('cap_dense', 'g1')):
            for xm in ('orders_cut', 'notional_clipped'):
                for ym in ('destroyed_pct', 'liq_avoided'):
                    c = cmp(a, vs, xm, ym); r = REF['matched'][f'{a}|{vs}|{xm}'][ym]
                    MATCH[f'{a}|{vs}|{xm}|{ym}'] = c
                    if c is None or r['outside_range']:
                        range_mismatch += int((c is None) != r['outside_range']); continue
                    n_cmp += 1
                    dm = max(dm, abs(c['diff'] - r['diff']))
                    dci = max(dci, max(abs(x - y) for x, y in zip(c['ci'], r['ci_wider'])))
                    which_mismatch += int(c['which'] != r['wider'])
V['matched_n_compared'] = n_cmp; V['matched_diff_maxabs_vs_builder'] = dm; V['matched_ci_maxabs_vs_builder'] = dci
V['matched_outside_range_mismatches'] = range_mismatch; V['matched_wider_label_mismatches'] = which_mismatch
# does any family beat dense cap on destroyed (wider CI below zero)?
beats = {}
for f in ('gh', 'gc', 'ge'):
    for xm in ('orders_cut', 'notional_clipped'):
        beats[f'{f}|{xm}'] = [q for q in Q if MATCH[f'{f}_q{q}|cap_dense|{xm}|destroyed_pct'] and MATCH[f'{f}_q{q}|cap_dense|{xm}|destroyed_pct']['ci'][1] < 0]
        beats[f'{f}|{xm}|worse'] = [q for q in Q if MATCH[f'{f}_q{q}|cap_dense|{xm}|destroyed_pct'] and MATCH[f'{f}_q{q}|cap_dense|{xm}|destroyed_pct']['ci'][0] > 0]
V['beats_dense_cap_destroyed'] = beats
V['builder_beats'] = REF['any_beats_dense_cap_on_destroyed']
p = lambda x: round(100 * x, 2)
K = {}
for k in ('gh_q0.1|cap_dense|orders_cut', 'gh_q0.15|cap_dense|orders_cut', 'gh_q0.1|g1|orders_cut', 'gc_q0.03|cap_dense|orders_cut',
          'gc_q0.06|cap_dense|orders_cut', 'gc_q0.1|cap_dense|orders_cut', 'gc_q0.22|cap_dense|orders_cut', 'gc_q0.45|cap_dense|orders_cut',
          'gc_q0.6|cap_dense|orders_cut', 'gc_q0.1|g1|orders_cut', 'ge_q0.1|cap_dense|orders_cut', 'ge_q0.1|cap_dense|notional_clipped',
          'g1_q0.1|cap_dense|orders_cut', 'gh_q0.3|cap_dense|orders_cut'):
    a = k.split('|')[0]
    xm = k.split('|')[2]
    K[k] = dict(cost=p(M[a][xm][0]), **{ym: (None if MATCH[f'{k}|{ym}'] is None else dict(diff=p(MATCH[f'{k}|{ym}']['diff']), ci=[p(x) for x in MATCH[f'{k}|{ym}']['ci']], which=MATCH[f'{k}|{ym}']['which'])) for ym in ('destroyed_pct', 'liq_avoided')})
V['key'] = K
V['ge_q0.1_posted'] = dict(point=round(M['ge_q0.1']['posted_musd'][0], 1), ci_t=[round(x, 1) for x in pc(M['ge_q0.1']['posted_musd'], TS)])
V['R0_posted'] = dict(point=round(M['R0']['posted_musd'][0], 1), ci_t=[round(x, 1) for x in pc(M['R0']['posted_musd'], TS)])
V['R0_destroyed_musd'] = round(M['R0']['destroyed_musd'][0], 2); V['R0_liq_per_episode'] = round(M['R0']['liq_per_episode'][0], 4)
V['cap_N60'] = dict(orders_cut=[p(M['cap_N60']['orders_cut'][0])] + [p(x) for x in pc(M['cap_N60']['orders_cut'], TS)],
                    liq_avoided=[p(M['cap_N60']['liq_avoided'][0])] + [p(x) for x in pc(M['cap_N60']['liq_avoided'], TS)])
V['g1_q0.1'] = dict(orders_cut=p(M['g1_q0.1']['orders_cut'][0]), liq_avoided=p(M['g1_q0.1']['liq_avoided'][0]))
# level tables for the summary text claims
tab = {}
for f in ('gh', 'gc', 'ge'):
    for vs in ('cap_dense', 'g1'):
        tab[f'{f}|{vs}'] = [(q, p(M[f'{f}_q{q}']['orders_cut'][0]),
                             None if MATCH[f'{f}_q{q}|{vs}|orders_cut|destroyed_pct'] is None else (p(MATCH[f'{f}_q{q}|{vs}|orders_cut|destroyed_pct']['diff']), [p(x) for x in MATCH[f'{f}_q{q}|{vs}|orders_cut|destroyed_pct']['ci']]),
                             None if MATCH[f'{f}_q{q}|{vs}|orders_cut|liq_avoided'] is None else (p(MATCH[f'{f}_q{q}|{vs}|orders_cut|liq_avoided']['diff']), [p(x) for x in MATCH[f'{f}_q{q}|{vs}|orders_cut|liq_avoided']['ci']]))
                            for q in Q]
V['level_tables_orders_cut'] = tab
json.dump(V, open(f'{HERE}/v_recompute.json', 'w'), indent=1, default=float)
for k in ('coverage_all_ok', 'n_episodes', 'n_traders', 'n_days', 'arm_point_maxabs_vs_builder', 'arm_ci_maxabs_vs_builder', 'matched_n_compared',
          'matched_diff_maxabs_vs_builder', 'matched_ci_maxabs_vs_builder', 'matched_outside_range_mismatches', 'matched_wider_label_mismatches',
          'beats_dense_cap_destroyed', 'builder_beats', 'ge_q0.1_posted', 'R0_posted', 'R0_destroyed_musd', 'R0_liq_per_episode', 'cap_N60', 'g1_q0.1', 'arms_in_cgate'):
    print(k, V[k])
print(json.dumps(K, indent=0))
for k, v in tab.items():
    print(k, v)
