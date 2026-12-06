"""Markdown tables from results/*.csv -> results/tables.md (used to write results.md)."""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R = f'{HERE}/results'
f3 = lambda v, lo, hi, k=3: f'{v:.{k}f} [{lo:.{k}f}, {hi:.{k}f}]'
s3 = lambda v, lo, hi, k=3: f'{v:+.{k}f} [{lo:+.{k}f}, {hi:+.{k}f}]'
pc = lambda v, lo, hi, k=1: f'{v:+.{k}%} [{lo:+.{k}%}, {hi:+.{k}%}]'
L = []

# ---- test 1
t1 = pd.read_csv(f'{R}/t1_within_bin.csv')
L += ['## Test 1: within-bin AUROC', '']
for design in ['(b) 10 equal-weight bins, in band', '(a) 20 equal-weight bins, all rows',
               '(c) 20 bins of the calibrated probability, floor ties kept (all rows)', '(d1) in band, bin x UTC day',
               '(d2) in band, bin x trader', 'in band, unstratified (reference)', 'all rows, unstratified (reference)']:
    d = t1[t1.design == design]
    r0 = d.iloc[0]
    L += [f'### {design} (strata with pairs: {int(r0.strata_with_pairs)}, share of the subset\'s pairs inside strata: {r0.share_of_pairs_within_strata:.4f})', '',
          '| Score | Within-stratum AUROC [CI] | minus first-passage [CI] |', '|---|---|---|']
    for _, r in d.iterrows():
        L.append(f'| {r.score} | {f3(r.auroc, r.auroc_lo, r.auroc_hi)} | {s3(r.d_vs_first_passage, r.d_lo, r.d_hi)} |')
    L.append('')
L += ['### Contrasts', '', '| Design | Contrast | Difference [CI] |', '|---|---|---|']
for _, r in t1[t1.design.str.contains('contrast')].iterrows():
    L.append(f'| {r.design} | {r.score} | {s3(r.d_vs_first_passage, r.d_lo, r.d_hi)} |')
L += ['', '### (e) Reverse stratification', '', '| Design | Score | AUROC [CI] |', '|---|---|---|']
for _, r in t1[t1.design.str.startswith('(e)') & ~t1.design.str.contains('contrast')].iterrows():
    L.append(f'| {r.design} | {r.score} | {f3(r.auroc, r.auroc_lo, r.auroc_hi)} |')
per = pd.read_csv(f'{R}/t1_per_bin.csv')
L += ['', '### Per in-band bin (point estimates)', '', '| Bin | p_arith range | Rows | Positive rows | Prevalence (w) | First-passage | A logistic | A HGB | A+S HGB | A+S+T HGB |', '|---|---|---|---|---|---|---|---|---|---|']
for _, r in per[per.design == 'in band, 10 bins'].iterrows():
    L.append(f'| {int(r.bin) + 1} | {r.p_arith_lo:.3f}-{r.p_arith_hi:.3f} | {int(r.rows):,} | {int(r.positive_rows)} | {r.prevalence:.3f} | '
             f'{r["auroc first-passage (-dist/sigma)"]:.3f} | {r["auroc A logistic"]:.3f} | {r["auroc A HGB"]:.3f} | {r["auroc A+S HGB"]:.3f} | {r["auroc A+S+T HGB"]:.3f} |')

# ---- test 2
t2 = pd.read_csv(f'{R}/t2_encompassing.csv')
L += ['', '## Test 2: encompassing', '', '| Subset | Model | beta(model) [CI] | beta(formula) [CI] | beta(model), spline baseline [CI] | OOF log-loss gain [CI] (relative) | OOF Brier skill [CI] | OOF gain, spline baseline (relative) | formula over model, OOF log-loss gain [CI] |',
      '|---|---|---|---|---|---|---|---|---|']
for _, r in t2[~t2.model.str.contains('reference')].iterrows():
    L.append(f'| {r.subset} | {r.model} | {f3(r.beta_model, r.beta_model_lo, r.beta_model_hi, 2)} | {f3(r.beta_formula, r.beta_formula_lo, r.beta_formula_hi, 2)} | '
             f'{f3(r.beta_model_spline, r.beta_model_spline_lo, r.beta_model_spline_hi, 2)} | {s3(r.oof_ll_gain_linear, r.oof_ll_gain_linear_lo, r.oof_ll_gain_linear_hi, 4)} '
             f'({r.oof_ll_gain_rel_linear:+.1%}) | {pc(r.oof_brier_skill_linear, r.oof_brier_skill_linear_lo, r.oof_brier_skill_linear_hi)} | '
             f'{r.oof_ll_gain_spline:+.4f} ({r.oof_ll_gain_rel_spline:+.1%}) | {s3(r.oof_ll_gain_formula_over_model, r.oof_ll_gain_formula_over_model_lo, r.oof_ll_gain_formula_over_model_hi, 4)} |')
