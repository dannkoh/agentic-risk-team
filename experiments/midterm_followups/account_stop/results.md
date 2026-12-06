# Account stop and lock on the test quarter

**Question.** This follow-up tests an account-level stop. When an account has lost a share phi of its committed collateral K, the stop closes the whole book and locks it: no new increase orders until the episode ends. In code this is `LiqPolicy(stop=True, phi)`, run at phi = 0.25 and phi = 0.50, each without and with the distance monitor (5% / 15 min). Where does each arm sit against the G1 gate frontier and the dense leg-cap frontier at its own orders cut? Does it beat the gate on liquidations or on collateral, and what does it cost in exposure removed?

**Short answer.**

- **At equal orders cut, without the monitor, the stop beats both the gate and the cap on liquidations and on collateral destroyed.** It does this by removing far more exposure than either frontier.
  - phi = 0.25: avoids 84.3% of liquidations against 63.7% for G1 interpolated at its 42.8% orders cut, a gain of +20.6 points [+16.6, +24.0]. Collateral destroyed is 49.3% of R0 against 89.8%, a difference of -40.5 points [-49.2, -30.5]. But it removes 63.3% of exposure against 2.6% for G1, a difference of +60.8 points [+49.1, +69.7].
  - phi = 0.50: liquidations +22.0 [+18.0, +25.5], destroyed -23.8 [-29.9, -16.5], exposure removed +35.3 [+21.3, +50.3].
- **Counted in exposure removed, the stop is dominated.** No G1 or cap arm removes as much exposure as phi = 0.25 (frontier maximum about 35%). The tightest arms remove about as much exposure as phi = 0.50 and do far better.
  - G1 q = 0.60 removes 35.0% of exposure against 35.6% for phi = 0.50 (difference +0.6 [-11.2, +9.8]).
  - At that exposure G1 q = 0.60 avoids 95.9% of liquidations against 56.5% (-39.4 [-43.8, -36.4] for the stop). It destroys 52.4% of R0's collateral against 74.5% (+22.1 [+15.3, +31.7] for the stop).
  - The gate pays for this in orders: it cuts 79.3% of orders against the stop's 23.3%.
- **With the monitor, the stop no longer beats the gate + monitor on liquidations at equal orders cut. It still beats it on collateral destroyed.**
  - phi = 0.25 + monitor: +1.1 [-0.8, +3.0] liquidations against G1 + monitor (not resolved). Destroyed -35.6 [-45.6, -24.8].
  - phi = 0.50 + monitor at 12.2% orders cut: avoids 86.1% against 90.0% for G1 + monitor, so -3.8 [-5.4, -2.1]; it is worse. Destroyed -14.2 [-19.6, -8.0]. It also has more episodes losing at least half their collateral (+3.9 [+3.2, +4.6]) and removes +27.3 [+15.5, +40.3] points more exposure.
- **phi = 0.50 makes one harm measure worse than doing nothing.** Without the monitor it raises the share of episodes that lose at least half their posted collateral above R0: 20.4% against 16.7%, a difference of +3.6 [+3.0, +4.1]. The stop locks in drawdowns that R0 partly recovered.
- **None of the four arms changes net PnL by a resolvable amount.** Against R0 the changes run from -$2.1M to -$6.4M, and every interval spans zero. The details are in section 3.

All intervals are 95% bootstrap intervals. Each is the wider of the whole-trader and the calendar-day interval (200 draws each), the same convention as `liquidation_policy/analyze.py`. Differences are in percentage points unless the unit is $M.

## 1. Method

