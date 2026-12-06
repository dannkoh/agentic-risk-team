"""G4 (L2 logistic, A+S+T) against the dense leg-cap frontier, G1, G3 (and G2), alone and with the distance monitor.

Same conventions as liquidation_policy/analyze.py: every arm on the same 19,421 test-quarter episodes; weights
w = min(1, 10 / the trader's test-quarter episodes); 200 whole-trader draws (np.random.default_rng(0)) and 200
calendar-day-of-episode-start draws (default_rng(1)) built exactly as analyze.py builds them (so the G1 / cap numbers
reproduce the paper's intervals); matched comparisons are paired inside each draw, with the other family's frontier
interpolated piecewise-linearly at this arm's orders cut (NaN outside the frontier's range); the wider of the two
intervals is reported.

Inputs (read-only): liquidation_policy/work/arms_main-*, arms_team-*, kept-*.pkl; liquidation_policy/verify/work/
arms_extra-* (cap_N60/40/25/17/12), arms_capmonx-* (capmon_N60/40/25/17/12); this folder's work/arms_g4main-*,
arms_g4team-*, kept_g4*.pkl.
python -B analyze_g4.py -> results.json, work/tables_g4.md
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os
import pickle

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LP = REPO_ROOT + '/experiments/liquidation_policy'
LW, VW, W4 = f'{LP}/work', f'{LP}/verify/work', f'{HERE}/work'
DRAWS, DAY = 200, 86_400_000
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
G1_LEVELS = ['0.1', '0.22', '0.3']           # liquidation_policy/work/match.json levels (the paper's three G1 levels)
BUILDER_CAPS = [100, 75, 50, 30, 20, 15, 10, 7, 5]
DENSE_CAPS = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]
TH = json.load(open(f'{LW}/thresholds.json'))
TH4 = json.load(open(f'{W4}/thresholds_g4.json'))
NUM = ['destroyed', 'destroyed_ub', 'posted', 'out', 'ledger_net', 'destroyed_on_liquidated', 'liq_events', 'liq_coll', 'policy_closes',
       'policy_trims', 'leg_stops', 'increase_orders', 'cut_orders', 'cut_notional', 'increase_notional', 'exposure', 'refused_on_held']
KEYC = ['account', 'episode', 'arm', 'seed', 'start_ms', 'end_ms']
SMOKE = bool(os.environ.get('G4_SMOKE'))       # code test on the 3 smoke shards only (writes to work/smoke/)
if SMOKE:
    W4 = f'{W4}/smoke'
OUT_JSON = f'{W4}/results_smoke.json' if SMOKE else f'{HERE}/results.json'


def load(pattern, arms=None):
    files = sorted(glob.glob(pattern))
    if SMOKE:
        files = [f for f in files if f.endswith(('-00001.parquet', '-00002.parquet', '-00003.parquet', '-00001.pkl', '-00002.pkl', '-00003.pkl'))]
    assert len(files) == (3 if SMOKE else 107), (pattern, len(files))
    d = pd.concat([pd.read_parquet(p) for p in files], ignore_index=True)
    return d if arms is None else d[d.arm.isin(arms)]


main = load(f'{LW}/arms_main-*.parquet')
team = load(f'{LW}/arms_team-*.parquet')
extra = load(f'{VW}/arms_extra-*.parquet', [f'cap_N{N}' for N in (60, 40, 25, 17, 12)])
capmonx = load(f'{VW}/arms_capmonx-*.parquet')
g4m_all = load(f'{W4}/arms_g4main-*.parquet')
g4t = load(f'{W4}/arms_g4team-*.parquet')
g4m = g4m_all[g4m_all.arm.str.startswith('g4_')]
cols = KEYC + NUM
allrows = pd.concat([x[cols] for x in (main, team, extra, capmonx, g4m, g4t[g4t.arm.str.startswith('g4mon_')])], ignore_index=True)
assert not allrows.duplicated(['account', 'episode', 'arm', 'seed']).any()

R0 = allrows[allrows.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
EPI = pd.MultiIndex.from_frame(R0[['account', 'episode']])
n_ep = len(R0)
assert (SMOKE or n_ep == 19421) and (R0.start_ms >= 1727740800000).all() and (R0.end_ms <= 1735689600000).all()
accounts, tcode = np.unique(R0.account, return_inverse=True)
w = np.minimum(1.0, 10.0 / np.bincount(tcode)[tcode])
days, dcode = np.unique(R0.start_ms // DAY, return_inverse=True)
rng_t, rng_d = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.stack([np.bincount(rng_t.integers(0, len(accounts), len(accounts)), minlength=len(accounts)) for _ in range(DRAWS)])
Cd = np.stack([np.bincount(rng_d.integers(0, len(days), len(days)), minlength=len(days)) for _ in range(DRAWS)])
X = np.vstack([w[None, :], Ct[:, tcode] * w, Cd[:, dcode] * w])
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)
SUMX = X.sum(1)


def aligned(frame, arm):
    g = frame[frame.arm == arm].set_index(['account', 'episode']).reindex(EPI)
    assert g.destroyed.notna().all(), f'{arm}: episodes missing'
    return g


B = aligned(allrows, 'R0')
D0, L0, E0 = B.destroyed.to_numpy(), B.liq_events.to_numpy(), B.exposure.to_numpy()
INC0, N0, NET0, LC0 = B.increase_orders.to_numpy(), B.increase_notional.to_numpy(), B.ledger_net.to_numpy(), B.liq_coll.to_numpy()

# ---------- orders refused outright (kept fraction 0), per episode ----------
REF, CUTK = {}, {}
for a in ['R0', 'mon_m5_15']:
    REF[a] = CUTK[a] = np.zeros(n_ep)
for frame in (g4m_all, g4t):
    for a in frame.arm.unique():
        g = aligned(frame, a)
        REF[a], CUTK[a] = g.refused_orders.to_numpy(float), g.kept_lt1_orders.to_numpy(float)
pos = {k: i for i, k in enumerate(zip(R0.account, R0.episode))}
kept_b = {}
for p in [p for p in sorted(glob.glob(f'{LW}/kept-*.pkl')) if not SMOKE or p.endswith(('-00001.pkl', '-00002.pkl', '-00003.pkl'))]:
    for arm, lst in pickle.load(open(p, 'rb')).items():
        kept_b.setdefault(arm, []).extend([x for x in lst if (x[0], x[1]) in pos])
check_ref = {}
for arm, lst in kept_b.items():
    r_, c_ = np.full(n_ep, np.nan), np.full(n_ep, np.nan)
    for a_, e_, kk in lst:
        kk = np.asarray(kk, float)
        r_[pos[(a_, e_)]], c_[pos[(a_, e_)]] = (kk <= 0).sum(), (kk < 1).sum()
    assert np.isfinite(r_).all(), arm
    if arm in REF:   # g1_q0.1 re-run here: refused counts must equal the builder's kept lists
        check_ref[arm] = dict(refused_maxabs=float(np.abs(REF[arm] - r_).max()), kept_lt1_maxabs=float(np.abs(CUTK[arm] - c_).max()))
    REF[arm], CUTK[arm] = r_, c_


def stats(frame, arm):
    a = aligned(frame, arm)
    D, P, Lq = a.destroyed.to_numpy(), a.posted.to_numpy(), a.liq_events.to_numpy()
    share = np.where(P > 0, D / np.where(P > 0, P, 1), 0.0)
    half = ((D >= 0.5 * P) & (P > 0)).astype(float)
    closes = (a.policy_closes.to_numpy() > 0).astype(float)
    trims = (a.policy_trims.to_numpy() > 0).astype(float)
    net = a.ledger_net.to_numpy()
    out = dict(
        liq_avoided=1 - X @ Lq / (X @ L0), liq_per_episode=X @ Lq / SUMX, episodes_with_liq=X @ (Lq > 0) / SUMX,
        destroyed_pct=X @ D / (X @ D0), destroyed_musd=X @ D / 1e6, half_lost=X @ half / SUMX, mean_share=X @ share / SUMX,
        orders_cut=X @ a.cut_orders.to_numpy() / (X @ INC0), notional_clipped=X @ a.cut_notional.to_numpy() / (X @ N0),
        exposure_removed=1 - X @ a.exposure.to_numpy() / (X @ E0), episodes_closed_or_trimmed=X @ np.maximum(closes, trims) / SUMX,
        net_musd=X @ net / 1e6, net_vs_R0_musd=X @ (net - NET0) / 1e6, posted_musd=X @ P / 1e6)
    if arm in REF:
        out['refused_share'] = X @ REF[arm] / (X @ INC0)
        with np.errstate(invalid='ignore', divide='ignore'):
            out['refused_of_cut'] = X @ REF[arm] / (X @ CUTK[arm])
    else:
        out['refused_share'] = np.full(len(X), np.nan)
        out['refused_of_cut'] = np.full(len(X), np.nan)
    return out


arm_names = list(dict.fromkeys(allrows.arm))
S = {a: stats(allrows, a) for a in arm_names}
FAM = {'cap_dense': ['R0'] + [f'cap_N{N}' for N in DENSE_CAPS], 'cap_builder': ['R0'] + [f'cap_N{N}' for N in BUILDER_CAPS],
       'capmon_dense': ['mon_m5_15'] + [f'capmon_N{N}' for N in DENSE_CAPS], 'capmon_builder': ['mon_m5_15'] + [f'capmon_N{N}' for N in BUILDER_CAPS]}
for g in ('g1', 'g2', 'g3', 'g4'):
    FAM[g] = ['R0'] + [f'{g}_q{q}' for q in LEVELS]
    FAM[f'{g}mon'] = ['mon_m5_15'] + [f'{g}mon_q{q}' for q in LEVELS]
for k, v in FAM.items():
    assert all(a in S for a in v), (k, [a for a in v if a not in S])

HARM = ['liq_avoided', 'destroyed_pct', 'half_lost']
EXTRA_M = ['notional_clipped', 'refused_share', 'net_vs_R0_musd', 'exposure_removed', 'episodes_closed_or_trimmed', 'mean_share', 'episodes_with_liq']
BETTER = {'liq_avoided': +1, 'destroyed_pct': -1, 'half_lost': -1}


def ci_t(v):
    return [float(np.nanpercentile(v[T_ROWS], 2.5)), float(np.nanpercentile(v[T_ROWS], 97.5))]


def ci_d(v):
    return [float(np.nanpercentile(v[D_ROWS], 2.5)), float(np.nanpercentile(v[D_ROWS], 97.5))]


def summ(v):
    if not np.isfinite(v[0]):
        return None
    t, d = ci_t(v), ci_d(v)
    wd = (d, 'day') if (d[1] - d[0]) > (t[1] - t[0]) else (t, 'trader')
    return dict(point=float(v[0]), ci_trader=t, ci_day=d, ci_wider=wd[0], wider=wd[1])


def interp_family(fam, xm, ym, xt):
    arms = FAM[fam]
    xs = np.stack([S[a][xm] for a in arms], 1)
    ys = np.stack([S[a][ym] for a in arms], 1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        if not np.isfinite(xt[r]):
            continue
        o = np.argsort(xs[r], kind='stable')
        xr, yr = xs[r][o], ys[r][o]
        if xr[0] - 1e-9 <= xt[r] <= xr[-1] + 1e-9:
            out[r] = np.interp(xt[r], xr, yr)
    return out


def verdict(d, m):
    """better / worse / no difference for the left-hand side, from the wider interval."""
    if d is None:
        return 'outside range'
    lo, hi = d['ci_wider']
    if lo > 0:
        return 'better' if BETTER.get(m, 0) > 0 else ('worse' if BETTER.get(m, 0) < 0 else 'higher')
    if hi < 0:
        return 'worse' if BETTER.get(m, 0) > 0 else ('better' if BETTER.get(m, 0) < 0 else 'lower')
    return 'no difference'


def compare(left, fam, xm='orders_cut', measures=HARM + EXTRA_M):
    """left: dict measure -> bootstrap vector (an arm, or another frontier interpolated); minus fam interpolated at left's xm."""
    xt = left[xm]
    out = dict(matched_on=xm, cost_value=float(xt[0]), cost_ci=summ(xt))
    for m in measures:
        iv = interp_family(fam, xm, m, xt)
        d = left[m] - iv
        s = summ(d)
        out[m] = dict(left=float(left[m][0]), frontier=float(iv[0]) if np.isfinite(iv[0]) else None, diff=s,
                      verdict=verdict(s, m) if m in BETTER else None)
    return out