L += ['', '| Subset | Model | As shipped: Brier skill vs calibrated formula [CI] | As shipped: log-loss gain [CI] | Recalibrated (cross-fit): Brier skill [CI] | Recalibrated: log-loss gain [CI] | logit slope / intercept of y on logit(model) | mean predicted / base rate |',
      '|---|---|---|---|---|---|---|---|']
for _, r in t2.iterrows():
    if 'reference' in r.model:
        L.append(f'| {r.subset} | {r.model} | | | | | {r.model_logit_slope:.2f} / {r.model_logit_intercept:+.2f} | {r.mean_pred_formula:.3f} / {r.base_rate:.3f} |')
        continue
    L.append(f'| {r.subset} | {r.model} | {pc(r.asis_brier_skill, r.asis_brier_skill_lo, r.asis_brier_skill_hi)} | {s3(r.asis_ll_gain, r.asis_ll_gain_lo, r.asis_ll_gain_hi, 4)} | '
             f'{pc(r.recal_model_brier_skill, r.recal_model_brier_skill_lo, r.recal_model_brier_skill_hi)} | {s3(r.recal_model_ll_gain, r.recal_model_ll_gain_lo, r.recal_model_ll_gain_hi, 4)} | '
             f'{r.model_logit_slope:.2f} / {r.model_logit_intercept:+.2f} | {r.mean_pred_model:.3f} / {r.base_rate:.3f} |')

# ---- test 3
t3 = pd.read_csv(f'{R}/t3_band.csv')
L += ['', '## Test 3: band sensitivity and mirror band', '',
      '| Band | Rows | Positive rows | Prevalence | First-passage AUROC | A HGB | A+S HGB | A+S+T HGB | A+S+T HGB - first-passage [CI] | A HGB - first-passage [CI] | Brier skill as shipped [CI] | Brier skill recalibrated [CI] |',
      '|---|---|---|---|---|---|---|---|---|---|---|---|']
for _, r in t3.iterrows():
    if pd.isna(r.get('auroc_first_passage')):
        L.append(f'| {r.band} | {int(r.rows):,} | {int(r.positive_rows)} | {r.prevalence:.4f} | no positives | | | | | | | |')
        continue
    L.append(f'| {r.band} | {int(r.rows):,} | {int(r.positive_rows)} | {r.prevalence:.3f} | {f3(r.auroc_first_passage, r.auroc_first_passage_lo, r.auroc_first_passage_hi)} | '
             f'{r["auroc A HGB"]:.3f} | {r["auroc A+S HGB"]:.3f} | {r["auroc A+S+T HGB"]:.3f} | {s3(r["dauroc A+S+T HGB"], r["dauroc A+S+T HGB lo"], r["dauroc A+S+T HGB hi"])} | '
             f'{s3(r["dauroc A HGB"], r["dauroc A HGB lo"], r["dauroc A HGB hi"])} | {pc(r["brier_skill A+S+T HGB"], r["brier_skill A+S+T HGB lo"], r["brier_skill A+S+T HGB hi"])} | '
             f'{pc(r["recal_brier_skill A+S+T HGB"], r["recal_brier_skill A+S+T HGB lo"], r["recal_brier_skill A+S+T HGB hi"])} |')
L += ['', '### Mirror band: the selecting model against the formula', '', '| Band selected on | Rows | Overlap with the formula band | Selecting model AUROC [CI] | First-passage AUROC [CI] | model - formula [CI] |', '|---|---|---|---|---|---|']
for _, r in t3[t3.kind == 'mirror'].iterrows():
    name = r.band.split('selected on ')[1].split(' (')[0]
    L.append(f'| {name} | {int(r.rows):,} | {r.overlap_with_formula_band_rows:.1%} | {f3(r[f"auroc {name}"], r[f"auroc {name} lo"], r[f"auroc {name} hi"])} | '
             f'{f3(r.auroc_first_passage, r.auroc_first_passage_lo, r.auroc_first_passage_hi)} | {s3(r[f"dauroc {name}"], r[f"dauroc {name} lo"], r[f"dauroc {name} hi"])} |')

