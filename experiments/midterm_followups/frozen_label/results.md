# Frozen-position label (y_frozen24) against the as-traded label (y24)

Files: `label.py` (builder's labeller, run on the DANA cluster unchanged except paths and 48 workers; log
`work/label_ciai.log`), `work/frozen_labels.parquet` (199,850 rows), `analyze_frozen.py` (this analysis, local, 25 s),
`results.json` (every number below, with both bootstrap intervals).

## Method

**Label.** `y_frozen24 = 1` when the leg as it stands right after the decision (post state of the decision's last
increase record: size, average entry, collateral, collateral-token reference, holding-cost reference), held with no
later order, top-up, withdrawal or close, is liquidated by the venue rule (V2: remaining value <= max(0.5% S, $1) after
the 7 bp close fee and accrued holding cost; V1: < $5 after the 10 bp fee) at some minute's adverse extreme (Binance
low for a long, high for a short) within 24 h of the decision's source time. Label checks from the combine step: 0 of
199,850 rows disagree with the fixed engine's own venue check (`LiqReplay._first_hit`, minute for minute), 0 post-state
mismatches with `rows.parquet`, 0 rows not computable. `y_frozen24_open` (minute opens instead of extremes) is a
sensitivity.

**Conventions** (as `liquidation_hazard/fit_models.py`, intervals as `liquidation_policy/analyze.py`). Test rows =
`period == 'test'` (decisions in episodes starting 2024-10-01 .. 2024-12-31; 86,032 rows, 9,176 traders, 35,056
weighted decisions). Weights `w` = min(1, 10 / trader's decisions in the period), split across the legs of a multi-leg
decision. Intervals: 200 whole-trader bootstrap draws (the exact draws of `fit_models.py`, seed 0) and 200
calendar-day draws (episode start day, 92 days, seed 1); 95% percentile intervals; **the wider of the two is
reported** (it is the day bootstrap in almost every case; both are in `results.json`). Paired differences are taken
inside each draw. Predictions are `liquidation_hazard/work/preds_test.parquet` (models trained on y24); the analysis
re-derives them from `work/models.pkl` and the calibrated arithmetic score from `fit_lr` and asserts both match to
0.0 (so the y24 column below reproduces `results/scores.csv` and `results.md`: e.g. A+S+T HGB AUROC 0.8855, A logistic
Brier skill +1.8% [+1.0, +2.6] trader CI).

**Brier reference for y_frozen24.** A one-input logistic on logit `p_arith` fitted on the training rows' `y_frozen24`
with `fit_lr`'s procedure (clip at training 0.5 / 99.5 percentiles, standardize, C in {0.01, 0.1, 1, 10} chosen on the
20% validation traders, refit on all training rows): C = 10, slope 4.22 per training SD, intercept -3.36. Brier skill =
1 - Brier(model) / Brier(reference). For y24 the reference is the existing calibrated arithmetic score (fitted on y24).
Secondary: each y24 model's logit recalibrated on training `y_frozen24` by the same one-input procedure (in-sample
training predictions, so this flatters nothing but is mildly optimistic for the trees).

## 1. Weighted shares of test decisions by (y24, y_frozen24)

| | y_frozen24 = 0 | y_frozen24 = 1 | total |
|---|---|---|---|
| **y24 = 0** | 73.7% [71.8, 75.5] (58,465 rows) | 14.0% [13.0, 14.9] (16,205 rows) | 87.6% |
| **y24 = 1** | 0.32% [0.25, 0.39] (384 rows) | 12.0% [10.9, 13.3] (10,978 rows) | 12.4% [11.2, 13.7] |
| **total** | 74.0% | **26.0% [24.2, 27.8]** | |

- The frozen label fires about twice as often as the as-traded one (26.0% vs 12.4%; training quarter 19.1% vs 8.0%, the
  same 1.4-1.5x regime shift). `y_frozen24_open` 25.0% [23.2, 26.7].
- y24 is almost a subset of y_frozen24: 97.4% [96.8, 97.9] of y24 = 1 decisions are also frozen-liquidated; only 46.3%
  [44.3, 48.4] of frozen-liquidated decisions were actually liquidated within 24 h. 15.9% [14.6, 17.2] of y24 = 0
  decisions would have been liquidated if held.