def interp_vecs(fam, xt, measures=HARM + EXTRA_M + ['orders_cut']):
    return {m: (xt if m == 'orders_cut' else interp_family(fam, 'orders_cut', m, xt)) for m in measures}


R = dict(scope=dict(period='test quarter: episodes starting and ending 2024-10-01 .. 2025-01-01', episodes=int(n_ep), traders=int(len(accounts)),
                    days=int(len(days)), weights='w = min(1, 10 / trader test-quarter episodes)', draws_per_bootstrap=DRAWS,
                    bootstrap='trader: default_rng(0) whole-trader resampling; day: default_rng(1) calendar-day-of-start resampling (as analyze.py)',
                    engine='liquidation_engine/sim_engine_fixed.py, LIQ_FIXES=AB', monitor='distance monitor: remaining / S >= 5%, every 15 min',
                    dense_cap_family=FAM['cap_dense'], dense_capmon_family=FAM['capmon_dense'],
                    sources=dict(builder_main='liquidation_policy/work/arms_main-*.parquet', builder_team='liquidation_policy/work/arms_team-*.parquet',
                                 extra_caps='liquidation_policy/verify/work/arms_extra-*.parquet', extra_capmon='liquidation_policy/verify/work/arms_capmonx-*.parquet',
                                 g4_main='midterm_followups/g4_gate/work/arms_g4main-*.parquet', g4_team='midterm_followups/g4_gate/work/arms_g4team-*.parquet',
                                 builder_kept='liquidation_policy/work/kept-*.pkl')),
         thresholds_g4=TH4['thresholds']['g4'], scorer_checks=TH4['checks'], train_check_g4_vs_predict_maxabs=TH4['train_check_g4_vs_predict_maxabs'])

