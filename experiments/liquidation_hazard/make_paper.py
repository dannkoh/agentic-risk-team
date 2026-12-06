"""Headline numbers for the paper from results/*.csv -> paper.json (and a printed digest used to write results.md)."""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R = f'{HERE}/results'
sc = pd.read_csv(f'{R}/scores.csv')
ga = pd.read_csv(f'{R}/gains.csv')
cap = pd.read_csv(f'{R}/capture.csv')
cd = pd.read_csv(f'{R}/capture_diffs.csv')
pl = pd.read_csv(f'{R}/placebo.csv')
cal = pd.read_csv(f'{R}/calibration.csv')
imp = pd.read_csv(f'{R}/importance.csv')
san = json.load(open(f'{R}/sanity.json'))
emb = pd.read_csv(f'{R}/scores_embargo.csv') if os.path.exists(f'{R}/scores_embargo.csv') else None
gemb = pd.read_csv(f'{R}/gains_embargo.csv') if os.path.exists(f'{R}/gains_embargo.csv') else None


def score(target, feat, model, sub='all', frame=None):
    f = sc if frame is None else frame
    r = f[(f.target == target) & (f.features == feat) & (f.model == model) & (f.subset == sub)].iloc[0]
    return {m: [round(float(r[m]), 4), round(float(r[f'{m}_lo']), 4), round(float(r[f'{m}_hi']), 4)] for m in ('auroc', 'logloss', 'brier')}


def gain(target, comp, sub='all', frame=None):
    f = ga if frame is None else frame
    r = f[(f.target == target) & (f.comparison == comp) & (f.subset == sub)].iloc[0]
    return dict(brier_skill=[round(float(r.brier_skill), 4), round(float(r.brier_skill_lo), 4), round(float(r.brier_skill_hi), 4)],
                d_auroc=[round(float(r.d_auroc), 4), round(float(r.d_auroc_lo), 4), round(float(r.d_auroc_hi), 4)],
                d_logloss=[round(float(r.d_logloss), 4), round(float(r.d_logloss_lo), 4), round(float(r.d_logloss_hi), 4)])


def capture(score_name, budget, on='decisions'):
    r = cap[(cap.score == score_name) & (cap.budget == budget) & (cap.budget_on == on)].iloc[0]
    return dict(y24=[round(float(r.y24_captured), 4), round(float(r.y24_captured_lo), 4), round(float(r.y24_captured_hi), 4)],
                y_ep=round(float(r.y_ep_captured), 4), liq_legs=round(float(r.liq_legs_captured), 4),
                liq_coll=[round(float(r.liq_coll_captured), 4), round(float(r.liq_coll_captured_lo), 4), round(float(r.liq_coll_captured_hi), 4)],
                notional_clipped=round(float(r.notional_clipped), 4), decisions_clipped=round(float(r.decisions_clipped), 4))


def cdiff(score_name, ref, budget, on='decisions'):
    r = cd[(cd.score == score_name) & (cd.reference == ref) & (cd.budget == budget) & (cd.budget_on == on)].iloc[0]
    return dict(d_y24=[round(float(r.d_y24_captured), 4), round(float(r.d_y24_captured_lo), 4), round(float(r.d_y24_captured_hi), 4)],
                d_liq_coll=[round(float(r.d_liq_coll_captured), 4), round(float(r.d_liq_coll_captured_lo), 4), round(float(r.d_liq_coll_captured_hi), 4)])


