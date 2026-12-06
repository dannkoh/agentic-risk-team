# Do the 128 shared market features add information to the liquidation model?

Run on the DANA cluster (cscc-cpu-p, Slurm only), 2026-10-23, in
`experiments/midterm_followups/market128/`. Copied back without parquet files.
No market data from 2025 onwards was read. Every number below is a test-quarter number unless it says otherwise.
Intervals are 95% percentile intervals from two bootstraps of 200 draws each: whole test traders ("t") and calendar
days ("d").

## Answer in brief

1. **As-traded label (y24), all test decisions: the market block adds nothing that a shuffled copy of itself does
   not add.** HGB A+M - A: AUROC +0.0069 (t +0.0043, +0.0099; d +0.0014, +0.0139), log loss -0.0052 (t -0.0081,
   -0.0025; d -0.0133, +0.0013), Brier skill +0.4 points (t -0.6, +1.6; d -1.5, +2.4). The same block with its rows
   permuted across decisions does more: placebo - A gives AUROC +0.0095 (t +0.0078, +0.0111; d +0.0072, +0.0121), log
   loss -0.0122 and Brier skill +3.6 points (t +3.0, +4.3; d +3.0, +4.3). So true minus placebo is AUROC -0.0026
   (t -0.0050, -0.0000; d -0.0092, +0.0054), log loss +0.0070 (t +0.0043, +0.0095; d -0.0002, +0.0143) and Brier
   skill -3.2 points (t -4.0, -2.2; d -5.5, -1.2). On top of the full A+S+T model, true minus placebo is AUROC +0.0041
   (t +0.0024, +0.0063; d -0.0013, +0.0104) and Brier skill -0.1 points (t -0.7, +0.7; d -1.9, +1.4). Over all
   decisions, the apparent gain from adding the block is matched or exceeded by noise of the same size. This is
   consistent with the extra columns changing where the trees stop, not with market information (see 5).
2. **In the band where the barrier probability is between 1% and 30%, HGB does gain real ranking information from
   the block.** This band has 19,741 test rows and a weighted y24 prevalence of 4.7%. True minus placebo is AUROC
   +0.0593 (t +0.0387, +0.0790; d +0.0292, +0.0986), log loss -0.0096 (t -0.0136, -0.0043; d -0.0166, -0.0042) and
   Brier skill +1.9 points (t +0.5, +3.3; d +0.3, +3.5). On top of A+S+T it is AUROC +0.0591 (t +0.0396, +0.0777;
   d +0.0277, +0.0893) and Brier skill +5.5 points (t +3.7, +7.4; d +2.4, +8.4). The gain survives a placebo permuted
   within period x asset, which keeps the asset identity that the price-level columns carry: AUROC +0.0570 (t +0.0355,
   +0.0760; d +0.0245, +0.0938). "Useless" is therefore too strong for the band.
3. **Fixed-position label (y_frozen24): the block helps everywhere under HGB.** On all rows, true minus placebo is
   AUROC +0.0104 (t +0.0089, +0.0116; d +0.0062, +0.0135), log loss -0.0122 (t -0.0151, -0.0088; d -0.0192, -0.0046)
   and Brier skill +4.9 points (t +3.8, +6.0; d +2.0, +7.5). In the band it is AUROC +0.0827 (t +0.0703, +0.0946;
   d +0.0571, +0.1033). This label depends only on the future price path given the position, so market state bears on
   it directly. The as-traded label is mostly about whether the trader closes first: in `frozen_label`, 80.8% of
   decisions that fire under the fixed-position label but not under y24 are legs the trader closed before the hit.
