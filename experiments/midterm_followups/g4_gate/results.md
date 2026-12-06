# G4 gate: the L2 logistic on A+S+T as a sizing gate, with and without the distance monitor

Test quarter: 19,421 episodes that start and end 2024-10-01 .. 2025-01-01 (9,176 traders, 92 start days). Every arm
below covers all 19,421 episodes. No 2025 data is used anywhere.

## Bottom line

- **G4 compared with the leg cap (no monitor).** G4 avoids more liquidations than the dense 14-cap frontier at light cuts:
  +1.1 pp at 6.4% of orders cut, +4.3 at 11.6%, +6.0 at 26.7%, and +3.5 [2.2, 4.9] at G1's 14.9% level. The two are
  **equal** from about 33% to 51% of orders cut, and G4 is **worse** at 70.2% (-1.4 [-2.5, -0.6]). The 18.2% level
  shows no difference (+0.8 [-0.6, 2.8]) because it lands exactly on the cap frontier's jump at 50x. Collateral
  destroyed is the same as the cap's at every level. G4 refuses more orders outright than the cap at every level, and
  at 26.7%, 39.2% and G1's 33.5% level it gives up about $1.2-1.5M more net PnL than the cap.
- **G4 compared with G1.** G4 is **slightly worse** than G1 at light cuts: about -0.9 to -1.1 pp of liquidations
  avoided at 6.4%, 11.6% and 18.2% of orders cut, and -0.83 [-1.59, -0.003] at G1's headline 14.9% level, an interval
  that only just excludes zero. The two are **equal** on liquidations at 26.7%, 33.5%, 39.2%, 47.2% and 70.2%, and G4
  is better only at 51.3% (+1.2 [0.2, 2.0]). In the middle range G4 destroys less collateral than G1 (-1.5 to -2.1 pp
  at 33.5-47.2%). G4 has slightly more episodes losing half at light cuts, clips more notional, and refuses more orders
  outright than G1 at every matched point. So the paper's headline survives when G4 replaces G1, but it is smaller:
  G4 beats the cap by +3.5 [2.2, 4.9] at 14.9%, against +4.3 [3.1, 5.6] for G1.
- **G4 compared with G3.** G4 avoids more liquidations than G3 (+0.7 to +2.4 pp at 6.4-51.3%; equal at 70.2%) and
  has fewer episodes losing half, but it destroys more collateral at 18.2-70.2% (+1.5 to +2.9 pp).
- **With the monitor (g4mon).** G4 + monitor is **better** than the cap + monitor frontier at 6.1%, 10.4%, 35.8% and
  49.6% of orders cut (+0.6 to +1.9 pp of liquidations avoided). It is also better at G1 + monitor's 12.9% level:
  90.24% against 89.56%, +0.68 [0.30, 1.01]. It shows no difference at 15.8%, 23.3% and 70.1%. Against G1 + monitor
  it is **equal** on liquidations at every matched level from 12.9% up (90.24% against 90.33% at 12.9%, -0.10
  [-0.34, 0.17]). It destroys less collateral than G1 + monitor at all three G1 + monitor levels and has higher net
  PnL at 12.9% (+$0.125M [0.041, 0.203]).

All headline numbers come from `results.json` (the full output of `analyze_g4.py` plus a `summary` block) and
`work/tables_g4.md`.

## Method

**Gate.** G4 is the stored L2 logistic regression (`liquidation_hazard/work/models.pkl`, key ('y24', 'A+S+T',
'logistic'), C = 0.1, 77 design columns) applied as a sizing gate in the same way as G1. For each candidate order the
gate keeps the largest tenth whose post-order score is at or below the threshold, and refuses the order if no tenth
qualifies. It uses the same candidate states, the same tenths and the same per-episode score cache as
`policy_lib.gate`. The score is computed exactly as `HazardModel.predict(features='A+S+T', model='logistic')` does
(`g4lib.py`), and nothing is refitted.

**Thresholds.** The thresholds were fixed before any replay (`thresholds_g4.py` -> `work/thresholds_g4.json`), using
training rows only: the weighted quantile of the G4 score on `rows_train.parquet` (113,818 rows, weight 50,434,
episodes up to 2024-09-30) at 1 - q, for q in {3, 6, 10, 15, 22, 30, 45, 60}%. The thresholds are 0.5147, 0.4093,
0.3059, 0.2053, 0.1068, 0.04988, 0.008650 and 0.001754. Scorer checks (max abs difference = 0 for each):
- against `HazardModel.predict` on training and test rows;
- against the stored `preds_test.parquet` column, aligned on decision_id;
- against a manual expit.

The same rule reproduces the builder's G1/G2/G3 thresholds exactly. On test decision rows the Spearman correlation
between the G4 and G1 scores is 0.951.

