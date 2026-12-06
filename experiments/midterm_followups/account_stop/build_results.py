"""Assemble results.json (compact) and work/results_tables.md from results_full.json (analyze_acct.py), work/supp_acct.json
(supp_acct.py), work/diag_acct.json (diag_acct.py) and work/check_vs_stored.json (check_smoke.py over all 107 shards).
Every interval reported here is the wider of the trader and calendar-day bootstrap intervals (analyze.py convention).
python -B build_results.py"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
F = json.load(open(f'{HERE}/results_full.json'))
SP = json.load(open(f'{HERE}/work/supp_acct.json'))
DG = json.load(open(f'{HERE}/work/diag_acct.json'))
CK = json.load(open(f'{HERE}/work/check_vs_stored.json'))
ACCT = ['acct_phi25', 'acct_phi50', 'acctmon_phi25', 'acctmon_phi50']
SHOW = ['R0', 'mon_m5_15'] + ACCT
ARM_MEAS = ['liq_per_episode', 'liq_avoided', 'episodes_with_liq', 'liq_coll_avoided', 'destroyed_musd', 'destroyed_pct', 'half_lost',
            'mean_share', 'orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_stopped', 'episodes_closed_or_trimmed',
            'net_musd', 'net_vs_R0_musd', 'posted_musd']
CMP_MEAS = ['liq_avoided', 'liq_coll_avoided', 'destroyed_pct', 'half_lost', 'mean_share', 'exposure_removed', 'notional_clipped',
            'orders_cut', 'net_vs_R0_musd', 'liq_avoided', 'destroyed_pct']


def wide(s):
    t, d = s['ci_trader'], s['ci_day']
    return (d, 'day') if (d[1] - d[0]) > (t[1] - t[0]) else (t, 'trader')


def arm_entry(s):
    ci, which = wide(s)
    return dict(point=s['point'], ci=ci, ci_from=which)


def cmp_entry(c):
    out = dict(family=c['family'], matched_on=c['matched_on'], cost_value=c['cost_value']['point'])
    for m in dict.fromkeys(CMP_MEAS):
        if m in c:
            d = c[m]
            out[m] = None if d['outside_range'] else dict(arm=d['arm'], frontier=d['interpolated'], diff=d['diff'], ci=d['ci_wider'],
                                                           ci_from=d['wider'], draws_outside_range=d['draws_outside_range'])
    return out


def pair_entry(p):
    return {m: dict(a=d['a'], b=d['b'], diff=d['diff'], ci=d['ci_wider'], ci_from=d['wider']) for m, d in p.items()}


R = dict(
    task='account_stop: account stop and lock at phi = 0.25 and 0.50 of committed collateral K (LiqPolicy(stop=True, phi)), '
         'without and with the distance monitor (5% / 15 min), all test-quarter episodes',
    scope=F['scope'],
    interval_convention='95% bootstrap interval, the wider of 200 whole-trader and 200 calendar-day draws; fractions are shares '
                        '(0.84 = 84%), *_musd in $M; matched diffs are arm minus frontier interpolated at the arm\'s own cost',
    checks=dict(
        r0chk_vs_stored_R0_max_abs_diff=F['r0chk_vs_stored_R0_max_abs_diff'],
        all_107_shards_vs_stored={k: dict(stored_arm=v['stored_arm'], episodes=v['found'],
                                          max_abs_diff_any_column=max(v['max_abs_diff'].values()),
                                          liq_events_max_abs_diff=v['max_abs_diff']['liq_events'],
                                          stopped_flag_agree=v['stopped_flag_agree'])
                                  for k, v in CK.items() if isinstance(v, dict)},
        reproduction_of_paper_headline={k: dict(liq_avoided_diff=v['liq_avoided']['diff'], ci=v['liq_avoided']['ci_wider'],
                                                g1_orders_cut=v['cost_value']['point'])
                                        for k, v in F['reproduction_of_published_headline'].items()}),
    arms={a: dict(label=F['arms'][a]['label'], **{m: arm_entry(F['arms'][a][m]) for m in ARM_MEAS}) for a in SHOW},
    matched_at_orders_cut={k: cmp_entry(v) for k, v in F['matched'].items() if k.endswith('|orders_cut')},
    matched_at_notional_clipped={k: cmp_entry(v) for k, v in F['matched'].items() if k.endswith('|notional_clipped')},
    matched_at_harm={k: cmp_entry(v) for k, v in SP['matched_harm'].items()},
    matched_at_exposure_removed={k: cmp_entry(v) for k, v in SP['matched_expo'].items()},
    vs_tightest_frontier_arm={k: pair_entry(v) for k, v in SP['vs_endpoint'].items()},
    vs_R0={k: pair_entry(v) for k, v in SP['vs_R0'].items()},
    paired_between_arms={k: {m: dict(diff=d['diff'], ci=wide(d)[0], ci_from=wide(d)[1]) for m, d in v.items()} for k, v in F['paired'].items()},
    frontier_ranges=SP['frontier_ranges'],
    when_the_stop_fires=DG,
    sources=dict(arm_rows='work/arms_acct-*.parquet (run_acct.py on DANA, 48 workers, work/run_ciai.log)',
                 full_analysis='results_full.json, work/tables.md, work/frontier_points.csv (analyze_acct.py, work/analyze_ciai.log)',
                 supplementary='work/supp_acct.json (supp_acct.py)', diagnostics='work/diag_acct.json (diag_acct.py)',
                 checks='work/check_vs_stored.json (check_smoke.py over all 107 shards)'))
json.dump(R, open(f'{HERE}/results.json', 'w'), indent=1)

# ---------- markdown tables (wider interval) ----------
P = lambda x: f'{100 * x:.1f}'


def fa(e, m):
    s = 1 if m.endswith('musd') or m == 'liq_per_episode' else 100
    dp = 3 if m == 'liq_per_episode' else (2 if m.endswith('musd') else 1)
    return f"{e['point'] * s:.{dp}f} [{e['ci'][0] * s:.{dp}f}, {e['ci'][1] * s:.{dp}f}]"


md = ['| Measure | ' + ' | '.join(SHOW) + ' |', '|---|' + '---|' * len(SHOW)]
for m in ARM_MEAS:
    md.append(f'| {m} | ' + ' | '.join(fa(R['arms'][a][m], m) for a in SHOW) + ' |')


def fc(d, m):
    if d is None:
        return 'outside range'
    s = 1 if m.endswith('musd') else 100
    flag = f" ({d['draws_outside_range']}/400 draws outside)" if d['draws_outside_range'] else ''
    return f"{d['arm'] * s:.1f} vs {d['frontier'] * s:.1f}: {d['diff'] * s:+.1f} [{d['ci'][0] * s:+.1f}, {d['ci'][1] * s:+.1f}]{flag}"


for sec, cols in (('matched_at_orders_cut', ['liq_avoided', 'destroyed_pct', 'liq_coll_avoided', 'half_lost', 'mean_share', 'exposure_removed', 'notional_clipped', 'net_vs_R0_musd']),
                  ('matched_at_notional_clipped', ['liq_avoided', 'destroyed_pct', 'half_lost', 'exposure_removed', 'orders_cut', 'net_vs_R0_musd']),
                  ('matched_at_harm', ['orders_cut', 'notional_clipped', 'exposure_removed', 'liq_avoided', 'destroyed_pct', 'net_vs_R0_musd']),
                  ('matched_at_exposure_removed', ['liq_avoided', 'destroyed_pct', 'half_lost', 'orders_cut', 'net_vs_R0_musd'])):
    md += ['', f'### {sec}', '', '| Comparison | x | ' + ' | '.join(cols) + ' |', '|---|---|' + '---|' * len(cols)]
    for k, c in R[sec].items():
        md.append(f"| {k} | {100 * c['cost_value']:.1f} | " + ' | '.join(fc(c.get(m), m) if m in c else '' for m in cols) + ' |')
cols = ['liq_avoided', 'destroyed_pct', 'liq_coll_avoided', 'half_lost', 'mean_share', 'orders_cut', 'exposure_removed', 'net_vs_R0_musd']
for sec in ('vs_tightest_frontier_arm', 'vs_R0'):
    cs = cols if sec != 'vs_R0' else ['liq_per_episode', 'episodes_with_liq', 'destroyed_musd', 'half_lost', 'mean_share']
    md += ['', f'### {sec}', '', '| Pair (a - b) | ' + ' | '.join(cs) + ' |', '|---|' + '---|' * len(cs)]
    for k, v in R[sec].items():
        cell = lambda d, m: (f"{d['a'] * (1 if m.endswith('musd') or m == 'liq_per_episode' else 100):.2f} vs {d['b'] * (1 if m.endswith('musd') or m == 'liq_per_episode' else 100):.2f}: "
                             f"{d['diff'] * (1 if m.endswith('musd') or m == 'liq_per_episode' else 100):+.2f} "
                             f"[{d['ci'][0] * (1 if m.endswith('musd') or m == 'liq_per_episode' else 100):+.2f}, {d['ci'][1] * (1 if m.endswith('musd') or m == 'liq_per_episode' else 100):+.2f}]")
        md.append(f'| {k} | ' + ' | '.join(cell(v[m], m) for m in cs) + ' |')
open(f'{HERE}/work/results_tables.md', 'w').write('\n'.join(md) + '\n')
print('\n'.join(md))


# ---------- headline answers (values pulled from the sections above, not typed) ----------
def _m(sec, key, m):
    d = R[sec][key][m]
    return None if d is None else dict(arm=d.get('arm', d.get('a')), frontier=d.get('frontier', d.get('b')), diff=d['diff'], ci=d['ci'])


H = {}
for a in ACCT:
    fams = ['g1', 'cap_dense'] + (['g1mon', 'capmon_dense'] if a.startswith('acctmon') else [])
    H[a] = dict(
        liq_avoided=R['arms'][a]['liq_avoided'], destroyed_pct_of_R0=R['arms'][a]['destroyed_pct'], orders_cut=R['arms'][a]['orders_cut'],
        exposure_removed=R['arms'][a]['exposure_removed'], episodes_stopped=R['arms'][a]['episodes_stopped'],
        net_musd=R['arms'][a]['net_musd'], net_vs_R0_musd=R['arms'][a]['net_vs_R0_musd'],
        at_own_orders_cut={f: {m: _m('matched_at_orders_cut', f'{a}|{f}|orders_cut', m)
                               for m in ('liq_avoided', 'destroyed_pct', 'liq_coll_avoided', 'half_lost', 'mean_share', 'exposure_removed', 'net_vs_R0_musd')}
                           for f in fams},
        vs_tightest_frontier_arm={k.split('-', 1)[1]: {m: _m('vs_tightest_frontier_arm', k, m) for m in ('liq_avoided', 'destroyed_pct', 'exposure_removed', 'orders_cut')}
                                  for k in R['vs_tightest_frontier_arm'] if k.startswith(a + '-')})
R = dict(headline=H, **R)
json.dump(R, open(f'{HERE}/results.json', 'w'), indent=1)
