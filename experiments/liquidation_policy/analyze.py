"""Every table of results.md: arms, frontiers, matched comparisons (gate - interpolated cap; G1 - G2; G1 - G3), chance
and oracle controls, with two bootstraps (200 draws resampling whole traders; 200 draws resampling calendar days of
episode start). Test quarter only: episodes starting and ending 2024-10-01 .. 2025-01-01.

Weights: w = min(1, 10 / the trader's test-quarter episodes); every arm on exactly the same episodes. Chance and oracle
arms with several seeds are averaged per episode first.

python -B analyze.py -> tables.md, results.json, frontier.csv, paper.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = f'{HERE}/work'
FIXED = REPO_ROOT + '/experiments/liquidation_engine/verify/work/fixed_AB'
DRAWS = 200
DAY = 86_400_000
TH = json.load(open(f'{WORK}/thresholds.json'))
LEVELS = [str(q) for q in TH['cut_levels']]
CAPS = [5, 7, 10, 15, 20, 30, 50, 75, 100]
NUM = ['destroyed', 'destroyed_ub', 'posted', 'out', 'ledger_net', 'destroyed_on_liquidated', 'liq_events', 'liq_coll', 'policy_closes',
       'policy_trims', 'leg_stops', 'increase_orders', 'cut_orders', 'cut_notional', 'increase_notional', 'exposure', 'refused_on_held']


def read(stage):
    files = sorted(glob.glob(f'{WORK}/arms_{stage}-*.parquet'))
    if len(files) != 107:   # a stage is used only when every shard is present (no silent partial samples)
        print(f'stage {stage}: {len(files)} of 107 shards present, stage NOT used', flush=True)
        return None, len(files)
    return pd.concat([pd.read_parquet(p) for p in files], ignore_index=True), len(files)


main, n_main = read('main')
team, n_team = read('team')
match, n_match = read('match')
frames = [f for f in (main, team, match) if f is not None]
allrows = pd.concat(frames, ignore_index=True)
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


def aligned(arm):
    g = allrows[allrows.arm == arm]
    if g.seed.nunique() > 1 or (g.seed.max() >= 0 and len(g) > n_ep):
        g = g.groupby(['account', 'episode'], sort=False)[NUM].mean().reset_index()
    g = g.set_index(['account', 'episode']).reindex(EPI)
    assert g.destroyed.notna().all(), f'{arm}: episodes missing'
    return g


B = aligned('R0')
D0, L0, E0 = B.destroyed.to_numpy(), B.liq_events.to_numpy(), B.exposure.to_numpy()
INC0, N0, NET0, LC0 = B.increase_orders.to_numpy(), B.increase_notional.to_numpy(), B.ledger_net.to_numpy(), B.liq_coll.to_numpy()
SUMX = X.sum(1)


def stats(arm):
    a = aligned(arm)
    D, P, Lq = a.destroyed.to_numpy(), a.posted.to_numpy(), a.liq_events.to_numpy()
    share = np.where(P > 0, D / np.where(P > 0, P, 1), 0.0)
    half = ((D >= 0.5 * P) & (P > 0)).astype(float)
    closes = (a.policy_closes.to_numpy() > 0).astype(float)
    trims = (a.policy_trims.to_numpy() > 0).astype(float)
    net = a.ledger_net.to_numpy()
    return dict(
        liq_avoided=1 - X @ Lq / (X @ L0), liq_per_episode=X @ Lq / SUMX, episodes_with_liq=X @ (Lq > 0) / SUMX,
        destroyed_pct=X @ D / (X @ D0), destroyed_musd=X @ D / 1e6, half_lost=X @ half / SUMX, mean_share=X @ share / SUMX,
        orders_cut=X @ a.cut_orders.to_numpy() / (X @ INC0), notional_clipped=X @ a.cut_notional.to_numpy() / (X @ N0),
        exposure_removed=1 - X @ a.exposure.to_numpy() / (X @ E0), episodes_closed=X @ closes / SUMX, episodes_trimmed=X @ trims / SUMX,
        episodes_closed_or_trimmed=X @ np.maximum(closes, trims) / SUMX, net_musd=X @ net / 1e6, net_vs_R0_musd=X @ (net - NET0) / 1e6,
        liq_coll_avoided=1 - X @ a.liq_coll.to_numpy() / (X @ LC0), posted_musd=X @ P / 1e6,
        destroyed_ub_pct=X @ a.destroyed_ub.to_numpy() / (X @ B.destroyed_ub.to_numpy()))


ci_t = lambda v: [float(np.nanpercentile(v[T_ROWS], 2.5)), float(np.nanpercentile(v[T_ROWS], 97.5))]
ci_d = lambda v: [float(np.nanpercentile(v[D_ROWS], 2.5)), float(np.nanpercentile(v[D_ROWS], 97.5))]


def summ(v):
    return dict(point=float(v[0]), ci_trader=ci_t(v), ci_day=ci_d(v))


def wider(v):
    a, b = ci_t(v), ci_d(v)
    return (b, 'day') if (b[1] - b[0]) > (a[1] - a[0]) else (a, 'trader')


arm_names = list(dict.fromkeys(allrows.arm))
S = {a: stats(a) for a in arm_names}
for a in [x for x in arm_names if allrows[allrows.arm == x].seed.max() >= 0]:
    pass

LABEL = {'R0': 'R0 as traded (simulated liquidations)', 'mon_m5_15': 'Distance monitor: remaining / S >= 5%, every 15 min',
         'legstop_f50': 'Per-leg stop at 50% of collateral'}
for N in CAPS:
    LABEL[f'cap_N{N}'] = f'Leg cap S <= {N} x collateral'
    LABEL[f'capmon_N{N}'] = f'Cap {N}x + distance monitor'
NAMES = {'g1': 'G1 gate, HGB A+S+T', 'g2': 'G2 gate, logistic A', 'g3': 'G3 gate, first-passage formula'}
for g, nm in NAMES.items():
    for q in LEVELS:
        thr = TH['thresholds'][g][q]
        tl = f'log p <= {thr:.2f} (p <= {np.exp(thr):.2g})' if g == 'g3' else f'p <= {thr:.4f}'
        LABEL[f'{g}_q{q}'] = f'{nm}, {tl} (train cut {float(q):.0%})'
        LABEL[f'{g}mon_q{q}'] = f'{nm} + monitor, {tl}'
for a in arm_names:
    if a.startswith('chance_'):
        LABEL[a] = f'Chance cuts matched to {a[7:]}'
    if a.startswith('oracle_'):
        LABEL[a] = f'Oracle 24 h (refuse orders whose leg R0 liquidates within 24 h), matched to {a[7:]}'
    if a.startswith('oracleep_'):
        LABEL[a] = f'Oracle episode (refuse orders whose leg R0 liquidates later in the episode), matched to {a[9:]}'

FAM = {'cap': ['R0'] + [f'cap_N{N}' for N in CAPS[::-1]], 'capmon': ['mon_m5_15'] + [f'capmon_N{N}' for N in CAPS[::-1]]}
for g in ('g1', 'g2', 'g3'):
    FAM[g] = ['R0'] + [f'{g}_q{q}' for q in LEVELS]
    FAM[f'{g}mon'] = ['mon_m5_15'] + [f'{g}mon_q{q}' for q in LEVELS]
FAM = {k: [a for a in v if a in S] for k, v in FAM.items()}
HARM = ['liq_avoided', 'destroyed_pct', 'half_lost', 'mean_share', 'episodes_with_liq']
COST = ['orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_closed_or_trimmed']


def interp_family(fam, xm, ym, xt):
    """Per bootstrap row: the family's harm ym interpolated (piecewise linear) at the target cost xt; NaN outside its range."""
    arms = FAM[fam]
    if len(arms) < 2:
        return np.full(len(xt), np.nan)
    xs = np.stack([S[a][xm] for a in arms], 1)
    ys = np.stack([S[a][ym] for a in arms], 1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        o = np.argsort(xs[r], kind='stable')
        xr, yr = xs[r][o], ys[r][o]
        if xr[0] - 1e-9 <= xt[r] <= xr[-1] + 1e-9:
            out[r] = np.interp(xt[r], xr, yr)
    return out


R = dict(scope=dict(period='test quarter of the development period: episodes starting and ending 2024-10-01 .. 2025-01-01',
                    episodes=int(n_ep), traders=int(len(accounts)), days=int(len(days)), shards_main=n_main, shards_team=n_team,
                    shards_match=n_match, weights='w = min(1, 10 / trader test-quarter episodes)', draws=DRAWS,
                    engine='liquidation_engine/sim_engine_fixed.py, LIQ_FIXES=AB, venue rule on the minute adverse extreme',
                    thresholds=TH['thresholds'], cut_levels=TH['cut_levels']))
md = []
fmtp = lambda d, f='{:.1%}': f"{f.format(d['point'])} [{f.format(d['ci_trader'][0])}, {f.format(d['ci_trader'][1])}]"
fmtd = lambda d, f='{:.1%}': f"[{f.format(d['ci_day'][0])}, {f.format(d['ci_day'][1])}]"

# ---------- validation ----------
val = {}
probe_files = sorted(glob.glob(f'{WORK}/probe-*.parquet'))
if os.path.exists(f'{WORK}/check_probe.json'):
    val['probe_vs_stored_rows'] = json.load(open(f'{WORK}/check_probe.json'))
fx = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{FIXED}/arms_main-*.parquet'))], ignore_index=True)
fx = fx[fx.start_ms >= R0.start_ms.min()]
pairs = {'R0': 'R0_as_traded', 'cap_N5': 'R2_leg_N5', 'cap_N10': 'R2_leg_N10', 'cap_N20': 'R2_leg_N20', 'cap_N50': 'R2_leg_N50',
         'legstop_f50': 'R1_leg_f50', 'mon_m5_15': 'R4_m5_15', 'capmon_N20': 'R7b_N20_m5_15'}
rep = {}
for mine, theirs in pairs.items():
    if mine not in S:
        continue
    a = aligned(mine)
    b = fx[fx.arm == theirs].set_index(['account', 'episode']).reindex(EPI)
    diffs = {c: float(np.nanmax(np.abs(a[c].to_numpy() - b[c].to_numpy()))) for c in ['destroyed', 'liq_events', 'cut_orders', 'cut_notional', 'exposure', 'ledger_net', 'policy_trims']}
    rep[mine] = dict(verifier_arm=theirs, episodes_found=int(b.destroyed.notna().sum()), max_abs_diff=diffs)
val['reproduces_verifier_fixed_AB_rows'] = rep
R['validation'] = val

# ---------- arms ----------
R['arms'] = {}
for a in arm_names:
    R['arms'][a] = dict(label=LABEL.get(a, a), **{m: summ(v) for m, v in S[a].items()})

md.append('## A. Every arm (test quarter; 95% trader-bootstrap intervals; the calendar-day intervals of every measure are in results.json)\n')
md.append('Harm: venue liquidation events avoided vs R0, collateral destroyed as % of R0, share of episodes losing >= 50% of posted collateral, mean share of own posted collateral destroyed, episodes with a liquidation. Cost (each separately): orders cut, notional clipped, exposure removed, episodes with a policy close or trim; net PnL vs R0 as a cost.\n')
md.append('| Arm | Liq. events / episode | Liq. avoided | Destroyed $M | Destroyed, % of R0 | Episodes losing >= 50% | Mean share destroyed | Episodes with a liq. | Orders cut | Notional clipped | Exposure removed | Episodes with a policy close | Episodes trimmed | Net PnL vs R0 $M |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
order = ['R0', 'legstop_f50', 'mon_m5_15'] + FAM['cap'][1:] + FAM['capmon'][1:]
for g in ('g1', 'g2', 'g3'):
    order += FAM[g][1:] + FAM[f'{g}mon'][1:]
order += [a for a in arm_names if a.startswith('chance_') or a.startswith('oracle')]
for a in order:
    if a not in S:
        continue
    r = R['arms'][a]
    md.append(f"| {LABEL.get(a, a)} | {r['liq_per_episode']['point']:.3f} | {fmtp(r['liq_avoided'])} | {r['destroyed_musd']['point']:.1f} | {fmtp(r['destroyed_pct'])} | {fmtp(r['half_lost'])} | {fmtp(r['mean_share'])} | "
              f"{r['episodes_with_liq']['point']:.1%} | {fmtp(r['orders_cut'])} | {fmtp(r['notional_clipped'])} | {fmtp(r['exposure_removed'])} | "
              f"{r['episodes_closed']['point']:.1%} | {r['episodes_trimmed']['point']:.1%} | {fmtp(r['net_vs_R0_musd'], '{:+.2f}')} |")
r0 = R['arms']['R0']
md.append(f"\nR0 on the test quarter: {n_ep:,} episodes, {len(accounts):,} traders; collateral destroyed ${r0['destroyed_musd']['point']:.2f}M "
          f"[{r0['destroyed_musd']['ci_trader'][0]:.2f}, {r0['destroyed_musd']['ci_trader'][1]:.2f}] of ${r0['posted_musd']['point']:.1f}M posted; "
          f"{r0['liq_per_episode']['point']:.4f} venue liquidations per episode, {r0['episodes_with_liq']['point']:.1%} of episodes with one, "
          f"{r0['half_lost']['point']:.1%} losing >= 50%, mean share destroyed {r0['mean_share']['point']:.1%}; net PnL ${r0['net_musd']['point']:.2f}M.")

# ---------- thresholds ----------
md.append('\n## T. Thresholds (fixed from training-quarter quantiles) and what they cut in the test quarter\n')
md.append('| Score | Training share cut q | Threshold | Test orders cut | Test notional clipped | Team (with monitor) orders cut |\n|---|---|---|---|---|---|')
for g in ('g1', 'g2', 'g3'):
    for q in LEVELS:
        a, am = f'{g}_q{q}', f'{g}mon_q{q}'
        thr = TH['thresholds'][g][q]
        ts = f'log p = {thr:.3f} (p = {np.exp(thr):.3g}; dist/sigma_day = {-__import__("scipy").stats.norm.ppf(np.exp(thr) / 2):.2f})' if g == 'g3' else f'{thr:.5f}'
        tm = f"{S[am]['orders_cut'][0]:.1%}" if am in S else 'n/a'
        md.append(f"| {NAMES[g]} | {float(q):.0%} | {ts} | {S[a]['orders_cut'][0]:.1%} | {S[a]['notional_clipped'][0]:.1%} | {tm} |")

# ---------- frontier.csv ----------
fr = []
for fam, arms in FAM.items():
    for a in arms:
        if fam not in ('cap', 'g1', 'g2', 'g3') and a == 'mon_m5_15' and fam != 'capmon':
            continue
        par = ''
        if a.startswith('cap'):
            par = a.split('_N')[1]
        elif '_q' in a:
            par = TH['thresholds'][a[:2]][a.split('_q')[1]]
        row = dict(family=fam, arm=a, label=LABEL.get(a, a), parameter=par)
        for m in COST + HARM[:3]:
            d = R['arms'][a][m]
            row[m] = d['point']
            row[f'{m}_lo'], row[f'{m}_hi'] = d['ci_trader']
            row[f'{m}_day_lo'], row[f'{m}_day_hi'] = d['ci_day']
        fr.append(row)
for a in arm_names:
    if a.startswith('chance_') or a.startswith('oracle') or a == 'legstop_f50':
        row = dict(family=a.split('_')[0], arm=a, label=LABEL.get(a, a), parameter='')
        for m in COST + HARM[:3]:
            d = R['arms'][a][m]
            row[m] = d['point']
            row[f'{m}_lo'], row[f'{m}_hi'] = d['ci_trader']
            row[f'{m}_day_lo'], row[f'{m}_day_hi'] = d['ci_day']
        fr.append(row)
pd.DataFrame(fr).drop_duplicates(['family', 'arm']).to_csv(f'{HERE}/frontier.csv', index=False)

# ---------- matched comparisons ----------
COMP = {}


def compare(arm, fam, xm):
    """arm minus the family interpolated at the arm's cost xm, for each harm measure (per bootstrap row)."""
    xt = S[arm][xm]
    out = {}
    for ym in HARM:
        iv = interp_family(fam, xm, ym, xt)
        d = S[arm][ym] - iv
        cw, which = wider(d) if np.isfinite(d[0]) else ([np.nan, np.nan], '')
        out[ym] = dict(arm=float(S[arm][ym][0]), interpolated=float(iv[0]), diff=float(d[0]), ci_trader=ci_t(d), ci_day=ci_d(d),
                       wider=which, ci_wider=cw, outside_range=bool(not np.isfinite(iv[0])))
    return dict(cost=xm, cost_value=float(xt[0]), **out)


for g in ('g1', 'g2', 'g3'):
    for q in LEVELS:
        a = f'{g}_q{q}'
        if a not in S:
            continue
        for xm in ('orders_cut', 'notional_clipped'):
            COMP[f'{a}|cap|{xm}'] = compare(a, 'cap', xm)
            if g == 'g1':
                COMP[f'{a}|g2|{xm}'] = compare(a, 'g2', xm)
                COMP[f'{a}|g3|{xm}'] = compare(a, 'g3', xm)
            if g == 'g2':
                COMP[f'{a}|g3|{xm}'] = compare(a, 'g3', xm)
        am = f'{g}mon_q{q}'
        if am in S:
            for xm in ('orders_cut', 'notional_clipped'):
                COMP[f'{am}|capmon|{xm}'] = compare(am, 'capmon', xm)
                if g == 'g1':
                    for o in ('g2mon', 'g3mon'):
                        if len(FAM[o]) > 1:
                            COMP[f'{am}|{o}|{xm}'] = compare(am, o, xm)
R['matched'] = COMP


def mtable(title, keys):
    md.append(f'\n{title}\n')
    md.append('| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |\n|---|---|---|---|---|---|---|')
    for k in keys:
        if k not in COMP:
            continue
        c = COMP[k]
        arm, vs, xm = k.split('|')
        la, de, hl = c['liq_avoided'], c['destroyed_pct'], c['half_lost']
        if la['outside_range']:
            md.append(f"| {LABEL.get(arm, arm)} | {vs} | {xm} | {c['cost_value']:.1%} | outside the {vs} frontier's range | | |")
            continue
        p = lambda d: f"{d['diff'] * 100:+.1f} [{d['ci_trader'][0] * 100:+.1f}, {d['ci_trader'][1] * 100:+.1f}] [{d['ci_day'][0] * 100:+.1f}, {d['ci_day'][1] * 100:+.1f}]"
        md.append(f"| {LABEL.get(arm, arm)} | {vs} | {xm.replace('_', ' ')} | {c['cost_value']:.1%} | {la['arm']:.1%} / {la['interpolated']:.1%} / {p(la)} | {p(de)} | {p(hl)} |")


md.append('\n## B. Matched comparisons (points; paired, inside each bootstrap draw; frontier = piecewise-linear interpolation between its arms, anchored at R0 for caps and gates and at the monitor alone for the teams)\n')
for xm in ('orders_cut', 'notional_clipped'):
    mtable(f'### Gate minus leg-cap frontier, matched on {xm.replace("_", " ")}', [f'{g}_q{q}|cap|{xm}' for g in ('g1', 'g2', 'g3') for q in LEVELS])
    mtable(f'### G1 minus G2 and G1 minus G3 (their frontiers interpolated at G1), matched on {xm.replace("_", " ")}',
           [f'g1_q{q}|{o}|{xm}' for q in LEVELS for o in ('g2', 'g3')] + [f'g2_q{q}|g3|{xm}' for q in LEVELS])
    mtable(f'### Team (gate + monitor) minus cap + monitor frontier, matched on {xm.replace("_", " ")}', [f'{g}mon_q{q}|capmon|{xm}' for g in ('g1', 'g2', 'g3') for q in LEVELS])
    mtable(f'### G1 team minus G2 / G3 team, matched on {xm.replace("_", " ")}', [f'g1mon_q{q}|{o}|{xm}' for q in LEVELS for o in ('g2mon', 'g3mon')])

# ---------- chance and oracle ----------
ctrl = {}
mj = json.load(open(f'{WORK}/match.json')) if os.path.exists(f'{WORK}/match.json') else None
if mj:
    md.append('\n## C. Chance and oracle at three G1 thresholds\n')
    md.append('| G1 arm | G1 orders cut | Chance orders cut | Oracle orders cut | Liq. avoided: G1 / chance / oracle | G1 - chance [trader] [day] | Destroyed % of R0: G1 / chance / oracle | G1 - chance | Losing >= 50%: G1 / chance / oracle | G1 - chance |\n|---|---|---|---|---|---|---|---|---|---|')
    for lv in mj['levels']:
        a = lv['arm']
        ch, orc, ore = f'chance_{a}', f'oracle_{a}', f'oracleep_{a}'
        if ch not in S or orc not in S:
            continue
        rec = dict(oracle_q=lv['oracle_q'], oracle_ep_q=lv.get('oracle_ep_q'), chance_rate=lv['rate'], pi=mj['pi'], pi_ep=mj.get('pi_ep'),
                   g1_orders_cut=float(S[a]['orders_cut'][0]), oracle_orders_cut=float(S[orc]['orders_cut'][0]),
                   oracle_ep_orders_cut=float(S[ore]['orders_cut'][0]) if ore in S else None)
        cells = []
        for m in ('liq_avoided', 'destroyed_pct', 'half_lost'):
            d = S[a][m] - S[ch][m]
            rec[f'{m}_g1_minus_chance'] = dict(diff=float(d[0]), ci_trader=ci_t(d), ci_day=ci_d(d))
            # share of the oracle's gain over R0 that each policy captures at this cut rate
            sign = 1 if m == 'liq_avoided' else -1
            base = 0.0 if m == 'liq_avoided' else (1.0 if m == 'destroyed_pct' else S['R0']['half_lost'])
            gain = lambda v: sign * (v - base)
            go = gain(S[orc][m])
            ge = gain(S[ore][m]) if ore in S else None
            shares = {}
            for nm, v in (('g1', S[a][m]), ('chance', S[ch][m]),
                          ('g2', interp_family('g2', 'orders_cut', m, S[a]['orders_cut'])),
                          ('g3', interp_family('g3', 'orders_cut', m, S[a]['orders_cut'])),
                          ('cap', interp_family('cap', 'orders_cut', m, S[a]['orders_cut']))):
                sh = gain(v) / go
                shares[nm] = dict(point=float(sh[0]), ci_trader=ci_t(sh), ci_day=ci_d(sh))
                if ge is not None:
                    she = gain(v) / ge
                    shares[nm + '_vs_oracle_ep'] = dict(point=float(she[0]), ci_trader=ci_t(she), ci_day=ci_d(she))
            rec[f'{m}_share_of_oracle_gain'] = shares
            cells.append(f"{S[a][m][0]:.1%} / {S[ch][m][0]:.1%} / {S[orc][m][0]:.1%}")
            cells.append(f"{d[0] * 100:+.1f} [{ci_t(d)[0] * 100:+.1f}, {ci_t(d)[1] * 100:+.1f}] [{ci_d(d)[0] * 100:+.1f}, {ci_d(d)[1] * 100:+.1f}]")
        ctrl[a] = rec
        md.append(f"| {LABEL.get(a, a)} | {S[a]['orders_cut'][0]:.1%} | {S[ch]['orders_cut'][0]:.1%} | {S[orc]['orders_cut'][0]:.1%} | " + ' | '.join(cells) + ' |')
    md.append('\nShare of the oracle\'s gain over R0 captured at G1\'s orders cut (G2, G3 and the cap interpolated at G1\'s orders cut). '
              'The 24 h oracle refuses every positive order once G1 cuts more than pi of the orders, so above the first level it uses fewer cuts than G1; '
              'shares against the episode oracle are in results.json:\n')
    md.append('| G1 arm | Oracle orders cut (24 h / episode) | Measure | G1 | G2 | G3 | Leg cap | Chance |\n|---|---|---|---|---|---|---|---|')
    for a, rec in ctrl.items():
        for m in ('liq_avoided', 'destroyed_pct', 'half_lost'):
            sh = rec[f'{m}_share_of_oracle_gain']
            f = lambda d: f"{d['point']:.0%} [{d['ci_trader'][0]:.0%}, {d['ci_trader'][1]:.0%}]"
            oc = f"{rec['oracle_orders_cut']:.1%} / {rec['oracle_ep_orders_cut']:.1%}" if rec['oracle_ep_orders_cut'] is not None else f"{rec['oracle_orders_cut']:.1%}"
            md.append(f"| {LABEL.get(a, a)} | {oc} | {m} | {f(sh['g1'])} | {f(sh['g2'])} | {f(sh['g3'])} | {f(sh['cap'])} | {f(sh['chance'])} |")
R['controls'] = ctrl

# ---------- gate diagnostics: how the gates cut (from the kept fractions of every sized order) ----------
import pickle  # noqa: E402
wmap = dict(zip(zip(R0.account, R0.episode), w))
kept = {}
for p in sorted(glob.glob(f'{WORK}/kept-*.pkl')):
    for arm, lst in pickle.load(open(p, 'rb')).items():
        kept.setdefault(arm, []).extend(lst)
diag = {}
md.append('\n## E. How the gates cut (main-stage gates; sized orders weighted by episode weight)\n')
md.append('| Arm | Sized orders | Cut (weighted) | Refused in full, share of cut | Mean kept tenth among cut |\n|---|---|---|---|---|')
for arm in [a for g in ('g1', 'g2', 'g3') for a in FAM[g][1:]]:
    if arm not in kept:
        continue
    ks, ws = [], []
    for a_, e_, kk in kept[arm]:
        ks.extend(kk)
        ws.extend([wmap[(a_, e_)]] * len(kk))
    ks, ws = np.array(ks), np.array(ws)
    cut = ks < 1
    diag[arm] = dict(sized=int(len(ks)), cut_share=float(ws[cut].sum() / ws.sum()), refused_share_of_cut=float(ws[cut & (ks <= 0)].sum() / ws[cut].sum()),
                     mean_kept_among_cut=float((ws[cut] * ks[cut]).sum() / ws[cut].sum()))
    d = diag[arm]
    md.append(f"| {LABEL.get(arm, arm)} | {d['sized']:,} | {d['cut_share']:.1%} | {d['refused_share_of_cut']:.1%} | {d['mean_kept_among_cut']:.2f} |")
R['gate_diagnostics'] = diag

# ---------- paper table: arms at G1's matched interference levels ----------
PT = []
levels = [lv['arm'] for lv in mj['levels']] if mj else [f'g1_q{q}' for q in ('0.1', '0.22', '0.45')]
COSTS = ['orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_closed_or_trimmed']
md.append('\n## D. Paper table: arms at G1\'s orders cut (frontier arms interpolated at the same orders cut; trader-bootstrap 95% CI)\n')
md.append('| Level (G1 arm) | Arm | Liq. avoided | Destroyed, % of R0 | Episodes losing >= 50% | Orders cut | Notional clipped | Exposure removed | Episodes closed or trimmed |\n|---|---|---|---|---|---|---|---|---|')
for a in levels:
    if a not in S:
        continue
    xt = S[a]['orders_cut']
    am = a.replace('g1_', 'g1mon_')
    entries = [('G1 gate (HGB A+S+T)', lambda m: S[a][m], a), ('G2 gate (logistic A), interpolated', lambda m: interp_family('g2', 'orders_cut', m, xt), 'g2'),
               ('G3 gate (formula), interpolated', lambda m: interp_family('g3', 'orders_cut', m, xt), 'g3'),
               ('Leg cap, interpolated', lambda m: interp_family('cap', 'orders_cut', m, xt), 'cap')]
    if f'chance_{a}' in S:
        entries.append(('Chance (matched rate and tenths)', lambda m: S[f'chance_{a}'][m], f'chance_{a}'))
        entries.append(('Oracle 24 h (refuse orders of legs R0 liquidates within 24 h)', lambda m: S[f'oracle_{a}'][m], f'oracle_{a}'))
        if f'oracleep_{a}' in S:
            entries.append(('Oracle episode (refuse orders of legs R0 liquidates later)', lambda m: S[f'oracleep_{a}'][m], f'oracleep_{a}'))
    if am in S:
        xm_ = S[am]['orders_cut']
        entries += [('G1 gate + monitor', lambda m: S[am][m], am),
                    ('G2 gate + monitor, interpolated', lambda m: interp_family('g2mon', 'orders_cut', m, xm_), 'g2mon'),
                    ('G3 gate + monitor, interpolated', lambda m: interp_family('g3mon', 'orders_cut', m, xm_), 'g3mon'),
                    ('Leg cap + monitor, interpolated', lambda m: interp_family('capmon', 'orders_cut', m, xm_), 'capmon')]
    for name, fn, src in entries:
        row = dict(level=a, level_orders_cut=float(xt[0]), arm=name, source=src)
        cells = []
        for m in ['liq_avoided', 'destroyed_pct', 'half_lost'] + COSTS:
            v = fn(m)
            row[m] = summ(v) if np.isfinite(v[0]) else None
            cells.append(fmtp(row[m]) if row[m] else 'n/a')
        PT.append(row)
        md.append(f"| {LABEL.get(a, a)} ({xt[0]:.1%} cut) | {name} | " + ' | '.join(cells) + ' |')
R['paper_table'] = PT

# ---------- headline paired differences at the paper levels ----------
md.append('\n## F. Headline paired differences at the paper levels (points; first interval trader bootstrap, second calendar-day bootstrap; the wider is starred)\n')
md.append('| Level | Comparison | Matched on | Liq. avoided diff | Destroyed (% of R0) diff | Episodes losing >= 50% diff |\n|---|---|---|---|---|---|')


def fcell(d):
    if d is None or not np.isfinite(d['diff']):
        return 'outside range'
    t, dd = d['ci_trader'], d['ci_day']
    st, sd = ('*', '') if (t[1] - t[0]) >= (dd[1] - dd[0]) else ('', '*')
    return f"{d['diff'] * 100:+.1f} [{t[0] * 100:+.1f}, {t[1] * 100:+.1f}]{st} [{dd[0] * 100:+.1f}, {dd[1] * 100:+.1f}]{sd}"


HEAD = {}
for a in levels:
    if a not in S:
        continue
    am = a.replace('g1_', 'g1mon_')
    rows_ = [(f'{a}|cap|orders_cut', 'G1 - leg cap'), (f'{a}|cap|notional_clipped', 'G1 - leg cap'),
             (f'{a}|g2|orders_cut', 'G1 - G2 (logistic A)'), (f'{a}|g2|notional_clipped', 'G1 - G2 (logistic A)'),
             (f'{a}|g3|orders_cut', 'G1 - G3 (formula)'), (f'{a}|g3|notional_clipped', 'G1 - G3 (formula)'),
             (f'{am}|capmon|orders_cut', 'G1 + monitor - (cap + monitor)'), (f'{am}|capmon|notional_clipped', 'G1 + monitor - (cap + monitor)'),
             (f'{am}|g2mon|orders_cut', 'G1 + monitor - (G2 + monitor)'), (f'{am}|g3mon|orders_cut', 'G1 + monitor - (G3 + monitor)')]
    for key, name in rows_:
        if key not in COMP:
            continue
        c = COMP[key]
        HEAD[key] = c
        md.append(f"| {a} ({S[a]['orders_cut'][0]:.1%} cut) | {name} | {c['cost'].replace('_', ' ')} {c['cost_value']:.1%} | {fcell(c['liq_avoided'])} | {fcell(c['destroyed_pct'])} | {fcell(c['half_lost'])} |")
    if a in ctrl:
        rec = ctrl[a]
        cells = [fcell(rec[f'{m}_g1_minus_chance']) for m in ('liq_avoided', 'destroyed_pct', 'half_lost')]
        md.append(f"| {a} ({S[a]['orders_cut'][0]:.1%} cut) | G1 - chance | orders cut (same rate) | " + ' | '.join(cells) + ' |')
R['headline'] = HEAD

# ---------- where does G1's edge come from: traders with and without history ----------
tr_ = pd.read_parquet(REPO_ROOT + '/experiments/liquidation_hazard/work/episode_traits.parquet', columns=['account', 'episode', 't_n_prev'])
hist = tr_.set_index(['account', 'episode']).t_n_prev.reindex(EPI).fillna(0).to_numpy() > 0
SUB = {}
md.append('\n## G. Subsets: episodes of traders with an earlier development episode (trait available) and without (cold); G1 minus frontier at G1\'s orders cut within the subset (points, trader bootstrap)\n')
md.append('| Subset | Episodes (weighted share) | G1 arm | G1 orders cut | Liq. avoided: G1 - cap | G1 - G2 | G1 - G3 | Destroyed: G1 - cap | G1 - G3 | Losing >= 50%: G1 - cap | G1 - G3 |\n|---|---|---|---|---|---|---|---|---|---|---|')
X_full, S_full, SUMX_full = X, S, SUMX
for name, mask in (('with history', hist), ('cold (no earlier episode)', ~hist)):
    X = X_full * mask[None, :]
    SUMX = X.sum(1)
    need = set(FAM['cap']) | set(FAM['g1']) | set(FAM['g2']) | set(FAM['g3'])
    S = {a: stats(a) for a in need}
    for a in levels:
        xt = S[a]['orders_cut']
        row = dict(subset=name, episodes=int(mask.sum()), weighted_share=float(w[mask].sum() / w.sum()), arm=a, orders_cut=float(xt[0]))
        cells = []
        for m, fams in (('liq_avoided', ('cap', 'g2', 'g3')), ('destroyed_pct', ('cap', 'g3')), ('half_lost', ('cap', 'g3'))):
            for f_ in fams:
                d = S[a][m] - interp_family(f_, 'orders_cut', m, xt)
                row[f'{m}_minus_{f_}'] = dict(diff=float(d[0]), ci_trader=ci_t(d), ci_day=ci_d(d))
                cells.append(f"{d[0] * 100:+.1f} [{ci_t(d)[0] * 100:+.1f}, {ci_t(d)[1] * 100:+.1f}]")
        SUB[f'{name}|{a}'] = row
        md.append(f"| {name} | {mask.sum():,} ({w[mask].sum() / w.sum():.0%}) | {a} | {xt[0]:.1%} | " + ' | '.join(cells) + ' |')
X, S, SUMX = X_full, S_full, SUMX_full
R['subsets_history'] = SUB

open(f'{HERE}/tables.md', 'w').write('\n'.join(md) + '\n')
json.dump(R, open(f'{HERE}/results.json', 'w'), indent=1, default=float)
print('\n'.join(md[:3]))
print('arms', len(arm_names), 'episodes', n_ep)
