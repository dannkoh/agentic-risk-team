# In-band isolation: is the learned model's ranking gain on the formula's middle cases real information?

Development period only (episodes starting 2024-07-01 .. 2024-12-31). Built on the liquidation-hazard experiment
(`../liquidation_hazard`, read only: `work/rows.parquet`, `work/preds_test.parquet`, `work/models.pkl`, the real-collateral
episode statics for one trait recomputation) and Binance minute klines of the development window (supplementary only). No
2025+ data was read. Nothing in `../liquidation_hazard` was modified; `hazard_model.py` is a verbatim copy.

## 1. Question

The hazard experiment found that, among test decisions whose first-passage probability `p_arith` lies in [1%, 30%] ("in
band"), the learned models rank 24 h liquidations better than the calibrated first-passage score (AUROC 0.748 for HGB
A+S+T against 0.662) while their in-band probabilities are not more accurate (Brier skill -0.8% [-2.5%, +0.7%]). Is the
ranking gain real information, or an artefact of (a) selecting the band with the baseline's own score (restriction of
range), (b) overfitting, or (c) the evaluation (weights, ties, bins, bootstrap)? Every test below was designed so that it
could come out against the claim; one of them (the band test with its mirror band) does.

**Short answer.** Two different claims hide in "the model ranks the hard cases better", and they come apart:
- *The model carries information the first-passage score does not* — **survives every test.** Among decisions the formula
  scores as equally risky (10 equal-weight bins inside the band) the model ranks a liquidated decision above a
  non-liquidated one 69.9% of the time [67.4, 72.2] against 52.6% for the formula's own residual spread; the formula does
  not encompass the model (coefficient 0.56 [0.49, 0.63], out-of-fold log loss -5.7% in band); the synthetic null, the
  placebos, the reversed split and a calendar-day bootstrap leave it standing.
- *The model is better than the formula on hard cases, AUROC 0.75 vs 0.66* — **does not survive as stated.** The size of
  that gap is set by choosing the band with the formula: it grows from +0.03 to +0.21 as the band narrows, it appears in
  every slice of the formula's score (not specifically 1-30%), and if the same share of decisions is chosen as "hard" by
  the model's own score instead, the formula ranks them as well as the model (0.669 vs 0.665; in the reversed split the
  model keeps a +0.032 [-0.003, +0.068] edge there).
- *The probabilities are not more accurate* — **mostly a calibration artefact.** After the same cross-fitted
  recalibration of both scores on the test quarter, the model's in-band Brier skill is +1.2% [+0.2%, +2.3%].

## 2. Definitions and every assumption

**Rows, label, weights, split** (unchanged from the hazard experiment). A row is one risk-increasing decision on one GMX
leg; `y24` = GMX records a liquidation of the leg within 24 h (as traded). Trader-cap weights `w = min(1, 10 / decisions of
the trader in the period) / legs in the decision`. Forward split: train = episodes starting Jul-Sep (113,818 rows), test =
Oct-Dec (86,032 rows, 9,176 traders, weighted prevalence 12.35%). All metrics are weighted by `w`.

**Scores.** First-passage probability `p_arith = 2 Phi(-dist/sigma_day)` (floored at 1e-6; 27.2% of test weight sits at the
floor). *Calibrated first-passage* = the one-variable logistic on logit `p_arith` fitted on the training rows (the hazard
experiment's `arith_cal`). For *ranking* the formula is represented by `-dist_sigma`, which orders rows exactly as
`p_arith` wherever `p_arith` is not floored (Spearman 1.0000 with the calibrated score on unfloored rows) and keeps
ordering the floored rows; this gives the formula its full resolution, the conservative choice. Models: the stored test
predictions of the hazard experiment's L2 logistic and HistGradientBoosting (HGB) fits on A (14 arithmetic columns),
A+S (+16 state), A+S+T (+9 trait); "full model" = HGB A+S+T.

**Band.** `p_arith` in [1%, 30%] (pre-registered in the hazard experiment): 19,741 test rows (22.9%; 21.7% of weight),
843 positive rows (7.4% of positive rows, 8.3% of positive weight), 3,520 traders, weighted prevalence 4.74%.

**Within-stratum (pooled) AUROC.** For strata s (bins), `sum_s U_s / sum_s P_s N_s`, where `U_s` sums `w_i w_j` over
liquidated i and non-liquidated j of the same stratum with score_i > score_j (ties 1/2) and `P_s`, `N_s` are the weighted
positive and negative totals: the probability that a liquidated decision outranks a non-liquidated decision *from the same
stratum*. Strata used: 20 equal-weight bins of the formula score over all test rows; 10 equal-weight bins inside the band;
the brief's literal 20 bins of the calibrated probability with the floor tie kept (16 non-empty); in-band bins x UTC day;
in-band bins x trader; and the reverse, equal-weight bins of each *model's* score. Equal-weight = equal total `w`. Bins are
fixed functions of the score (no labels), computed once on the evaluation rows.

**Intervals.** 200 paired whole-trader bootstrap draws of the evaluation rows (seed 0, identical to the hazard
experiment's), percentile 95% intervals; every paired difference uses the same draws. Sensitivity: calendar-day (92
blocks) and 7-day (14 blocks) block bootstraps (section 4.8).

**Encompassing (test 2).** Weighted logistic `y24 ~ 1 + logit(calibrated first-passage) + logit(model)` fitted by Newton
steps (ridge 1e-8) on the test rows (all, or in band); coefficient CI by refitting on each bootstrap draw. Out-of-sample:
test traders split 50/50 at random, fit on one half and score the other and back (2-fold cross-fitting by trader),
repeated for 5 random splits; per-row out-of-fold losses averaged over splits, the paired difference bootstrapped by
trader. Robust baseline: a restricted cubic spline (5 knots at weighted quantiles 5/27.5/50/72.5/95%) of the *unfloored*
logit of the first-passage probability (computed in log space, clipped at logit 1e-12) replaces the straight line.
"Recalibrated" scores are the same cross-fitted one-variable logistic on logit(score), separately per subset.

**Band sensitivity and mirror band (test 3).** Bands [0.5%, 50%], [1%, 30%], [2%, 20%], [5%, 15%] and equal-weight deciles
of the formula score over all test rows. *Mirror band*: the rows whose weighted quantile of a model's own score lies in the
quantile range the [1%, 30%] band occupies in the formula's distribution (weighted quantiles 0.422-0.638), i.e. the same
share of decisions declared "middle" by the model instead of the formula.

**Placebo (test 4).** Cells = equal-weight decile of the formula score on the training rows x UTC day of the decision. The
whole S+T block of a row (25 columns, moved together) is permuted across rows of the same cell (99.4% of training rows
receive a different block); A+S+T HGB is refitted with the hazard settings (same 20% validation traders, seed 5;
iterations chosen on the shuffled validation rows) and scored on the untouched test rows. Three shuffle seeds; the
logistic once. Test-time-only placebo: the stored A+S+T HGB scored with S+T (and separately S only, T only) permuted within
the test cells; 5 seeds.

**Synthetic null (test 5).** `y_null ~ Bernoulli(q)` independently for every train and test row, `q` = the calibrated
first-passage probability (fitted on the real training labels). The calibrated score, A logistic, A HGB, A+S HGB, A+S+T HGB
are refitted on `y_null` (same settings) and evaluated on the test rows' `y_null` exactly as on real labels, against `q`
itself (the best possible score under the null). Five seeds.

**Reversed split (test 6).** Train on Oct-Dec episodes, evaluate on Jul-Sep episodes. The brief's embargo ("drop episodes
that started before October but ended after") is applied to the side where those episodes now sit, the evaluation set
(17,088 rows, 15.0% of Jul-Sep rows; the same episodes the forward embargo variant dropped); kept in a sensitivity row. The stored
traits of Oct-Dec rows are computed from history since 1 July, i.e. partly from the Jul-Sep outcomes that are now the
evaluation labels; the primary A+S+T runs therefore recompute the training rows' traits from Oct-Dec history only (cold on
1 October, mirroring the forward split's cold start on 1 July; the copied trait code reproduces the stored traits exactly,
max difference 0, identical missing patterns, when started on 1 July). Rows with history fall from 63.0% to 47.0% of
Q4 weight. Validation traders: 20% of Oct-Dec traders (seed 5). Weights are the stored per-period weights (not recomputed
for the embargoed subset). The calibrated first-passage score is refitted on Oct-Dec.

