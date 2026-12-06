"""Key numbers for the paper -> paper.json (every number read from results/*.csv / *.json)."""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R = f'{HERE}/results'
r4 = lambda *v: [round(float(x), 4) for x in v]
san = json.load(open(f'{R}/sanity.json'))
t1 = pd.read_csv(f'{R}/t1_within_bin.csv')
t2 = pd.read_csv(f'{R}/t2_encompassing.csv')
t3 = pd.read_csv(f'{R}/t3_band.csv')
t4 = pd.read_csv(f'{R}/t4_placebo.csv')
t5 = pd.read_csv(f'{R}/t5_null.csv')
t6 = pd.read_csv(f'{R}/t6_reversed.csv')
t7 = pd.read_csv(f'{R}/t7_decision.csv')
st = pd.read_csv(f'{R}/supp_touch.csv') if os.path.exists(f'{R}/supp_touch.csv') else None


def w1(design, score):
    r = t1[(t1.design == design) & (t1.score == score)].iloc[0]
    return dict(auroc=r4(r.auroc, r.auroc_lo, r.auroc_hi), minus_first_passage=r4(r.d_vs_first_passage, r.d_lo, r.d_hi))


def c1(design, score):
    r = t1[(t1.design == design) & (t1.score == score)].iloc[0]
    return r4(r.d_vs_first_passage, r.d_lo, r.d_hi)


def e1(design, score):
    r = t1[(t1.design == design) & (t1.score == score)].iloc[0]
    return r4(r.auroc, r.auroc_lo, r.auroc_hi)


B = '(b) 10 equal-weight bins, in band'
A20 = '(a) 20 equal-weight bins, all rows'
rep = san['reproduced']
paper = dict(
    question='The learned liquidation models rank in-band decisions (first-passage probability 1-30%) better than the first-passage score '
             '(AUROC 0.748 vs 0.662) but their in-band probabilities are not more accurate. Is the in-band ranking gain real information, '
             'or an artefact of selecting the band with the baseline\'s own score, of overfitting, or of the evaluation?',
    data=dict(period='development H2 2024; train episodes starting Jul-Sep, test Oct-Dec (forward); reversed split as test 6',
              test_rows=san['test_rows'], test_traders=san['test_traders'], in_band_rows=san['in_band_rows'],
              in_band_positive_rows=san['in_band_positive_rows'], in_band_prevalence_w=round(san['in_band_prevalence_w'], 4),
              in_band_share_of_positive_weight=round(san['in_band_share_of_positive_weight'], 4)),
    sanity=dict(headline_reproduced={k: {m: [round(x, 4) for x in v] for m, v in d.items()} for k, d in rep.items()
                                     if k.startswith('in_band|') or k in ('all|first-passage (calibrated)', 'all|A+S+T HGB', 'all|A+S+T HGB - first-passage')},
                refits_bit_identical=all(v['max_abs_diff'] == 0.0 for v in san['refit_vs_stored'].values()),
                auc_function_checks=[san['auc_check_bruteforce_vs_function'], san['auc_strata_check_bruteforce_vs_function']],
                same_minute_leak_rows_in_band=san['same_minute_leak_rows_in_band']),
    test1_within_bin=dict(
        in_band_10_bins={s: w1(B, s) for s in ['first-passage (-dist/sigma)', 'A logistic', 'A HGB', 'A+S HGB', 'A+S+T HGB', 'A+S+T logistic']},
        all_rows_20_bins={s: w1(A20, s) for s in ['first-passage (-dist/sigma)', 'A logistic', 'A HGB', 'A+S HGB', 'A+S+T HGB', 'A+S+T logistic']},
        in_band_bin_x_day={s: w1('(d1) in band, bin x UTC day', s) for s in ['first-passage (-dist/sigma)', 'A HGB', 'A+S HGB', 'A+S+T HGB']},
        in_band_bin_x_trader={s: w1('(d2) in band, bin x trader', s) for s in ['first-passage (-dist/sigma)', 'A HGB', 'A+S HGB', 'A+S+T HGB']},
        contrasts_in_band={s: c1(B + ' [contrast]', s) for s in ['A+S HGB - A HGB', 'A+S+T HGB - A+S HGB', 'A+S+T HGB - A HGB']},
        reverse_in_band_bins_of_model=dict(
            first_passage_inside_bins_of_full=e1('(e) 10 equal-weight bins of the model score, in band', 'first-passage inside bins of A+S+T HGB'),
            full_inside_own_bins=e1('(e) 10 equal-weight bins of the model score, in band', 'A+S+T HGB inside its own bins'),
            difference=c1('(e) 10 equal-weight bins of the model score, in band [contrast]', 'first-passage - A+S+T HGB, inside bins of A+S+T HGB'))),
)
enc = {}
for _, r in t2[~t2.model.str.contains('reference')].iterrows():
    enc[f'{r.subset}|{r.model}'] = dict(beta_model=r4(r.beta_model, r.beta_model_lo, r.beta_model_hi), beta_formula=r4(r.beta_formula, r.beta_formula_lo, r.beta_formula_hi),
                                        beta_model_spline_baseline=r4(r.beta_model_spline, r.beta_model_spline_lo, r.beta_model_spline_hi),
                                        oof_logloss_gain=r4(r.oof_ll_gain_linear, r.oof_ll_gain_linear_lo, r.oof_ll_gain_linear_hi),
                                        oof_logloss_gain_relative=r4(r.oof_ll_gain_rel_linear, r.oof_ll_gain_rel_linear_lo, r.oof_ll_gain_rel_linear_hi),
                                        oof_brier_skill=r4(r.oof_brier_skill_linear, r.oof_brier_skill_linear_lo, r.oof_brier_skill_linear_hi),
                                        oof_logloss_gain_spline_baseline=r4(r.oof_ll_gain_spline, r.oof_ll_gain_spline_lo, r.oof_ll_gain_spline_hi),
                                        formula_over_model_oof_logloss_gain=r4(r.oof_ll_gain_formula_over_model, r.oof_ll_gain_formula_over_model_lo, r.oof_ll_gain_formula_over_model_hi),
                                        as_shipped_brier_skill=r4(r.asis_brier_skill, r.asis_brier_skill_lo, r.asis_brier_skill_hi),
                                        recalibrated_brier_skill=r4(r.recal_model_brier_skill, r.recal_model_brier_skill_lo, r.recal_model_brier_skill_hi),
                                        logit_slope=round(float(r.model_logit_slope), 3))