# ---------- validation: my re-runs equal the stored rows ----------
val = {}
stored = pd.concat([main, extra], ignore_index=True)
for a in [f'cap_N{N}' for N in DENSE_CAPS] + ['g1_q0.1']:
    mine, theirs = aligned(g4m_all, a), aligned(stored, a)
    val[a] = {c: float(np.nanmax(np.abs(mine[c].to_numpy(float) - theirs[c].to_numpy(float)))) for c in
              ['destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional', 'exposure', 'ledger_net', 'policy_trims', 'increase_orders']}
val['kept_lt1_equals_cut_orders_g4'] = {a: float(np.abs(CUTK[a] - aligned(allrows, a).cut_orders.to_numpy()).max()) for a in FAM['g4'][1:] + FAM['g4mon'][1:]}
val['g1_refused_counts_vs_builder_kept'] = check_ref
pap = {}
for key, fam in (('g1_q0.1|cap_builder', 'cap_builder'), ('g1_q0.1|cap_dense', 'cap_dense')):
    c = compare(S['g1_q0.1'], fam, measures=['liq_avoided'])
    pap[key] = dict(g1_orders_cut=c['cost_value'], g1_liq_avoided=c['liq_avoided']['left'], cap_interpolated=c['liq_avoided']['frontier'],
                    diff=c['liq_avoided']['diff'])
