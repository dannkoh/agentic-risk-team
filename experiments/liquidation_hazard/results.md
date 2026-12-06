# Liquidation-hazard model: does trader history add to arithmetic, and is the ranking worth more than leverage?

Development period only (episodes starting 2024-07-01 .. 2024-12-31, ending by 2025-01-01): 53,701 episodes, 29,672
traders, 203,107 increase records, **198,245 risk-increasing decisions (199,850 decision-leg rows)**, 19,595 recorded GMX
liquidations on tracked legs. Built on the real-collateral engine's parsed records, per-leg ledger and holding-cost
calibration (`../real_collateral/work`, read only) and Binance minute closes. No 2025+ data was read. Everything here is
reproducible from this folder (section 7).

## 1. Question

The pivot makes the venue liquidating a leg the risk event. At each risk-increasing decision the risk team must judge, from
what is known at that minute, how likely the leg is to be liquidated. The arithmetic of the leg (size, collateral,
distance to the liquidation price in units of the asset's volatility) is available to any rule; the students' own method
adds (S) the state of the order and account and (T) a memory of the trader's own earlier episodes. This experiment asks:

1. How well does arithmetic alone predict a recorded liquidation of the leg within 24 h, and within the episode?
2. Does the trader's history add to arithmetic + state, by how much, and does the gain survive a placebo (traits
   shuffled across traders) and an embargo (training episodes that run past the split dropped)?
3. **Static decision value:** at a fixed clipping budget (5 / 10 / 20% of decisions, and of increase notional), how many
   of the subsequently-liquidated legs and how much of their collateral does each ranking catch, against leverage alone,
   distance/sigma alone, random and perfect foresight?

## 2. Definitions and every assumption

**Row.** One risk-increasing decision on one leg: one trader's increase orders on one GMX position (the engine's
`leg_id`) in one decision minute `t_dec` (the fill minute, as in the shared engine). 1.6% of rows come from decisions that
touch two legs in the same minute (each leg is a row); 1.4% collapse two or more increases on the same leg in one minute
to the state after the last (notional summed). The 115 carry-in legs the engine ignores have no rows. Features describe
the leg *after* the order, at the Binance open of `t_dec` (the fill price); volatility uses closes up to the minute before.

**A — arithmetic of the leg after the order** (`build_rows.py`, `hazard_model.arithmetic`):
- `S` size (USD), `coll` collateral in the position after the order (USD, the record's post-collateral at the record's
  collateral price), `C` posted collateral of the leg so far: all wallet inflows into the leg within the episode (the
  ledger's wallet-in plus revealed top-ups; a negative wallet-in, a withdrawal made with an increase, does not reduce C),
  seeded with the collateral already in the position at the leg's first in-episode record (849 rows, 0.4%, are "hidden
  carry-in" legs whose first record is an increase on an open position; the ledger treats them as fresh, see the
  real-collateral verification 10.4). `lev = S/C`.
- `remaining = coll + side x S x (P/E - 1) - closing fee` (7 bp of S on V2, 10 bp on V1; E = average entry after the
  order, P = the minute open); `buffer = remaining / C` (0.999 for a fresh leg, since fees are paid), `rem_S = remaining/S`.
- `dist` = adverse price move, as a fraction of P, that puts `remaining` at the venue minimum (V2: max(0.5% x S, $1); V1:
  collateral - loss - fees < $5, the rules validated in the real-collateral experiment), with no accrued holding cost.
  105 rows (0.05%) are already past it (`dist <= 0`).
- `sigma_day` = EWMA standard deviation of minute log close returns, 60-minute half-life, through minute k-1, x sqrt(1440).
  `dist_sigma = dist / sigma_day`. **Arithmetic score** `p_arith = 2 Phi(-dist_sigma)`: the probability that a zero-drift
  Gaussian price touches the liquidation level within 24 h if the leg is held unchanged (1 when dist <= 0; floored at 1e-6).
- `fee_rate` = this order's charges / notional (GMX's position + borrowing + funding charges at the increase; clipped at
  2%), `fee_close_rate` (7 / 10 bp), `hold_rate_day` = holding cost per day as a fraction of size from the real-collateral
  calibration curve over the previous 24 h (V2 per market and side; V1 per collateral token), `order_notional`, `order/S`.

**S — state:** asset, side, protocol, order kind (V2 market / limit / V1), collateral kind (stablecoin or not), UTC hour
and weekday, legs open in the account after the decision and the collateral held in them (and this leg's share), whether
the order adds to an open leg, the leg's unrealised return before the order `side x (P / previous entry - 1)` (0 for a
fresh leg), earlier increases on the leg in the episode, hours since the episode started and since the leg opened, legs
touched by the decision.

**T — trader trait,** from the trader's development episodes that ended before this episode started (asserted: no
earlier episode ends after the next starts; cold on 1 July, so the first development episode has no history and all
trait features are missing): number of earlier episodes, share with a recorded liquidation, share that destroyed >= 50% of
posted collateral, median of the earlier episodes' median decision leverage S/C, median posted collateral, share of adds
that went into a losing leg, adds per episode, episodes per week since the first development episode (min 1 week), hours
since the previous episode ended. 63% of weighted test decisions have history (74.5% unweighted).

**Labels (as traded, from the leg ledger).** `y24`: GMX records a liquidation of the leg within 24 h of the decision
record's source time (primary). `y_ep`: within the episode. `y_half`: the leg destroys >= 50% of its posted collateral by
episode end (`destroyed / in_usd` from the ledger, V2 remainder returned). Check label `y_sim24`: the as-traded simulated
liquidation minute (`sim_venue_hl`, minute adverse extreme) falls within 24 h. Labels are what happened with the trader's
later orders applied as recorded; they are not "would be liquidated if held frozen".

**Split, weights, intervals.** Train: episodes starting 2024-07-01 .. 2024-09-30 (113,818 rows, 23,344 traders; 20% of
training traders, seed 5, held out for model selection, then refit on all training rows). Test: 2024-10-01 .. 2024-12-31
(86,032 rows, 9,176 traders). Embargo variant: training episodes ending after 2024-09-30 dropped (17,088 rows, 15%).
Weights: each trader counts at most 10 decisions per period, w = min(1, 10 / decisions in the period), split across the
legs of a multi-leg decision (weighted decisions: 50,434 train, 35,056 test). Intervals: 200 bootstrap draws that resample
whole test traders (seed 0), paired across models and rankings; the point estimate uses the full test set.

**Models.** L2 logistic regression (numerics clipped at the training 0.5 / 99.5 percentiles and standardized, missing
values set to 0 with an indicator per column, one-hot hour / weekday / order kind; C in {0.01, 0.1, 1, 10} chosen on the
validation traders) and `HistGradientBoostingClassifier` (learning rate 0.05, 15 leaves, min 100 samples per leaf, L2 1.0,
native categoricals; iterations up to 600 chosen on the validation traders: 490-600 were chosen, the cap binds for
`y_half`). Nested sets A (14 columns), A+S (30), A+S+T (39). Arithmetic baselines: the raw `p_arith` and the
**calibrated arithmetic score** (a one-variable logistic on logit `p_arith` fitted on the training rows), which is the fair
reference since the raw probability assumes the leg is held for 24 h.