# ---- test 4
if os.path.exists(f'{R}/t4_placebo.csv'):
    t4 = pd.read_csv(f'{R}/t4_placebo.csv')
    L += ['', '## Test 4: placebo', '', '| Score | AUROC all | In-band AUROC [CI] | in band minus A HGB [CI] | Within 10 in-band bins [CI] | within-bin minus A HGB [CI] | within-bin minus first-passage [CI] | In-band Brier skill vs formula [CI] | Mirror: model - formula [CI] |',
          '|---|---|---|---|---|---|---|---|---|']
    for _, r in t4.iterrows():
        mir = s3(r.mirror_model_minus_formula, r.mirror_lo, r.mirror_hi) if pd.notna(r.get('mirror_model_minus_formula')) else ''
        L.append(f'| {r.score} | {r.auroc_all:.4f} | {f3(r.auroc_band, r.auroc_band_lo, r.auroc_band_hi)} | {s3(r.auroc_band_minus_A, r.auroc_band_minus_A_lo, r.auroc_band_minus_A_hi)} | '
                 f'{f3(r.within_band10, r.within_band10_lo, r.within_band10_hi)} | {s3(r.within_band10_minus_A, r.within_band10_minus_A_lo, r.within_band10_minus_A_hi)} | '
                 f'{s3(r.within_band10_minus_formula, r.within_band10_minus_formula_lo, r.within_band10_minus_formula_hi)} | '
                 f'{pc(r.brier_skill_band_vs_formula, r.brier_skill_band_vs_formula_lo, r.brier_skill_band_vs_formula_hi)} | {mir} |')