**Replays.** `run_g4.py` runs in the fixed engine (`sim_engine_fixed.py`, LIQ_FIXES=AB), with the same episode filter,
records and `EpisodeInfo` as `run_policy.py`. It has two stages:
- *main*: g4_q* (8 levels). It also re-runs the 14 dense caps, only to count the orders each cap refuses outright, plus
  g1_q0.1 as a reproduction check.
- *team*: g4mon_q*, which is the G4 gate plus the distance monitor (remaining / S >= 5%, checked every 15 min).

Both stages ran on the DANA cluster with this folder's scripts. The only changes were rewritten absolute paths and 48
workers in place of 3 (`work/run_main_ciai.log`, `work/run_team_ciai.log`). Each finished all 107 shards and 19,421
episodes. `analyze_g4.py` also ran there (`work/analyze_ciai.log`), producing `results.json` and `work/tables_g4.md`.
`summarize_g4.py` then added the `summary` and `provenance` blocks to `results.json`, copying numbers only.

**Analysis conventions** are those of `liquidation_policy/analyze.py`:
- trader-capped weights w = min(1, 10 / the trader's test-quarter episodes);
- 200 whole-trader bootstrap draws (default_rng(0)) and 200 calendar-day-of-start draws (default_rng(1));
- reported interval: the wider of the two 95% percentile intervals, marked t (trader) or d (day);
- matched comparisons are paired inside each draw: the other family's frontier is interpolated piecewise-linearly at
  this arm's orders cut, and the result is NaN outside the frontier's range.

The comparison frontiers are:
- dense cap: R0 plus 14 caps at 100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7 and 5x, the union of
  `liquidation_policy/frontier.csv` and `verify/frontier_extra.csv`;
- dense cap + monitor: mon_m5_15 plus the same 14 caps with the monitor;
- G1, G2, G3: R0 (or mon_m5_15) plus their 8 levels.

Measures:
- *liquidations avoided*: 1 - weighted liquidation events / R0's;
- *collateral destroyed*: % of as-traded R0;
- *episodes losing half*: destroyed >= 50% of posted;
- *orders cut*: share of R0's increase orders that the gate cut, in whole or in part;
- *notional clipped*: share of R0's increase notional;
- *refused outright*: orders with kept fraction 0, as a share of R0's increase orders;
- *net PnL vs R0*: weighted sum of ledger net minus R0's, in $M.

**Checks.** All checks passed:
- *Paper reproduction* (`results.json` -> validation.paper_reproduction):
  - G1 q0.1 cuts 14.90% of orders and avoids 20.40% of liquidations; the interpolated dense cap avoids 16.06%;
    difference +4.33 [3.15, 5.57]t. The paper has +4.3 [3.1, 5.6].
  - cap 60x: 15.95% cut, 17.99% avoided.
  - G1 + monitor: 12.91% cut, 90.33% avoided.
  - cap + monitor 75x: 10.18% / 87.89%; 60x: 13.82% / 90.11%.
  - R0: 0.5334 liquidations per episode, $42.770M destroyed.
  - Monitor alone avoids 80.99%.
- *Re-runs against stored rows*: the 14 dense caps and g1_q0.1 equal the stored builder/verifier rows to 1.3e-10 $
  (destroyed and ledger net) and 0 (liquidations, orders cut, notional), on all 19,421 episodes. Exposure differs by
  1.5e-5 on a large dollar-hours sum, which is cross-platform floating point.
- *Local checks*, done for this write-up:
  - On shards 1-3, the cluster G4 rows equal the local smoke rows: 3.6e-12 $ destroyed, 1.5e-8 exposure, 0 on counts.
  - The local smoke g1_q0.22 and g1mon_q0.1 rows equal the builder's rows exactly, so the team-stage path reproduces
    G1 + monitor.
  - The point estimates for g4_q0.1, g4_q0.22 and g4mon_q0.1, recomputed directly from the parquets, equal
    `results.json`.

## A. G4 arms on their own (no monitor)

Point [wider 95% interval]; t = trader bootstrap, d = day bootstrap. R0: 0.5334 liquidations per episode, $42.770M
destroyed, 16.75% [15.10, 18.34]d of episodes losing half. Source: `results.json` -> arms / summary.arms, and
`work/tables_g4.md`.

| Level (train cut) | Orders cut | Notional clipped | Refused outright (% of orders) | Liq. avoided | Liq./episode | Destroyed, % of R0 | Episodes losing half | Net PnL vs R0, $M |
|---|---|---|---|---|---|---|---|---|
| g4_q0.03 | 6.43% [5.60, 7.52]t | 1.16% [0.75, 1.64]t | 0.93% [0.68, 1.16]t | 6.67% [5.44, 8.22]d | 0.4979 | 100.03% [99.79, 100.30]t | 16.01% [14.36, 17.61]d | -0.070 [-0.213, +0.069]t |
| g4_q0.06 | 11.62% [10.36, 13.26]t | 2.87% [1.89, 3.89]t | 1.67% [1.29, 2.01]t | 14.31% [12.60, 16.51]d | 0.4571 | 99.77% [99.36, 100.15]t | 15.02% [13.41, 16.56]d | -0.051 [-0.407, +0.226]t |
| g4_q0.1 | 18.18% [16.57, 20.37]t | 5.94% [4.13, 7.66]t | 2.70% [2.14, 3.22]t | 24.83% [22.66, 27.61]d | 0.4010 | 99.40% [98.06, 101.21]t | 13.65% [12.11, 15.19]d | -0.455 [-1.622, +0.397]t |
| g4_q0.15 | 26.73% [24.75, 28.97]t | 11.12% [7.70, 14.11]t | 4.00% [3.27, 4.77]t | 39.92% [37.69, 43.24]d | 0.3205 | 97.52% [95.11, 100.61]t | 11.61% [10.35, 12.98]d | -0.775 [-2.466, +0.452]t |
| g4_q0.22 | 39.17% [36.91, 41.66]t | 20.92% [15.40, 25.36]t | 6.05% [5.10, 6.96]t | 58.93% [56.38, 61.99]d | 0.2191 | 90.57% [87.07, 93.94]t | 8.72% [7.65, 9.94]d | +0.285 [-1.826, +1.782]t |
| g4_q0.3 | 51.31% [48.89, 53.62]t | 31.68% [24.05, 37.53]t | 8.61% [7.58, 9.54]t | 75.25% [73.07, 77.37]d | 0.1320 | 82.12% [77.73, 86.25]t | 6.18% [5.35, 7.12]d | +0.949 [-1.153, +2.550]d |
| g4_q0.45 | 70.19% [68.42, 71.68]t | 51.86% [44.93, 58.01]t | 18.70% [17.23, 20.29]t | 90.59% [89.57, 91.71]d | 0.0502 | 64.19% [58.33, 69.51]t | 2.80% [2.41, 3.26]d | +0.916 [-2.983, +3.498]t |
| g4_q0.6 | 83.01% [81.82, 84.33]t | 66.78% [59.26, 72.27]t | 37.99% [36.21, 40.08]t | 96.41% [95.68, 97.17]t | 0.0191 | 46.92% [41.17, 53.13]t | 1.00% [0.82, 1.18]d | -3.038 [-9.120, +2.429]d |

For reference, G1 at its paper levels:
- q0.1: 14.90% cut, 20.40% avoided, 1.33% [1.02, 1.61]t refused outright.
- q0.22: 33.47% cut, 50.76% avoided, 3.33% refused outright.
- q0.3: 47.22% cut, 69.86% avoided, 4.71% refused outright.

At the same nominal training level, G4 cuts more test-quarter orders than G1 (18.2% against 14.9% at q0.1).

## B. G4 minus the dense cap frontier, at G4's own orders cut

Differences are in pp, except net PnL ($M). Source: `results.json` -> matched["g4_q*|cap_dense|orders_cut"] and
summary.g4_vs_cap_dense_at_g4_orders_cut.

| Arm (orders cut) | Liq. avoided: G4 / cap / diff | Verdict | Destroyed, % of R0 | Losing half | Notional clipped | Refused outright | Net PnL vs R0 |
|---|---|---|---|---|---|---|---|
| g4_q0.03 (6.43%) | 6.67 / 5.54 / +1.13 [+0.28, +2.03]d | better | +0.05 [-0.29, +0.35]t | -0.28 [-0.46, -0.11]d better | -0.21 [-0.57, +0.13]t | +0.79 [+0.57, +1.02]t | -0.105 [-0.282, +0.050]d |
| g4_q0.06 (11.62%) | 14.31 / 10.05 / +4.25 [+2.81, +5.45]t | better | -0.20 [-0.69, +0.24]t | -0.89 [-1.10, -0.64]t better | +0.39 [-0.46, +1.03]t | +1.43 [+1.10, +1.72]t | -0.116 [-0.470, +0.206]t |
| g4_q0.1 (18.18%) | 24.83 / 23.99 / +0.84 [-0.64, +2.82]t | no difference | +0.57 [-0.80, +2.38]t | -0.66 [-0.96, -0.37]t better | -1.54 [-2.89, -0.37]t | +2.22 [+1.78, +2.65]t | -0.563 [-1.628, +0.192]t |
| g4_q0.15 (26.73%) | 39.92 / 33.92 / +5.99 [+4.45, +7.43]d | better | +0.44 [-1.37, +3.20]t | -1.21 [-1.64, -0.83]d better | -0.33 [-2.02, +1.22]t | +3.43 [+2.82, +3.98]t | -1.185 [-2.627, -0.069]t worse |
| g4_q0.22 (39.17%) | 58.93 / 58.85 / +0.07 [-1.55, +1.66]d | no difference | +1.07 [-0.80, +3.35]d | -0.08 [-0.58, +0.37]d | -2.47 [-4.25, -1.01]t | +5.16 [+4.43, +5.93]t | -1.192 [-2.647, -0.225]t worse |
| g4_q0.3 (51.31%) | 75.25 / 76.57 / -1.33 [-2.90, +0.39]d | no difference | +0.24 [-2.30, +2.64]t | +0.07 [-0.34, +0.54]d | -1.78 [-3.45, -0.25]t | +7.52 [+6.73, +8.38]d | -0.777 [-2.164, +0.233]d |
| g4_q0.45 (70.19%) | 90.59 / 92.03 / -1.44 [-2.45, -0.58]d | worse | -0.17 [-2.30, +2.26]t | +0.07 [-0.26, +0.41]d | -0.49 [-2.21, +1.46]t | +8.56 [+7.31, +10.14]t | -0.022 [-1.714, +2.734]d |
| g4_q0.6 (83.01%) | outside the cap frontier's range (cap 5x cuts 79.43%) | n/a | | | | | |

If the match is made on notional clipped instead of orders cut, G4 is better than the cap at notional levels 1.2% to
20.9%: +2.0, +3.1, +5.0, +6.8 and +4.3 pp, each with an interval that excludes zero. There is no difference at 31.7%
and 51.9% (`work/tables_g4.md`, notional-matched table).

## C. At G1's three paper levels (G4 interpolated along its own frontier at G1's orders cut)

Source: `results.json` -> at_g1_levels and summary.at_g1_levels. The G1 rows reproduce the paper's G1-versus-cap
numbers.

| Orders cut | Comparison | Liq. avoided: left / right / diff | Verdict | Destroyed, % of R0 | Losing half | Notional clipped | Refused outright | Net PnL vs R0 |
|---|---|---|---|---|---|---|---|---|
| 14.90% | G4 minus cap | 19.57 / 16.06 / +3.50 [+2.16, +4.85]t | better | +0.00 [-0.84, +1.04]t | -0.94 [-1.15, -0.67]t better | -0.18 [-1.28, +0.57]t | +1.87 [+1.49, +2.21]t | -0.353 [-1.017, +0.154]t |
| 14.90% | G1 minus cap | 20.40 / 16.06 / +4.33 [+3.15, +5.57]t | better | +0.37 [-0.35, +1.77]t | -1.29 [-1.53, -0.98]t better | -1.42 [-2.16, -0.58]d | +1.02 [+0.78, +1.26]t | -0.296 [-1.004, +0.113]t |
| 14.90% | G4 minus G1 | 19.57 / 20.40 / -0.83 [-1.59, -0.003]t | worse (marginal) | -0.37 [-0.88, +0.09]t | +0.35 [+0.16, +0.52]t worse | +1.24 [+0.66, +1.90]t | +0.85 [+0.66, +1.06]t | -0.057 [-0.482, +0.277]t |
| 14.90% | G4 minus G3 | 19.57 / 17.64 / +1.93 [+0.88, +2.90]t | better | +0.67 [-0.06, +1.67]t | -0.75 [-0.96, -0.54]d better | -1.48 [-2.26, -0.73]t | +1.35 [+1.13, +1.55]t | -0.282 [-0.818, +0.130]t |
| 33.47% | G4 minus cap | 50.22 / 49.58 / +0.63 [-1.50, +2.45]t | no difference | +1.13 [-0.54, +3.47]t | -0.26 [-0.81, +0.17]d | -2.21 [-3.83, -0.64]t | +4.36 [+3.72, +4.94]t | -1.508 [-2.739, -0.428]t worse |
| 33.47% | G1 minus cap | 50.76 / 49.58 / +1.18 [-1.02, +3.21]d | no difference | +2.94 [+1.16, +4.91]d worse | -0.63 [-1.03, -0.22]d better | -5.12 [-6.92, -3.59]d | +2.58 [+2.08, +3.05]t | -1.347 [-2.588, -0.461]d worse |
| 33.47% | G4 minus G1 | 50.22 / 50.76 / -0.55 [-1.45, +0.40]d | no difference | -1.80 [-2.84, -0.63]t better | +0.37 [+0.07, +0.58]d worse | +2.91 [+1.47, +4.44]t | +1.78 [+1.48, +2.05]t | -0.161 [-0.965, +0.484]t |
| 33.47% | G4 minus G3 | 50.22 / 48.84 / +1.38 [+0.25, +2.38]t | better | +1.80 [+0.35, +3.38]t worse | -0.52 [-0.76, -0.28]t better | -3.11 [-4.45, -1.77]t | +3.17 [+2.73, +3.61]t | -1.045 [-2.101, -0.223]d worse |
| 47.22% | G4 minus cap | 69.75 / 69.96 / -0.20 [-2.16, +1.98]t | no difference | -0.27 [-2.22, +2.26]d | -0.11 [-0.49, +0.38]d | -1.34 [-3.32, +0.36]t | +6.75 [+5.97, +7.41]t | -0.910 [-2.276, +0.004]d |
| 47.22% | G1 minus cap | 69.86 / 69.96 / -0.09 [-2.00, +1.85]t | no difference | +1.86 [+0.38, +3.95]d worse | -0.34 [-0.71, +0.07]d | -2.23 [-3.74, -0.97]t | +3.71 [+3.23, +4.24]t | -1.201 [-2.440, -0.419]t worse |
| 47.22% | G4 minus G1 | 69.75 / 69.86 / -0.11 [-1.24, +0.78]t | no difference | -2.13 [-3.90, -0.79]t better | +0.24 [-0.01, +0.46]d | +0.88 [-0.36, +2.11]t | +3.04 [+2.66, +3.48]d | +0.291 [-0.439, +1.026]t |
| 47.22% | G4 minus G3 | 69.75 / 68.64 / +1.12 [-0.15, +2.29]d | no difference | +1.76 [+0.90, +2.71]t worse | -0.25 [-0.55, +0.09]d | -3.33 [-4.37, -2.08]t | +4.25 [+3.74, +4.81]d | -0.420 [-1.200, +0.321]t |

## D. G4 minus G1 and G4 minus G3, at G4's own orders cut

Liquidations-avoided difference [wider interval], with the destroyed and losing-half differences, in pp. Source:
`results.json` -> matched["g4_q*|g1|orders_cut"] and matched["g4_q*|g3|orders_cut"].

| G4 arm (orders cut) | G4 minus G1: liq. avoided | Destroyed | Losing half | Refused outright | G4 minus G3: liq. avoided | Destroyed | Losing half |
|---|---|---|---|---|---|---|---|
| q0.03 (6.43%) | -0.91 [-1.55, -0.28]t worse | -0.18 [-0.69, +0.29]t | +0.32 [+0.15, +0.48]d worse | +0.42 [+0.30, +0.57]t | +0.70 [+0.10, +1.37]t better | +0.17 [-0.12, +0.39]d | -0.34 [-0.47, -0.21]d better |
| q0.06 (11.62%) | -0.92 [-1.65, -0.24]t worse | -0.44 [-1.56, +0.27]t | +0.34 [+0.16, +0.53]t worse | +0.69 [+0.51, +0.86]t | +1.53 [+0.66, +2.39]t better | +0.40 [-0.00, +0.83]d | -0.65 [-0.84, -0.47]t better |
| q0.1 (18.18%) | -1.10 [-1.98, -0.08]d worse | +0.07 [-0.65, +0.80]t | +0.39 [+0.22, +0.60]t worse | +0.97 [+0.72, +1.21]t | +1.74 [+0.60, +2.87]t better | +1.47 [+0.34, +3.18]t worse | -0.70 [-0.95, -0.45]d better |
| q0.15 (26.73%) | -0.05 [-1.06, +1.18]d | +0.16 [-0.91, +1.50]t | +0.32 [+0.08, +0.55]d worse | +1.34 [+1.00, +1.65]t | +2.44 [+1.35, +3.57]t better | +2.69 [+0.94, +5.11]t worse | -0.70 [-0.97, -0.42]d better |
| q0.22 (39.17%) | +0.24 [-0.71, +1.26]t | -1.47 [-2.41, -0.28]t better | +0.24 [-0.06, +0.46]d | +2.14 [+1.77, +2.49]t | +1.68 [+0.35, +2.96]t better | +2.08 [+0.96, +3.32]t worse | -0.47 [-0.77, -0.22]d better |
| q0.3 (51.31%) | +1.19 [+0.18, +2.02]t better | -1.34 [-3.39, +0.27]t | +0.22 [-0.03, +0.46]d | +2.20 [+1.86, +2.55]d | +2.42 [+1.36, +3.60]t better | +2.49 [+1.42, +3.64]d worse | -0.30 [-0.61, +0.08]d |
| q0.45 (70.19%) | -0.60 [-1.25, +0.04]d | -0.42 [-2.35, +1.22]d | +0.40 [+0.19, +0.62]d worse | +1.17 [+0.60, +1.85]t | +0.54 [-0.01, +0.98]d | +2.90 [+1.62, +4.43]t worse | -0.18 [-0.34, -0.01]d better |
| q0.6 (83.01%) | outside G1's range (79.26%) | | | | outside G3's range (82.38%) | | |

Other differences, from `work/tables_g4.md`:
- *Net PnL vs G1*: no difference except at 26.7%, where G4 is lower by $0.84M [-1.75, -0.06]t.
- *Notional clipped vs G1*: G4 clips more at 6.4-39.2% (+0.3 to +2.0 pp).
- *G2*: G4 beats G2 on liquidations avoided at every level (+1.2 to +8.5 pp).

## E. With the distance monitor (g4mon)

### E1. g4mon arms

The monitor alone (mon_m5_15) avoids 80.99% [79.00, 83.36]d, destroys 89.10% of R0's collateral, has 7.18% of
episodes losing half, and has net PnL of -$3.132M [-6.520, -0.875]t vs R0. Source: `results.json` -> arms.

| Arm | Orders cut | Notional clipped | Refused outright (% of orders) | Liq. avoided | Liq./episode | Destroyed, % of R0 | Losing half | Net PnL vs R0, $M |
|---|---|---|---|---|---|---|---|---|
| g4mon_q0.03 | 6.10% [5.33, 7.11]t | 1.19% [0.78, 1.75]d | 0.27% [0.18, 0.36]t | 86.97% [85.05, 88.93]d | 0.0695 | 88.87% [85.16, 93.34]t | 6.81% [5.49, 8.24]d | -3.043 [-6.438, -0.755]t |
| g4mon_q0.06 | 10.42% [9.33, 11.77]t | 2.79% [1.82, 3.72]t | 0.45% [0.31, 0.58]t | 89.61% [87.60, 91.75]d | 0.0554 | 88.53% [84.79, 93.04]t | 6.55% [5.25, 7.97]d | -2.917 [-6.295, -0.694]t |
| g4mon_q0.1 | 15.83% [14.54, 17.51]t | 5.64% [3.76, 7.31]t | 0.70% [0.53, 0.86]t | 90.97% [88.87, 92.85]d | 0.0482 | 87.96% [84.21, 92.53]t | 6.33% [5.02, 7.76]d | -2.735 [-6.078, -0.487]t |
| g4mon_q0.15 | 23.28% [21.54, 25.29]t | 10.38% [7.18, 13.18]t | 1.19% [0.91, 1.43]t | 91.83% [89.73, 93.74]d | 0.0436 | 86.86% [83.00, 91.63]t | 6.10% [4.83, 7.47]d | -2.287 [-5.544, -0.048]t |
| g4mon_q0.22 | 35.83% [33.87, 38.17]t | 19.51% [14.02, 23.99]t | 2.93% [2.47, 3.35]t | 92.74% [90.96, 94.41]d | 0.0387 | 84.57% [80.25, 89.81]t | 5.57% [4.41, 6.78]d | -1.499 [-4.414, +1.041]d |
| g4mon_q0.3 | 49.60% [47.12, 52.02]t | 30.74% [23.37, 36.48]t | 6.80% [6.00, 7.53]t | 94.27% [93.05, 95.45]d | 0.0306 | 79.92% [74.94, 85.74]t | 4.76% [3.81, 5.67]d | -0.842 [-4.175, +1.606]t |
| g4mon_q0.45 | 70.08% [68.30, 71.57]t | 51.72% [44.83, 57.85]t | 18.50% [17.05, 20.08]t | 97.02% [96.42, 97.48]t | 0.0159 | 64.35% [58.25, 69.97]t | 2.60% [2.21, 3.02]d | +0.083 [-3.672, +2.962]t |
| g4mon_q0.6 | 83.00% [81.81, 84.31]t | 66.71% [59.18, 72.20]t | 37.95% [36.14, 40.00]t | 98.15% [97.61, 98.78]t | 0.0099 | 47.75% [41.62, 54.14]t | 0.96% [0.78, 1.15]d | -3.455 [-9.977, +2.153]d |

### E2. g4mon minus the dense cap + monitor frontier, and minus G1 + monitor, at g4mon's orders cut

Source: `results.json` -> matched["g4mon_q*|capmon_dense|orders_cut"] and matched["g4mon_q*|g1mon|orders_cut"].

| Arm (orders cut) | vs cap+mon: liq. avoided (g4mon / frontier / diff) | Destroyed | Losing half | vs G1+mon: liq. avoided (g4mon / G1mon / diff) | Destroyed | Losing half | Net PnL vs G1mon |
|---|---|---|---|---|---|---|---|
| q0.03 (6.10%) | 86.97 / 85.12 / +1.85 [+1.26, +2.34]d better | -0.01 [-0.12, +0.07]t | -0.14 [-0.23, -0.05]d better | 86.97 / 86.50 / +0.47 [+0.12, +0.83]t better | -0.08 [-0.23, +0.02]t | +0.08 [-0.00, +0.16]t | +0.040 [-0.010, +0.105]t |
| q0.06 (10.42%) | 89.61 / 88.03 / +1.58 [+0.93, +2.09]d better | -0.17 [-0.31, -0.05]t better | -0.22 [-0.34, -0.09]d better | 89.61 / 89.07 / +0.54 [+0.21, +0.88]d better | -0.18 [-0.32, -0.07]t better | +0.06 [-0.02, +0.13]t | +0.090 [+0.042, +0.148]t better |
| q0.1 (15.83%) | 90.97 / 91.04 / -0.07 [-0.31, +0.23]t | +0.00 [-0.17, +0.20]t | -0.11 [-0.19, -0.02]d better | 90.97 / 90.85 / +0.12 [-0.10, +0.36]d | -0.36 [-0.57, -0.19]t better | +0.05 [-0.01, +0.11]t | +0.128 [-0.008, +0.239]d |
| q0.15 (23.28%) | 91.83 / 91.60 / +0.23 [-0.01, +0.46]d | -0.48 [-0.92, -0.09]t better | -0.20 [-0.27, -0.13]d better | 91.83 / 91.75 / +0.09 [-0.11, +0.31]d | -0.70 [-1.11, -0.31]t better | +0.03 [-0.04, +0.11]d | +0.277 [-0.016, +0.673]t |
| q0.22 (35.83%) | 92.74 / 92.12 / +0.62 [+0.26, +1.07]d better | -0.80 [-1.86, +0.01]t | -0.41 [-0.68, -0.20]d better | 92.74 / 92.72 / +0.02 [-0.20, +0.24]t | -0.80 [-1.74, +0.06]t | -0.06 [-0.21, +0.06]d | +0.388 [+0.003, +0.851]t better |
| q0.3 (49.60%) | 94.27 / 93.10 / +1.17 [+0.63, +1.80]d better | -2.19 [-3.67, -0.80]t better | -0.67 [-1.05, -0.33]d better | 94.27 / 94.15 / +0.12 [-0.18, +0.39]d | -0.48 [-1.69, +0.74]t | +0.14 [-0.01, +0.30]d | +0.311 [-0.145, +0.810]t |
| q0.45 (70.08%) | 97.02 / 96.98 / +0.05 [-0.38, +0.51]d | -0.27 [-2.55, +2.41]t | -0.06 [-0.43, +0.28]d | 97.02 / 96.80 / +0.22 [-0.20, +0.65]d | -0.80 [-2.48, +0.50]d | +0.37 [+0.18, +0.57]d worse | +1.434 [-0.691, +3.817]t |
| q0.6 (83.00%) | outside range | | | outside range | | | |

### E3. At G1 + monitor's three levels (g4mon interpolated at G1mon's orders cut)

The paper compares G1 + monitor at 12.9% (90.3%) with cap + monitor 75x (10.18%, 87.89%) and 60x (13.82%, 90.11%).
Source: `results.json` -> at_g1_levels["g1mon_q*"].

| Orders cut | Comparison | Liq. avoided: left / right / diff | Destroyed | Losing half | Notional clipped | Net PnL |
|---|---|---|---|---|---|---|
| 12.91% | g4mon minus cap+mon | 90.24 / 89.56 / +0.68 [+0.30, +1.01]d better | -0.16 [-0.32, -0.01]t better | -0.18 [-0.27, -0.07]d better | -0.05 [-0.92, +0.76]t | +0.066 [-0.020, +0.160]t |
| 12.91% | g1mon minus cap+mon | 90.33 / 89.56 / +0.78 [+0.36, +1.17]d better | +0.13 [-0.06, +0.29]d | -0.24 [-0.32, -0.14]t better | -1.44 [-2.10, -0.73]d | -0.058 [-0.152, +0.032]d |
| 12.91% | g4mon minus g1mon | 90.24 / 90.33 / -0.10 [-0.34, +0.17]d no difference | -0.29 [-0.45, -0.16]t better | +0.06 [-0.01, +0.13]t | +1.40 [+0.77, +2.16]d | +0.125 [+0.041, +0.203]d better |
| 29.96% | g4mon minus cap+mon | 92.32 / 91.97 / +0.35 [+0.12, +0.62]d better | -0.54 [-1.14, +0.03]t | -0.29 [-0.45, -0.16]d better | -1.88 [-3.44, -0.34]t | +0.037 [-0.205, +0.343]t |
| 29.96% | g1mon minus cap+mon | 92.19 / 91.97 / +0.22 [+0.07, +0.38]t better | +0.57 [+0.20, +0.89]t worse | -0.18 [-0.30, -0.05]d better | -4.96 [-6.68, -3.55]d | -0.343 [-0.603, -0.111]t worse |
| 29.96% | g4mon minus g1mon | 92.32 / 92.19 / +0.13 [-0.09, +0.32]d no difference | -1.11 [-1.76, -0.43]t better | -0.11 [-0.23, -0.03]d better | +3.07 [+1.49, +4.64]t | +0.380 [+0.044, +0.804]t better |
| 44.96% | g4mon minus cap+mon | 93.75 / 92.62 / +1.13 [+0.65, +1.72]d better | -2.39 [-3.72, -1.30]t better | -0.71 [-1.04, -0.41]d better | -1.14 [-2.89, +0.25]t | -0.203 [-0.620, +0.270]t |
| 44.96% | g1mon minus cap+mon | 93.55 / 92.62 / +0.93 [+0.63, +1.33]d better | -0.68 [-1.28, -0.05]d better | -0.58 [-0.86, -0.28]d better | -2.20 [-3.48, -1.11]d | -0.463 [-0.822, -0.123]d worse |
| 44.96% | g4mon minus g1mon | 93.75 / 93.55 / +0.20 [-0.15, +0.54]d no difference | -1.71 [-2.81, -0.68]t better | -0.13 [-0.33, +0.04]d | +1.06 [-0.19, +2.31]t | +0.261 [-0.130, +0.780]t |

Against G3 + monitor, g4mon is worse on liquidations avoided at 6.1-23.3% (-0.2 to -0.7 pp), equal from 35.8% up, and
destroys more collateral at every level (+0.2 to +3.1 pp) (`work/tables_g4.md`).

## F. How the gates cut (sized orders, episode-weighted)

Source: `results.json` -> gate_diagnostics; refusal for the caps from `work/tables_g4.md`.

- **Refusals.** G4 refuses an order in full far more often than the other gates, as a share of the orders it cuts:
  - G4: 14.3-16.8% at levels up to q0.3, rising to 26.7% and 45.8% at q0.45 and q0.6;
  - G1: 7.8-10.0%; G3: 5.0-7.5%; the caps: about 2%.
- **Size of the cuts.** Among the orders it cuts, G4 keeps a smaller tenth: a mean kept fraction of 0.487 at q0.1,
  against 0.554 for G1.
- **Effect of the monitor.** With the monitor, G4's full refusals fall to 4.3-5.1% of cut orders at light levels,
  because the monitor's earlier trims lower the post-order scores.

This explains why G4 has more "refused outright" and more "notional clipped" than G1 at matched orders cut.

## Caveats

1. **The cap frontier is jagged.** Comparisons against the dense cap use piecewise-linear interpolation, and the
   frontier is not smooth: from 60x to 50x, orders cut moves 15.95% -> 18.27% while liquidations avoided jumps
   17.99% -> 24.24%. G4-versus-cap verdicts at single levels therefore depend on where each G4 arm lands; g4_q0.1, at
   18.18%, sits on the 50x point, hence "no difference" there. The light-cut advantage is consistent across 6.4%,
   11.6%, 14.9% (interpolated) and 26.7%.
2. **G4 at G1's three levels is interpolated, not replayed.** It is linear along G4's own frontier, between the
   neighbouring G4 replays (for example q0.06 at 11.6% and q0.1 at 18.2% for the 14.9% point). It is not a replay at a
   threshold that hits 14.9% exactly.
3. **No correction for multiple comparisons.** Many comparisons are made (8 levels x 4 families x several measures)
   with 95% intervals and no adjustment. Read borderline results as marginal, in particular G4 minus G1 at 14.9%
   (-0.83, upper bound -0.003 pp) and G4 minus G1 at 18.2% (upper bound -0.08 pp).
4. **Thresholds drift on the test quarter.** The thresholds come from training rows. On test decision rows, G4's
   thresholds put 6.9-85.6% of rows above the cut against the nominal 3-60%, and they cut more test orders than G1's
   at the same nominal level. Matched comparisons remove this effect, but the nominal levels are not the same
   operating points across gates.
5. **Missing refusal data with the monitor.** "Refused outright" with the monitor can be reported for g4mon only. The
   builder's team stage saved no kept fractions for g1mon, g3mon or capmon, so those differences are n/a. For the
   no-monitor caps, refusal counts come from this folder's re-run of the 14 dense caps. Their harm and cost rows equal
   the stored rows.
6. **Net PnL is noisy.** Intervals on net PnL vs R0 are wide (several $M at heavy cuts). Most G4-versus-G1 and
   G4-versus-cap net differences cannot be distinguished from zero.
7. **G4 and G1 are close.** Their scores have a Spearman correlation of 0.951 on test decision rows, so small
   differences between them are expected. One quarter (Q4 2024) and one engine (fixed, LIQ_FIXES=AB) are covered.
8. **Off the frontier at q0.6.** The q0.6 arms (83.0% of orders cut) lie beyond the end of every comparison
   frontier: cap 5x cuts 79.43%, G1 q0.6 79.26%, G3 q0.6 82.38%. They are reported on their own only.
9. **The replays ran on the cluster.** They ran on Linux with 48 workers; the per-episode replays do not depend on
   the worker count. On the three smoke shards, the cluster rows match the local macOS rows to <= 1.5e-8, and the
   builder rows reproduce to 1.3e-10 $ on all 19,421 episodes.

## Files

All in `midterm_followups/g4_gate`:
- `g4lib.py`: the G4 scorer and gate.
- `thresholds_g4.py` -> `work/thresholds_g4.json`.
- `run_g4.py` -> `work/arms_g4main-*.parquet`, `work/arms_g4team-*.parquet`, `work/kept_g4*.pkl`; logs
  `work/*_ciai.log`.
- `analyze_g4.py` -> `results.json`, `work/tables_g4.md`.
- `summarize_g4.py` -> the `summary` and `provenance` blocks in `results.json`.
- `results.md`: this file.
