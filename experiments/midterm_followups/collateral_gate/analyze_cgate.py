"""Collateral-aware gates against the dense leg-cap frontier and against G1, at matched orders cut (primary) and matched
notional clipped (secondary), with liquidation_policy/analyze.py's conventions verbatim:
  * episodes = R0 rows of liquidation_policy/work/arms_main (19,421 test-quarter episodes), sorted by (account, episode);
  * weights w = min(1, 10 / trader's test-quarter episodes);
  * 200 whole-trader draws (np.random.default_rng(0)) and 200 calendar-day-of-start draws (np.random.default_rng(1)),
    the same draws as analyze.py; every comparison paired inside each draw; the wider of the two 95% intervals is reported;
  * frontier = piecewise-linear interpolation between the family's arms (anchored at R0), NaN outside its range.
Frontiers: cap_dense = R0 + caps N in {100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5} (builder's 9 caps from
arms_main + verifier's 5 from verify/work/arms_extra); cap = builder's 9 caps (reference); g1 = R0 + G1's 8 thresholds.

python -B analyze_cgate.py -> results.json, frontier_cgate.csv, tables_cgate.md
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = f'{HERE}/work'
POL = REPO_ROOT + '/experiments/liquidation_policy'
DRAWS = 200
DAY = 86_400_000
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
CAPS_B = [5, 7, 10, 15, 20, 30, 50, 75, 100]
CAPS_X = [60, 40, 25, 17, 12]
CAPS_D = sorted(CAPS_B + CAPS_X)
NUM = ['destroyed', 'destroyed_ub', 'posted', 'out', 'ledger_net', 'destroyed_on_liquidated', 'liq_events', 'liq_coll', 'policy_closes',
       'policy_trims', 'leg_stops', 'increase_orders', 'cut_orders', 'cut_notional', 'increase_notional', 'exposure', 'refused_on_held']
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms'] + NUM
FAMS = {'gh': 'GH: y_half HGB A+S+T (P(>= 50% of the leg\'s posted collateral destroyed))',
        'gc': 'GC: y24 HGB A+S+T refitted with weights w x coll',
        'ge': 'GE: expected collateral lost, G1 probability x coll (USD)'}
TAGS = {'gh': 'ghge', 'ge': 'ghge', 'gc': 'gc'}


def load(pattern, arms=None):
    files = sorted(glob.glob(pattern))
    if len(files) != 107:
        return None, len(files)
    fr = []
    for p in files:
        d = pd.read_parquet(p, columns=COLS)
        fr.append(d[d.arm.isin(arms)] if arms is not None else d)
    return pd.concat(fr, ignore_index=True), len(files)


main, n_main = load(f'{POL}/work/arms_main-*.parquet', ['R0'] + [f'cap_N{n}' for n in CAPS_B] + [f'g1_q{q}' for q in LEVELS])
extra, n_extra = load(f'{POL}/verify/work/arms_extra-*.parquet', [f'cap_N{n}' for n in CAPS_X])
assert main is not None and extra is not None, (n_main, n_extra)
present, frames = [], [main, extra]
for tag in ('ghge', 'gc'):
    d, n = load(f'{WORK}/arms_cgate_{tag}-*.parquet')
    if d is None:
        print(f'arms_cgate_{tag}: {n} of 107 shards present, NOT used', flush=True)
        continue
    frames.append(d)
    present += [f for f in FAMS if TAGS[f] == tag]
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
X = np.vstack([w[None, :], Ct[:, tcode] * w, Cd[:, dcode] * w])
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)
SUMX = X.sum(1)
GROUPS = {a: g for a, g in allrows.groupby('arm', sort=False)}


def aligned(arm):
    g = GROUPS[arm].set_index(['account', 'episode']).reindex(EPI)
    assert g.destroyed.notna().all(), f'{arm}: episodes missing'
    assert len(GROUPS[arm]) == n_ep, f'{arm}: {len(GROUPS[arm])} rows for {n_ep} episodes'
    return g


B = aligned('R0')
D0, L0, E0 = B.destroyed.to_numpy(), B.liq_events.to_numpy(), B.exposure.to_numpy()
INC0, N0, NET0, LC0 = B.increase_orders.to_numpy(), B.increase_notional.to_numpy(), B.ledger_net.to_numpy(), B.liq_coll.to_numpy()


def stats(arm):
    """analyze.stats verbatim."""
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


FAM = {'cap_dense': ['R0'] + [f'cap_N{N}' for N in CAPS_D[::-1]], 'cap': ['R0'] + [f'cap_N{N}' for N in CAPS_B[::-1]],
       'g1': ['R0'] + [f'g1_q{q}' for q in LEVELS]}
for f in present:
    FAM[f] = ['R0'] + [f'{f}_q{q}' for q in LEVELS]
arm_list = list(dict.fromkeys(a for v in FAM.values() for a in v))
S = {a: stats(a) for a in arm_list}
HARM = ['liq_avoided', 'destroyed_pct', 'half_lost', 'mean_share', 'episodes_with_liq', 'liq_coll_avoided']


def interp_family(fam, xm, ym, xt):
    """analyze.interp_family verbatim."""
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


def compare(arm, fam, xm):
    """analyze.compare: arm minus the family interpolated at the arm's cost xm (per bootstrap row)."""
    xt = S[arm][xm]
    out = {}
    for ym in HARM:
        iv = interp_family(fam, xm, ym, xt)
        d = S[arm][ym] - iv
        cw, which = wider(d) if np.isfinite(d[0]) else ([np.nan, np.nan], '')
        out[ym] = dict(arm=float(S[arm][ym][0]), interpolated=float(iv[0]), diff=float(d[0]), ci_trader=ci_t(d), ci_day=ci_d(d),
                       wider=which, ci_wider=cw, outside_range=bool(not np.isfinite(iv[0])))
    return dict(cost=xm, cost_value=float(xt[0]), **out)