**Metrics** (weighted, test rows): AUROC, log loss, Brier; paired differences and Brier skill 1 - Brier(A)/Brier(B).
Subsets: all; **in band** = decisions whose `p_arith` lies in [1%, 30%] (19,741 rows, 22.9% of test rows, 21.7% weighted,
4.7% liquidated, holding 7.4% of the y24 positives); with / without history. Calibration: 10 equal-weight bins, ECE,
logit slope and intercept of y on logit p fitted on the test rows. Permutation importance: increase in weighted log loss
when a group (A, S, T) or a single column is permuted on the test rows (5 and 3 repeats). **Placebo:** within each period
every trader is mapped to a random other trader and takes that trader's trait rows (so the trait block keeps its marginal
distribution and missingness but is unrelated to the row's trader); A+S+T is refit on the shuffled training rows and
scored on the shuffled test rows against the true A+S.

**Static decision value** (test rows, no replay). Rank decisions by a score; clip the top share b of weighted decisions
(or of weighted increase notional), b in {5, 10, 20}%; report the share of weighted y24-positive decisions, of weighted
y_ep-positive decisions, of liquidated legs (a leg counts when any of its decisions is clipped; leg weight = its first
decision's weight), of liquidated-leg collateral (the leg's collateral at the recorded liquidation, y_ep legs) and of
destroyed collateral on liquidated legs that fall in the clipped set, plus the share of increase notional (or decisions)
clipped. Scores: HGB and logistic A+S+T, HGB A+S, HGB A, leverage S/C (highest first), distance/sigma (closest first; the
same ranking as `p_arith`), random (seed 7), and the oracle (y24, ties by liquidated collateral). Assumptions: a clipped
decision is prevented and nothing else changes; the trader does not react; later recorded orders are applied as recorded.

## 3. Sanity checks (`sanity.py`, `results/sanity.json`)

| Check | Result |
|---|---|
| Posted collateral / collateral destroyed as traded, trader-capped (real-collateral: $872.5M / $85.415M) | **$872.53M / $85.415M** |
| Episodes with a recorded liquidation (briefing 18.6%) | **18.6%** (19,595 liquidated tracked legs, all with a decision row) |
| Increase records covered by rows | 203,107 of 203,107 |
| Decision leverage S/C quantiles 10 / 25 / 50 / 75 / 90 / 99% (briefing order leverage 2.0 / 6.1 / 17.8 / 30.5 / 50 / 99.6) | 2.0 / 5.3 / 15.9 / 46.7 / 82.7 / 95.3 (S / current collateral: 2.0 / 6.0 / 18.0 / 49.9 / 91.2 / 99.8) |
| Trait episodes ending after the next starts | 0 |
| Weighted label rates y24 / y_ep / y_half / y_sim24, all rows | 9.8% / 14.8% / 17.2% / 11.0% (train y24 8.0%, test 12.4%: Q4 liquidated more) |
| y24 against the simulated label | 93.2% of recorded-within-24 h rows also simulate within 24 h; 82.6% of simulated-within-24 h rows are recorded within 24 h (4,604 simulated-only rows: false or late simulations, cf. the 2.4% false-liquidation rate) |
| Hours from decision to recorded liquidation, y24 rows: 10 / 25 / 50 / 75 / 90% | 0.15 / 0.5 / 2.1 / 6.7 / 14.3 h |
| `hazard_model.arithmetic()` against the stored row features; dict and DataFrame paths of `predict()` | identical |

## 4. Results

### 4.1 Primary label: recorded liquidation of the leg within 24 h (test, weighted prevalence 12.4%)

| Features | Model | AUROC [95% CI] | Log loss [CI] | Brier [CI] |
|---|---|---|---|---|
| raw arithmetic score 2 Phi(-d/sigma) | formula, no fitting | 0.879 [0.873, 0.884] | 0.3991 [0.3859, 0.4115] | 0.1340 [0.1296, 0.1382] |
| calibrated arithmetic score | logistic (1 input) | 0.879 [0.873, 0.884] | 0.2612 [0.2525, 0.2698] | 0.0825 [0.0793, 0.0855] |
| A | logistic | 0.882 [0.877, 0.887] | 0.2562 [0.2482, 0.2638] | 0.0810 [0.0783, 0.0838] |
| A | HGB | 0.874 [0.869, 0.880] | 0.2663 [0.2570, 0.2753] | 0.0839 [0.0808, 0.0868] |
| A+S | logistic | 0.880 [0.876, 0.885] | 0.2576 [0.2491, 0.2663] | 0.0817 [0.0789, 0.0847] |
| A+S | HGB | 0.881 [0.876, 0.886] | 0.2622 [0.2525, 0.2714] | 0.0828 [0.0795, 0.0859] |
| A+S+T | logistic | 0.885 [0.880, 0.890] | 0.2537 [0.2452, 0.2620] | 0.0804 [0.0773, 0.0831] |
| **A+S+T** | **HGB** | **0.885 [0.881, 0.890]** | **0.2570 [0.2476, 0.2656]** | **0.0810 [0.0779, 0.0840]** |

Against the simulated 24 h label (`y_sim24`, prevalence 13.6%) the same models score 0.879 (calibrated arithmetic), 0.872
(A HGB), 0.883 (A+S+T HGB), 0.884 (A+S+T logistic): the recorded and simulated events are the same phenomenon.

**Paired gains (y24, all test rows; Brier skill = 1 - Brier(A)/Brier(B)):**

| Comparison | dAUROC [CI] | dLog loss [CI] | Brier skill [CI] |
|---|---|---|---|
| A (logistic) over the calibrated arithmetic score | +0.0032 [+0.0015, +0.0050] | -0.0050 [-0.0068, -0.0030] | +1.8% [+1.0%, +2.6%] |
| A (HGB) over the calibrated arithmetic score | -0.0044 [-0.0072, -0.0018] | +0.0051 [+0.0020, +0.0075] | -1.7% [-2.8%, -0.6%] |
| state: A+S over A, HGB | +0.0067 [+0.0043, +0.0084] | -0.0041 [-0.0060, -0.0018] | +1.4% [+0.4%, +2.2%] |
| state: A+S over A, logistic | -0.0015 [-0.0029, +0.0000] | +0.0013 [+0.0001, +0.0026] | -0.8% [-1.4%, -0.3%] |
| **trait: A+S+T over A+S, HGB** | **+0.0046 [+0.0032, +0.0060]** | **-0.0052 [-0.0066, -0.0036]** | **+2.2% [+1.5%, +2.8%]** |
| trait: A+S+T over A+S, logistic | +0.0047 [+0.0035, +0.0059] | -0.0038 [-0.0051, -0.0027] | +1.6% [+1.0%, +2.2%] |
| state + trait: A+S+T over A, HGB | +0.0113 [+0.0089, +0.0131] | -0.0093 [-0.0114, -0.0067] | +3.5% [+2.5%, +4.4%] |
| state + trait: A+S+T over A, logistic | +0.0032 [+0.0015, +0.0050] | -0.0025 [-0.0042, -0.0008] | +0.8% [+0.0%, +1.6%] |
| **full model (HGB A+S+T) over the calibrated arithmetic score** | **+0.0069 [+0.0045, +0.0097]** | **-0.0042 [-0.0071, -0.0019]** | **+1.8% [+0.8%, +2.8%]** |
| full model over the raw arithmetic score | +0.0069 [+0.0045, +0.0097] | -0.1421 [-0.1512, -0.1343] | +39.6% [+37.7%, +41.3%] |
| HGB over logistic, A+S+T | +0.0005 [-0.0019, +0.0027] | +0.0033 [+0.0008, +0.0057] | -0.8% [-1.9%, +0.2%] |

