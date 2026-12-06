"""Policy results for Table 8: the pre-registered test at equal intervention cost, with exposure removed as the primary
cost measure (fixed before any retrained model was replayed), and every policy bracketed between refused orders that
vanish, return as GMX's refused traders did, and return at once.

Measures (Table 2 of the midterm, each trader counted as at most ten episodes): liquidations avoided and collateral lost
as % of the no-intervention replay, episodes losing at least half their posted collateral; costs: orders refused, notional
refused, exposure removed (notional x minutes held that the account no longer holds).

The test (Section 4.4 of the midterm): at equal cost the gate must cause fewer liquidations or lose less collateral than
the best rule and than random refusal, with a 95% interval on the paired difference that excludes zero. Rules: the
leverage-cap frontier (14 caps), the trim, the caps with the trim, the account stop at 0.25K and 0.5K with and without the
trim. At a gate's cost, each rule family is interpolated piecewise-linearly along its own cost (no extrapolation: a family
counts only where its points span the gate's cost; the trim and the account stop are single points joined to the
no-intervention replay at zero cost); the best rule is the family with the most liquidations avoided (or the least
collateral lost) there, fixed at the point estimate. Random refusal is interpolated along its three matched rates. The
interval comes from 200 draws of whole traders with the interpolation redone in each draw.

Scenarios: 'vanish' (the midterm's assumption), 'emp' and 'now' (resubmit.py). In each scenario an arm that refuses at the
gate uses its '<arm>@<scenario>' replay; the trim, the stop's lock and perfect foresight do not resubmit.

Usage: python -B report8.py --base B --gates G --out O [--title T]  -> O/{policy.md, policy.json, arms.csv}
"""
import argparse
import glob
import json
import os

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

DRAWS = 200
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
CAPS = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]
GATES = {'g1': 'Tree gate', 'g2': 'Position-only gate', 'g3': 'Barrier gate', 'g4': 'Logistic gate', 'g5': 'Half-loss gate'}
COSTS = {'exposure_removed': 'exposure removed', 'orders_refused': 'orders refused', 'notional_refused': 'notional refused'}
HARMS = {'liq_avoided': ('liquidations avoided', +1), 'coll_lost': ('collateral lost', -1)}
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'destroyed', 'posted', 'liq_events', 'increase_orders', 'cut_orders',
        'increase_notional', 'cut_notional', 'exposure', 'resub_scheduled', 'resub_admitted']


def read(pattern):
    out = []
    for p in sorted(glob.glob(pattern)):
        if not pq.read_metadata(p).num_rows:
            continue
        names = pq.read_schema(p).names
        out.append(pd.read_parquet(p, columns=[c for c in COLS if c in names]))
    assert out, pattern
    return pd.concat(out, ignore_index=True)