COMP = {}
for f in present:
    for q in LEVELS:
        a = f'{f}_q{q}'
        for xm in ('orders_cut', 'notional_clipped'):
            for vs in ('cap_dense', 'g1', 'cap'):
                COMP[f'{a}|{vs}|{xm}'] = compare(a, vs, xm)
for q in LEVELS:   # reference: G1 itself against the dense cap (reproduces results.md section 8.3)
    for xm in ('orders_cut', 'notional_clipped'):
        COMP[f'g1_q{q}|cap_dense|{xm}'] = compare(f'g1_q{q}', 'cap_dense', xm)
        COMP[f'g1_q{q}|cap|{xm}'] = compare(f'g1_q{q}', 'cap', xm)


def verdict(c, m, lower_is_better):
    """'better' / 'worse' when the wider 95% interval of (arm - frontier) excludes zero, else 'n.s.'; None outside range."""
    d = c[m]
    if d['outside_range']:
        return None
    lo, hi = d['ci_wider']
    good = (hi < 0) if lower_is_better else (lo > 0)
    bad = (lo > 0) if lower_is_better else (hi < 0)
    return 'better' if good else ('worse' if bad else 'n.s.')


SUMMARY = {}
for f in present:
    for vs in ('cap_dense', 'g1'):
        for xm in ('orders_cut', 'notional_clipped'):
            rows = []
            for q in LEVELS:
                c = COMP[f'{f}_q{q}|{vs}|{xm}']
                rows.append(dict(level=q, cost=c['cost_value'], destroyed_diff=c['destroyed_pct']['diff'], destroyed_ci=c['destroyed_pct']['ci_wider'],
                                 destroyed_verdict=verdict(c, 'destroyed_pct', True), liq_diff=c['liq_avoided']['diff'],
                                 liq_ci=c['liq_avoided']['ci_wider'], liq_verdict=verdict(c, 'liq_avoided', False)))
            SUMMARY[f'{f}|{vs}|{xm}'] = dict(levels=rows,
                                             destroyed_better_at=[r['level'] for r in rows if r['destroyed_verdict'] == 'better'],
                                             destroyed_worse_at=[r['level'] for r in rows if r['destroyed_verdict'] == 'worse'],
                                             destroyed_point_below_at=[r['level'] for r in rows if r['destroyed_verdict'] is not None and r['destroyed_diff'] < 0],
                                             liq_better_at=[r['level'] for r in rows if r['liq_verdict'] == 'better'],
                                             liq_worse_at=[r['level'] for r in rows if r['liq_verdict'] == 'worse'],
                                             outside_range_at=[r['level'] for r in rows if r['destroyed_verdict'] is None])
