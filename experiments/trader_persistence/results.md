# Is there a trader-level state worth learning?

Development period only (episodes starting 2024-07-01 .. 2024-12-31): 53,701 episodes, 29,672 traders (accounts).
No new policy replay was needed. The engine was run only for the sanity baselines and to recompute each episode's
as-traded outcome. Every script and output is in this folder (see section 9).

## 0. Answer

**Yes, but it is a trait, not a state.** The trader's history predicts the next episode beyond its own start
state, mainly for **real GMX liquidation**. A slowly varying trader trait carries almost all of that signal. A
short profile of running rates captures most of it: number of earlier episodes, the share of them with a
liquidation, and the share that reached the line. Three tests find at most a small time-varying "after a bad
episode" state (tilt, revenge, escalation):

1. **Escalation in real money (part 1).** "Comes back bigger after a blow-up" is not a reaction to the loss.
   The episodes that lose more than 30% of declared capital already began with about 3 times the posted
   collateral of the episode before them. The trader then stays at that larger size, exactly as after a gain
   above +10%. Hold fixed the step-up into the bad episode, and traders post **less** collateral after a loss
   (0.67 to 0.81 times the reference group) and more after a big gain (1.37 times). The only reaction-like
   signal is median order leverage, about 1.08 to 1.14 times after any large outcome of either sign and after
   a line reach. The 2.4 to 11 times escalation the group saw is the declared-capital convention, not wallets.
2. **Price-path-matched persistence (part 2).** On single-decision episodes, in the same asset, side, start
   day, leverage quintile and collateral quintile:
   - After a bad previous episode (reached the line or GMX liquidation), the next episode is liquidated by GMX
     **+12.7 pp** more often (30.1% vs 17.4%, risk ratio 1.73 [1.45, 1.96]).
   - Line reach rises only +2.2 pp [-0.2, +4.5].
   - Within-trader shuffling of episode order reproduces **+12.5 of the +14.8 pp** liquidation contrast. The
     order-dependent part is +2.3 pp (p = 0.02); after a previous liquidation it is +3.6 pp (p = 0.01).
   - For line reach the order-dependent part is about zero or negative.
3. **Prediction (part 3).** Train Jul–Sep, test Oct–Dec.
   - **GMX liquidation.** History adds **+0.020 to +0.036 AUROC** and **+5 to +10% Brier skill**, robust across
     logistic regression and HistGradientBoosting and to an embargo.
   - **Line reach.** History adds +0.025 to +0.053 AUROC on the full split, but only +0.006 to +0.012 for HGB
     under the embargo, with no log-loss gain.
   - **Big USD loss.** History adds +0.02 to +0.05 AUROC but at most +1.7% Brier skill (HGB S1H is worse than S1 in
     Brier).
   - **Recent-episode features add nothing.** Previous outcome, ratios, gap and recency add nothing measurable
     over the running rates for liquidation (dAUROC within ±0.002 for both models). For reach they help the
     linear model only (+0.010 to +0.018 AUROC), never HGB.

## 1. Question

Is there trader-level information that changes over time and is worth learning, beyond the state of the episode
itself at its start? Three angles:

1. Within-trader escalation in real money: do traders come back bigger after a bad episode?
2. Persistence of bad outcomes that price direction cannot explain.
3. Out-of-time prediction gain of trader history over the episode's start state.

## 2. Data, definitions and assumptions (exact)

- **Episodes.** The group's development pickles (107 shards), joined to `dev_episodes.parquet` on
  (trader, episode).
  - Trader id is the rank of the account among all development accounts, as in `build_tables.py`.
  - The join matched 53,701 of 53,701 rows with zero mismatches in capital, first order, first collateral,
    median leverage, decisions, GMX liquidations and start date.
  - Our own replay matched the table's `reached`, `max_drawdown` and `ret` to 2e-16.
- **Outcomes (as traded, no stop), from the group's replay engine.**
  - `reached`: the 10% running-peak line on declared capital is touched.
  - `ret`: final equity / declared capital - 1.
  - `loss_usd`: max(0, capital - final equity).
- **GMX liquidation (`liq`).** The episode contains at least one order of kind `source_liquidation`.
- **Big loss (`big_loss`).** `loss_usd` > 0.1 x the episode's declared capital. The task says "USD loss above its
  median capital x 0.1". Declared capital *is* a median (the median peak position of the account's episodes
  that ended in the previous 30 days, else the first order's notional), so the episode's own declared capital
  was used. This is an interpretation.
- **First-order posted collateral.** `collateral_usd` of the episode's first fill-eligible increase. This is GMX
  post-order collateral, so it includes earlier collateral when the first order adds to an already open position
  (258 episodes, 0.5%).
- **First-order notional.** `notional` of that order.
- **Leverage.**
  - Part 1: the episode's median of `source_ratio` over increases with 0 < ratio < 1000, identical to the
    table's `median_order_leverage`.
  - Parts 2 and 3: the first order's `source_ratio`, which is known at the start.
- **Decisions.** Distinct `decision_time_ms` among fill-eligible increases. A single-decision episode has all its
  increases in its first minute.
- **Collateral kind.** "stable" for USDC, USDC.e, USDT, FRAX, DAI and USDe token addresses on Arbitrum. Otherwise
  "volatile" (WETH, WBTC, wstETH, tBTC).
- **Order kind.** V2 increase type 2 = market, 3 = limit; V1 has no type.
- **Market state at the first decision.** Binance minute closes strictly before the decision minute:
  - realized volatility over the previous 60 and 1,440 minutes (scaled to one day);
  - side-signed return over the same windows.
- **Previous episode.** The account's previous development episode. All 24,029 such pairs are consecutive in the
  all-period episode numbering, so no episode in between is missing.
  - History uses only development episodes, plus the all-period count of earlier episodes (`episode`).
  - In 33 bot-like cases an episode that ended flat is closed one minute after its last order, and the next
    episode starts inside that minute. The earlier book is already flat, so its outcome is known at the next
    start. The check is `prev end <= start + 1 minute`.