def ci(v):
    return [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True)
    ap.add_argument('--gates', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--title', default='Policies')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    arms = pd.concat([read(f'{a.base}/arms_base-*.parquet'), read(f'{a.gates}/arms_gates-*.parquet'),
                      read(f'{a.gates}/arms_match-*.parquet')], ignore_index=True)
    for c in ('resub_scheduled', 'resub_admitted'):
        if c not in arms:
            arms[c] = 0.0
    num = ['destroyed', 'posted', 'liq_events', 'increase_orders', 'cut_orders', 'increase_notional', 'cut_notional', 'exposure',
           'resub_scheduled', 'resub_admitted']
    arms['half'] = ((arms.destroyed >= 0.5 * arms.posted) & (arms.posted > 0)).astype(float)
    arms = arms.groupby(['account', 'episode', 'arm'], sort=False)[num + ['half', 'start_ms']].mean().reset_index()   # seeds averaged
    r0 = arms[arms.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
    key = pd.MultiIndex.from_frame(r0[['account', 'episode']])
    acc, code = np.unique(r0.account, return_inverse=True)
    w = np.minimum(1.0, 10 / np.bincount(code)[code])
    rng = np.random.default_rng(0)
    X = np.vstack([w[None], np.stack([np.bincount(rng.integers(0, len(acc), len(acc)), minlength=len(acc)) for _ in range(DRAWS)])[:, code] * w])
    base = {c: X @ r0[c].to_numpy(float) for c in ('liq_events', 'destroyed', 'increase_orders', 'increase_notional', 'exposure')}

    stats = {}
    for arm, g in arms.groupby('arm', sort=False):
        g = g.set_index(['account', 'episode']).reindex(key)
        assert g.destroyed.notna().all(), f'{arm} does not cover every episode'
        v = {c: X @ g[c].to_numpy(float) for c in num + ['half']}
        stats[arm] = dict(liq_avoided=100 * (1 - v['liq_events'] / base['liq_events']), coll_lost=100 * v['destroyed'] / base['destroyed'],
                          half_lost=100 * v['half'] / X.sum(1), orders_refused=100 * v['cut_orders'] / base['increase_orders'],
                          notional_refused=100 * v['cut_notional'] / base['increase_notional'],
                          exposure_removed=100 * (1 - v['exposure'] / base['exposure']),
                          resubmitted=100 * v['resub_scheduled'] / np.maximum(v['cut_orders'] + v['resub_admitted'], 1e-12),
                          readmitted=100 * v['resub_admitted'] / np.maximum(v['resub_scheduled'], 1e-12))
    names = sorted(stats)
    pd.DataFrame([dict(arm=n, **{k: float(v[0]) for k, v in stats[n].items()}) for n in names]).to_csv(f'{a.out}/arms.csv', index=False)

    def arm_in(name, sc):
        alt = f'{name}@{sc}'
        return alt if (sc != 'vanish' and alt in stats) else name

    def family(sc):
        """Rule families as lists of arm names along their cost (R0 first where a family starts from zero cost)."""
        fam = {'leverage cap': ['R0'] + [arm_in(f'cap_N{n}', sc) for n in CAPS],
               'trim': ['R0', 'mon_m5_15'],
               'leverage cap and trim': ['mon_m5_15'] + [arm_in(f'capmon_N{n}', sc) for n in CAPS],
               'account stop': ['R0', 'acct_phi50', 'acct_phi25'],
               'account stop and trim': ['mon_m5_15', 'acctmon_phi50', 'acctmon_phi25']}
        return {k: [x for x in v if x in stats] for k, v in fam.items()}

    def interp(names_, cost, harm, x):
        """Each draw: harm of a family at cost x (piecewise linear along cost); NaN outside the family's range."""
        C = np.stack([stats[n][cost] for n in names_], 1)
        H = np.stack([stats[n][harm] for n in names_], 1)
        out = np.full(len(x), np.nan)
        for i in range(len(x)):
            o = np.argsort(C[i])
            c, h = C[i][o], H[i][o]
            if c[0] - 1e-9 <= x[i] <= c[-1] + 1e-9:
                out[i] = np.interp(x[i], c, h)
        return out

    def chance_names(sc):
        lv = sorted({n.split('@')[0] for n in stats if n.startswith('chance_')})
        return ['R0'] + [arm_in(n, sc) for n in lv]

    tests, md = [], [f'# {a.title}\n',
                     f'{len(r0):,} episodes, {len(acc):,} traders; no-intervention replay: {float(w @ r0.liq_events) / w.sum():.3f} '
                     f'liquidations per episode, ${float(w @ r0.destroyed) / 1e6:.1f}M collateral lost (weighted). Primary cost '
                     f'measure: exposure removed. Intervals: 200 whole-trader draws.\n']
    for sc in ('vanish', 'emp', 'now'):
        if sc != 'vanish' and not any(n.endswith(f'@{sc}') for n in stats):
            continue
        fams = family(sc)
        for cost, clabel in COSTS.items():
            for g, glabel in GATES.items():
                for q in LEVELS:
                    gn = arm_in(f'{g}_q{q}', sc)
                    if gn not in stats:
                        continue
                    x = stats[gn][cost]
                    row = dict(scenario=sc, cost=cost, gate=g, level=q, gate_cost=float(x[0]))
                    for harm, (hlabel, sign) in HARMS.items():
                        best, bestv = None, None
                        for fname, fn in fams.items():
                            if fname == 'leverage cap and trim' or fname == 'account stop and trim':
                                continue         # gates alone are compared with rules alone; the trim block is separate
                            v = interp(fn, cost, harm, x)
                            if np.isfinite(v[0]) and (bestv is None or sign * v[0] > sign * bestv[0]):
                                best, bestv = fname, v
                        gh = stats[gn][harm]
                        row[f'{harm}_gate'] = float(gh[0])
                        if best is not None:
                            dlt = sign * (gh - bestv)
                            row.update({f'{harm}_best_rule': best, f'{harm}_rule': float(bestv[0]), f'{harm}_vs_rule': float(dlt[0]),
                                        f'{harm}_vs_rule_ci': ci(dlt[1:])})
                        ch = interp(chance_names(sc), cost, harm, x)
                        if np.isfinite(ch[0]):
                            dc = sign * (gh - ch)
                            row.update({f'{harm}_vs_random': float(dc[0]), f'{harm}_vs_random_ci': ci(dc[1:])})
                    passes = []
                    for harm in HARMS:
                        r_ok = f'{harm}_vs_rule_ci' in row and row[f'{harm}_vs_rule_ci'][0] > 0
                        c_ok = f'{harm}_vs_random_ci' in row and row[f'{harm}_vs_random_ci'][0] > 0
                        passes.append(r_ok and c_ok)
                    row['passes'] = bool(any(passes))
                    row['testable'] = all(f'{h}_vs_rule' in row and f'{h}_vs_random' in row for h in HARMS)
                    tests.append(row)
            # trim block: gate and trim against caps and trim / account stop and trim, matched on the same cost
            for g in ('g1', 'g3', 'g5'):
                for q in LEVELS:
                    gn = arm_in(f'{g}mon_q{q}', sc)
                    if gn not in stats:
                        continue
                    x = stats[gn][cost]
                    row = dict(scenario=sc, cost=cost, gate=f'{g} and trim', level=q, gate_cost=float(x[0]))
                    for harm, (hlabel, sign) in HARMS.items():
                        gh = stats[gn][harm]
                        row[f'{harm}_gate'] = float(gh[0])
                        best, bestv = None, None
                        for fname in ('leverage cap and trim', 'account stop and trim'):
                            v = interp(fams[fname], cost, harm, x)
                            if np.isfinite(v[0]) and (bestv is None or sign * v[0] > sign * bestv[0]):
                                best, bestv = fname, v
                        if best is not None:
                            dlt = sign * (gh - bestv)
                            row.update({f'{harm}_best_rule': best, f'{harm}_rule': float(bestv[0]), f'{harm}_vs_rule': float(dlt[0]),
                                        f'{harm}_vs_rule_ci': ci(dlt[1:])})
                    row['passes'] = any(f'{h}_vs_rule_ci' in row and row[f'{h}_vs_rule_ci'][0] > 0 for h in HARMS)
                    row['testable'] = all(f'{h}_vs_rule' in row for h in HARMS)
                    tests.append(row)
    T = pd.DataFrame(tests)

    f = lambda v: f'[{v[0]:+.2f}, {v[1]:+.2f}]' if isinstance(v, (list, tuple)) else ''
    num_ = lambda v: f'{v:+.2f}' if isinstance(v, float) and np.isfinite(v) else '–'
    scen = {'vanish': 'refused orders vanish', 'emp': 'refused orders return as GMX traders did', 'now': 'refused orders return at once'}
    for sc in [s for s in ('vanish', 'emp', 'now') if s in set(T.scenario)]:
        for cost, clabel in COSTS.items():
            x = T[(T.scenario == sc) & (T.cost == cost)]
            md.append(f'\n## Test at equal {clabel}{" (primary)" if cost == "exposure_removed" else ""}: {scen[sc]}\n')
            md.append('Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). '
                      '"Rule" is the best rule family at the gate\'s cost.\n')
            md.append(f'| Gate | Level | {clabel.capitalize()} (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | '
                      f'Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |\n|' + '---|' * 16)
            for r in x.itertuples():
                gl = GATES.get(r.gate, r.gate)
                md.append(f'| {gl} | {r.level} | {r.gate_cost:.1f} | {r.liq_avoided_gate:.1f} | {num_(getattr(r, "liq_avoided_vs_rule", np.nan))} | '
                          f'{f(getattr(r, "liq_avoided_vs_rule_ci", None))} | {getattr(r, "liq_avoided_best_rule", "–") if isinstance(getattr(r, "liq_avoided_best_rule", None), str) else "–"} | '
                          f'{num_(getattr(r, "liq_avoided_vs_random", np.nan))} | {f(getattr(r, "liq_avoided_vs_random_ci", None))} | '
                          f'{r.coll_lost_gate:.1f} | {num_(getattr(r, "coll_lost_vs_rule", np.nan))} | {f(getattr(r, "coll_lost_vs_rule_ci", None))} | '
                          f'{getattr(r, "coll_lost_best_rule", "–") if isinstance(getattr(r, "coll_lost_best_rule", None), str) else "–"} | '
                          f'{num_(getattr(r, "coll_lost_vs_random", np.nan))} | {f(getattr(r, "coll_lost_vs_random_ci", None))} | '
                          f'{"yes" if r.passes else ("no" if r.testable else "out of range")} |')

    # brackets: each policy at every level, harm and costs under the three scenarios
    md.append('\n## Brackets: each policy under refused orders that vanish / return as GMX traders did / return at once\n')
    md.append('| Policy | Liq. avoided (vanish / emp / now) | Coll. lost | Exposure removed | Orders refused | Notional refused | '
              'Refusals resubmitted (emp) | Resubmissions admitted (emp) |\n|---|---|---|---|---|---|---|---|')
    order = (['R0', 'mon_m5_15'] + [f'cap_N{n}' for n in CAPS] + [f'capmon_N{n}' for n in CAPS] + ['acct_phi25', 'acct_phi50', 'acctmon_phi25', 'acctmon_phi50']
             + [f'{g}_q{q}' for g in GATES for q in LEVELS] + [f'{g}mon_q{q}' for g in ('g1', 'g3', 'g5') for q in LEVELS]
             + sorted({n.split('@')[0] for n in stats if n.startswith(('chance_', 'oracle_'))}))
    br = []
    for n in order:
        if n not in stats:
            continue
        trio = [stats[arm_in(n, sc)] for sc in ('vanish', 'emp', 'now')]
        cell = lambda k: ' / '.join(f'{t[k][0]:.1f}' for t in trio)
        em = stats.get(f'{n}@emp')
        rs = '%.1f' % em['resubmitted'][0] if em else '–'
        ra = '%.1f' % em['readmitted'][0] if em else '–'
        md.append(f'| {n} | {cell("liq_avoided")} | {cell("coll_lost")} | {cell("exposure_removed")} | {cell("orders_refused")} | '
                  f'{cell("notional_refused")} | {rs} | {ra} |')
        br.append(dict(arm=n, **{f'{k}_{sc}': float(t[k][0]) for sc, t in zip(('vanish', 'emp', 'now'), trio)
                                 for k in ('liq_avoided', 'coll_lost', 'half_lost', 'exposure_removed', 'orders_refused', 'notional_refused')}))
    open(f'{a.out}/policy.md', 'w').write('\n'.join(md) + '\n')
    json.dump(dict(episodes=int(len(r0)), traders=int(len(acc)), tests=tests, brackets=br), open(f'{a.out}/policy.json', 'w'),
              indent=1, default=float)
    print('\n'.join(md[:60]))


if __name__ == '__main__':
    main()
