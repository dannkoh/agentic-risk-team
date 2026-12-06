"""Add a compact 'summary' block (headline numbers and plain verdicts) to results.json, read only from what
analyze_g4.py already wrote there. No replay and no bootstrap is re-run; every number is copied from results.json.

python -B summarize_g4.py   (rewrites results.json with the extra 'summary' and 'provenance' keys; prints the summary)
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = f'{HERE}/results.json'
R = json.load(open(PATH))
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
G1_LEVELS = ['0.1', '0.22', '0.3']


def iv(s, scale=100.0, k=2):
    """point [wider 95% interval] (which bootstrap); percentages / pp when scale=100, $M when scale=1."""
    if s is None:
        return None
    return dict(point=round(s['point'] * scale, k), ci=[round(s['ci_wider'][0] * scale, k), round(s['ci_wider'][1] * scale, k)],
                wider=s['wider'])


def cmp_block(c):
    if c['liq_avoided']['diff'] is None:
        return dict(orders_cut_pct=round(c['cost_value'] * 100, 2), outside_frontier_range=True)
    out = dict(orders_cut_pct=round(c['cost_value'] * 100, 2),
               liq_avoided_left_pct=round(c['liq_avoided']['left'] * 100, 2), liq_avoided_frontier_pct=round(c['liq_avoided']['frontier'] * 100, 2),
               liq_avoided_diff_pp=iv(c['liq_avoided']['diff']), liq_verdict=c['liq_avoided']['verdict'],
               destroyed_diff_pp=iv(c['destroyed_pct']['diff']), destroyed_verdict=c['destroyed_pct']['verdict'],
               half_lost_diff_pp=iv(c['half_lost']['diff']), half_lost_verdict=c['half_lost']['verdict'])
    for m, key, sc in (('notional_clipped', 'notional_clipped_diff_pp', 100.0), ('refused_share', 'refused_outright_diff_pp', 100.0),
                       ('net_vs_R0_musd', 'net_vs_R0_diff_musd', 1.0)):
        if m in c:
            out[key] = iv(c[m]['diff'], sc, 3 if sc == 1.0 else 2)
    return out


def arm_block(a):
    r = R['arms'][a]
    return dict(orders_cut_pct=iv(r['orders_cut']), notional_clipped_pct=iv(r['notional_clipped']), refused_outright_pct_of_orders=iv(r['refused_share']),
                liq_avoided_pct=iv(r['liq_avoided']), liq_per_episode=round(r['liq_per_episode']['point'], 4),
                destroyed_pct_of_R0=iv(r['destroyed_pct']), destroyed_musd=round(r['destroyed_musd']['point'], 3),
                episodes_losing_half_pct=iv(r['half_lost']), net_vs_R0_musd=iv(r['net_vs_R0_musd'], 1.0, 3))


M, AT = R['matched'], R['at_g1_levels']
S = dict(
    note='Every number below is copied from the other keys of this file (written by analyze_g4.py); intervals are the wider of the '
         'trader and calendar-day 95% bootstrap intervals (200 draws each), named in "wider". pp = percentage points.',
    arms={a: arm_block(a) for a in [f'g4_q{q}' for q in LEVELS] + [f'g4mon_q{q}' for q in LEVELS]},
    g4_vs_cap_dense_at_g4_orders_cut={q: cmp_block(M[f'g4_q{q}|cap_dense|orders_cut']) for q in LEVELS},
    g4_vs_g1_at_g4_orders_cut={q: cmp_block(M[f'g4_q{q}|g1|orders_cut']) for q in LEVELS},
    g4_vs_g3_at_g4_orders_cut={q: cmp_block(M[f'g4_q{q}|g3|orders_cut']) for q in LEVELS},
    at_g1_levels={q: dict(g1_orders_cut_pct=iv(AT[f'g1_q{q}']['orders_cut']),
                          g4_interp_vs_cap_dense=cmp_block(AT[f'g1_q{q}']['g4_minus_cap_dense']),
                          g1_vs_cap_dense=cmp_block(AT[f'g1_q{q}']['g1_minus_cap_dense']),
                          g4_interp_vs_g1=cmp_block(AT[f'g1_q{q}']['g4_minus_g1']),
                          g4_interp_vs_g3=cmp_block(AT[f'g1_q{q}']['g4_minus_g3'])) for q in G1_LEVELS},
    g4mon_vs_capmon_dense_at_g4mon_orders_cut={q: cmp_block(M[f'g4mon_q{q}|capmon_dense|orders_cut']) for q in LEVELS},
    g4mon_vs_g1mon_at_g4mon_orders_cut={q: cmp_block(M[f'g4mon_q{q}|g1mon|orders_cut']) for q in LEVELS},
    at_g1mon_levels={q: dict(g1mon_orders_cut_pct=iv(AT[f'g1mon_q{q}']['orders_cut']),
                             g4mon_interp_vs_capmon_dense=cmp_block(AT[f'g1mon_q{q}']['g4mon_minus_capmon_dense']),
                             g1mon_vs_capmon_dense=cmp_block(AT[f'g1mon_q{q}']['g1mon_minus_capmon_dense']),
                             g4mon_interp_vs_g1mon=cmp_block(AT[f'g1mon_q{q}']['g4mon_minus_g1mon'])) for q in G1_LEVELS},
    verdicts=dict(
        g4_vs_cap='Better on liquidations avoided at light cuts: at 6.4%, 11.6% and 26.7% of orders cut and at G1\'s 14.9% level; '
                  'no difference at 18.2% (sits on the cap frontier\'s jump at 50x), 39.2%, 51.3% and at G1\'s 33.5% and 47.2% levels; '
                  'worse at 70.2%; 83.0% is beyond the cap frontier. Collateral destroyed: no difference at any level. '
                  'Episodes losing half: fewer at 6.4-26.7% and at 14.9%, no difference above. G4 refuses more orders outright '
                  'than the cap at every level, and gives up more net PnL at 26.7%, 39.2% and at G1\'s 33.5% level.',
        g4_vs_g1='Worse on liquidations avoided at light cuts (6.4%, 11.6%, 18.2% of orders, about 1 pp; at G1\'s own 14.9% level '
                 '-0.8 pp with an upper bound of -0.00), equal at 26.7%, 39.2%, 70.2% and at G1\'s 33.5% and 47.2% levels, better only '
                 'at 51.3% (+1.2 pp). G4 destroys less collateral than G1 at 39.2% and at G1\'s 33.5% and 47.2% levels, but has more '
                 'episodes losing half (at 6.4-26.7%, 70.2% and at G1\'s 14.9% and 33.5% levels), clips more notional at 6.4-39.2% '
                 'and at 14.9% and 33.5%, and refuses more orders outright at every matched point.',
        g4_vs_g3='Better than G3 on liquidations avoided at 6.4-51.3% of orders cut (no difference at 70.2%) and fewer episodes losing '
                 'half, but destroys more collateral than G3 at 18.2-70.2%.',
        g4mon_vs_capmon='Better than the cap + monitor frontier on liquidations avoided at 6.1%, 10.4%, 35.8%, 49.6% of orders cut and '
                        'at G1 + monitor\'s 12.9%, 30.0% and 45.0% levels; no difference at 15.8%, 23.3%, 70.1%. Destroys less '
                        'collateral at 10.4%, 23.3%, 49.6% and at 12.9% and 45.0%.',
        g4mon_vs_g1mon='Equal to G1 + monitor on liquidations avoided at every matched level from 12.9% up (better by about 0.5 pp at '
                       '6.1% and 10.4%); destroys less collateral at 10.4-23.3% and at all three G1 + monitor levels; higher net PnL '
                       'than G1 + monitor at 10.4%, 12.9%, 30.0% and 35.8%; clips more notional; more episodes losing half at 70.1%.'))
R['summary'] = S
R['provenance'] = dict(
    replays='work/arms_g4main-*.parquet and work/arms_g4team-*.parquet (107 shards each, 19,421 episodes per arm) were produced on the '
            'DANA cluster by this folder\'s run_g4.py, unchanged except absolute paths and 48 workers (logs work/run_main_ciai.log, '
            'work/run_team_ciai.log); analyze_g4.py was run there too (work/analyze_ciai.log, work/tables_g4.md, results.json).',
    checks='Local checks (summarize step): cluster G4 rows equal the local smoke rows on shards 1-3 (max abs 3.6e-12 $ destroyed, '
           '1.5e-8 exposure, 0 liquidations / orders cut); the smoke g1_q0.22 and g1mon_q0.1 rows equal the builder rows exactly; '
           'point estimates of g4_q0.1, g4_q0.22, g4mon_q0.1 recomputed directly from the parquet files equal results.json.')
json.dump(R, open(PATH, 'w'), indent=1, default=float)
print(json.dumps(S, indent=1))