4. **Under the L2 logistic, the block is harmful in every comparison.** For y24 on all rows, A+M - A is AUROC -0.0527
   (t -0.0573, -0.0479; d -0.0715, -0.0360), log loss +0.0594 and Brier skill -18.4 points. For y_frozen24 it is log
   loss +0.3804 (t +0.3599, +0.4013; d +0.2993, +0.4929) and AUROC -0.1184. A main cause is that the market regime moves
   between quarters. For 24 of the 128 columns, more than 25% of test decisions fall outside the training rows' 0.5 to
   99.5 percentile range (the logistic's clip range); see `range_shift.csv`. The worst are 30-day funding std 46%,
   90-day log slope 45%, 90-day return 42%, 30-day funding sum and mean 41%, weekly RSI 41%, distance to the 200-day
   SMA 40%, 30-day ETH/BTC correlation 38% (below range) and the price level `close_1m` 35%. A linear model
   extrapolates these shifted columns; trees put them in their edge bins. Range shift is not the whole story, though.
   The volatility and activity families are barely shifted (2.4% of test decisions outside the range on average),
   yet logistic A+Mv - A on y24 is still log loss +0.0301 (t +0.0262, +0.0340; d +0.0168, +0.0466) and AUROC -0.0223.
   The date-identification effect in point 5 applies to the logistic as well: C was chosen on held-out traders who
   share days with the fit.
5. **Validation flatters the market block, because it acts as a date identifier.** The held-out training traders
   trade on the same days as the traders used for fitting. Market columns are identical for every decision in the
   same minute, so the model can learn which days had liquidations. On validation, HGB log loss falls from A 0.1662 to
   A+M 0.1505 for y24 (-0.0157, against -0.0052 on test). For y_frozen24 it falls from 0.1867 to 0.1155 (-0.0712,
   against -0.0302 on test). The A+M models then run to the 600-iteration cap: y24 599 iterations, y_frozen24 600.
   The placebo models stop early: y24 100 iterations, against 574 for A. The early stop is what helps the placebo on
   the test quarter, whose prevalence is 12.4% against 8.0% in training.

   A time split inside the training quarter confirms this. Fitting on episodes starting July to August and scoring
   September (days the fit never saw), y24 A+M - A is log loss -0.0175 and AUROC +0.0174 on the held-out traders'
   July and August rows. On September rows it is only -0.0049 and +0.0031, while placebo - A on September is +0.0001
   and -0.0000. For y_frozen24 the same comparison is -0.0732 and +0.0209 on the same days, against -0.0343 and
   +0.0141 in September. These are point estimates only (`timesplit.csv`).
6. **The volatility and activity families (Mv, 42 columns) are the weakest part of the block for y24.**
   - HGB A+Mv - A on all rows: AUROC -0.0007 (t -0.0032, +0.0019; d -0.0041, +0.0029), log loss +0.0146 (worse) and
     Brier skill -2.9 points.
   - In the band: AUROC +0.0430 (t +0.0256, +0.0592; d +0.0186, +0.0697), but log loss +0.0048 (t +0.0003, +0.0106;
     d -0.0037, +0.0128).
   - Permuting each family on the test rows of the HGB A+M model raises log loss by: BTC/ETH relationships +0.0110 for
     y24 (+0.0238 for y_frozen24), trend +0.0029 (+0.0056), momentum +0.0022 (+0.0036), volatility and range -0.0004
     (+0.0096), activity and flow -0.0028 (-0.0001), funding -0.0002 (+0.0047), distribution +0.0002 (+0.0033),
     price and candle shape +0.0008 (+0.0015).
   - The families the trees lean on most are also the most range-shifted between quarters (point 4). Their test-time
     contribution therefore partly rests on edge-bin extrapolation.
7. **Against the barrier baseline, over all decisions, no model beats the recalibrated barrier probability by more
   than a few Brier points.**
   - For y24, the one-input logistic on the first-passage probability (arith_cal) has AUROC 0.8785 (t 0.8730, 0.8839;
     d 0.8683, 0.8876).
   - HGB A: AUROC 0.8742, Brier skill -1.7 points (t -2.8, -0.6; d -2.7, -0.7).
   - Logistic A: Brier skill +1.8 points (t +1.0, +2.6; d +0.6, +2.8).
   - The best model, HGB A+S+T+M: AUROC 0.8916 (t 0.8875, 0.8965; d 0.8836, 0.8988), Brier skill +2.7 points
     (t +1.8, +3.9; d +1.2, +4.4). Its own placebo scores +2.7 points (t +1.8, +3.6; d +1.8, +3.9).
   - For y_frozen24, arith_cal has AUROC 0.9288. The logistic on A is +3.0 points (t +2.4, +3.7; d +0.9, +4.6) and the
     best model, HGB A+S+T+M, +3.7 points (t +2.2, +5.1; d +0.3, +6.8).
   - The learned models gain much more inside the band. For y24, arith_cal has AUROC 0.6618 there, against 0.8084 for
     HGB A+S+T+M (Brier skill +6.4 points, t +4.3, +8.4; d +3.4, +9.1).

## What these numbers support for a discussion section (interpretation, not new evidence)

- For the paper's headline objective (24 h liquidation of the leg as traded, over all risk-increasing decisions),
  most of the signal is the barrier arithmetic. A one-input recalibration of the first-passage probability is within
  about 2 to 3 Brier points of every model fitted here. Adding 128 standard market features to that objective adds
  nothing beyond a shuffled block of the same size.
- Where learned inputs do matter is the ambiguous middle of the barrier distribution (1% to 30%), and the
  fixed-position label. In both, market state carries real ranking information (AUROC +0.06 to +0.08 over a placebo
  in the band). The claim "the market features are useless" is true for the all-rows as-traded objective. It is false
  for the band and for the price-path label.
- The features are fragile across regimes. A quarter-to-quarter shift (the Q4 2024 rally) puts a fifth of the columns
  outside their training range for 25% to 46% of test decisions. A linear model collapses on them, and in-period
  validation hides the problem because the columns identify dates. Any claim that rests on these features needs a
  placebo control and an out-of-period check, not a held-out-trader check.

## What was run (exactly)

**Data.**
- Decision rows: `liquidation_hazard/work/rows.parquet`, 199,850 rows. Train is 113,818 rows (episodes starting
  2024-07-01 .. 09-30); test is 86,032 rows (10-01 .. 12-31, 9,176 traders, 92 episode-start days). The paper's
  weights `w` are used throughout.
- Market features: `shared_market_128/minute_aligned/{BTCUSDT,ETHUSDT}-features.parquet`, read with a pyarrow filter
  2024-05-01 <= timestamp_ms < 2025-01-01. The read frame is asserted to have no row at or after 2025-01-01: 352,800
  rows per asset, last row 2024-12-31 23:59.
- The block is 128 columns: 120 own-asset columns plus the 8 shared ETH/BTC relationship slots. The shared slots are
  identical in the two files (checked), so the cross-asset features are included once.
- Families, as named in `manifest.json`: Trend 24, Activity and flow 22, Volatility and range 20, Momentum 18, Price
  and candle shape 15, Distribution and regime 13, Settled funding 8, Shared BTC/ETH relationships 8.

**Leakage rule and checks** (`build_features.py`).
- A decision at source time t_src gets the row with timestamp_ms = floor(t_src to the minute). The manifest says
  timestamp_ms is the observation time and that a value is present only once its (exclusive) candle end is at or
  before it. So the last candle used opens at floor(t_src) - 1 min, the rule of the regime study.
- Checked against the raw Binance daily candle files for 2024-07-15, 09-02, 10-15 and 12-31, both assets:
  - `close_1m` at T equals the close of the candle opening at T - 1 min in 100% of minutes. It equals the close of
    the candle opening at T in only 0.2 to 0.6% of minutes (ties).
  - `log_return_1h` at a mid-hour observation equals the log return of the last two completed hours, with maximum
    absolute error 0.
- All 199,850 decisions found a feature row (120,792 distinct decision minutes).
- Missing values at decision rows: `cmf_20_1h` 0.55% (test 1.09%), `taker_buy_quote_imbalance_1h` and
  `mean_trade_quote_size_1h` 0.02%. HGB takes NaN natively; the logistic gets missing indicators (fit_prep).
- As in the regime study, this block is one minute staler than the A columns, which use the candle opening at
  floor(t_src).

**Labels.**
- y24 is taken from rows.parquet.
- y_frozen24 comes from `frozen_label/work/frozen_labels.parquet`, joined 1:1 on (decision_id, leg_id), with no
  missing values. 164 test rows whose 24 h window runs past 2024-12-31 23:59 are censored there and kept as labelled.
- Weighted prevalence, train and test: y24 0.0802 and 0.1235; y_frozen24 0.1907 and 0.2601.

**Models** (`fit.py`; fit_lr and fit_hgb are copied unchanged from `liquidation_hazard/fit_models.py` except that the
frame is an argument).
- HGB: learning rate 0.05, 15 leaves, min leaf 100, L2 1.0, native categoricals (hour, weekday, order kind), no
  internal early stopping, random_state 0. Iterations (at most 600, at least 10) are chosen by weighted log loss on
  the 20% held-out training traders (seed 5, 4,668 of 23,344), then the model is refit on all training rows.
- L2 logistic: inputs clipped at the training 0.5 / 99.5 percentiles, standardised, missing indicators, one-hot
  hour, weekday and order kind. C in {0.01, 0.1, 1, 10} is chosen on the same held-out traders, then the model is
  refit. There were no convergence warnings.
- Baseline arith_cal: the same logistic on logit p_arith alone, fitted on training rows for each label.
- Input sets (columns): A 14, A+M 142, A+Mv 56 (volatility and range plus activity and flow), A+S+T 39, A+S+T+M 167.
- Placebo: the 128-column block permuted across decisions within each period (train and test separately), seed 11.
  The same permuted block is used for A+M placebo and A+S+T+M placebo.
- Secondary placebo, not in the brief: permuted within period x asset, seed 12. Set A has no asset column, while the
  price-level columns reveal BTC against ETH; this placebo keeps that identity.
- Run as 3 sbatch jobs (HGB both labels with 8 CPUs, about 8 min; one logistic job per label with 4 CPUs, about
  5 min each).

**Scoring** (`score.py`).
- Weighted AUROC, log loss and Brier, computed as in fit_models.Scorer.
- Brier skill = 1 - Brier / Brier(arith_cal of the same label and subset). A paired difference of Brier skill is
  (Brier_B - Brier_A) / Brier(arith_cal), in points.
- Subsets: all test rows, and in-band rows (p_arith in [0.01, 0.30], 19,741 rows; weighted prevalence 0.0474 for
  y24 and 0.1196 for y_frozen24).
- Trader bootstrap: seed 0, the exact draws of fit_models, so y24 intervals for A, A+S+T and arith_cal match
  `liquidation_hazard/results/scores.csv`.
- Day bootstrap: calendar day of the episode start, seed 1, 92 days. This is the convention of
  `liquidation_policy/analyze.py`, `frozen_label` and `model_capacity`.
- Every model is scored on the same draws, and differences are taken inside each draw.

**Reproduction check.** The refits reproduce the paper's test predictions in
`liquidation_hazard/work/preds_test.parquet`. Maximum absolute differences: arith_cal 4.6e-15, HGB A 1.1e-16, logistic
A 7.5e-14, HGB A+S+T 1.1e-16, logistic A+S+T 4.5e-10.

**Added beyond the brief, labelled as such:**
- the period x asset placebo;
- family permutation importance on the HGB A+M test rows (5 permutations, seed 3);
- `timesplit.py`: fit on July and August, score September, inside the training quarter only, no test row used,
  point estimates;
- `range_shift.py`: share of test decisions outside the training clip range, per column;
- the reference row A+S+T - A.

**Not done.**
- No side-aware versions of the market columns. M has no side; the regime study's side-aware columns do. A+S+T+M
  gets side from S.
- No out-of-period choice of iterations or C. Selection uses held-out traders, as the paper does; point 5 shows why
  that flatters M.
- No significance correction across the many comparisons.

## Headline paired differences (first minus second)

Log loss: negative means the first model is better. Brier skill difference is in points of Brier(arith_cal). All
rows of every comparison, and the scores of every model, are in the appendix and in `paired.csv` / `scores.csv` /
`results.json`.

**HGB**

| Label | Rows | Comparison | dAUROC | dLog loss | dBrier skill (points of Brier(arith_cal)) |
|---|---|---|---|---|---|
| y24 | all | A+M - A | +0.0069 (t +0.0043, +0.0099; d +0.0014, +0.0139) | -0.0052 (t -0.0081, -0.0025; d -0.0133, +0.0013) | +0.4 (t -0.6, +1.6; d -1.5, +2.4) |
| y24 | all | A+M - A+M placebo | -0.0026 (t -0.0050, -0.0000; d -0.0092, +0.0054) | +0.0070 (t +0.0043, +0.0095; d -0.0002, +0.0143) | -3.2 (t -4.0, -2.2; d -5.5, -1.2) |
| y24 | all | A+S+T+M - A+S+T | +0.0061 (t +0.0041, +0.0083; d +0.0009, +0.0117) | -0.0063 (t -0.0087, -0.0045; d -0.0138, -0.0004) | +0.8 (t +0.2, +1.8; d -0.7, +2.5) |
| y24 | all | A+S+T+M - A+S+T+M placebo | +0.0041 (t +0.0024, +0.0063; d -0.0013, +0.0104) | -0.0021 (t -0.0043, -0.0005; d -0.0092, +0.0038) | -0.1 (t -0.7, +0.7; d -1.9, +1.4) |
| y24 | in_band | A+M - A | +0.0930 (t +0.0687, +0.1134; d +0.0609, +0.1366) | -0.0174 (t -0.0222, -0.0113; d -0.0295, -0.0100) | +4.8 (t +3.1, +6.3; d +3.1, +6.7) |
| y24 | in_band | A+M - A+M placebo | +0.0593 (t +0.0387, +0.0790; d +0.0292, +0.0986) | -0.0096 (t -0.0136, -0.0043; d -0.0166, -0.0042) | +1.9 (t +0.5, +3.3; d +0.3, +3.5) |
| y24 | in_band | A+S+T+M - A+S+T | +0.0606 (t +0.0399, +0.0770; d +0.0287, +0.0938) | -0.0181 (t -0.0224, -0.0135; d -0.0306, -0.0081) | +7.2 (t +5.3, +9.0; d +3.9, +10.0) |
| y24 | in_band | A+S+T+M - A+S+T+M placebo | +0.0591 (t +0.0396, +0.0777; d +0.0277, +0.0893) | -0.0144 (t -0.0190, -0.0099; d -0.0256, -0.0059) | +5.5 (t +3.7, +7.4; d +2.4, +8.4) |
| y_frozen24 | all | A+M - A | +0.0171 (t +0.0152, +0.0185; d +0.0120, +0.0212) | -0.0302 (t -0.0336, -0.0263; d -0.0405, -0.0186) | +10.1 (t +8.7, +11.4; d +6.4, +13.7) |
| y_frozen24 | all | A+M - A+M placebo | +0.0104 (t +0.0089, +0.0116; d +0.0062, +0.0135) | -0.0122 (t -0.0151, -0.0088; d -0.0192, -0.0046) | +4.9 (t +3.8, +6.0; d +2.0, +7.5) |
| y_frozen24 | all | A+S+T+M - A+S+T | +0.0107 (t +0.0095, +0.0119; d +0.0075, +0.0138) | -0.0248 (t -0.0277, -0.0215; d -0.0345, -0.0142) | +7.3 (t +6.1, +8.3; d +4.1, +9.3) |
| y_frozen24 | all | A+S+T+M - A+S+T+M placebo | +0.0082 (t +0.0070, +0.0091; d +0.0051, +0.0105) | -0.0132 (t -0.0161, -0.0102; d -0.0197, -0.0052) | +4.4 (t +3.5, +5.4; d +1.7, +6.3) |
| y_frozen24 | in_band | A+M - A | +0.0918 (t +0.0798, +0.1043; d +0.0639, +0.1121) | -0.0381 (t -0.0458, -0.0304; d -0.0502, -0.0233) | +9.8 (t +7.6, +12.0; d +5.8, +13.7) |
| y_frozen24 | in_band | A+M - A+M placebo | +0.0827 (t +0.0703, +0.0946; d +0.0571, +0.1033) | -0.0233 (t -0.0297, -0.0166; d -0.0358, -0.0098) | +6.1 (t +4.3, +8.3; d +2.5, +9.3) |
| y_frozen24 | in_band | A+S+T+M - A+S+T | +0.0634 (t +0.0532, +0.0765; d +0.0371, +0.0838) | -0.0328 (t -0.0418, -0.0242; d -0.0519, -0.0128) | +5.8 (t +3.7, +8.0; d +2.5, +8.6) |
| y_frozen24 | in_band | A+S+T+M - A+S+T+M placebo | +0.0617 (t +0.0498, +0.0737; d +0.0376, +0.0779) | -0.0183 (t -0.0265, -0.0105; d -0.0310, -0.0038) | +3.7 (t +1.6, +5.8; d +0.1, +6.0) |

**L2 logistic**

| Label | Rows | Comparison | dAUROC | dLog loss | dBrier skill (points of Brier(arith_cal)) |
|---|---|---|---|---|---|
| y24 | all | A+M - A | -0.0527 (t -0.0573, -0.0479; d -0.0715, -0.0360) | +0.0594 (t +0.0535, +0.0651; d +0.0392, +0.0891) | -18.4 (t -20.1, -16.6; d -22.7, -14.4) |
| y24 | all | A+M - A+M placebo | -0.0438 (t -0.0485, -0.0388; d -0.0633, -0.0273) | +0.0527 (t +0.0469, +0.0581; d +0.0334, +0.0802) | -15.7 (t -17.4, -13.9; d -19.9, -11.6) |
| y24 | all | A+S+T+M - A+S+T | -0.0482 (t -0.0525, -0.0435; d -0.0708, -0.0314) | +0.0592 (t +0.0533, +0.0646; d +0.0380, +0.0908) | -17.1 (t -18.7, -15.2; d -21.8, -12.4) |
| y24 | all | A+S+T+M - A+S+T+M placebo | -0.0410 (t -0.0458, -0.0364; d -0.0636, -0.0240) | +0.0526 (t +0.0466, +0.0579; d +0.0326, +0.0825) | -14.6 (t -16.4, -12.6; d -19.2, -10.1) |
| y24 | in_band | A+M - A | -0.0797 (t -0.1133, -0.0474; d -0.1359, -0.0154) | +0.0286 (t +0.0209, +0.0365; d +0.0104, +0.0470) | -14.5 (t -19.2, -10.4; d -26.0, -4.8) |
| y24 | in_band | A+M - A+M placebo | -0.0385 (t -0.0813, -0.0027; d -0.0931, +0.0210) | +0.0257 (t +0.0182, +0.0343; d +0.0078, +0.0446) | -13.3 (t -18.2, -9.6; d -24.7, -3.8) |
| y24 | in_band | A+S+T+M - A+S+T | -0.1001 (t -0.1324, -0.0651; d -0.1547, -0.0388) | +0.0338 (t +0.0266, +0.0418; d +0.0162, +0.0540) | -15.4 (t -20.7, -10.9; d -26.6, -4.5) |
| y24 | in_band | A+S+T+M - A+S+T+M placebo | -0.0720 (t -0.1092, -0.0369; d -0.1254, -0.0128) | +0.0309 (t +0.0237, +0.0392; d +0.0135, +0.0489) | -14.4 (t -19.9, -10.0; d -25.8, -3.4) |
| y_frozen24 | all | A+M - A | -0.1184 (t -0.1246, -0.1120; d -0.1380, -0.0979) | +0.3804 (t +0.3599, +0.4013; d +0.2993, +0.4929) | -71.3 (t -75.4, -66.4; d -86.7, -57.6) |
| y_frozen24 | all | A+M - A+M placebo | -0.1157 (t -0.1217, -0.1093; d -0.1354, -0.0947) | +0.3777 (t +0.3580, +0.3982; d +0.2985, +0.4886) | -69.9 (t -73.8, -64.9; d -85.0, -56.8) |
| y_frozen24 | all | A+S+T+M - A+S+T | -0.1370 (t -0.1436, -0.1294; d -0.1635, -0.1150) | +0.4976 (t +0.4713, +0.5247; d +0.3759, +0.6403) | -83.4 (t -87.8, -78.7; d -99.8, -68.1) |
| y_frozen24 | all | A+S+T+M - A+S+T+M placebo | -0.1351 (t -0.1417, -0.1277; d -0.1613, -0.1131) | +0.4914 (t +0.4655, +0.5182; d +0.3736, +0.6334) | -80.8 (t -85.5, -76.1; d -96.3, -66.2) |
| y_frozen24 | in_band | A+M - A | -0.0928 (t -0.1135, -0.0712; d -0.1305, -0.0566) | +0.2066 (t +0.1804, +0.2333; d +0.1426, +0.2589) | -33.6 (t -37.8, -29.0; d -47.4, -22.3) |
| y_frozen24 | in_band | A+M - A+M placebo | -0.0769 (t -0.0958, -0.0542; d -0.1173, -0.0414) | +0.2097 (t +0.1834, +0.2356; d +0.1483, +0.2616) | -34.2 (t -38.5, -29.5; d -48.2, -22.7) |
| y_frozen24 | in_band | A+S+T+M - A+S+T | -0.1510 (t -0.1684, -0.1293; d -0.1909, -0.1040) | +0.3343 (t +0.2982, +0.3695; d +0.2338, +0.4145) | -46.0 (t -50.6, -41.1; d -67.4, -27.8) |
| y_frozen24 | in_band | A+S+T+M - A+S+T+M placebo | -0.1416 (t -0.1592, -0.1193; d -0.1850, -0.0903) | +0.3332 (t +0.2966, +0.3663; d +0.2362, +0.4153) | -46.0 (t -50.5, -40.9; d -68.2, -27.5) |

## Time split inside the training quarter (`timesplit.py`, point estimates, weighted by w)

HGB fitted on episodes starting 2024-07-01 .. 08-31 (iterations on the held-out traders' rows of those months); scored on those held-out rows (same days as the fit) and on every September row (unseen days).

| Label | Inputs | Iterations | Held-out traders, same days: log loss | AUROC | September (unseen days): log loss | AUROC | September prevalence | September mean prediction |
|---|---|---|---|---|---|---|---|---|
| y24 | A | 245 | 0.1762 | 0.9235 | 0.1530 | 0.9225 | 0.0663 | 0.0787 |
| y24 | A+M | 312 | 0.1587 | 0.9409 | 0.1481 | 0.9256 | 0.0663 | 0.0704 |
| y24 | A+M placebo | 298 | 0.1804 | 0.9194 | 0.1531 | 0.9225 | 0.0663 | 0.0777 |
| y24 | A+Mv | 427 | 0.1583 | 0.9413 | 0.1487 | 0.9250 | 0.0663 | 0.0697 |
| y_frozen24 | A | 600 | 0.1797 | 0.9690 | 0.2155 | 0.9498 | 0.1685 | 0.1930 |
| y_frozen24 | A+M | 600 | 0.1066 | 0.9899 | 0.1813 | 0.9638 | 0.1685 | 0.1754 |
| y_frozen24 | A+M placebo | 575 | 0.1909 | 0.9650 | 0.2120 | 0.9510 | 0.1685 | 0.1921 |
| y_frozen24 | A+Mv | 599 | 0.1118 | 0.9888 | 0.1899 | 0.9605 | 0.1685 | 0.1780 |

Rows: fit 62877, held-out 16941, September 34000.

## Range shift between quarters (`range_shift.py`): share of test decisions outside the training 0.5-99.5 percentile range

| Column | Family | Outside | Above | Below |
|---|---|---|---|---|
| settled_funding_std_30d | Settled funding | 45.7% | 41.1% | 4.7% |
| log_slope_90d | Trend | 44.7% | 44.7% | 0.0% |
| log_return_90d | Price and candle shape | 41.9% | 41.9% | 0.0% |
| settled_funding_sum_30d | Settled funding | 41.0% | 41.0% | 0.0% |
| settled_funding_mean_30d | Settled funding | 41.0% | 41.0% | 0.0% |
| rsi_14_1w | Momentum | 40.5% | 40.5% | 0.0% |
| distance_sma_200d | Trend | 40.2% | 40.2% | 0.0% |
| sma_separation_20d_50d | Trend | 38.9% | 38.9% | 0.0% |
| eth_btc_correlation_30d | Shared BTC/ETH relationships | 38.4% | 0.0% | 38.4% |
| eth_on_btc_beta_30d | Shared BTC/ETH relationships | 37.7% | 0.0% | 37.7% |
| close_1m | Price and candle shape | 34.6% | 34.6% | 0.0% |
| distance_ema_26w | Trend | 34.0% | 34.0% | 0.0% |
| macd_signal_1d | Momentum | 33.6% | 33.6% | 0.0% |
| log_return_30d | Price and candle shape | 31.5% | 31.5% | 0.0% |
| settled_funding_sum_7d | Settled funding | 30.4% | 30.4% | 0.0% |
| log_slope_30d | Trend | 30.4% | 30.4% | 0.0% |
| macd_line_1d | Momentum | 30.2% | 30.2% | 0.0% |
| eth_btc_correlation_7d | Shared BTC/ETH relationships | 29.6% | 0.8% | 28.8% |
| directional_balance_14_1d | Momentum | 28.1% | 28.1% | 0.0% |
| distance_sma_50d | Trend | 27.6% | 27.6% | 0.0% |
| ema_20d_change_5d | Trend | 27.0% | 27.0% | 0.0% |
| distance_ema_50d | Trend | 26.6% | 26.6% | 0.0% |
| settled_funding_sum_24h | Settled funding | 25.8% | 25.8% | 0.0% |
| adx_14_1d | Momentum | 25.7% | 22.8% | 2.9% |

| Family | Columns | Mean share outside | Max | Columns > 25% |
|---|---|---|---|---|
| Settled funding | 8 | 27.8% | 45.7% | 5 |
| Trend | 24 | 18.8% | 44.7% | 8 |
| Price and candle shape | 15 | 9.2% | 41.9% | 3 |
| Momentum | 18 | 13.0% | 40.5% | 5 |
| Shared BTC/ETH relationships | 8 | 21.4% | 38.4% | 3 |
| Volatility and range | 20 | 2.4% | 19.7% | 0 |
| Activity and flow | 22 | 2.4% | 9.2% | 0 |
| Distribution and regime | 13 | 1.2% | 3.3% | 0 |

## Appendix: every score, paired difference, fit choice and importance (from `tables.md`)

Intervals are written (trader lo, hi; day lo, hi). Brier skill is a fraction, not points.

### Test scores

Brier skill is against arith_cal of the same target and subset. Intervals: 95% percentile, 200 trader draws and 200 calendar-day draws.

| Target | Subset | Model | Inputs | Rows | Prevalence | Mean pred. | AUROC | Log loss | Brier skill vs arith_cal |
|---|---|---|---|---|---|---|---|---|---|
| y24 | all | logistic | arith_cal | 86,032 | 0.1235 | 0.1139 | 0.8785 (trader 0.8730, 0.8839; day 0.8683, 0.8876) | 0.2612 (trader 0.2525, 0.2698; day 0.2427, 0.2837) | +0.0000 (trader +0.0000, +0.0000; day +0.0000, +0.0000) |
| y24 | all | hgb | A | 86,032 | 0.1235 | 0.1109 | 0.8742 (trader 0.8693, 0.8797; day 0.8652, 0.8825) | 0.2663 (trader 0.2570, 0.2753; day 0.2450, 0.2920) | -0.0174 (trader -0.0281, -0.0058; day -0.0269, -0.0073) |
| y24 | all | hgb | A+M | 86,032 | 0.1235 | 0.1042 | 0.8810 (trader 0.8760, 0.8864; day 0.8728, 0.8893) | 0.2612 (trader 0.2516, 0.2701; day 0.2408, 0.2815) | -0.0135 (trader -0.0228, -0.0007; day -0.0327, +0.0069) |
| y24 | all | hgb | A+M placebo | 86,032 | 0.1235 | 0.1185 | 0.8836 (trader 0.8792, 0.8885; day 0.8730, 0.8927) | 0.2541 (trader 0.2458, 0.2620; day 0.2356, 0.2779) | +0.0189 (trader +0.0118, +0.0253; day +0.0112, +0.0265) |
| y24 | all | hgb | A+M placebo (period x asset) | 86,032 | 0.1235 | 0.1123 | 0.8821 (trader 0.8772, 0.8872; day 0.8720, 0.8911) | 0.2563 (trader 0.2475, 0.2649; day 0.2371, 0.2810) | +0.0104 (trader +0.0036, +0.0180; day +0.0018, +0.0191) |
| y24 | all | hgb | A+Mv | 86,032 | 0.1235 | 0.0944 | 0.8734 (trader 0.8685, 0.8789; day 0.8630, 0.8831) | 0.2809 (trader 0.2707, 0.2914; day 0.2530, 0.3138) | -0.0468 (trader -0.0583, -0.0335; day -0.0667, -0.0252) |
| y24 | all | hgb | A+S+T | 86,032 | 0.1235 | 0.1103 | 0.8855 (trader 0.8806, 0.8904; day 0.8763, 0.8937) | 0.2570 (trader 0.2476, 0.2656; day 0.2375, 0.2820) | +0.0184 (trader +0.0081, +0.0279; day +0.0077, +0.0312) |
| y24 | all | hgb | A+S+T+M | 86,032 | 0.1235 | 0.1053 | 0.8916 (trader 0.8875, 0.8965; day 0.8836, 0.8988) | 0.2508 (trader 0.2417, 0.2587; day 0.2331, 0.2697) | +0.0268 (trader +0.0180, +0.0391; day +0.0115, +0.0438) |
| y24 | all | hgb | A+S+T+M placebo | 86,032 | 0.1235 | 0.1114 | 0.8874 (trader 0.8829, 0.8922; day 0.8781, 0.8961) | 0.2529 (trader 0.2446, 0.2612; day 0.2338, 0.2774) | +0.0273 (trader +0.0177, +0.0363; day +0.0180, +0.0385) |
| y24 | all | logistic | A | 86,032 | 0.1235 | 0.1309 | 0.8818 (trader 0.8771, 0.8865; day 0.8711, 0.8910) | 0.2562 (trader 0.2482, 0.2638; day 0.2400, 0.2772) | +0.0177 (trader +0.0101, +0.0257; day +0.0063, +0.0275) |
| y24 | all | logistic | A+M | 86,032 | 0.1235 | 0.1236 | 0.8291 (trader 0.8228, 0.8368; day 0.7996, 0.8518) | 0.3156 (trader 0.3034, 0.3263; day 0.2832, 0.3617) | -0.1663 (trader -0.1863, -0.1468; day -0.2109, -0.1206) |
| y24 | all | logistic | A+M placebo | 86,032 | 0.1235 | 0.1235 | 0.8729 (trader 0.8680, 0.8777; day 0.8623, 0.8829) | 0.2629 (trader 0.2546, 0.2714; day 0.2450, 0.2868) | -0.0089 (trader -0.0169, -0.0008; day -0.0193, +0.0021) |
| y24 | all | logistic | A+M placebo (period x asset) | 86,032 | 0.1235 | 0.1368 | 0.8800 (trader 0.8754, 0.8847; day 0.8697, 0.8889) | 0.2584 (trader 0.2505, 0.2661; day 0.2423, 0.2779) | +0.0086 (trader -0.0004, +0.0168; day -0.0047, +0.0214) |
| y24 | all | logistic | A+Mv | 86,032 | 0.1235 | 0.0875 | 0.8595 (trader 0.8543, 0.8654; day 0.8465, 0.8725) | 0.2863 (trader 0.2754, 0.2958; day 0.2585, 0.3206) | -0.0869 (trader -0.0977, -0.0750; day -0.1189, -0.0564) |
| y24 | all | logistic | A+S+T | 86,032 | 0.1235 | 0.1292 | 0.8850 (trader 0.8802, 0.8902; day 0.8760, 0.8934) | 0.2537 (trader 0.2452, 0.2620; day 0.2377, 0.2734) | +0.0258 (trader +0.0141, +0.0363; day +0.0119, +0.0399) |
| y24 | all | logistic | A+S+T+M | 86,032 | 0.1235 | 0.1223 | 0.8368 (trader 0.8295, 0.8439; day 0.8071, 0.8595) | 0.3129 (trader 0.2999, 0.3234; day 0.2805, 0.3613) | -0.1451 (trader -0.1667, -0.1235; day -0.1867, -0.0948) |
| y24 | all | logistic | A+S+T+M placebo | 86,032 | 0.1235 | 0.1216 | 0.8778 (trader 0.8727, 0.8829; day 0.8683, 0.8866) | 0.2604 (trader 0.2516, 0.2691; day 0.2431, 0.2822) | +0.0013 (trader -0.0126, +0.0121; day -0.0112, +0.0145) |
| y24 | in_band | logistic | arith_cal | 19,741 | 0.0474 | 0.0676 | 0.6618 (trader 0.6360, 0.6871; day 0.6306, 0.6961) | 0.1875 (trader 0.1762, 0.1994; day 0.1649, 0.2147) | +0.0000 (trader +0.0000, +0.0000; day +0.0000, +0.0000) |
| y24 | in_band | hgb | A | 19,741 | 0.0474 | 0.0455 | 0.7063 (trader 0.6866, 0.7282; day 0.6699, 0.7335) | 0.1831 (trader 0.1693, 0.1971; day 0.1543, 0.2162) | -0.0026 (trader -0.0158, +0.0102; day -0.0211, +0.0146) |
| y24 | in_band | hgb | A+M | 19,741 | 0.0474 | 0.0412 | 0.7993 (trader 0.7774, 0.8159; day 0.7751, 0.8227) | 0.1656 (trader 0.1522, 0.1801; day 0.1414, 0.1917) | +0.0450 (trader +0.0290, +0.0592; day +0.0291, +0.0646) |
| y24 | in_band | hgb | A+M placebo | 19,741 | 0.0474 | 0.0548 | 0.7399 (trader 0.7209, 0.7596; day 0.7067, 0.7713) | 0.1752 (trader 0.1634, 0.1870; day 0.1490, 0.2034) | +0.0263 (trader +0.0186, +0.0348; day +0.0128, +0.0411) |
| y24 | in_band | hgb | A+M placebo (period x asset) | 19,741 | 0.0474 | 0.0471 | 0.7423 (trader 0.7230, 0.7618; day 0.7099, 0.7745) | 0.1739 (trader 0.1618, 0.1860; day 0.1460, 0.2037) | +0.0285 (trader +0.0202, +0.0393; day +0.0108, +0.0479) |
| y24 | in_band | hgb | A+Mv | 19,741 | 0.0474 | 0.0320 | 0.7493 (trader 0.7299, 0.7686; day 0.7187, 0.7819) | 0.1878 (trader 0.1708, 0.2042; day 0.1511, 0.2265) | +0.0070 (trader -0.0098, +0.0218; day -0.0128, +0.0316) |
| y24 | in_band | hgb | A+S+T | 19,741 | 0.0474 | 0.0424 | 0.7478 (trader 0.7268, 0.7679; day 0.7257, 0.7703) | 0.1794 (trader 0.1653, 0.1943; day 0.1526, 0.2095) | -0.0078 (trader -0.0253, +0.0072; day -0.0321, +0.0163) |
| y24 | in_band | hgb | A+S+T+M | 19,741 | 0.0474 | 0.0474 | 0.8084 (trader 0.7862, 0.8274; day 0.7809, 0.8367) | 0.1613 (trader 0.1486, 0.1738; day 0.1397, 0.1815) | +0.0641 (trader +0.0428, +0.0843; day +0.0343, +0.0906) |
| y24 | in_band | hgb | A+S+T+M placebo | 19,741 | 0.0474 | 0.0439 | 0.7493 (trader 0.7292, 0.7695; day 0.7280, 0.7728) | 0.1756 (trader 0.1621, 0.1904; day 0.1495, 0.2056) | +0.0090 (trader -0.0047, +0.0230; day -0.0080, +0.0277) |
| y24 | in_band | logistic | A | 19,741 | 0.0474 | 0.0705 | 0.7005 (trader 0.6764, 0.7231; day 0.6760, 0.7261) | 0.1845 (trader 0.1741, 0.1964; day 0.1626, 0.2094) | +0.0043 (trader -0.0057, +0.0142; day -0.0070, +0.0134) |
| y24 | in_band | logistic | A+M | 19,741 | 0.0474 | 0.0774 | 0.6207 (trader 0.5861, 0.6529; day 0.5552, 0.6866) | 0.2131 (trader 0.1962, 0.2294; day 0.1829, 0.2473) | -0.1411 (trader -0.1934, -0.0978; day -0.2590, -0.0375) |
| y24 | in_band | logistic | A+M placebo | 19,741 | 0.0474 | 0.0671 | 0.6593 (trader 0.6340, 0.6861; day 0.6318, 0.6855) | 0.1874 (trader 0.1759, 0.1991; day 0.1638, 0.2139) | -0.0077 (trader -0.0196, +0.0038; day -0.0218, +0.0042) |
| y24 | in_band | logistic | A+M placebo (period x asset) | 19,741 | 0.0474 | 0.0754 | 0.6879 (trader 0.6627, 0.7134; day 0.6646, 0.7143) | 0.1873 (trader 0.1767, 0.1989; day 0.1663, 0.2125) | -0.0072 (trader -0.0189, +0.0053; day -0.0244, +0.0062) |
| y24 | in_band | logistic | A+Mv | 19,741 | 0.0474 | 0.0450 | 0.6936 (trader 0.6677, 0.7197; day 0.6552, 0.7348) | 0.1819 (trader 0.1685, 0.1958; day 0.1548, 0.2135) | +0.0077 (trader -0.0029, +0.0205; day -0.0088, +0.0275) |
| y24 | in_band | logistic | A+S+T | 19,741 | 0.0474 | 0.0656 | 0.7126 (trader 0.6891, 0.7332; day 0.6903, 0.7377) | 0.1818 (trader 0.1707, 0.1948; day 0.1596, 0.2061) | -0.0006 (trader -0.0121, +0.0132; day -0.0198, +0.0164) |
| y24 | in_band | logistic | A+S+T+M | 19,741 | 0.0474 | 0.0743 | 0.6125 (trader 0.5837, 0.6452; day 0.5543, 0.6810) | 0.2155 (trader 0.1987, 0.2320; day 0.1843, 0.2489) | -0.1543 (trader -0.2022, -0.1044; day -0.2720, -0.0350) |
| y24 | in_band | logistic | A+S+T+M placebo | 19,741 | 0.0474 | 0.0618 | 0.6845 (trader 0.6588, 0.7067; day 0.6592, 0.7106) | 0.1846 (trader 0.1731, 0.1974; day 0.1607, 0.2115) | -0.0101 (trader -0.0262, +0.0064; day -0.0293, +0.0080) |
| y_frozen24 | all | logistic | arith_cal | 86,032 | 0.2601 | 0.2735 | 0.9288 (trader 0.9254, 0.9319; day 0.9220, 0.9351) | 0.3031 (trader 0.2963, 0.3102; day 0.2880, 0.3199) | +0.0000 (trader +0.0000, +0.0000; day +0.0000, +0.0000) |
| y_frozen24 | all | hgb | A | 86,032 | 0.2601 | 0.2431 | 0.9170 (trader 0.9134, 0.9205; day 0.9099, 0.9242) | 0.3233 (trader 0.3141, 0.3314; day 0.2997, 0.3505) | -0.0786 (trader -0.0910, -0.0645; day -0.1129, -0.0373) |
| y_frozen24 | all | hgb | A+M | 86,032 | 0.2601 | 0.2488 | 0.9340 (trader 0.9309, 0.9371; day 0.9278, 0.9403) | 0.2931 (trader 0.2844, 0.3013; day 0.2722, 0.3186) | +0.0226 (trader +0.0089, +0.0360; day -0.0132, +0.0589) |
| y_frozen24 | all | hgb | A+M placebo | 86,032 | 0.2601 | 0.2411 | 0.9236 (trader 0.9201, 0.9273; day 0.9166, 0.9305) | 0.3053 (trader 0.2971, 0.3127; day 0.2852, 0.3285) | -0.0267 (trader -0.0375, -0.0144; day -0.0580, +0.0087) |
| y_frozen24 | all | hgb | A+M placebo (period x asset) | 86,032 | 0.2601 | 0.2389 | 0.9251 (trader 0.9218, 0.9286; day 0.9181, 0.9321) | 0.3055 (trader 0.2968, 0.3137; day 0.2830, 0.3320) | -0.0186 (trader -0.0287, -0.0056; day -0.0524, +0.0177) |
| y_frozen24 | all | hgb | A+Mv | 86,032 | 0.2601 | 0.2279 | 0.9270 (trader 0.9235, 0.9304; day 0.9170, 0.9349) | 0.3320 (trader 0.3209, 0.3427; day 0.2959, 0.3777) | -0.0443 (trader -0.0587, -0.0267; day -0.1060, +0.0110) |
| y_frozen24 | all | hgb | A+S+T | 86,032 | 0.2601 | 0.2363 | 0.9249 (trader 0.9214, 0.9283; day 0.9164, 0.9329) | 0.3156 (trader 0.3066, 0.3248; day 0.2891, 0.3459) | -0.0355 (trader -0.0494, -0.0213; day -0.0822, +0.0097) |
| y_frozen24 | all | hgb | A+S+T+M | 86,032 | 0.2601 | 0.2487 | 0.9356 (trader 0.9325, 0.9385; day 0.9289, 0.9420) | 0.2908 (trader 0.2826, 0.2995; day 0.2687, 0.3150) | +0.0370 (trader +0.0221, +0.0512; day +0.0032, +0.0678) |
| y_frozen24 | all | hgb | A+S+T+M placebo | 86,032 | 0.2601 | 0.2353 | 0.9274 (trader 0.9241, 0.9307; day 0.9197, 0.9347) | 0.3040 (trader 0.2959, 0.3118; day 0.2812, 0.3294) | -0.0074 (trader -0.0199, +0.0046; day -0.0435, +0.0296) |
| y_frozen24 | all | logistic | A | 86,032 | 0.2601 | 0.2815 | 0.9309 (trader 0.9276, 0.9338; day 0.9240, 0.9377) | 0.2923 (trader 0.2859, 0.2996; day 0.2771, 0.3090) | +0.0303 (trader +0.0239, +0.0369; day +0.0090, +0.0457) |
| y_frozen24 | all | logistic | A+M | 86,032 | 0.2601 | 0.2005 | 0.8125 (trader 0.8061, 0.8193; day 0.7895, 0.8352) | 0.6726 (trader 0.6504, 0.6978; day 0.5774, 0.7975) | -0.6829 (trader -0.7230, -0.6377; day -0.8477, -0.5397) |
| y_frozen24 | all | logistic | A+M placebo | 86,032 | 0.2601 | 0.2597 | 0.9282 (trader 0.9245, 0.9311; day 0.9210, 0.9352) | 0.2949 (trader 0.2881, 0.3028; day 0.2774, 0.3147) | +0.0163 (trader +0.0074, +0.0239; day -0.0091, +0.0390) |
| y_frozen24 | all | logistic | A+M placebo (period x asset) | 86,032 | 0.2601 | 0.2843 | 0.9281 (trader 0.9246, 0.9312; day 0.9210, 0.9347) | 0.2981 (trader 0.2912, 0.3059; day 0.2825, 0.3149) | +0.0092 (trader +0.0008, +0.0163; day -0.0086, +0.0246) |
| y_frozen24 | all | logistic | A+Mv | 86,032 | 0.2601 | 0.1787 | 0.8921 (trader 0.8881, 0.8963; day 0.8810, 0.9052) | 0.4187 (trader 0.4055, 0.4302; day 0.3647, 0.4827) | -0.3456 (trader -0.3757, -0.3172; day -0.4771, -0.2222) |
| y_frozen24 | all | logistic | A+S+T | 86,032 | 0.2601 | 0.2596 | 0.9313 (trader 0.9277, 0.9342; day 0.9252, 0.9378) | 0.2887 (trader 0.2821, 0.2961; day 0.2725, 0.3075) | +0.0378 (trader +0.0282, +0.0464; day +0.0198, +0.0577) |
| y_frozen24 | all | logistic | A+S+T+M | 86,032 | 0.2601 | 0.1859 | 0.7943 (trader 0.7866, 0.8017; day 0.7685, 0.8214) | 0.7863 (trader 0.7591, 0.8183; day 0.6486, 0.9391) | -0.7961 (trader -0.8432, -0.7503; day -0.9711, -0.6314) |
| y_frozen24 | all | logistic | A+S+T+M placebo | 86,032 | 0.2601 | 0.2389 | 0.9295 (trader 0.9256, 0.9325; day 0.9232, 0.9361) | 0.2949 (trader 0.2874, 0.3029; day 0.2764, 0.3155) | +0.0119 (trader +0.0013, +0.0225; day -0.0142, +0.0383) |
| y_frozen24 | in_band | logistic | arith_cal | 19,741 | 0.1196 | 0.1935 | 0.6616 (trader 0.6420, 0.6783; day 0.6425, 0.6827) | 0.3706 (trader 0.3589, 0.3817; day 0.3436, 0.4032) | +0.0000 (trader +0.0000, +0.0000; day +0.0000, +0.0000) |
| y_frozen24 | in_band | hgb | A | 19,741 | 0.1196 | 0.1315 | 0.6990 (trader 0.6848, 0.7129; day 0.6667, 0.7283) | 0.3613 (trader 0.3443, 0.3780; day 0.3169, 0.4169) | +0.0120 (trader -0.0055, +0.0355; day -0.0305, +0.0575) |
| y_frozen24 | in_band | hgb | A+M | 19,741 | 0.1196 | 0.1022 | 0.7908 (trader 0.7785, 0.8029; day 0.7635, 0.8148) | 0.3232 (trader 0.3063, 0.3381; day 0.2801, 0.3691) | +0.1102 (trader +0.0916, +0.1334; day +0.0536, +0.1630) |
| y_frozen24 | in_band | hgb | A+M placebo | 19,741 | 0.1196 | 0.1288 | 0.7081 (trader 0.6945, 0.7234; day 0.6747, 0.7373) | 0.3466 (trader 0.3297, 0.3613; day 0.3056, 0.3983) | +0.0492 (trader +0.0332, +0.0686; day +0.0073, +0.0917) |
| y_frozen24 | in_band | hgb | A+M placebo (period x asset) | 19,741 | 0.1196 | 0.1171 | 0.7233 (trader 0.7075, 0.7372; day 0.6876, 0.7551) | 0.3432 (trader 0.3254, 0.3594; day 0.2981, 0.3995) | +0.0723 (trader +0.0542, +0.0919; day +0.0269, +0.1184) |
| y_frozen24 | in_band | hgb | A+Mv | 19,741 | 0.1196 | 0.0828 | 0.7540 (trader 0.7381, 0.7695; day 0.7061, 0.7913) | 0.3827 (trader 0.3586, 0.4061; day 0.3133, 0.4764) | +0.0602 (trader +0.0365, +0.0860; day -0.0129, +0.1343) |
| y_frozen24 | in_band | hgb | A+S+T | 19,741 | 0.1196 | 0.1012 | 0.7290 (trader 0.7124, 0.7438; day 0.6899, 0.7641) | 0.3621 (trader 0.3423, 0.3798; day 0.3069, 0.4326) | +0.0516 (trader +0.0283, +0.0761; day -0.0148, +0.1103) |
| y_frozen24 | in_band | hgb | A+S+T+M | 19,741 | 0.1196 | 0.1025 | 0.7924 (trader 0.7794, 0.8056; day 0.7622, 0.8171) | 0.3293 (trader 0.3111, 0.3441; day 0.2857, 0.3845) | +0.1098 (trader +0.0895, +0.1337; day +0.0501, +0.1626) |
| y_frozen24 | in_band | hgb | A+S+T+M placebo | 19,741 | 0.1196 | 0.1035 | 0.7307 (trader 0.7140, 0.7464; day 0.6997, 0.7627) | 0.3476 (trader 0.3302, 0.3637; day 0.2980, 0.4066) | +0.0728 (trader +0.0498, +0.0938; day +0.0148, +0.1267) |
| y_frozen24 | in_band | logistic | A | 19,741 | 0.1196 | 0.1718 | 0.7274 (trader 0.7106, 0.7439; day 0.6994, 0.7586) | 0.3426 (trader 0.3304, 0.3532; day 0.3122, 0.3800) | +0.0741 (trader +0.0633, +0.0840; day +0.0512, +0.0993) |
| y_frozen24 | in_band | logistic | A+M | 19,741 | 0.1196 | 0.1511 | 0.6346 (trader 0.6165, 0.6562; day 0.5963, 0.6800) | 0.5491 (trader 0.5155, 0.5817; day 0.4683, 0.6208) | -0.2615 (trader -0.3098, -0.2121; day -0.4063, -0.1434) |
| y_frozen24 | in_band | logistic | A+M placebo | 19,741 | 0.1196 | 0.1480 | 0.7114 (trader 0.6969, 0.7277; day 0.6828, 0.7415) | 0.3394 (trader 0.3267, 0.3515; day 0.3039, 0.3822) | +0.0802 (trader +0.0682, +0.0925; day +0.0467, +0.1151) |
| y_frozen24 | in_band | logistic | A+M placebo (period x asset) | 19,741 | 0.1196 | 0.1795 | 0.7045 (trader 0.6867, 0.7233; day 0.6765, 0.7328) | 0.3527 (trader 0.3406, 0.3637; day 0.3223, 0.3887) | +0.0421 (trader +0.0299, +0.0547; day +0.0213, +0.0670) |
| y_frozen24 | in_band | logistic | A+Mv | 19,741 | 0.1196 | 0.0935 | 0.6569 (trader 0.6403, 0.6759; day 0.6166, 0.7006) | 0.3957 (trader 0.3753, 0.4174; day 0.3357, 0.4742) | +0.0168 (trader -0.0083, +0.0410; day -0.0450, +0.0873) |
| y_frozen24 | in_band | logistic | A+S+T | 19,741 | 0.1196 | 0.1417 | 0.7370 (trader 0.7209, 0.7548; day 0.7156, 0.7648) | 0.3318 (trader 0.3179, 0.3449; day 0.2976, 0.3742) | +0.0921 (trader +0.0741, +0.1082; day +0.0587, +0.1268) |
| y_frozen24 | in_band | logistic | A+S+T+M | 19,741 | 0.1196 | 0.1374 | 0.5860 (trader 0.5669, 0.6102; day 0.5467, 0.6396) | 0.6661 (trader 0.6211, 0.7110; day 0.5476, 0.7772) | -0.3683 (trader -0.4213, -0.3079; day -0.5873, -0.1807) |
| y_frozen24 | in_band | logistic | A+S+T+M placebo | 19,741 | 0.1196 | 0.1207 | 0.7276 (trader 0.7114, 0.7432; day 0.7062, 0.7553) | 0.3329 (trader 0.3185, 0.3473; day 0.2938, 0.3803) | +0.0919 (trader +0.0742, +0.1088; day +0.0488, +0.1319) |

### Paired differences (first minus second; log loss: negative = first is better; Brier skill difference in units of Brier(arith_cal))

| Target | Model | Subset | Comparison | dAUROC | dLog loss | dBrier skill |
|---|---|---|---|---|---|---|
| y24 | hgb | all | A+M - A | +0.0069 (trader +0.0043, +0.0099; day +0.0014, +0.0139) | -0.0052 (trader -0.0081, -0.0025; day -0.0133, +0.0013) | +0.0040 (trader -0.0062, +0.0160; day -0.0150, +0.0239) |
| y24 | hgb | all | A+M - A+M placebo | -0.0026 (trader -0.0050, -0.0000; day -0.0092, +0.0054) | +0.0070 (trader +0.0043, +0.0095; day -0.0002, +0.0143) | -0.0324 (trader -0.0405, -0.0219; day -0.0552, -0.0116) |
| y24 | hgb | all | A+M placebo - A | +0.0095 (trader +0.0078, +0.0111; day +0.0072, +0.0121) | -0.0122 (trader -0.0140, -0.0102; day -0.0150, -0.0093) | +0.0363 (trader +0.0296, +0.0430; day +0.0301, +0.0427) |
| y24 | hgb | all | A+M - A+M placebo (period x asset) | -0.0011 (trader -0.0037, +0.0014; day -0.0071, +0.0063) | +0.0049 (trader +0.0024, +0.0073; day -0.0024, +0.0120) | -0.0239 (trader -0.0322, -0.0135; day -0.0439, -0.0047) |
| y24 | hgb | all | A+Mv - A | -0.0007 (trader -0.0032, +0.0019; day -0.0041, +0.0029) | +0.0146 (trader +0.0112, +0.0179; day +0.0065, +0.0235) | -0.0293 (trader -0.0400, -0.0175; day -0.0483, -0.0118) |
| y24 | hgb | all | A+S+T+M - A+S+T | +0.0061 (trader +0.0041, +0.0083; day +0.0009, +0.0117) | -0.0063 (trader -0.0087, -0.0045; day -0.0138, -0.0004) | +0.0084 (trader +0.0017, +0.0178; day -0.0072, +0.0248) |
| y24 | hgb | all | A+S+T+M - A+S+T+M placebo | +0.0041 (trader +0.0024, +0.0063; day -0.0013, +0.0104) | -0.0021 (trader -0.0043, -0.0005; day -0.0092, +0.0038) | -0.0005 (trader -0.0067, +0.0071; day -0.0185, +0.0144) |
| y24 | hgb | all | A+S+T - A | +0.0113 (trader +0.0089, +0.0131; day +0.0087, +0.0151) | -0.0093 (trader -0.0114, -0.0067; day -0.0128, -0.0064) | +0.0359 (trader +0.0258, +0.0452; day +0.0269, +0.0466) |
| y24 | hgb | in_band | A+M - A | +0.0930 (trader +0.0687, +0.1134; day +0.0609, +0.1366) | -0.0174 (trader -0.0222, -0.0113; day -0.0295, -0.0100) | +0.0476 (trader +0.0305, +0.0631; day +0.0309, +0.0669) |
| y24 | hgb | in_band | A+M - A+M placebo | +0.0593 (trader +0.0387, +0.0790; day +0.0292, +0.0986) | -0.0096 (trader -0.0136, -0.0043; day -0.0166, -0.0042) | +0.0188 (trader +0.0054, +0.0333; day +0.0030, +0.0352) |
| y24 | hgb | in_band | A+M placebo - A | +0.0337 (trader +0.0170, +0.0503; day +0.0121, +0.0593) | -0.0079 (trader -0.0116, -0.0045; day -0.0142, -0.0028) | +0.0289 (trader +0.0198, +0.0375; day +0.0189, +0.0410) |
| y24 | hgb | in_band | A+M - A+M placebo (period x asset) | +0.0570 (trader +0.0355, +0.0760; day +0.0245, +0.0938) | -0.0083 (trader -0.0125, -0.0036; day -0.0164, -0.0027) | +0.0166 (trader +0.0008, +0.0314; day +0.0002, +0.0353) |
| y24 | hgb | in_band | A+Mv - A | +0.0430 (trader +0.0256, +0.0592; day +0.0186, +0.0697) | +0.0048 (trader +0.0003, +0.0106; day -0.0037, +0.0128) | +0.0096 (trader -0.0026, +0.0259; day -0.0072, +0.0274) |
| y24 | hgb | in_band | A+S+T+M - A+S+T | +0.0606 (trader +0.0399, +0.0770; day +0.0287, +0.0938) | -0.0181 (trader -0.0224, -0.0135; day -0.0306, -0.0081) | +0.0720 (trader +0.0530, +0.0901; day +0.0391, +0.1000) |
| y24 | hgb | in_band | A+S+T+M - A+S+T+M placebo | +0.0591 (trader +0.0396, +0.0777; day +0.0277, +0.0893) | -0.0144 (trader -0.0190, -0.0099; day -0.0256, -0.0059) | +0.0551 (trader +0.0373, +0.0738; day +0.0241, +0.0845) |
| y24 | hgb | in_band | A+S+T - A | +0.0416 (trader +0.0197, +0.0606; day +0.0121, +0.0731) | -0.0037 (trader -0.0079, +0.0014; day -0.0105, +0.0031) | -0.0052 (trader -0.0223, +0.0102; day -0.0313, +0.0191) |
| y24 | logistic | all | A+M - A | -0.0527 (trader -0.0573, -0.0479; day -0.0715, -0.0360) | +0.0594 (trader +0.0535, +0.0651; day +0.0392, +0.0891) | -0.1840 (trader -0.2012, -0.1665; day -0.2266, -0.1439) |
| y24 | logistic | all | A+M - A+M placebo | -0.0438 (trader -0.0485, -0.0388; day -0.0633, -0.0273) | +0.0527 (trader +0.0469, +0.0581; day +0.0334, +0.0802) | -0.1575 (trader -0.1740, -0.1388; day -0.1987, -0.1159) |
| y24 | logistic | all | A+M placebo - A | -0.0089 (trader -0.0103, -0.0072; day -0.0100, -0.0076) | +0.0067 (trader +0.0054, +0.0079; day +0.0050, +0.0086) | -0.0265 (trader -0.0313, -0.0216; day -0.0309, -0.0214) |
| y24 | logistic | all | A+M - A+M placebo (period x asset) | -0.0509 (trader -0.0553, -0.0457; day -0.0702, -0.0339) | +0.0572 (trader +0.0509, +0.0630; day +0.0365, +0.0877) | -0.1749 (trader -0.1915, -0.1574; day -0.2181, -0.1331) |
| y24 | logistic | all | A+Mv - A | -0.0223 (trader -0.0257, -0.0188; day -0.0301, -0.0148) | +0.0301 (trader +0.0262, +0.0340; day +0.0168, +0.0466) | -0.1046 (trader -0.1160, -0.0911; day -0.1415, -0.0698) |
| y24 | logistic | all | A+S+T+M - A+S+T | -0.0482 (trader -0.0525, -0.0435; day -0.0708, -0.0314) | +0.0592 (trader +0.0533, +0.0646; day +0.0380, +0.0908) | -0.1710 (trader -0.1874, -0.1517; day -0.2184, -0.1242) |
| y24 | logistic | all | A+S+T+M - A+S+T+M placebo | -0.0410 (trader -0.0458, -0.0364; day -0.0636, -0.0240) | +0.0526 (trader +0.0466, +0.0579; day +0.0326, +0.0825) | -0.1464 (trader -0.1639, -0.1261; day -0.1922, -0.1009) |
| y24 | logistic | all | A+S+T - A | +0.0032 (trader +0.0015, +0.0050; day +0.0015, +0.0051) | -0.0025 (trader -0.0042, -0.0008; day -0.0040, -0.0010) | +0.0082 (trader +0.0005, +0.0161; day +0.0005, +0.0154) |
| y24 | logistic | in_band | A+M - A | -0.0797 (trader -0.1133, -0.0474; day -0.1359, -0.0154) | +0.0286 (trader +0.0209, +0.0365; day +0.0104, +0.0470) | -0.1454 (trader -0.1922, -0.1044; day -0.2599, -0.0479) |
| y24 | logistic | in_band | A+M - A+M placebo | -0.0385 (trader -0.0813, -0.0027; day -0.0931, +0.0210) | +0.0257 (trader +0.0182, +0.0343; day +0.0078, +0.0446) | -0.1334 (trader -0.1820, -0.0961; day -0.2469, -0.0381) |
| y24 | logistic | in_band | A+M placebo - A | -0.0412 (trader -0.0521, -0.0260; day -0.0562, -0.0275) | +0.0029 (trader +0.0013, +0.0046; day +0.0011, +0.0048) | -0.0120 (trader -0.0179, -0.0051; day -0.0173, -0.0065) |
| y24 | logistic | in_band | A+M - A+M placebo (period x asset) | -0.0671 (trader -0.1022, -0.0342; day -0.1269, +0.0028) | +0.0258 (trader +0.0184, +0.0341; day +0.0084, +0.0437) | -0.1339 (trader -0.1822, -0.0959; day -0.2466, -0.0410) |
| y24 | logistic | in_band | A+Mv - A | -0.0069 (trader -0.0279, +0.0144; day -0.0369, +0.0265) | -0.0025 (trader -0.0065, +0.0015; day -0.0100, +0.0068) | +0.0033 (trader -0.0085, +0.0147; day -0.0139, +0.0252) |
| y24 | logistic | in_band | A+S+T+M - A+S+T | -0.1001 (trader -0.1324, -0.0651; day -0.1547, -0.0388) | +0.0338 (trader +0.0266, +0.0418; day +0.0162, +0.0540) | -0.1538 (trader -0.2068, -0.1091; day -0.2662, -0.0446) |
| y24 | logistic | in_band | A+S+T+M - A+S+T+M placebo | -0.0720 (trader -0.1092, -0.0369; day -0.1254, -0.0128) | +0.0309 (trader +0.0237, +0.0392; day +0.0135, +0.0489) | -0.1443 (trader -0.1986, -0.1002; day -0.2581, -0.0345) |
| y24 | logistic | in_band | A+S+T - A | +0.0121 (trader -0.0037, +0.0342; day -0.0055, +0.0298) | -0.0027 (trader -0.0051, -0.0005; day -0.0050, -0.0007) | -0.0049 (trader -0.0144, +0.0059; day -0.0185, +0.0058) |
| y_frozen24 | hgb | all | A+M - A | +0.0171 (trader +0.0152, +0.0185; day +0.0120, +0.0212) | -0.0302 (trader -0.0336, -0.0263; day -0.0405, -0.0186) | +0.1012 (trader +0.0870, +0.1145; day +0.0639, +0.1373) |
| y_frozen24 | hgb | all | A+M - A+M placebo | +0.0104 (trader +0.0089, +0.0116; day +0.0062, +0.0135) | -0.0122 (trader -0.0151, -0.0088; day -0.0192, -0.0046) | +0.0493 (trader +0.0379, +0.0603; day +0.0200, +0.0748) |
| y_frozen24 | hgb | all | A+M placebo - A | +0.0067 (trader +0.0059, +0.0074; day +0.0051, +0.0082) | -0.0180 (trader -0.0197, -0.0162; day -0.0225, -0.0136) | +0.0519 (trader +0.0464, +0.0577; day +0.0407, +0.0654) |
| y_frozen24 | hgb | all | A+M - A+M placebo (period x asset) | +0.0090 (trader +0.0072, +0.0103; day +0.0042, +0.0121) | -0.0124 (trader -0.0158, -0.0087; day -0.0198, -0.0014) | +0.0413 (trader +0.0282, +0.0536; day +0.0059, +0.0649) |
| y_frozen24 | hgb | all | A+Mv - A | +0.0100 (trader +0.0085, +0.0113; day +0.0061, +0.0135) | +0.0088 (trader +0.0045, +0.0133; day -0.0082, +0.0283) | +0.0343 (trader +0.0219, +0.0470; day +0.0010, +0.0724) |
| y_frozen24 | hgb | all | A+S+T+M - A+S+T | +0.0107 (trader +0.0095, +0.0119; day +0.0075, +0.0138) | -0.0248 (trader -0.0277, -0.0215; day -0.0345, -0.0142) | +0.0725 (trader +0.0613, +0.0827; day +0.0411, +0.0932) |
| y_frozen24 | hgb | all | A+S+T+M - A+S+T+M placebo | +0.0082 (trader +0.0070, +0.0091; day +0.0051, +0.0105) | -0.0132 (trader -0.0161, -0.0102; day -0.0197, -0.0052) | +0.0445 (trader +0.0348, +0.0544; day +0.0168, +0.0634) |
| y_frozen24 | hgb | all | A+S+T - A | +0.0079 (trader +0.0064, +0.0091; day +0.0034, +0.0119) | -0.0077 (trader -0.0109, -0.0041; day -0.0185, +0.0036) | +0.0431 (trader +0.0321, +0.0545; day +0.0098, +0.0811) |
| y_frozen24 | hgb | in_band | A+M - A | +0.0918 (trader +0.0798, +0.1043; day +0.0639, +0.1121) | -0.0381 (trader -0.0458, -0.0304; day -0.0502, -0.0233) | +0.0982 (trader +0.0759, +0.1197; day +0.0583, +0.1372) |
| y_frozen24 | hgb | in_band | A+M - A+M placebo | +0.0827 (trader +0.0703, +0.0946; day +0.0571, +0.1033) | -0.0233 (trader -0.0297, -0.0166; day -0.0358, -0.0098) | +0.0610 (trader +0.0427, +0.0825; day +0.0247, +0.0933) |
| y_frozen24 | hgb | in_band | A+M placebo - A | +0.0091 (trader +0.0025, +0.0155; day +0.0019, +0.0161) | -0.0148 (trader -0.0183, -0.0112; day -0.0194, -0.0091) | +0.0372 (trader +0.0286, +0.0450; day +0.0232, +0.0533) |
| y_frozen24 | hgb | in_band | A+M - A+M placebo (period x asset) | +0.0675 (trader +0.0548, +0.0793; day +0.0388, +0.0891) | -0.0200 (trader -0.0275, -0.0125; day -0.0313, -0.0040) | +0.0379 (trader +0.0154, +0.0575; day -0.0060, +0.0701) |
| y_frozen24 | hgb | in_band | A+Mv - A | +0.0550 (trader +0.0434, +0.0665; day +0.0352, +0.0751) | +0.0213 (trader +0.0112, +0.0332; day -0.0130, +0.0619) | +0.0482 (trader +0.0268, +0.0675; day +0.0033, +0.1080) |
| y_frozen24 | hgb | in_band | A+S+T+M - A+S+T | +0.0634 (trader +0.0532, +0.0765; day +0.0371, +0.0838) | -0.0328 (trader -0.0418, -0.0242; day -0.0519, -0.0128) | +0.0582 (trader +0.0374, +0.0797; day +0.0251, +0.0856) |
| y_frozen24 | hgb | in_band | A+S+T+M - A+S+T+M placebo | +0.0617 (trader +0.0498, +0.0737; day +0.0376, +0.0779) | -0.0183 (trader -0.0265, -0.0105; day -0.0310, -0.0038) | +0.0369 (trader +0.0159, +0.0581; day +0.0014, +0.0604) |
| y_frozen24 | hgb | in_band | A+S+T - A | +0.0300 (trader +0.0164, +0.0396; day +0.0101, +0.0465) | +0.0008 (trader -0.0058, +0.0083; day -0.0161, +0.0214) | +0.0395 (trader +0.0207, +0.0566; day -0.0019, +0.0840) |
| y_frozen24 | logistic | all | A+M - A | -0.1184 (trader -0.1246, -0.1120; day -0.1380, -0.0979) | +0.3804 (trader +0.3599, +0.4013; day +0.2993, +0.4929) | -0.7133 (trader -0.7544, -0.6637; day -0.8672, -0.5761) |
| y_frozen24 | logistic | all | A+M - A+M placebo | -0.1157 (trader -0.1217, -0.1093; day -0.1354, -0.0947) | +0.3777 (trader +0.3580, +0.3982; day +0.2985, +0.4886) | -0.6993 (trader -0.7382, -0.6494; day -0.8505, -0.5682) |
| y_frozen24 | logistic | all | A+M placebo - A | -0.0027 (trader -0.0032, -0.0023; day -0.0031, -0.0023) | +0.0027 (trader +0.0013, +0.0038; day -0.0006, +0.0063) | -0.0140 (trader -0.0190, -0.0091; day -0.0257, -0.0031) |
| y_frozen24 | logistic | all | A+M - A+M placebo (period x asset) | -0.1156 (trader -0.1216, -0.1093; day -0.1355, -0.0947) | +0.3745 (trader +0.3540, +0.3951; day +0.2934, +0.4876) | -0.6921 (trader -0.7345, -0.6420; day -0.8512, -0.5550) |
| y_frozen24 | logistic | all | A+Mv - A | -0.0388 (trader -0.0410, -0.0365; day -0.0471, -0.0290) | +0.1265 (trader +0.1180, +0.1351; day +0.0801, +0.1773) | -0.3759 (trader -0.4045, -0.3498; day -0.5019, -0.2536) |
| y_frozen24 | logistic | all | A+S+T+M - A+S+T | -0.1370 (trader -0.1436, -0.1294; day -0.1635, -0.1150) | +0.4976 (trader +0.4713, +0.5247; day +0.3759, +0.6403) | -0.8339 (trader -0.8784, -0.7866; day -0.9984, -0.6808) |
| y_frozen24 | logistic | all | A+S+T+M - A+S+T+M placebo | -0.1351 (trader -0.1417, -0.1277; day -0.1613, -0.1131) | +0.4914 (trader +0.4655, +0.5182; day +0.3736, +0.6334) | -0.8080 (trader -0.8548, -0.7608; day -0.9634, -0.6622) |
| y_frozen24 | logistic | all | A+S+T - A | +0.0004 (trader -0.0003, +0.0013; day -0.0015, +0.0025) | -0.0035 (trader -0.0051, -0.0020; day -0.0065, -0.0002) | +0.0075 (trader +0.0022, +0.0141; day -0.0048, +0.0184) |
| y_frozen24 | logistic | in_band | A+M - A | -0.0928 (trader -0.1135, -0.0712; day -0.1305, -0.0566) | +0.2066 (trader +0.1804, +0.2333; day +0.1426, +0.2589) | -0.3356 (trader -0.3775, -0.2902; day -0.4742, -0.2230) |
| y_frozen24 | logistic | in_band | A+M - A+M placebo | -0.0769 (trader -0.0958, -0.0542; day -0.1173, -0.0414) | +0.2097 (trader +0.1834, +0.2356; day +0.1483, +0.2616) | -0.3417 (trader -0.3849, -0.2948; day -0.4817, -0.2269) |
| y_frozen24 | logistic | in_band | A+M placebo - A | -0.0159 (trader -0.0219, -0.0101; day -0.0220, -0.0089) | -0.0032 (trader -0.0055, -0.0005; day -0.0084, +0.0023) | +0.0061 (trader -0.0018, +0.0126; day -0.0060, +0.0204) |
| y_frozen24 | logistic | in_band | A+M - A+M placebo (period x asset) | -0.0699 (trader -0.0916, -0.0492; day -0.1091, -0.0337) | +0.1965 (trader +0.1705, +0.2236; day +0.1332, +0.2502) | -0.3035 (trader -0.3463, -0.2576; day -0.4331, -0.1879) |
| y_frozen24 | logistic | in_band | A+Mv - A | -0.0705 (trader -0.0854, -0.0567; day -0.0940, -0.0429) | +0.0531 (trader +0.0418, +0.0671; day +0.0153, +0.0965) | -0.0573 (trader -0.0777, -0.0394; day -0.0991, -0.0058) |
| y_frozen24 | logistic | in_band | A+S+T+M - A+S+T | -0.1510 (trader -0.1684, -0.1293; day -0.1909, -0.1040) | +0.3343 (trader +0.2982, +0.3695; day +0.2338, +0.4145) | -0.4603 (trader -0.5059, -0.4108; day -0.6737, -0.2779) |
| y_frozen24 | logistic | in_band | A+S+T+M - A+S+T+M placebo | -0.1416 (trader -0.1592, -0.1193; day -0.1850, -0.0903) | +0.3332 (trader +0.2966, +0.3663; day +0.2362, +0.4153) | -0.4601 (trader -0.5053, -0.4094; day -0.6818, -0.2749) |
| y_frozen24 | logistic | in_band | A+S+T - A | +0.0096 (trader +0.0005, +0.0168; day -0.0041, +0.0227) | -0.0107 (trader -0.0143, -0.0071; day -0.0178, -0.0034) | +0.0179 (trader +0.0074, +0.0291; day -0.0030, +0.0394) |

### Fits (choices made on the held-out training traders)

| Target | Model | Inputs | Columns | HGB iterations | Logistic C | Validation log loss |
|---|---|---|---|---|---|---|
| y24 | hgb | A | 14 | 574 |  | 0.16619 |
| y24 | hgb | A+M | 142 | 599 |  | 0.15047 |
| y24 | hgb | A+M placebo | 142 | 100 |  | 0.17049 |
| y24 | hgb | A+M placebo (period x asset) | 142 | 268 |  | 0.16948 |
| y24 | hgb | A+Mv | 56 | 596 |  | 0.15185 |
| y24 | hgb | A+S+T | 39 | 490 |  | 0.15462 |
| y24 | hgb | A+S+T+M | 167 | 575 |  | 0.14502 |
| y24 | hgb | A+S+T+M placebo | 167 | 320 |  | 0.15751 |
| y24 | logistic | arith_cal | 1 |  | 10.0 | 0.18296 |
| y24 | logistic | A | 14 |  | 0.1 | 0.17606 |
| y24 | logistic | A+M | 142 |  | 1.0 | 0.16721 |
| y24 | logistic | A+M placebo | 142 |  | 0.1 | 0.17637 |
| y24 | logistic | A+M placebo (period x asset) | 142 |  | 0.1 | 0.17645 |
| y24 | logistic | A+Mv | 56 |  | 0.1 | 0.17224 |
| y24 | logistic | A+S+T | 39 |  | 0.1 | 0.16904 |
| y24 | logistic | A+S+T+M | 167 |  | 1.0 | 0.16242 |
| y24 | logistic | A+S+T+M placebo | 167 |  | 0.1 | 0.16936 |
| y_frozen24 | hgb | A | 14 | 599 |  | 0.18665 |
| y_frozen24 | hgb | A+M | 142 | 600 |  | 0.11550 |
| y_frozen24 | hgb | A+M placebo | 142 | 351 |  | 0.19663 |
| y_frozen24 | hgb | A+M placebo (period x asset) | 142 | 589 |  | 0.19305 |
| y_frozen24 | hgb | A+Mv | 56 | 600 |  | 0.11709 |
| y_frozen24 | hgb | A+S+T | 39 | 600 |  | 0.16241 |
| y_frozen24 | hgb | A+S+T+M | 167 | 600 |  | 0.10082 |
| y_frozen24 | hgb | A+S+T+M placebo | 167 | 600 |  | 0.17192 |
| y_frozen24 | logistic | arith_cal | 1 |  | 10.0 | 0.22750 |
| y_frozen24 | logistic | A | 14 |  | 10.0 | 0.21063 |
| y_frozen24 | logistic | A+M | 142 |  | 10.0 | 0.18393 |
| y_frozen24 | logistic | A+M placebo | 142 |  | 1.0 | 0.21214 |
| y_frozen24 | logistic | A+M placebo (period x asset) | 142 |  | 1.0 | 0.21086 |
| y_frozen24 | logistic | A+Mv | 56 |  | 10.0 | 0.19465 |
| y_frozen24 | logistic | A+S+T | 39 |  | 10.0 | 0.20338 |
| y_frozen24 | logistic | A+S+T+M | 167 |  | 10.0 | 0.18037 |
| y_frozen24 | logistic | A+S+T+M placebo | 167 |  | 0.1 | 0.20497 |

### Family permutation importance, HGB A+M, test rows (increase in weighted log loss; 5 permutations)

| Target | Group | Columns | Increase | SD |
|---|---|---|---|---|
| y24 | A (position) | 14 | +0.36877 | 0.00590 |
| y24 | M: all 128 | 128 | +0.01225 | 0.00046 |
| y24 | M: Price and candle shape | 15 | +0.00080 | 0.00011 |
| y24 | M: Trend | 24 | +0.00286 | 0.00024 |
| y24 | M: Momentum | 18 | +0.00223 | 0.00036 |
| y24 | M: Volatility and range | 20 | -0.00038 | 0.00020 |
| y24 | M: Activity and flow | 22 | -0.00276 | 0.00031 |
| y24 | M: Distribution and regime | 13 | +0.00021 | 0.00026 |
| y24 | M: Settled funding | 8 | -0.00022 | 0.00009 |
| y24 | M: Shared BTC/ETH relationships | 8 | +0.01102 | 0.00043 |
| y_frozen24 | A (position) | 14 | +1.10918 | 0.00815 |
| y_frozen24 | M: all 128 | 128 | +0.04110 | 0.00056 |
| y_frozen24 | M: Price and candle shape | 15 | +0.00148 | 0.00023 |
| y_frozen24 | M: Trend | 24 | +0.00559 | 0.00036 |
| y_frozen24 | M: Momentum | 18 | +0.00355 | 0.00031 |
| y_frozen24 | M: Volatility and range | 20 | +0.00960 | 0.00041 |
| y_frozen24 | M: Activity and flow | 22 | -0.00005 | 0.00034 |
| y_frozen24 | M: Distribution and regime | 13 | +0.00333 | 0.00037 |
| y_frozen24 | M: Settled funding | 8 | +0.00472 | 0.00012 |
| y_frozen24 | M: Shared BTC/ETH relationships | 8 | +0.02377 | 0.00076 |

### Reproduction of the paper models (max abs difference of test predictions)

- y24|logistic|arith_cal vs p_y24_arith_cal_logistic: 4.55e-15
- y24|hgb|A vs p_y24_A_hgb: 1.11e-16
- y24|logistic|A vs p_y24_A_logistic: 7.51e-14
- y24|hgb|A+S+T vs p_y24_A+S+T_hgb: 1.11e-16
- y24|logistic|A+S+T vs p_y24_A+S+T_logistic: 4.49e-10
