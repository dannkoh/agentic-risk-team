# Liquidation-stops: does what the trader has already committed to do add to the liquidation-probability model?

This experiment uses the development period only, meaning decisions in episodes that started between 2024-07-01 and
2024-12-31. It starts from the 199,850 decision-leg rows of `../liquidation_hazard` (189,956 on GMX V2 and 9,894 on V1)
and leaves them unchanged. It adds an order block **O**, built from the 91,584 GMX V2 BTC and ETH stop-loss and
take-profit orders created between 2024-06-01 and 2024-12-31. The extraction step built and validated these orders in
`orders/` (see `orders/README.md`).

No event dated 2025 or later is used. An order still resting on 2025-01-01 counts as "live at the end", and no 2025
terminal event is stored. Everything here can be reproduced from this folder (section 9).

**Headline.**

- **Within matched cells, a resting stop lowers the liquidation rate a lot.** At each decision we checked whether a
  stop-loss was resting before the liquidation price. Within cells of identical arithmetic, the 24 h liquidation rate is
  **1.2% with such a stop and 9.4% without**. The Mantel-Haenszel risk difference is **-8.3 points [-8.8, -7.6]**.
  Comparing the same trader with and without a stop gives **-6.9 [-8.3, -5.9]**.
- **Added to the model, the orders give the largest learned gain so far.** Over A+S+T the Brier skill is **+2.4% [+1.9,
  +3.0] (HGB) and +2.7% [+2.2, +3.1] (logistic)**, and AUROC rises from 0.885 to **0.894**.
  - Against the calibrated first-passage formula, the full model with orders gains **+4.2% (HGB) and +5.2% (logistic)**
    in skill and +0.015 AUROC.
  - Against the arithmetic-only logistic it gains +2.5% and +3.5%. Without orders the model gained +0.1% there.
- **The gain sits almost entirely on the 10% of decisions that carry a stop.** Only 1.0% of the liquidations had one, so
  at a 10% budget the model catches only 1 to 1.5 more points of 24 h liquidations: 42.4% (HGB) and 43.1% (logistic),
  against 41.4% before.
- **About two thirds of the outcome's uncertainty remains unexplained** by any model.

## 1. Question

The hazard experiment found that a learned model barely beats the zero-drift first-passage formula on the leg's own
liquidation level: AUROC 0.885 against 0.879, and +1.8% Brier skill. The reason is that liquidation within 24 h is
mostly leverage against volatility, plus a price path nobody can forecast.

Some of what makes two arithmetically identical positions end differently is not the price path. It is **what the
trader has already instructed the venue to do**:

- a stop-loss resting above the liquidation price closes the position before GMX liquidates it;
- a take-profit caps the holding;
- a trader who topped up collateral before may do it again.

GMX V2 records these orders when they are placed, even if they never execute. This experiment asks three questions:

1. How many decisions carry such a commitment? Within matched cells of identical arithmetic (asset x side x day x
   leverage decile x distance/sigma decile), how much lower is the 24 h liquidation rate when a stop-loss lies before
   the liquidation price at the decision?
2. Added to the hazard model, how much does the O block improve prediction? The model keeps the same code, split,
   weights and bootstrap. The measures are AUROC, log loss, Brier, and skill against the calibrated first-passage score
   and against A+S+T. Does the gain survive a placebo?
3. What share of the outcome's uncertainty does each model explain? How much does O add at a fixed clipping budget?

## 2. Definitions and every assumption

**Rows, labels, split and weights.** These are exactly those of `../liquidation_hazard` (section 2 of its results.md):

- One row per risk-increasing decision on one leg.
- Labels:
  - `y24`: GMX records a liquidation of the leg within 24 h of the decision record's source time `t_src`. This is the
    primary label.
  - `y_ep`: the liquidation happens within the episode.
  - `y_half`: the leg destroys at least 50% of its posted collateral.
- Split: train is episodes starting 2024-07-01 to 09-30; test is episodes starting 10-01 to 12-31.
- Weights: trader-cap weights, w = min(1, 10 / decisions of the trader in the period) / legs in the decision.

All 124 hazard columns are carried over bit for bit (checked).

**Position identity.** A GMX V2 position is identified by account, market, collateral token and side. Its key is
keccak256(abi.encode(account, market, collateralToken, isLong)). That key is the fourth `:` field of the hazard `leg_id`
(before the `|`), and every order carries the same key (computed equals recorded for all 91,584). The join is therefore
exact on the full key, including the collateral token. For all 3,779,072 row-order pairs on a key, the account, market,
side and collateral token agree.

The task asked what would happen without the collateral token, joining on account + market + side only. Then 271 of
189,956 V2 rows (0.14%) would pick up a live order belonging to a different position. 143 of those 271 also have a live
order on their own key.

**Live at the decision.** An order counts as live on the row's position when both hold:

- it was created at or before `t_src`;
- it has no execution or cancellation strictly before `t_src` (the task's rule "not terminal before it").

Further details:

- **Same-second terminations.** 6 of the 48,488 live row-order pairs end in the same second as the decision. They count
  as live.
- **Frozen orders.** A frozen order still rests on GMX and counts as live. Four stop-losses end the period frozen.
- **Trigger.** The trigger used is the one in force at `t_src`: the creation trigger, replaced by the last
  `OrderUpdated` at or before `t_src`. 12,278 live pairs use an update.
- **Price.** P is the Binance open of the decision minute, the same P as the row's `dist`. Recomputing `dist` from it
  gives a difference of 0.0.
- **Reused keys.** An order can outlive its position. It then rests on the reused key and acts on the next position
  opened on it (orders/README caveat 1). It is mechanically live on that position and is counted. 13.4% of the nearest
  live stops were created more than 10 minutes before the leg opened.

**O at the position level.** These apply to V2 rows only; V1 rows get NaN.

- `o_sl_live`: a stop-loss decrease order (orderType 6) is live on the position.
- `o_sl_trig_dist`: the nearest live stop's trigger distance, side x (P - trigger) / P. Positive means the stop is on
  the adverse side, ahead of the price. 1.9% of the nearest live stops are already crossed, meaning they are about to
  execute. NaN when there is no stop.
- `o_sl_before_liq`: the nearest live stop fires before the venue liquidation level, meaning `o_sl_trig_dist < dist`.
- `o_sl_ratio`: `o_sl_trig_dist / dist`. NaN when there is no stop or when dist <= 0.
- `o_tp_live`: a limit decrease or take-profit order (orderType 5) is live on the position.
- `o_n_live_dec`: the number of live decrease orders (types 5 and 6).

**O at the trader level.** These apply to all rows. They come from the trader's development episodes that **ended
before this episode started**. This is the same window as the T block (asserted), and it is cold on 1 July.

- `o_t_share_sl`: the share of the trader's earlier V2 legs that had a stop-loss live at some point of the leg. "Live at
  some point" means created at or before the leg's last record and not executed or cancelled before its first record.
  NaN when there are no earlier V2 legs.
- `o_t_n_topup` and `o_t_share_topup`: the number and share of earlier legs (V1 and V2) with a revealed collateral
  top-up. This uses the real-collateral ledger's `topups` > 0, meaning a collateral gap between consecutive records of
  the leg.

The model columns are defined in `stops_model.py`:

- the six position-level columns, with the trigger distance clipped to [-0.05, 1], the ratio clipped to [-1, 5], and
  log1p of the order count;
- the three trader-level columns, with log1p of the top-up count.

O has 9 columns, A+S+T+O has 48 and A+O has 23.

**Assumptions.**

1. **Orders created before 2024-06-01 are not in the table.** Of these, 833 stop-losses and 2,007 take-profits were
   still resting on 2024-07-01, so early-July decisions under-count resting orders. The live-stop share of V2 rows by
   month of decision is:

   | Jul | Aug | Sep | Oct | Nov | Dec |
   |---|---|---|---|---|---|
   | 7.6% | 10.9% | 14.8% | 13.6% | 12.3% | 11.9% |

2. **V1 OrderBook stops are not extracted.** V1 rows (4.9% of rows, 4.1% of weight) have missing position-level O.
3. **The size a stop would close is not in O.** It is not in the task's feature list, so it is reported descriptively
   only (section 4.3).
4. **A resting stop is public information at `t_src`.** The trader chose to reveal it on-chain, so it is knowable to the
   venue, to any chain reader and to a risk team at that time.

## 3. Sanity checks

The checks come from `sanity.py`, `results/sanity.json` and `results/features_check.json`.

| Check | Result |
|---|---|
| Hazard columns in the rows | all 124 identical to `../liquidation_hazard/work/rows.parquet` (199,850 rows) |
| Refit reproduces `../liquidation_hazard`: scores (100 rows x 11 numeric columns), gains (132 rows), calibration and bins, A+S+T importance (48 rows), trait placebo (12 rows), capture (48 rows), per-leg capture (42 rows), model selection (21 rows) | **maximum absolute difference 0.0 in every file** (same seeds, same code paths) |
| Hazard headline reproduced | AUROC 0.8855 (HGB A+S+T) vs 0.8785 (first passage); Brier skill of the full model over the calibrated formula +1.84%; 41.44% of 24 h liquidations caught at 10% of decisions; test prevalence 12.35% |
| Independent recomputation of `o_sl_live`, `o_tp_live`, `o_n_live_dec`, `o_sl_before_liq`, `o_sl_trig_dist` (own loop, 3,000 random V2 rows, seed 1, 343 with a live stop) | 0 mismatches |
| Look-ahead | 0 live pairs created after the decision; 0 executed or cancelled before it; no event (creation, update, execution, cancellation, freeze) dated 2025 or later |
| Join | key-consistent for all 3,779,072 pairs; `dist` recomputed from P with difference 0.0 |
| Trader-level history window | asserted: no earlier episode ends after the next starts; earlier legs exist exactly when the T block has history |
| Saved models and `StopsHazardModel.predict` (DataFrame and dict paths) against the saved test predictions, all 18 target x set x model combinations | maximum absolute difference 0.0 |

## 4. How many decisions carry a commitment, and does it matter? (no model)

### 4.1 Coverage

The shares below are weighted by w. The test column uses 86,032 rows.

| | All rows | Train (Jul-Sep) | Test (Oct-Dec) |
|---|---|---|---|
| Rows with order data (V2) | 95.9% | 95.3% | 96.8% |
| A stop-loss live on the position | **8.6%** | 7.4% | **10.3%** |
| ... with the nearest stop before the liquidation level | 8.5% | 7.3% | 10.1% |
| A take-profit live | 8.4% | 7.5% | 9.6% |
| Trader has earlier V2 legs (`o_t_share_sl` defined) | 43.7% | 31.5% | 61.3% |
| Trader has an earlier leg with a top-up | 5.3% | 2.7% | 8.9% |

Unweighted, 11.7% of V2 rows have a live stop (22,303 rows). Among those rows:

- 98.2% have the nearest stop before the liquidation level.
- The trigger distance quantiles (5 / 25 / 50 / 75 / 95%) are 0.08 / 0.33 / 0.77 / 1.9 / 6.9% of price.
- The ratio of trigger distance to liquidation distance has quantiles 0.01 / 0.07 / 0.22 / 0.55 / 0.98. Most stops sit
  well inside the liquidation distance.
- 73% of nearest stops are as large as the position.

**Most liquidations had no stop.** Only **1.0% of the test decisions liquidated within 24 h had a stop before the level
at the decision**.

### 4.2 Matched cells: 24 h liquidation rate with and without a stop before the liquidation level

The script is `matched.py`, with output in `results/matched.csv` and `results/matched.md`. Cells are asset x side x UTC
day x leverage decile x distance/sigma decile, with deciles taken over the V2 development rows; there are 9,520
informative cells. Exposed means a live stop before the liquidation level at the decision. Only stops live at the
decision are used; stops that executed later are never looked at.

The two rates are:

- **p1**: the exposed rate.
- **p0\***: the control rate standardised to the exposed decisions' cells, which is the effect on the decisions that had
  a stop.

Intervals come from 200 bootstrap draws that resample whole traders.

| Pool | Weights | Exposed rows (share in informative cells) | RD_MH [95% CI] | p1 | p0* [CI] | Crude exposed / control |
|---|---|---|---|---|---|---|
| **Development, y24** | trader-cap | 21,894 (96.0%) | **-0.083 [-0.088, -0.076]** | 0.012 | 0.094 [0.086, 0.101] | 0.013 / 0.110 |
| Development, y24 | unweighted | 21,894 (93.7%) | -0.088 [-0.103, -0.075] | 0.026 | 0.110 | 0.032 / 0.134 |
| Train, y24 | trader-cap | 11,459 | -0.073 [-0.080, -0.062] | 0.012 | 0.084 | 0.013 / 0.089 |
| Test, y24 | trader-cap | 10,435 | -0.095 [-0.104, -0.084] | 0.012 | 0.105 | 0.012 / 0.140 |
| Development, y_ep (within the episode) | trader-cap | 21,894 | -0.143 [-0.147, -0.132] | 0.026 | 0.165 | 0.027 / 0.164 |
| Development, any live stop vs none, y24 | trader-cap | 22,303 | -0.084 [-0.089, -0.076] | 0.014 | 0.096 | 0.014 / 0.110 |
| **Within trader** (cells: trader x asset x side x leverage decile x dist/sigma decile), development, y24 | trader-cap | 21,894 (26.3%) | **-0.069 [-0.083, -0.059]** | 0.019 | 0.081 | |
| Within trader, test, y24 | trader-cap | 10,435 (23.5%) | -0.061 [-0.078, -0.046] | 0.020 | 0.073 | |

**By how deep inside the liquidation distance the stop sits** (development, y24, trader-cap weights):

| Stop position (`o_sl_ratio`) | RD_MH | p1 / p0* |
|---|---|---|
| Below 0.25 of the liquidation distance | -0.049 [-0.054, -0.042] | 0.005 / 0.052 |
| 0.25 to 0.5 | -0.119 [-0.133, -0.107] | 0.010 / 0.128 |
| 0.5 to 1 | -0.138 [-0.151, -0.122] | 0.031 / 0.168 |

A stop close to the price comes with legs that are safer anyway, so the control rate in its cells is lower.

**The effect is large, stable and mostly not a trader-selection artefact.** It is roughly a 90% relative reduction,
holds in both quarters and holds with or without weights. Comparing the same trader's decisions with and without a stop
keeps four fifths of the effect (-6.9 against -8.3 points). The within-trader comparison only uses the 26% of exposed
decisions whose trader also traded without a stop in a comparable cell.

### 4.3 Why a stop sometimes fails

This analysis (`stop_failures.py`) is descriptive only. It looks at what happened after the decision, so it can never be
a feature. Of the 21,894 decisions with a stop before the level, 690 (3.2%) were still liquidated within 24 h. The
weighted shares below describe what happened to the nearest stop by the time of the liquidation.

| What happened to the nearest stop | Weighted share | Rows |
|---|---|---|
| Executed, and the remainder of the position was liquidated | 44% | 363 |
| Cancelled first, mostly by the trader | 40% | 177 cancelled by the trader, 27 auto-cancelled |
| Still resting with its trigger before the level, so the price passed both within one step | 8% | |
| Frozen, mostly because the position was already liquidatable (`LiquidatablePosition`) | 7% | 70 of 75 |
| Trigger moved beyond the level by a later update | 0.3% | |

Only 18% of these failures had a stop as large as the position, against 73% of all live stops. Stop size and later
cancellation are the two ways a stop does not protect.

## 5. Prediction with the O block

The models were refit with the same code paths and settings as `../liquidation_hazard/fit_models.py` (see the copy
`fit_models.py` here):

- 20% of training traders, chosen with seed 5, are held out to choose C and the number of iterations.
- The HGB hyperparameters are unchanged, and C is chosen from {0.01, 0.1, 1, 10}.
- 200 paired whole-trader bootstrap draws (seed 0) are used.

The chosen settings were:

- A+S+T+O for y24: HGB 523 iterations, logistic C = 1.
- A+O for y24: HGB 491 iterations, logistic C = 1.

### 5.1 Primary label, y24 (test: 86,032 rows; weighted prevalence 12.35%; base-rate entropy H0 = 0.374 nats)

| Features | Model | AUROC [95% CI] | Log loss [CI] | Brier [CI] | Share of H0 explained, (H0 - log loss)/H0 [CI] |
|---|---|---|---|---|---|
| raw first passage 2 Phi(-d/sigma) | formula | 0.879 [0.873, 0.884] | 0.3991 | 0.1340 | -6.8% [-10.4, -3.7] (miscalibrated) |
| calibrated first passage | logistic, 1 input | 0.879 [0.873, 0.884] | 0.2612 [0.2525, 0.2698] | 0.0825 [0.0793, 0.0855] | 30.1% [29.1, 31.1] |
| A | logistic | 0.882 [0.877, 0.887] | 0.2562 | 0.0810 | 31.5% [30.3, 32.5] |
| A | HGB | 0.874 [0.869, 0.880] | 0.2663 | 0.0839 | 28.8% [27.5, 30.1] |
| A+S+T | logistic | 0.885 [0.880, 0.890] | 0.2537 | 0.0804 | 32.1% [30.9, 33.2] |
| A+S+T | HGB | 0.885 [0.881, 0.890] | 0.2570 | 0.0810 | 31.3% [30.1, 32.6] |
| **A+O** | **logistic** | **0.893 [0.889, 0.898]** | **0.2465 [0.2387, 0.2543]** | **0.0780 [0.0753, 0.0808]** | **34.1% [32.9, 35.1]** |
| A+O | HGB | 0.890 [0.885, 0.895] | 0.2521 | 0.0801 | 32.6% [31.4, 33.8] |
| **A+S+T+O** | **logistic** | **0.894 [0.889, 0.899]** | **0.2465 [0.2380, 0.2546]** | **0.0782 [0.0752, 0.0811]** | **34.1% [32.8, 35.4]** |
| **A+S+T+O** | **HGB** | **0.894 [0.890, 0.899]** | 0.2502 [0.2409, 0.2592] | 0.0790 [0.0759, 0.0821] | 33.1% [31.9, 34.4] |

**Paired gains, y24.** Brier skill is 1 - Brier(model) / Brier(reference).

| Comparison (all test rows) | dAUROC [CI] | dLog loss [CI] | Brier skill [CI] |
|---|---|---|---|
| **orders over A+S+T, HGB** | **+0.0087 [+0.0073, +0.0104]** | -0.0069 [-0.0084, -0.0056] | **+2.4% [+1.9, +3.0]** |
| **orders over A+S+T, logistic** | **+0.0087 [+0.0072, +0.0099]** | -0.0073 [-0.0084, -0.0061] | **+2.7% [+2.2, +3.1]** |
| orders over A, HGB (A+O vs A) | +0.0156 [+0.0135, +0.0172] | -0.0143 [-0.0158, -0.0125] | +4.6% [+4.0, +5.3] |
| orders over A, logistic | +0.0116 [+0.0098, +0.0131] | -0.0097 [-0.0109, -0.0082] | +3.7% [+3.1, +4.2] |
| full model with orders (HGB) over the calibrated first passage | +0.0157 [+0.0129, +0.0190] | -0.0111 [-0.0138, -0.0086] | **+4.2% [+3.1, +5.3]** |
| full model with orders (logistic) over the calibrated first passage | +0.0151 [+0.0126, +0.0179] | -0.0147 [-0.0174, -0.0125] | **+5.2% [+4.1, +6.3]** |
| A+O (logistic) over the calibrated first passage | +0.0148 [+0.0124, +0.0171] | -0.0147 [-0.0166, -0.0127] | +5.4% [+4.6, +6.3] |
| full model with orders (HGB) over the arithmetic-only logistic | +0.0124 [+0.0099, +0.0150] | -0.0061 [-0.0093, -0.0027] | +2.5% [+1.4, +3.5] |
| full model with orders (logistic) over the arithmetic-only logistic | +0.0119 [+0.0094, +0.0141] | -0.0098 [-0.0117, -0.0077] | +3.5% [+2.6, +4.5] |
| *for reference: A+S+T (HGB) over the arithmetic-only logistic (verifier's fair baseline)* | +0.0037 [+0.0014, +0.0060] | +0.0008 | +0.1% [-1.0, +1.1] |
| state + trait given orders: A+S+T+O over A+O, HGB | +0.0045 [+0.0021, +0.0062] | -0.0019 | +1.3% [+0.3, +2.2] |
| state + trait given orders, logistic | +0.0003 [-0.0013, +0.0019] | -0.0001 | -0.2% [-1.0, +0.6] |
| HGB over logistic, A+S+T+O | +0.0005 [-0.0016, +0.0026] | +0.0037 | -1.0% [-1.9, -0.1] |

**Where the gain comes from.** O over A+S+T, HGB / logistic:

| Subset | Rows | Prevalence | Brier skill | dAUROC |
|---|---|---|---|---|
| **Rows with a live stop** | 10,573 | 1.4% | **+56% [+47, +66] / +59% [+51, +68]** | +0.038 / +0.008 |
| V2 rows without a stop | 72,851 | 14.0% | +0.4% [-0.1, +0.8] / +0.2% [-0.1, +0.4] | +0.000 / +0.001 |
| Rows with trader history | 64,082 | | +2.2% [+1.5, +2.8] / +2.5% | |
| Rows without trader history | 21,950 | | +2.9% [+2.0, +3.8] / +3.0% | |

On rows with a stop, A+S+T was worse than predicting the base rate: it explained -58% of H0 (H0 = 0.073 there). A+S+T+O
explains +18%.

On test decisions with a stop before the level, the weighted mean predictions compare with what happened as follows:

| Decisions | Realised y24 | Calibrated formula | A+S+T HGB | A+S+T+O HGB | A+S+T+O logistic |
|---|---|---|---|---|---|
| With a stop before the level (10.1% of test weight) | 1.2% | 9.2% | 7.4% | 1.25% | 1.8% |
| With a stop, where the formula alone says p_arith > 0.5 (2,962 rows) | 3.8% | | 25.9% | 3.7% | |
| No stop, p_arith > 0.5 (26,200 V2 rows), for comparison | 39.2% | | 34.3% | 35.7% | |

### 5.2 Episode-level labels (test, HGB)

| Label | Prevalence | Calibrated formula AUROC | A+S+T | A+S+T+O | Orders over A+S+T: skill [CI], dAUROC [CI] | Full model with orders over the formula: skill | Share of H0 explained, A+S+T to A+S+T+O |
|---|---|---|---|---|---|---|---|
| y_ep | 17.2% | 0.795 | 0.809 | **0.825 [0.817, 0.832]** | **+2.5% [+2.0, +3.0]**, +0.016 [+0.014, +0.018] | +6.0% [+4.9, +7.2] | 19.6% to 22.1% |
| y_half | 19.7% | 0.782 | 0.787 | **0.800 [0.793, 0.806]** | **+1.9% [+1.6, +2.2]**, +0.012 [+0.010, +0.014] | +3.1% [+1.9, +4.2] | 16.9% to 18.9% |

The logistic forms gain from orders by the same amount: y_ep +2.5% [+1.9, +3.1], y_half +1.0% [+0.6, +1.4]. They stay
behind the trees on episode labels, as in the hazard experiment.

### 5.3 In band: decisions whose arithmetic probability is 1-30% (19,741 test rows, prevalence 4.7%)

| Score | AUROC [CI] | Brier |
|---|---|---|
| Calibrated formula | 0.662 [0.636, 0.687] | 0.0449 |
| A+S+T HGB | 0.748 [0.727, 0.768] | 0.0452 |
| **A+S+T+O HGB** | **0.761 [0.742, 0.782]** | 0.0448 |
| A+O HGB | 0.738 | 0.0442 |
| A+S+T+O logistic | 0.735 | 0.0446 |

Paired comparisons in the band:

| Comparison | dAUROC [CI] | Brier skill [CI] |
|---|---|---|
| Orders over A+S+T (HGB) | +0.0135 [+0.0059, +0.0209] | +1.1% [+0.4, +1.9] |
| Full model with orders over the formula | +0.100 [+0.069, +0.126] | +0.3% [-1.6, +2.2] |
| A+O (logistic) over the formula | | +1.4% [+0.2, +2.5] |

In the band the probabilities are still barely more accurate than a recalibrated formula. The ranking is much better.

### 5.4 Calibration (y24, test; base rate 0.124)

| Score | ECE | Logit slope | Intercept | Mean predicted |
|---|---|---|---|---|
| Calibrated formula | 0.020 | 1.17 | +0.33 | 0.114 |
| A+S+T HGB | 0.020 | 0.79 | -0.06 | 0.110 |
| A+S+T+O HGB | 0.021 | 0.79 | -0.02 | 0.109 |
| **A+S+T+O logistic** | **0.008** | 0.96 | -0.10 | 0.128 |
| **A+O logistic** | **0.0065** | 1.06 | -0.01 | 0.130 |

The trees still under-predict in Q4, as in the hazard experiment. The logistic models with orders are the best
calibrated so far. Bins for A+S+T+O logistic (predicted -> observed): 0.0002 -> 0.001, 0.0009 -> 0.003, 0.002 -> 0.002,
0.007 -> 0.007, 0.021 -> 0.014, 0.050 -> 0.043, 0.100 -> 0.094, 0.191 -> 0.208, 0.336 -> 0.333, 0.572 -> 0.532.

### 5.5 Permutation importance (HGB A+S+T+O, test, increase in weighted log loss)

| Label | A | **O** (position / trader) | S | T |
|---|---|---|---|---|
| y24 | 0.350 | **0.041** (0.037 / 0.001) | 0.011 | 0.006 |
| y_ep | 0.178 | **0.052** (0.052 / -0.002) | 0.010 | 0.015 |
| y_half | 0.198 | **0.048** (0.048 / -0.002) | 0.020 | 0.010 |

**O is now the second block after the arithmetic: 2 to 7 times state or trader history, depending on the label.** The single columns, y24:

| Column | Importance | Rank |
|---|---|---|
| `log_dist_sigma` | 0.094 | 1st |
| `log_rem_S` | 0.059 | 2nd |
| `log_dist` | 0.016 | 3rd |
| **`o_sl_ratio`** | **0.0092** | 4th |
| **`o_sl_live`** | **0.0063** | 5th |
| `weekday` | 0.0040 | |
| **`o_sl_before_liq`** | **0.0036** | 7th |
| `t_share_liq` | 0.0024 | |
| `o_t_share_sl` | 0.0014 | |
| `log1p_o_n_live_dec` | 0.0012 | |
| take-profit, trigger distance (absorbed by the ratio), top-up count and share | below 0.0001 each | |

The three stop columns are correlated, so their importance is split between them. **The signal is the resting stop
itself.** The trader's stop habit adds little once the current stop is known. Take-profits and top-up history add
nothing measurable.

### 5.6 Placebo: O columns shuffled within leverage-decile x day cells

Each row takes the whole O block of a random row in its own leverage-decile x UTC-day cell. This is a permutation within
the cell, applied separately to training and test rows. A+S+T+O is then refit and scored against the true A+S+T. The
table shows the Brier skill of A+S+T+O over A+S+T.

| Label | Model | True orders [CI] | Shuffled orders [CI] | dAUROC true / shuffled |
|---|---|---|---|---|
| y24 | logistic | +2.7% [+2.2, +3.1] | **-0.03% [-0.10, +0.06]** | +0.0087 / -0.0001 |
| y24 | HGB | +2.4% [+1.9, +3.0] | +0.5% [+0.2, +0.8] | +0.0087 / +0.0009 |
| y_ep | HGB | +2.5% [+2.0, +3.0] | +0.5% [+0.2, +0.7] | +0.0158 / +0.0020 |
| y_half | HGB | +1.9% [+1.6, +2.2] | +0.1% [-0.1, +0.3] | +0.0123 / +0.0007 |

The shuffled block gives the logistic model nothing. It gives the trees a fifth of the true gain. The likely reason is
that a shuffled block still carries its cell's make-up, such as the share of stop users in that leverage decile on that
day. That is a day-level signal the model otherwise lacks, because it sees the weekday but not the date. For the trees the true gain
is about 5 times the placebo's (y24 and y_ep).

## 6. Capture at fixed budgets

These results come from `capture.py`, which works per leg with the verified construction of
`../liquidation_hazard/capture_fixed.py`. Output is in `results/capture_per_leg*.csv` and `results/capture_tables.md`.

The procedure:

- Rank the test decisions by a score.
- Clip the top b of weighted decisions.
- Count the share caught of weighted 24 h-liquidated decisions, of liquidated legs (a leg counts when any of its
  decisions is clipped), and of liquidated collateral in USD per leg.

The same 200 whole-trader draws are used, paired across rankings. Random clipping catches b. Perfect foresight (the
oracle) catches 40.5%, 81.0% and 100% of 24 h liquidations at 5%, 10% and 20%.

| Budget (decisions) | Ranking | 24 h liquidations caught [CI] | Liquidated legs caught [CI] | Liquidated collateral USD, per leg [CI] | Notional clipped |
|---|---|---|---|---|---|
| 5% | HGB A+S+T+O | 23.9% [22.7, 25.0] | 21.2% | 12.3% [7.6, 18.4] | 3.7% |
| 5% | logistic A+S+T+O | 23.6% [22.4, 25.0] | 20.1% | 16.0% [10.1, 21.6] | 4.8% |
| 5% | HGB A+S+T | 23.1% | 20.6% | 11.0% | 4.5% |
| 5% | first passage (distance/sigma) | 22.7% | 20.0% | 17.3% | 8.9% |
| **10%** | **HGB A+S+T+O** | **42.4% [40.8, 44.1]** | 36.5% [35.4, 38.0] | 19.7% [13.9, 25.4] | 8.1% |
| **10%** | **logistic A+S+T+O** | **43.1% [41.6, 44.7]** | 36.3% [34.9, 37.6] | 25.7% [18.6, 32.5] | 10.9% |
| 10% | logistic A+O | 42.7% [41.1, 44.2] | 35.3% | 20.7% | 7.5% |
| 10% | HGB A+S+T | 41.4% [40.0, 43.2] | 35.8% | 18.6% | 8.8% |
| 10% | logistic A+S+T | 41.6% | 35.0% | 22.5% | 9.9% |
| 10% | logistic A (arithmetic only) | 40.6% | 33.5% | 19.6% | 7.1% |
| 10% | first passage (distance/sigma) | 40.3% | 34.6% | 24.6% | 15.3% |
| 10% | leverage S/C | 38.6% | 34.2% | 19.7% | 12.4% |
| 10% | random | 10.0% | 12.6% | 16.5% | 9.4% |
| 10% | oracle (y24) | 81.0% | 59.9% | 68.5% | 11.0% |
| 20% | HGB A+S+T+O | **70.3% [68.8, 72.0]** | 60.1% | 37.4% | 18.7% |
| 20% | logistic A+S+T+O | 70.0% [68.5, 71.8] | 58.9% | 43.0% | 21.5% |
| 20% | HGB A+S+T | 67.6% | 57.6% | 37.3% | 18.3% |
| 20% | first passage (distance/sigma) | 65.6% | 54.5% | 41.2% | 26.3% |
| 20% | leverage S/C | 63.3% | 54.8% | 34.0% | 25.5% |

**Paired differences in 24 h liquidations caught** (points of the total; HGB / logistic A+S+T+O):

| Budget | Over A+S+T (same family) | Over the first passage | Over the arithmetic-only logistic | Over leverage |
|---|---|---|---|---|
| 5% | +0.8 [+0.2, +1.3] / +0.7 [+0.3, +1.3] | +1.2 [+0.5, +2.1] / +0.9 [+0.1, +1.9] | +1.1 [+0.1, +1.9] / +0.8 [-0.1, +1.6] | +3.8 / +3.5 |
| 10% | **+0.9 [+0.4, +1.6] / +1.5 [+1.0, +1.9]** | **+2.1 [+1.1, +3.1] / +2.8 [+1.9, +3.9]** | +1.7 [+0.7, +3.0] / +2.5 [+1.5, +3.4] | +3.8 / +4.5 |
| 20% | +2.7 [+2.0, +3.5] / +2.5 [+2.0, +3.2] | +4.7 [+3.5, +5.7] / +4.4 [+3.4, +5.4] | +3.8 [+2.6, +4.9] / +3.5 [+2.5, +4.9] | +7.0 / +6.7 |

**Liquidated legs caught.** The gains over A+S+T are +0.7 [+0.2, +1.3] points at 10% and +2.4 [+1.8, +3.0] at 20% (HGB).

**USD of liquidated collateral per leg.** Against its own family, the HGB with orders gains +1.1 [-1.1, +4.6] at 10%,
not significant. The logistic gains +3.2 [+0.4, +6.5].

Against the first passage, the HGB is still behind at -4.9 [-11.1, +0.3]. The logistic is level at +1.1 [-4.0, +5.3].

**Under a notional budget** (10% of weighted increase notional), the share of 24 h liquidations caught is:

| Ranking | 24 h liquidations caught | HGB A+S+T+O minus this ranking |
|---|---|---|
| HGB A+S+T+O | 48.1% [36.4, 60.7] | |
| HGB A+S+T | 45.7% | +2.4 [-0.8, +9.1] |
| Logistic A | 49.6% | -1.5 [-5.9, +5.2] |
| First passage | 27.0% | +21.1 [+17.1, +31.4] |
| Leverage | 33.1% | +15.0 [+7.6, +23.5] |

**Why the budget gain is small despite the large effect.** This is the swap analysis at 10% of decisions
(`results/capture_swap.json`).

- Stop-protected decisions make up only 4.4% of the set A+S+T clips. Their 24 h liquidation rate there is 5.1%, against
  53% for the rest.
- Adding orders swaps 14% of the clipped set (HGB). The decisions taken out have a 32% liquidation rate, and 30% of them
  are stop-protected. The decisions put in have a 40% rate.
- For the logistic, 6.8% is swapped: out at 16%, of which 65% are stop-protected, and in at 43%.

The orders mainly remove false alarms from the moderate-risk tier. They cannot find the 99% of liquidations that had no
stop.

## 7. What this decides

1. **A recorded commitment of the trader does change the outcome, and the effect is measured cleanly.** Consider
   decisions with the same asset, side, day, leverage decile and distance/sigma decile. A stop-loss resting before the
   liquidation price at the decision lowers the 24 h liquidation rate:
   - from 9.4% to 1.2% (MH risk difference -8.3 points [-8.8, -7.6]);
   - within the same trader, by -6.9 [-8.3, -5.9];
   - for the episode label, by -14.3 points.

   This answers "why would one liquidate and not the other if they are identical": sometimes they were not identical,
   because one of them had told the venue to close first. That difference is knowable at the decision.
2. **Given information a formula cannot see, the learned model is no longer "just a rule".**
   - The orders block adds +2.4% (HGB) and +2.7% (logistic) Brier skill and +0.009 AUROC to A+S+T. That is more than
     the trader-history block added (+2.2% and +1.6%), and it survives a placebo.
   - The full model with orders beats the calibrated first-passage score by +4.2% to +5.2% skill and +0.015 AUROC
     (0.894 against 0.879).
   - It beats the arithmetic-only logistic by +2.5% to +3.5%, where A+S+T gave +0.1%.
   - A 23-column logistic on arithmetic + orders does as well as everything (0.893, +5.4% over the formula, ECE 0.0065).
     Once the orders are in, state and trader history add nothing to the logistic.
3. **The ceiling is information, not model capacity.** With orders, HGB equals the logistic (dAUROC +0.0005, skill
   -1.0%).
   - The share of the outcome's uncertainty explained rises from 30.1% (calibrated formula) and 31-32% (A+S+T) to 34.1%.
   - The rise comes entirely from the 10% of decisions that carry a stop. There skill rises by +56% to +59%, and A+S+T's
     average 7.4% risk on decisions that realise 1.2% is corrected to 1.25%.
   - On the 90% without a stop, orders add nothing (+0.4% [-0.1, +0.8]).
   - About two thirds of the uncertainty remains. For a position with no recorded commitment, the outcome is decided by
     the price path and by the trader's later, unrecorded choices.
4. **At a fixed budget the gain is real but modest, because only 1.0% of liquidations had a stop.**
   - At 10% of decisions: 42.4% (HGB) and 43.1% (logistic) of 24 h liquidations caught, against 41.4% for A+S+T and
     40.3% for the first passage. The gains are +0.9 to +1.5 points and +2.1 to +2.8 points.
   - At 20%: 70.3% against 67.6% and 65.6%.
   - The oracle catches 81% at 10%.
   - In USD per liquidated leg, only the logistic gains over its family. The HGB still trails the first passage.
5. **For the pre-trade gate and the paper.** The honest statement is that the hazard model with orders improves on the
   arithmetic rule by +0.015 AUROC and +5% Brier skill, and that most of this is one mechanism: a resting stop before
   the liquidation price. As a gate input, a stop that can be withdrawn is gameable. Of the decisions liquidated despite
   a stop:
   - in 40% the stop was cancelled first;
   - in 44% the stop executed and the remainder was liquidated;
   - only 18% had a stop as large as the position.

   The evidence therefore supports a rule that **requires** a full-size stop before the liquidation price above a
   leverage threshold, and watches cancellations. It does not support simply scoring a stop's presence. Whether
   requiring stops prevents liquidations, rather than marking the traders who would have avoided them anyway, is a replay
   question. The within-trader result (-6.9 points) says most of the effect is mechanical.

## 8. Caveats

- **Static, as-traded.** Labels include everything the trader did later. Capture assumes a clipped decision is prevented
  and nothing else changes.
- **Stops are a choice.** The matched cells control for the arithmetic, the day and (within trader) the trader. They do
  not control for unobserved diligence on that particular position, for example a trader who places a stop may also
  watch it. The within-trader estimate (-6.9 points) uses the 26% of stop decisions whose trader also traded without one
  in a comparable cell.
- **Window start.** Orders created before 2024-06-01 are missing, so July decisions under-count resting stops (7.6%
  against 11-15% later). This biases toward zero any effect learned in training, not the test-quarter results.
- **V1 decisions have no order data.** These are 4.1% of weight, and V1 OrderBook stops are not extracted.
- **Stop size is not a feature** (by the task's list). Partial stops are where stops fail (section 4.3), so adding the
  size covered is the obvious next column.
- **The HGB placebo is not exactly zero** (+0.5% [+0.2, +0.8] on y24). The logistic placebo is (-0.03%). The cell-level
  explanation in 5.6 is plausible but not proven.
- **No embargo variant was run.** The O block is position-level and uses no training-period outcomes, so its leakage
  risk across the split is lower than the trait's. The trader-level O columns behave like T and were negligible.
- **HGB under-predicts in Q4** (slope 0.79), as before. Use the logistic forms, or recalibrate, before thresholding.
- **Development period only.** This is H2 2024 with one test quarter and no sealed test. The trader-level features are
  cold on 1 July.
- **Reused keys.** A stale order resting on a reused position key is counted as protecting the new position. It
  mechanically does (13.4% of nearest live stops), but the trader may not know it is there.

## 9. Files

- `build_features.py` writes:
  - `work/rows.parquet`: the hazard rows plus the O columns and descriptive columns (`P_dec`, `P_liq`, `o_n_sl`,
    `o_n_tp`, `o_sl_stale`, `o_sl_cover_*`, `o_sl_crossed`, `o_t_prev_legs`);
  - `work/order_pairs.parquet`: every live row-order pair with the trigger in force;
  - `results/features_check.json`.
- `stops_model.py` holds the O definitions (`ORDER_RAW`, `O_COLS`, `SETS` with `A+S+T+O` and `A+O`), `transform()` and
  **`StopsHazardModel(path).predict(raw, features='A+S+T+O', model='hgb', target='y24')`**. It has the same interface as
  `hazard_model.HazardModel`, and `hazard_model.py` here is a verbatim copy. For a V2 leg with no resting order, pass
  `o_sl_live = o_tp_live = o_sl_before_liq = o_n_live_dec = 0`. For V1 or unknown, pass NaN.
- `fit_models.py` is copied from the hazard experiment with additive changes (its docstring lists them). It writes:
  - `work/models.pkl`: all 33 models, keyed (target, set, model), with A+S+T+O and A+O included;
  - `work/preds_test.parquet`;
  - the results CSV files: `scores.csv` (with H0 and the share explained), `gains.csv`, `calibration*.csv`,
    `importance.csv`, `placebo.csv` (trait placebo, reproduced), `placebo_orders.csv`, `capture*.csv` and `fits.csv`;
  - `results/tables.md` and `feature_spec.json`. The spec now documents all 48 A+S+T+O columns. Its line in
    `fit_models.py` was extended after the run, and the spec was regenerated from the saved models. Nothing else
    depends on it.
- `matched.py` writes `results/matched.csv` and `results/matched.md`. `stop_failures.py` writes
  `results/stop_failures.json`. `capture.py` writes `results/capture_per_leg*.csv`, `results/capture_swap.json` and
  `results/capture_tables.md`. `sanity.py` writes `results/sanity.json`. `make_paper.py` writes `paper.json`.
- Re-run from this folder with `python3 -B` and `OMP_NUM_THREADS=2`, in this order:
  1. `build_features.py` (about 1 min)
  2. `matched.py` (about 3 min)
  3. `fit_models.py` (26 min on a loaded machine)
  4. `capture.py`
  5. `stop_failures.py`
  6. `sanity.py`
  7. `make_paper.py`

## 10. Verification (adversarial check, 2026-10-23)

An independent check of sections 2-6. The scripts and their logs are in `verify/` (they were run from a scratch copy, so
relative paths such as `strict/` and `refit/` refer to that copy). Everything ran locally with 2 processes and 2 BLAS
threads. **No material bug was found, and no number in sections 1-7 needs correcting.** A few statements are fragile
for the trees or are worded loosely; they are listed under "What to qualify" below.

### 10.1 Look-ahead and joins

| Check | Result |
|---|---|
| Recompute all six position-level O columns with a separate loop over **all 189,956 V2 rows** (`recompute_o.py`; the builder checked a sample of 3,000) | 0 mismatches in every column. 48,488 live pairs. None was created after `t_src`, and none in the same second as `t_src`. Account, market, side and collateral token agree for every pair on the key. V1 rows have no O values |
| Order-table clocks against an independent source, the position records (`xcheck.py`, `clocks.py`) | 99.9% of the 20,597 stop-loss decrease records (order type 6) match an executed stop in the table on the same key within 2 s, in every month from July to December. When an executed stop falls inside a tracked leg, there is a decrease record on that key in the same second in 99.87% of cases (3,082). The execution times are right, and no executions are missing |
| Stops placed with the trade | 13,071 live stop pairs were created in the 60 s before `t_src`. This is the GMX flow of submitting the order and its TP/SL in one transaction, with a keeper executing the increase a few seconds later. These stops are knowable at the decision |
| Stops placed just after the decision (`after.py`) | 6,387 no-stop V2 rows (2.9% of V2 weight) get a stop within 5 min after `t_src`. Their y24 is 1.4%, against 11.3% for the other no-stop rows. These rows are correctly counted as "no stop", so there is no look-ahead. They sit among the controls, which biases the matched difference toward zero |
| Price timing (`pricelook.py`, `mk_strict.py`) | `t_dec - t_src` runs from 1 to 60 s (median 30 s). So P_dec, used both for the hazard's `dist` and for the trigger distance, is a price up to 60 s after the record. `o_sl_before_liq` does not depend on P: it compares the trigger with the liquidation price. 243 nearest stops are crossed at P_dec but not at the open of the `t_src` minute (0.07% of weight). For a **strict variant**, `o_sl_trig_dist` and `o_sl_ratio` were recomputed at the open of the minute containing `t_src` and the models refit. Orders over A+S+T: logistic **+2.67% [+2.18, +3.12]** (claimed +2.70%), HGB **+2.01% [+1.48, +2.64]** (claimed +2.44%). AUROC 0.8937 / 0.8935. A+O HGB moved the other way (+0.6 points), so the HGB change is within its refit noise |
| Frozen orders counted as live | 111 live stop pairs (111 rows) were frozen before `t_src`, 103 of them for `LiquidatablePosition`. Counting them as live does not matter at this size |
| Trader-level window (`trader_o.py`) | The history assertion lets a previous episode end up to 60 s after the current one starts. In 3,000 sampled rows, 1 differs from a strict "ended before start" (86 earlier legs against 85). Immaterial |
| Train rows dated in the test quarter (`donors.py`) | The episode-start split puts 7,463 training rows (6.6%) on Q4 decisions. **Embargo refit** (`fit_models.py embargo`, which drops training episodes that end after 30 September, leaving 96,730 rows; results in `verify/embargo_results/`): y24 orders over A+S+T, **HGB +2.37% [+1.79, +2.86], logistic +2.89% [+2.37, +3.35]**, dAUROC +0.008 / +0.009, AUROC 0.892 / 0.893. Over the calibrated first passage: +3.4% [+2.3, +4.5] (HGB) and +4.7% [+3.5, +5.9] (logistic). The O placebo becomes -0.16% (logistic) and -0.29% (HGB) |
| Same-seed refit (`cmp.py`) | Re-running `fit_models.py` unchanged on the same rows reproduces all ten result CSVs, the test predictions and `tables.md` with a maximum absolute difference of 0 |

### 10.2 Two headline numbers recomputed with separate code

The **matched-cell risk difference** (`mh.py`) uses its own deciles, cells and Mantel-Haenszel sums, with 200 whole-trader draws (seed 7):

- Development, y24: **-0.0833 [-0.0896, -0.0757]**, with p1 = 1.22%, p0\* = 9.40% and 9,520 informative cells.
- Test only: -0.0948. Train only: -0.0725. Unweighted: -0.0875. y_ep: -0.1425.
- Within trader: **-0.0690 [-0.0809, -0.0578]**.

All of these match section 4.2. Further strata (`strat.py`, `balance.py`) leave the result in place:

- Adding opening-vs-add to the cells gives -0.084. Adding the market gives -0.083. Adding both plus the order type gives -0.084.
- Hourly cells give -0.081. 20 x 20 deciles give -0.083.
- Excluding stale or crossed stops from the exposed rows gives -0.083.
- Within cells the formula is balanced: mean p_arith is 0.205 exposed against 0.206 for the standardised control.

The **Brier skill** (`brier.py`) is computed from the saved test predictions with its own weighted Brier:

- Orders over A+S+T: **+2.44% (HGB) and +2.70% (logistic)**. The HGB interval from 200 trader draws is [+1.91, +3.01].
- Over the calibrated formula: +4.24% (HGB) and +5.21% (logistic). A+O logistic: +5.40%.
- AUROC is 0.8942 and 0.8937, against 0.8855 for A+S+T.
- On rows with a live stop: +56.3% and +59.2%. On V2 rows without one: +0.39% and +0.15%.
- Capture at 10% (`cap.py`, ranking only): 42.3% (HGB), 43.1% (logistic), 41.4% (A+S+T) and 40.3% (first passage).
- Share of test liquidations that had a stop before the level: 1.01%.

### 10.3 What to qualify

1. **The trees' smaller numbers depend on the run; the logistic numbers do not.** Under the embargo:
   - The HGB capture gain at 10% over A+S+T falls from +0.9 [+0.4, +1.6] to **+0.3 [-0.4, +1.0]** points (41.3% against 41.0%).
   - The logistic with orders still gains +1.8 [+0.6, +2.6] points over HGB A+S+T and +2.5 [+1.5, +3.6] over the first passage (42.8%).
   - The HGB episode-label gain from orders falls from +2.5% to **+0.6% [+0.0, +1.2]** for y_ep, and to +1.4% for y_half. The logistic gives +1.8% for y_ep.
   - "State + trait given orders, HGB +1.3% [+0.3, +2.2]" falls to +0.3% [-0.7, +1.2] in the strict-price variant.

   The y24 orders gain over A+S+T holds in every variant: +2.0% to +2.4% for HGB and +2.7% to +2.9% for logistic.
2. **The HGB placebo (+0.5%) appears to come from the overlap between training and test.** Under the embargo it is -0.3%.
   - Section 5.6 says the shuffle was applied separately to training and test rows. In the code it permutes within
     leverage-decile x day cells over all rows.
   - 36% of rows sit in cells that hold both periods, and 5.3% of rows receive the O block of a row from the other period.
   - Only 1.8% receive their own O block or one from the same leg.
3. **A stop cuts liquidations far more than it cuts the harm** (`mh_harm.py`, same matched cells):
   - y24: -8.3 points.
   - y_half: -10.9 points (7.8% against 18.4%).
   - Share of posted collateral destroyed: only **-5.6 points (13.6% against 18.8%)**, and -3.2 within trader.

   A stop mostly turns a liquidation into a realised stop-loss. "Cuts the liquidation rate by about 90%" must not be
   read as cutting the loss by 90%. On collateral destroyed it is about 30%.
4. **Most of the gain is one flag** (`rule.py`). A two-parameter logistic, the calibrated first passage plus "stop before
   the level", reaches AUROC 0.889 and **+2.8%** Brier skill over the calibrated formula (odds ratio 0.11). That is more
   than half of the 48-column model's +5.2%.
5. **Weighting of the full-size share in section 4.3.** "Only 18% had a stop as large as the position, against 73%" is
   unweighted, while the table above it is weighted. Weighted, the shares are 40% against 84%. The contrast stands.