**Decision relevance (test 7).** Inside the band, rank decisions by a score, clip the top 10% / 20% of in-band weighted
decisions, report the share of in-band weighted y24 (and y_ep) positives caught; ties broken by a fixed random jitter; a
seeded random ranking; paired differences.

**Supplementary (price path or trader?).** From Binance minute highs/lows (development window only): `touch_adv` = the
frozen leg's liquidation price `P (1 - side x dist)` is reached within minutes k..k+1439 of the decision minute k (the fill
is at minute k's open; holding costs ignored, as in the formula); `touch_fav` = the price moves the same distance in the
trader's favour within the same window. 164 decisions after 2024-12-31 00:00 (window past the data) are excluded. The
liquidation price recomputed from the klines reproduces the stored `dist` exactly (max difference 0.0).

## 3. Sanity checks (`sanity_headline.py`, `results/sanity.json`)

| Check | Hazard experiment | This folder |
|---|---|---|
| Test rows / traders / weighted prevalence | 86,032 / 9,176 / 12.4% | 86,032 / 9,176 / 12.35%; decision ids, weights, labels aligned with `preds_test.parquet` |
| AUROC, calibrated first-passage (all test rows) | 0.879 [0.873, 0.884] | **0.8785 [0.8730, 0.8839]** |
| AUROC, A+S+T HGB | 0.885 [0.881, 0.890] | **0.8855 [0.8806, 0.8904]** |
| Brier skill, A+S+T HGB over calibrated first-passage | +1.8% [+0.8, +2.8] | **+1.84% [+0.81%, +2.79%]** |
| In band: first-passage / A HGB / A+S HGB / A+S+T HGB AUROC | 0.662 / 0.706 / 0.743 / 0.748 | **0.6618 / 0.7063 / 0.7431 / 0.7478** |
| In band: dAUROC full - first-passage; Brier skill | +0.086 [+0.053, +0.116]; -0.8% [-2.5, +0.7] | **+0.0861 [+0.0528, +0.1157]; -0.78% [-2.53%, +0.72%]** |
| Refits with the copied procedure (OMP 2 threads): calibrated, A/A+S/A+S+T logistic and HGB | stored predictions | **bit-identical** (max abs difference 0 for all 7; same C and iterations) |
| Pooled AUROC code against brute-force pairwise sums (3,000-row subsample; 1 and 4 strata) | | 0.9034025 vs 0.9034025; 0.9036794 vs 0.9036794 |
| Same-minute account-state leak rows (verification 8.3 of the hazard experiment) | 27 test rows | 27 test rows, **0 in band** |
| Reversed split: copied trait code reproduces the stored traits | | max abs difference 0.0 on all 10 trait columns |

## 4. Results

### 4.1 Test 1: within-bin AUROC (does the model rank decisions the formula scores as equally risky?)