Where the trait can act (rows with history, 64,082 rows, 63% of weighted test decisions): A+S+T HGB 0.891 [0.884, 0.896]
against A+S HGB 0.884 and the calibrated arithmetic 0.880; trait skill +2.9% [+1.9%, +3.8%] (HGB), +2.6% [+1.6%, +3.6%]
(logistic); the full model over the calibrated arithmetic +3.6% [+2.3%, +5.0%], dAUROC +0.0102 [+0.0077, +0.0135]. Without
history (21,950 rows) the three HGB sets score 0.876 / 0.876 / 0.870 (A+S+T / A+S / A): the trait adds nothing, as it must.

The +39.6% "skill" over the raw formula is calibration in the large: the raw first-passage probability averages 0.269
against a realised 0.124 (traders close or reduce most positions before the barrier), so a one-parameter recalibration
removes almost all of it. The raw formula's ranking (AUROC 0.879, no parameters) is the honest arithmetic baseline.

### 4.2 Episode-level labels (test, HGB; weighted prevalence 17.2% / 19.7%)

| Label | Calibrated arithmetic | A | A+S | A+S+T | trait over A+S: Brier skill [CI], dAUROC [CI] | all rows with history: trait skill |
|---|---|---|---|---|---|---|
| y_ep liquidated within the episode | 0.795 [0.786, 0.803] | 0.785 [0.777, 0.792] | 0.795 [0.788, 0.801] | **0.809 [0.800, 0.816]** | **+3.3% [+2.5%, +4.1%]**, +0.0139 [+0.0103, +0.0181] | +6.7% [+5.5%, +8.0%], dAUROC +0.027 |
| y_half >= 50% of the leg's collateral destroyed | 0.782 [0.773, 0.790] | 0.761 [0.752, 0.769] | 0.774 [0.768, 0.781] | **0.787 [0.780, 0.794]** | **+2.8% [+2.1%, +3.5%]**, +0.0128 [+0.0089, +0.0166] | +6.4% [+5.4%, +7.8%], dAUROC +0.029 |

Full model over the calibrated arithmetic score: y_ep +3.5% [+2.4%, +4.8%] (dAUROC +0.0138), y_half +1.2% [+0.1%,
+2.1%] (dAUROC +0.0055). Over the whole episode the trait matters relatively more than at 24 h (importance below). The
linear A and A+S models are *worse* than the one-variable arithmetic score on these labels (A logistic Brier skill -12.5%
on y_ep, -14.6% on y_half; validation log loss in Q3 was better, so this is the Q3 -> Q4 regime shift breaking a linear
extrapolation); the HGB on A matches the arithmetic score. The logistic A+S+T is well behind the HGB here (-10.3% skill).

### 4.3 In band: decisions whose arithmetic probability is 1-30% (19,741 test rows, prevalence 4.7%)

| Score | AUROC [CI] | Brier [CI] |
|---|---|---|
| calibrated arithmetic | 0.662 [0.636, 0.687] | 0.0449 [0.0413, 0.0491] |
| A, logistic / HGB | 0.700 [0.676, 0.723] / 0.706 [0.687, 0.728] | 0.0447 / 0.0450 |
| A+S HGB | 0.743 [0.722, 0.761] | 0.0456 [0.0419, 0.0499] |
| A+S+T HGB | **0.748 [0.727, 0.768]** | 0.0452 [0.0416, 0.0494] |

Paired: A+S+T HGB over the calibrated arithmetic dAUROC +0.086 [+0.053, +0.116] but Brier skill -0.8% [-2.5%, +0.7%];
over A (HGB) dAUROC +0.042 [+0.020, +0.061], skill -0.5% [-2.2%, +1.0%]; trait over A+S: dAUROC +0.005 [-0.003, +0.014],
skill +0.7% [-0.5%, +1.8%]. In the band the learned models rank the few liquidations better (state features, mostly) but
the probabilities are not more accurate than a recalibrated arithmetic score; the trait's in-band contribution is not
distinguishable from zero.

### 4.4 Calibration (y24, test)

| Score | ECE (10 bins) | Logit slope | Intercept | Mean predicted | Base rate |
|---|---|---|---|---|---|
| raw arithmetic | 0.149 | 0.59 | -1.45 | 0.269 | 0.124 |
| calibrated arithmetic | 0.020 | 1.17 | +0.33 | 0.114 | 0.124 |
| A HGB | 0.021 | 0.78 | -0.10 | 0.111 | 0.124 |
| A+S+T logistic | **0.010** | 0.96 | -0.11 | 0.129 | 0.124 |
| A+S+T HGB | 0.020 | 0.79 | -0.06 | 0.110 | 0.124 |

The test base rate (12.4%) is 1.5x the training base rate (8.0%); the HGB models under-predict in every bin (mean 0.110),
the logistic A+S+T is the best calibrated. Bins of the HGB A+S+T (predicted -> observed): 0.0001 -> 0.001, 0.0003 -> 0.001,
0.0009 -> 0.002, 0.003 -> 0.007, 0.008 -> 0.019, 0.025 -> 0.047, 0.068 -> 0.112, 0.155 -> 0.211, 0.298 -> 0.323, 0.544 ->
0.512 (`results/calibration_bins.csv`). Any gamma threshold on these probabilities should be set after a one-parameter
recalibration on recent data, or use the logistic version.

### 4.5 Permutation importance (HGB A+S+T, test rows, increase in weighted log loss)

| Label | A (arithmetic) | S (state) | T (trait) |
|---|---|---|---|
| y24 | 0.344 | 0.016 | 0.010 |
| y_ep | 0.189 | 0.020 | 0.024 |
| y_half | 0.202 | 0.023 | 0.018 |

