"""Headline numbers for the paper from results/*.csv and *.json -> paper.json."""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R = f'{HERE}/results'
sc = pd.read_csv(f'{R}/scores.csv')
ga = pd.read_csv(f'{R}/gains.csv')
cal = pd.read_csv(f'{R}/calibration.csv')
imp = pd.read_csv(f'{R}/importance.csv')
po = pd.read_csv(f'{R}/placebo_orders.csv')
mt = pd.read_csv(f'{R}/matched.csv')
cl = pd.read_csv(f'{R}/capture_per_leg.csv')
cd = pd.read_csv(f'{R}/capture_per_leg_diffs.csv')
san = json.load(open(f'{R}/sanity.json'))
fc = json.load(open(f'{R}/features_check.json'))
swap = json.load(open(f'{R}/capture_swap.json'))
rd = lambda x, k=4: round(float(x), k)
tri = lambda r, m: [rd(r[m]), rd(r[f'{m}_lo']), rd(r[f'{m}_hi'])]


def score(target, feat, model, sub='all'):
    r = sc[(sc.target == target) & (sc.features == feat) & (sc.model == model) & (sc.subset == sub)].iloc[0]
    d = {m: tri(r, m) for m in ('auroc', 'logloss', 'brier')}
    d['info_explained'] = tri(r, 'info_explained')
    d['rows'], d['prevalence'], d['h0'] = int(r.test_rows), rd(r.prevalence), rd(r.h0)
    return d


def gain(target, comp, sub='all'):
    r = ga[(ga.target == target) & (ga.comparison == comp) & (ga.subset == sub)].iloc[0]
    return dict(brier_skill=tri(r, 'brier_skill'), d_auroc=tri(r, 'd_auroc'), d_logloss=tri(r, 'd_logloss'))


def matched(cells, pool, contrast, outcome='y24', weights='weighted'):
    r = mt[(mt.cells.str.startswith(cells)) & (mt.pool.str.startswith(pool)) & (mt.contrast == contrast) & (mt.outcome == outcome) & (mt.weights == weights)].iloc[0]
    return dict(rd_mh=tri(r, 'rd_mh'), p_exposed=rd(r.p_exposed), p_control_standardised=tri(r, 'p_control_std'), crude=[rd(r.crude_exposed), rd(r.crude_control)],
                exposed_rows=int(r.exposed_rows), exposed_share_in_informative_cells=rd(r.exposed_share_in_informative_cells, 3))


def cap(score_name, b, on='decisions'):
    r = cl[(cl.score == score_name) & (cl.budget == b) & (cl.budget_on == on)].iloc[0]
    return dict(y24=tri(r, 'y24_rows_caught'), liq_legs=tri(r, 'liq_legs_caught'), liq_coll_usd_per_leg=tri(r, 'liq_coll_usd_caught_per_leg'),
                notional_clipped=rd(r.notional_clipped), decisions_clipped=rd(r.decisions_clipped))


def cdiff(score_name, ref, b, on='decisions'):
    r = cd[(cd.score == score_name) & (cd.reference == ref) & (cd.budget == b) & (cd.budget_on == on)].iloc[0]
    return dict(d_y24=tri(r, 'd_y24_rows_caught'), d_liq_legs=tri(r, 'd_liq_legs_caught'), d_liq_coll_usd_per_leg=tri(r, 'd_liq_coll_usd_caught_per_leg'))


def illustration():
    """Weighted mean predictions against realised y24 on test decisions, by whether a stop-loss lies before the liquidation level."""
    import numpy as np
    pt = pd.read_parquet(f'{HERE}/work/preds_test.parquet')
    out = dict(note='weighted means on test decisions; stop = a live stop-loss before the liquidation level at the decision')
    groups = {'stop_before_liq': pt.o_sl_before_liq == 1, 'v2_no_stop_before_liq': (pt.protocol == 'v2') & (pt.o_sl_before_liq != 1),
              'stop_before_liq_and_p_arith_over_half': (pt.o_sl_before_liq == 1) & (pt.p_arith > 0.5),
              'v2_no_stop_and_p_arith_over_half': (pt.protocol == 'v2') & (pt.o_sl_before_liq != 1) & (pt.p_arith > 0.5)}
    for g, m in groups.items():
        w = pt.w[m]
        out[g] = dict(rows=int(m.sum()), weighted_share=rd(w.sum() / pt.w.sum()), realised_y24=rd(np.average(pt.y24[m], weights=w)),
                      **{f'p_{c}': rd(np.average(pt[f'p_y24_{c}'][m], weights=w)) for c in
                         ['arith_cal_logistic', 'A_logistic', 'A+S+T_hgb', 'A+S+T_logistic', 'A+S+T+O_hgb', 'A+S+T+O_logistic', 'A+O_logistic']})
    return out