| Strata | Pairs inside strata | First-passage (residual) | A logistic | A HGB | A+S HGB | A+S+T logistic | **A+S+T HGB** | A+S+T HGB - first-passage |
|---|---|---|---|---|---|---|---|---|
| **10 equal-weight bins, in band** | 9.8% of in-band pairs | 0.526 [0.496, 0.553] | 0.623 [0.594, 0.649] | 0.653 [0.630, 0.679] | 0.697 [0.673, 0.721] | 0.651 [0.625, 0.677] | **0.699 [0.674, 0.722]** | **+0.173 [+0.140, +0.212]** |
| 20 equal-weight bins, all rows | 3.8% of all pairs | 0.537 [0.528, 0.546] | 0.586 [0.574, 0.598] | 0.576 [0.563, 0.587] | 0.610 [0.601, 0.622] | 0.620 [0.610, 0.631] | **0.629 [0.619, 0.640]** | +0.093 [+0.079, +0.106] |
| 20 bins of the calibrated probability, floor tie kept (16 non-empty) | 3.9% | 0.539 [0.530, 0.548] | 0.588 | 0.577 | 0.610 | 0.621 | 0.629 [0.619, 0.641] | +0.090 [+0.077, +0.103] |
| In band, bin x UTC day (386 strata) | 0.14% | 0.553 [0.510, 0.594] | 0.651 | 0.681 | 0.724 | 0.656 | **0.723 [0.688, 0.752]** | +0.171 [+0.121, +0.223] |
| In band, bin x trader (325 strata) | 0.003% | 0.516 [0.365, 0.643] | 0.536 | 0.606 | 0.718 [0.594, 0.830] | 0.579 | 0.664 [0.513, 0.800] | +0.148 [-0.065, +0.348] |
| (reference) in band, unstratified | 100% | 0.662 [0.636, 0.687] | 0.700 | 0.706 | 0.743 | 0.713 | 0.748 [0.727, 0.768] | +0.086 [+0.053, +0.116] |

The model beats the formula's residual inside every one of the 10 in-band bins (point estimates 0.63-0.83 against
0.48-0.57; `results/t1_per_bin.csv`). Paired contrasts inside the 10 in-band bins: state, A+S HGB - A HGB **+0.044
[+0.020, +0.065]**; trait, A+S+T HGB - A+S HGB +0.002 [-0.008, +0.012]; trees over logistic on the full set +0.048
[+0.023, +0.070]; A HGB - A logistic +0.030 [-0.005, +0.062]. Over all 20 bins the trait does add (+0.020 [+0.012,
+0.026]), but not inside the band. The bin x day strata compare only decisions made on the same day (common price shocks
removed) and the gain is unchanged; the bin x trader strata (within-trader comparisons) have too few pairs to say much.