- Against the as-traded *simulated* label (`y_sim24`, same venue rule on the trader's actual later records) the picture
  is the same: (0,0) 73.6%, (0,1) 12.7% [11.9, 13.5], (1,0) 0.35% [0.28, 0.40], (1,1) 13.3% [12.1, 14.5]. So the gap is
  trader action, not a rule difference.
- When both fire, the frozen hit comes first in 88% of weighted cases, median 1 minute before the recorded liquidation
  (IQR 6 min to 0.4 min earlier): the venue keeper lag, not a different event.

**What separates the off-diagonal cells** (hierarchical, from the trader's records on the leg before the frozen hit
minute, or before t_src + 24 h when there is no frozen hit):

| y24 = 0, y_frozen24 = 1 (16,205 rows) | share [CI] | y_sim24 rate |
|---|---|---|
| trader closed the leg fully before the frozen hit | 80.8% [79.3, 82.5] | 0.4% |
| partial decrease (not closed) | 1.5% [1.1, 1.9] | 14.7% |
| top-up, no decrease | 0.3% [0.2, 0.5] | 28.6% |
| increase(s) only | 7.3% [6.4, 8.4] | 28.6% |
| no recorded action before the hit | 10.0% [9.0, 11.1] | 93.3% |

The last group (1,254 rows) is the simulated rule firing where GMX's oracle did not liquidate within 24 h: the
as-traded simulation also liquidates 93% of them; 16% were recorded as liquidated later in the episode (median 46 h
after the decision) and 79% were closed by the trader after the frozen hit minute.

| y24 = 1, y_frozen24 = 0 (384 rows) | share [CI] | y_sim24 rate |
|---|---|---|
| trader increased the leg before the liquidation | 66.6% [57.1, 75.9] | 89.1% |
| collateral withdrawal, no increase | 6.9% [2.9, 11.3] | 5.5% |
| partial decrease only | 16.1% [8.8, 24.1] | 99.0% |
| no recorded action (venue/oracle vs Binance-extreme difference) | 10.4% [4.7, 15.0] | 0% |

## 2. y24 = 0 decisions whose trader closed within 24 h

Definition: the leg's final record is the trader's full close (`final_kind == 'decrease'`, `closed`) with
`hours_to_final <= 24` (independent of the frozen label). These are 60.5% [59.3, 62.0] of weighted y24 = 0 test
decisions (50,681 rows).

- **24.0% [22.2, 25.6]** of them would have been liquidated within 24 h if the post-decision position had been held
  unchanged (open-price variant 22.9% [21.3, 24.4]).
- In 88.8% [87.6, 90.0] of those frozen-liquidated cases the trader's close came before the frozen hit minute (the
  rest closed after a minute in which the frozen leg would already have been liquidated: different later state or
  oracle vs Binance extremes).
- For comparison, y24 = 0 decisions *not* closed within 24 h: 3.7% [3.1, 4.2] frozen-liquidated.

## 3. Discrimination and calibration against each label

Models trained on y24 (`preds_test.parquet`); the first-passage probability is `p_arith` (the calibrated arithmetic
scores are monotone in it, so same AUROC). Brier skill is against each label's own one-input recalibration of `p_arith`
(y24: the existing calibrated arithmetic score; y_frozen24: the recalibration fitted on training `y_frozen24`).
Wider of trader / day 95% intervals.