Single columns, y24: `log_dist_sigma` 0.093, `log_rem_S` 0.064, `log_dist` 0.014, `order_kind` 0.005, **`t_share_liq`
0.004** (5th of 39), `weekday` 0.003, `logit_p_arith` 0.003, `log_lev` 0.003, `log_acct_coll` 0.002, hours in episode /
since the leg opened 0.002 each, **`t_share_half` 0.002**; the other trait columns are below 0.001 (`log1p_t_n_prev` 0.0008,
adds per episode 0.0003, episodes per week 0.0002, adds into losing legs 0.0001, hours since the previous episode, median
posted collateral and median leverage at or below 0). The trait that carries the signal is the trader's own liquidation
record; cadence, size and leverage habits add nothing once the leg's arithmetic is known. Descriptively, among test
decisions with history the 24 h liquidation rate rises from 5.0% (no earlier episode liquidated) to 7.0% / 15.7% / 24.5% /
33.0% (share of earlier episodes liquidated 0-25 / 25-50 / 50-75 / 75-100%), but those traders also run median leverage
9.9x -> 16x -> 27x -> 37x -> 49x and mean `p_arith` 0.15 -> 0.52: most of the trait's raw signal is arithmetic.

### 4.6 Placebo: trait columns shuffled across traders (Brier skill of A+S+T over A+S)

| Label | Model | True trait [CI] | Shuffled trait [CI] | dAUROC true / shuffled |
|---|---|---|---|---|
| y24 | HGB | +2.2% [+1.5%, +2.8%] | -0.5% [-0.9%, -0.2%] | +0.0046 / -0.0011 |
| y24 | logistic | +1.6% [+1.0%, +2.2%] | -1.2% [-1.6%, -0.7%] | +0.0047 / -0.0025 |
| y24, rows with history | HGB | +2.9% [+1.9%, +3.8%] | -0.5% [-1.0%, -0.1%] | +0.0069 / -0.0010 |
| y_ep | HGB | +3.3% [+2.5%, +4.1%] | -0.2% [-0.5%, +0.1%] | +0.0139 / -0.0005 |
| y_ep, rows with history | HGB | +6.7% [+5.5%, +8.0%] | -0.3% [-0.6%, +0.1%] | +0.0273 / -0.0004 |
| y_half | HGB | +2.8% [+2.1%, +3.5%] | -0.0% [-0.4%, +0.3%] | +0.0128 / -0.0008 |
| y_half | logistic | +2.2% [+1.7%, +2.8%] | -1.4% [-1.7%, -1.1%] | +0.0116 / -0.0020 |

Shuffled traits never help and slightly hurt (noise columns); the true traits' gain is not an artefact of extra columns
or of the trait block's distribution.

### 4.7 Embargo (training episodes ending after 2024-09-30 dropped: 96,730 training rows, 22,818 traders)

y24, HGB A+S+T: AUROC 0.884 [0.879, 0.888], Brier 0.0816 [0.0786, 0.0847]. Trait over A+S: +1.6% [+1.0%, +2.3%] (dAUROC
+0.0047 [+0.0035, +0.0062]); rows with history +2.6% [+1.6%, +3.6%]; state + trait over A +2.1% [+1.0%, +3.0%]; full model
over the calibrated arithmetic +1.1% [-0.1%, +2.3%] (dAUROC +0.0051 [+0.0024, +0.0078]). Placebo under embargo: -0.6%
[-1.1%, -0.0%]. y_ep trait skill +2.6% [+1.7%, +3.4%] (rows with history +7.7%), y_half +3.2% [+2.5%, +4.0%]. The trait
gain holds; the full model's Brier advantage over the arithmetic score thins to the edge of significance when 15% of the
training rows are removed (`results/tables_embargo.md`).

### 4.8 Static decision value (test rows; budget = share of weighted decisions clipped)

| Budget | Score | y24 decisions caught [CI] | y_ep decisions | Liquidated legs | Liquidated-leg collateral [CI] | Increase notional clipped |
|---|---|---|---|---|---|---|
| 5% | HGB A+S+T | **23.1% [22.0%, 24.5%]** | 17.3% | 20.6% | 6.5% [4.0%, 10.1%] | 4.5% |
| 5% | logistic A+S+T | 22.9% [21.7%, 24.0%] | 17.3% | 19.6% | 8.3% [5.5%, 11.4%] | 4.5% |
| 5% | HGB A | 21.7% [20.7%, 23.0%] | 16.0% | 19.0% | 7.2% [4.4%, 10.1%] | 5.3% |
| 5% | distance/sigma | 22.7% [21.5%, 23.8%] | 16.6% | 20.0% | 10.0% [6.0%, 15.2%] | 8.9% |
| 5% | leverage S/C | 20.1% [18.9%, 21.4%] | 14.8% | 18.1% | 5.7% [2.8%, 10.4%] | 5.5% |
| 5% | random | 5.0% [4.5%, 5.5%] | 5.0% | 6.4% | 5.7% [3.9%, 9.1%] | 4.6% |
| 5% | oracle (y24) | 40.5% [38.7%, 42.5%] | 29.0% | 27.0% | 51.6% [43.6%, 61.0%] | 10.6% |
| 10% | HGB A+S+T | **41.4% [40.0%, 43.2%]** | 31.2% | 35.8% | 12.1% [8.8%, 16.0%] | 8.8% |
| 10% | logistic A+S+T | 41.6% [40.0%, 43.1%] | 31.6% | 35.0% | 13.9% [11.2%, 18.7%] | 9.9% |
| 10% | HGB A | 39.1% [37.6%, 40.7%] | 29.2% | 33.5% | 14.6% [10.6%, 18.0%] | 9.5% |
| 10% | distance/sigma | 40.3% [38.7%, 41.9%] | 29.9% | 34.6% | 15.1% [11.1%, 21.6%] | 15.3% |
| 10% | leverage S/C | 38.6% [37.2%, 40.1%] | 28.5% | 34.2% | 11.2% [7.1%, 16.4%] | 12.4% |
| 10% | random | 10.0% [9.3%, 10.7%] | 10.1% | 12.6% | 10.1% [7.4%, 14.0%] | 9.4% |
| 10% | oracle (y24) | 81.0% [77.5%, 85.0%] | 58.1% | 59.9% | 52.6% [44.4%, 62.1%] | 11.0% |
| 20% | HGB A+S+T | **67.6% [66.1%, 69.1%]** | 52.6% | 57.6% | 26.4% [21.3%, 33.6%] | 18.3% |
| 20% | logistic A+S+T | 67.5% [66.2%, 69.4%] | 52.6% | 56.5% | 30.5% [24.2%, 36.7%] | 21.0% |
| 20% | HGB A | 64.8% [63.4%, 66.5%] | 50.1% | 55.0% | 29.3% [22.7%, 36.0%] | 18.7% |
| 20% | distance/sigma | 65.6% [64.1%, 67.2%] | 49.8% | 54.5% | 28.6% [22.8%, 35.8%] | 26.3% |
| 20% | leverage S/C | 63.3% [61.7%, 64.9%] | 48.1% | 54.8% | 21.4% [15.5%, 27.9%] | 25.5% |
| 20% | random | 20.6% [19.6%, 21.6%] | 20.7% | 25.0% | 19.5% [16.1%, 23.6%] | 21.3% |
| 20% | oracle (y24) | 100% | 74.4% | 79.4% | 58.6% [52.2%, 66.0%] | 18.8% |