**Reverse stratification** (bins of the model's score; is there information in the formula the model lacks?):

| Strata | First-passage inside the model's bins | Model inside its own bins | First-passage - model [CI] |
|---|---|---|---|
| 10 equal-weight bins of A+S+T HGB, in band | 0.561 [0.533, 0.591] | 0.539 [0.514, 0.560] | +0.022 [-0.015, +0.056] |
| 10 bins of A HGB, in band | 0.578 [0.553, 0.604] | 0.537 [0.508, 0.563] | +0.041 [+0.002, +0.086] |
| 10 bins of A logistic, in band | 0.533 [0.505, 0.565] | 0.530 [0.504, 0.558] | +0.002 [-0.030, +0.043] |
| 20 bins of A+S+T HGB, all rows | 0.581 [0.570, 0.590] | 0.545 [0.537, 0.554] | |

Asymmetric: holding the formula fixed, the full model adds +0.17 of within-bin AUROC; holding the model fixed, the formula
adds +0.02 (not distinguishable from zero in band). Over all rows the formula still carries some ranking the HGB lacks
(0.581 inside the model's bins); the A HGB alone misses some of the formula's information (in band +0.041).

### 4.2 Test 2: forecast encompassing (`results/t2_encompassing.csv`)

| Subset | Model | coef. on logit(model) [CI] | coef. on logit(formula) [CI] | coef., spline baseline [CI] | Out-of-fold log-loss gain [CI] (relative) | OOF Brier skill [CI] | Formula added to the model: OOF log-loss gain [CI] |
|---|---|---|---|---|---|---|---|
| in band | **A+S+T HGB** | **0.56 [0.49, 0.63]** | 0.50 [0.25, 0.74] | 0.56 [0.49, 0.63] | **+0.0105 [+0.0075, +0.0140] (5.7%)** | **+1.7% [+0.6%, +2.6%]** | +0.0010 [-0.0001, +0.0019] |
| in band | A+S HGB | 0.52 [0.45, 0.59] | 0.54 [0.32, 0.79] | 0.52 [0.45, 0.59] | +0.0104 [+0.0074, +0.0135] (5.6%) | +1.8% [+0.9%, +2.8%] | +0.0012 [+0.0001, +0.0022] |
| in band | A HGB | 0.51 [0.43, 0.59] | 0.62 [0.38, 0.86] | 0.50 [0.42, 0.58] | +0.0064 [+0.0043, +0.0085] (3.5%) | +1.1% [+0.5%, +1.9%] | +0.0016 [+0.0003, +0.0027] |
| in band | A logistic | 0.99 [0.76, 1.24] | 0.34 [0.05, 0.64] | 0.97 [0.74, 1.23] | +0.0042 [+0.0021, +0.0064] (2.3%) | +0.8% [+0.1%, +1.6%] | +0.0001 [-0.0005, +0.0007] |
| in band | A+S+T logistic | 0.76 [0.62, 0.91] | 0.49 [0.22, 0.78] | 0.75 [0.62, 0.90] | +0.0060 [+0.0039, +0.0085] (3.3%) | +1.0% [+0.3%, +1.7%] | +0.0008 [-0.0002, +0.0017] |
| all rows | A+S+T HGB | 0.55 [0.51, 0.59] | 0.42 [0.34, 0.48] | 0.52 [0.48, 0.57] | +0.0103 [+0.0089, +0.0121] (4.0%) | +3.0% [+2.3%, +3.6%] | +0.0029 [+0.0019, +0.0036] |
| all rows | A logistic | 0.77 [0.67, 0.84] | 0.34 [0.24, 0.47] | 0.69 [0.59, 0.78] | +0.0048 [+0.0035, +0.0059] (1.8%) | +1.1% [+0.7%, +1.6%] | +0.0007 [+0.0003, +0.0012] |

No bootstrap draw put the model coefficient at or below 0, in any row. The spline baseline (any smooth function of the
formula, not only a line in its logit) changes nothing in band. In band the model almost encompasses the formula (adding
the formula to the recalibrated model gains +0.0010 [-0.0001, +0.0019]).

**Why the in-band probabilities looked no better** (same cross-fitting; "recalibrated" = both scores recalibrated):

| Subset | Model | As shipped: Brier skill [CI] | As shipped: log-loss gain [CI] | Recalibrated: Brier skill [CI] | Recalibrated: log-loss gain [CI] | logit slope / intercept of y on logit(model) | mean predicted / base rate |
|---|---|---|---|---|---|---|---|
| in band | A+S+T HGB | -0.8% [-2.5%, +0.7%] | +0.0081 [+0.0037, +0.0125] | **+1.2% [+0.2%, +2.3%]** | +0.0095 [+0.0058, +0.0134] | 0.63 / -0.87 | 0.042 / 0.047 |
| in band | A+S HGB | -1.5% [-3.5%, +0.6%] | +0.0059 [+0.0009, +0.0110] | +1.3% [+0.2%, +2.4%] | +0.0092 [+0.0054, +0.0128] | 0.58 / -0.99 | 0.043 / 0.047 |
| in band | A logistic | +0.4% [-0.6%, +1.4%] | +0.0030 [+0.0007, +0.0055] | +0.7% [-0.1%, +1.6%] | +0.0041 [+0.0016, +0.0068] | 1.16 / -0.04 | 0.070 / 0.047 |
| in band | calibrated first-passage | | | | | 1.14 / -0.03 | 0.068 / 0.047 |

In band the HGB probabilities are too spread out (slope 0.63: confident in both directions) and the calibrated formula
over-predicts (6.8% against 4.7%). Brier punishes the HGB's spread; log loss already favours it as shipped. With both
recalibrated on the test quarter (cross-fitted, so no row is scored by a fit that saw it) the model's in-band probabilities
are more accurate by +1.2% Brier skill. The recalibration uses test-quarter labels: in deployment it is a recalibration on
a recent window, not free.

### 4.3 Test 3: band sensitivity and the mirror band (`results/t3_band.csv`)

| Band (p_arith) | Rows | Positive rows | First-passage AUROC [CI] | A HGB | A+S HGB | A+S+T HGB | Full - first-passage [CI] | Brier skill as shipped [CI] | Brier skill recalibrated [CI] |
|---|---|---|---|---|---|---|---|---|---|
| [0.5%, 50%] | 30,111 | 1,821 | 0.726 [0.709, 0.742] | 0.721 | 0.752 | 0.754 | +0.028 [+0.010, +0.046] | -0.4% [-1.9%, +1.0%] | +0.8% [-0.4%, +1.9%] |
| **[1%, 30%] (pre-registered)** | 19,741 | 843 | 0.662 [0.636, 0.687] | 0.706 | 0.743 | 0.748 | **+0.086 [+0.053, +0.116]** | -0.8% [-2.5%, +0.7%] | +1.2% [+0.2%, +2.3%] |
| [2%, 20%] | 12,935 | 475 | 0.611 [0.573, 0.647] | 0.700 | 0.739 | 0.749 | +0.138 [+0.096, +0.180] | -0.6% [-2.8%, +1.6%] | +1.7% [+0.4%, +2.8%] |
| [5%, 15%] | 6,668 | 253 | 0.524 [0.475, 0.583] | 0.688 | 0.728 | 0.738 | +0.213 [+0.136, +0.276] | +1.9% [-1.2%, +5.2%] | +2.3% [+0.4%, +4.1%] |
| decile 3 (p 1e-6 - 1.9e-5) | 6,853 | 12 | 0.531 | 0.768 | 0.759 | 0.782 | +0.251 [+0.046, +0.470] | -3.7% | -0.2% |
| decile 4 (p 1.9e-5 - 0.005) | 7,960 | 78 | 0.613 | 0.664 | 0.703 | 0.718 | +0.105 [+0.008, +0.213] | -2.6% | +0.1% |
| decile 5 (p 0.005 - 0.059) | 8,597 | 179 | 0.578 | 0.707 | 0.764 | 0.762 | +0.184 [+0.129, +0.255] | -2.0% | +1.0% |
| decile 6 (p 0.059 - 0.22) | 9,246 | 407 | 0.583 | 0.690 | 0.711 | 0.727 | +0.143 [+0.093, +0.198] | +0.0% | +1.6% |
| decile 7 (p 0.22 - 0.45) | 9,868 | 895 | 0.572 | 0.592 | 0.645 | 0.638 | +0.066 [+0.034, +0.106] | -0.3% | +1.9% |
| decile 8 (p 0.45 - 0.66) | 10,201 | 1,755 | 0.533 | 0.575 | 0.614 | 0.639 | +0.106 [+0.086, +0.130] | +1.7% | +4.1% |
| decile 9 (p 0.66 - 0.83) | 10,863 | 2,964 | 0.551 | 0.557 | 0.593 | 0.615 | +0.064 [+0.043, +0.083] | +1.1% | +3.0% |
| decile 10 (p 0.83 - 1) | 11,033 | 5,046 | 0.591 | 0.581 | 0.602 | 0.625 | +0.034 [+0.012, +0.055] | +4.4% | +2.3% |

Deciles 1-2 lie in the floored region (`p_arith` = 1e-6) with 7 and 19 positive rows; they are in `results/t3_band.csv`
and say nothing. The gain depends on the band: the narrower the slice of the formula, the lower the formula's own AUROC
(0.726 -> 0.524) while the model holds at 0.74-0.75. That is the signature of restriction of range on the selecting score,
and the gain is present in every informative decile, so it is not specific to the 1-30% region.

**Mirror band** (the same 21.7% of weight, chosen as "middle" by the model's score instead of the formula's):

| Band selected on | Rows (overlap with the formula band) | Selecting model AUROC | First-passage AUROC | Model - first-passage [CI] |
|---|---|---|---|---|
| **A+S+T HGB** | 20,012 (57.9%) | 0.665 [0.640, 0.688] | 0.669 [0.642, 0.693] | **-0.004 [-0.035, +0.025]** |
| A+S HGB | 19,892 (56.0%) | 0.691 [0.669, 0.713] | 0.689 [0.659, 0.712] | +0.002 [-0.021, +0.029] |
| A HGB | 20,237 (58.4%) | 0.681 [0.660, 0.702] | 0.706 [0.681, 0.732] | -0.024 [-0.052, +0.003] |
| A logistic | 19,487 (75.9%) | 0.674 [0.652, 0.698] | 0.656 [0.629, 0.685] | +0.018 [-0.009, +0.042] |
| A+S+T logistic | 19,828 (68.9%) | 0.660 [0.638, 0.683] | 0.654 [0.626, 0.680] | +0.006 [-0.019, +0.036] |

This is the contradiction case for the "hard cases" phrasing: when the model defines which decisions are hard, the
formula ranks those decisions as well as the model. Whichever score selects the band is handicapped inside it, so neither
in-band AUROC comparison measures which score is better on hard cases. (It does not undo test 1: the within-bin
comparisons are symmetric by design and the asymmetry there is +0.17 against +0.02.)

### 4.4 Test 4: placebos (`results/t4_placebo.csv`)

| Score | In-band AUROC [CI] | In band minus A HGB [CI] | Within 10 in-band bins [CI] | Within-bin minus A HGB [CI] |
|---|---|---|---|---|
| A HGB (stored) | 0.706 [0.687, 0.728] | 0 | 0.653 [0.630, 0.679] | 0 |
| **A+S+T HGB (stored, real S+T)** | **0.748 [0.727, 0.768]** | **+0.042 [+0.020, +0.061]** | **0.699 [0.674, 0.722]** | **+0.045 [+0.020, +0.068]** |
| Placebo: S+T shuffled in training (decile x day), seed 0 | 0.710 [0.690, 0.733] | +0.003 [-0.018, +0.023] | 0.652 [0.629, 0.676] | -0.002 [-0.028, +0.020] |
| same, seed 1 | 0.722 [0.704, 0.742] | +0.016 [-0.005, +0.033] | 0.664 [0.645, 0.688] | +0.011 [-0.012, +0.034] |
| same, seed 2 | 0.720 [0.703, 0.740] | +0.014 [-0.003, +0.032] | 0.669 [0.647, 0.693] | +0.015 [-0.004, +0.036] |
| same, logistic, seed 0 | 0.684 [0.658, 0.708] | -0.022 [-0.051, +0.003] | 0.606 [0.579, 0.635] | -0.048 [-0.081, -0.015] |
| Test-time shuffle of S+T, 5 seeds | 0.695 - 0.712 | -0.011 to +0.006 (all CIs include 0) | 0.635 - 0.657 | -0.018 to +0.004 |
| Test-time shuffle of S only, 5 seeds | 0.712 - 0.732 | +0.005 to +0.025 | 0.655 - 0.679 | +0.002 to +0.026 |
| Test-time shuffle of T only, 5 seeds | 0.731 - 0.736 | +0.025 to +0.030 | 0.679 - 0.687 | +0.026 to +0.033 |

The S+T part of the in-band gain disappears when S and T are decoupled from the row's own outcome (beyond the formula
decile and the day): refitted placebos land at 0.710-0.722 against 0.706 for A and 0.748 for the real fit, and the stored
model fed shuffled S+T drops to A's level. A small residual remains in two of three training placebos (+0.011 / +0.015
within-bin, CIs include 0), plausibly the decile-x-day information the shuffle keeps by design or extra capacity; the real
gain is 3-4 times larger. Shuffling S alone removes most of it, T alone about a third of the within-bin margin over A
(0.699 -> 0.683), consistent with the trait contrast being near zero in band.