| Score | AUROC vs y24 | AUROC vs y_frozen24 | AUROC change (frozen - y24) | Brier vs y24 | Brier skill vs y24 | Brier vs y_frozen24 | Brier skill vs y_frozen24 | mean pred |
|---|---|---|---|---|---|---|---|---|
| first-passage p_arith (raw) | 0.8785 [0.8683, 0.8876] | **0.9288 [0.9220, 0.9351]** | +0.0502 [+0.0449, +0.0562] | 0.1340 | -62.4% [-73.0, -51.6] | **0.0942** | **+2.2% [+1.1, +3.1]** | 0.269 |
| logistic A | 0.8818 [0.8711, 0.8910] | 0.9205 [0.9144, 0.9269] | +0.0387 [+0.0326, +0.0453] | 0.0810 | +1.8% [+0.6, +2.7] | 0.1375 | -42.8% [-48.9, -37.5] | 0.131 |
| trees (HGB) A+S+T | **0.8855 [0.8763, 0.8937]** | 0.9154 [0.9089, 0.9219] | +0.0299 [+0.0238, +0.0367] | 0.0810 | +1.8% [+0.8, +3.1] | 0.1482 | -53.9% [-60.7, -47.8] | 0.110 |
| logistic A+S+T | 0.8850 [0.8760, 0.8934] | 0.9144 [0.9082, 0.9208] | +0.0294 [+0.0237, +0.0353] | **0.0804** | **+2.6% [+1.2, +4.0]** | 0.1393 | -44.7% [-50.6, -39.5] | 0.129 |
| *also:* HGB A | 0.8742 | 0.9154 | +0.0413 | 0.0839 | -1.7% [-2.8, -0.6] | 0.1476 | -53.3% | 0.111 |
| *also:* logistic A+S | 0.8803 | 0.9162 | +0.0359 | 0.0817 | +1.0% [-0.4, +2.1] | 0.1400 | -45.4% | 0.127 |
| *also:* HGB A+S | 0.8808 | 0.9159 | +0.0351 | 0.0828 | -0.3% [-1.4, +0.8] | 0.1493 | -55.0% | 0.108 |
| reference, y24 fit | 0.8785 | 0.9288 | | 0.0825 [0.0762, 0.0903] | 0 | 0.1474 | -53.1% | 0.114 |
| reference, y_frozen24 fit | 0.8785 | 0.9288 | | 0.1264 | -53.2% | 0.0963 [0.0915, 0.1018] | 0 | 0.274 |

Weighted prevalence: y24 0.124, y_frozen24 0.260.

- **The raw first-passage probability is close to calibrated for the frozen event** (mean 0.269 vs base rate 0.260;
  logit slope 0.80, intercept -0.10 on the test rows) and beats its own training-fitted recalibration by +2.2% Brier
  skill [+1.1, +3.1] (the training quarter's frozen rate was lower, 19.1%). Against y24 the same score is badly
  over-confident (slope 0.59, intercept -1.45; skill -62%).
- The y24-trained models are miscalibrated for the frozen event by construction (they predict 11-13% against a 26%
  base rate): Brier skill -43% to -54%. **Recalibrated on training y_frozen24** (one-input logistic on each model's
  logit) they still lose to the recalibrated first-passage probability: logistic A -6.5% [-8.6, -4.8], HGB A+S+T -7.9%
  [-10.1, -6.0], logistic A+S+T -9.5% [-12.1, -7.4] Brier skill.

## 4. How the ranking changes

| Rank by AUROC | y24 | y_frozen24 |
|---|---|---|
| 1 | HGB A+S+T 0.8855 | **first-passage p_arith 0.9288** |
| 2 | logistic A+S+T 0.8850 | logistic A 0.9205 |
| 3 | logistic A 0.8818 | HGB A+S+T 0.9154 |
| 4 | first-passage p_arith 0.8785 | logistic A+S+T 0.9144 |

The order reverses completely. Across the 400 bootstrap draws (trader and day) the top model under y24 is HGB A+S+T in
66% and logistic A+S+T in 34%; under y_frozen24 it is `p_arith` in 100%. By Brier the y24 order is logistic A+S+T, HGB A+S+T,
logistic A, p_arith; the y_frozen24 order is p_arith, logistic A, logistic A+S+T, HGB A+S+T.

Paired differences (wider 95% interval):

| Comparison | dAUROC vs y24 | dAUROC vs y_frozen24 | Brier skill vs y24 | Brier skill vs y_frozen24 |
|---|---|---|---|---|
| logistic A - p_arith | +0.0032 [+0.0009, +0.0062] | -0.0083 [-0.0109, -0.0060] | +39.5% (calibration) | -46.0% (calibration) |
| HGB A+S+T - p_arith | +0.0069 [+0.0041, +0.0101] | -0.0134 [-0.0165, -0.0103] | +39.6% | -57.4% |
| logistic A+S+T - p_arith | +0.0065 [+0.0037, +0.0094] | -0.0144 [-0.0174, -0.0110] | +40.0% | -48.0% |
| HGB A+S+T - logistic A | +0.0037 [+0.0005, +0.0062] | -0.0051 [-0.0082, -0.0023] | +0.1% [-1.1, +1.3] | -7.8% [-9.1, -6.3] |
| logistic A+S+T - logistic A | +0.0032 [+0.0015, +0.0051] | -0.0060 [-0.0075, -0.0042] | +0.8% [+0.0, +1.6] | -1.3% [-2.5, -0.2] |
| HGB A+S+T - logistic A+S+T | +0.0005 [-0.0017, +0.0029] | +0.0010 [-0.0021, +0.0036] | -0.8% [-2.0, +0.4] | -6.4% [-7.8, -4.8] |

Change in each model's AUROC gain over `p_arith` from y24 to y_frozen24 (paired): logistic A -0.0116 [-0.0137,
-0.0095], HGB A+S+T -0.0203 [-0.0231, -0.0178], logistic A+S+T -0.0208 [-0.0232, -0.0183] (HGB A -0.0089, logistic
A+S -0.0144, HGB A+S -0.0151). Every score ranks the frozen event better than the as-traded one (AUROC +0.03 to +0.05),
but the more state and trait a model uses, the less it gains: what the learned models add over the arithmetic on y24 is
a forecast of the trader's own later behaviour (who closes, who adds), not of the price path to the liquidation level.

