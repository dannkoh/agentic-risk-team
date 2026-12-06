# Dense leverage caps around the two headline points (62x to 72x, replayed)

**Question.** The paper compares G1 (14.9% of orders cut) and G1 + monitor (12.9%) against a leverage cap read off a straight line between the replayed 75x and 60x caps. Here, six more caps (N = 72, 70, 68, 66, 64, 62) were replayed with and without the monitor, so the cap frontier near both points comes from replayed arms only. Four questions follow:

- How large is the gate's margin over the replayed caps and over the replayed local frontier?
- Is that frontier concave there?
- Did the 75x to 60x interpolation flatter or penalise the gate?
- By how much?

All numbers cover the test quarter only: 19,421 episodes that start and end between 2024-10-01 and 2025-01-01, from 9,176 traders over 92 days. No 2025 data was used.

## Answer in brief

1. **G1 beats every replayed cap from 75x to 60x on liquidations avoided, in every bootstrap draw.** At the two nearest caps:
   - G1 versus 66x: G1 cuts +0.20 [-0.42, 0.99] more orders and avoids **+5.72 [4.33, 6.89]** more liquidations.
   - G1 versus 64x: G1 cuts -0.07 [-0.90, 0.58] fewer orders and still avoids **+3.43 [2.02, 4.52]** more.
   - 62x and 60x cut more orders than G1 (in 374 and 398 of 400 draws) and still avoid fewer liquidations: +2.77 [1.32, 3.84] and +2.41 [0.84, 3.45].
   - These comparisons need no interpolation.
2. **G1 against the replayed local frontier at 14.90%:** the frontier stands at 16.38 [13.08, 18.57]% avoided. The margin is **+4.02 [2.57, 7.22]** points, against +4.33 [3.15, 5.57] for the paper's 75x to 60x chord. That chord value reproduces the paper's +4.3 [3.1, 5.6].
3. **G1 + monitor at 12.91% against the replayed cap + monitor frontier:** the margin is **+0.91 [0.19, 1.45]**, against +0.78 [0.36, 1.17] for the chord. Against single replayed arms:
   - The nearest caps give +1.05 [0.49, 1.54] at 66x and +0.45 [-0.06, 0.86] at 64x.
   - The two caps that cut more orders than the gate (62x, 60x) give +0.28 [-0.21, 0.72] and +0.22 [-0.26, 0.64]. Both intervals include zero.
4. **The frontier is not concave there.** It is a step centred on 65x:
   - From 70x to 68x the cap buys 0.72 points of liquidations avoided per point of orders cut. From 68x to 66x it buys 4.46, from 66x to 64x 8.36, and from 64x to 62x 1.30.
   - The slope changes significantly at three caps: +3.74 [2.81, 5.11] at 68x and +3.90 [1.55, 7.44] at 66x (convex), and -7.06 [-10.41, -4.81] at 64x (concave).
   - Both headline points sit on the riser of this step: G1 lies between 66x and 64x, and so does G1 + monitor.
   - The cap + monitor frontier has the same shape, with slope changes of +0.72, +1.45 and -1.99 at the same caps.
5. **How much the 75x to 60x chord flattered or penalised the gate** (positive = the chord flattered the gate):

   | Point | Effect of the chord on the gate's margin |
   |---|---|
   | G1 at 14.90% | Flattered by **+0.31 [-2.04, 0.88]** points |
   | G1 + monitor at 12.91% | Penalised by **0.13 [-0.43, 0.25]** points |

   Neither effect differs from zero. The near-zero effect for G1 is a coincidence of where G1 falls:
   - The replayed caps at 70x, 68x and 66x lie 1.0 to 2.0 points *below* the chord, and 64x and 62x lie 0.5 to 0.8 points *above* it.
   - G1's cost happens to fall just past the point where the two lines cross, at about 14.85%.
   - Averaged over the whole 75x to 60x span, the chord overstates the cap by 0.42 [0.25, 0.65] points.

   The main effect of replaying the caps is on the interval, not the point: G1's margin interval widens from [3.15, 5.57] to [2.57, 7.22]. The reason is that the frontier rises 2.3 points within 0.27 points of orders cut right at G1's cost, and G1's cost falls between 66x and 64x in only 61 of 200 trader draws and 57 of 200 calendar-day draws.

## What was run