### 4.5 Test 5: synthetic null, formula true by construction (`results/t5_null.csv`, 5 seeds)

| Quantity (model minus the true probability q) | A logistic | A HGB | A+S HGB | A+S+T HGB | Real labels, A+S+T HGB |
|---|---|---|---|---|---|
| In-band AUROC | -0.003 to +0.001 | -0.017 to -0.007 | -0.015 to -0.005 | -0.015 to -0.006 | **+0.086** (vs the calibrated formula) |
| Within 10 in-band bins | -0.011 to +0.005 | -0.020 to +0.001 | -0.010 to +0.000 | -0.010 to +0.002 | **+0.173** |
| Within 20 bins, all rows | -0.004 to +0.000 | -0.020 to -0.006 | -0.016 to -0.007 | -0.015 to -0.007 | **+0.093** |
| Mirror band: model - formula | -0.003 to +0.001 | -0.020 to -0.007 | -0.017 to -0.007 | -0.017 to -0.009 | -0.004 |
| In-band coefficient on logit(model) | -1.57 to +1.54, all CIs include 0 | -0.21 to +0.15, all CIs include 0 | -0.11 to +0.28, all include 0 | -0.16 to +0.25, all include 0 | **0.56 [0.49, 0.63]** |
| In-band Brier skill vs q | -0.1% to -0.0% | -0.5% to -0.3% | -0.5% to -0.2% | -0.6% to -0.2% | -0.8% (as shipped) |
| In-band capture at 10%, minus q | -0.003 to +0.010 | -0.021 to +0.014 | -0.022 to +0.003 | -0.027 to +0.013 | **+0.070** |

Under the null the in-band test sets hold 1,329-1,401 positive rows (more than the real 843, because q over-predicts in
band), so the null is if anything more powerful than the real evaluation. No within-bin CI of any of the 20 null fits lies
above zero; the pipeline (weights, ties, bins, bootstrap, refitting) does not manufacture a gain over the formula.

