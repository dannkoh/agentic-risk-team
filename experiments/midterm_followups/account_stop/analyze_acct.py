"""Account stop and lock on the test quarter: every measure against R0 and the matched comparison against the G1 gate and
leg-cap frontiers at the account-stop arm's own orders cut. Same weights, bootstraps and matched-comparison method as
liquidation_policy/analyze.py (w = min(1, 10 / trader's test-quarter episodes); 200 whole-trader draws with
default_rng(0), 200 calendar-day draws with default_rng(1), drawn in the same order; piecewise-linear interpolation of a
family's harm at the compared arm's cost inside each draw; paired difference; the wider of the two intervals).

Inputs (read-only): liquidation_policy/work/arms_main-*.parquet (R0, cap_N*, g1_q*), arms_team-*.parquet (mon_m5_15,
capmon_N*, g1mon_q*), liquidation_policy/verify/work/arms_extra-*.parquet (dense caps N = 60, 40, 25, 17, 12),
verify/work/arms_capmonx-*.parquet (dense cap + monitor), and this folder's work/arms_acct-*.parquet.

python -B analyze_acct.py -> results.json, work/tables.md, work/frontier_points.csv
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
POL = REPO_ROOT + '/experiments/liquidation_policy'
DRAWS = 200
DAY = 86_400_000
TH = json.load(open(f'{POL}/work/thresholds.json'))
LEVELS = [str(q) for q in TH['cut_levels']]
CAPS = [5, 7, 10, 15, 20, 30, 50, 75, 100]
XCAPS = [60, 40, 25, 17, 12]
NUM = ['destroyed', 'destroyed_ub', 'posted', 'out', 'ledger_net', 'liq_events', 'liq_coll', 'policy_closes', 'policy_trims',
       'increase_orders', 'cut_orders', 'cut_notional', 'increase_notional', 'exposure', 'refused']
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'stopped_ms'] + NUM
ACCT = ['acct_phi25', 'acct_phi50', 'acctmon_phi25', 'acctmon_phi50']


def load(pattern, arms=None):
    files = sorted(glob.glob(pattern))
    assert len(files) == 107, (pattern, len(files))
    fr = []
    for p in files:
        t = pd.read_parquet(p, columns=COLS)
        fr.append(t if arms is None else t[t.arm.isin(arms)])
    return pd.concat(fr, ignore_index=True)


main_arms = ['R0'] + [f'cap_N{N}' for N in CAPS] + [f'g1_q{q}' for q in LEVELS]
team_arms = ['mon_m5_15'] + [f'capmon_N{N}' for N in CAPS] + [f'g1mon_q{q}' for q in LEVELS]
allrows = pd.concat([load(f'{POL}/work/arms_main-*.parquet', main_arms), load(f'{POL}/work/arms_team-*.parquet', team_arms),
                     load(f'{POL}/verify/work/arms_extra-*.parquet', [f'cap_N{N}' for N in XCAPS]),
                     load(f'{POL}/verify/work/arms_capmonx-*.parquet'), load(f'{HERE}/work/arms_acct-*.parquet')], ignore_index=True)

R0 = allrows[allrows.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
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


def aligned(arm):
    g = allrows[allrows.arm == arm]
    assert len(g) == n_ep and g.seed.max() < 0, (arm, len(g))
    g = g.set_index(['account', 'episode']).reindex(EPI)
    assert g.destroyed.notna().all(), f'{arm}: episodes missing'
    return g


B = aligned('R0')
D0, L0, E0 = B.destroyed.to_numpy(), B.liq_events.to_numpy(), B.exposure.to_numpy()
INC0, N0, NET0, LC0 = B.increase_orders.to_numpy(), B.increase_notional.to_numpy(), B.ledger_net.to_numpy(), B.liq_coll.to_numpy()


def stats(arm):
    """analyze.stats plus episodes_stopped (the account line fired) and refused-in-full orders."""
    a = aligned(arm)
    D, P, Lq = a.destroyed.to_numpy(), a.posted.to_numpy(), a.liq_events.to_numpy()
    share = np.where(P > 0, D / np.where(P > 0, P, 1), 0.0)
    half = ((D >= 0.5 * P) & (P > 0)).astype(float)
    closes = (a.policy_closes.to_numpy() > 0).astype(float)
    trims = (a.policy_trims.to_numpy() > 0).astype(float)
    stopped = a.stopped_ms.notna().to_numpy().astype(float)
    net = a.ledger_net.to_numpy()
    return dict(
        liq_avoided=1 - X @ Lq / (X @ L0), liq_per_episode=X @ Lq / SUMX, episodes_with_liq=X @ (Lq > 0) / SUMX,
        destroyed_pct=X @ D / (X @ D0), destroyed_musd=X @ D / 1e6, half_lost=X @ half / SUMX, mean_share=X @ share / SUMX,
        orders_cut=X @ a.cut_orders.to_numpy() / (X @ INC0), notional_clipped=X @ a.cut_notional.to_numpy() / (X @ N0),
        exposure_removed=1 - X @ a.exposure.to_numpy() / (X @ E0), episodes_closed=X @ closes / SUMX, episodes_trimmed=X @ trims / SUMX,
        episodes_closed_or_trimmed=X @ np.maximum(closes, trims) / SUMX, net_musd=X @ net / 1e6, net_vs_R0_musd=X @ (net - NET0) / 1e6,
        liq_coll_avoided=1 - X @ a.liq_coll.to_numpy() / (X @ LC0), posted_musd=X @ P / 1e6,
        destroyed_ub_pct=X @ a.destroyed_ub.to_numpy() / (X @ B.destroyed_ub.to_numpy()),
        episodes_stopped=X @ stopped / SUMX, orders_refused=X @ a.refused.to_numpy() / (X @ INC0))


ci_t = lambda v: [float(np.nanpercentile(v[T_ROWS], 2.5)), float(np.nanpercentile(v[T_ROWS], 97.5))]
ci_d = lambda v: [float(np.nanpercentile(v[D_ROWS], 2.5)), float(np.nanpercentile(v[D_ROWS], 97.5))]


def summ(v):
    return dict(point=float(v[0]), ci_trader=ci_t(v), ci_day=ci_d(v))


def wider(v):
    a, b = ci_t(v), ci_d(v)
    return (b, 'day') if (b[1] - b[0]) > (a[1] - a[0]) else (a, 'trader')


arm_names = list(dict.fromkeys(allrows.arm))
arm_names = [a for a in arm_names if a != 'R0chk']
S = {a: stats(a) for a in arm_names}

# R0chk (this folder's as-traded replay) must equal the stored R0 row for row
chk = aligned('R0chk')
r0_check = {c: float(np.nanmax(np.abs(chk[c].to_numpy(float) - B[c].to_numpy(float)))) for c in NUM}

FAM = {'cap': ['R0'] + [f'cap_N{N}' for N in CAPS[::-1]],
       'cap_dense': ['R0'] + [f'cap_N{N}' for N in sorted(CAPS + XCAPS, reverse=True)],
       'g1': ['R0'] + [f'g1_q{q}' for q in LEVELS],
       'capmon': ['mon_m5_15'] + [f'capmon_N{N}' for N in CAPS[::-1]],
       'capmon_dense': ['mon_m5_15'] + [f'capmon_N{N}' for N in sorted(CAPS + XCAPS, reverse=True)],
       'g1mon': ['mon_m5_15'] + [f'g1mon_q{q}' for q in LEVELS]}
for k, v in FAM.items():
    assert all(a in S for a in v), (k, [a for a in v if a not in S])
HARM = ['liq_avoided', 'destroyed_pct', 'half_lost', 'mean_share', 'episodes_with_liq', 'liq_coll_avoided']
COSTS = ['orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_closed_or_trimmed', 'net_vs_R0_musd']


def interp_family(fam, xm, ym, xt):
    """analyze.interp_family: per bootstrap row, the family's ym interpolated (piecewise linear) at xt; NaN outside its range."""
    arms = FAM[fam]
    xs = np.stack([S[a][xm] for a in arms], 1)
    ys = np.stack([S[a][ym] for a in arms], 1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        o = np.argsort(xs[r], kind='stable')
        xr, yr = xs[r][o], ys[r][o]
        if xr[0] - 1e-9 <= xt[r] <= xr[-1] + 1e-9:
            out[r] = np.interp(xt[r], xr, yr)
    return out


def compare(arm, fam, xm, measures):
    xt = S[arm][xm]
    out = dict(family=fam, family_arms=FAM[fam], matched_on=xm, cost_value=summ(xt))
    for ym in measures:
        iv = interp_family(fam, xm, ym, xt)
        d = S[arm][ym] - iv
        cw, which = wider(d) if np.isfinite(d[0]) else ([np.nan, np.nan], '')
        out[ym] = dict(arm=float(S[arm][ym][0]), interpolated=float(iv[0]), interpolated_ci_trader=ci_t(iv) if np.isfinite(iv[0]) else None,
                       diff=float(d[0]), ci_trader=ci_t(d), ci_day=ci_d(d), wider=which, ci_wider=cw,
                       outside_range=bool(not np.isfinite(iv[0])), draws_outside_range=int(np.isnan(iv[1:]).sum()))
    return out


MEAS = HARM + [m for m in COSTS if m != 'orders_cut']
COMP = {}
for a in ACCT:
    fams = ['g1', 'cap', 'cap_dense'] + (['g1mon', 'capmon', 'capmon_dense'] if a.startswith('acctmon') else [])
    for fam in fams:
        for xm in ('orders_cut', 'notional_clipped'):
            ms = [m for m in MEAS if m != xm] + (['orders_cut'] if xm != 'orders_cut' else [])
            COMP[f'{a}|{fam}|{xm}'] = compare(a, fam, xm, ms)
# reproduction check of the published headline (G1 q = 0.10 against the 9-point and the 14-point cap frontier)
REPRO = {f'g1_q0.1|{f}|orders_cut': compare('g1_q0.1', f, 'orders_cut', ['liq_avoided', 'destroyed_pct', 'half_lost']) for f in ('cap', 'cap_dense')}

# direct paired differences between the account-stop arms and the monitor alone / each other
PAIR = {}
for a, b in (('acctmon_phi25', 'mon_m5_15'), ('acctmon_phi50', 'mon_m5_15'), ('acct_phi25', 'acct_phi50'), ('acctmon_phi25', 'acctmon_phi50'),
             ('acctmon_phi25', 'acct_phi25'), ('acctmon_phi50', 'acct_phi50')):
    PAIR[f'{a}-{b}'] = {m: dict(diff=float((S[a][m] - S[b][m])[0]), ci_trader=ci_t(S[a][m] - S[b][m]), ci_day=ci_d(S[a][m] - S[b][m]),
                                ci_wider=wider(S[a][m] - S[b][m])[0])
                        for m in HARM + COSTS + ['destroyed_musd']}

LABEL = {'R0': 'R0 as traded', 'mon_m5_15': 'Distance monitor 5% / 15 min alone',
         'acct_phi25': 'Account stop + lock, phi = 0.25', 'acct_phi50': 'Account stop + lock, phi = 0.50',
         'acctmon_phi25': 'Account stop phi = 0.25 + monitor', 'acctmon_phi50': 'Account stop phi = 0.50 + monitor'}
R = dict(scope=dict(period='test quarter: episodes starting and ending 2024-10-01 .. 2025-01-01', episodes=int(n_ep),
                    traders=int(len(accounts)), days=int(len(days)), weights='w = min(1, 10 / trader test-quarter episodes)',
                    draws=DRAWS, bootstrap_seeds=dict(trader=0, day=1),
                    engine='liquidation_engine/sim_engine_fixed.py, LIQ_FIXES=AB, replay_episode defaults'),
         r0chk_vs_stored_R0_max_abs_diff=r0_check,
         arms={a: dict(label=LABEL.get(a, a), **{m: summ(v) for m, v in S[a].items()}) for a in ACCT + ['R0', 'mon_m5_15']},
         matched=COMP, paired=PAIR, reproduction_of_published_headline=REPRO)
json.dump(R, open(f'{HERE}/results_full.json', 'w'), indent=1, default=float)

# frontier points used (every family arm), point estimates
fp = []
for fam, arms in FAM.items():
    for a in arms:
        fp.append(dict(family=fam, arm=a, **{m: float(S[a][m][0]) for m in ['orders_cut', 'notional_clipped', 'exposure_removed', 'liq_avoided', 'destroyed_pct', 'half_lost', 'net_vs_R0_musd']}))
for a in ACCT:
    fp.append(dict(family='account_stop', arm=a, **{m: float(S[a][m][0]) for m in ['orders_cut', 'notional_clipped', 'exposure_removed', 'liq_avoided', 'destroyed_pct', 'half_lost', 'net_vs_R0_musd']}))
pd.DataFrame(fp).to_csv(f'{HERE}/work/frontier_points.csv', index=False)

# ---------- tables ----------
md = []
p3 = lambda d: f"{d['point']:.3%} [{d['ci_trader'][0]:.3%}, {d['ci_trader'][1]:.3%}] [{d['ci_day'][0]:.3%}, {d['ci_day'][1]:.3%}]"
m3 = lambda d: f"{d['point']:+.3f} [{d['ci_trader'][0]:+.3f}, {d['ci_trader'][1]:+.3f}] [{d['ci_day'][0]:+.3f}, {d['ci_day'][1]:+.3f}]"
md.append('## Arms (point [trader 95%] [day 95%])\n')
md.append('| Measure | ' + ' | '.join(LABEL[a] for a in ['R0', 'mon_m5_15'] + ACCT) + ' |\n|---|' + '---|' * (2 + len(ACCT)))
for m in ['liq_per_episode', 'liq_avoided', 'episodes_with_liq', 'liq_coll_avoided', 'destroyed_musd', 'destroyed_pct', 'destroyed_ub_pct', 'half_lost',
          'mean_share', 'orders_cut', 'orders_refused', 'notional_clipped', 'exposure_removed', 'episodes_stopped', 'episodes_closed',
          'episodes_trimmed', 'episodes_closed_or_trimmed', 'net_musd', 'net_vs_R0_musd', 'posted_musd']:
    f = m3 if m.endswith('musd') or m == 'liq_per_episode' else p3
    md.append(f'| {m} | ' + ' | '.join(f(R['arms'][a][m]) for a in ['R0', 'mon_m5_15'] + ACCT) + ' |')


def fd(d, pct=True):
    if d['outside_range']:
        return 'outside range'
    s = 100 if pct else 1
    return (f"{d['arm'] * s:.3f} / {d['interpolated'] * s:.3f} / {d['diff'] * s:+.3f} "
            f"[{d['ci_trader'][0] * s:+.3f}, {d['ci_trader'][1] * s:+.3f}] [{d['ci_day'][0] * s:+.3f}, {d['ci_day'][1] * s:+.3f}] ({d['wider']} wider)")


md.append('\n## Matched comparisons: arm / frontier interpolated / diff [trader] [day] (in points, or $M for net)\n')
md.append('| Arm | Frontier | Matched on | Cost value | Liq. avoided | Destroyed % of R0 | Losing >= 50% | Mean share destroyed | Exposure removed | Notional clipped or orders cut | Net vs R0 $M |\n|---|---|---|---|---|---|---|---|---|---|---|')
for k, c in COMP.items():
    a, fam, xm = k.split('|')
    other = 'notional_clipped' if xm == 'orders_cut' else 'orders_cut'
    md.append(f"| {a} | {fam} | {xm} | {c['cost_value']['point']:.3%} | {fd(c['liq_avoided'])} | {fd(c['destroyed_pct'])} | {fd(c['half_lost'])} | "
              f"{fd(c['mean_share'])} | {fd(c['exposure_removed'])} | {fd(c[other])} | {fd(c['net_vs_R0_musd'], False)} |")
md.append('\n## Reproduction of the published headline (G1 q = 0.10 minus cap at its orders cut)\n')
for k, c in REPRO.items():
    md.append(f"- {k}: liq {fd(c['liq_avoided'])}; destroyed {fd(c['destroyed_pct'])}")
md.append(f"\nR0chk vs stored R0, max abs diff per column: {r0_check}")
open(f'{HERE}/work/tables.md', 'w').write('\n'.join(md) + '\n')
print('\n'.join(md))