SETS_MODELS = [('arith_raw', 'formula'), ('arith_cal', 'logistic'), ('A', 'logistic'), ('A', 'hgb'), ('A+S+T', 'logistic'), ('A+S+T', 'hgb'),
               ('A+O', 'logistic'), ('A+O', 'hgb'), ('A+S+T+O', 'logistic'), ('A+S+T+O', 'hgb')]
RANK = ['hgb A+S+T+O', 'logistic A+S+T+O', 'hgb A+S+T', 'logistic A', 'first passage (distance/sigma, closest first)', 'leverage S/C (highest first)', 'random', 'oracle (y24)']
cov = fc['coverage']
paper = dict(
    question='Does adding what the trader has already committed to do (resting GMX V2 stop-loss / take-profit orders on the position, and the trader\'s earlier use of stops and top-ups), known at the decision, improve the liquidation-probability model beyond leg arithmetic, state and trader history?',
    data=dict(period='development H2 2024, episodes starting 2024-07-01..2024-12-31', rows=san['rows']['stops_rows'], v2_rows=fc['v2_rows'],
              orders_table='orders/stop_orders.parquet: 91,584 GMX V2 BTC/ETH type-5/6 orders created 2024-06-01..2024-12-31',
              live_order_pairs=fc['live_pairs'], rows_with_live_stop=fc['rows_with_live_sl'],
              weighted_share_with_order_data={k: rd(v['weighted_share_with_order_data']) for k, v in cov.items()},
              weighted_share_with_live_stop={k: rd(v['weighted_share_sl_live']) for k, v in cov.items()},
              weighted_share_with_live_stop_before_liq={k: rd(v['weighted_share_sl_before_liq']) for k, v in cov.items()},
              weighted_share_with_live_take_profit={k: rd(v['weighted_share_tp_live']) for k, v in cov.items()},
              weighted_share_with_trader_stop_history={k: rd(v['weighted_share_with_t_share_sl']) for k, v in cov.items()},
              ambiguous_v2_rows_without_collateral_token=fc['v2_rows_ambiguous_without_collateral_token'],
              live_stop_share_before_liq=rd(fc['live_sl_share_before_liq']), live_stop_share_stale_key=rd(fc['live_sl_share_stale_key']),
              live_stop_nearest_full_size_share=rd(fc['live_sl_nearest_cover_share_full']),
              live_stop_ratio_quantiles_5_25_50_75_95=[rd(x) for x in fc['live_sl_ratio_quantiles_5_25_50_75_95']]),
    sanity=dict(hazard_reproduction_max_abs_diff={k: v['max_abs_diff'] for k, v in san['reproduction_of_liquidation_hazard'].items()},
                hazard_headline_reproduced=san['hazard_headline_reproduced'],
                independent_o_recomputation=san['independent_o_recomputation_3000_v2_rows'],
                no_event_dated_2025=san['no_event_dated_2025'],
                live_pairs_created_after_decision=san['live_pairs_created_after_decision'],
                live_pairs_terminal_before_decision=san['live_pairs_terminal_before_decision']),
    matched_cells=dict(
        stop_before_liq_y24_development=matched('asset', 'development', 'stop before liq vs none before liq'),
        stop_before_liq_y24_development_unweighted=matched('asset', 'development', 'stop before liq vs none before liq', weights='unweighted'),
        stop_before_liq_y24_train=matched('asset', 'train', 'stop before liq vs none before liq'),
        stop_before_liq_y24_test=matched('asset', 'test', 'stop before liq vs none before liq'),
        stop_before_liq_y_ep_development=matched('asset', 'development', 'stop before liq vs none before liq', outcome='y_ep'),
        any_stop_y24_development=matched('asset', 'development', 'any live stop vs none'),
        within_trader_stop_before_liq_y24_development=matched('trader', 'development', 'stop before liq vs none before liq'),
        within_trader_stop_before_liq_y24_test=matched('trader', 'test', 'stop before liq vs none before liq'),
        by_ratio_y24_development={b: matched('asset', 'development', f'stop before liq, ratio {b} vs none before liq') for b in ['< 0.25', '0.25-0.5', '0.5-1']}),
    test_scores_y24={f'{f}/{m}': score('y24', f, m) for f, m in SETS_MODELS},
    test_scores_y_ep={f'{f}/{m}': score('y_ep', f, m) for f, m in SETS_MODELS[1:]},
    test_scores_y_half={f'{f}/{m}': score('y_half', f, m) for f, m in SETS_MODELS[1:]},
    gains_y24=dict(O_over_AST_hgb=gain('y24', 'A+S+T+O/hgb - A+S+T/hgb'), O_over_AST_lr=gain('y24', 'A+S+T+O/logistic - A+S+T/logistic'),
                   O_over_A_hgb=gain('y24', 'A+O/hgb - A/hgb'), O_over_A_lr=gain('y24', 'A+O/logistic - A/logistic'),
                   full_O_hgb_over_arith_cal=gain('y24', 'A+S+T+O/hgb - arith_cal/logistic'), full_O_lr_over_arith_cal=gain('y24', 'A+S+T+O/logistic - arith_cal/logistic'),
                   AO_lr_over_arith_cal=gain('y24', 'A+O/logistic - arith_cal/logistic'), AO_hgb_over_arith_cal=gain('y24', 'A+O/hgb - arith_cal/logistic'),
                   full_O_hgb_over_logistic_A=gain('y24', 'A+S+T+O/hgb - A/logistic'), full_O_lr_over_logistic_A=gain('y24', 'A+S+T+O/logistic - A/logistic'),
                   full_hgb_over_logistic_A=gain('y24', 'A+S+T/hgb - A/logistic'), ST_over_AO_hgb=gain('y24', 'A+S+T+O/hgb - A+O/hgb'),
                   ST_over_AO_lr=gain('y24', 'A+S+T+O/logistic - A+O/logistic'),
                   O_over_AST_hgb_v2=gain('y24', 'A+S+T+O/hgb - A+S+T/hgb', 'v2'), O_over_AST_hgb_in_band=gain('y24', 'A+S+T+O/hgb - A+S+T/hgb', 'in_band'),
                   O_over_AST_hgb_rows_with_live_stop=gain('y24', 'A+S+T+O/hgb - A+S+T/hgb', 'sl_live'),
                   O_over_AST_hgb_v2_rows_without_live_stop=gain('y24', 'A+S+T+O/hgb - A+S+T/hgb', 'v2_no_sl'),
                   O_over_AST_lr_rows_with_live_stop=gain('y24', 'A+S+T+O/logistic - A+S+T/logistic', 'sl_live'),
                   O_over_AST_lr_v2_rows_without_live_stop=gain('y24', 'A+S+T+O/logistic - A+S+T/logistic', 'v2_no_sl')),
    gains_y_ep=dict(O_over_AST_hgb=gain('y_ep', 'A+S+T+O/hgb - A+S+T/hgb'), O_over_AST_lr=gain('y_ep', 'A+S+T+O/logistic - A+S+T/logistic'),
                    full_O_hgb_over_arith_cal=gain('y_ep', 'A+S+T+O/hgb - arith_cal/logistic')),
    gains_y_half=dict(O_over_AST_hgb=gain('y_half', 'A+S+T+O/hgb - A+S+T/hgb'), O_over_AST_lr=gain('y_half', 'A+S+T+O/logistic - A+S+T/logistic'),
                      full_O_hgb_over_arith_cal=gain('y_half', 'A+S+T+O/hgb - arith_cal/logistic')),
    in_band_scores_y24={f'{f}/{m}': score('y24', f, m, 'in_band') for f, m in SETS_MODELS[1:]},
    calibration={f'{r.target}/{r.features}/{r.model}': dict(ece=rd(r.ece), slope=rd(r.slope, 3), intercept=rd(r.intercept, 3), mean_pred=rd(r.mean_pred), base_rate=rd(r.base_rate))
                 for _, r in cal.iterrows()},
    importance_groups_hgb_ASTO={t: {r['name']: rd(r.logloss_increase, 5) for _, r in imp[(imp.model == 'hgb A+S+T+O') & (imp.level == 'group') & (imp.target == t)].iterrows()}
                                for t in ['y24', 'y_ep', 'y_half']},
    importance_top_features_y24_hgb_ASTO={r['name']: rd(r.logloss_increase, 5) for _, r in imp[(imp.model == 'hgb A+S+T+O') & (imp.level == 'feature')]
                                          .sort_values('logloss_increase', ascending=False).head(12).iterrows()},
    placebo_orders={f'{r.target}/{r.model}/{r.subset}': dict(brier_skill_true=tri(r, 'brier_skill_true'), brier_skill_shuffled=tri(r, 'brier_skill_shuffled'),
                                                            d_auroc_true=tri(r, 'd_auroc_true'), d_auroc_shuffled=tri(r, 'd_auroc_shuffled')) for _, r in po.iterrows()},
    capture_decisions={f'{s}@{b:.0%}': cap(s, b) for b in (0.05, 0.10, 0.20) for s in RANK},
    capture_notional={f'{s}@{b:.0%}': cap(s, b, 'notional') for b in (0.05, 0.10, 0.20) for s in RANK if s != 'oracle (y24)'},
    capture_diffs_decisions={f'hgb A+S+T+O - {ref}@{b:.0%}': cdiff('hgb A+S+T+O', ref, b) for b in (0.05, 0.10, 0.20)
                             for ref in ['hgb A+S+T', 'logistic A', 'first passage (distance/sigma, closest first)', 'leverage S/C (highest first)', 'random']},
    capture_diffs_decisions_logistic={f'logistic A+S+T+O - {ref}@{b:.0%}': cdiff('logistic A+S+T+O', ref, b) for b in (0.05, 0.10, 0.20)
                                      for ref in ['logistic A+S+T', 'logistic A', 'first passage (distance/sigma, closest first)']},
    capture_diffs_notional={f'hgb A+S+T+O - {ref}@{b:.0%}': cdiff('hgb A+S+T+O', ref, b, 'notional') for b in (0.05, 0.10, 0.20)
                            for ref in ['hgb A+S+T', 'logistic A', 'first passage (distance/sigma, closest first)', 'leverage S/C (highest first)']},
    capture_swap_at_10pct=swap,
    stop_failures_descriptive=json.load(open(f'{R}/stop_failures.json')),
    illustration_test=illustration(),
    decides=[
        'A stop-loss resting before the liquidation price at the decision is the one piece of trader intent the venue records that changes the outcome: within cells of identical arithmetic (asset x side x day x leverage decile x distance/sigma decile) the 24 h liquidation rate is 1.2% with one and 9.4% without (Mantel-Haenszel risk difference -8.3 points [-8.8, -7.6]); comparing the same trader with and without a stop gives -6.9 [-8.3, -5.9].',
        'Added to the hazard model it is the largest learned gain so far: Brier skill +2.4% [+1.9, +3.0] (HGB) / +2.7% [+2.2, +3.1] (logistic) over A+S+T, AUROC 0.885 -> 0.894; the full model with orders beats the calibrated first-passage score by +4.2% (HGB) / +5.2% (logistic) skill and +0.015 AUROC, and beats the arithmetic-only logistic by +2.5% / +3.5% (A+S+T alone: +0.1%). A logistic on arithmetic + orders (23 columns) does as well as everything (+5.4% [+4.6, +6.3] over the formula). Placebo: orders shuffled within leverage-decile x day cells give -0.0% (logistic) / +0.5% (HGB).',
        'The gain is concentrated: on the 10% of decisions with a live stop the models were badly wrong (A+S+T predicted 7.4% on average, 25.9% where p_arith > 0.5, against 1.2% / 3.8% realised) and the orders fix that (+56% skill on those rows); on the 90% without a stop they add nothing (+0.4% [-0.1, +0.8]). Only 1.0% of 24 h liquidations had a stop before the level at the decision, so the orders remove false alarms rather than find liquidations.',
        'At fixed budgets the ranking improves modestly: at 10% of decisions 42.4% [40.8, 44.1] (HGB) / 43.1% [41.6, 44.7] (logistic) of 24 h liquidations caught, against 41.4% (A+S+T), 40.3% (first passage), 38.6% (leverage), 10% random and 81% for perfect foresight; +0.9 [+0.4, +1.6] / +1.5 [+1.0, +1.9] points over A+S+T, +2.1 [+1.1, +3.1] / +2.8 [+1.9, +3.9] over the first passage; at 20%: 70.3% / 70.0% against 67.6% and 65.6% (+2.7, +4.7 points). In USD of liquidated collateral per leg there is no significant gain over A+S+T.',
        'The share of the outcome uncertainty explained, (H0 - log loss)/H0 with H0 = 0.374 nats for y24, rises from 30.1% (calibrated formula) and 31.3-32.1% (A+S+T) to 34.1% (logistic A+S+T+O or A+O). About two thirds remain: for decisions without a recorded commitment, what decides the outcome is the price path and the trader\'s later choices, which no information at the decision reveals. The ceiling is information, not model capacity: with orders, a logistic regression equals the trees.',
        'For a gate: rewarding a resting stop is gameable (of the decisions liquidated within 24 h despite a stop before the level, the nearest stop was cancelled first in 40% (weighted), executed and the remainder liquidated in 44%, and only 18% had a stop as large as the position); the evidence supports requiring a full-size stop before the liquidation price above a leverage threshold, and watching cancellations, more than lowering the score for a stop that can be withdrawn.'],
)
json.dump(paper, open(f'{HERE}/paper.json', 'w'), indent=1)
print(json.dumps(paper, indent=1)[:20000])
