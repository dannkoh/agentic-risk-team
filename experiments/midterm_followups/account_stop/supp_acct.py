"""Supplementary comparisons for the account stop (no replay; reads the same arm rows as analyze_acct.py).

The data loading, weights, bootstraps, stats() and compare() are taken verbatim from analyze_acct.py by executing that
file's definitions section (everything above the line 'MEAS = HARM'), so the conventions are identical to
analyze_acct.py and liquidation_policy/analyze.py (w = min(1, 10 / trader's test-quarter episodes); 200 whole-trader draws
with default_rng(0) and 200 calendar-day draws with default_rng(1); piecewise-linear interpolation along a frontier inside
each draw; paired difference; the wider of the two intervals).

Adds:
  vs_R0          paired differences arm - R0 for the harm measures that R0 is not normalised to (half_lost, mean_share,
                 episodes_with_liq, liq_per_episode, destroyed_musd)
  matched_harm   the frontier's cost at the arm's own harm: matched on liq_avoided and on destroyed_pct
  matched_expo   the frontier's harm at the arm's own exposure_removed
  vs_endpoint    paired differences against the tightest frontier arms (g1_q0.6, cap_N5; with the monitor g1mon_q0.6,
                 capmon_N5), which remove about as much exposure as acct_phi50 and about half of what acct_phi25 removes

python -B supp_acct.py -> work/supp_acct.json
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(f'{HERE}/analyze_acct.py').read()
cut = src.index('\nMEAS = HARM')
exec(compile(src[:cut], f'{HERE}/analyze_acct.py[definitions]', 'exec'))   # noqa: S102  (our own analysis file)

DIFF_MEAS = ['liq_avoided', 'liq_per_episode', 'episodes_with_liq', 'liq_coll_avoided', 'destroyed_pct', 'destroyed_musd', 'half_lost',
             'mean_share', 'orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_closed_or_trimmed', 'net_vs_R0_musd']


def pair(a, b, measures):
    out = {}
    for m in measures:
        d = S[a][m] - S[b][m]
        cw, which = wider(d)
        out[m] = dict(a=float(S[a][m][0]), b=float(S[b][m][0]), diff=float(d[0]), ci_trader=ci_t(d), ci_day=ci_d(d), ci_wider=cw, wider=which)
    return out


R = dict(vs_R0={}, matched_harm={}, matched_expo={}, vs_endpoint={})
for a in ACCT:
    R['vs_R0'][a] = pair(a, 'R0', ['liq_per_episode', 'episodes_with_liq', 'destroyed_musd', 'half_lost', 'mean_share'])
    mon = a.startswith('acctmon')
    fams = ['g1', 'cap_dense'] + (['g1mon', 'capmon_dense'] if mon else [])
    for fam in fams:
        R['matched_harm'][f'{a}|{fam}|liq_avoided'] = compare(a, fam, 'liq_avoided', ['orders_cut', 'notional_clipped', 'exposure_removed',
                                                                                    'destroyed_pct', 'net_vs_R0_musd'])
        R['matched_harm'][f'{a}|{fam}|destroyed_pct'] = compare(a, fam, 'destroyed_pct', ['orders_cut', 'notional_clipped', 'exposure_removed',
                                                                                        'liq_avoided', 'net_vs_R0_musd'])
        R['matched_expo'][f'{a}|{fam}|exposure_removed'] = compare(a, fam, 'exposure_removed', ['liq_avoided', 'destroyed_pct', 'half_lost',
                                                                                              'orders_cut', 'net_vs_R0_musd'])
    for b in (['g1mon_q0.6', 'capmon_N5'] if mon else ['g1_q0.6', 'cap_N5']):
        R['vs_endpoint'][f'{a}-{b}'] = pair(a, b, DIFF_MEAS)
R['frontier_ranges'] = {fam: {m: [float(min(S[x][m][0] for x in FAM[fam])), float(max(S[x][m][0] for x in FAM[fam]))]
                              for m in ['orders_cut', 'notional_clipped', 'exposure_removed', 'liq_avoided', 'destroyed_pct']}
                        for fam in FAM}
json.dump(R, open(f'{HERE}/work/supp_acct.json', 'w'), indent=1, default=float)


def fmt(d, s=100):
    if d.get('outside_range'):
        return f"outside range (draws outside {d['draws_outside_range']}/400)"
    cw = d['ci_wider']
    return f"{d['arm'] * s:.2f} vs {d['interpolated'] * s:.2f}: {d['diff'] * s:+.2f} [{cw[0] * s:+.2f}, {cw[1] * s:+.2f}] ({d['wider']}; outside {d['draws_outside_range']}/400)"


for sec in ('matched_harm', 'matched_expo'):
    print(f'\n## {sec}')
    for k, c in R[sec].items():
        print(k, f"x={c['cost_value']['point']:.4f}")
        for m, d in c.items():
            if isinstance(d, dict) and 'diff' in d:
                print('   ', m, fmt(d, 1 if m.endswith('musd') else 100))
for sec in ('vs_R0', 'vs_endpoint'):
    print(f'\n## {sec}')
    for k, c in R[sec].items():
        print(k)
        for m, d in c.items():
            s = 1 if m.endswith('musd') or m == 'liq_per_episode' else 100
            print(f"    {m}: {d['a'] * s:.3f} vs {d['b'] * s:.3f}: {d['diff'] * s:+.3f} [{d['ci_wider'][0] * s:+.3f}, {d['ci_wider'][1] * s:+.3f}] ({d['wider']})")
print('\nfrontier ranges', json.dumps(R['frontier_ranges'], indent=0))