| Item | Detail |
|---|---|
| Arms | `cap_N{72,70,68,66,64,62}` = `LiqPolicy(size=leg_cap(N))`, and `capmon_N{...}` = the same plus `leg_review=distance_monitor(0.05)` at a 15-minute review cadence. This is the same code path as `liquidation_policy/run_policy.py` and `verify/run_capmon_dense.py`. Script: `run_dense.py`. |
| Engine | `liquidation_engine/sim_engine_fixed.py` with `LIQ_FIXES=AB` |
| Full replay | DANA cluster, 107 shards, 48 workers, 403 s (`work/run_ciai.log`). Every new arm covers all 19,421 episodes (`work/verify_dense.json`: `rows_per_arm`). |
| Local smoke check (macOS) | Shards 00001 to 00003 replayed with the new arms plus the stored 75x and 60x arms with and without the monitor. The stored arms reproduce **bit-identically**: max absolute difference 0 on every field (`work/smoke/compare.json`). |
| macOS against cluster | On shards 00001 to 00003, the new arms from the cluster agree with the macOS smoke run to within 3.6e-12 dollars on destroyed and net values, 3e-8 on exposure, and exactly on every count (`work/mac_vs_cluster_dense.json`). |
| Analysis | `analyze_dense.py`, run on the cluster (`work/analyze_ciai.log`). Outputs: `results.json`, `frontier_dense.csv`, `work/analysis_tables.md`. It reproduces `liquidation_policy/frontier.csv`, including its trader and day intervals, for every stored arm to within 1e-14 (`results.json:reproduction`). |
| Independent recomputation | `work/verify_dense.py` uses pandas merges and a separate interpolation and envelope implementation. It matches every headline number below. The one exception is that its 75x to 60x-only local frontier leaves 2 of 400 G1 draws outside its range, which changes the day interval in the second decimal. |
| Summary | `work/add_summary.py` adds the `summary` and `verification` blocks to `results.json` and writes `work/summary_tables.md`. The cluster's original `results.json` is kept in `work/results_cluster_original.json`. |

## Method

These are the conventions of `liquidation_policy/analyze.py`, unchanged.