ANY_BEATS_CAP_DESTROYED = {f: {xm: SUMMARY[f'{f}|cap_dense|{xm}']['destroyed_better_at'] for xm in ('orders_cut', 'notional_clipped')} for f in present}

# ---------- gate diagnostics (kept fractions of every sized order, weighted by episode weight) ----------
wmap = dict(zip(zip(R0.account, R0.episode), w))
DIAG = {}
for tag in sorted({TAGS[f] for f in present}):
    kept = {}
    for p in sorted(glob.glob(f'{WORK}/kept_cgate_{tag}-*.pkl')):
        for arm, lst in pickle.load(open(p, 'rb')).items():
            kept.setdefault(arm, []).extend(lst)
    for arm, lst in kept.items():
        ks, ws = [], []
        for a_, e_, kk in lst:
            ks.extend(kk)
            ws.extend([wmap[(a_, e_)]] * len(kk))
        ks, ws = np.array(ks), np.array(ws)
        cut = ks < 1
        DIAG[arm] = dict(sized=int(len(ks)), cut_share=float(ws[cut].sum() / ws.sum()),
                         refused_share_of_cut=float(ws[cut & (ks <= 0)].sum() / ws[cut].sum()) if cut.any() else 0.0,
                         mean_kept_among_cut=float((ws[cut] * ks[cut]).sum() / ws[cut].sum()) if cut.any() else 1.0)

# ---------- outputs ----------
TH = {}
for fn in ('thresholds_he.json', 'thresholds_gc.json'):
    if os.path.exists(f'{WORK}/{fn}'):
        TH.update(json.load(open(f'{WORK}/{fn}'))['thresholds'])
THB = json.load(open(f'{POL}/work/thresholds.json'))['thresholds']['g1']
R = dict(scope=dict(period='test quarter: episodes starting and ending 2024-10-01 .. 2025-01-01', episodes=int(n_ep), traders=int(len(accounts)),
                    days=int(len(days)), weights='w = min(1, 10 / trader test-quarter episodes)', draws=DRAWS,
                    bootstrap='trader draws np.random.default_rng(0), calendar-day draws np.random.default_rng(1) (analyze.py)',
                    engine='liquidation_engine/sim_engine_fixed.py, LIQ_FIXES=AB', families_present=present,
                    frontiers={k: v for k, v in FAM.items()}),
         thresholds=dict(TH, g1=THB),
         arms={a: {m: summ(v) for m, v in S[a].items()} for a in arm_list},
         matched=COMP, summary=SUMMARY, any_beats_dense_cap_on_destroyed=ANY_BEATS_CAP_DESTROYED, gate_diagnostics=DIAG)
for fn in ('fit_gc_check.json', 'thresholds_gc.json'):
    if os.path.exists(f'{WORK}/{fn}'):
        R[fn.replace('.json', '')] = json.load(open(f'{WORK}/{fn}'))
R['thresholds_he_checks'] = json.load(open(f'{WORK}/thresholds_he.json'))['checks']
json.dump(R, open(f'{HERE}/results.json', 'w'), indent=1, default=float)

fr = []
for fam in present + ['g1', 'cap_dense']:
    for a in FAM[fam]:
        row = dict(family=fam, arm=a, parameter=(a.split('_N')[1] if '_N' in a else (TH.get(fam, {}).get(a.split('_q')[1], THB.get(a.split('_q')[1])) if '_q' in a else '')))
        for m in ['orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_closed_or_trimmed', 'liq_avoided', 'destroyed_pct',
                  'destroyed_musd', 'half_lost', 'liq_coll_avoided']:
            d = R['arms'][a][m]
            row[m] = d['point']
            row[f'{m}_lo'], row[f'{m}_hi'] = d['ci_trader']
            row[f'{m}_day_lo'], row[f'{m}_day_hi'] = d['ci_day']
        fr.append(row)
pd.DataFrame(fr).to_csv(f'{HERE}/frontier_cgate.csv', index=False)

# ---------- markdown tables ----------
md = []
P = lambda d: f"{d['point']:.2%} [{d['ci_trader'][0]:.2%}, {d['ci_trader'][1]:.2%}] [{d['ci_day'][0]:.2%}, {d['ci_day'][1]:.2%}]"