- **Episodes.** All 19,421 test-quarter episodes, which start and end between 2024-10-01 and 2025-01-01. They come from 9,176 traders over 92 days. Every arm covers all 19,421. No data from 2025 onwards is used.
- **Engine.** `liquidation_engine/sim_engine_fixed.py` with `LIQ_FIXES=AB`, using the same per-shard code path as `liquidation_policy/run_policy.py`: `prepare_records` once per episode, then every arm on the same records with `replay_episode` defaults.
- **Arm runs.** The script is `run_acct.py`. It ran on DANA with 48 workers, unchanged apart from absolute paths; the log is `work/run_ciai.log`, and all 107 shards finished, 19,421 episodes in 128 s. Output is in `work/arms_acct-*.parquet`. No replay was rerun locally.
- **Arms.**
  - `R0chk`: as traded; a check row.
  - `acct_phi25` and `acct_phi50`: `LiqPolicy(stop=True, phi)`.
  - `acctmon_phi25` and `acctmon_phi50`: the same plus `leg_review=distance_monitor(0.05)` with `review_minutes=15`.
- **Weights and bootstrap.** These are identical to `analyze.py`.
  - Each episode has weight w = min(1, 10 / the trader's test-quarter episode count).
  - The trader bootstrap uses 200 whole-trader draws with `default_rng(0)`. The day bootstrap uses 200 calendar-day draws with `default_rng(1)`.
  - Every measure is a ratio of weighted sums inside each draw.
- **Matched comparison.** Inside each bootstrap draw, the frontier family's measure is interpolated linearly at the arm's own cost: orders cut, notional clipped, liquidations avoided, destroyed share or exposure removed. The arm-minus-frontier difference is then paired within the draw.
  - "Outside range" means the arm's cost lies beyond the frontier's range at the point estimate. Draws outside the range are counted.
  - The frontier families are:
    - G1: R0 plus the eight `g1_q*` arms.
    - Cap: R0 plus nine caps.
    - Dense cap: R0 plus 14 caps, the union of `liquidation_policy/frontier.csv` and `verify/frontier_extra.csv`.
    - With the monitor, the same families built from `mon_m5_15`, `g1mon_q*`, `capmon_N*` and the dense `capmon` caps.
- **Scripts.**
  - `analyze_acct.py` (DANA, log `work/analyze_ciai.log`) produces `results_full.json`, `work/tables.md` and `work/frontier_points.csv`.
  - `supp_acct.py` (local, a few minutes) adds the comparisons matched on harm and on exposure, the pairs against the tightest frontier arms, and the differences from R0, in `work/supp_acct.json`. It runs `analyze_acct.py`'s own definitions section, so the conventions are byte-identical.
  - `diag_acct.py` reports when the stop fires, in `work/diag_acct.json`. I changed its p25 and p75 hour quantiles to use the episode weights, matching its median.
  - `build_results.py` produces `results.json` and `work/results_tables.md`.

## 2. Checks

- **The as-traded check row matches the stored R0.** `R0chk` equals the stored R0 in `liquidation_policy/work/arms_main-*` on all 19,421 episodes. Liquidation counts are exact. The largest absolute difference is 1.5e-5 on `exposure` and at most 1.2e-10 on dollar columns. These differences come from Linux versus macOS floating point. Source: `results_full.json` → `r0chk_vs_stored_R0_max_abs_diff`.
- **The stop arms match the verifier's stored rows.** `acct_phi25` and `acct_phi50` equal the verifier's stored fixed-engine arms `R1_acct_phi25` and `R1_acct_phi50` on all 19,421 episodes. Liquidation counts are exact, the stopped flag agrees in 100% of episodes, and the largest difference in any column is at most 3.8e-6. Source: `work/check_vs_stored.json`, from `check_smoke.py` rerun over all 107 shards; the earlier 3-shard smoke result is in `work/smoke.log`.
- **The paper's headline reproduces.** G1 q = 0.10 against the dense cap at its 14.90% orders cut gives +4.33 points of liquidations avoided [+3.15, +5.57]; the paper reports +4.3 [3.1, 5.6]. Against the 9-cap frontier it gives +3.35 [+2.09, +4.74]. R0 has 0.533 liquidations per episode and destroys $42.77M, and the monitor alone avoids 81.0%; all three match the paper. Source: `results_full.json` → `reproduction_of_published_headline` and `arms`.
- **The no-monitor stop matches R0 up to the stop minute, except in the stop minute itself.** Without the monitor, the stop arm's liquidations equal R0's venue liquidations at or before the stop minute in every episode but 8 (phi = 0.25) and 15 (phi = 0.50).
  - In each of those episodes the arm has exactly one fewer: the single R0 liquidation that falls in the stop minute, which the stop closes first.
  - The R0 legs come from `liquidation_engine/verify/work/fixed_AB/legs_R0-*`. Source: `work/diag_acct.json` and an inline check.

## 3. The arms (all test-quarter episodes)

Values are point [95% wider interval]. Shares are in %, and `*_musd` values are in $M. Source: `results.json` → `arms`; full trader and day intervals are in `work/tables.md`.

| Measure | R0 | Monitor alone | Stop phi=0.25 | Stop phi=0.50 | Stop 0.25 + monitor | Stop 0.50 + monitor |
|---|---|---|---|---|---|---|
| Liquidations per episode | 0.533 [0.493, 0.572] | 0.101 [0.085, 0.116] | 0.084 [0.070, 0.098] | 0.232 [0.202, 0.265] | 0.032 [0.024, 0.040] | 0.074 [0.061, 0.088] |
| Liquidations avoided | 0 | 81.0 [79.0, 83.4] | 84.3 [82.4, 86.2] | 56.5 [52.1, 59.5] | 94.0 [92.9, 95.0] | 86.1 [84.0, 88.0] |
| Episodes with a liquidation | 27.2 [25.3, 28.9] | 6.5 [5.4, 7.6] | 5.4 [4.8, 6.1] | 13.7 [12.7, 14.9] | 2.5 [2.0, 3.1] | 5.1 [4.2, 5.9] |
| Collateral lost to liquidation avoided | 0 | 87.6 [82.0, 92.2] | 91.5 [87.2, 94.5] | 62.2 [48.4, 73.2] | 96.7 [94.8, 98.1] | 92.1 [88.3, 95.0] |
| Collateral destroyed, $M | 42.77 [33.97, 54.13] | 38.11 [29.83, 48.14] | 21.09 [17.11, 25.31] | 31.85 [25.53, 39.11] | 21.12 [17.09, 25.43] | 31.84 [25.25, 41.94] |
| Destroyed, % of R0 | 100 | 89.1 [85.5, 93.6] | 49.3 [42.2, 57.2] | 74.5 [68.6, 80.9] | 49.4 [41.5, 57.8] | 74.4 [69.0, 81.0] |
| Episodes losing >= 50% of posted | 16.7 [15.1, 18.3] | 7.2 [5.8, 8.7] | 1.5 [1.3, 1.8] | 20.4 [18.4, 22.1] | 0.8 [0.5, 1.0] | 10.3 [8.6, 12.2] |
| Mean share of posted destroyed | 19.0 [17.6, 20.3] | 13.0 [11.9, 14.3] | 15.2 [14.5, 15.9] | 18.8 [17.6, 19.9] | 12.9 [12.2, 13.7] | 13.8 [12.7, 15.0] |
| Orders cut (all refused by the lock) | 0 | 0 | 42.8 [40.1, 45.1] | 23.3 [21.0, 25.9] | 37.5 [34.9, 39.9] | 12.2 [10.6, 13.9] |
| Notional clipped | 0 | 0 | 49.5 [37.4, 60.6] | 23.9 [16.5, 31.8] | 42.4 [29.5, 55.6] | 10.0 [6.2, 14.9] |
| Exposure removed | 0 | 6.4 [4.1, 9.4] | 63.3 [52.9, 71.9] | 35.6 [21.7, 50.4] | 63.5 [53.1, 72.1] | 33.6 [20.7, 48.2] |
| Episodes stopped | 0 | 0 | 43.2 [40.8, 45.4] | 23.3 [21.4, 25.4] | 37.5 [34.9, 39.9] | 13.8 [11.8, 15.8] |
| Episodes closed or trimmed | 0 | 49.4 [48.0, 50.7] | 43.2 [40.8, 45.4] | 23.3 [21.4, 25.4] | 56.9 [55.0, 58.6] | 50.5 [49.1, 51.9] |
| Net PnL, $M | +7.81 [-3.93, +21.64] | +4.68 [-6.86, +16.84] | +2.53 [-3.15, +8.77] | +5.69 [-5.27, +16.37] | +1.45 [-4.01, +7.35] | +4.63 [-5.61, +14.25] |
| Net vs R0, $M (paired) | 0 | -3.13 [-6.52, -0.88] | -5.28 [-19.30, +4.41] | -2.12 [-13.19, +3.73] | -6.36 [-20.37, +3.44] | -3.18 [-13.61, +3.03] |
| Collateral posted, $M | 537.2 | 542.7 | 376.3 | 463.0 | 387.2 | 496.5 |

**Paired differences from R0** (source: `results.json` → `vs_R0`):

| Arm | Collateral destroyed, $M | Episodes losing >= 50% | Mean share destroyed |
|---|---|---|---|
| phi = 0.25 | -21.68 [-30.63, -15.18] | -15.22 [-16.89, -13.65] | -3.79 [-4.69, -3.00] |
| phi = 0.50 | -10.92 [-15.59, -6.88] | **+3.62 [+3.02, +4.12]** | -0.18 [-0.62, +0.14] |
| phi = 0.25 + monitor | -21.65 [-30.91, -15.43] | -15.99 [-17.64, -14.32] | -6.02 [-6.90, -5.20] |
| phi = 0.50 + monitor | -10.93 [-14.32, -7.84] | -6.40 [-7.09, -5.80] | -5.12 [-5.55, -4.69] |

**Paired differences between the stop arms** (source: `results.json` → `paired_between_arms`):

- **Adding the stop on top of the monitor:**
  - phi = 0.25: liquidations avoided +13.0 [+11.3, +14.7], destroyed -39.7 [-49.4, -29.4], exposure removed +57.1 [+46.8, +64.5], net vs R0 -$3.23M [-14.65, +5.37].
  - phi = 0.50: liquidations +5.1 [+3.9, +6.3], destroyed -14.7 [-20.1, -8.5], episodes losing >= 50% +3.2 [+2.5, +3.8], exposure +27.2 [+15.4, +40.2].
- **Adding the monitor on top of the stop:**
  - phi = 0.25: liquidations +9.7 [+8.5, +11.1]. Destroyed is unchanged: +0.06 [-1.20, +1.46]. Net -$1.08M [-1.92, -0.39].
  - phi = 0.50: liquidations +29.6 [+27.0, +32.5]. Destroyed is unchanged: -0.03 [-4.44, +5.85].
  - The monitor removes liquidations but not collateral loss: the stop alone sets how much collateral is destroyed.
- **phi = 0.25 against phi = 0.50 (no monitor):** liquidations +27.9 [+25.5, +30.6], destroyed -25.2 [-30.5, -18.7], orders cut +19.5 [+17.4, +21.4], exposure removed +27.8 [+19.0, +39.0].

## 4. Against the G1 and cap frontiers at the arm's own orders cut

Each cell reads: arm vs frontier interpolated at the arm's orders cut, then arm minus frontier [95% wider interval], in points or $M. A positive difference in liquidations avoided favours the stop. A negative difference in destroyed % or in episodes losing >= 50% favours the stop. Source: `results.json` → `matched_at_orders_cut`, or `results_full.json` → `matched` for both intervals. The plain 9-cap frontier gives the same picture and is in `work/results_tables.md`.

| Arm (orders cut) | Frontier | Liquidations avoided | Destroyed % of R0 | Liquidation collateral avoided | Losing >= 50% | Mean share destroyed | Exposure removed | Net vs R0, $M |
|---|---|---|---|---|---|---|---|---|
| phi 0.25 (42.8%) | G1 | 84.3 vs 63.7: **+20.6 [+16.6, +24.0]** | 49.3 vs 89.8: **-40.5 [-49.2, -30.5]** | +64.2 [+51.7, +73.0] | -6.2 [-7.5, -5.2] | +2.5 [+1.6, +3.3] | 63.3 vs 2.6: **+60.8 [+49.1, +69.7]** | -5.6 [-19.5, +4.0] |
| phi 0.25 (42.8%) | Dense cap | 84.3 vs 62.0: +22.3 [+18.1, +25.8] | 49.3 vs 88.1: -38.8 [-48.2, -28.7] | +58.2 [+46.3, +66.7] | -6.7 [-8.1, -5.5] | +2.1 [+1.2, +3.0] | +61.6 [+50.7, +70.0] | -6.8 [-20.4, +2.7] |
| phi 0.50 (23.3%) | G1 | 56.5 vs 34.4: **+22.0 [+18.0, +25.5]** | 74.5 vs 98.3: **-23.8 [-29.9, -16.5]** | +53.5 [+39.9, +64.9] | **+8.3 [+7.3, +9.1]** | +2.3 [+1.7, +2.8] | 35.6 vs 0.3: **+35.3 [+21.3, +50.3]** | -2.2 [-12.9, +4.2] |
| phi 0.50 (23.3%) | Dense cap | 56.5 vs 30.0: +26.5 [+22.8, +29.6] | 74.5 vs 97.8: -23.3 [-29.5, -16.5] | +50.0 [+37.4, +60.8] | +7.0 [+6.1, +7.6] | +1.5 [+1.0, +2.0] | +35.9 [+22.4, +50.7] | -2.4 [-13.7, +3.6] |
| phi 0.25 + monitor (37.5%) | G1 + monitor | 94.0 vs 92.9: **+1.1 [-0.8, +3.0]** | 49.4 vs 85.0: **-35.6 [-45.6, -24.8]** | +4.6 [-0.8, +10.9] | -4.8 [-5.9, -3.7] | +2.0 [+1.4, +2.7] | 63.5 vs 6.6: **+56.9 [+46.5, +64.3]** | -4.6 [-15.9, +4.0] |
| phi 0.25 + monitor (37.5%) | Dense cap + monitor | 94.0 vs 92.2: +1.9 [-0.3, +3.9] | 49.4 vs 85.2: -35.8 [-46.0, -25.2] | +4.7 [-0.7, +11.0] | -5.2 [-6.4, -4.0] | +1.6 [+0.9, +2.2] | +57.2 [+47.0, +64.5] | -5.0 [-16.4, +3.6] |
| phi 0.25 + monitor (37.5%) | G1 (no monitor) | 94.0 vs 56.3: +37.7 [+33.8, +41.4] | 49.4 vs 93.1: -43.7 [-52.1, -34.7] | +76.0 [+65.6, +83.5] | -8.1 [-9.4, -6.9] | -0.8 [-1.8, +0.0] | +61.7 [+50.9, +70.4] | -6.5 [-20.5, +3.3] |
| phi 0.50 + monitor (12.2%) | G1 + monitor | 86.1 vs 90.0: **-3.8 [-5.4, -2.1]** | 74.4 vs 88.6: **-14.2 [-19.6, -8.0]** | +1.5 [-1.9, +6.9] | **+3.9 [+3.2, +4.6]** | +1.4 [+1.1, +1.7] | 33.6 vs 6.3: **+27.3 [+15.5, +40.3]** | -0.2 [-8.9, +4.9] |
| phi 0.50 + monitor (12.2%) | Dense cap + monitor | 86.1 vs 89.1: -3.0 [-4.7, -1.4] | 74.4 vs 88.5: -14.1 [-19.4, -8.0] | +1.2 [-2.2, +6.6] | +3.7 [+3.0, +4.4] | +1.2 [+0.9, +1.5] | +27.3 [+15.5, +40.3] | -0.3 [-8.5, +5.3] |
| phi 0.50 + monitor (12.2%) | G1 (no monitor) | 86.1 vs 16.1: +70.0 [+67.5, +72.6] | 74.4 vs 100.2: -25.7 [-31.0, -19.3] | +90.8 [+86.1, +95.0] | -4.2 [-4.9, -3.4] | -4.2 [-4.6, -3.8] | +33.3 [+20.5, +48.1] | -3.0 [-12.4, +3.9] |

The stop arm with the monitor at 12.2% orders cut sits close to the paper's G1 + monitor point at 12.9% (90.3% avoided). It avoids 86.1% of liquidations, against 90.0% for G1 + monitor and 89.1% for the dense cap + monitor, both interpolated at 12.2%.

**At equal notional clipped** (source: `results.json` → `matched_at_notional_clipped`):

- **Without the monitor,** the liquidation advantage disappears:
  - phi = 0.25 against G1: -6.1 [-11.1, +4.4]; 6 of 400 draws fall outside the frontier's range.
  - phi = 0.50 against G1: -8.8 [-17.6, +1.0].
  - The collateral advantage stays: destroyed -17.3 [-26.2, -5.9] for phi = 0.25 and -14.7 [-19.4, -9.2] for phi = 0.50.
- **With the monitor,** phi = 0.50 is worse than G1 + monitor on liquidations: -5.8 [-8.0, -4.1].

## 5. Measured in exposure removed, or at equal harm

The account stop cuts orders only by refusing them after the stop, while closing the whole book. Orders cut therefore understates what it costs. Exposure removed, the share of R0's exposure taken away, is the cost axis that fits a whole-book close.

**Matched on exposure removed.** Source: `results.json` → `matched_at_exposure_removed` and `frontier_ranges`.

- The G1, cap, G1 + monitor and cap + monitor frontiers top out at 34.4% to 35.0% exposure removed.
- Both phi = 0.25 arms remove 63% and are outside every frontier's range in all 400 draws.
- phi = 0.50 at 35.6% is just past the end of the range: 204 of 400 draws fall outside against G1.
- phi = 0.50 + monitor at 33.6% is inside the range at the point estimate but outside it in about 40% of draws. Read it as indicative:
  - against G1 + monitor: liquidations avoided -11.8 [-14.0, -9.2], destroyed +20.1 [+9.9, +25.4], episodes losing >= 50% +9.1 [+7.0, +10.5];
  - against the dense cap + monitor: liquidations -12.4 [-14.5, -10.0], destroyed +23.8 [+13.0, +29.7].

The direct paired comparison with the tightest frontier arms is robust, because both arms are observed in every draw. Source: `results.json` → `vs_tightest_frontier_arm`.

| Pair (stop minus frontier arm) | Exposure removed | Liquidations avoided | Destroyed % of R0 | Losing >= 50% | Mean share destroyed | Orders cut | Net vs R0, $M |
|---|---|---|---|---|---|---|---|
| phi 0.25 − G1 q0.60 | +28.3 [+20.0, +34.3] | -11.6 [-13.4, -9.8] | -3.0 [-12.3, +7.0] | +0.3 [-0.1, +0.7] | +10.7 [+10.2, +11.1] | -36.5 [-38.9, -34.0] | -2.91 [-9.45, +2.79] |
| phi 0.25 − cap 5x | +28.4 [+19.0, +34.5] | -12.7 [-14.6, -10.9] | -0.3 [-10.5, +10.1] | +0.4 [+0.0, +0.8] | +10.6 [+10.2, +11.1] | -36.6 [-39.2, -34.2] | -4.42 [-11.69, +1.62] |
| phi 0.50 − G1 q0.60 | **+0.6 [-11.2, +9.8]** | **-39.4 [-43.8, -36.4]** | **+22.1 [+15.3, +31.7]** | +19.1 [+17.3, +20.9] | +14.3 [+13.4, +15.0] | -56.0 [-58.7, -53.6] | +0.25 [-6.14, +6.01] |
| phi 0.50 − cap 5x | +0.7 [-12.8, +11.9] | -40.6 [-44.7, -37.5] | +24.9 [+15.6, +34.8] | +19.3 [+17.4, +21.0] | +14.3 [+13.5, +14.9] | -56.1 [-58.6, -53.6] | -1.27 [-8.32, +5.13] |
| phi 0.25 + monitor − G1 + monitor q0.60 | +29.1 [+20.9, +35.4] | -4.0 [-5.3, -2.9] | -4.2 [-14.1, +6.6] | -0.4 [-0.8, -0.0] | +8.5 [+8.0, +9.0] | -41.8 [-44.4, -39.5] | -3.36 [-9.72, +2.10] |
| phi 0.25 + monitor − cap + monitor 5x | +28.9 [+19.2, +35.0] | -4.5 [-5.9, -3.5] | -0.4 [-11.0, +11.1] | -0.3 [-0.6, +0.0] | +8.4 [+8.0, +8.9] | -41.9 [-44.6, -39.6] | -5.44 [-12.61, +0.32] |
| phi 0.50 + monitor − G1 + monitor q0.60 | -0.8 [-13.4, +9.7] | -11.9 [-14.1, -9.9] | +20.9 [+13.0, +29.5] | +9.2 [+7.5, +10.8] | +9.4 [+8.5, +10.2] | -67.1 [-68.8, -65.2] | -0.19 [-6.29, +5.06] |
| phi 0.50 + monitor − cap + monitor 5x | -1.0 [-13.9, +10.9] | -12.4 [-14.5, -10.4] | +24.7 [+16.4, +34.1] | +9.3 [+7.6, +10.9] | +9.3 [+8.6, +10.1] | -67.3 [-69.2, -65.1] | -2.26 [-9.35, +3.10] |

- **At about the same exposure removed,** the tightest gate or cap beats the 50% stop on every harm measure, with and without the monitor. The stop's only gain is that it refuses 56 to 67 points fewer orders.
- **The 25% stop matches the 5x cap's collateral outcome** (destroyed -0.3 [-10.5, +10.1]). It does so with about 28 points more exposure removed and 12.7 points fewer liquidations avoided.

**Matched on harm: what the frontier would need to reach the stop's harm.** Source: `results.json` → `matched_at_harm`.

- **Liquidations avoided equal to phi = 0.25's 84.3%:**
  - G1 needs 61.3% orders cut, 18.5 [16.0, 21.0] points more than the stop.
  - But G1 removes only 11.7% of exposure against 63.3%, so the stop removes +51.7 [+41.0, +60.8] points more.
  - G1 also destroys more collateral: 74.5% of R0 against 49.3%, -25.2 [-36.0, -13.9] in the stop's favour.
- **Collateral destroyed equal to phi = 0.50's 74.5%:**
  - G1 needs 61.4% orders cut (-38.1 [-45.2, -28.7] for the stop) and 11.7% exposure removed (+23.9 [+12.5, +37.8] for the stop).
  - At that point G1 also avoids 84.4% of liquidations against 56.5% (-27.9 [-35.3, -17.2] for the stop).
- **Collateral destroyed equal to phi = 0.25's 49.3%:** no G1, cap or monitor-frontier arm reaches this level. The point estimate is outside the range; G1 is outside in 291 of 400 draws and the dense cap in 211.

## 6. When the stop fires

Weights are episode weights. Source: `work/diag_acct.json`.

| | phi 0.25 | phi 0.50 | phi 0.25 + monitor | phi 0.50 + monitor |
|---|---|---|---|---|
| Episodes stopped (count) | 43.2% (8,361) | 23.3% (4,510) | 37.5% (7,243) | 13.8% (2,652) |
| Hours from episode start to stop, weighted p25 / p50 / p75 | 1.0 / 5.6 / 25.4 | 4.4 / 16.8 / 50.0 | 2.0 / 10.4 / 36.2 | 12.6 / 34.3 / 87.2 |
| Stopped episodes with an R0 venue liquidation at or before the stop minute | 4.0% | 13.2% | 12.7% | 34.3% |
| R0 liquidations (weighted) after the stop, so avoided | 84.3% | 56.3% | 67.6% | 24.7% |
| R0 liquidations (weighted) in episodes that never stop | 11.4% | 34.8% | 19.6% | 61.3% |

- At phi = 0.25 the stop is almost always a pre-emptive close. It fires before any venue liquidation in 96% of the episodes it stops.
- In those episodes, all of the stop's liquidation avoidance comes from closing and locking the whole book, not from refusing orders.
- In the no-monitor arms, the lock refuses every increase order after the stop. Orders cut equals orders refused exactly.

## 7. Caveats

- **The cost axis decides the answer.** At equal orders cut, or at equal notional clipped for collateral, the stop looks dominant. At equal exposure removed it is dominated. The stop works by removing exposure, about 63% at phi = 0.25 and 34% to 36% at phi = 0.50. That is more than any G1 or cap arm removes, 35% at most. Orders cut is not a like-for-like cost for a whole-book close followed by a lock.
- **Exposure removed and notional clipped are dollar-weighted and noisy.** Their intervals span about 20 to 30 points, for example 63.3 [52.9, 71.9], because large accounts carry them.
- **Some comparisons rest on draws inside the frontier's range only.** The matched comparisons on exposure removed for phi = 0.50 + monitor take their intervals from the 236 to 246 of 400 draws that fall inside the range. phi = 0.50 without the monitor is outside the range at the point estimate, so it has no matched value. Treat them as indicative. Section 5's direct pairs against G1 q0.60 and the 5x caps do not have this problem.
- **phi = 0.50 locks in deep losses.** It increases the share of episodes losing at least half their posted collateral: +3.6 [+3.0, +4.1] against R0, and +8.3 [+7.3, +9.1] against G1 at equal orders cut. The stop crystallises drawdowns that R0 partly recovered.
- **Mean share destroyed is higher at phi = 0.25 too.** It is 15.2% against 12.6% for G1 at equal orders cut, +2.5 [+1.6, +3.3], because every stop realises a loss of about phi of K. "Destroyed % of R0" is a dollar total, and it falls mainly because large accounts are cut off; it is not that a typical episode loses less.
- **Net PnL is not resolved for any arm.** Every account-stop arm's net vs R0 interval spans zero. The monitor alone costs -$3.13M [-6.52, -0.88].
- **The day bootstrap is often the wider one, for net and exposure in particular.** The quarter has 92 days, so day-clustered intervals are coarse.
- **Thresholds and settings come from earlier work.** phi = 0.25 and 0.50 and the monitor settings (5%, 15 min) are taken from the development-period study and `run_policy.MON`. None was tuned on the test quarter.
- **K is the committed collateral as the engine defines it.** The lock lasts until the episode ends, per the mandate default.
- **One small difference from R0 in the stop minute.** In 8 and 15 episodes the stop fires in the same minute as an R0 venue liquidation and closes the book first, so that liquidation is avoided. This is engine ordering within a minute and moves the liquidations-avoided point by under 0.1 point (84.25% from the identity against 84.33% measured).
- **What ran where.** The replays and `analyze_acct.py` ran on DANA, so `results_full.json`, `work/tables.md` and `work/frontier_points.csv` are cluster outputs. `supp_acct.py`, `diag_acct.py`, `check_smoke.py` (all shards) and `build_results.py` ran locally on the cluster's arm rows. Nothing was replayed again.

## 8. Files

- `results.json`: compact results with wider intervals. Its `headline` block holds the key numbers per arm, followed by the arms, the matched comparisons, the pairs, checks and diagnostics.
- `results_full.json`: the full `analyze_acct.py` output with trader and day intervals for every measure and comparison.
- `work/tables.md`, `work/results_tables.md`, `work/frontier_points.csv`: tables and frontier points.
- `work/supp_acct.json`, `work/diag_acct.json`, `work/check_vs_stored.json`: supplementary comparisons, timing of the stop, checks.
- `work/arms_acct-*.parquet` (107 shards): per-episode rows for the five arms.
- `run_acct.py`, `analyze_acct.py`, `supp_acct.py`, `diag_acct.py`, `check_smoke.py`, `build_results.py`: the scripts.