pap['g1mon_q0.1'] = dict(orders_cut=float(S['g1mon_q0.1']['orders_cut'][0]), liq_avoided=float(S['g1mon_q0.1']['liq_avoided'][0]))
pap['R0'] = dict(liq_per_episode=float(S['R0']['liq_per_episode'][0]), destroyed_musd=float(S['R0']['destroyed_musd'][0]))
val['paper_reproduction'] = pap
R['validation'] = val

# ---------- every G4 arm (and G1 / caps for reference) ----------
MEAS = ['orders_cut', 'notional_clipped', 'refused_share', 'refused_of_cut', 'liq_avoided', 'liq_per_episode', 'destroyed_pct', 'destroyed_musd',
        'half_lost', 'mean_share', 'episodes_with_liq', 'exposure_removed', 'episodes_closed_or_trimmed', 'net_vs_R0_musd']
show = (['R0', 'mon_m5_15'] + FAM['g4'][1:] + FAM['g4mon'][1:] + FAM['g1'][1:] + FAM['g1mon'][1:] + FAM['g3'][1:] + FAM['g3mon'][1:]
        + FAM['cap_dense'][1:] + FAM['capmon_dense'][1:])
R['arms'] = {a: {m: summ(S[a][m]) for m in MEAS} for a in show}
for q in LEVELS:
    R['arms'][f'g4_q{q}']['threshold'] = TH4['thresholds']['g4'][q]
    R['arms'][f'g4mon_q{q}']['threshold'] = TH4['thresholds']['g4'][q]