## 5. Censoring at 2024-12-31

Prices end 2024-12-31 23:59 (no 2025 row is read), so a frozen window that would run past it is truncated (`censored`).
164 test rows (0.21% of weighted test decisions; all with t_src on 2024-12-31, from 00:01 on) and 0 training rows are
censored. 65 of them hit within the truncated window; the other 99 carry `y_frozen24 = 0` as a lower bound. Their
weighted frozen rate is 32.6% (y24 11.8%). Dropping them changes nothing at the reported precision: cells 73.7 / 14.0 /
0.32 / 12.0%; AUROC vs y_frozen24 p_arith 0.9288, logistic A 0.9204, HGB A+S+T 0.9154, logistic A+S+T 0.9144; Brier
skill p_arith +2.2%, others unchanged to 0.1 point. y24 itself is not censored: every test episode ends by 2024-12-31
23:42.

## 6. Sensitivity: open-price frozen label

With minute opens instead of adverse extremes (`y_frozen24_open`, prevalence 25.0%; reference refitted on its training
labels): AUROC p_arith 0.9290 [0.9232, 0.9346], logistic A 0.9204 [0.9149, 0.9264], HGB A+S+T 0.9156 [0.9100,
0.9214], logistic A+S+T 0.9142 [0.9085, 0.9204]; Brier skill p_arith +1.4% [+0.7, +2.3], logistic A -39.1%, HGB
A+S+T -49.8%, logistic A+S+T -41.1%. Same ranking.

## Caveats

- **Counterfactual is mechanical.** "Held unchanged" means no order, top-up, withdrawal or close for 24 h; the venue
  rule runs on Binance minute extremes (the rule that produced `y_sim24`), not GMX oracle prices or keeper timing. 10% of
  the frozen-only cell is this rule/price gap rather than trader action (section 1).
- **The models were trained on y24.** Section 3 scores them, unchanged, against a label they were not fitted to; the
  only frozen-fitted pieces are the one-input recalibrations. No model was refitted on y_frozen24 (that would be a full
  `fit_models.py` run on a new target; not done here). The recalibrated-model comparison uses in-sample training
  predictions for the recalibration fit.
- **Weights count decisions** (trader-capped), not dollars, as in the hazard paper.
- Intervals are 95% percentile bootstrap, 200 draws each; the calendar-day bootstrap (92 episode-start days) is the
  wider in nearly every row, and is what the tables show. Trader-only intervals are in `results.json`.
- Test rows only for every score; training rows are used only for the recalibration fits. No 2025 data.