Paired differences in y24 decisions caught (points of the total; same draws):

| Budget | HGB A+S+T - leverage | HGB A+S+T - distance/sigma | HGB A+S+T - HGB A | distance/sigma - leverage |
|---|---|---|---|---|
| 5% | +3.0 [+1.9, +4.1] | +0.4 [-0.3, +1.3] | +1.4 [+0.6, +2.2] | +2.6 [+1.6, +3.6] |
| 10% | +2.8 [+1.7, +3.9] | +1.1 [-0.0, +2.2] | +2.4 [+1.5, +3.4] | +1.7 [+0.7, +2.5] |
| 20% | +4.3 [+3.0, +5.7] | +2.0 [+0.9, +3.0] | +2.8 [+1.9, +3.8] | +2.3 [+1.2, +3.5] |

In liquidated-leg collateral (USD) the full model is *behind* the distance/sigma ranking (-3.6 [-7.8, -0.7], -3.1 [-5.9,
-0.9], -2.1 [-4.6, +0.4] points at 5 / 10 / 20%) and no ranking is far from random below a 20% budget: the USD sits on a
few large legs, and the model (trained on trader-capped decision counts) favours small orders. That shows in the
interference column: at the same 10% of decisions the model clips 8.8% of increase notional, leverage 12.4%, distance/sigma
15.3%.

**Budget on increase notional instead** (share of weighted notional clipped; heavy-tailed, wide intervals):

| Budget | HGB A+S+T | HGB A | logistic A+S+T | distance/sigma | leverage S/C | random |
|---|---|---|---|---|---|---|
| 5% | 25.5% [16.2%, 38.4%] | 20.6% [10.4%, 31.9%] | 25.1% [14.5%, 37.5%] | 12.3% [6.7%, 23.2%] | 16.9% [15.3%, 23.4%] | 5.4% [4.5%, 6.6%] |
| 10% | **45.7% [31.7%, 57.8%]** | 42.4% [26.6%, 55.2%] | 41.8% [31.0%, 52.8%] | 27.0% [16.4%, 39.0%] | 33.1% [26.7%, 41.7%] | 10.9% [9.3%, 12.4%] |
| 20% | **70.2% [62.5%, 79.7%]** | 68.3% [60.7%, 79.0%] | 66.1% [54.9%, 76.0%] | 52.9% [40.9%, 64.3%] | 52.6% [44.0%, 65.2%] | 19.8% [17.6%, 22.2%] |

Paired, y24 caught, HGB A+S+T minus leverage: +8.6 [-3.5, +19.5], +12.6 [+1.6, +19.6], +17.7 [+12.3, +21.4] points; minus
distance/sigma: +13.3 [+6.2, +21.1], +18.7 [+11.2, +27.6], +17.3 [+13.3, +23.7]; minus HGB A: +4.9 [-3.9, +14.0], +3.3
[-4.0, +11.7], +1.9 [-1.6, +5.9] (not significant). Liquidated-leg collateral caught at 10% of notional: model 15.0%
[10.1%, 19.8%], HGB A 15.3%, distance/sigma 11.1%, leverage 9.8%, random 10.7% (model minus leverage +5.2 [+1.0, +9.8]).
The oracle is defined for the decision budget (it ranks positives by liquidated collateral, so under a notional budget it
spends the budget on a few large legs; ignore its notional rows).

## 5. What this decides

1. **Arithmetic is most of the predictability.** The zero-drift first-passage probability of the leg's own liquidation
   level, computed from size, collateral, entry and a 60-minute EWMA volatility with no fitted parameter, ranks 24 h
   liquidations at AUROC 0.879 [0.873, 0.884]; distance in volatility units and remaining/size carry 35x the permutation
   importance of the trait group and 22x that of the state group. Its probabilities need one recalibration (it assumes
   the leg is held; traders close most positions first).
2. **Trader history adds to arithmetic, by a small but robust amount at 24 h and a larger one over the episode.** Over
   arithmetic + state the trait gives Brier skill +2.2% [+1.5%, +2.8%] (HGB) / +1.6% [+1.0%, +2.2%] (logistic) and
   +0.005 AUROC for `y24`; +2.9% [+1.9%, +3.8%] where history exists (63% of weighted decisions); +1.6% [+1.0%, +2.3%]
   under the embargo; the shuffled-trait placebo is -0.5% [-0.9%, -0.2%]. For liquidation within the episode the trait is
   worth +3.3% [+2.5%, +4.1%] skill and +0.014 AUROC (+6.7% and +0.027 with history), for losing half the leg's
   collateral +2.8% [+2.1%, +3.5%]. The signal is the trader's own liquidation record (`t_share_liq`, `t_share_half`);
   leverage, size and cadence habits add nothing beyond the leg's arithmetic. The whole learned model beats the calibrated
   arithmetic score by +1.8% [+0.8%, +2.8%] Brier skill and +0.007 AUROC (embargo: +1.1% [-0.1%, +2.3%], +0.005). In the
   1-30% band the model ranks better (+0.086 AUROC) but is not more accurate in probability (-0.8% [-2.5%, +0.7%]).
3. **At a fixed budget the ranking is worth more than leverage alone, modestly, and most of that is arithmetic.**
   Clipping 10% of decisions, the model catches 41.4% [40.0%, 43.2%] of decisions whose leg is liquidated within 24 h,
   leverage alone 38.6% (+2.8 [+1.7, +3.9] points), distance/sigma 40.3% (+1.1 [-0.0, +2.2]), random 10%, perfect
   foresight 81%; at 20%: 67.6% vs 63.3% (+4.3 [+3.0, +5.7]) vs 65.6% (+2.0 [+0.9, +3.0]). In USD of liquidated collateral
   no ranking beats random by much below a 20% budget and the model trails distance/sigma. Measured in notional removed
   the model interferes least (8.8% of increase notional at 10% of decisions against 12.4% / 15.3%), and at a 10% notional
   budget it catches 45.7% [31.7%, 57.8%] of 24 h liquidations against 33.1% for leverage (+12.6 [+1.6, +19.6]) and 27.0%
   for distance/sigma (+18.7 [+11.2, +27.6]) because it concentrates on small, high-leverage orders.
4. **For the paper:** the honest baseline for the pre-trade gate is the arithmetic first-passage score (a rule), recalibrated;
   the students' hazard model with trader memory is a measured, modest improvement on it (AUROC 0.885 vs 0.879, +2% skill,
   +1-3 points of liquidations caught at 10-20% of orders cut), and the memory component is real but second-order at 24 h
   and more useful for episode-level harm. Whether the gain is worth a learned component is a design choice; the data do
   not support claiming the model is what prevents liquidations. The next step is the replay (learned-policy agent): size
   or refuse at the decision with `HazardModel.predict`, re-simulate liquidations, and report collateral destroyed and
   liquidations avoided against the arithmetic gate at matched interference.