# ---------- comparisons ----------
C = {}
for q in LEVELS:
    a, am = f'g4_q{q}', f'g4mon_q{q}'
    C[f'{a}|cap_dense|orders_cut'] = compare(S[a], 'cap_dense')
    C[f'{a}|cap_dense|notional_clipped'] = compare(S[a], 'cap_dense', 'notional_clipped', HARM)
    for o in ('g1', 'g3', 'g2'):
        C[f'{a}|{o}|orders_cut'] = compare(S[a], o)
    C[f'{am}|capmon_dense|orders_cut'] = compare(S[am], 'capmon_dense')
    C[f'{am}|capmon_dense|notional_clipped'] = compare(S[am], 'capmon_dense', 'notional_clipped', HARM)
    for o in ('g1mon', 'g3mon'):
        C[f'{am}|{o}|orders_cut'] = compare(S[am], o)
    # reference: G1 at the same threshold level against the dense cap
    C[f'g1_q{q}|cap_dense|orders_cut'] = compare(S[f'g1_q{q}'], 'cap_dense')
    C[f'g1mon_q{q}|capmon_dense|orders_cut'] = compare(S[f'g1mon_q{q}'], 'capmon_dense')
# at G1's three levels: G4 interpolated at G1's orders cut
AT = {}
for q in G1_LEVELS:
    a, am = f'g1_q{q}', f'g1mon_q{q}'
    xt, xtm = S[a]['orders_cut'], S[am]['orders_cut']
    g4i, g4mi = interp_vecs('g4', xt), interp_vecs('g4mon', xtm)
    AT[a] = dict(orders_cut=summ(xt), g4_interpolated={m: summ(v) for m, v in g4i.items()},
                 g4_minus_cap_dense=compare(g4i, 'cap_dense'), g1_minus_cap_dense=compare(S[a], 'cap_dense'),
                 g4_minus_g1=compare(g4i, 'g1'), g4_minus_g3=compare(g4i, 'g3'))
    AT[am] = dict(orders_cut=summ(xtm), g4mon_interpolated={m: summ(v) for m, v in g4mi.items()},
                  g4mon_minus_capmon_dense=compare(g4mi, 'capmon_dense'), g1mon_minus_capmon_dense=compare(S[am], 'capmon_dense'),
                  g4mon_minus_g1mon=compare(g4mi, 'g1mon'))
R['matched'] = C
R['at_g1_levels'] = AT

# ---------- gate diagnostics (main-stage gates; kept fractions, episode-weighted) ----------
wmap = dict(zip(zip(R0.account, R0.episode), w))
kept4 = {}
for p in sorted(glob.glob(f'{W4}/kept_g4main-*.pkl')) + sorted(glob.glob(f'{W4}/kept_g4team-*.pkl')):
    for arm, lst in pickle.load(open(p, 'rb')).items():
        kept4.setdefault(arm, []).extend(lst)