### 4.6 Test 6: reversed split, train Oct-Dec, evaluate Jul-Sep (`results/t6_reversed.csv`)

Primary evaluation: Jul-Sep episodes that end by 30 September, 96,730 rows, weighted prevalence 8.3%; band 17,853 rows,
781 positive rows (band prevalence 5.7%).

| Score | AUROC all [CI] | In-band AUROC [CI] | minus formula [CI] | Within 10 in-band bins [CI] | minus formula [CI] | In-band Brier skill [CI] | Mirror: model - formula [CI] | coef. in band [CI] | In-band capture 10%, minus formula [CI] |
|---|---|---|---|---|---|---|---|---|---|
| calibrated first-passage | 0.907 [0.902, 0.913] | 0.631 [0.606, 0.657] | | 0.515 [0.490, 0.541] | | | | | |
| A logistic | 0.913 | 0.685 [0.656, 0.711] | +0.053 [+0.028, +0.073] | 0.648 [0.615, 0.677] | +0.133 [+0.093, +0.177] | +1.9% [+1.2%, +2.7%] | +0.032 [+0.002, +0.065] | 0.97 [0.65, 1.27] | +0.104 [+0.060, +0.141] |
| A HGB | 0.909 | 0.655 [0.617, 0.688] | +0.024 [-0.008, +0.056] | 0.615 [0.581, 0.646] | +0.100 [+0.052, +0.150] | +0.3% [-0.6%, +1.3%] | +0.037 [-0.000, +0.066] | 0.31 [0.15, 0.48] | +0.054 [+0.007, +0.095] |
| A+S HGB | 0.913 | 0.678 [0.642, 0.709] | +0.047 [+0.012, +0.079] | 0.641 [0.602, 0.673] | +0.126 [+0.079, +0.171] | +1.2% [+0.2%, +2.4%] | +0.031 [-0.007, +0.067] | 0.43 [0.27, 0.59] | +0.102 [+0.055, +0.150] |
| **A+S+T HGB (traits cold on 1 Oct)** | 0.914 [0.909, 0.919] | **0.682 [0.646, 0.711]** | **+0.050 [+0.016, +0.081]** | **0.645 [0.608, 0.675]** | **+0.130 [+0.082, +0.177]** | +1.5% [+0.3%, +2.8%] | +0.032 [-0.003, +0.068] | 0.44 [0.29, 0.58] | +0.080 [+0.038, +0.124] |
| A+S+T logistic (traits cold on 1 Oct) | 0.917 | 0.722 [0.695, 0.747] | +0.090 [+0.068, +0.113] | 0.688 [0.658, 0.711] | +0.173 [+0.136, +0.211] | +2.7% [+1.8%, +3.9%] | +0.063 [+0.027, +0.100] | 0.89 [0.73, 1.05] | +0.103 [+0.065, +0.158] |
| A+S+T HGB, stored traits (contain Jul-Sep outcomes) | 0.915 | 0.687 | +0.056 [+0.020, +0.086] | 0.651 | +0.136 [+0.086, +0.182] | +1.7% | +0.044 [+0.010, +0.079] | 0.48 [0.31, 0.63] | +0.096 [+0.054, +0.146] |

Keeping the straddling episodes (113,818 rows) changes the full model's in-band gain to +0.053 [+0.024, +0.091] and its
within-bin gain to +0.124 [+0.086, +0.167]. The in-band and within-bin gains replicate in the other direction of time,
smaller for the HGB (+0.050 vs +0.086 in band; +0.130 vs +0.173 within bins) and as large for the logistic; the HGBs chose
168-247 iterations here against 490-574 forward. Here the in-band probabilities are better even as shipped, and the
mirror band leans towards the models (+0.03 to +0.06), i.e. in this direction the restriction-of-range symmetry of 4.3 is
not exact.

### 4.7 Test 7: decision relevance inside the band (`results/t7_decision.csv`)

| Budget (share of in-band decisions clipped) | Score | In-band y24 liquidations caught [CI] | minus first-passage [CI] | Lift |
|---|---|---|---|---|
| 10% | first-passage (-dist/sigma) | 21.0% [17.5, 25.3] | | 2.10 |
| 10% | A logistic / A HGB | 23.2% / 23.1% | +2.2 [-2.8, +7.4] / +2.2 [-2.6, +6.9] | 2.32 / 2.31 |
| 10% | A+S HGB | 27.7% [23.6, 31.6] | +6.7 [+0.7, +11.6] | 2.77 |
| 10% | **A+S+T HGB** | **27.9% [23.9, 32.6]** | **+7.0 [+1.6, +11.7]** | 2.79 |
| 10% | random | 10.0% [7.1, 12.5] | | 1.00 |
| 20% | first-passage | 38.7% [34.9, 43.8] | | 1.94 |
| 20% | A+S HGB | 47.1% [42.3, 52.3] | +8.4 [+1.8, +14.3] | 2.36 |
| 20% | **A+S+T HGB** | **47.8% [43.1, 52.9]** | **+9.0 [+2.8, +14.4]** | 2.39 |
| 20% | random | 21.1% [16.8, 24.2] | | 1.06 |
| *Mirror band (selected on A+S+T HGB)*, 10% | A+S+T HGB vs first-passage | 20.2% vs 19.0% | +1.2 [-4.2, +5.8] | |
| *Mirror band*, 20% | A+S+T HGB vs first-passage | 36.0% vs 40.3% | -4.2 [-11.0, +2.5] | |

Episode label `y_ep` in band: +6.2 [+3.6, +8.6] (10%) and +8.6 [+5.7, +10.9] (20%) points for the full model. In the
reversed split the full model catches +8.0 [+3.8, +12.4] points more at 10%. The in-band liquidations are 8.3% of the test
quarter's 24 h liquidation weight, so +7 points of them is about +0.6 points of all 24 h liquidations; this is a static
count, not a replay.

### 4.8 Sensitivity: calendar-block bootstrap (`results/t8_day_bootstrap.csv`)

