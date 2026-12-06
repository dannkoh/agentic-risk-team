"""Dense replayed caps around the two headline points: G1 (q = 0.10, 14.9% of orders cut) against leverage caps, and
G1 + monitor (q = 0.10, 12.9%) against cap + monitor, from replayed arms only.

Conventions copied from liquidation_policy/analyze.py (not imported, because analyze.py runs its whole pipeline and writes
files on import): episodes = R0 rows of the test quarter sorted by (account, episode); w = min(1, 10 / the trader's
test-quarter episodes); 200 whole-trader draws (np.random.default_rng(0) over np.unique(account)) and 200 calendar-day
draws (np.random.default_rng(1) over np.unique(start_ms // 1 day)); every measure is a ratio of weighted sums, recomputed in
each draw; 95% percentile intervals; the "wider" interval is the day one when it is wider, else the trader one; matched
comparisons interpolate the family piecewise-linearly at the compared arm's own cost in each draw (NaN outside its range),
caps anchored at R0 and cap + monitor anchored at the monitor alone.

Inputs (read-only): liquidation_policy/work/arms_main-*, arms_team-*; liquidation_policy/verify/work/arms_extra-*,
arms_capmonx-*; this folder's work/arms_dense-* (cap_N62..72, capmon_N62..72).
python -B analyze_dense.py -> frontier_dense.csv, results.json, work/analysis_tables.md
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LP = REPO_ROOT + '/experiments/liquidation_policy'
DRAWS, DAY = 200, 86_400_000
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'end_ms', 'destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional',
        'increase_orders', 'increase_notional', 'exposure', 'policy_closes', 'policy_trims']
B_CAPS = [100, 75, 50, 30, 20, 15, 10, 7, 5]            # builder (run_policy.CAPS)
V_CAPS = [60, 40, 25, 17, 12]                           # verifier (verify/run_extra.py, verify/run_capmon_dense.py)
D_CAPS = [72, 70, 68, 66, 64, 62]                       # this folder
ALL = sorted(B_CAPS + V_CAPS + D_CAPS, reverse=True)
PAPER = sorted(B_CAPS + V_CAPS, reverse=True)
GATE, TEAM = 'g1_q0.1', 'g1mon_q0.1'
G1_ARMS = [f'g1_q{q}' for q in ('0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6')]


def load(pattern, arms=None, n=107):
    files = sorted(glob.glob(pattern))
    assert len(files) == n, (pattern, len(files))
    fr = []
    for p in files:
        d = pd.read_parquet(p, columns=COLS)
        fr.append(d if arms is None else d[d.arm.isin(arms)])
    return pd.concat(fr, ignore_index=True), files


main, f_main = load(f'{LP}/work/arms_main-*.parquet', ['R0'] + [f'cap_N{N}' for N in B_CAPS] + G1_ARMS)
team, f_team = load(f'{LP}/work/arms_team-*.parquet', ['mon_m5_15'] + [f'capmon_N{N}' for N in B_CAPS] + [a.replace('g1_', 'g1mon_') for a in G1_ARMS])
extra, f_extra = load(f'{LP}/verify/work/arms_extra-*.parquet', [f'cap_N{N}' for N in V_CAPS])
capmonx, f_cmx = load(f'{LP}/verify/work/arms_capmonx-*.parquet')
dense, f_dense = load(f'{HERE}/work/arms_dense-*.parquet')
allrows = pd.concat([main, team, extra, capmonx, dense], ignore_index=True)
assert allrows.seed.max() == -1
assert allrows.groupby('arm').size().nunique() == 1, allrows.groupby('arm').size()

R0 = allrows[allrows.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
assert R0.start_ms.min() >= int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
assert R0.end_ms.max() <= int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
EPI = pd.MultiIndex.from_frame(R0[['account', 'episode']])
n_ep = len(R0)
accounts, tcode = np.unique(R0.account, return_inverse=True)
n_tr = np.bincount(tcode)
w = np.minimum(1.0, 10.0 / n_tr[tcode])
days, dcode = np.unique(R0.start_ms // DAY, return_inverse=True)
rng_t, rng_d = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.stack([np.bincount(rng_t.integers(0, len(accounts), len(accounts)), minlength=len(accounts)) for _ in range(DRAWS)])
Cd = np.stack([np.bincount(rng_d.integers(0, len(days), len(days)), minlength=len(days)) for _ in range(DRAWS)])
X = np.vstack([w[None, :], Ct[:, tcode] * w, Cd[:, dcode] * w])        # row 0 point, 1..200 trader draws, 201..400 day draws
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)
SUMX = X.sum(1)
GROUPS = {a: g for a, g in allrows.groupby('arm')}


def aligned(arm):
    g = GROUPS[arm].set_index(['account', 'episode']).reindex(EPI)
    assert g.destroyed.notna().all(), f'{arm}: episodes missing'
    return g


B = aligned('R0')
D0, L0, E0, INC0, N0 = (B[c].to_numpy() for c in ('destroyed', 'liq_events', 'exposure', 'increase_orders', 'increase_notional'))


def stats(arm):
    a = aligned(arm)
    D, P, Lq = a.destroyed.to_numpy(), a.posted.to_numpy(), a.liq_events.to_numpy()
    half = ((D >= 0.5 * P) & (P > 0)).astype(float)
    closes = (a.policy_closes.to_numpy() > 0).astype(float)
    trims = (a.policy_trims.to_numpy() > 0).astype(float)
    return dict(liq_avoided=1 - X @ Lq / (X @ L0), destroyed_pct=X @ D / (X @ D0), half_lost=X @ half / SUMX,
                episodes_with_liq=X @ (Lq > 0) / SUMX, liq_per_episode=X @ Lq / SUMX,
                orders_cut=X @ a.cut_orders.to_numpy() / (X @ INC0), notional_clipped=X @ a.cut_notional.to_numpy() / (X @ N0),
                exposure_removed=1 - X @ a.exposure.to_numpy() / (X @ E0), episodes_closed_or_trimmed=X @ np.maximum(closes, trims) / SUMX)


ARMS = ['R0', 'mon_m5_15'] + G1_ARMS + [a.replace('g1_', 'g1mon_') for a in G1_ARMS] + [f'cap_N{N}' for N in ALL] + [f'capmon_N{N}' for N in ALL]
S = {a: stats(a) for a in ARMS}
HARM = ['liq_avoided', 'destroyed_pct', 'half_lost', 'episodes_with_liq']
COST = ['orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_closed_or_trimmed']
ci_t = lambda v: [float(np.nanpercentile(v[T_ROWS], 2.5)), float(np.nanpercentile(v[T_ROWS], 97.5))]
ci_d = lambda v: [float(np.nanpercentile(v[D_ROWS], 2.5)), float(np.nanpercentile(v[D_ROWS], 97.5))]


def wider(v):
    a, b = ci_t(v), ci_d(v)
    return (b, 'day') if (b[1] - b[0]) > (a[1] - a[0]) else (a, 'trader')


def summ(v):
    cw, which = wider(v) if np.isfinite(v[0]) else ([np.nan, np.nan], '')
    return dict(point=float(v[0]), ci_trader=ci_t(v), ci_day=ci_d(v), ci_wider=cw, wider=which,
                draws_finite=int(np.isfinite(v[1:]).sum()))


FAM = {'cap_real': ['R0'] + [f'cap_N{N}' for N in ALL], 'cap_paper14': ['R0'] + [f'cap_N{N}' for N in PAPER],
       'cap_builder9': ['R0'] + [f'cap_N{N}' for N in B_CAPS],
       'capmon_real': ['mon_m5_15'] + [f'capmon_N{N}' for N in ALL], 'capmon_paper14': ['mon_m5_15'] + [f'capmon_N{N}' for N in PAPER],
       'capmon_builder9': ['mon_m5_15'] + [f'capmon_N{N}' for N in B_CAPS],
       'g1': ['R0'] + G1_ARMS, 'g1mon': ['mon_m5_15'] + [a.replace('g1_', 'g1mon_') for a in G1_ARMS]}


def interp_family(fam, xm, ym, xt):
    """analyze.interp_family: per bootstrap row, the family's ym interpolated piecewise-linearly at xt; NaN outside its range."""
    arms = FAM[fam] if isinstance(fam, str) else fam
    xs = np.stack([S[a][xm] for a in arms], 1)
    ys = np.stack([S[a][ym] for a in arms], 1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        o = np.argsort(xs[r], kind='stable')
        xr, yr = xs[r][o], ys[r][o]
        if xr[0] - 1e-9 <= xt[r] <= xr[-1] + 1e-9:
            out[r] = np.interp(xt[r], xr, yr)
    return out


def hull_family(fam, xm, ym, xt, upper=True):
    """Per bootstrap row: the upper (lower) concave (convex) envelope of the family's points, evaluated at xt (the best
    frontier reachable by mixing two caps across episodes). Used only as a robustness row."""
    arms = FAM[fam]
    xs = np.stack([S[a][xm] for a in arms], 1)
    ys = np.stack([S[a][ym] for a in arms], 1) * (1 if upper else -1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        o = np.argsort(xs[r], kind='stable')
        pts = list(zip(xs[r][o], ys[r][o]))
        hull = []
        for p in pts:                                  # monotone chain, upper hull
            while len(hull) >= 2 and (hull[-1][0] - hull[-2][0]) * (p[1] - hull[-2][1]) - (hull[-1][1] - hull[-2][1]) * (p[0] - hull[-2][0]) >= 0:
                hull.pop()
            hull.append(p)
        hx, hy = np.array([h[0] for h in hull]), np.array([h[1] for h in hull])
        if hx[0] - 1e-9 <= xt[r] <= hx[-1] + 1e-9:
            out[r] = np.interp(xt[r], hx, hy) * (1 if upper else -1)
    return out


R = dict(scope=dict(period='test quarter: episodes starting and ending 2024-10-01 .. 2025-01-01', episodes=int(n_ep),
                    traders=int(len(accounts)), days=int(len(days)), draws_trader=DRAWS, draws_day=DRAWS,
                    weights='w = min(1, 10 / trader test-quarter episodes)', seeds='trader rng 0, day rng 1 (as analyze.py)',
                    engine='liquidation_engine/sim_engine_fixed.py, LIQ_FIXES=AB',
                    arms_per_file={'arms_main': len(f_main), 'arms_team': len(f_team), 'arms_extra': len(f_extra),
                                   'arms_capmonx': len(f_cmx), 'arms_dense': len(f_dense)},
                    rows_per_arm=int(allrows.groupby('arm').size().iloc[0])))

# ---------- reproduction of the stored frontiers ----------
fr0 = pd.read_csv(f'{LP}/frontier.csv').drop_duplicates('arm').set_index('arm')
fx = pd.read_csv(f'{LP}/verify/frontier_extra.csv').set_index('arm')
rep = {}
for a in ARMS:
    if a in fr0.index:
        diffs = []
        for m in ('orders_cut', 'notional_clipped', 'liq_avoided', 'destroyed_pct', 'half_lost'):
            diffs += [abs(S[a][m][0] - fr0.loc[a, m]), abs(ci_t(S[a][m])[0] - fr0.loc[a, f'{m}_lo']), abs(ci_t(S[a][m])[1] - fr0.loc[a, f'{m}_hi']),
                      abs(ci_d(S[a][m])[0] - fr0.loc[a, f'{m}_day_lo']), abs(ci_d(S[a][m])[1] - fr0.loc[a, f'{m}_day_hi'])]
        rep[a] = dict(source='liquidation_policy/frontier.csv (points, trader and day CIs)', max_abs_diff=float(max(diffs)))
    elif a in fx.index:
        diffs = [abs(S[a][m][0] - fx.loc[a, m]) for m in ('orders_cut', 'notional_clipped', 'liq_avoided', 'destroyed_pct', 'half_lost')]
        rep[a] = dict(source='liquidation_policy/verify/frontier_extra.csv (points only; its CIs use other draws)', max_abs_diff=float(max(diffs)))
R['reproduction'] = rep
R['smoke_bit_identical'] = json.load(open(f'{HERE}/work/smoke/compare.json'))

# ---------- frontier_dense.csv: every replayed cap and cap + monitor ----------
rows = []
for fam, arms in (('cap', FAM['cap_real']), ('capmon', FAM['capmon_real']), ('g1', ['R0'] + G1_ARMS),
                  ('g1mon', ['mon_m5_15'] + [a.replace('g1_', 'g1mon_') for a in G1_ARMS])):
    for a in arms:
        N = int(a.split('_N')[1]) if '_N' in a else None
        src = ('this folder (work/arms_dense)' if N in D_CAPS else 'verifier (verify/work/arms_extra or arms_capmonx)' if N in V_CAPS
               else 'builder (work/arms_main or arms_team)')
        row = dict(family=fam, arm=a, N=N, source=src)
        for m in COST + HARM:
            v = S[a][m]
            row[m] = float(v[0])
            row[f'{m}_lo'], row[f'{m}_hi'] = ci_t(v)
            row[f'{m}_day_lo'], row[f'{m}_day_hi'] = ci_d(v)
        rows.append(row)
FR = pd.DataFrame(rows)
FR.to_csv(f'{HERE}/frontier_dense.csv', index=False)
R['frontier_points'] = {r['arm']: dict(source=r['source'], **{m: dict(point=r[m], ci_trader=[r[f'{m}_lo'], r[f'{m}_hi']], ci_day=[r[f'{m}_day_lo'], r[f'{m}_day_hi']])
                                                             for m in ('orders_cut', 'notional_clipped', 'liq_avoided', 'destroyed_pct', 'half_lost')})
                        for r in rows}


# ---------- the two headline points ----------
def headline(gate, fam_real, fam_paper, fam_builder, fam_gate, xm='orders_cut'):
    xg = S[gate][xm]
    caps = [a for a in FAM[fam_real] if a.startswith('cap')]
    pts = sorted(((float(S[a][xm][0]), a) for a in caps))
    below = max((p for p in pts if p[0] < xg[0]), default=None)
    above = min((p for p in pts if p[0] > xg[0]), default=None)
    out = dict(gate=gate, matched_on=xm, gate_cost=summ(xg), gate_harm={m: summ(S[gate][m]) for m in HARM})
    if below is None or above is None:
        out['bracket'] = None
        return out
    lo, hi = below[1], above[1]
    inside = (S[lo][xm] <= xg) & (xg <= S[hi][xm])
    out['bracket'] = dict(below=lo, above=hi, below_cost=summ(S[lo][xm]), above_cost=summ(S[hi][xm]),
                          draws_gate_inside_bracket_trader=int(inside[T_ROWS].sum()), draws_gate_inside_bracket_day=int(inside[D_ROWS].sum()),
                          below_harm={m: summ(S[lo][m]) for m in HARM}, above_harm={m: summ(S[hi][m]) for m in HARM})
    # raw paired differences against the replayed caps nearest below and above (no interpolation at all)
    out['vs_cap_below'] = dict(cost_diff=summ(xg - S[lo][xm]), **{m: summ(S[gate][m] - S[lo][m]) for m in HARM})
    out['vs_cap_above'] = dict(cost_diff=summ(xg - S[hi][xm]), **{m: summ(S[gate][m] - S[hi][m]) for m in HARM})
    # matched: the replayed-cap frontier (all real arms), the paper's 14-point frontier (75 -> 60 chord here), the builder's 9-point one
    res = {}
    for m in HARM:
        F_real = interp_family(fam_real, xm, m, xg)
        F_pair = interp_family([lo, hi], xm, m, xg)
        F_paper = interp_family(fam_paper, xm, m, xg)
        F_build = interp_family(fam_builder, xm, m, xg)
        F_hull = hull_family(fam_real, xm, m, xg, upper=(m == 'liq_avoided'))
        G_hull = hull_family(fam_gate, xm, m, xg, upper=(m == 'liq_avoided'))
        res[m] = dict(frontier_real=summ(F_real), frontier_pair_only=summ(F_pair), frontier_paper14=summ(F_paper), frontier_builder9=summ(F_build),
                      frontier_hull=summ(F_hull),
                      margin_vs_real=summ(S[gate][m] - F_real), margin_vs_pair_only=summ(S[gate][m] - F_pair),
                      margin_vs_paper14=summ(S[gate][m] - F_paper), margin_vs_builder9=summ(S[gate][m] - F_build),
                      margin_vs_hull=summ(S[gate][m] - F_hull), gate_family_hull=summ(G_hull), hull_vs_hull=summ(G_hull - F_hull),
                      # positive = the 75 -> 60 chord put the cap below the replayed caps, i.e. it flattered the gate (for
                      # liquidations avoided; for destroyed % and losing-half lower is better, so the sign reads the other way)
                      real_minus_paper14=summ(F_real - F_paper), real_minus_builder9=summ(F_real - F_build))
    out['matched'] = res
    return out


H = {'g1': headline(GATE, 'cap_real', 'cap_paper14', 'cap_builder9', 'g1'),
     'g1mon': headline(TEAM, 'capmon_real', 'capmon_paper14', 'capmon_builder9', 'g1mon'),
     'g1_notional': headline(GATE, 'cap_real', 'cap_paper14', 'cap_builder9', 'g1', 'notional_clipped'),
     'g1mon_notional': headline(TEAM, 'capmon_real', 'capmon_paper14', 'capmon_builder9', 'g1mon', 'notional_clipped')}
R['headline'] = H


# ---------- shape of the frontier between 75x and 60x (and its neighbours 100x and 50x) ----------
def shape(prefix, anchor):
    chain = [anchor] + [f'{prefix}_N{N}' for N in ALL if 50 <= N <= 100]
    chain = sorted(chain, key=lambda a: S[a]['orders_cut'][0])
    out = dict(chain=chain)
    for m in ('liq_avoided', 'destroyed_pct', 'half_lost'):
        segs = []
        for a, b in zip(chain[:-1], chain[1:]):
            dx = S[b]['orders_cut'] - S[a]['orders_cut']
            slope = (S[b][m] - S[a][m]) / dx
            segs.append(dict(left=a, right=b, d_orders_cut=summ(dx), slope=summ(slope)))
        # second differences of consecutive slopes (negative = concave there, for liquidations avoided)
        curv = []
        for i in range(len(chain) - 2):
            a, b, c = chain[i], chain[i + 1], chain[i + 2]
            s1 = (S[b][m] - S[a][m]) / (S[b]['orders_cut'] - S[a]['orders_cut'])
            s2 = (S[c][m] - S[b][m]) / (S[c]['orders_cut'] - S[b]['orders_cut'])
            curv.append(dict(triple=[a, b, c], slope_change=summ(s2 - s1)))
        # each new arm's deviation from the 75 -> 60 chord (evaluated at the arm's own orders cut)
        c75, c60 = f'{prefix}_N75', f'{prefix}_N60'
        dev = {}
        for N in D_CAPS:
            a = f'{prefix}_N{N}'
            ch = interp_family([c75, c60], 'orders_cut', m, S[a]['orders_cut'])
            dev[a] = summ(S[a][m] - ch)
        # chord 75 -> 60 vs the real piecewise frontier: mean vertical gap over the interval (trapezoid on a fine grid)
        xs75, xs60 = S[c75]['orders_cut'], S[c60]['orders_cut']
        gap = np.full(len(xs75), np.nan)
        fam = [anchor] + [f'{prefix}_N{N}' for N in ALL]
        xsall = np.stack([S[a]['orders_cut'] for a in fam], 1)
        ysall = np.stack([S[a][m] for a in fam], 1)
        for r in range(len(xs75)):
            g = np.linspace(xs75[r], xs60[r], 201)
            o = np.argsort(xsall[r], kind='stable')
            real = np.interp(g, xsall[r][o], ysall[r][o])
            chord = S[c75][m][r] + (S[c60][m][r] - S[c75][m][r]) * (g - xs75[r]) / (xs60[r] - xs75[r])
            gap[r] = np.trapezoid(real - chord, g) / (g[-1] - g[0])
        # vertices of the upper (liq avoided) / lower (destroyed, losing half) envelope of the whole family, point estimate
        sgn = 1 if m == 'liq_avoided' else -1
        pts = sorted((float(S[a]['orders_cut'][0]), sgn * float(S[a][m][0]), a) for a in fam)
        hull = []
        for p in pts:
            while len(hull) >= 2 and (hull[-1][0] - hull[-2][0]) * (p[1] - hull[-2][1]) - (hull[-1][1] - hull[-2][1]) * (p[0] - hull[-2][0]) >= 0:
                hull.pop()
            hull.append(p)
        mono = all(sgn * (S[b][m][0] - S[a][m][0]) >= 0 for a, b in zip(chain[:-1], chain[1:]))
        out[m] = dict(segments=segs, slope_changes=curv, deviation_from_chord_75_60=dev, mean_gap_real_minus_chord=summ(gap),
                      envelope_vertices_point=[h[2] for h in hull], monotone_in_chain=bool(mono))
    return out


R['shape'] = {'cap': shape('cap', 'R0'), 'capmon': shape('capmon', 'mon_m5_15')}
json.dump(R, open(f'{HERE}/results.json', 'w'), indent=1, default=float)


# ---------- quick tables for the write-up ----------
def pc(d, k=1, sign=False):
    f = f'{{:{"+" if sign else ""}.{k}f}}'
    return f"{f.format(d['point'] * 100)} [{f.format(d['ci_trader'][0] * 100)}, {f.format(d['ci_trader'][1] * 100)}] [{f.format(d['ci_day'][0] * 100)}, {f.format(d['ci_day'][1] * 100)}]"


md = ['| Arm | Orders cut | Notional clipped | Liq. avoided | Destroyed % of R0 | Losing >= 50% |', '|---|---|---|---|---|---|']
for fam in ('cap', 'capmon'):
    for r in rows:
        if r['family'] == fam and (r['N'] is None or 50 <= r['N'] <= 100):
            md.append(f"| {r['arm']} | " + ' | '.join(pc(dict(point=r[m], ci_trader=[r[m + '_lo'], r[m + '_hi']], ci_day=[r[m + '_day_lo'], r[m + '_day_hi']]), 2)
                                                    for m in ('orders_cut', 'notional_clipped', 'liq_avoided', 'destroyed_pct', 'half_lost')) + ' |')
for a in (GATE, TEAM):
    md.append(f"| {a} | " + ' | '.join(pc(summ(S[a][m]), 2) for m in ('orders_cut', 'notional_clipped', 'liq_avoided', 'destroyed_pct', 'half_lost')) + ' |')
md.append('')
for k, h in H.items():
    md.append(f"### {k} (matched on {h['matched_on']}; gate cost {pc(h['gate_cost'], 2)})")
    if not h.get('bracket'):
        md.append('no bracket')
        continue
    b = h['bracket']
    md.append(f"bracket: below {b['below']} {pc(b['below_cost'], 2)}, above {b['above']} {pc(b['above_cost'], 2)}; draws inside: trader {b['draws_gate_inside_bracket_trader']}, day {b['draws_gate_inside_bracket_day']}")
    for m in HARM:
        r = h['matched'][m]
        md.append(f"- {m}: gate {pc(h['gate_harm'][m], 2)} | vs below {pc(h['vs_cap_below'][m], 2, True)} | vs above {pc(h['vs_cap_above'][m], 2, True)} | "
                  f"real frontier {pc(r['frontier_real'], 2)} margin {pc(r['margin_vs_real'], 2, True)} | pair-only margin {pc(r['margin_vs_pair_only'], 2, True)} | "
                  f"paper14 {pc(r['frontier_paper14'], 2)} margin {pc(r['margin_vs_paper14'], 2, True)} | builder9 margin {pc(r['margin_vs_builder9'], 2, True)} | "
                  f"hull margin {pc(r['margin_vs_hull'], 2, True)} | G1-family hull {pc(r['gate_family_hull'], 2)} hull-hull {pc(r['hull_vs_hull'], 2, True)} | real - paper14 {pc(r['real_minus_paper14'], 2, True)}")
    md.append(f"- cost diff vs below {pc(h['vs_cap_below']['cost_diff'], 2, True)}, vs above {pc(h['vs_cap_above']['cost_diff'], 2, True)}")
for fam in ('cap', 'capmon'):
    sh = R['shape'][fam]
    md.append(f"\n### shape {fam}: chain {sh['chain']}")
    for m in ('liq_avoided', 'destroyed_pct', 'half_lost'):
        md.append(f"- {m}: mean gap real - chord(75,60) {pc(sh[m]['mean_gap_real_minus_chord'], 2, True)}; monotone {sh[m]['monotone_in_chain']}; envelope {sh[m]['envelope_vertices_point']}")
        for s in sh[m]['segments']:
            md.append(f"  - slope {s['left']} -> {s['right']}: d orders {s['d_orders_cut']['point'] * 100:.2f} pts; slope {s['slope']['point']:.3f} "
                      f"[{s['slope']['ci_trader'][0]:.3f}, {s['slope']['ci_trader'][1]:.3f}] [{s['slope']['ci_day'][0]:.3f}, {s['slope']['ci_day'][1]:.3f}]")
        for c in sh[m]['slope_changes']:
            d = c['slope_change']
            md.append(f"  - slope change at {c['triple'][1]}: {d['point']:+.3f} [{d['ci_trader'][0]:+.3f}, {d['ci_trader'][1]:+.3f}] [{d['ci_day'][0]:+.3f}, {d['ci_day'][1]:+.3f}]")
        for a, d in sh[m]['deviation_from_chord_75_60'].items():
            md.append(f"  - {a} minus chord: {pc(d, 2, True)}")
md.append('\nreproduction max abs diff: ' + ', '.join(f"{a} {v['max_abs_diff']:.2e}" for a, v in rep.items()))
open(f'{HERE}/work/analysis_tables.md', 'w').write('\n'.join(md) + '\n')
print('\n'.join(md))
