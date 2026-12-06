# Collateral-aware gates (GH, GC, GE) on the test quarter

Mid-term follow-up `collateral_gate`, 2026-10-23. Test quarter: 19,421 episodes that start and end 2024-10-01 .. 2025-01-01.
Every arm below covers all 19,421 (the analysis asserts this per arm). No 2025+ data is used.

## 1. Bottom line

The question was whether a gate that knows about collateral beats the leg cap on **collateral destroyed** at any level.
The answer is yes for all three families, but only GH does it while also avoiding more liquidations than both the cap
and G1.

- **GH (y_half HGB as the score) beats the dense cap on both collateral destroyed and liquidations.** Matched on orders cut, GH
  destroys less than the dense cap at four levels (GH minus cap): -0.35 [-0.69, -0.10], -0.79 [-1.45, -0.33], -1.16 [-2.02, -0.37] and
  -1.65 [-2.84, -0.54] points of R0's destroyed collateral at 3.0%, 7.8%, 14.3% and 21.7% of orders cut. At the same levels
  GH also avoids more liquidations: +1.6 to +6.4 points. GH also beats G1. At matched orders cut it destroys less at six
  levels (-0.39 to -2.96) and avoids more liquidations at four (+0.95 [+0.50, +1.44] to +2.16 [+1.27, +3.18]). It is the only
  family here that improves on G1 on both metrics.
- **GC (y24 HGB refitted with weights w x collateral) gives a small gain at light cutting and loses at heavy cutting.**
  Against the dense cap it destroys less at 4.0-14.3% of orders cut: -0.32 [-0.75, -0.005], -0.43 [-0.90, -0.07] and
  -0.61 [-1.14, -0.11]. Its liquidations are not different from the cap's. From 32.7% of orders cut onward it destroys
  **more**: +3.2 to +10.4 points. Against G1 it avoids fewer liquidations at 4-33% of orders cut (-1.2 to -3.8 points).
  The refit rests on very few effective rows: Kish ESS 1,066 of 113,818, and 263 in the validation split.
- **GE (G1 probability x collateral at stake, in USD) cuts destroyed collateral by a large margin, but mainly by shrinking
  big positions.** Matched on orders cut it destroys 20-64 points less than the dense cap and than G1 at every
  in-range level. It also avoids 3-30 points fewer liquidations, and every one of those differences is significant.
  GE cuts few orders but most of the notional: at 19.4% of orders cut it clips 56.6% of notional, removes 38.8% of
  exposure and posts $376M instead of $537M. **Matched on notional clipped**, its advantage on destroyed collateral is
  not significant (-3.3 [-7.7, +1.9], -3.2 [-7.8, +2.0], -3.8 [-9.1, +2.3]) and it avoids 72-84 points fewer
  liquidations. GE is a dollar-size limit, not a better predictor of losses.
- **The reference reproduces.** G1 at 14.9% of orders cut minus the dense cap is +4.33 [+3.15, +5.57] points of liquidations,
  against the paper's +4.3 [+3.1, +5.6]. G1 itself never beats the dense cap on destroyed collateral: +0.05 to +2.94,
  and it is significantly worse at 33.5%, 47.2% and 65.8% of orders cut.

## 2. What was run, and where the numbers come from

| Step | Code | Output | Where it ran |
|---|---|---|---|
| GH / GE thresholds | `thresholds_he.py` | `work/thresholds_he.json` | builder, locally |
| GC refit, GC thresholds, refit check | `fit_gc.py` | `work/gc_model.pkl`, `work/thresholds_gc.json`, `work/fit_gc_check.json`, log `work/fit_gc_ciai.log` | DANA cluster |
| Smoke run (3 smallest shards) and automatic check | `run_cgate.py FAMS 3 smoke`, `smoke_check.py` | `work/smoke/`, start of `work/run_*_ciai.log` | DANA cluster |
| Full replay, 107 shards, 48 workers | `run_cgate.py gc all`, `run_cgate.py gh,ge all` | `work/arms_cgate_{gc,ghge}-*.parquet` (107 each), `work/kept_cgate_*-*.pkl`, logs `work/run_gc_ciai.log`, `work/run_ghge_ciai.log` | DANA cluster |
| Analysis (this follow-up) | `analyze_cgate.py` | `results.json`, `tables_cgate.md` (every comparison, both CIs), `frontier_cgate.csv` | locally, about 4 s |
| Headline block and the tables below | `headline_cgate.py` | `results.json["headline"]` | locally |

The builder's scripts ran on the cluster without changes, except for three things: absolute paths were rewritten, the
worker count was set to 48, and `smoke_check.py`'s tolerance was relaxed from an exact match to 1e-6. The relaxation was
needed because Linux and macOS floating point differ by about 1e-9. Both smoke checks passed. In each, the check arm
`g1chk_q0.15` (G1 run through this code path) matched `liquidation_policy/work/arms_main` `g1_q0.15` on every numeric
field, with a worst difference of 9.3e-10 dollars (shard 00101). Every arm covers every episode of its shard. Both full
runs finished 19,421 episodes on 107/107 shards with engine fixes AB. The logs contain no traceback. The only warnings are
the known `policy_lib.py:280` divide-by-zero in `leg_share_acct`, which `np.maximum` already handles. No replay was
re-run for this write-up.