# ---- test 5
if os.path.exists(f'{R}/t5_null.csv'):
    t5 = pd.read_csv(f'{R}/t5_null.csv')
    L += ['', '## Test 5: synthetic null (labels drawn from the calibrated first-passage probability)', '',
          '| Seed | Score | In-band positives | In-band AUROC | minus q [CI] | Within 10 in-band bins | minus q [CI] | Within 20 bins minus q [CI] | In-band Brier skill vs q [CI] | Mirror model - formula [CI] | beta(model) in band [CI] | Capture 10% minus q [CI] |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for _, r in t5.iterrows():
        mir = s3(r.mirror_model_minus_formula, r.mirror_lo, r.mirror_hi) if pd.notna(r.get('mirror_model_minus_formula')) else ''
        bet = f3(r.beta_model_band, r.beta_model_band_lo, r.beta_model_band_hi, 2) if pd.notna(r.get('beta_model_band')) else ''
        L.append(f'| {int(r.seed)} | {r.score} | {int(r.positive_rows_band)} | {r.auroc_band:.3f} | {s3(r.auroc_band_minus_q, r.auroc_band_minus_q_lo, r.auroc_band_minus_q_hi)} | '
                 f'{r.within_band10:.3f} | {s3(r.within_band10_minus_q, r.within_band10_minus_q_lo, r.within_band10_minus_q_hi)} | {s3(r.within20_minus_q, r.within20_minus_q_lo, r.within20_minus_q_hi)} | '
                 f'{pc(r.brier_skill_band, r.brier_skill_band_lo, r.brier_skill_band_hi)} | {mir} | {bet} | {s3(r.capture10_minus_q, r.capture10_minus_q_lo, r.capture10_minus_q_hi)} |')

# ---- test 6
if os.path.exists(f'{R}/t6_reversed.csv'):
    t6 = pd.read_csv(f'{R}/t6_reversed.csv')
    L += ['', '## Test 6: reversed split (train Oct-Dec, evaluate Jul-Sep)', '',
          '| Evaluation | Score | AUROC all [CI] | Brier skill all vs formula [CI] | In-band AUROC [CI] | minus formula [CI] | Within 10 in-band bins [CI] | minus formula [CI] | Within 20 bins minus formula [CI] | In-band Brier skill [CI] | Mirror: model - formula [CI] | beta(model) in band [CI] | In-band capture 10% minus formula [CI] |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for _, r in t6.iterrows():
        mir = s3(r.mirror_model_minus_formula, r.mirror_lo, r.mirror_hi) if pd.notna(r.get('mirror_model_minus_formula')) else ''
        bet = f3(r.beta_model_band, r.beta_model_band_lo, r.beta_model_band_hi, 2) if pd.notna(r.get('beta_model_band')) else ''
        L.append(f'| {r.evaluation} | {r.score} | {f3(r.auroc_all, r.auroc_all_lo, r.auroc_all_hi)} | {pc(r.skill_brier_all, r.skill_brier_all_lo, r.skill_brier_all_hi)} | '
                 f'{f3(r.auroc_band, r.auroc_band_lo, r.auroc_band_hi)} | {s3(r.auroc_band_minus_fp, r.auroc_band_minus_fp_lo, r.auroc_band_minus_fp_hi)} | '
                 f'{f3(r.within_band10, r.within_band10_lo, r.within_band10_hi)} | {s3(r.within_band10_minus_fp, r.within_band10_minus_fp_lo, r.within_band10_minus_fp_hi)} | '
                 f'{s3(r.within20_minus_fp, r.within20_minus_fp_lo, r.within20_minus_fp_hi)} | {pc(r.skill_brier_band, r.skill_brier_band_lo, r.skill_brier_band_hi)} | {mir} | {bet} | '
                 f'{s3(r.capture10_minus_fp, r.capture10_minus_fp_lo, r.capture10_minus_fp_hi)} |')
    L += ['', f'Rows / band rows / band positives / prevalence: ' + '; '.join(
        f'{e}: {int(g.rows.iloc[0]):,} / {int(g.band_rows.iloc[0]):,} / {int(g.positive_rows_band.iloc[0])} / {g.prevalence.iloc[0]:.3f} (band {g.prevalence_band.iloc[0]:.3f})'
        for e, g in t6.groupby('evaluation'))]

# ---- test 7
t7 = pd.read_csv(f'{R}/t7_decision.csv')
L += ['', '## Test 7: in-band decision relevance', '', '| Label | Budget | Score | Caught [CI] | minus first-passage [CI] | minus random (= budget) [CI] | Lift | Liquidated share among clipped |', '|---|---|---|---|---|---|---|---|']
for _, r in t7.iterrows():
    L.append(f'| {r.label} | {r.budget:.0%} | {r.score} | {f3(r.caught, r.caught_lo, r.caught_hi)} | {s3(r.d_vs_first_passage, r.d_vs_first_passage_lo, r.d_vs_first_passage_hi)} | '
             f'{s3(r.d_vs_random_expected, r.d_vs_random_expected_lo, r.d_vs_random_expected_hi)} | {r.lift:.2f} | {r.precision_in_clipped:.3f} |')

# ---- supplementary
if os.path.exists(f'{R}/supp_touch.csv'):
    st = pd.read_csv(f'{R}/supp_touch.csv')
    L += ['', '## Supplementary: price path or trader?', '', json.dumps(json.load(open(f'{R}/supp_touch_stats.json')), indent=1), '',
          '| Target | Design | Score | Rows | Positive rows | AUROC [trader CI] | minus first-passage (or adverse minus favourable) [trader CI] | same, day-block CI |', '|---|---|---|---|---|---|---|---|']
    for _, r in st.iterrows():
        if pd.isna(r.get('auroc')):
            L.append(f'| {r.target} | {r.design} | {r.score} | {int(r.rows):,} | | | {s3(r.d_vs_first_passage, r.d_lo, r.d_hi)} | [{r.d_lo_day_block:+.3f}, {r.d_hi_day_block:+.3f}] |')
        else:
            L.append(f'| {r.target} | {r.design} | {r.score} | {int(r.rows):,} | {int(r.positive_rows)} | {f3(r.auroc, r.auroc_lo, r.auroc_hi)} | {s3(r.d_vs_first_passage, r.d_lo, r.d_hi)} | [{r.d_lo_day_block:+.3f}, {r.d_hi_day_block:+.3f}] |')
if os.path.exists(f'{R}/t8_day_bootstrap.csv'):
    t8 = pd.read_csv(f'{R}/t8_day_bootstrap.csv')
    L += ['', '## Sensitivity: calendar-block bootstrap', '', '| Quantity | Point | UTC-day blocks (92) | 7-day blocks (14) |', '|---|---|---|---|']
    for q, g in t8.groupby('quantity', sort=False):
        a, b = g[g.block == 'UTC day'].iloc[0], g[g.block == '7-day block'].iloc[0]
        L.append(f'| {q} | {a.point:+.4f} | [{a.lo:+.4f}, {a.hi:+.4f}] | [{b.lo:+.4f}, {b.hi:+.4f}] |')
open(f'{R}/tables.md', 'w').write('\n'.join(L) + '\n')
print('\n'.join(L))