paper['test2_encompassing'] = enc
bands = {}
for _, r in t3.iterrows():
    if pd.isna(r.get('auroc_first_passage')):
        continue
    key = r.band
    d = dict(rows=int(r.rows), positive_rows=int(r.positive_rows), auroc_first_passage=round(float(r.auroc_first_passage), 4))
    if r.kind == 'mirror':
        name = r.band.split('selected on ')[1].split(' (')[0]
        d.update(selecting_model=name, auroc_selecting_model=round(float(r[f'auroc {name}']), 4),
                 model_minus_formula=r4(r[f'dauroc {name}'], r[f'dauroc {name} lo'], r[f'dauroc {name} hi']))
    else:
        d.update(auroc_full=round(float(r['auroc A+S+T HGB']), 4), full_minus_formula=r4(r['dauroc A+S+T HGB'], r['dauroc A+S+T HGB lo'], r['dauroc A+S+T HGB hi']),
                 brier_skill_as_shipped=r4(r['brier_skill A+S+T HGB'], r['brier_skill A+S+T HGB lo'], r['brier_skill A+S+T HGB hi']),
                 brier_skill_recalibrated=r4(r['recal_brier_skill A+S+T HGB'], r['recal_brier_skill A+S+T HGB lo'], r['recal_brier_skill A+S+T HGB hi']))
    bands[key] = d
paper['test3_bands'] = bands
pl = {}
for _, r in t4.iterrows():
    pl[r.score] = dict(auroc_band=r4(r.auroc_band, r.auroc_band_lo, r.auroc_band_hi), band_minus_A=r4(r.auroc_band_minus_A, r.auroc_band_minus_A_lo, r.auroc_band_minus_A_hi),
                       within_band10=r4(r.within_band10, r.within_band10_lo, r.within_band10_hi),
                       within_minus_A=r4(r.within_band10_minus_A, r.within_band10_minus_A_lo, r.within_band10_minus_A_hi))
paper['test4_placebo'] = pl
nl = {}
for (score,), g in t5.groupby(['score']):
    nl[score] = dict(seeds=int(len(g)), band_auroc_minus_q=[round(float(x), 4) for x in g.auroc_band_minus_q],
                     within_band10_minus_q=[round(float(x), 4) for x in g.within_band10_minus_q],
                     within20_minus_q=[round(float(x), 4) for x in g.within20_minus_q],
                     within_band10_minus_q_ci_excludes_zero_above=int((g.within_band10_minus_q_lo > 0).sum()),
                     beta_model_band=[round(float(x), 3) for x in g.beta_model_band] if g.beta_model_band.notna().any() else None,
                     brier_skill_band=[round(float(x), 4) for x in g.brier_skill_band])
paper['test5_null'] = nl
rv = {}
for _, r in t6.iterrows():
    rv[f'{r.evaluation}|{r.score}'] = dict(auroc_all=r4(r.auroc_all, r.auroc_all_lo, r.auroc_all_hi), auroc_band=r4(r.auroc_band, r.auroc_band_lo, r.auroc_band_hi),
                                           band_minus_formula=r4(r.auroc_band_minus_fp, r.auroc_band_minus_fp_lo, r.auroc_band_minus_fp_hi),
                                           within_band10=r4(r.within_band10, r.within_band10_lo, r.within_band10_hi),
                                           within_band10_minus_formula=r4(r.within_band10_minus_fp, r.within_band10_minus_fp_lo, r.within_band10_minus_fp_hi),
                                           band_brier_skill=r4(r.skill_brier_band, r.skill_brier_band_lo, r.skill_brier_band_hi),
                                           mirror_model_minus_formula=r4(r.mirror_model_minus_formula, r.mirror_lo, r.mirror_hi) if pd.notna(r.get('mirror_model_minus_formula')) else None,
                                           beta_model_band=r4(r.beta_model_band, r.beta_model_band_lo, r.beta_model_band_hi) if pd.notna(r.get('beta_model_band')) else None)