## 6. Caveats

- **Static, not a replay.** Capture shares assume a clipped decision is prevented and nothing else changes; the trader
  does not react; later recorded orders are applied as recorded; refusing an add does not change the leg's later path.
- **Labels are as traded.** `y24` means the trader let the leg be liquidated within 24 h given everything they did
  afterwards (adds, partial closes, top-ups); it is not the frozen-book event the arithmetic score models. 93% of `y24`
  rows also show a simulated liquidation; against the simulated label the models score the same.
- **Regime shift.** The test quarter liquidates 1.5x more often than the training quarter (12.4% vs 8.0% of weighted
  decisions). HGB under-predicts by 1.3 points on average (slope 0.79); the logistic A+S+T is calibrated (ECE 0.010).
  The linear arithmetic-only models break on episode-level labels across the shift; the trees do not.
- **Weights count decisions, not dollars.** USD measures are heavy-tailed and dominated by a few legs; the model's
  advantage is in counts and vanishes or reverses in liquidated collateral. A dollar-weighted or size-aware objective would
  rank differently and was not fitted.
- The model learned that small orders are liquidated more; at a notional budget this lowers interference per dollar but
  concentrates refusals on small retail orders, a mandate question rather than a modelling one.
- Hidden carry-in legs (849 rows) have C seeded with the collateral already in the position; V2 non-stable collateral is
  valued at the record's own collateral price (exact at the decision minute); `remaining` and `dist` ignore holding cost
  accrued at the decision (zero at a record); the holding-cost rate feature comes from the in-sample market-level
  calibration curves; 105 rows are already liquidatable (`p_arith` = 1).
- The HGB iteration cap (600) binds for `y_half` (590-600 chosen everywhere); a little untapped gain is possible.
  Hyperparameters were fixed, not searched. Trader cap weights were not recomputed for the embargo subset.
- Development period only (H2 2024, BTC +50%); no sealed-period test; the trait is cold on 1 July, so a trader's
  2021-2024 H1 history is unused, and 37% of weighted test decisions have no history at all.
- Two legs touched in one minute are two rows sharing one decision's weight; the budget tables count rows ("decisions")
  with those weights.

## 7. Files and how to use the model

- `build_rows.py` -> `work/rows.parquet` (all columns: raw features, labels, weights, `period`, `embargo_ok`,
  `decision_id`, `trader`), `work/rows_train.parquet`, `work/rows_test.parquet`, `work/episode_traits.parquet`.
- `hazard_model.py` — feature definitions (`ARITH_RAW`, `STATE_RAW`, `TRAIT_RAW`; model columns `A_COLS`, `S_COLS`,
  `T_COLS`, `SETS`), `transform(raw)`, `arithmetic(S, coll, C, E, P, side, protocol, sigma_min, order_notional,
  order_fee, hold_rate_day)` for a leg state inside the engine, and `HazardModel(path).predict(raw, features='A+S+T',
  model='hgb', target='y24')` returning a probability (dict -> float; list / DataFrame -> array). Missing state or trait
  inputs are NaN and handled (HGB natively; logistic through missing indicators).
