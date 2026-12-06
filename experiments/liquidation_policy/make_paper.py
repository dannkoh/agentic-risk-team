"""paper.json: the headline numbers of results.json in a compact form for the paper.

python -B make_paper.py  (after analyze.py)
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
R = json.load(open(f'{HERE}/results.json'))
M = R['matched']


def pt(d):
    return None if d is None else dict(point=round(d['point'], 5), ci=[round(x, 5) for x in d['ci_trader']])


arms = {}
for a, r in R['arms'].items():
    arms[a] = dict(label=r['label'], destroyed_musd=r['destroyed_musd']['point'], destroyed_pct_of_R0=pt(r['destroyed_pct']),
                   liq_avoided=pt(r['liq_avoided']), liq_per_episode=r['liq_per_episode']['point'], episodes_with_liq=r['episodes_with_liq']['point'],
                   half_lost=pt(r['half_lost']), mean_share=r['mean_share']['point'], orders_cut=pt(r['orders_cut']),
                   notional_clipped=pt(r['notional_clipped']), stopped=0.0, episodes_policy_closed=r['episodes_closed']['point'],
                   episodes_trimmed=r['episodes_trimmed']['point'], exposure_removed=pt(r['exposure_removed']), net_vs_R0_musd=pt(r['net_vs_R0_musd']))


def comp(key):
    c = M.get(key)
    if c is None:
        return None
    out = dict(cost=c['cost'], cost_value=c['cost_value'])
    for m in ('liq_avoided', 'destroyed_pct', 'half_lost'):
        d = c[m]
        out[m] = None if d['outside_range'] else dict(arm=d['arm'], frontier=d['interpolated'], diff=d['diff'], ci_trader=d['ci_trader'],
                                                      ci_day=d['ci_day'], wider=d['wider'], ci_wider=d['ci_wider'])
    return out


headline = {}
for a in sorted({row['level'] for row in R['paper_table']}, key=lambda k: R['arms'][k]['orders_cut']['point']):
    am = a.replace('g1_', 'g1mon_')
    headline[a] = {f'{a} vs {vs} on {xm}': comp(f'{a}|{vs}|{xm}') for vs in ('cap', 'g2', 'g3') for xm in ('orders_cut', 'notional_clipped')}
    headline[a].update({f'{am} vs {vs} on {xm}': comp(f'{am}|{vs}|{xm}') for vs in ('capmon', 'g2mon', 'g3mon') for xm in ('orders_cut', 'notional_clipped')})

table = []
for row in R['paper_table']:
    table.append(dict(level=row['level'], level_orders_cut=row['level_orders_cut'], arm=row['arm'],
                      **{m: (None if row[m] is None else dict(point=row[m]['point'], ci=row[m]['ci_trader']))
                         for m in ('liq_avoided', 'destroyed_pct', 'half_lost', 'orders_cut', 'notional_clipped', 'exposure_removed', 'episodes_closed_or_trimmed')}))

paper = dict(
    scope=R['scope'],
    engine=dict(fixes='AB (sim_engine_fixed.py)', reproduces_verifier_rows=R['validation']['reproduces_verifier_fixed_AB_rows'],
                probe_vs_stored_rows=R['validation'].get('probe_vs_stored_rows', {}).get('first_lifetime'),
                r0=dict(destroyed_musd=pt(R['arms']['R0']['destroyed_musd']), posted_musd=R['arms']['R0']['posted_musd']['point'],
                        liq_per_episode=pt(R['arms']['R0']['liq_per_episode']), episodes_with_liq=R['arms']['R0']['episodes_with_liq']['point'],
                        half_lost=R['arms']['R0']['half_lost']['point'], mean_share=R['arms']['R0']['mean_share']['point'],
                        net_musd=R['arms']['R0']['net_musd']['point'])),
    thresholds=R['scope']['thresholds'],
    arms=arms,
    matched=headline,
    controls={a: {k: v for k, v in rec.items() if not k.endswith('_share_of_oracle_gain')} | {
        f'{m}_share_of_oracle_gain': {n: dict(point=d['point'], ci=d['ci_trader']) for n, d in rec[f'{m}_share_of_oracle_gain'].items()}
        for m in ('liq_avoided', 'destroyed_pct', 'half_lost')} for a, rec in (R.get('controls') or {}).items()},
    gate_diagnostics=R.get('gate_diagnostics'),
    paper_table=table,
    decision=json.load(open(f'{HERE}/work/decision.json')) if os.path.exists(f'{HERE}/work/decision.json') else None,
)
json.dump(paper, open(f'{HERE}/paper.json', 'w'), indent=1)
print('paper.json written:', len(arms), 'arms,', len(table), 'paper-table rows')