- **Weights.** Each trader counts at most 10 rows within the unit being summarized, w = min(1, 10/n).
  - Part 1: 10 pairs or triplets per trader.
  - Part 2: 10 episodes in the sample.
  - Part 3: 10 episodes per period, separately in train and test.
  - The part 2b within-trader statistic and the part 1b regression unit are stated where used.
- **Intervals.** 200 whole-trader bootstrap draws, resampling traders with replacement, percentile 95%. The same
  draws are used across groups or models whenever a difference is reported (paired).
- **Prices.** Klines 2024-06-29 .. 2025-01-01 and only the 2024 funding files. The script asserts that every
  episode ends by 2025-01-01 00:00, so no 2025 data is opened.
- **Compute.** At most 2 worker processes; scikit-learn and BLAS limited to 2 threads.

## 3. Sanity checks (reproduced exactly)

Our replay (`extract.py`) gives the same values as the group's `dev_policies` table. Weights are trader-cap,
10 episodes.

| Policy | Reached | Mean depth past line | p99 max drawdown | Orders cut | Target |
|---|---|---|---|---|---|
| As traded | 14.93% | 2.72% | 82.2% | 0 | 14.93% / 2.72% / 82.2% |
| Stop with lock | 14.93% | 0.10% | 11.98% | 23.47% | 14.93% / 0.10% / 12.0% / 23.5% |

Other cross-checks against the briefing:

- After a reach, the next episode's median declared capital is 2.33 times the previous (briefing: 2.3 times).
- After a loss worse than -30%, it is 10.39 times (briefing: 10.4 times).
- The next episode reaches the line 22.7% of the time after a reach, against 13.1% otherwise (briefing: same).

The extraction was smoke-tested on 3 shards (`smoke/`) before the full pass.

## 4. Part 1: within-trader escalation in real money

**Unit.** 24,029 consecutive pairs (previous to next) from the 6,780 traders with at least 2 development
episodes. Ratios are next / previous.

**Statistics.** The weighted geometric mean of each ratio, with a trader-bootstrap CI. Weighted medians are
also in `results/report_tables.md`. They sit at exactly 1.00 for many groups because a large share of
consecutive episodes repeat the same size, so the geometric mean is the more informative summary. The
reference group is a previous return of 0..+3%.

### 4.1 Raw ratios by previous outcome (geometric mean next/previous [95% CI])

| Previous episode | Pairs | First-order collateral | First-order notional | Median leverage | Decisions | Peak position | Declared capital (convention) |
|---|---|---|---|---|---|---|---|
| return < -30% | 512 | 1.35 [1.14, 1.64] | 1.87 [1.56, 2.29] | 1.23 [1.13, 1.32] | 0.34 [0.30, 0.39] | 0.35 [0.30, 0.40] | 11.13 [9.30, 13.01] |
| -30..-10% | 924 | 0.70 [0.65, 0.79] | 0.83 [0.76, 0.92] | 1.12 [1.06, 1.19] | 0.57 [0.53, 0.62] | 0.56 [0.52, 0.62] | 2.39 [2.24, 2.60] |
| -10..-3% | 2,410 | 0.77 [0.72, 0.81] | 0.81 [0.77, 0.86] | 1.02 [0.99, 1.05] | 0.74 [0.71, 0.78] | 0.71 [0.67, 0.74] | 1.39 [1.34, 1.44] |
| -3..0% | 10,410 | 1.09 [1.07, 1.12] | 1.04 [1.01, 1.07] | 0.95 [0.93, 0.96] | 1.11 [1.08, 1.13] | 1.12 [1.09, 1.16] | 0.92 [0.91, 0.94] |
| 0..+3% (ref) | 6,138 | 1.07 [1.05, 1.10] | 1.12 [1.09, 1.14] | 1.04 [1.02, 1.06] | 1.19 [1.16, 1.21] | 1.25 [1.21, 1.28] | 0.93 [0.91, 0.96] |
| +3..+10% | 2,229 | 1.05 [1.00, 1.10] | 1.18 [1.12, 1.24] | 1.13 [1.10, 1.16] | 0.92 [0.88, 0.97] | 1.14 [1.09, 1.19] | 1.37 [1.32, 1.41] |
| > +10% | 1,406 | 1.41 [1.31, 1.51] | 1.67 [1.54, 1.77] | 1.12 [1.08, 1.16] | 0.62 [0.57, 0.66] | 0.91 [0.86, 0.98] | 3.05 [2.85, 3.27] |
| reached the line | 3,776 | 1.02 [0.98, 1.07] | 1.22 [1.16, 1.28] | 1.13 [1.10, 1.16] | 0.53 [0.51, 0.55] | 0.63 [0.61, 0.66] | 3.23 [3.09, 3.38] |
| did not reach | 20,253 | 1.05 [1.04, 1.07] | 1.06 [1.04, 1.07] | 1.00 [0.99, 1.01] | 1.09 [1.08, 1.11] | 1.14 [1.12, 1.15] | 0.97 [0.96, 0.99] |
| GMX liquidation | 5,962 | 0.98 [0.95, 1.02] | 0.92 [0.89, 0.94] | 0.87 [0.86, 0.89] | 0.70 [0.69, 0.72] | 0.74 [0.72, 0.77] | 1.24 [1.21, 1.29] |
| no liquidation | 18,067 | 1.07 [1.06, 1.09] | 1.14 [1.12, 1.16] | 1.07 [1.06, 1.08] | 1.08 [1.07, 1.09] | 1.15 [1.13, 1.17] | 1.18 [1.16, 1.19] |

Contrasts against the reference group, as a ratio of geometric means with a paired CI:

| Contrast | Collateral | Notional | Leverage | Decisions |
|---|---|---|---|---|
| < -30% vs 0..+3% | 1.25 [1.05, 1.52] | 1.67 [1.39, 2.03] | 1.18 [1.09, 1.27] | 0.29 [0.25, 0.33] |
| -30..-10% vs 0..+3% | 0.65 [0.60, 0.74] | 0.74 [0.68, 0.83] | 1.08 [1.02, 1.14] | 0.48 [0.44, 0.52] |
| > +10% vs 0..+3% | 1.31 [1.20, 1.42] | 1.49 [1.35, 1.60] | 1.08 [1.03, 1.12] | 0.52 [0.48, 0.56] |
| reached vs not | 0.96 [0.92, 1.02] | 1.15 [1.09, 1.22] | 1.14 [1.10, 1.17] | 0.49 [0.47, 0.51] |
| GMX liquidation vs none | 0.92 [0.88, 0.96] | 0.80 [0.77, 0.83] | 0.82 [0.80, 0.83] | 0.65 [0.63, 0.68] |

**Excluding each trader's largest development episode** (by peak position) removes every pair that touches it,
leaving 15,190 pairs from 3,634 traders. The pattern is the same:

- < -30% vs reference: collateral 1.66 [1.21, 2.38], notional 2.29 [1.66, 3.33] (only 147 pairs).
- Reached vs not: collateral 0.97 [0.90, 1.06], notional 1.16 [1.06, 1.24], leverage 1.13 [1.09, 1.19].
- GMX liquidation vs none: collateral 0.99 [0.94, 1.04], notional 0.84 [0.80, 0.87], leverage 0.81 [0.79, 0.83].

### 4.2 Regression to the mean: was the bad episode itself the step up?

Previous-return buckets are measured on declared capital, which is set by *earlier, smaller* episodes. An episode
that starts unusually large can therefore lose (or gain) a large share of declared capital. Triplets
prev2 -> prev -> next: 17,249 triplets, 4,009 traders. All ratios are first-order collateral, geometric means.

| Previous | Triplets | prev/prev2 | next/prev | next/prev2 |
|---|---|---|---|---|
| < -30% | 226 | **3.08 [2.35, 3.89]** | 0.66 [0.50, 0.85] | 2.04 [1.51, 2.68] |
| -30..-10% | 554 | 1.88 [1.71, 2.11] | 0.58 [0.51, 0.66] | 1.10 [0.94, 1.29] |
| -10..-3% | 1,635 | 1.33 [1.25, 1.41] | 0.72 [0.68, 0.77] | 0.96 [0.89, 1.03] |
| -3..0% | 7,742 | 0.84 [0.82, 0.86] | 1.08 [1.05, 1.10] | 0.90 [0.88, 0.93] |
| 0..+3% | 4,780 | 0.99 [0.96, 1.02] | 1.07 [1.04, 1.10] | 1.07 [1.02, 1.11] |
| +3..+10% | 1,491 | 1.34 [1.27, 1.41] | 0.98 [0.93, 1.04] | 1.32 [1.24, 1.42] |
| > +10% | 821 | **1.79 [1.65, 1.96]** | 1.21 [1.11, 1.30] | 2.16 [1.95, 2.41] |
| reached | 2,199 | 1.85 [1.76, 1.98] | 0.80 [0.75, 0.84] | 1.47 [1.37, 1.59] |
| GMX liquidation | 4,355 | 0.86 [0.83, 0.89] | 0.96 [0.94, 1.00] | 0.82 [0.79, 0.86] |

Step-adjusted reaction (`p1b_reaction.py`):

- **Model.** Weighted least squares of log(next/prev) on the previous-outcome group plus ten decile dummies of
  the step into the previous episode, log(prev/prev2). Weights: trader cap of 10 triplets.
- **Reading.** The coefficient is the next/prev ratio in the group against the reference group, for the same
  step into the previous episode.

| Previous (vs reference) | Collateral raw | Collateral adjusted | Notional adjusted | Leverage adjusted | Decisions adjusted |
|---|---|---|---|---|---|
| < -30% (vs 0..+3%) | 0.62 [0.45, 0.83] | 0.81 [0.60, 1.09] | 0.82 [0.63, 1.06] | 1.14 [1.01, 1.27] | 0.66 [0.57, 0.79] |
| -30..-10% | 0.54 [0.47, 0.62] | **0.67 [0.58, 0.76]** | 0.73 [0.64, 0.83] | 1.11 [1.04, 1.19] | 0.75 [0.67, 0.83] |
| -10..-3% | 0.67 [0.62, 0.72] | **0.74 [0.69, 0.79]** | 0.77 [0.72, 0.82] | 1.01 [0.98, 1.05] | 0.78 [0.73, 0.83] |
| +3..+10% | 0.92 [0.86, 0.98] | 1.02 [0.96, 1.09] | 1.11 [1.05, 1.19] | 1.10 [1.06, 1.14] | 0.91 [0.86, 0.96] |
| > +10% | 1.12 [1.02, 1.23] | **1.37 [1.24, 1.50]** | 1.48 [1.37, 1.61] | 1.08 [1.03, 1.13] | 0.83 [0.77, 0.91] |
| reached (vs not) | 0.76 [0.72, 0.81] | 0.94 [0.87, 1.00] | 1.04 [0.99, 1.10] | **1.12 [1.08, 1.17]** | 0.81 [0.77, 0.85] |
| GMX liquidation (vs none) | 0.95 [0.90, 0.98] | 0.84 [0.80, 0.87] | 0.77 [0.74, 0.80] | 0.87 [0.85, 0.89] | 0.79 [0.77, 0.83] |

**Reading of part 1.**

- **No loss-chasing in posted money.** The raw "comes back bigger after a < -30% episode" (collateral 1.35
  times, notional 1.87 times) comes from a size step-up that *preceded* the bad episode. That episode started at
  3.1 times the collateral of the one before. The trader keeps the new size afterwards, exactly as after a gain
  above +10% (next/prev2 2.04 vs 2.16).
- **Same step, different outcome.** For the same step into the previous episode, real collateral and notional
  are *lower* after losses than after a flat episode, and higher after big gains. That is the opposite of loss
  chasing.
- **After a GMX liquidation** traders come back smaller on every measure.
- **Leverage is the one exception.** After any large outcome of either sign and after a line reach it is
  1.08 to 1.14 times higher. A loss-specific effect cannot be separated from the effect of a large win.
- **The 2.4 to 11 times escalation** in the group's tables is the declared-capital convention re-declaring the
  account at its last peak.