Liquidations cluster on days of large moves, so traders' outcomes are dependent through the common price path, which the
trader bootstrap ignores. Same point estimates, intervals from resampling UTC days (92 blocks) or 7-day blocks (14):

| Quantity | Point | Trader bootstrap | UTC-day blocks | 7-day blocks |
|---|---|---|---|---|
| All rows: AUROC full - first-passage | +0.0068 | [+0.0042, +0.0096] | [+0.0026, +0.0104] | [+0.0025, +0.0108] |
| All rows: Brier skill full vs first-passage | +1.84% | [+0.81, +2.79] | [+0.50, +3.32] | [+1.04, +2.85] |
| In band: AUROC full - first-passage | +0.086 | [+0.053, +0.116] | [+0.049, +0.125] | [+0.047, +0.114] |
| In band, 10 bins: within-bin AUROC full - first-passage | +0.173 | [+0.140, +0.212] | [+0.131, +0.215] | [+0.138, +0.203] |
| In band: coefficient on logit(full) | 0.56 | [0.49, 0.63] | [0.45, 0.71] | [0.48, 0.65] |
| Mirror band: full - first-passage | -0.004 | [-0.035, +0.025] | [-0.062, +0.058] | [-0.062, +0.084] |
| In band: capture at 10%, full - first-passage | +7.0 pts | [+1.6, +11.7] | [+0.3, +13.2] | [+2.4, +10.5] |
| In band: capture at 20%, full - first-passage | +9.0 pts | [+2.8, +14.4] | [+2.8, +18.0] | [+5.2, +14.4] |
| In band: Brier skill, as shipped | -0.8% | [-2.5, +0.7] | [-4.6, +2.6] | [-2.9, +1.2] |

Intervals widen (most for the in-band capture at 10%, now close to zero at the lower end) but no conclusion changes.

### 4.9 Supplementary: is the in-band information about the price path or the trader? (`results/supp_touch.csv`)

Not requested by the brief; added because the ranking gain could come either from foreseeing the price path or from
foreseeing what the trader does, and the two are different claims. In band (19,712 rows with a complete window):

- The zero-drift first-passage formula is calibrated *for the price event it models*: the frozen leg's level is reached
  within 24 h for 11.4% of weighted decisions against a mean predicted 11.6%; the same distance in the favourable direction
  is reached 11.7% of the time. 89.8% of in-band y24 liquidations touched the frozen level; 37.4% of touches ended in a
  y24 liquidation (the rest were closed, reduced, topped up first, or the as-traded leg differed).
- Within the 10 in-band bins the full model ranks *adverse* touches at 0.651 [0.635, 0.669] and *favourable* touches at
  0.647 [0.631, 0.664] (formula residual 0.521 / 0.512): it foresees the size of the coming move better than the
  60-minute EWMA volatility, in both directions. Adverse minus favourable AUROC (a direction test) for the full model:
  +0.004 within bins (trader CI [-0.025, +0.029], day-block [-0.050, +0.060]), +0.005 within bin x side (day-block
  [-0.065, +0.100]), +0.085 within bin x side x UTC day (trader [+0.043, +0.134], day-block [-0.014, +0.183]).
  Across all 24 direction contrasts (6 models x 4 strata designs), 6 exclude zero under the day-block bootstrap and their
  signs depend on the model form: the logistic models rank *favourable* touches higher over all rows (-0.050 to -0.066),
  the A-only HGB ranks adverse touches higher in band (+0.078, day-block [+0.003, +0.163]). The side-signed inputs (the
  unrealised PnL inside `buffer` and `rem_S` for adds, holding-cost and fee rates that include funding) evidently relate to
  the next day's path in some way the two model forms use differently; this was not investigated further and is not a
  consistent direction signal of the full model.
- Among in-band decisions whose frozen level was touched, the full model ranks which ones the trader let be liquidated at
  0.596 [0.553, 0.638] within bins against 0.518 for the formula (+0.078 [+0.016, +0.127]; day-block [+0.005, +0.124]).

So the full model's in-band information is about how large the next day's move will be (volatility timing the EWMA
misses) and about how the trader will manage the leg; it shows no consistent information about the direction of the move,
while the simpler models show direction asymmetries whose sign depends on the model form. This says nothing about
whether direction is predictable with other information; it says the full model, with these features at this horizon,
does not measurably use it.

## 5. What survives and what does not

**Survives (the model has real information the first-passage score lacks, concentrated in state):**
1. Matched on the formula's score, the full model separates liquidated from non-liquidated in-band decisions with
   within-bin AUROC 0.699 [0.674, 0.722] against 0.526 for the formula's residual (+0.173 [+0.140, +0.212]; day-block
   [+0.131, +0.215]); on the same day 0.723; in the reversed split +0.130 [+0.082, +0.177]; under the synthetic null the
   same procedure gives -0.020 to +0.002.
2. The formula does not encompass the model: in-band coefficient 0.56 [0.49, 0.63] (null: every CI includes 0),
   out-of-fold log loss -5.7% [4.3%, 7.1%], OOF Brier +1.7% [+0.6%, +2.6%], unchanged against a spline in the formula.
   The model nearly encompasses the formula in band (+0.0010 [-0.0001, +0.0019]).