- **Weights.** Episode weight w = min(1, 10 / the trader's number of test-quarter episodes).
- **Measures.** Every measure is a ratio of weighted sums, recomputed inside each bootstrap draw:
  - liquidations avoided = 1 - Σw·liq / Σw·liq(R0)
  - orders cut = Σw·cut_orders / Σw·increase_orders(R0)
  - destroyed % of R0
  - share of episodes losing at least half their posted collateral
- **Bootstraps.** 200 whole-trader draws (`default_rng(0)`) and 200 calendar-day draws (`default_rng(1)`), with 95% percentile intervals. **Each interval below is the wider of the two.** Both intervals are stored in `results.json` and `frontier_dense.csv`. Differences are paired inside each draw.
- **Matched comparison.** In each draw, the cap family is interpolated piecewise-linearly at the gate's own orders cut. Caps are anchored at R0, and cap + monitor at the monitor alone. Four versions of the frontier are compared:
  - **Replayed**: all 20 replayed caps.
  - **Chord 75x to 60x**: the paper's 14-cap frontier, which near both headline points is the straight line from 75x to 60x.
  - **Builder 9**: 75x to 50x.
  - **Concave envelope**: a robustness row only. It is what mixing two caps across episodes at random could reach. One version is local (75x to 60x arms only), the other global (the whole family including R0).
- **Concavity.** Measured from the slopes between consecutive replayed caps (points of liquidations avoided per point of orders cut) and the change in slope at each cap, with intervals.

## 1. The replayed cap frontier near the two points

All values are percentages, each with the wider 95% interval. Source: `frontier_dense.csv`, also in `results.json:summary.local_frontier_*`.

**Caps without the monitor** (G1 = `g1_q0.1`: 14.90 [13.57, 16.65] orders cut, 20.40 [19.15, 22.18] liquidations avoided)

| Arm | Orders cut | Notional clipped | Liq. avoided | Destroyed % of R0 | Losing ≥ 50% |
|---|---|---|---|---|---|
| cap_N75 | 11.60 [10.13, 13.25] | 2.47 [1.63, 3.33] | 10.02 [9.13, 10.82] | 99.98 [99.71, 100.24] | 15.91 [14.29, 17.51] |
| **cap_N72** | 12.65 [11.14, 14.43] | 3.07 [2.06, 4.01] | 11.99 [11.09, 13.09] | 99.93 [99.65, 100.24] | 15.72 [14.11, 17.30] |
| **cap_N70** | 13.70 [12.16, 15.54] | 3.28 [2.25, 4.28] | 12.56 [11.72, 13.66] | 99.88 [99.56, 100.19] | 15.67 [14.08, 17.24] |
| **cap_N68** | 14.32 [12.66, 16.27] | 3.51 [2.45, 4.52] | 13.01 [12.11, 14.13] | 99.86 [99.52, 100.18] | 15.60 [13.97, 17.18] |
| **cap_N66** | 14.70 [13.06, 16.57] | 3.95 [2.75, 5.09] | 14.67 [13.76, 15.96] | 99.81 [99.41, 100.15] | 15.47 [13.80, 17.05] |
| *G1 (q = 0.10)* | *14.90 [13.57, 16.65]* | *3.17 [2.14, 4.13]* | *20.40 [19.15, 22.18]* | *99.95 [99.15, 101.17]* | *13.99 [12.49, 15.49]* |
| **cap_N64** | 14.97 [13.33, 16.87] | 4.64 [3.22, 5.92] | 16.97 [15.89, 18.51] | 99.63 [99.22, 100.02] | 15.20 [13.55, 16.77] |
| **cap_N62** | 15.48 [13.80, 17.38] | 4.95 [3.44, 6.29] | 17.62 [16.40, 19.17] | 99.58 [99.12, 99.97] | 15.10 [13.45, 16.69] |
| cap_N60 | 15.95 [14.23, 17.94] | 5.26 [3.68, 6.64] | 17.99 [16.74, 19.61] | 99.45 [98.99, 99.86] | 15.07 [13.41, 16.65] |
| cap_N50 | 18.27 [16.50, 20.41] | 7.58 [5.35, 9.42] | 24.24 [22.57, 26.04] | 98.80 [97.98, 99.54] | 14.28 [12.68, 15.86] |

**Caps with the monitor** (G1 + monitor = `g1mon_q0.1`: 12.91 [11.71, 14.42] orders cut, 90.33 [88.43, 92.27] liquidations avoided)

| Arm | Orders cut | Notional clipped | Liq. avoided | Destroyed % of R0 | Losing ≥ 50% |
|---|---|---|---|---|---|
| capmon_N75 | 10.18 [9.08, 11.48] | 2.25 [1.48, 3.03] | 87.89 [86.09, 89.88] | 88.73 [85.04, 93.24] | 6.79 [5.47, 8.24] |
| **capmon_N72** | 11.10 [9.97, 12.41] | 2.80 [1.89, 3.69] | 88.66 [86.83, 90.57] | 88.64 [84.89, 93.18] | 6.69 [5.38, 8.16] |
| **capmon_N70** | 12.00 [10.84, 13.38] | 3.00 [2.05, 3.89] | 88.81 [86.91, 90.68] | 88.64 [84.86, 93.19] | 6.68 [5.37, 8.15] |
| **capmon_N68** | 12.49 [11.30, 13.91] | 3.18 [2.20, 4.09] | 88.93 [87.02, 90.86] | 88.61 [84.84, 93.18] | 6.67 [5.35, 8.15] |
| **capmon_N66** | 12.85 [11.61, 14.29] | 3.60 [2.46, 4.64] | 89.28 [87.32, 91.22] | 88.56 [84.75, 93.13] | 6.64 [5.30, 8.10] |
| *G1 + monitor* | *12.91 [11.71, 14.42]* | *2.70 [1.76, 3.56]* | *90.33 [88.43, 92.27]* | *88.56 [84.81, 93.01]* | *6.39 [5.10, 7.84]* |
| **capmon_N64** | 13.10 [11.84, 14.57] | 4.27 [2.92, 5.45] | 89.88 [87.83, 91.83] | 88.40 [84.56, 92.96] | 6.58 [5.27, 8.05] |
| **capmon_N62** | 13.50 [12.22, 14.97] | 4.53 [3.11, 5.78] | 90.05 [87.97, 92.02] | 88.39 [84.57, 92.93] | 6.58 [5.27, 8.05] |
| capmon_N60 | 13.82 [12.51, 15.36] | 4.77 [3.28, 6.05] | 90.11 [88.05, 92.07] | 88.33 [84.46, 92.88] | 6.57 [5.25, 8.06] |
| capmon_N50 | 15.78 [14.32, 17.50] | 6.89 [5.01, 8.56] | 91.04 [89.03, 92.98] | 87.97 [84.06, 92.51] | 6.43 [5.14, 7.85] |

Bold rows are new in this folder.

## 2. The gate against single replayed caps (no interpolation)

Each cell is the gate minus the cap, in percentage points, paired within each draw. "Cap cuts ≥ gate" counts the draws, out of 400, in which the cap cuts at least as many orders as the gate. "Gate dominates" counts the draws in which, in addition, the gate avoids more liquidations. Source: `work/verify_dense.json:*.vs_each_local_cap`, also in `results.json:summary.g1.vs_each_local_cap`.

**G1**

| Cap | Orders cut diff | Liq. avoided diff | Cap cuts ≥ gate | Gate dominates |
|---|---|---|---|---|
| cap_N75 | +3.30 [2.55, 3.92] | +10.38 [9.10, 11.72] | 0 | 0 |
| cap_N72 | +2.25 [1.55, 2.86] | +8.41 [7.02, 9.68] | 0 | 0 |
| cap_N70 | +1.20 [0.40, 1.83] | +7.84 [6.38, 9.11] | 2 | 2 |
| cap_N68 | +0.58 [-0.20, 1.21] | +7.39 [5.97, 8.70] | 24 | 24 |
| cap_N66 (nearest below) | +0.20 [-0.42, 0.99] | **+5.72 [4.33, 6.89]** | 98 | 98 |
| cap_N64 (nearest above) | -0.07 [-0.90, 0.58] | **+3.43 [2.02, 4.52]** | 216 | 216 |
| cap_N62 | -0.57 [-1.39, 0.11] | +2.77 [1.32, 3.84] | 374 | 374 |
| cap_N60 | -1.05 [-1.92, -0.35] | +2.41 [0.84, 3.45] | 398 | 398 |

G1 avoids more liquidations than each of these eight caps in all 400 draws. The smallest paired gap in any draw is +0.25 points, against 60x. With the monitor, the gate's paired gap is ≤ 0 in 11, 36 and 51 of 400 draws against 64x, 62x and 60x, and positive in every draw against 75x to 66x.

Other measures against the nearest caps (`results.json:headline.g1.vs_cap_below / vs_cap_above`):

| Measure | G1 minus 66x | G1 minus 64x |
|---|---|---|
| Destroyed % | +0.14 [-0.66, 1.51] | +0.31 [-0.49, 1.63] |
| Episodes losing ≥ 50% | -1.49 [-1.79, -1.19] | -1.21 [-1.51, -0.94] |
| Episodes with a liquidation | -1.58 [-2.00, -1.19] | -1.13 [-1.54, -0.71] |

**G1 + monitor**

| Cap + monitor | Orders cut diff | Liq. avoided diff | Cap cuts ≥ gate | Gate dominates |
|---|---|---|---|---|
| capmon_N75 | +2.74 [2.10, 3.30] | +2.45 [1.73, 3.10] | 0 | 0 |
| capmon_N72 | +1.81 [1.19, 2.36] | +1.68 [1.10, 2.21] | 0 | 0 |
| capmon_N70 | +0.91 [0.28, 1.46] | +1.52 [0.95, 2.08] | 1 | 1 |
| capmon_N68 | +0.42 [-0.22, 0.98] | +1.40 [0.84, 1.91] | 22 | 22 |
| capmon_N66 (nearest below) | +0.06 [-0.57, 0.60] | **+1.05 [0.49, 1.54]** | 160 | 160 |
| capmon_N64 (nearest above) | -0.19 [-0.85, 0.38] | **+0.45 [-0.06, 0.86]** | 286 | 276 |
| capmon_N62 | -0.59 [-1.22, -0.05] | +0.28 [-0.21, 0.72] | 389 | 354 |
| capmon_N60 | -0.91 [-1.58, -0.33] | +0.22 [-0.26, 0.64] | 400 | 349 |

Other measures against the nearest caps (`results.json:headline.g1mon`):

| Measure | G1 + monitor minus 66x | G1 + monitor minus 64x |
|---|---|---|
| Destroyed % | -0.00 [-0.15, 0.17] | +0.15 [-0.02, 0.32] |
| Episodes losing ≥ 50% | -0.26 [-0.37, -0.14] | -0.19 [-0.29, -0.10] |
| Episodes with a liquidation | -0.39 [-0.62, -0.14] | -0.16 [-0.35, 0.05] |

With the monitor, the gate's edge over the caps that cut more orders than it (64x, 62x, 60x) has intervals that include zero. It is positive only at matched cost.

## 3. The gate against the replayed local frontier, and against the chord

Each cell is the gate minus the frontier interpolated at the gate's own orders cut, in percentage points. Source: `results.json:headline.{g1,g1mon}.matched`, and the local envelope from `work/verify_dense.json`.

| | G1 at 14.90% | G1 + monitor at 12.91% |
|---|---|---|
| Replayed frontier value (liq. avoided) | 16.38 [13.08, 18.57] | 89.42 [87.32, 91.78] |
| **Margin vs replayed frontier** | **+4.02 [2.57, 7.22]** | **+0.91 [0.19, 1.45]** |
| Chord value, 75x to 60x (paper) | 16.06 [14.61, 18.07] | 89.56 [87.51, 91.63] |
| Margin vs chord, 75x to 60x (paper) | +4.33 [3.15, 5.57] | +0.78 [0.36, 1.17] |
| **Replayed minus chord (+ = chord flattered gate)** | **+0.31 [-2.04, 0.88]** | **-0.13 [-0.43, 0.25]** |
| Margin vs builder 9-cap chord, 75x to 50x | +3.35 [2.09, 4.74] | +0.91 [0.53, 1.23] |
| Margin vs local concave envelope, 75x to 60x | +3.58 [2.55, 4.96] | +0.57 [0.14, 0.95] |
| Margin vs global concave envelope (robustness only) | -2.88 [-4.29, -1.38] | +0.57 [0.14, 0.95] |
| Gate-family envelope minus cap-family envelope | -0.68 [-1.30, -0.01] | +0.57 [0.14, 0.95] |
| Draws in which the gate's cost falls inside the nearest bracket | trader 61/200, day 57/200 | trader 64/200, day 62/200 |

The same comparison on the other measures, gate minus replayed frontier:

| Measure | G1 | G1 + monitor |
|---|---|---|
| Destroyed % | +0.27 [-0.55, 1.65] | +0.04 [-0.13, 0.27] |
| Episodes losing ≥ 50% | -1.28 [-1.67, -0.95] | -0.24 [-0.33, -0.12] |
| Episodes with a liquidation | -1.25 [-2.04, -0.82] | -0.33 [-0.53, -0.04] |

On all three measures the chord gives the same answer to within 0.1 point (`results.json:headline.*.matched.*.real_minus_paper14`).

**Matched on notional clipped instead of orders.** G1 at 3.17% of notional falls between 72x and 70x. Its margin is +8.14 [6.20, 10.19] against the replayed frontier and +8.39 [6.42, 10.25] against the chord. For G1 + monitor at 2.70%, between capmon 75x and 72x, the margin is +1.82 [1.02, 2.67] against the replayed frontier and +2.05 [1.29, 2.75] against the chord (`results.json:summary.*.notional_matched`).

## 4. Is the frontier concave there?

**No.** The slope is measured in points of liquidations avoided per point of orders cut, between consecutive replayed caps. Source: `results.json:shape.cap / shape.capmon` and `summary.shape_*`.

| Segment | Cap slope | Cap + monitor slope |
|---|---|---|
| 75x to 72x | 1.88 [1.55, 2.29] | 0.84 [0.60, 1.12] |
| 72x to 70x | 0.54 [0.40, 0.73] | 0.17 [0.08, 0.28] |
| 70x to 68x | 0.72 [0.50, 1.01] | 0.25 [0.10, 0.40] |
| 68x to 66x | 4.46 [3.62, 5.90] | 0.97 [0.60, 1.47] |
| **66x to 64x** (both gates sit here) | **8.36 [6.24, 11.93]** | **2.42 [1.48, 3.69]** |
| 64x to 62x | 1.30 [0.98, 1.73] | 0.42 [0.22, 0.71] |
| 62x to 60x | 0.77 [0.45, 1.23] | 0.19 [0.06, 0.36] |
| 60x to 50x | 2.69 [2.34, 3.15] | 0.47 [0.33, 0.61] |

A concave frontier would need every change in slope to be ≤ 0. The changes are not:

| At cap | Cap: change in slope | Cap + monitor: change in slope |
|---|---|---|
| 68x | +3.74 [2.81, 5.11] (convex) | +0.72 [0.31, 1.23] |
| 66x | +3.90 [1.55, 7.44] (convex) | +1.45 [0.48, 2.52] |
| 64x | -7.06 [-10.41, -4.81] (concave) | -1.99 [-3.31, -1.07] |
| 72x | -1.34 [-1.80, -0.95] | -0.67 [-0.95, -0.42] |
| 75x | +1.01 [0.66, 1.41] | +0.16 [-0.07, 0.40] (n.s.) |
| 60x | +1.92 [1.43, 2.44] | +0.28 [0.09, 0.46] |

The frontier is S-shaped between 75x and 60x. It is flat from 72x to 68x, rises steeply from 68x to 64x, and is flat again from 64x to 60x. Over the whole cap family the shape is convex as well: the point-estimate upper concave envelope runs R0 → 25x → 17x → 15x → 12x → 10x → 7x → 5x and skips every cap from 100x to 30x. For cap + monitor it runs monitor → 72x → 64x → 50x → 7x → 5x.

**What the step is** (`results.json:summary.step_66_to_64_cap`, from `work/verify_dense.json`):
- Tightening from 66x to 64x removes a weighted 231 liquidations, 2.29% of R0's, while refusing a weighted 231 more orders, 0.27% of R0's. That is about one liquidation avoided per extra order refused.
- The gain comes from 190 traders and 223 episodes: the top trader contributes 4.8%, the top 5 contribute 13% and the top 20 contribute 27%. A handful of accounts do not drive it.
- With the monitor, the same step removes 0.60% of R0's liquidations, from 58 traders.

The data show that orders sized between about 64x and 66x of posted collateral are unusually liquidation-prone. Why they cluster there (for example, a common leverage choice in the venue's interface) was not checked.

**Deviation of each new cap from the 75x to 60x chord, in liquidations avoided** (`results.json:shape.*.liq_avoided.deviation_from_chord_75_60`):

| Cap | Cap minus chord | Cap + monitor minus chord |
|---|---|---|
| 72x | +0.05 [-0.29, 0.32] | +0.21 [0.04, 0.35] |
| 70x | -1.31 [-1.73, -1.01] | -0.19 [-0.37, -0.01] |
| 68x | -2.00 [-2.42, -1.66] | -0.37 [-0.58, -0.19] |
| 66x | -1.02 [-1.44, -0.70] | -0.24 [-0.41, -0.10] |
| 64x | +0.77 [0.53, 1.09] | +0.21 [0.07, 0.30] |
| 62x | +0.51 [0.28, 0.72] | +0.14 [0.08, 0.20] |

The mean gap between the replayed frontier and the chord over the whole 75x to 60x span is -0.42 [-0.65, -0.25] for caps and -0.02 [-0.13, 0.09] for cap + monitor. For the other measures the gaps are +0.10 [0.02, 0.20] in destroyed % and +0.06 [0.02, 0.11] in losing ≥ 50% for caps. In both cases a positive gap means the replayed caps are slightly worse than the chord.

## 5. Did the 75x to 60x interpolation flatter or penalise the gate?

| | G1 at 14.90% | G1 + monitor at 12.91% |
|---|---|---|
| Effect on the liquidations-avoided margin | Flattered by **+0.31 [-2.04, 0.88]** points (margin 4.33 → 4.02) | Penalised by **0.13 [-0.43, 0.25]** points (margin 0.78 → 0.91) |
| Effect on destroyed % | Penalised by 0.10 [-0.01, 0.33] | Penalised by 0.09 [-0.02, 0.20] |
| Effect on losing ≥ 50% | -0.01 [-0.10, 0.22], none | +0.00 [-0.04, 0.05], none |
| Effect on the margin's interval | Widens from [3.15, 5.57] to [2.57, 7.22] | Moves from [0.36, 1.17] to [0.19, 1.45] |

For destroyed %, the replayed caps destroy slightly more than the chord says, so the chord made the cap look slightly better than it is and penalised the gate by that amount.

The sign of the effect depends on where in the window the gate falls:
- A gate at 70x to 66x cost (13.7% to 14.7%) would have been **penalised** by 1.0 to 2.0 points.
- A gate at 64x to 62x cost (15.0% to 15.5%) would have been **flattered** by 0.5 to 0.8 points.
- G1, at 14.90%, lies about 0.05 points past the crossing (about 14.85%, from the point estimates).

The paper's conclusion that G1 beats the cap at matched cost survives with a similar margin. Its precision, however, is overstated by the chord. The defensible interpolation-free statement is that G1 avoids +3.43 [2.02, 4.52] more liquidations than the 64x cap at an orders cut that is the same within -0.07 [-0.90, 0.58]. It also avoids +2.41 [0.84, 3.45] more than the 60x cap, which cuts more orders in 398 of 400 draws.

## Caveats

- **The headline points sit on a cliff of the cap frontier.**
  - G1's cost falls between 66x and 64x in only about 30% of draws (61/200 trader, 57/200 day), so in most draws the matched comparison is made against a neighbouring segment. This is why the replayed-frontier margin interval is wide and asymmetric.
  - The same holds for G1 + monitor (64/200 and 62/200).
  - The "pair-only" margins in `results.json` (interpolating only between 66x and 64x) are finite only in those draws, 118 and 126 of 400. Their intervals are conditional and should not be quoted.
- **The concave envelope is a different benchmark.** If caps may be mixed at random across episodes, the cap family's upper concave envelope at 14.9% is set by a mixture of no cap and a 25x cap, at 23.28 [21.40, 25.51]%. G1 falls short of it by -2.88 [-4.29, -1.38]. The G1 family's own envelope also falls short of the cap family's, by -0.68 [-1.30, -0.01].
  - The paper's convention, kept here, compares replayed policies along the piecewise-linear frontier, and this row is a robustness check only.
  - Restricted to mixtures of the local 75x to 60x caps, G1's margin is +3.58 [2.55, 4.96].
  - With the monitor, G1 + monitor beats even the global envelope: +0.57 [0.14, 0.95].
- **What the bootstraps cover.** They resample traders and calendar days with the policies held fixed: G1 thresholds from training and the cap grid. They do not cover the choice of cap grid or of the gate's threshold level.
- **Destroyed dollars.** Destroyed % is not monotone along the cap chain, and its differences against caps are small and not significant. The gate's advantage is in counts (liquidations avoided, episodes liquidated, episodes losing half), not in dollars destroyed.
- **Cluster replay.** The full replay and the analysis ran on the DANA cluster with this folder's scripts, unchanged except for absolute paths and the worker count (48). Three checks support them: macOS and cluster agree on shards 00001 to 00003 to 3.6e-12 dollars; the stored 75x and 60x arms reproduce bit-identically; and the analysis reproduces the stored frontier to within 1e-14. The local runs (`work/run_part*.log`) were interrupted and their partial outputs were replaced by the cluster's 107 shards.
- **Data.** Test quarter only, 2024-10-01 to 2025-01-01. There is no out-of-time check of the step at 64x to 66x.

## Files

- `run_dense.py`, `slot_run.sh`: replay script and local CPU-slot wrapper. Outputs: `work/arms_dense-*.parquet` (107 shards × 12 arms × 19,421 episodes), `work/run_ciai.log`, and the smoke check in `work/smoke/`.
- `analyze_dense.py` produces `frontier_dense.csv` (every replayed cap and cap + monitor, G1 and G1 + monitor, with trader and day intervals), `results.json` (scope, reproduction, smoke, frontier points, headline, shape) and `work/analysis_tables.md`. The `work/dry/` folder holds the same analysis with no dense arms, as a pipeline check.
- `work/verify_dense.py` produces `work/verify_dense.json`: the independent recomputation, comparisons against every local cap, the local envelope, and the concentration of the 66x to 64x step.
- `work/mac_vs_cluster_dense.json`: macOS and cluster agreement on the new arms.
- `work/add_summary.py` adds `results.json:summary` and `results.json:verification` and writes `work/summary_tables.md`. The pre-summary file is kept as `work/results_cluster_original.json`.