## 5. Part 2: price-path-matched persistence

**Sample.**

- Single-decision episodes (all increases in the first minute, no adds, so no gate or add rule could change
  them) with one asset and side, not adding to an open position: 33,748 episodes, 24,659 traders.
- Of these, with a previous development episode: **11,328 episodes, 5,045 traders**.

**Exposure.** The previous episode was bad.

- Primary: it reached the line or contained a GMX liquidation (3,095 exposed).
- Alternatives: it reached the line; it contained a GMX liquidation; its return was below -10%.

**Control.** The previous episode was not bad under the same definition.

**Cells.** asset x side x UTC start day x first-order leverage quintile x first-order collateral quintile.
Quintiles are taken over the sample.

**Estimator.** Mantel-Haenszel risk difference and risk ratio with trader-cap weights, over cells that hold both
groups.

### 5.1 Main contrasts (percentage points)

| Exposure | Outcome | Exposed / controls in cells | Naive RD [CI] | MH rate exposed / control | MH RD [CI] | MH RR [CI] |
|---|---|---|---|---|---|---|
| bad (reach or liq) | reached | 1,327 / 1,695 | +1.5 [+0.1, +2.6] | 10.2% / 7.9% | +2.2 [-0.2, +4.5] | 1.28 [0.98, 1.65] |
| bad (reach or liq) | **GMX liq** | 1,327 / 1,695 | +25.5 [+23.2, +27.6] | 30.1% / 17.4% | **+12.7 [+8.9, +14.9]** | **1.73 [1.45, 1.96]** |
| bad (reach or liq) | big loss | 1,327 / 1,695 | -0.2 [-0.8, +0.4] | 2.1% / 3.1% | -1.0 [-2.5, +0.2] | 0.69 [0.37, 1.10] |
| reached | reached | 770 / 1,220 | +6.0 [+4.0, +7.8] | 13.9% / 9.2% | +4.7 [+1.3, +8.1] | 1.51 [1.12, 2.06] |
| reached | GMX liq | 770 / 1,220 | +4.7 [+2.7, +7.1] | 23.1% / 17.1% | +6.0 [+2.4, +9.3] | 1.35 [1.12, 1.63] |
| GMX liq | reached | 974 / 1,311 | -2.2 [-3.2, -1.1] | 6.7% / 7.4% | -0.7 [-2.7, +1.7] | 0.91 [0.65, 1.28] |
| GMX liq | **GMX liq** | 974 / 1,311 | +34.4 [+31.6, +37.0] | 39.1% / 22.0% | **+17.1 [+12.3, +20.4]** | **1.78 [1.50, 2.04]** |
| GMX liq | big loss | 974 / 1,311 | -1.2 [-1.8, -0.6] | 1.5% / 2.9% | -1.4 [-3.0, -0.4] | 0.53 [0.20, 0.84] |
| return < -10% | reached | 295 / 537 | +0.7 [-1.4, +3.1] | 8.8% / 8.7% | +0.1 [-4.5, +4.3] | 1.01 [0.56, 1.69] |
| return < -10% | GMX liq | 295 / 537 | +6.8 [+3.3, +10.7] | 25.8% / 20.5% | +5.4 [-0.8, +11.5] | 1.26 [0.97, 1.71] |

**Sensitivities, primary exposure (MH RD on GMX liquidation / on reach):**

| Variant | GMX liquidation | Reach |
|---|---|---|
| + tercile of first order / declared capital | +11.0 [+6.0, +15.9] | +2.6 [-0.6, +6.3] |
| 4-hour start block instead of day | +13.2 [+7.4, +18.4] | +4.1 [-1.2, +8.6] |
| leverage deciles + collateral kind + order kind | +10.9 [+5.7, +16.7] | +1.5 [-2.9, +5.9] |
| controls include episodes with no previous development episode | +12.3 [+9.4, +14.3] | +0.9 [-0.4, +2.6] |

- With leverage deciles and collateral and order kind, previous-liquidation to next-liquidation is
  +15.0 [+8.0, +21.4].
- Big loss is never significantly positive.

**Balance inside the cells.** Standardized difference, exposed minus control: raw sample / within cells.

- Leverage: +0.71 / +0.01. Collateral: -0.03 / -0.01. 24-hour volatility: +0.16 / -0.00.
- First order / declared capital: -0.29 / -0.23. After a bad episode the convention declares a larger capital,
  so the same first order is smaller relative to it. This works *against* finding reach persistence.
- Declared capital: +0.44 / +0.11.

### 5.2 Trait or order? Within-trader permutation null (`p2b_permutation.py`)

**Null.** Within each trader the order of their development episodes is exchangeable. Each trader keeps all
episodes and outcomes, and only the sequence is shuffled (200 permutations). Under this null, a liquidation-prone
trader still produces between-trader "persistence", so the null mean is what a fixed trait alone gives.

**Cells.** Quintiles over all 33,748 single-decision episodes, fixed across permutations. The observed MH
therefore differs slightly from 5.1.

| Exposure | Outcome | Observed MH RD | Null mean (trait only) | Null 95% range | Order-dependent part | p |
|---|---|---|---|---|---|---|
| bad | GMX liq | +14.8 | +12.5 | [+11.0, +14.2] | **+2.3** | 0.020 |
| GMX liq | GMX liq | +20.0 | +16.4 | [+14.2, +18.5] | **+3.6** | 0.010 |
| reached | reached | +3.4 | +4.2 | [+2.3, +6.0] | -0.7 | 0.473 |
| bad | reached | +1.7 | +2.9 | [+1.5, +4.2] | -1.2 | 0.100 |
| reached | GMX liq | +5.1 | +4.5 | [+2.4, +6.6] | +0.6 | 0.582 |
| bad | big loss | -0.6 | +0.6 | [-0.2, +1.5] | -1.2 | 0.020 |
| GMX liq | big loss | -1.1 | +0.3 | [-0.5, +1.3] | -1.4 | 0.005 |