diag = {}
for arm in FAM['g4'][1:] + FAM['g4mon'][1:] + FAM['g1'][1:] + FAM['g3'][1:]:
    lst = kept4.get(arm) if arm.startswith('g4') else kept_b.get(arm)
    ks = np.concatenate([np.asarray(kk, float) for _, _, kk in lst])
    ws = np.concatenate([np.full(len(kk), wmap[(a_, e_)]) for a_, e_, kk in lst])
    cut = ks < 1
    diag[arm] = dict(sized_orders=int(len(ks)), cut_share_of_sized=float(ws[cut].sum() / ws.sum()),
                     refused_share_of_cut=float(ws[cut & (ks <= 0)].sum() / ws[cut].sum()),
                     mean_kept_tenth_among_cut=float((ws[cut] * ks[cut]).sum() / ws[cut].sum()))
R['gate_diagnostics'] = diag
json.dump(R, open(OUT_JSON, 'w'), indent=1, default=float)

# ---------- tables ----------
md = []
pc = lambda v, k=2: 'n/a' if v is None else f"{v['point'] * 100:.{k}f}% [{v['ci_wider'][0] * 100:.{k}f}, {v['ci_wider'][1] * 100:.{k}f}]{'d' if v['wider'] == 'day' else 't'}"
pm = lambda v: 'n/a' if v is None else f"{v['point']:+.3f} [{v['ci_wider'][0]:+.3f}, {v['ci_wider'][1]:+.3f}]{'d' if v['wider'] == 'day' else 't'}"
pp = lambda v: 'n/a' if v is None else f"{v['point'] * 100:+.2f} [{v['ci_wider'][0] * 100:+.2f}, {v['ci_wider'][1] * 100:+.2f}]{'d' if v['wider'] == 'day' else 't'}"
md.append('### Arms (point [wider of trader / day 95% interval]; t = trader, d = day)\n')
md.append('| Arm | Threshold | Orders cut | Notional clipped | Refused outright (of orders) | Refused (of cut orders) | Liq. avoided | Liq./episode | Destroyed % of R0 | Destroyed $M | Episodes losing >= 50% | Net PnL vs R0 $M |\n|---|---|---|---|---|---|---|---|---|---|---|---|')
for a in show:
    r = R['arms'][a]
    th = f"{r['threshold']:.6g}" if 'threshold' in r else ''
    md.append(f"| {a} | {th} | {pc(r['orders_cut'])} | {pc(r['notional_clipped'])} | {pc(r['refused_share'])} | {pc(r['refused_of_cut'])} | {pc(r['liq_avoided'])} | "
              f"{r['liq_per_episode']['point']:.4f} | {pc(r['destroyed_pct'])} | {r['destroyed_musd']['point']:.3f} | {pc(r['half_lost'])} | {pm(r['net_vs_R0_musd'])} |")


def ctable(title, keys):
    md.append(f'\n### {title}\n')
    md.append('| Left | minus | Orders cut (left) | Liq. avoided: left / frontier / diff (pp) | verdict | Destroyed % of R0: diff (pp) | verdict | Losing >= 50%: diff (pp) | verdict | Notional clipped diff (pp) | Refused outright diff (pp) | Net PnL vs R0 diff $M |\n|---|---|---|---|---|---|---|---|---|---|---|---|')
    for k, c in keys:
        la, de, hl = c['liq_avoided'], c['destroyed_pct'], c['half_lost']
        if la['diff'] is None:
            md.append(f"| {k[0]} | {k[1]} | {c['cost_value'] * 100:.2f}% | outside the frontier's range | | | | | | | | |")
            continue
        ex = lambda m, f: f(c[m]['diff']) if m in c and c[m]['diff'] is not None else 'n/a'
        md.append(f"| {k[0]} | {k[1]} | {c['cost_value'] * 100:.2f}% | {la['left'] * 100:.2f}% / {la['frontier'] * 100:.2f}% / {pp(la['diff'])} | {la['verdict']} | "
                  f"{pp(de['diff'])} | {de['verdict']} | {pp(hl['diff'])} | {hl['verdict']} | {ex('notional_clipped', pp)} | {ex('refused_share', pp)} | {ex('net_vs_R0_musd', pm)} |")