- `fit_models.py [embargo] [smoke]` -> `work/models.pkl` (`{'models': {(target, set, model): fitted}, ...}`; logistic
  entries carry their standardization), `work/preds_test.parquet` (every test row's predictions under every model),
  `results/*.csv`, `results/tables.md`; `_embargo` variants. `capture_extra.py` -> `results/capture_vs_distance.csv`.
- `sanity.py` -> `results/sanity.json`; `make_paper.py` -> `paper.json`; `feature_spec.json` documents every model column.
- Re-run (from this folder, `python3 -B`, `OMP_NUM_THREADS=2`): `build_rows.py` (~2 min),
  `fit_models.py` (~4.5 min), `fit_models.py embargo`, `capture_extra.py`, `sanity.py`, `make_paper.py`.

## 8. Verification (adversarial verifier, 2026-10-22)

Everything below was done without editing the builder's scripts or outputs. Copies of `build_rows.py` and `fit_models.py`
with their output paths redirected live in `verify/` (`build_rows_verify.py`, `fit_models_verify.py`); the independent
checks are `verify/check_headline.py`, `verify/check_labels_arith.py`, `verify/check_ci_leak.py`,
`verify/check_fair_baseline.py`; the one corrected table comes from `capture_fixed.py` (section 8.4). Rules kept: one
process per job, one BLAS thread each, development data only.

### 8.1 Re-runs with the builder's seeds

- `build_rows_verify.py 10` (10 shards, 15,863 rows): every column identical to the builder's rows for the same accounts
  (accounts never span shards, so weights and traits are unaffected by the shard subset). `build_rows_verify.py` on all
  107 shards: `rows.parquet` (199,850 rows, 124 columns) and `episode_traits.parquet` identical to the builder's, column
  for column, at 1e-12.
- `fit_models_verify.py` (full, same seeds, reading the builder's `rows.parquet`): `scores.csv`, `gains.csv`,
  `calibration.csv`, `calibration_bins.csv`, `importance.csv`, `placebo.csv` are bit-identical to the builder's (maximum
  absolute difference 0 on every numeric column, text columns identical); so are `fits.csv`, `preds_test.parquet` (every
  model column) and `feature_spec.json`. `capture.csv` / `capture_diffs.csv`: all 48 / 84 rows the current script produces
  are bit-identical; the builder's files carry 6 / 18 extra rows for a ranking named `arithmetic p (first passage)` that
  the script version which ran still had and the saved version no longer has; those rows equal its distance/sigma rows
  (same ranking) to the last digit. Nothing in results.md depends on them.
- `fit_models_verify.py embargo` (same seeds): `scores_embargo.csv`, `gains_embargo.csv`, `calibration_embargo.csv`, `calibration_bins_embargo.csv`, `importance_embargo.csv`, `placebo_embargo.csv`, `capture_embargo.csv`, `capture_diffs_embargo.csv`, `fits_embargo.csv` and `preds_test_embargo.parquet` are bit-identical to the builder's (trait skill +1.6% [+1.0%, +2.3%], placebo -0.6% [-1.1%, -0.0%] reproduced).

### 8.2 Independent recomputation (own code, no shared functions)

| Quantity | Builder | Verifier |
|---|---|---|
| Posted collateral / destroyed / episodes with a recorded liquidation / liquidated tracked legs (trader-capped) | $872.53M / $85.415M / 18.6% / 19,595 | $872.53M / $85.415M / 18.60% / 19,595 |
| Weighted y24 prevalence, train / test | 8.0% / 12.4% | 8.02% / 12.35% |
| Weighted decisions, train / test | 50,434 / 35,056 | 50,434 / 35,056 |
| Test AUROC: raw arithmetic / calibrated / A logistic / A HGB / A+S HGB / A+S+T HGB / A+S+T logistic | 0.879 / 0.879 / 0.882 / 0.874 / 0.881 / 0.885 / 0.885 | 0.8785 / 0.8785 / 0.8818 / 0.8742 / 0.8808 / 0.8855 / 0.8850 |
| Test Brier: calibrated arithmetic / A logistic / A+S HGB / A+S+T HGB / A+S+T logistic | 0.0825 / 0.0810 / 0.0828 / 0.0810 / 0.0804 | 0.0825 / 0.0810 / 0.0828 / 0.0810 / 0.0804 |
| Brier skill, trait over A+S (HGB) / full HGB over calibrated arithmetic | +2.2% / +1.8% | +2.15% / +1.84% |
| Capture at 10% of decisions: model / leverage / distance-sigma / random / oracle | 41.4 / 38.6 / 40.3 / 10.0 / 81.0% | 41.4 / 38.6 / 40.3 / 10.0 / 81.0% |
| Capture at a 10% notional budget: model / leverage / distance-sigma | 45.7 / 33.1 / 27.0% | 45.7 / 33.1 / 27.0% |
| Notional clipped at 10% of decisions: model / leverage / distance-sigma | 8.8 / 12.4 / 15.3% | 8.8 / 12.4 / 15.3% |
| Paired capture at 10% of decisions, model - leverage / model - distance (own bootstrap, seed 123) | +2.8 [+1.7, +3.9] / +1.1 [-0.0, +2.2] | +2.8 [+1.7, +4.1] / +1.15 [+0.14, +2.17] |

For 3 shards (3,762 rows), `y24`, `y_ep`, `y_half` were re-derived from `legs-*.parquet` (zero mismatches; no label uses
a liquidation before the decision's source time), `dist`, `rem_S`, `sigma_day` and `p_arith` from the record's own
size / collateral / entry, the Binance open of the fill minute and an EWMA written from scratch over closes up to the
previous minute (maximum deviation 0.0; `remaining` at the computed liquidation price equals the venue threshold to 2e-10),
`C` equals the ledger's wallet-in on all 2,453 fresh single-increase legs, and `t_n_prev` / `t_share_liq` were re-derived
from `static-*.parquet` (zero mismatches; zero episodes whose previous episode ends after the next starts).

### 8.3 Look-ahead and accounting audit

- **Timing.** `t_dec` is the minute boundary after the record's source time (1-60 s later, median 30 s), the shared
  engine's fill convention; features use that minute's open and the EWMA through the previous minute's close. No future
  price enters any feature. Labels use the source time (`t_liq - t_src <= 24 h`).
- **One small genuine leak, immaterial.** `open_legs`, `acct_coll` and `leg_share_acct` are taken at the end of the
  decision minute (last record of the episode in that minute). In 49 rows (0.02%; 27 in the test set) the leg's own
  liquidation record falls inside that minute, so the account collateral already reflects the liquidation (median
  `acct_coll` 0 against a median leg collateral of $326); all 49 are `y24` positives. Dropping them moves the A+S+T HGB
  test AUROC from 0.8855 to 0.8858. A further 3,697 rows see another leg's non-increase record in the same minute (not a
  label leak, at most 60 s of state). In a replay, take the account state at the order itself.
- **Split and traits.** Train/test by episode start; 17,088 training rows (15%) belong to episodes that end after
  30 September (the embargo variant drops them and the trait gain holds). Trait features of test episodes use training
  episodes of the same trader, which is the intended use of history, not leakage (section 8.5 tests whether it is
  memorisation). `hold_rate_day` comes from the in-sample market-level calibration curve (importance 0.0012, acknowledged).
- **Weights, denominators, arms.** w = min(1, 10 / decisions of the trader in the period) / legs in the decision,
  verified; all rankings and models are scored on the same 86,032 test rows with the same weights; the bootstrap is
  paired; the AUROC code handles ties (checked against an independent implementation to 4 decimals). All 107 shards are
  loaded; 203,107 of 203,107 increase records are covered.
- No silent exceptions: both scripts assert on missing legs, carry-in legs, overlapping episodes and trait coverage.

### 8.4 Material issue 1: the USD capture column counted a leg once per decision row (fixed in `capture_fixed.py`)

In `fit_models.py` the "liquidated-leg collateral captured" column values every decision **row** of a liquidated leg at
the leg's full collateral, so a leg with k decisions is counted k times; 69% of the weighted collateral mass in the test
rows sits on legs with more than one decision row. The specification's quantity is per leg. `capture_fixed.py` recomputes
the capture tables **per leg** (a liquidated leg is caught when any of its decisions is clipped; leg weight = its first
decision's trader-cap weight; USD = the collateral GMX liquidated, and separately the collateral the leg destroyed), with
the same test rows and the same 200 whole-trader draws, and adds the arithmetic-only logistic as a ranking
(`results/capture_per_leg.csv`, `results/capture_per_leg_diffs.csv`). Decision-count captures are unchanged.

| Budget (share of weighted decisions) | Ranking | y24 decisions caught | Liquidated legs caught (any decision) | **Liquidated collateral caught, per leg (USD)** | Destroyed USD caught, per leg | Notional clipped |
|---|---|---|---|---|---|---|
| 10% | HGB A+S+T | 41.4% [40.0, 43.2] | 35.8% [34.6, 37.4] | **18.6% [13.6, 24.9]** | 14.5% | 8.8% |
| 10% | logistic A+S+T | 41.6% | 35.0% | 22.5% [16.8, 30.3] | 18.6% | 9.9% |
| 10% | logistic A (arithmetic only) | 40.6% [39.2, 42.1] | 33.5% | 19.6% [13.9, 25.3] | 16.3% | 7.1% |
| 10% | HGB A | 39.1% | 33.5% | 21.4% [14.9, 27.4] | 17.3% | 9.5% |
| 10% | distance/sigma | 40.3% | 34.6% | 24.6% [17.9, 33.6] | 18.7% | 15.3% |
| 10% | leverage S/C | 38.6% | 34.2% | 19.7% [12.9, 28.4] | 13.8% | 12.4% |
| 10% | random | 10.0% | 12.6% | 16.5% [11.8, 23.2] | 18.1% | 9.4% |
| 10% | oracle (y24) | 81.0% | 59.9% | 68.5% [57.9, 77.4] | 64.9% | 11.0% |
| 5% | HGB A+S+T / logistic A / distance / leverage / random | 23.1 / 22.8 / 22.7 / 20.1 / 5.0% | 20.6 / 19.0 / 20.0 / 18.1 / 6.4% | 11.0 / 13.0 / 17.3 / 9.9 / 11.0% | 8.5 / 10.6 / 12.5 / 7.1 / 12.4% | 4.5 / 3.5 / 8.9 / 5.5 / 4.6% |
| 20% | HGB A+S+T / logistic A / distance / leverage / random | 67.6 / 66.5 / 65.6 / 63.3 / 20.6% | 57.6 / 54.6 / 54.5 / 54.8 / 25.0% | 37.3 / 39.0 / 41.2 / 34.0 / 29.9% | 31.5 / 33.6 / 35.0 / 26.5 / 32.1% | 18.3 / 19.0 / 26.3 / 25.5 / 21.3% |

Paired per-leg USD differences at 10% of decisions: model - distance/sigma **-6.0 [-11.7, -2.4]** points; model -
leverage -1.1 [-6.8, +3.4]; model - logistic A -1.0 [-3.8, +2.3]; model - random +2.1 [-8.9, +10.5]. Under a 10%
**notional** budget the per-leg USD caught is model 23.1% [17.1, 29.5], logistic A 25.1%, HGB A 22.3%, distance 18.7%,
leverage 17.5%, random 17.2% (model - leverage +5.6 [-0.2, +11.5]).

What changes: the builder's per-row USD figures (model 12.1%, distance 15.1%, leverage 11.2%, random 10.1% at 10%) should
be read as decision-weighted and replaced by the per-leg ones above. The qualitative statement in section 4.8 stands (the
model trails the distance ranking in USD, significantly; nothing is far from random below 20%), with two corrections:
random catches 16.5% of liquidated-leg USD at a 10% decision budget (large legs have more decision rows), and the model
is **not** ahead of leverage in USD under either budget definition.

### 8.5 Material issue 2: the headline is framed against the wrong arithmetic baseline

The builder's own table (4.1) contains an arithmetic-only **logistic** model (set A, 14 columns, no state, no trait) with
Brier 0.0810 and AUROC 0.882: +1.8% [+1.0, +2.6] skill over the calibrated score, the same +1.8% the headline attributes
to "the students' hazard model with trader memory". The full HGB A+S+T has the same Brier (0.0810). Paired against the
arithmetic-only logistic (own bootstrap):

| Comparison (y24, test) | dAUROC [CI] | Brier skill [CI] |
|---|---|---|
| HGB A+S+T over logistic A | +0.0037 [+0.0017, +0.0060] | **+0.1% [-1.0%, +1.1%]** |
| logistic A+S+T over logistic A | +0.0032 [+0.0016, +0.0050] | +0.8% [+0.1%, +1.7%] |
| logistic A over calibrated arithmetic | +0.0032 [+0.0014, +0.0051] | +1.8% [+1.0%, +2.6%] |
| HGB A+S+T over calibrated arithmetic | +0.0069 [+0.0045, +0.0101] | +1.8% [+0.9%, +2.9%] |
| HGB A+S+T over HGB A | +0.0113 [+0.0091, +0.0139] | +3.5% [+2.7%, +4.5%] |

The "+2.2% trait skill" is measured on top of HGB A+S, which is itself **worse** than the arithmetic-only logistic (Brier
0.0828 vs 0.0810, AUROC 0.881 vs 0.882): the HGB loses on the Q3 -> Q4 shift what the trait then wins back. In capture,
logistic A catches 40.6% [39.2, 42.1] of 24 h-liquidated decisions at 10% of decisions (model +0.8 [-0.2, +1.9] points; at
20%: 66.5% vs 67.6%, +1.1 [-0.0, +2.4]); under a 10% **notional** budget logistic A catches **49.6%** against the model's
45.7% (-3.9 [-14.2, +2.9]), and at 10% of decisions it clips the least increase notional of any ranking (7.1% vs the
model's 8.8%). So the state and trait blocks, learned, add +0.004 AUROC and 0 to +0.8% Brier skill over a 14-coefficient
logistic on the leg's arithmetic, and nothing measurable in decisions caught at a fixed budget. The headline and section
5.4 should be read with that baseline; the corrected headline is in 8.7.

### 8.6 Nuances that do not change the conclusions

- **Is the trait gain trader-identity memorisation?** Test traders also present in the training rows (2,848 traders, 41%
  of test weight): trait skill +3.3% [+2.1, +4.4]; traders new in Q4 whose history is Q4-only (1,852 traders, 22%): +2.3%
  [+0.7, +3.8]; difference +1.0% [-1.1, +3.1]. The gain exists for traders the model never saw, so it is not (only)
  memorisation; with the seen-trader gain larger, part of it may be.
- **"Without history the trait adds nothing, as it must"** (section 4.1) is right for AUROC (0.8759 vs 0.8763) but not for
  Brier: +0.9% [+0.3, +1.5] on the 21,950 no-history test rows. The trait block carries "no earlier episodes"
  (`log1p_t_n_prev` = 0 and the missing indicators), so the model recalibrates cold traders as a group (train base rate
  6.4% cold vs 11.5% with history; test 12.5% vs 12.3%). Group recalibration, not memory.
- Model - distance/sigma at 10% of decisions is at the edge of significance under either bootstrap seed (+1.1 [-0.0, +2.2]
  builder; +1.15 [+0.14, +2.17] verifier).
- The oracle's notional-budget rows are meaningless, as the builder says; `capture_fixed.py` keeps them only for
  completeness.

### 8.7 Verdict and corrected headline

All numbers in results.md reproduce (re-run and independent code). Two corrections to what they are taken to mean:
the USD-capture column (per leg, 8.4) and the baseline the learned model is compared with (8.5).

**Corrected headline.** The zero-drift first-passage probability of a leg's own liquidation level (no fitted parameter)
ranks 24 h GMX liquidations at AUROC 0.879 [0.873, 0.884]; a logistic regression on 14 arithmetic features of the leg
reaches 0.882 and +1.8% [+1.0, +2.6] Brier skill over the recalibrated score. The students' hazard model (HGB on
arithmetic + state + trader history) reaches 0.885 [0.881, 0.890]: +0.004 [+0.002, +0.006] AUROC and +0.1% [-1.0, +1.1]
Brier skill over that arithmetic-only logistic (its logistic form: +0.8% [+0.1, +1.7]). Within the HGB family the
trader-trait block adds +2.2% [+1.5, +2.8] Brier skill over arithmetic+state (placebo -0.5%, embargo +1.6%, traders
unseen in training +2.3% [+0.7, +3.8]) and more for episode-level labels (+3.3% [+2.5, +4.1]), driven by the trader's own
liquidation record. At 10% of decisions clipped the model catches 41.4% [40.0, 43.2] of 24 h-liquidated decisions against
40.6% for the arithmetic-only logistic (+0.8 [-0.2, +1.9]), 40.3% for distance/sigma (+1.1 [-0.0, +2.2]), 38.6% for
leverage (+2.8 [+1.7, +3.9]), 10% random, 81% oracle. Per liquidated leg in USD it catches 18.6% [13.6, 24.9] of
liquidated collateral against 24.6% for distance/sigma (-6.0 [-11.7, -2.4]), 19.7% leverage, 16.5% random. Under a 10%
notional budget the arithmetic-only logistic catches 49.6% of 24 h liquidations and the model 45.7% [31.7, 57.8]
(leverage 33.1%, distance 27.0%). HGB probabilities under-predict in Q4 (slope 0.79) and must be recalibrated before use as
a threshold. For the paper: the honest pre-trade baseline is a recalibrated arithmetic score, and a plain logistic on the
leg's arithmetic already captures the measurable gain; the learned trader memory is real but second-order at 24 h.