**Within-trader contrasts.** Peer-adjusted outcome, exposed minus unexposed episodes of the same trader, mean
over traders with both kinds (equal weight per trader). These are all negative, for example -7.9 pp for bad to
GMX liquidation. They match their permutation nulls (for example -8.8 pp) because of the finite-sequence bias
(Miller–Sanjurjo). Read raw, they would wrongly suggest that traders improve after a bad episode.

**Reading of part 2.**

- **GMX liquidation persists strongly between traders.** It holds after matching the price path, leverage
  (even deciles), collateral size and kind, and order type: about +11 to +17 pp, or 1.6 to 1.8 times.
- **About 80% of it is a fixed trader trait.** Shuffling the trader's episode order keeps it.
- **A small recency component remains**: +2 to +4 pp on a 17–22% base.
- **Line reach shows weak persistence** (+4.7 pp after a reach), entirely reproduced by the trait-only null.
- **The declared line does not see this signal.** The traders who stay liquidation-prone are not those who
  breach the declared-capital line.

## 6. Part 3: prediction

**Split.** Train on episodes starting 2024-07-01 .. 09-30: 34,280 episodes, 23,344 traders, with 20% of
training traders held out for model selection. Test on starts from 2024-10-01: 19,421 episodes, 9,176 traders.
"With history" is the 13,093 test episodes whose trader has an earlier development episode.

**Base rates (trader-capped), train to test.**

| Target | Train | Test |
|---|---|---|
| reached | 12.7% | 18.4% |
| GMX liquidation | 15.4% | 25.3% |
| big loss | 4.9% | 6.2% |

**Feature sets.** All are known at the first decision.