ctable('G4 minus the dense leg-cap frontier, matched on orders cut', [((f'g4_q{q}', 'cap_dense'), C[f'g4_q{q}|cap_dense|orders_cut']) for q in LEVELS])
ctable('Reference: G1 minus the dense leg-cap frontier, matched on orders cut', [((f'g1_q{q}', 'cap_dense'), C[f'g1_q{q}|cap_dense|orders_cut']) for q in LEVELS])
ctable('G4 minus the dense leg-cap frontier, matched on notional clipped (harm only)', [((f'g4_q{q}', 'cap_dense'), C[f'g4_q{q}|cap_dense|notional_clipped']) for q in LEVELS])
ctable('G4 minus G1 (G1 frontier interpolated at G4\'s orders cut)', [((f'g4_q{q}', 'g1'), C[f'g4_q{q}|g1|orders_cut']) for q in LEVELS])
ctable('G4 minus G3 (G3 frontier interpolated at G4\'s orders cut)', [((f'g4_q{q}', 'g3'), C[f'g4_q{q}|g3|orders_cut']) for q in LEVELS])
ctable('G4 minus G2 (G2 frontier interpolated at G4\'s orders cut)', [((f'g4_q{q}', 'g2'), C[f'g4_q{q}|g2|orders_cut']) for q in LEVELS])
rows = []
for q in G1_LEVELS:
    A_ = AT[f'g1_q{q}']
    rows += [((f'G4 interp. at g1_q{q}', 'cap_dense'), A_['g4_minus_cap_dense']), ((f'g1_q{q}', 'cap_dense'), A_['g1_minus_cap_dense']),
             ((f'G4 interp. at g1_q{q}', f'g1_q{q} (actual)'), A_['g4_minus_g1']), ((f'G4 interp. at g1_q{q}', 'g3'), A_['g4_minus_g3'])]
ctable('At G1\'s three levels (G4 frontier interpolated at G1\'s orders cut)', rows)
ctable('G4 + monitor minus the dense cap + monitor frontier, matched on orders cut', [((f'g4mon_q{q}', 'capmon_dense'), C[f'g4mon_q{q}|capmon_dense|orders_cut']) for q in LEVELS])
ctable('Reference: G1 + monitor minus the dense cap + monitor frontier', [((f'g1mon_q{q}', 'capmon_dense'), C[f'g1mon_q{q}|capmon_dense|orders_cut']) for q in LEVELS])
ctable('G4 + monitor minus G1 + monitor (G1mon frontier interpolated at G4mon\'s orders cut)', [((f'g4mon_q{q}', 'g1mon'), C[f'g4mon_q{q}|g1mon|orders_cut']) for q in LEVELS])
ctable('G4 + monitor minus G3 + monitor', [((f'g4mon_q{q}', 'g3mon'), C[f'g4mon_q{q}|g3mon|orders_cut']) for q in LEVELS])
rows = []
for q in G1_LEVELS:
    A_ = AT[f'g1mon_q{q}']
    rows += [((f'G4mon interp. at g1mon_q{q}', 'capmon_dense'), A_['g4mon_minus_capmon_dense']), ((f'g1mon_q{q}', 'capmon_dense'), A_['g1mon_minus_capmon_dense']),
             ((f'G4mon interp. at g1mon_q{q}', f'g1mon_q{q} (actual)'), A_['g4mon_minus_g1mon'])]
ctable('At G1 + monitor\'s three levels', rows)
md.append('\n### Gate diagnostics (sized orders, episode-weighted)\n')
md.append('| Arm | Sized orders | Cut, share of sized | Refused in full, share of cut | Mean kept tenth among cut |\n|---|---|---|---|---|')
for a, d in diag.items():
    md.append(f"| {a} | {d['sized_orders']:,} | {d['cut_share_of_sized'] * 100:.2f}% | {d['refused_share_of_cut'] * 100:.2f}% | {d['mean_kept_tenth_among_cut']:.3f} |")
open(f'{W4}/tables_g4.md', 'w').write('\n'.join(md) + '\n')
print(json.dumps(val, indent=1, default=float))
print('\n'.join(md))