def pp(d):
    if d['outside_range']:
        return 'outside range'
    t, dd = d['ci_trader'], d['ci_day']
    st, sd = ('*', '') if (t[1] - t[0]) >= (dd[1] - dd[0]) else ('', '*')
    return f"{d['diff'] * 100:+.2f} [{t[0] * 100:+.2f}, {t[1] * 100:+.2f}]{st} [{dd[0] * 100:+.2f}, {dd[1] * 100:+.2f}]{sd}"


md.append('### Arms (point [trader 95% CI] [calendar-day 95% CI])\n')
md.append('| Arm | Threshold | Orders cut | Notional clipped | Liq. avoided | Destroyed, % of R0 | Destroyed $M | Episodes losing >= 50% | Liq. collateral avoided | Cut: refused share | Mean kept tenth (cut) |\n|---|---|---|---|---|---|---|---|---|---|---|')
for f in present + ['g1']:
    for q in LEVELS:
        a = f'{f}_q{q}'
        r = R['arms'][a]
        thr = (TH[f][q] if f in TH else THB[q])
        dg = DIAG.get(a)
        ref = f"{dg['refused_share_of_cut']:.1%}" if dg else 'n/a'
        mk = f"{dg['mean_kept_among_cut']:.2f}" if dg else 'n/a'
        md.append(f"| {a} | {thr:.6g} | {P(r['orders_cut'])} | {P(r['notional_clipped'])} | {P(r['liq_avoided'])} | {P(r['destroyed_pct'])} | "
                  f"{r['destroyed_musd']['point']:.3f} | {P(r['half_lost'])} | {P(r['liq_coll_avoided'])} | {ref} | {mk} |")
for N in CAPS_D[::-1]:
    r = R['arms'][f'cap_N{N}']
    md.append(f"| cap_N{N} | {N}x | {P(r['orders_cut'])} | {P(r['notional_clipped'])} | {P(r['liq_avoided'])} | {P(r['destroyed_pct'])} | "
              f"{r['destroyed_musd']['point']:.3f} | {P(r['half_lost'])} | {P(r['liq_coll_avoided'])} | | |")
for vs, title in (('cap_dense', 'dense 14-point leg-cap frontier'), ('g1', 'G1 frontier (8 thresholds)'), ('cap', "builder's 9-point cap frontier (reference)")):
    for xm in ('orders_cut', 'notional_clipped'):
        md.append(f'\n### Arm minus {title}, matched on {xm.replace("_", " ")} (points of R0; trader CI, day CI; * = wider)\n')
        md.append('| Arm | Cost | Liq. avoided: arm / frontier / diff | Destroyed % of R0: arm / frontier / diff | Episodes losing >= 50%: diff | Liq. collateral avoided: diff |\n|---|---|---|---|---|---|')
        arms_ = [f'{f}_q{q}' for f in present for q in LEVELS] + ([f'g1_q{q}' for q in LEVELS] if vs != 'g1' else [])
        for a in arms_:
            k = f'{a}|{vs}|{xm}'
            if k not in COMP:
                continue
            c = COMP[k]
            la, de = c['liq_avoided'], c['destroyed_pct']
            if la['outside_range']:
                md.append(f"| {a} | {c['cost_value']:.2%} | outside the frontier's range | | | |")
                continue
            md.append(f"| {a} | {c['cost_value']:.2%} | {la['arm']:.2%} / {la['interpolated']:.2%} / {pp(la)} | {de['arm']:.2%} / {de['interpolated']:.2%} / {pp(de)} | "
                      f"{pp(c['half_lost'])} | {pp(c['liq_coll_avoided'])} |")
open(f'{HERE}/tables_cgate.md', 'w').write('\n'.join(md) + '\n')
hk = COMP['g1_q0.1|cap_dense|orders_cut']['liq_avoided']
print('reproduction: G1 q0.1 - dense cap, liq avoided', round(hk['diff'] * 100, 2), [round(x * 100, 2) for x in hk['ci_wider']], hk['wider'])
print(json.dumps(ANY_BEATS_CAP_DESTROYED))
for f in present:
    for vs in ('cap_dense', 'g1'):
        s = SUMMARY[f'{f}|{vs}|orders_cut']
        print(f, vs, [(r['level'], round(r['cost'] * 100, 1), round(r['destroyed_diff'] * 100, 2), r['destroyed_verdict'], round(r['liq_diff'] * 100, 2), r['liq_verdict']) for r in s['levels']])