- `S0`, state (the task's list): asset, side, hour, log first-order leverage, log posted collateral, log
  declared capital, log first order / declared capital.
- `S1`: S0 plus the following.
  - Order kind (market, limit, V1), collateral kind, orders and legs in the first decision, and whether the
    first order adds to an open position.
  - Weekday, asset volatility over 1 h and 24 h, and side-signed asset return over 1 h and 24 h.
- `S1T`: S1 plus the trader trait.
  - log(1 + all-period earlier episodes) and log(1 + earlier development episodes).
  - Shares and counts of earlier reaches, GMX-liquidation episodes and big losses, and the liquidation count.
  - Mean earlier return, worst earlier drawdown, and the median of earlier decisions.
- `S1L`: S1T plus this order's leverage, collateral and notional against the trader's earlier medians.
- `S1H`: S1L plus recent history.
  - The previous episode's reach, liquidation, return, max drawdown, loss share, decisions, stop-loss use and
    duration.
  - The gap to this start.
  - This order's collateral, notional and leverage, and the declared capital, relative to the previous
    episode.
  - Hours since the last reach and the last liquidation, and episodes ending in the last 7 and 30 days.
- `S0H`: S0 plus all history. This is the task's literal "(ii)".

**Models.**

- L2 logistic regression: one-hot hour, weekday and order kind; numeric inputs clipped at 0.5/99.5% and
  standardized; missing history set to 0 with an indicator. C is chosen from {0.01, 0.1, 1, 10} on the
  validation traders.
- `HistGradientBoostingClassifier`: lr 0.05, 15 leaves, min leaf 100, L2 1, native NaN and categoricals. The
  number of iterations is chosen on the same validation traders, then the model is refit on all training rows.

**Metrics.** Weighted AUROC, log loss and Brier on the test period, with 200 paired trader-bootstrap draws.
Log loss and Brier include the large base-rate shift. "Base-rate-shifted log loss" refits one logit constant per
model on the test set as a diagnostic, and changes no conclusion.

### 6.1 Test AUROC (all test episodes, primary run)

| Target | Model | S0 | S1 | S1T | S1L | S1H | S0H |
|---|---|---|---|---|---|---|---|
| reached | logistic | 0.685 | 0.690 | 0.713 | 0.715 | 0.728 | 0.728 |
| reached | HGB | 0.754 | 0.757 | 0.774 | 0.773 | 0.776 | 0.779 |
| GMX liq | logistic | 0.806 | 0.808 | 0.830 | 0.830 | 0.829 | 0.829 |
| GMX liq | HGB | 0.806 | 0.805 | 0.829 | 0.831 | 0.832 | 0.833 |
| big loss | logistic | 0.643 | 0.648 | 0.670 | 0.671 | 0.684 | 0.683 |
| big loss | HGB | 0.708 | 0.706 | 0.716 | 0.720 | 0.724 | 0.731 |

CIs are about ±0.008 (liq and reached) and ±0.015 (big loss). See `results/report_tables.md`.

### 6.2 Paired gains with 95% CIs

`(ii)-(i)` is S0H - S0. "Recent over trait" is S1H - S1L. Brier skill = 1 - Brier(A)/Brier(B).

| Target | Model | Run | (ii)-(i) dAUROC | (ii)-(i) Brier skill | S1H-S1 dAUROC | Recent over trait dAUROC | Recent over trait dLog loss |
|---|---|---|---|---|---|---|---|
| GMX liq | logistic | primary | +0.022 [+0.018, +0.027] | +5.4% [+4.4, +6.7] | +0.022 [+0.018, +0.026] | -0.000 [-0.002, +0.002] | +0.0000 [-0.0017, +0.0017] |
| GMX liq | HGB | primary | +0.026 [+0.022, +0.031] | +6.9% [+5.9, +8.1] | +0.027 [+0.022, +0.032] | +0.001 [-0.001, +0.003] | -0.0008 [-0.0030, +0.0012] |
| GMX liq | logistic | embargo | +0.023 [+0.019, +0.027] | +5.7% [+4.7, +6.9] | +0.020 [+0.016, +0.025] | +0.000 [-0.001, +0.002] | -0.0007 [-0.0023, +0.0010] |
| GMX liq | HGB | embargo | +0.020 [+0.016, +0.026] | +5.5% [+4.6, +6.7] | +0.023 [+0.018, +0.028] | -0.000 [-0.002, +0.002] | +0.0015 [-0.0006, +0.0034] |
| GMX liq, with history | HGB | primary | +0.035 [+0.030, +0.041] | +9.9% [+8.6, +11.5] | +0.036 [+0.030, +0.042] | +0.002 [-0.001, +0.005] | -0.0014 [-0.0045, +0.0014] |
| reached | logistic | primary | +0.043 [+0.036, +0.050] | +2.8% [+1.9, +3.6] | +0.039 [+0.033, +0.045] | +0.013 [+0.009, +0.017] | -0.0041 [-0.0068, -0.0018] |
| reached | HGB | primary | +0.025 [+0.020, +0.031] | +2.7% [+1.8, +3.7] | +0.019 [+0.014, +0.025] | +0.003 [-0.001, +0.006] | +0.0010 [-0.0017, +0.0039] |
| reached | logistic | embargo | +0.041 [+0.035, +0.047] | +2.5% [+1.9, +3.1] | +0.038 [+0.032, +0.043] | +0.010 [+0.007, +0.013] | -0.0074 [-0.0095, -0.0055] |
| reached | HGB | embargo | +0.006 [+0.000, +0.013] | -0.3% [-1.2, +0.6] | +0.012 [+0.005, +0.018] | -0.004 [-0.007, +0.001] | +0.0088 [+0.0057, +0.0120] |
| reached, with history | HGB | primary | +0.035 [+0.027, +0.044] | +4.4% [+2.9, +6.0] | +0.025 [+0.016, +0.033] | +0.005 [-0.001, +0.011] | +0.0006 [-0.0037, +0.0047] |
| big loss | logistic | primary | +0.041 [+0.033, +0.049] | +0.9% [+0.1, +1.5] | +0.036 [+0.028, +0.043] | +0.013 [+0.007, +0.019] | -0.0004 [-0.0020, +0.0010] |
| big loss | HGB | primary | +0.023 [+0.014, +0.031] | +0.2% [-0.5, +0.9] | +0.018 [+0.008, +0.025] | +0.004 [-0.002, +0.010] | +0.0010 [-0.0007, +0.0025] |

Notes on the gains:

- **The trait carries the liquidation gain.** S1T - S1 alone: liq logistic +0.022 [+0.019, +0.026] and HGB
  +0.023 [+0.019, +0.028]. The order-vs-own-medians features (S1L - S1T) add at most +0.002.
- **A three-number profile already carries most of it** (`p3b_minimal_trait.py`): earlier development episodes,
  the share with a GMX liquidation, and the share reached.
  - GMX liquidation: +0.017 / +0.020 AUROC (logistic / HGB) and +3.7% / +5.0% Brier skill over S1. All the
    remaining history adds +0.005 / +0.007 AUROC and +1.7% / +1.8% Brier skill.
  - Reach (HGB): the profile adds +0.012. Everything else adds +0.007 AUROC with no log-loss gain.
- **Permutation importance**, HGB S1H, rise in test log loss: state S0 0.139 / 0.281 / 0.037 for reach / liq /
  big loss; long-run history 0.015 / 0.039 / 0.003; recent history 0.026 / 0.010 / 0.008. Importance overlaps
  between correlated groups. The ablations above are the reliable measure of added information.

**Reading of part 3.**

- **Trader history adds real, out-of-time information beyond the start state for GMX liquidation**, and it is
  robust: +0.020 to +0.036 AUROC, +5 to +10% Brier skill, both models, with and without the embargo. Almost all
  of it is a running trait.
- **For line reach** the gain is robust only for the weaker linear model. With HGB it shrinks to +0.006 to
  +0.012 AUROC and no log-loss gain under the embargo. HGB on the state alone (0.754) already beats the linear
  model with full history (0.728). The linear model's "recent history" gain is probably standing in for
  non-linearity in the state.
- **For big USD loss** the AUROC rises, but probabilities do not improve materially.

## 7. What this decides

1. **Is there a trader-level signal beyond the episode's own state?** Yes, chiefly for real GMX liquidation, and
   it survives price-path matching and time-split prediction.
2. **Is it a time-varying state worth learning (tilt, revenge, escalation after a bad episode)?** **No, on this
   data.**
   - Real collateral does not escalate after losses once the earlier size step is controlled.
   - The order of a trader's episodes explains only +2 to +4 pp of liquidation persistence and none of reach
     persistence.
   - Recent-episode features add nothing to a model that already has the trader's running rates.
3. **Consequence for the design.**
   - A "reflection memory" that learns a time-varying trader state from finished episodes (idea 15 as a learned
     embedding; idea 6 as "comes back bigger after a blow-up") is not supported as a source of signal.
   - What is supported is a **trader prior**: a few running rates, above all the share of earlier episodes with
     a GMX liquidation, plus experience. It is updated after each episode and is cheap and interpretable. A
     linear model with these rates matches HGB.
   - It predicts **GMX liquidation**, which the declared-capital mandate barely registers (briefing 5.4), much
     better than it predicts the declared line. So the prior earns its place only if harm is measured on posted
     collateral (idea 5 / 16).
   - The 2.4 to 11 times capital "escalation" is a convention artifact. It should be fixed (idea 6) rather than
     modelled as behaviour.
4. **What would have supported a time-varying state.** Any of these was not observed:
   - an order-dependent part of persistence comparable to the trait;
   - a positive and robust S1H - S1L gain for HGB;
   - step-adjusted collateral above 1 after losses.

## 8. Caveats

- **History is truncated at 2024-07-01.** Only the all-period count of earlier episodes reaches further back.
  Trait features are therefore noisy early in the period and in training more than in test. This should
  understate the trait's value, and the comparison of recent against trait is made under the same truncation.
- **Part 2 is conditioned on the next episode being single-decision**, which is itself behaviour. The share of
  next episodes with one decision is 38.9% after a bad episode against 51.4% otherwise (trader-capped). Exposed
  traders who keep a single decision may differ from those who scale in. The matched contrasts describe
  single-decision episodes only.
- **The permutation null assumes exchangeability of a trader's episodes.**
  - A slow drift in a trader's habits over the half-year would appear as "order-dependent", not trait. The
    order-dependent part is therefore an *upper* bound on a reaction to the previous episode.
  - It is also not a causal effect of being liquidated: GMX liquidation near a threshold was not used as an
    instrument here.
- **Liquidation persistence could partly be persistence in exit behaviour.** Not cutting losses before the
  collateral is gone is itself a trader trait, and the data do not separate it from a trader-specific
  liquidation threshold. Resting stop-losses that never fired are not in the data.
- **Base rates shift between train and test.** Reach goes from 12.7% to 18.4% and liquidation from 15.4% to
  25.3%, which hurts calibration for every model.
  - The base-rate-shifted log loss and AUROC give the same conclusions.
  - HGB on reach is fragile: with the embargo (1,169 training episodes that ended after 2024-10-01 dropped) its
    history gain nearly vanishes.
- **Single test half-year.** The CIs resample traders, not time, so a different market half-year may move the
  levels. The sealed period was not touched.
- **Leverage and collateral are taken at the first order.** For single-decision episodes with several orders in
  the first minute (under 1%) the first order represents the decision.
  - 258 episodes start by adding to an already open position, and their posted collateral includes older
    collateral. They are excluded from part 2.
- **Part 1 ratios mix bots and humans.** Trader-cap weights limit, but do not remove, the influence of accounts
  with many episodes. Many accounts repeat identical sizes, which makes medians sit at exactly 1.00. Geometric
  means and their CIs carry the contrast.
- **`big_loss` is an interpretation** of "median capital", as described in section 2.

## 9. Files (all under this folder)

| File | What it does |
|---|---|
| `extract.py` | One pass over the pickles with 2 workers: start state per episode, and as-traded plus stop-with-lock replays for the sanity baselines. Writes `data/episode_state.parquet` and `data/sanity_replay.parquet`. |
| `sanity.py` | Baselines and the row-by-row link to `dev_episodes` / `dev_policies`. Writes `data/sanity.json`. |
| `panel.py` | One row per episode: outcomes, market state, trader history. Writes `data/panel.parquet`. |
| `common.py` | Weights, weighted medians, bootstrap. |
| `p1_escalation.py` | Part 1 ratio tables, the largest-episode exclusion and triplets. Writes `results/p1_*`. |
| `p1b_reaction.py` | Step-adjusted reaction regressions. Writes `results/p1b_*`. |
| `p2_matched.py` | Mantel-Haenszel contrasts, sensitivities, balance and within-trader excess. Writes `results/p2_*`. |
| `p2b_permutation.py` | Within-trader permutation null. Writes `results/p2b_*`. |
| `p3_predict.py` | Prediction: 6 feature sets x 2 models x 3 targets, with bootstrap. Pass `embargo` as the third argument for the embargo run. Writes `results/p3_*`. |
| `p3b_minimal_trait.py` | Three-number trader profile against full history. Writes `results/p3b_minimal_trait.csv`. |
| `report_tables.py` | Every full table with CIs. Writes `results/report_tables.md`. |

**Rerun order:**

```
extract.py data
sanity.py data
panel.py data
p1_escalation.py data results
p1b_reaction.py data results
p2_matched.py data results
p2b_permutation.py data results
p3_predict.py data results [embargo]
p3b_minimal_trait.py data results
report_tables.py results
```

Run each with `python3 -B` from this folder, with OMP_NUM_THREADS=2 for p3.

## 10. Verification (independent adversarial check, 2026-10-22)

**Verdict: confirmed.** No accounting, look-ahead, weighting or join bug was found. Every headline number was
reproduced, two of them with independent code. The wording issues below are minor and change no conclusion. No
`_fixed.py` script was needed. Verifier scripts and outputs are in `verify/`.

### 10.1 What was re-run

- **Full re-run from the pickles.** `extract.py`, `sanity.py`, `panel.py`, `p1`, `p1b`, `p2`, `p2b`, `p3` (primary and
  embargo) and `p3b` were re-run into `verify/data` and `verify/results`, with 2 workers.
  - The rebuilt `panel.parquet` is identical to the original in all 94 columns.
  - Every result CSV is byte-identical: `p1_*`, `p1b_reaction`, `p2_mh`, `p2_within_trader`, `p2b_permutation`,
    `p3_scores`, `p3_gains` (both runs) and `p3b_minimal_trait`.
- **Sanity, from a fresh replay.** As traded: 14.93% / 2.72% / 82.25%. Stop with lock: 14.93% / 0.10% / 11.98%, with
  23.47% of orders cut. These match the targets and `dev_policies`. Our own trader-cap code on `dev_policies` gives
  the same values.
- **Independent recomputation** (`verify/independent.py`). This is a separate pickle parser: first increase sorted by
  decision time, `leg_id` instead of `slot`, and its own decision count. It has its own pair and triplet
  construction, its own Mantel-Haenszel (pandas groupby) and its own bootstrap seed. It does not import the builder's
  code.
  - Matches `dev_episodes` exactly: collateral, notional, decisions and GMX liquidation flags.
  - P1, collateral next/prev after a return below -30%: 1.348 [1.12, 1.65] on 512 pairs (builder: 1.35 [1.14, 1.64]).
    prev/prev2 = 3.079 (builder: 3.08).
  - P2 MH risk difference:
    - bad to GMX liquidation: +12.7 [+9.2, +15.4] pp (builder: +12.7 [+8.9, +14.9]);
    - bad to reach: +2.2 [-0.0, +5.5];
    - liquidation to liquidation: +17.1 [+12.3, +20.1].
- **P3 scorer.** `sklearn.roc_auc_score` with sample weights on the saved predictions reproduces the builder's AUROCs
  and gains to 4 decimals. For example, GMX liquidation S0H - S0 is +0.0223 (logistic) and +0.0262 (HGB).

### 10.2 Checks that found no problem

- **Market features.** They use closes up to minute k-1 for a decision in minute k.
- **History features.** All use strictly earlier episodes: cumulative sums shifted, expanding statistics shifted,
  "hours since" taken with ffill then shift, and recent counts over `e[:j]`.
- **Previous episodes.** No previous episode ends more than one minute after the next starts (asserted). Declared
  capital uses only episodes that had ended.
- **Weights.** Trader-cap weights are recomputed inside each unit and period.
- **Bootstrap.** It resamples whole traders and is paired across groups and models.
- **Permutation.** The test keeps traders contiguous and shuffles only the order inside each trader.
- **Coverage.** No silent exceptions, and no skipped episodes: 53,701 / 53,701.
- **Spec coverage.** Parts 1–3 follow the specification. The `big_loss` interpretation is documented.

### 10.3 Issues (all minor)

1. **The headline "not a state that follows a bad episode" is slightly too strong.** The matched permutation test
   finds an order-dependent part that is small but statistically detectable:
   - bad to liquidation: +2.3 pp (p = 0.02);
   - liquidation to liquidation: +3.6 pp (p = 0.01).

   It survives dropping dust episodes (next item): +1.9 pp (p = 0.045) and +3.5 pp (p = 0.005). A more accurate
   wording: *mostly a trait; a small order-dependent part (+2 to +4 pp, about 15–20% of the matched contrast) exists,
   but it adds no measurable out-of-time prediction once the running rates are known.* Section 0 already says "at
   most a small" state.
2. **Dust episodes are not mentioned.** These are 4,464 episodes (3,308 traders) with peak position ≤ $10.
   - They are 7.7% of trader-capped weight: 10.3% in train against 3.0% in test.
   - Their reach rate is 0.03% and their GMX liquidation rate 0.13%.
   - They explain part of the train-to-test base-rate shift. Without them: reach 14.1% to 19.0%, liquidation 17.2%
     to 26.1%.

   Dropping them changes nothing material (`verify/robust_dust.py`, `verify/p3_nodust.py`):

   | Quantity | As reported | Dust episodes dropped |
   |---|---|---|
   | P1 collateral next/prev, < -30% | 1.35 [1.14, 1.64] | 1.36 [1.15, 1.66] |
   | P1b step-adjusted collateral, -30..-10% vs ref | 0.67 [0.58, 0.76] | 0.67 [0.58, 0.74] |
   | P1b step-adjusted collateral, > +10% vs ref | 1.37 [1.24, 1.50] | 1.39 [1.28, 1.50] |
   | P1b step-adjusted leverage, < -30% vs ref | 1.14 [1.01, 1.27] | 1.14 [1.04, 1.25] |
   | P2 MH RD bad to GMX liquidation | +12.7 [+8.9, +14.9] | +13.1 [+9.0, +15.8] |
   | P2 MH RD liquidation to liquidation | +17.1 [+12.3, +20.4] | +19.3 [+13.9, +22.4] |
   | P2 MH RD bad to reach | +2.2 [-0.2, +4.5] | +2.0 [-0.6, +4.7] |
   | P2b liquidation: observed / trait-only null / order part | +14.8 / +12.5 / +2.3 | +13.2 / +11.3 / +1.9 (85% trait) |
   | P3 GMX liquidation S0H - S0 dAUROC, logistic / HGB | +0.022 / +0.026 | +0.023 / +0.022 |
   | P3 GMX liquidation S1H - S1L dAUROC, logistic / HGB | -0.000 / +0.001 | -0.000 / +0.000 |
   | P3 reach S0H - S0 dAUROC, logistic / HGB | +0.043 / +0.025 | +0.039 / +0.024 |

3. **The "recent over running rates" test (S1H - S1L) has limited power on short histories.**
   - 23.5% of with-history test episodes (trader-capped) have exactly one earlier development episode, and 50% have
     at most 3.
   - For one earlier episode, the running rates equal the previous outcome. The correlation of the
     GMX-liquidation share with the previous liquidation flag is 0.78.

   Re-scored on test episodes with at least 3 earlier development episodes (8,168), the conclusion holds within about
   0.003 AUROC (`verify/subset_scores.py`):

   | Target, model | S1H - S1L dAUROC |
   |---|---|
   | GMX liquidation, HGB | +0.003 [+0.000, +0.007] |
   | GMX liquidation, logistic | -0.000 [-0.003, +0.002] |
   | Reach, HGB | +0.009 [-0.000, +0.017] |
   | Reach, logistic | +0.018 [+0.010, +0.024] |

   The reach result for logistic is the linear-only effect already noted. The history gain sits almost entirely in
   traders with longer histories:
   - With ≥3 earlier episodes, GMX liquidation S0H - S0 is +0.040 (logistic) and +0.042 (HGB).
   - With exactly one, it is +0.004 [-0.006, +0.015] (logistic) and +0.016 (HGB).

   This is consistent with a trait that is estimated better as episodes accumulate.
4. **"Traders post less collateral after a loss (0.67 to 0.81 times)" overstates the < -30% group.** That estimate is
   0.81 [0.60, 1.09], and its interval includes 1.
   - Against the 0..+3% reference, some of the drop after losses may be residual regression to the mean. A step
     decile of prev/prev2 does not fully capture how large the bad episode was relative to declared capital.
   - The gain–loss asymmetry (1.37 against 0.67) cannot come from a symmetric regression to the mean.
   - "No loss-chasing in posted collateral" is supported. "Less after a loss" is less certain.
5. **The P2 MH rests on the informative cells only:** 1,327 exposed and 1,695 controls out of 11,328 episodes (27%).
   Changing only the quintile base moves the observed liquidation contrast by about 2 pp: +12.7 in P2 against +14.8 in
   P2b. That shift is the size of the order-dependent part. P2b compares observed and null under the same cells, so
   its decomposition is still valid, but treat the +2 to +4 pp as approximate.

### 10.4 Corrected headline

Trader history adds out-of-time information beyond the episode's start state, chiefly for GMX liquidation (+0.02 to
+0.04 AUROC, +5 to +10% Brier skill). It is mostly a slowly varying trait that a few running rates capture. About 80%
of matched liquidation persistence survives within-trader shuffling. A small order-dependent part (+2 to +4 pp)
exists, but recent-episode features add no measurable prediction once running rates are known. Posted collateral
does not escalate after losses once the size step into the bad episode is controlled.