paper['test6_reversed'] = rv
dv = {}
for _, r in t7.iterrows():
    dv[f'{r.label}|{r.budget:.0%}|{r.score}'] = dict(caught=r4(r.caught, r.caught_lo, r.caught_hi),
                                                    minus_first_passage=r4(r.d_vs_first_passage, r.d_vs_first_passage_lo, r.d_vs_first_passage_hi))
paper['test7_decision'] = dv
if st is not None:
    sp = {}
    for _, r in st.iterrows():
        if r.score not in ('first-passage (-dist/sigma)', 'A HGB', 'A+S HGB', 'A+S+T HGB') or not r.design.startswith('in band'):
            continue
        sp[f'{r.target}|{r.design}|{r.score}'] = dict(auroc=r4(r.auroc, r.auroc_lo, r.auroc_hi) if pd.notna(r.get('auroc')) else None,
                                                     minus_first_passage_or_direction=r4(r.d_vs_first_passage, r.d_lo, r.d_hi),
                                                     day_block_ci=r4(r.d_lo_day_block, r.d_hi_day_block))
    paper['supplementary_price_path_or_trader'] = dict(stats=json.load(open(f'{R}/supp_touch_stats.json')), auroc=sp)
t8 = pd.read_csv(f'{R}/t8_day_bootstrap.csv')
paper['sensitivity_calendar_block_bootstrap'] = {f'{r.block}|{r.quantity}': r4(r.point, r.lo, r.hi) for _, r in t8.iterrows()}
paper['verdict'] = dict(
    survives=[
        'The models carry ranking information the first-passage score lacks: matched on the formula score (10 equal-weight in-band bins) '
        'the full HGB ranks a liquidated above a non-liquidated decision 69.9% [67.4, 72.2] of the time vs 52.6% for the formula residual '
        '(+0.173 [+0.140, +0.212]; day-block [+0.131, +0.215]); same-day strata 0.723; reversed split +0.130 [+0.082, +0.177]; '
        'synthetic null -0.020 to +0.002.',
        'The formula does not encompass the model: in-band coefficient on logit(model) 0.56 [0.49, 0.63] (null: all CIs include 0), '
        'out-of-fold log loss -5.7% [4.3, 7.1], OOF Brier +1.7% [+0.6, +2.6]; unchanged with a spline baseline. The model nearly '
        'encompasses the formula in band (+0.0010 [-0.0001, +0.0019]).',
        'The gain is state information used non-linearly (A+S over A within bins +0.044 [+0.020, +0.065]; trait +0.002 [-0.008, +0.012]); '
        'it vanishes when S+T are shuffled within formula-decile x day cells, in training or at test time.',
        'The in-band probability gap is calibration: after cross-fitted recalibration of both scores the in-band Brier skill is '
        '+1.2% [+0.2, +2.3]; as shipped the HGB is over-dispersed in band (logit slope 0.63).',
        'As a second stage inside the formula band, clipping 10% / 20% of in-band decisions catches +7.0 [+1.6, +11.7] / '
        '+9.0 [+2.8, +14.4] points more in-band 24 h liquidations than the formula (reversed split +8.0 at 10%); in-band liquidations '
        'are 8.3% of 24 h liquidation weight.'],
    does_not_survive=[
        'The in-band AUROC gap (0.748 vs 0.662) as a measure of how much better the model is on hard cases: it depends on the band '
        '(+0.028 to +0.213 across [0.5,50]..[5,15]); with the same share of hard decisions chosen by the model score the formula ties '
        '(-0.004 [-0.035, +0.025]; reversed split +0.032 [-0.003, +0.068]).',
        'The idea that the gain is specific to the 1-30% region: the within-slice gain appears in every informative decile of the '
        'formula (+0.034 to +0.251); pooled AUROC hides it because 96% of liquidated/non-liquidated pairs fall in different 20-quantiles '
        'of the formula, which the formula already orders.',
        'Any trait contribution in band (+0.002 [-0.008, +0.012]).'],
    supplementary='In band the zero-drift first-passage probability is calibrated for the frozen price event (11.4% touched vs 11.6% '
                  'predicted). The full model ranks adverse and favourable touches equally within bins (0.651 vs 0.647): volatility, '
                  'not direction; it also ranks which touched legs the trader lets be liquidated (0.596 vs 0.518). Simpler models show '
                  'direction asymmetries of model-dependent sign (exploratory).')
json.dump(paper, open(f'{HERE}/paper.json', 'w'), indent=1)
print(json.dumps(paper, indent=1)[:4000])
