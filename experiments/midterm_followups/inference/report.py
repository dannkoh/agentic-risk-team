"""Collects work/headline.json, work/model_table.json and work/uniqueness.json into results.json and prints the markdown
tables used in results.md (python -B report.py > work/tables.md)."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
H = json.load(open(f'{HERE}/work/headline.json'))
MT = json.load(open(f'{HERE}/work/model_table.json'))
U = json.load(open(f'{HERE}/work/uniqueness.json'))
PT = H['points']
LV = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
SCH = ['trader', 'day', 'mbb3', 'mbb5', 'twoway', 'twoway_cgm', 'cell', 'episode']
SCH_SHOW = ['trader', 'day', 'mbb3', 'mbb5', 'twoway', 'twoway_cgm', 'episode']
HEAD = [('g1_q0.06', 'cap_dense'), ('g1_q0.1', 'cap_dense'), ('g1_q0.15', 'cap_dense'), ('g1_q0.22', 'cap_dense'), ('g1_q0.3', 'cap_dense'),
        ('g1mon_q0.1', 'capmon_dense'), ('g1mon_q0.22', 'capmon_dense'), ('g1mon_q0.3', 'capmon_dense')]
HARM = ['liq_avoided', 'destroyed_pct', 'half_lost']
r4 = lambda x: None if x is None else round(x, 6)


def cell(d, pct=True):
    f = 100 if pct else 1
    return f"[{d['ci'][0] * f:+.2f}, {d['ci'][1] * f:+.2f}]"


out = dict(source_files=dict(headline='work/headline.json', headline_draws='work/draws_<scheme>.npz', model_table='work/model_table.json',
                             uniqueness='work/uniqueness.json', panel='work/panel.npz'),
           units=dict(headline='fractions (liq_avoided, destroyed_pct as share of R0, half_lost as share of episodes); differences are '
                               'gate minus interpolated frontier; multiply by 100 for percentage points',
                      model_table='AUROC difference (absolute) and Brier skill (fraction)'),
           draws=H['draws'], scope=dict(episodes=H['episodes'], traders=H['traders'], days=H['days'], trader_day_cells=H['cells']),
           headline={}, spa={}, model_table={}, uniqueness={})
# (1) headline differences
for arm, fam in HEAD:
    rec = dict(orders_cut=PT['orders_cut'][arm], arm_liq_avoided=PT['liq_avoided'][arm])
    for ym in HARM:
        k = f'{arm}|{fam}|orders_cut|{ym}'
        rec[ym] = {s: {kk: (r4(v) if not isinstance(v, list) else [r4(a) for a in v]) for kk, v in H['schemes'][s][k].items()} for s in SCH}
        ci_w = max((H['schemes'][s][k] for s in ('trader', 'day')), key=lambda d: d['ci'][1] - d['ci'][0])
        rec[ym]['paper_convention_wider_of_trader_day'] = dict(ci=ci_w['ci'])
    out['headline'][f'{arm}_minus_{fam}'] = rec
# (2) SPA / reality check
for s in SCH[:-3] + ['cell', 'episode']:
    S = H['spa'][s]
    out['spa'][s] = {k: {kk: v for kk, v in S[k].items() if kk in ('draws_used', 'T_rc', 'p_rc', 'T_spa', 'p_spa_l', 'p_spa_c', 'p_spa_u',
                                                                     'best_threshold', 't_stats', 'n_units', 'thresholds')}
                     for k in S if '|cap_builder|' not in k}
# (3) model table
for s in ['day', 'mbb3', 'mbb5', 'trader', 'twoway', 'twoway_cgm', 'cell', 'row']:
    out['model_table'][s] = {k: MT['schemes'][s][k] for k in MT['schemes'][s] if '-' in k.split('|')[0]}
out['model_table_points'] = dict(auroc=MT['auroc'], brier=MT['brier'], rows=MT['rows'], models=MT['models'],
                                 weighted_prevalence=MT['weighted_prevalence'])
# (4) uniqueness
out['uniqueness'] = U['periods']
# compact key numbers (percentage points / AUROC units), each with its source
K = {}
for arm, fam in HEAD:
    k = f'{arm}|{fam}|orders_cut|liq_avoided'
    K[f'{arm}_minus_{fam}_liq_avoided_pp'] = dict(
        orders_cut_pct=round(PT['orders_cut'][arm] * 100, 2), point=round(H['schemes']['trader'][k]['point'] * 100, 2),
        **{s: dict(ci=[round(x * 100, 2) for x in H['schemes'][s][k]['ci']], mde80=round(H['schemes'][s][k]['mde80'] * 100, 2))
           for s in ('trader', 'day', 'mbb3', 'mbb5', 'twoway', 'twoway_cgm')}, source='work/headline.json')
for s in ('trader', 'day', 'mbb3', 'mbb5', 'twoway'):
    for key in ('g1_beats|cap_dense|orders_cut|liq_avoided|8', 'other_beats|cap_dense|orders_cut|liq_avoided|8',
                'other_beats|cap_dense|orders_cut|liq_avoided|7', 'g1mon_beats|capmon_dense|orders_cut|liq_avoided|8'):
        r = H['spa'][s][key]
        K.setdefault('spa_' + key.replace('|', '__'), {})[s] = dict(p_rc=r['p_rc'], p_spa_l=r['p_spa_l'], p_spa_c=r['p_spa_c'],
                                                                     p_spa_u=r['p_spa_u'], draws=r['draws_used'], source='work/headline.json')
for c in ('hgb_AST-lr_A|dAUROC', 'hgb_AST-lr_A|brier_skill', 'lr_A-cal_fp|dAUROC', 'lr_A-cal_fp|brier_skill'):
    K['model_table_' + c.replace('|', '__')] = dict(point=MT['schemes']['day'][c]['point'],
                                                    **{s: dict(ci=MT['schemes'][s][c]['ci'], mde80=MT['schemes'][s][c]['mde80'])
                                                       for s in ('day', 'mbb3', 'mbb5', 'trader', 'twoway_cgm')}, source='work/model_table.json')
for p in ('train', 'test'):
    R = U['periods'][p]
    K[f'uniqueness_{p}'] = dict(mean_u_same_leg=R['uniqueness']['resolved|leg']['mean_u'], mean_u_same_trader=R['uniqueness']['resolved|account']['mean_u'],
                                mean_u_same_underlying=R['uniqueness']['resolved|market']['mean_u'], mean_u_same_trader_24h_window=R['uniqueness']['window|account']['mean_u'],
                                rows=R['rows'], sum_u_same_leg=R['uniqueness']['resolved|leg']['sum_u'], kish_w=R['kish_w'],
                                kish_w_u_same_leg=R['uniqueness']['resolved|leg']['kish_w_u'],
                                ess_label_rate={s: v['ess'] for s, v in R['ess_cluster'].items()}, source='work/uniqueness.json')
out['key'] = K
out = {'key': out.pop('key'), **out}
json.dump(out, open(f'{HERE}/results.json', 'w'), indent=1)

# ---------------- markdown tables ----------------
print('### T1. Headline differences, liquidations avoided (percentage points; 95% percentile intervals, 2,000 draws)\n')
print('| Comparison | Orders cut | Point | Trader | Day | 3-day blocks | 5-day blocks | Trader x day (product) | Trader x day (CGM, normal) | Episode (naive) |')
print('|---|---|---|---|---|---|---|---|---|---|')
for arm, fam in HEAD:
    k = f'{arm}|{fam}|orders_cut|liq_avoided'
    lab = ('G1 - cap' if fam == 'cap_dense' else 'G1+mon - cap+mon')
    print(f"| {lab} | {PT['orders_cut'][arm] * 100:.1f}% | {H['schemes']['trader'][k]['point'] * 100:+.2f} | " +
          ' | '.join(cell(H['schemes'][s][k]) for s in SCH_SHOW) + ' |')
print('\n### T2. Minimum detectable effect at 80% power, two-sided 5% (2.80 x bootstrap SD; percentage points of liquidations avoided)\n')
print('| Comparison | Orders cut | Point | ' + ' | '.join(SCH_SHOW) + ' |')
print('|---|---|---|' + '---|' * len(SCH_SHOW))
for arm, fam in HEAD:
    k = f'{arm}|{fam}|orders_cut|liq_avoided'
    lab = ('G1 - cap' if fam == 'cap_dense' else 'G1+mon - cap+mon')
    print(f"| {lab} | {PT['orders_cut'][arm] * 100:.1f}% | {H['schemes']['trader'][k]['point'] * 100:+.2f} | " +
          ' | '.join(f"{H['schemes'][s][k]['mde80'] * 100:.2f}" for s in SCH_SHOW) + ' |')
print('\n### T3. Other harms at the same matched points (percentage points; trader / day / 5-day blocks / CGM two-way / product two-way)\n')
print('| Comparison | Orders cut | Destroyed, % of R0: point | intervals | MDE80 (widest) | Episodes losing >= 50%: point | intervals | MDE80 (widest) |')
print('|---|---|---|---|---|---|---|---|')
for arm, fam in HEAD:
    lab = ('G1 - cap' if fam == 'cap_dense' else 'G1+mon - cap+mon')
    parts = []
    for ym in ('destroyed_pct', 'half_lost'):
        k = f'{arm}|{fam}|orders_cut|{ym}'
        parts.append(f"{H['schemes']['trader'][k]['point'] * 100:+.2f}")
        parts.append(' '.join(cell(H['schemes'][s][k]) for s in ('trader', 'day', 'mbb5', 'twoway_cgm', 'twoway')))
        parts.append(f"{max(H['schemes'][s][k]['mde80'] for s in ('trader', 'day', 'mbb3', 'mbb5', 'twoway_cgm')) * 100:.2f}")
    print(f"| {lab} | {PT['orders_cut'][arm] * 100:.1f}% | " + ' | '.join(parts) + ' |')
print('\n### T4. Reality check and SPA p-values (2,000 draws; H0: G1 is no better than the interpolated frontier at every threshold)\n')
print('| Hypothesis family | Harm | Scheme | Draws | max diff (pp) | RC p | max t | SPA_l p | SPA_c p | SPA_u p | best q |')
print('|---|---|---|---|---|---|---|---|---|---|---|')
fmtp = lambda p: '<0.0005' if p == 0 else f'{p:.4f}'
for key, lab in (('g1_beats|cap_dense|orders_cut|{ym}|8', 'G1 beats cap, 8 thresholds'),
                 ('g1_beats|cap_dense|orders_cut|{ym}|7', 'G1 beats cap, 7 thresholds (q <= 0.45)'),
                 ('g1_beats_q>=0.22|cap_dense|orders_cut|{ym}|4', 'G1 beats cap, q >= 0.22 only'),
                 ('other_beats|cap_dense|orders_cut|{ym}|8', 'cap beats G1, 8 thresholds'),
                 ('other_beats|cap_dense|orders_cut|{ym}|7', 'cap beats G1, 7 thresholds (q <= 0.45)'),
                 ('g1mon_beats|capmon_dense|orders_cut|{ym}|8', 'G1+mon beats cap+mon, 8 thresholds'),
                 ('other_beats|capmon_dense|orders_cut|{ym}|8', 'cap+mon beats G1+mon, 8 thresholds'),
                 ('g1_beats|cap_dense|notional_clipped|{ym}|8', 'G1 beats cap, matched on notional, 8')):
    for ym in HARM:
        if ym != 'liq_avoided' and not key.startswith(('g1_beats|cap_dense|orders_cut', 'g1mon_beats', 'other_beats|cap_dense|orders_cut|{ym}|8')):
            continue
        for s in ('trader', 'day', 'mbb3', 'mbb5', 'twoway'):
            r = H['spa'][s][key.format(ym=ym)]
            print(f"| {lab} | {ym} | {s} | {r['draws_used']} | {r['T_rc'] * 100:+.2f} | {fmtp(r['p_rc'])} | {r['T_spa']:.2f} | {fmtp(r['p_spa_l'])} | "
                  f"{fmtp(r['p_spa_c'])} | {fmtp(r['p_spa_u'])} | {r['best_threshold']} |")
print('\nPer-threshold t statistics (G1 - cap, liq avoided, trader / day):')
for s in ('trader', 'day'):
    r = H['spa'][s]['g1_beats|cap_dense|orders_cut|liq_avoided|8']
    print(s, ' '.join(f"q{q}:{t:+.2f}" for q, t in zip(LV, r['t_stats'])))
print('\n### T5. Model-table differences (y24, 86,032 test decisions; 2,000 draws)\n')
print('| Difference | Point | Day | 3-day blocks | 5-day blocks | Trader | Trader x day (product) | CGM two-way | Row (naive) | MDE80 day / 5-day / trader |')
print('|---|---|---|---|---|---|---|---|---|---|')
for k, lab in (('hgb_AST-lr_A|dAUROC', 'Trees A+S+T - logistic A, AUROC'), ('hgb_AST-lr_A|brier_skill', 'Trees A+S+T over logistic A, Brier skill'),
               ('lr_A-cal_fp|dAUROC', 'Logistic A - recalibrated first passage, AUROC'), ('lr_A-cal_fp|brier_skill', 'Logistic A over recalibrated first passage, Brier skill'),
               ('hgb_AST-cal_fp|dAUROC', 'Trees A+S+T - recalibrated first passage, AUROC'), ('hgb_AST-cal_fp|brier_skill', 'Trees A+S+T over recalibrated first passage, Brier skill'),
               ('lr_AST-lr_A|dAUROC', 'Logistic A+S+T - logistic A, AUROC'), ('lr_AST-lr_A|brier_skill', 'Logistic A+S+T over logistic A, Brier skill')):
    sk = 'brier' in k
    f = (lambda d: f"[{d['ci'][0] * 100:+.2f}%, {d['ci'][1] * 100:+.2f}%]") if sk else (lambda d: f"[{d['ci'][0]:+.4f}, {d['ci'][1]:+.4f}]")
    pt = MT['schemes']['day'][k]['point']
    ptxt = f'{pt * 100:+.2f}%' if sk else f'{pt:+.4f}'
    mde = ' / '.join((f"{MT['schemes'][s][k]['mde80'] * 100:.2f}%" if sk else f"{MT['schemes'][s][k]['mde80']:.4f}") for s in ('day', 'mbb5', 'trader'))
    print(f"| {lab} | {ptxt} | " + ' | '.join(f(MT['schemes'][s][k]) for s in ('day', 'mbb3', 'mbb5', 'trader', 'twoway', 'twoway_cgm', 'row')) + f' | {mde} |')
print('\n### T6. Label uniqueness of y24 (AFML ch. 4) and effective sample sizes\n')
print('| Period | Rows | Span | Concurrency group | mean u | w-weighted mean u | median u | share u = 1 | max concurrency | sum u | Kish(w; u) |')
print('|---|---|---|---|---|---|---|---|---|---|---|')
for p in ('train', 'test'):
    R = U['periods'][p]
    for k, v in R['uniqueness'].items():
        sp, g = k.split('|')
        print(f"| {p} | {R['rows']:,} | {sp} | {g} | {v['mean_u']:.3f} | {v['weighted_mean_u']:.3f} | {v['median_u']:.3f} | {v['share_fully_unique']:.1%} | "
              f"{v['max_concurrency']:,} | {v['sum_u']:,.0f} | {v['kish_w_u']:,.0f} |")
print('\n| Period | Rows | Legs | Episodes | Traders | Days | Kish(w) | weighted y24 | ESS of the label rate: rows / legs / episodes / traders / days / 5-day blocks / trader x day |')
print('|---|---|---|---|---|---|---|---|---|')
for p in ('train', 'test'):
    R = U['periods'][p]
    E = R['ess_cluster']
    print(f"| {p} | {R['rows']:,} | {R['legs']:,} | {R['episodes']:,} | {R['traders']:,} | {R['days']} | {R['kish_w']:,.0f} | {R['weighted_y24']:.3f} | "
          + ' / '.join(f"{E[s]['ess']:,.0f}" for s in ('row', 'leg', 'episode', 'trader', 'day', 'mbb5', 'twoway')) + ' |')
print('\nDesign-effect ESS of the model-table differences (test rows x (row SD / scheme SD)^2):')
for k in ('hgb_AST-lr_A|dAUROC', 'hgb_AST-lr_A|brier_skill', 'lr_A-cal_fp|dAUROC', 'lr_A-cal_fp|brier_skill'):
    sr = MT['schemes']['row'][k]['sd']
    print(k, ' '.join(f"{s}:{MT['rows'] * (sr / MT['schemes'][s][k]['sd']) ** 2:,.0f}" for s in ('trader', 'day', 'mbb5', 'twoway_cgm')))
print('\nTrain labels resolved after 2024-10-01:', U['periods']['train']['train_labels_resolved_after_split'])
print('Span hours:', {p: U['periods'][p]['span_hours'] for p in ('train', 'test')})
print('NaN draws in headline rows:', {f'{a}|{s}': H['schemes'][s][f'{a}|{f}|orders_cut|liq_avoided']['nan_draws'] for a, f in HEAD for s in SCH if s != 'twoway_cgm' and H['schemes'][s][f'{a}|{f}|orders_cut|liq_avoided']['nan_draws']})
print('Extrapolation used:', H['extrapolation'])
print('CGM non-positive fixes in headline rows:', [f'{a}|{ym}' for a, f in HEAD for ym in HARM if H['schemes']['twoway_cgm'][f'{a}|{f}|orders_cut|{ym}']['nonpositive_fixed']])
print('CGM non-positive fixes in model table:', [k for k, v in MT['schemes']['twoway_cgm'].items() if v['nonpositive_fixed']])