## 3. Method

**Gate rule** (same as G1, `policy_lib.gate`): for each increase order, the leg's state after the order is scored at
each candidate tenth 1.0, 0.9, ..., 0.1 (`policy_lib.candidate_state` + `fast_transform`). The gate keeps the largest
tenth whose score is <= the threshold and refuses the order if no tenth passes. There is no monitor, so this is the
main-arm code path of `run_policy.py`. The engine is `sim_engine_fixed.py` with `LIQ_FIXES=AB`.

**Scores** (`cg_lib.py`):

- **GH**: P(the leg ends with >= 50% of its posted collateral destroyed), from the stored `('y_half', 'A+S+T', 'hgb')`
  model in `liquidation_hazard/work/models.pkl`.
- **GC**: P(y24) from an HGB on A+S+T refitted with sample weights w x coll (section 4).
- **GE**: expected collateral lost in USD, G1's probability `('y24', 'A+S+T', 'hgb')` x max(coll, 0). Here coll is the
  collateral in the position after the order: `post_coll` in the training rows, and the same quantity at each candidate
  tenth in the replay. Smaller tenths carry less collateral, so GE also scales orders down by size.

**Thresholds** come from training rows only. Each is the weighted quantile (weights w) of the family's score on
`liquidation_hazard/work/rows_train.parquet` (113,818 rows; latest start 2024-09-30 23:51 UTC) at 1 - q, for
q in {0.03, 0.06, 0.10, 0.15, 0.22, 0.30, 0.45, 0.60}. This is the rule in `thresholds.py`. For GC the quantile weights
are plain w, not the collateral weights, so the cut share is a share of decisions, as it is for G1. Two checks are in
`work/thresholds_he.json`: G1's thresholds recomputed with this code differ from `liquidation_policy/work/thresholds.json`
by at most 0, and GH's fast-transform score differs from `HazardModel.predict` on the test rows by at most 0.

| q (train cut) | 0.03 | 0.06 | 0.10 | 0.15 | 0.22 | 0.30 | 0.45 | 0.60 |
|---|---|---|---|---|---|---|---|---|
| GH (probability) | 0.6440 | 0.5386 | 0.4491 | 0.3717 | 0.2884 | 0.2111 | 0.0935 | 0.0200 |
| GC (probability) | 0.5696 | 0.4306 | 0.3061 | 0.1957 | 0.0939 | 0.0319 | 0.00364 | 0.00072 |
| GE (USD) | 534.0 | 211.0 | 94.7 | 43.8 | 17.0 | 6.51 | 1.06 | 0.081 |
| G1 (reference) | 0.5637 | 0.4293 | 0.3157 | 0.2059 | 0.0962 | 0.0283 | 0.00347 | 0.00075 |

**Analysis conventions** are `liquidation_policy/analyze.py`'s, copied verbatim into `analyze_cgate.py`:

- Episodes are the R0 rows of `arms_main`, sorted by (account, episode).
- Trader-capped weights: w = min(1, 10 / the trader's test-quarter episodes). There are 9,176 traders and 92 start days.
- Bootstraps: 200 whole-trader draws (`default_rng(0)`) and 200 calendar-day-of-start draws (`default_rng(1)`). These are
  the same draws as `analyze.py`. Every difference is paired inside each draw, and **the wider of the two 95% intervals
  is reported**.
- Matched comparison: the comparison frontier (anchored at R0) is linearly interpolated at the arm's own cost, separately
  in every bootstrap draw. An arm outside the frontier's range gets no value.
- Primary cost: **orders cut**, the share of R0's increase orders that are cut or refused. Secondary cost:
  **notional clipped**.

**Frontiers**:

- `cap_dense` is R0 plus 14 leg caps, N in {100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5}. Nine come from the
  builder's `arms_main` and five from the verifier's `verify/work/arms_extra`. This is the union of `frontier.csv` and
  `verify/frontier_extra.csv`.
- `g1` is R0 plus G1's 8 thresholds.
- Comparisons against the builder's 9-point cap are also in `tables_cgate.md`, for reference only.

"Destroyed, % of R0" is the weighted sum of collateral destroyed across episodes divided by R0's ($42.77M). A negative
difference means the gate destroys less than the cap or G1 does at the same cost. "Better" or "worse" below means the
wider 95% interval excludes zero. Bold marks such cells.

## 4. The GC refit

`fit_gc.py` repeats `liquidation_hazard/fit_models.py`'s HGB procedure exactly. The inputs are `rows.parquet` with
period == 'train' (113,818 rows, 23,344 traders) and features A+S+T (39). The HGB settings are learning_rate 0.05,
max_leaf_nodes 15, min_samples_leaf 100, l2 1.0, native categoricals, no internal early stopping and random_state 0. The
number of iterations is chosen on 20% of training traders held out with `default_rng(5)` (4,668 traders, 23,615 rows),
by staged weighted log loss: it = max(argmin + 1, 10). The model is then refitted on all training rows. The **only**
change is the sample weight: w x coll, rescaled so that it sums to the same total as w (50,434). The held-out loss uses
the same collateral weights.

| | Plain w (check) | Stored G1 model | GC (w x coll) |
|---|---|---|---|
| Iterations | **490** | 490 | **432** |
| Held-out weighted log loss | 0.154617 | 0.154617 | 0.027146 (collateral-weighted, so not comparable) |
| Max abs difference of test predictions from the stored model | **0.0** | | |
| Max abs difference from `preds_test.parquet` | **1.1e-16** | | |

**The plain-w refit reproduces the stored model** (`reproduces: true` in `work/fit_gc_check.json`): the same iteration
count, the same held-out loss to 2e-17 and identical test predictions. Any difference in GC therefore comes from the
weights alone.

The weights are very concentrated. Kish effective sample size is 1,066 under w x coll against 61,365 under w. The top 1%
of rows carry 62.7% of the weight and the top 10% carry 94.2%. The held-out split has an ESS of 263. The weighted y24 rate
falls from 8.0% to 2.7%, because large-collateral positions are rarely liquidated within 24 h. Descriptively, on the
test rows, GC ranks about as well as G1: weighted AUROC for y24 is 0.876 against G1's 0.885, and with weights w x coll it
is 0.956 against 0.955. GH scores 0.835 and 0.921, and GE (a USD amount) 0.716 and 0.805. These numbers choose nothing.

## 5. Results

### 5.1 Against the dense 14-point cap, matched on orders cut (primary)

Points of R0. Each interval is the wider of the trader and calendar-day 95% intervals. G1 rows are the reference and
reproduce `liquidation_policy/results.md` section 8.3 (same point estimates; intervals within 0.3 points, because the
verifier used different seeds).

| Arm | Orders cut | Notional clipped | Destroyed % of R0 | Liq. avoided | Destroyed: arm - frontier | Liq. avoided: arm - frontier |
|---|---|---|---|---|---|---|
| gh_q0.03 | 3.0% | 0.3% | 99.6% | 4.1% | **-0.35 [-0.69, -0.10]** | **+1.59 [+1.14, +2.07]** |
| gh_q0.06 | 7.8% | 1.5% | 99.2% | 11.7% | **-0.79 [-1.45, -0.33]** | **+4.92 [+3.87, +6.12]** |
| gh_q0.1 | 14.3% | 3.3% | 98.5% | 21.3% | **-1.16 [-2.02, -0.37]** | **+6.35 [+4.29, +8.26]** |
| gh_q0.15 | 21.7% | 6.4% | 96.5% | 33.9% | **-1.65 [-2.84, -0.54]** | **+5.76 [+3.71, +7.25]** |
| gh_q0.22 | 31.3% | 11.6% | 93.2% | 49.3% | -1.09 [-3.06, +0.98] | **+5.31 [+1.29, +8.23]** |
| gh_q0.3 | 42.4% | 19.6% | 87.3% | 64.5% | -1.03 [-3.30, +1.03] | **+2.88 [+0.04, +5.02]** |
| gh_q0.45 | 65.0% | 42.9% | 67.0% | 87.6% | -2.26 [-8.99, +3.61] | -0.74 [-2.33, +0.74] |
| gh_q0.6 | 85.5% | 71.5% | 38.9% | 97.2% | outside range | outside range |
| gc_q0.03 | 4.0% | 0.5% | 99.7% | 3.0% | **-0.32 [-0.75, -0.005]** | -0.43 [-0.98, +0.09] |
| gc_q0.06 | 8.3% | 1.2% | 99.5% | 7.7% | **-0.43 [-0.90, -0.07]** | +0.60 [-0.29, +1.64] |
| gc_q0.1 | 14.3% | 2.5% | 99.0% | 15.7% | **-0.61 [-1.14, -0.11]** | +0.71 [-0.43, +2.09] |
| gc_q0.15 | 22.1% | 4.5% | 98.3% | 28.9% | +0.26 [-0.50, +1.20] | +0.34 [-0.82, +1.78] |
| gc_q0.22 | 32.7% | 9.0% | 96.5% | 48.3% | **+3.21 [+1.70, +4.93]** | +0.85 [-1.22, +2.72] |
| gc_q0.3 | 44.4% | 17.0% | 92.8% | 67.5% | **+5.27 [+3.18, +8.42]** | **+4.11 [+2.13, +5.44]** |
| gc_q0.45 | 62.2% | 32.6% | 82.0% | 86.7% | **+10.06 [+7.52, +12.90]** | +0.38 [-0.84, +1.47] |
| gc_q0.6 | 74.5% | 44.8% | 70.7% | 94.9% | **+10.40 [+6.91, +14.85]** | -0.18 [-0.87, +0.62] |
| ge_q0.03 | 6.1% | 32.0% | 79.8% | 2.2% | **-20.14 [-26.18, -14.78]** | **-3.02 [-4.45, -1.86]** |
| ge_q0.06 | 11.8% | 45.1% | 68.1% | 5.4% | **-31.82 [-38.69, -25.02]** | **-5.11 [-9.08, -3.26]** |
| ge_q0.1 | 19.4% | 56.6% | 56.5% | 11.4% | **-42.08 [-49.60, -34.21]** | **-14.20 [-17.27, -9.91]** |
| ge_q0.15 | 28.5% | 67.2% | 45.5% | 19.9% | **-50.84 [-59.66, -42.46]** | **-17.02 [-23.92, -13.15]** |
| ge_q0.22 | 41.0% | 78.4% | 29.7% | 33.8% | **-59.14 [-66.08, -51.40]** | **-26.65 [-29.78, -23.74]** |
| ge_q0.3 | 54.0% | 87.1% | 17.1% | 49.2% | **-62.73 [-68.63, -55.21]** | **-29.84 [-32.72, -26.91]** |
| ge_q0.45 | 74.4% | 96.5% | 4.4% | 75.9% | **-56.06 [-61.75, -49.41]** | **-19.10 [-20.92, -17.31]** |
| ge_q0.6 | 90.3% | 99.5% | 0.4% | 91.7% | outside range | outside range |
| g1_q0.03 | 4.2% | 0.4% | 100.0% | 4.4% | +0.05 [-0.09, +0.21] | **+0.87 [+0.34, +1.45]** |
| g1_q0.06 | 9.1% | 1.4% | 100.4% | 11.3% | +0.43 [-0.23, +1.66] | **+3.43 [+2.56, +4.37]** |
| g1_q0.1 | 14.9% | 3.2% | 100.0% | 20.4% | +0.37 [-0.35, +1.77] | **+4.33 [+3.15, +5.57]** |
| g1_q0.15 | 22.4% | 6.4% | 98.5% | 33.1% | +0.56 [-0.50, +1.76] | **+4.09 [+2.75, +5.25]** |
| g1_q0.22 | 33.5% | 13.5% | 95.6% | 50.8% | **+2.94 [+1.16, +4.91]** | +1.18 [-1.02, +3.21] |
| g1_q0.3 | 47.2% | 27.2% | 87.1% | 69.9% | **+1.86 [+0.38, +3.95]** | -0.09 [-2.00, +1.85] |
| g1_q0.45 | 65.8% | 46.0% | 70.5% | 88.9% | **+2.07 [+0.29, +4.19]** | +0.01 [-1.00, +1.11] |
| g1_q0.6 | 79.3% | 62.5% | 52.4% | 95.9% | +2.37 [-0.74, +5.10] | **-1.08 [-1.44, -0.70]** |

### 5.2 Against G1 (8 thresholds), matched on orders cut (primary)

| Arm | Orders cut | Notional clipped | Destroyed % of R0 | Liq. avoided | Destroyed: arm - frontier | Liq. avoided: arm - frontier |
|---|---|---|---|---|---|---|
| gh_q0.03 | 3.0% | 0.3% | 99.6% | 4.1% | **-0.39 [-0.76, -0.13]** | **+0.95 [+0.50, +1.44]** |
| gh_q0.06 | 7.8% | 1.5% | 99.2% | 11.7% | **-1.12 [-2.02, -0.41]** | **+2.16 [+1.27, +3.18]** |
| gh_q0.1 | 14.3% | 3.3% | 98.5% | 21.3% | **-1.51 [-2.66, -0.54]** | **+1.85 [+0.75, +3.01]** |
| gh_q0.15 | 21.7% | 6.4% | 96.5% | 33.9% | **-2.20 [-3.53, -1.01]** | **+2.09 [+0.68, +3.48]** |
| gh_q0.22 | 31.3% | 11.6% | 93.2% | 49.3% | **-2.96 [-4.81, -1.20]** | +1.97 [-0.08, +3.89] |
| gh_q0.3 | 42.4% | 19.6% | 87.3% | 64.5% | **-2.80 [-4.71, -0.89]** | +1.41 [-0.61, +3.21] |
| gh_q0.45 | 65.0% | 42.9% | 67.0% | 87.6% | -4.29 [-11.36, +0.69] | -0.49 [-1.65, +0.93] |
| gh_q0.6 | 85.5% | 71.5% | 38.9% | 97.2% | outside range | outside range |
| gc_q0.03 | 4.0% | 0.5% | 99.7% | 3.0% | **-0.37 [-0.77, -0.09]** | **-1.28 [-1.83, -0.63]** |
| gc_q0.06 | 8.3% | 1.2% | 99.5% | 7.7% | **-0.80 [-1.79, -0.14]** | **-2.38 [-3.15, -1.55]** |
| gc_q0.1 | 14.3% | 2.5% | 99.0% | 15.7% | **-0.95 [-2.20, -0.18]** | **-3.78 [-4.65, -2.91]** |
| gc_q0.15 | 22.1% | 4.5% | 98.3% | 28.9% | -0.29 [-1.59, +0.72] | **-3.53 [-4.39, -2.43]** |
| gc_q0.22 | 32.7% | 9.0% | 96.5% | 48.3% | +0.69 [-1.24, +2.13] | **-1.21 [-1.99, -0.21]** |
| gc_q0.3 | 44.4% | 17.0% | 92.8% | 67.5% | **+3.97 [+2.44, +5.64]** | **+1.61 [+0.73, +2.36]** |
| gc_q0.45 | 62.2% | 32.6% | 82.0% | 86.7% | **+8.21 [+6.41, +10.15]** | **+1.46 [+0.67, +2.24]** |
| gc_q0.6 | 74.5% | 44.8% | 70.7% | 94.9% | **+11.93 [+9.30, +14.95]** | **+1.49 [+1.01, +1.98]** |
| ge_q0.03 | 6.1% | 32.0% | 79.8% | 2.2% | **-20.34 [-26.26, -14.98]** | **-4.90 [-7.15, -3.21]** |
| ge_q0.06 | 11.8% | 45.1% | 68.1% | 5.4% | **-32.07 [-38.90, -24.76]** | **-10.22 [-13.35, -7.56]** |
| ge_q0.1 | 19.4% | 56.6% | 56.5% | 11.4% | **-42.60 [-50.17, -34.58]** | **-16.67 [-20.59, -12.80]** |
| ge_q0.15 | 28.5% | 67.2% | 45.5% | 19.9% | **-51.40 [-60.75, -42.62]** | **-22.87 [-26.20, -19.35]** |
| ge_q0.22 | 41.0% | 78.4% | 29.7% | 33.8% | **-61.24 [-68.35, -53.79]** | **-27.43 [-30.68, -24.36]** |
| ge_q0.3 | 54.0% | 87.1% | 17.1% | 49.2% | **-63.98 [-69.41, -56.39]** | **-27.59 [-30.15, -25.27]** |
| ge_q0.45 | 74.4% | 96.5% | 4.4% | 75.9% | **-54.57 [-60.54, -49.37]** | **-17.45 [-19.21, -16.06]** |
| ge_q0.6 | 90.3% | 99.5% | 0.4% | 91.7% | outside range | outside range |

### 5.3 Matched on notional clipped (secondary): the check that exposes GE

GE cuts mainly the largest orders. Its orders-cut cost is therefore small relative to the dollars it removes: 6.1% of
orders against 32.0% of notional at q = 0.03. The tightest cap (5x) clips 65.5% of notional. GE goes past that from q = 0.15 (67.2%), so only three
GE levels can be matched.

| Arm | Orders cut | Notional clipped | Destroyed % of R0 | Liq. avoided | Destroyed: arm - frontier | Liq. avoided: arm - frontier |
|---|---|---|---|---|---|---|
| gh_q0.03 | 3.0% | 0.3% | 99.6% | 4.1% | **-0.35 [-0.70, -0.12]** | **+2.74 [+1.82, +3.61]** |
| gh_q0.06 | 7.8% | 1.5% | 99.2% | 11.7% | **-0.79 [-1.43, -0.35]** | **+5.75 [+3.33, +7.76]** |
| gh_q0.1 | 14.3% | 3.3% | 98.5% | 21.3% | **-1.33 [-2.15, -0.64]** | **+8.89 [+6.33, +10.92]** |
| gh_q0.15 | 21.7% | 6.4% | 96.5% | 33.9% | **-2.68 [-3.76, -1.67]** | **+12.90 [+9.41, +15.86]** |
| gh_q0.22 | 31.3% | 11.6% | 93.2% | 49.3% | **-3.84 [-5.82, -2.10]** | **+15.01 [+10.95, +19.49]** |
| gh_q0.3 | 42.4% | 19.6% | 87.3% | 64.5% | **-4.72 [-6.82, -3.10]** | **+12.80 [+8.03, +17.65]** |
| gh_q0.45 | 65.0% | 42.9% | 67.0% | 87.6% | **-6.42 [-10.25, -2.41]** | +2.31 [-2.05, +5.75] |
| gh_q0.6 | 85.5% | 71.5% | 38.9% | 97.2% | outside range | outside range |
| gc_q0.03 | 4.0% | 0.5% | 99.7% | 3.0% | **-0.32 [-0.75, -0.01]** | +0.90 [-0.07, +1.59] |
| gc_q0.06 | 8.3% | 1.2% | 99.5% | 7.7% | **-0.44 [-0.87, -0.12]** | **+2.71 [+0.93, +4.15]** |
| gc_q0.1 | 14.3% | 2.5% | 99.0% | 15.7% | **-0.93 [-1.46, -0.48]** | **+5.63 [+3.92, +7.65]** |
| gc_q0.15 | 22.1% | 4.5% | 98.3% | 28.9% | **-1.30 [-1.98, -0.73]** | **+13.09 [+10.46, +15.08]** |
| gc_q0.22 | 32.7% | 9.0% | 96.5% | 48.3% | **-1.73 [-2.58, -1.03]** | **+20.62 [+17.17, +23.11]** |
| gc_q0.3 | 44.4% | 17.0% | 92.8% | 67.5% | -0.86 [-1.94, +0.90] | **+21.56 [+17.26, +24.79]** |
| gc_q0.45 | 62.2% | 32.6% | 82.0% | 86.7% | -0.69 [-2.51, +1.62] | **+11.20 [+9.09, +14.10]** |
| gc_q0.6 | 74.5% | 44.8% | 70.7% | 94.9% | -0.86 [-3.06, +1.52] | **+8.39 [+6.34, +10.08]** |
| ge_q0.03 | 6.1% | 32.0% | 79.8% | 2.2% | -3.30 [-7.67, +1.89] | **-72.50 [-79.47, -59.63]** |
| ge_q0.06 | 11.8% | 45.1% | 68.1% | 5.4% | -3.15 [-7.80, +2.01] | **-81.39 [-86.53, -75.26]** |
| ge_q0.1 | 19.4% | 56.6% | 56.5% | 11.4% | -3.79 [-9.06, +2.28] | **-83.77 [-86.18, -77.86]** |
| ge_q0.15 | 28.5% | 67.2% | 45.5% | 19.9% | outside range | outside range |
| ge_q0.22 | 41.0% | 78.4% | 29.7% | 33.8% | outside range | outside range |
| ge_q0.3 | 54.0% | 87.1% | 17.1% | 49.2% | outside range | outside range |
| ge_q0.45 | 74.4% | 96.5% | 4.4% | 75.9% | outside range | outside range |
| ge_q0.6 | 90.3% | 99.5% | 0.4% | 91.7% | outside range | outside range |
| g1_q0.03 | 4.2% | 0.4% | 100.0% | 4.4% | +0.05 [-0.07, +0.18] | **+2.86 [+2.11, +3.73]** |
| g1_q0.06 | 9.1% | 1.4% | 100.4% | 11.3% | +0.42 [-0.21, +1.66] | **+5.43 [+3.69, +6.86]** |
| g1_q0.1 | 14.9% | 3.2% | 100.0% | 20.4% | +0.10 [-0.65, +1.28] | **+8.39 [+6.42, +10.25]** |
| g1_q0.15 | 22.4% | 6.4% | 98.5% | 33.1% | -0.63 [-1.67, +0.81] | **+12.13 [+9.49, +14.55]** |
| g1_q0.22 | 33.5% | 13.5% | 95.6% | 50.8% | -0.30 [-1.53, +1.37] | **+12.21 [+9.47, +15.01]** |
| g1_q0.3 | 47.2% | 27.2% | 87.1% | 69.9% | +0.21 [-1.31, +2.34] | **+4.57 [+2.06, +6.97]** |
| g1_q0.45 | 65.8% | 46.0% | 70.5% | 88.9% | +0.16 [-1.59, +1.94] | +1.48 [-0.39, +3.06] |
| g1_q0.6 | 79.3% | 62.5% | 52.4% | 95.9% | -0.95 [-3.40, +1.63] | **-0.55 [-1.11, -0.11]** |

Against G1, matched on notional clipped:

| Arm | Orders cut | Notional clipped | Destroyed % of R0 | Liq. avoided | Destroyed: arm - frontier | Liq. avoided: arm - frontier |
|---|---|---|---|---|---|---|
| gh_q0.03 | 3.0% | 0.3% | 99.6% | 4.1% | **-0.39 [-0.79, -0.13]** | +0.22 [-1.54, +2.24] |
| gh_q0.06 | 7.8% | 1.5% | 99.2% | 11.7% | **-1.22 [-2.31, -0.38]** | +0.32 [-1.82, +2.78] |
| gh_q0.1 | 14.3% | 3.3% | 98.5% | 21.3% | **-1.40 [-2.53, -0.42]** | +0.34 [-1.59, +2.66] |
| gh_q0.15 | 21.7% | 6.4% | 96.5% | 33.9% | **-2.05 [-3.33, -0.90]** | +0.77 [-0.91, +3.43] |
| gh_q0.22 | 31.3% | 11.6% | 93.2% | 49.3% | **-3.18 [-5.00, -1.48]** | +3.30 [-0.15, +6.08] |
| gh_q0.3 | 42.4% | 19.6% | 87.3% | 64.5% | **-4.50 [-6.38, -2.91]** | **+5.24 [+2.51, +7.48]** |
| gh_q0.45 | 65.0% | 42.9% | 67.0% | 87.6% | **-6.28 [-10.59, -2.47]** | +1.79 [-1.69, +5.39] |
| gh_q0.6 | 85.5% | 71.5% | 38.9% | 97.2% | outside range | outside range |
| gc_q0.03 | 4.0% | 0.5% | 99.7% | 3.0% | **-0.42 [-0.89, -0.11]** | **-2.30 [-3.85, -0.65]** |
| gc_q0.06 | 8.3% | 1.2% | 99.5% | 7.7% | **-0.79 [-1.93, -0.15]** | **-2.21 [-5.23, -0.05]** |
| gc_q0.1 | 14.3% | 2.5% | 99.0% | 15.7% | **-1.09 [-2.29, -0.41]** | -1.08 [-5.19, +1.61] |
| gc_q0.15 | 22.1% | 4.5% | 98.3% | 28.9% | **-1.06 [-2.15, -0.31]** | +3.22 [-0.66, +6.32] |
| gc_q0.22 | 32.7% | 9.0% | 96.5% | 48.3% | **-0.99 [-2.35, -0.17]** | **+8.82 [+4.57, +11.90]** |
| gc_q0.3 | 44.4% | 17.0% | 92.8% | 67.5% | -0.60 [-1.40, +0.09] | **+11.92 [+9.17, +14.21]** |
| gc_q0.45 | 62.2% | 32.6% | 82.0% | 86.7% | -0.37 [-1.36, +0.47] | **+11.34 [+9.50, +13.09]** |
| gc_q0.6 | 74.5% | 44.8% | 70.7% | 94.9% | -0.92 [-1.89, +0.18] | **+7.27 [+5.67, +9.10]** |
| ge_q0.03 | 6.1% | 32.0% | 79.8% | 2.2% | -2.97 [-6.28, +1.48] | **-72.53 [-79.09, -65.95]** |
| ge_q0.06 | 11.8% | 45.1% | 68.1% | 5.4% | -3.24 [-8.42, +3.58] | **-82.60 [-86.81, -75.41]** |
| ge_q0.1 | 19.4% | 56.6% | 56.5% | 11.4% | -2.31 [-7.88, +2.96] | **-82.06 [-84.78, -78.65]** |
| ge_q0.15 | 28.5% | 67.2% | 45.5% | 19.9% | outside range | outside range |
| ge_q0.22 | 41.0% | 78.4% | 29.7% | 33.8% | outside range | outside range |
| ge_q0.3 | 54.0% | 87.1% | 17.1% | 49.2% | outside range | outside range |
| ge_q0.45 | 74.4% | 96.5% | 4.4% | 75.9% | outside range | outside range |
| ge_q0.6 | 90.3% | 99.5% | 0.4% | 91.7% | outside range | outside range |

### 5.4 Posted collateral: why GE's destroyed collateral falls

Posted $M has a trader-bootstrap 95% interval. Destroyed / posted is a ratio of weighted sums.

| Arm | Posted $M | Destroyed $M | Destroyed / posted | Exposure removed |
|---|---|---|---|---|
| R0 | 537.2 [378.5, 808.2] | 42.77 | 7.96% | 0.0% |
| gh_q0.03 | 536.8 [378.2, 807.8] | 42.62 | 7.94% | 0.2% |
| gh_q0.1 | 535.8 [377.1, 806.5] | 42.12 | 7.86% | 1.3% |
| gh_q0.22 | 533.0 [374.5, 803.1] | 39.85 | 7.48% | 3.7% |
| gh_q0.45 | 516.5 [360.7, 783.9] | 28.65 | 5.55% | 18.6% |
| gc_q0.03 | 537.1 [378.4, 808.0] | 42.63 | 7.94% | -0.0% |
| gc_q0.1 | 536.9 [378.1, 807.8] | 42.36 | 7.89% | 0.0% |
| gc_q0.22 | 536.1 [377.1, 806.6] | 41.25 | 7.70% | 0.5% |
| gc_q0.45 | 532.1 [372.2, 800.9] | 35.05 | 6.59% | 5.5% |
| ge_q0.03 | 498.1 [369.9, 715.4] | 34.15 | 6.86% | 17.9% |
| ge_q0.1 | 375.6 [309.2, 463.9] | 24.16 | 6.43% | 38.8% |
| ge_q0.22 | 235.7 [199.1, 287.1] | 12.69 | 5.38% | 66.7% |
| ge_q0.45 | 46.8 [42.2, 51.3] | 1.87 | 3.98% | 94.5% |
| g1_q0.03 | 537.1 [378.4, 808.2] | 42.79 | 7.97% | -0.0% |
| g1_q0.1 | 536.9 [378.2, 807.8] | 42.75 | 7.96% | 0.4% |
| g1_q0.22 | 535.7 [376.5, 806.3] | 40.87 | 7.63% | 1.2% |
| g1_q0.45 | 527.9 [369.7, 795.6] | 30.17 | 5.71% | 14.3% |
| cap_N60 | 537.1 [378.3, 808.1] | 42.54 | 7.92% | -0.3% |
| cap_N30 | 536.9 [378.1, 808.0] | 39.92 | 7.44% | -0.0% |
| cap_N10 | 537.6 [377.6, 808.0] | 30.62 | 5.70% | 11.0% |

The cap, G1, GH and GC leave posted collateral essentially at R0's $537M, up to the heaviest cuts. GE removes it:
$498M at q = 0.03, $376M [309, 464] at q = 0.10 and $47M at q = 0.45. Most of GE's fall in destroyed dollars is collateral
that was never posted. At q = 0.10, destroyed falls by 44% (log -0.57): posted collateral falls 30% (log -0.36, about
63% of the fall) and destroyed / posted falls from 7.96% to 6.43% (log -0.21, about 37%). The share of each episode's posted collateral that is destroyed (mean share; R0 0.190) barely
moves under GE at light cuts: 0.187 at q = 0.03 and 0.176 at q = 0.10, against 0.183 for the 60x cap. GE's cost also shows
up in the traders' net result relative to R0: -$4.0M [-11.2, +0.9] at q = 0.03, -$8.2M [-20.3, +1.2] at q = 0.10 and
-$8.0M [-21.4, +2.3] at q = 0.22. None of these is significant, but all three point the same way. For GH, GC and G1 the
same quantity stays within about $1.5M of zero.

Gate behaviour (`results.json["gate_diagnostics"]`, weighted by w): among cut orders, GH refuses 14-48% outright and GC
10-36%, with a mean kept tenth of 0.15-0.52 (GH) and 0.22-0.65 (GC). GE refuses 21-65% and keeps a mean of 0.10-0.36.

## 6. Does any family beat the cap on collateral destroyed?

Each entry gives the levels where the wider 95% interval of (family - dense cap) on destroyed collateral lies entirely
below zero (`results.json["any_beats_dense_cap_on_destroyed"]`):

| Family | Matched on orders cut | Matched on notional clipped | Cost in liquidations at those levels (orders cut) |
|---|---|---|---|
| **GH** | q 0.03, 0.06, 0.10, 0.15 (3.0-21.7% cut); point below zero at all 7 in-range levels | all 7 in-range levels | none: liquidations also **better** (+1.6 to +6.4) |
| **GC** | q 0.03, 0.06, 0.10 (4.0-14.3% cut); **worse** at q >= 0.22 (+3.2 to +10.4) | q 0.03-0.22 | none: liquidations n.s. (-0.4 to +0.7) |
| **GE** | all 7 in-range levels (-20 to -63 points) | none (-3.3, -3.2, -3.8, all n.s.; 5 levels out of range) | liquidations **worse** at every level (-3.0 to -29.8) |
| G1 (reference) | none; **worse** at 33.5%, 47.2%, 65.8% cut | none | |

**Answer.** Yes. GH and GC each beat the dense cap on collateral destroyed at light-to-moderate cutting, and GE at every
level matched on orders cut. Only GH does it while also avoiding more liquidations than the cap and than G1. GH's and
GC's advantages survive a change of cost measure to notional clipped. GE's disappears once the dollars it clips are
counted. GC's advantage is small (under 1 point), confined to 4-14% of orders cut, and reverses at heavier cutting.

## 7. Caveats

- **Look-ahead in the hazard models.** GH uses the stored `y_half` model and GE uses the stored `y24` model, both from
  `models.pkl`. GC is refitted on the same rows. All three share the issue in `liquidation_policy/results.md` section
  8.2: 7,463 training decisions are dated in Q4, and 802 of the y24 positives are Q4 liquidations. The thresholds use
  training rows only, but the models saw some of the test quarter's market. For G1 the embargo moved the result by
  +0.4 at 14.9% of orders cut and by -1.2 at 47.2%. No embargoed GH, GC or GE was run: it would need new replays, which
  this task excludes. GH - G1 is the cleaner comparison, because both models share the same leak. GH - cap and
  GC - cap may be flattered by up to about a point at heavy cutting.
- **Multiple comparisons.** There are 3 families x 8 levels x 2 frontiers x 2 cost measures. The intervals are
  per-comparison 95% intervals with no multiplicity correction. GC's q = 0.03 "better" against the cap
  (-0.32 [-0.75, -0.005]) and GH's q = 0.30 "better" on liquidations (+2.88 [+0.04, +5.02]) are at the margin.
- **Dollar metrics are concentrated.** R0's posted collateral has a trader-bootstrap interval of [$378M, $808M]. Destroyed
  collateral is dominated by a few large accounts even with trader-capped weights, which is why destroyed intervals are
  much wider than liquidation intervals.
- **Orders cut is a count.** For a size-aware gate it understates the intervention, so GE has to be read on notional
  clipped as well, as in section 5.3. GE is outside the dense cap's notional range above q = 0.10, and every family is
  outside the orders-cut range at q = 0.60. Those cells are left empty, not extrapolated.
- **GC is fragile.** With a collateral-weighted ESS of about 1,066, and 263 in the held-out split used to choose the
  iterations, GC is close to a fit on a few hundred large positions. Its behaviour at heavy cutting (it lets large
  positions through and destroys more) follows from that weighting. It would probably change with another weighting,
  for example capped or log collateral, which was not tried.
- **Cluster vs local.** The replays and the GC fit ran on Linux. The cap and G1 arms they are compared with ran on macOS.
  The smoke check bounds the platform difference at 9.3e-10 dollars on the G1 check arm. That is negligible for these
  comparisons, but the comparison is not bit-identical across platforms.
- **The test-quarter cut differs from the training cut.** The cut share each threshold produces on the test quarter
  differs from its training q (for example GH q = 0.60 cuts 85.5% and GE q = 0.03 cuts 6.1%). Comparisons are therefore
  made at each arm's realised cost, never at the nominal q.
- **No monitor and no team.** These are gates alone. The G1 + monitor and team comparisons were not repeated with these
  gates.

## 8. Files

All files are in `experiments/midterm_followups/collateral_gate/`:

- `results.md`: this report.
- `results.json`: every arm's metrics with trader and day intervals, every matched comparison, the summary verdicts,
  `any_beats_dense_cap_on_destroyed`, `gate_diagnostics`, thresholds, `fit_gc_check`, `thresholds_gc` and `headline`.
- `tables_cgate.md`: every comparison with both intervals, including episodes losing >= 50%, liquidated collateral
  avoided and the 9-point cap.
- `frontier_cgate.csv`: per-arm points with both intervals.
- `analyze_cgate.py` and `headline_cgate.py`: the analysis code.
- `cg_lib.py`, `thresholds_he.py`, `fit_gc.py`, `run_cgate.py` and `smoke_check.py`: the builder's code.
- `work/`: the replays, thresholds, GC model, fit check and cluster logs (`*_ciai.log`).