3. It is state information, used non-linearly: A+S over A within bins +0.044 [+0.020, +0.065]; trait +0.002 [-0.008,
   +0.012]; it vanishes when S+T are shuffled within formula-decile x day cells, in training (within-bin -0.002 / +0.011 /
   +0.015 over A, all CIs include 0) or at test time (A's level).
4. "Probabilities not more accurate" is a calibration effect: after cross-fitted recalibration of both scores the
   in-band Brier skill is +1.2% [+0.2%, +2.3%]; as shipped the HGB is over-dispersed in band (slope 0.63) and log loss
   already favoured it (+0.0081 [+0.0037, +0.0125]).
5. As an operational second stage inside the formula's band: +7.0 [+1.6, +11.7] and +9.0 [+2.8, +14.4] points of in-band
   liquidations caught at 10% and 20% of in-band decisions clipped (reversed split +8.0 at 10%).

**Does not survive:**
1. "Among the hard cases the model's AUROC is 0.75 against 0.66" as a measure of how much better the model is on hard
   cases. The +0.086 is a function of the band chosen (+0.028 to +0.213 across four bands), and choosing the same share of
   hard decisions with the model's score gives a tie (-0.004 [-0.035, +0.025]; in-band capture +1.2 / -4.2 points). In the
   reversed split the mirror leans to the model (+0.032 [-0.003, +0.068]), so the symmetry is not exact, but no single
   in-band AUROC gap is a fair comparison of two scores when one of them defined the band.
2. "Pooled numbers hide where the model helps ... among the hard cases" as a statement about the 1-30% region. The
   within-slice gain is present in every informative decile of the formula (deciles 3-10: +0.034 to +0.251); it is not
   specific to the middle. The pooled AUROC hides it because 96% of liquidated/non-liquidated pairs differ in formula score
   by more than one twentieth of the distribution, and the formula already orders those.
3. The trait's contribution in band: zero within bins (+0.002 [-0.008, +0.012]).

## 6. Caveats

- **Cross-fitting on the test quarter.** The encompassing gains and "recalibrated" Brier skills fit two or three
  parameters on half of the test traders and score the other half; they show information content, not a deployable
  forecast. A deployed gate would recalibrate on a recent window.
- **Dependence.** The pre-registered trader bootstrap ignores common price shocks; the day-block bootstrap (4.8) widens
  the intervals and the in-band capture gain at 10% then sits close to zero at its lower end. Bootstrap CIs on the
  encompassing coefficient refit the regression; OOF loss differences are bootstrapped with the cross-fitted predictions
  held fixed (refit variation of 2-3 parameters on ~10k rows is small but not included).
- **Pooled within-bin AUROC** weights strata by their liquidated x non-liquidated pairs, so upper bins (more positives)
  dominate; per-bin values are in `results/t1_per_bin.csv`. Within-trader strata hold 0.003% of pairs and are inconclusive.
- **Placebo design.** Shuffling within formula-decile x day keeps any S/T information that is constant within a cell
  (for example weekday); a residual +0.011 / +0.015 within-bin in two of three seeds (CIs include 0) is not explained.
- **Synthetic null** checks the evaluation and refitting machinery when the formula is the truth; it cannot detect an
  artefact that needs real-data structure (for example label-dependent selection, which no test here uses: every band and
  bin is a function of scores only).
- **Reversed split.** The training quarter (Q4) liquidates 1.5x more often; the HGBs chose a third of the forward
  iterations; weights were not recomputed for the embargoed evaluation subset; training-row traits are cold on 1 October
  (fewer rows with history than in the forward split).
- **Supplementary touch labels** ignore holding costs and use the frozen post-order leg; the 24 direction contrasts are
  exploratory and not corrected for multiplicity.
- Development period only (H2 2024); one quarter tested in each direction; labels are as traded (the trader's later
  orders applied as recorded).

## 7. What it decides

1. For the professor, the defensible isolation is **matching on the formula's score**: "among decisions the first-passage
   formula rates as equally risky, the model puts the one that was liquidated above the one that was not 70% of the time
   (formula 53%); the formula carries almost nothing the model lacks (56% vs 54% when matched on the model's score)",
   backed by the encompassing regression (coefficient 0.56 [0.49, 0.63], out-of-fold log loss -5.7% in band, -4.0%
   overall) and by the controls that could have killed it (synthetic null, two placebos, reversed split, day-block
   bootstrap). The "0.75 vs 0.66 among hard cases" figure should not be used: it is inflated by choosing the band with the
   formula, and the mirror band is the contradiction case.
2. The model's probabilities need recalibration on recent data before any threshold is set on them; recalibrated, they
   are also more accurate in band (+1.2% Brier skill).
3. A two-stage gate (formula for clear cases, model to order the middle) is supported by the in-band capture result, but
   the middle holds 8% of 24 h liquidation weight, so its total effect is small; only a replay can say what it is worth in
   collateral.
4. The information the full model adds in the middle is volatility timing and trader behaviour; it shows no consistent
   direction signal (supplementary, exploratory). That is the precise version of "the model beats the formula only where
   the world departs from a random walk": the zero-drift walk is right on average about how often the price reaches the
   level within a day (11.4% observed vs 11.6% predicted in band), but it uses a 60-minute volatility and assumes the
   trader holds the leg; the model does better on both. It does not show that direction is unpredictable, only that this
   model's gain does not come from predicting it.

## 8. Files and how to re-run

From this folder with `python3 -B` and `OMP_NUM_THREADS=2` (at most two at a time):
`sanity_headline.py` (40 s; `results/sanity.json`, `work/refit_forward.parquet`), `t1_within_bin.py` (20 s;
`results/t1_within_bin.csv`, `results/t1_per_bin.csv`), `t2_encompassing.py` (40 s), `t3_band.py` (10 s),
`t4_placebo.py` (3 min; `results/t4_placebo.csv`, `results/t4_placebo_fits.json`), `t5_null.py` (6 min),
`t6_reversed.py` (7 min; `results/t6_reversed.csv`, `results/t6_reversed_fits.json`), `t7_decision.py` (2 s),
`t8_day_bootstrap.py` (10 s), `supp_touch.py` (2 min; `results/supp_touch.csv`, `results/supp_touch_stats.json`), then
`make_tables.py` (`results/tables.md`, every table with CIs) and `make_paper.py` (`paper.json`). Shared code:
`iso_common.py` (fitting procedure, bootstrap, pooled within-stratum AUROC, Newton logistic, spline basis, evaluator);
`hazard_model.py` is a copy of the hazard experiment's feature module. Run times are on a shared, heavily loaded machine.