paper = dict(
    question='Does trader history add to arithmetic for predicting GMX liquidation of a leg after a risk-increasing order, and is the learned ranking worth more than leverage alone at a fixed clipping budget?',
    data=dict(period='development H2 2024, episodes starting 2024-07-01..2024-12-31', rows=san['decision_leg_rows'], decisions=san['decisions'],
              train_rows=san['rows_per_period']['train'], test_rows=san['rows_per_period']['test'], train_traders=san['traders_per_period']['train'],
              test_traders=san['traders_per_period']['test'], label_rate_y24_weighted=round(san['label_rates_weighted']['y24'], 4),
              label_rate_y24_test_weighted=round(float(sc[(sc.target == 'y24') & (sc.subset == 'all')].prevalence.iloc[0]), 4)),
    sanity=dict(posted_collateral_musd=round(san['posted_collateral_musd_w'], 1), destroyed_musd=round(san['destroyed_musd_w'], 3),
                episodes_with_liquidation=round(san['episodes_with_recorded_liquidation_w'], 4),
                y24_positives_reproduced_by_simulation=round(san['share_of_y24_positives_also_sim24'], 3)),
    test_scores_y24={f'{f}/{m}': score('y24', f, m) for f, m in [('arith_raw', 'formula'), ('arith_cal', 'logistic'), ('A', 'logistic'), ('A', 'hgb'),
                                                                   ('A+S', 'logistic'), ('A+S', 'hgb'), ('A+S+T', 'logistic'), ('A+S+T', 'hgb')]},
    test_scores_y_ep={f'{f}/{m}': score('y_ep', f, m) for f, m in [('arith_cal', 'logistic'), ('A', 'hgb'), ('A+S', 'hgb'), ('A+S+T', 'hgb')]},
    test_scores_y_half={f'{f}/{m}': score('y_half', f, m) for f, m in [('arith_cal', 'logistic'), ('A', 'hgb'), ('A+S', 'hgb'), ('A+S+T', 'hgb')]},
    gains_y24=dict(A_over_arith_cal_lr=gain('y24', 'A/logistic - arith_cal/logistic'), A_over_arith_cal_hgb=gain('y24', 'A/hgb - arith_cal/logistic'),
                   S_over_A_hgb=gain('y24', 'A+S/hgb - A/hgb'), S_over_A_lr=gain('y24', 'A+S/logistic - A/logistic'),
                   T_over_AS_hgb=gain('y24', 'A+S+T/hgb - A+S/hgb'), T_over_AS_lr=gain('y24', 'A+S+T/logistic - A+S/logistic'),
                   T_over_AS_hgb_with_history=gain('y24', 'A+S+T/hgb - A+S/hgb', 'with_history'),
                   ST_over_A_hgb=gain('y24', 'A+S+T/hgb - A/hgb'), full_over_arith_cal=gain('y24', 'A+S+T/hgb - arith_cal/logistic'),
                   full_over_arith_raw=gain('y24', 'A+S+T/hgb - arith_raw/formula'),
                   in_band_full_over_arith_cal=gain('y24', 'A+S+T/hgb - arith_cal/logistic', 'in_band'),
                   in_band_full_over_A=gain('y24', 'A+S+T/hgb - A/hgb', 'in_band'), in_band_T_over_AS=gain('y24', 'A+S+T/hgb - A+S/hgb', 'in_band')),
    gains_y_ep=dict(T_over_AS_hgb=gain('y_ep', 'A+S+T/hgb - A+S/hgb'), ST_over_A_hgb=gain('y_ep', 'A+S+T/hgb - A/hgb')),
    gains_y_half=dict(T_over_AS_hgb=gain('y_half', 'A+S+T/hgb - A+S/hgb'), ST_over_A_hgb=gain('y_half', 'A+S+T/hgb - A/hgb')),
    in_band_scores_y24={f'{f}/{m}': score('y24', f, m, 'in_band') for f, m in [('arith_cal', 'logistic'), ('A', 'hgb'), ('A+S', 'hgb'), ('A+S+T', 'hgb')]},
    in_band_rows=int(sc[(sc.target == 'y24') & (sc.subset == 'in_band')].test_rows.iloc[0]),
    calibration={f'{r.features}/{r.model}': dict(ece=round(float(r.ece), 4), slope=round(float(r.slope), 3), intercept=round(float(r.intercept), 3),
                                                  mean_pred=round(float(r.mean_pred), 4), base_rate=round(float(r.base_rate), 4))
                 for _, r in cal[cal.target == 'y24'].iterrows()},
    importance_groups_y24={r['name']: round(float(r.logloss_increase), 5) for _, r in imp[(imp.target == 'y24') & (imp.level == 'group')].iterrows()},
    importance_top_features_y24={r['name']: round(float(r.logloss_increase), 5) for _, r in
                                 imp[(imp.target == 'y24') & (imp.level == 'feature')].sort_values('logloss_increase', ascending=False).head(10).iterrows()},
    placebo={f'{r.target}/{r.model}/{r.subset}': dict(true=[round(float(r.brier_skill_true), 4), round(float(r.brier_skill_true_lo), 4), round(float(r.brier_skill_true_hi), 4)],
                                                      shuffled=[round(float(r.brier_skill_shuffled), 4), round(float(r.brier_skill_shuffled_lo), 4), round(float(r.brier_skill_shuffled_hi), 4)])
             for _, r in pl.iterrows()},
    capture_decisions={f'{s}@{int(b * 100)}%': capture(s, b) for b in (0.05, 0.10, 0.20)
                       for s in ['hgb A+S+T', 'hgb A', 'logistic A+S+T', 'leverage S/C (highest first)', 'distance/sigma (closest first)', 'random', 'oracle (y24)']},
    capture_notional={f'{s}@{int(b * 100)}%': capture(s, b, 'notional') for b in (0.05, 0.10, 0.20)
                      for s in ['hgb A+S+T', 'hgb A', 'leverage S/C (highest first)', 'distance/sigma (closest first)', 'random', 'oracle (y24)']},
    capture_diffs_vs_leverage={f'{s}@{int(b * 100)}%': cdiff(s, 'leverage S/C (highest first)', b) for b in (0.05, 0.10, 0.20) for s in ['hgb A+S+T', 'hgb A', 'distance/sigma (closest first)']},
    capture_diffs_vs_A={f'hgb A+S+T@{int(b * 100)}%': cdiff('hgb A+S+T', 'hgb A', b) for b in (0.05, 0.10, 0.20)},
)
if emb is not None:
    paper['embargo'] = dict(test_scores_y24={f'{f}/{m}': score('y24', f, m, frame=emb) for f, m in [('arith_cal', 'logistic'), ('A', 'hgb'), ('A+S', 'hgb'), ('A+S+T', 'hgb')]},
                            T_over_AS_hgb=gain('y24', 'A+S+T/hgb - A+S/hgb', frame=gemb), ST_over_A_hgb=gain('y24', 'A+S+T/hgb - A/hgb', frame=gemb),
                            full_over_arith_cal=gain('y24', 'A+S+T/hgb - arith_cal/logistic', frame=gemb))
json.dump(paper, open(f'{HERE}/paper.json', 'w'), indent=1)
print(json.dumps(paper, indent=1))
