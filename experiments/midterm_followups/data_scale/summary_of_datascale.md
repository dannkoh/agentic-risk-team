# Does more training data change the midterm results? Summary at 1x, 2x and 5x

We reran the midterm report's three result tables (Table 4: rules, Table 5: the liquidation model, Table 6: gates and
rules on the scoring quarter) with 1x, 2x and 5x the July–September 2024 training rows. More data means reaching
further back in time: every size ends on 2024-09-30, and the start date is the earliest day that gives at least x times
the July–September rows. All sizes are scored on the same October–December 2024 test data.

Runs: CIAI jobs 389356–389361 (Tables 4–6 at 1x, 2x, 5x) and 387557 (the model at 1x, 1.5x, 2x). Full per-size tables
with intervals: `results/tables/tables.md`; how to rerun: `README.md`; cluster output: `$DATA_ROOT/scale_tables/`.

## Short answer

- **Ranking risk does not improve.** The tree gate's AUROC is 0.887 / 0.888 / 0.888 at 1x / 2x / 5x; every model moves
  by about 0.001, within refit noise.
- **Trees use the account and history inputs a little better.** The tree gate's log-loss skill over the position-only
  model rises from +0.8 (interval includes 0) to +2.0 and +2.6.
- **Logistic probabilities get worse at 5x.** The logistic gate's skill over the barrier falls from +2.4 to −0.1: the
  2023 rows trade differently from October–December 2024.
- **Gates still do not beat a leverage cap**, and the trim still dominates (about 92–95% of liquidations avoided) at
  every size. The resting-order input (Rest) adds about +0.01 AUROC at every size, roughly ten times what 5x the data
  adds.
- **Conclusion:** the midterm's results are robust to training-data size; the model is limited by what its inputs
  carry, not by the number of rows.

## Training data at each size (liquidation model, Table 5)

| Size | Training episodes start | Training rows | Multiple of 1x | Traders |
|---|---|---|---|---|
| 1x | 2024-07-01 | 112,058 | 1.00x | 23,308 |
| 1.5x (earlier run) | 2024-05-01 | 169,098 | 1.51x | – |
| 2x | 2024-03-20 | 226,515 | 2.02x | 44,387 |
| 5x | 2023-07-01 | 560,662 | 5.00x | 118,301 |

Training always ends on 2024-09-30. Test data, identical at every size: episodes starting 2024-10-01 to 2024-12-31,
83,857 decisions from 9,020 traders (19,162 episodes for Table 6). The midterm trained on 113,818 rows; the rebuilt 1x
has 112,058 because the data was rebuilt and rows on positions already open when the data starts were dropped.

## Episode sets for Table 4 (rules)

| Size | Window | Episodes | Traders | No-intervention collateral lost |
|---|---|---|---|---|
| 1x | 2024-07-01 to 2024-12-31 | 53,381 | 29,487 | $82.5M |
| 2x | 2024-03-20 to 2024-12-31 | 90,735 | 49,855 | $132.0M |
| 5x | 2023-07-01 to 2024-12-31 | 215,366 | 123,130 | $280.3M |

The report's development half-year had 53,701 episodes; the rebuilt 1x has 53,381.

## Inputs (feature groups)

- **Pos (A)**: the position after the order: leverage, collateral, size, distance to the liquidation price (also in
  days of volatility), the barrier probability, fees and holding cost.
- **Acct (S)**: the order and account: asset, side, V1/V2, order type, hour and weekday, other open positions, account
  collateral, whether it is an add, unrealized return, time in the episode.
- **Hist (T)**: the trader's earlier episodes: count, share liquidated, typical leverage and collateral, how often they
  add to losers, trading frequency.
- **Rest (O)**: whether a stop-loss or take-profit order is resting on the position (no resting order before GMX V2
  stop orders existed, about August 2023).
- Position-only gate = logistic on Pos; tree gate = trees on Pos, Acct, Hist; logistic gate = logistic on Pos, Acct,
  Hist.

## Table 4: rules, side by side

Each size replays the rules over its own window (first training day to 2024-12-31); 1x is the report's July-December half-year. No model is involved, so the differences show how the rules behave over a longer period, not an effect of training data. Intervals are 200 whole-trader bootstrap draws.

### Liquidations avoided and collateral lost

| Policy | Liq. avoided 1x | Liq. avoided 2x | Liq. avoided 5x | Coll. lost 1x | Coll. lost 2x | Coll. lost 5x |
|---|---|---|---|---|---|---|
| No-intervention replay | 0 | 0 | 0 | 100 | 100 | 100 |
| Leverage cap at 5x | 94.2 [93.5, 94.8] | 93.0 [91.7, 93.9] | 92.0 [91.4, 92.5] | 49.5 [45.3, 53.7] | 49.3 [46.0, 52.8] | 45.8 [43.0, 48.8] |
| Leverage cap at 10x | 81.6 [80.6, 82.8] | 77.2 [75.3, 78.5] | 73.9 [73.0, 74.8] | 71.0 [66.8, 74.3] | 71.4 [67.4, 74.6] | 69.3 [66.4, 72.0] |
| Leverage cap at 20x | 59.4 [58.1, 60.9] | 54.1 [52.4, 55.3] | 48.4 [47.6, 49.4] | 86.4 [83.8, 89.1] | 86.8 [84.1, 89.2] | 86.4 [84.3, 88.2] |
| Leverage cap at 50x | 23.6 [22.6, 24.8] | 19.6 [18.6, 20.5] | 11.5 [10.9, 12.2] | 98.4 [97.6, 98.9] | 98.7 [98.1, 99.1] | 99.2 [98.8, 99.4] |
| Exit threshold f = 50% | 55.1 [52.5, 57.5] | 60.4 [58.5, 62.3] | 65.8 [64.8, 66.9] | 94.4 [88.9, 100.2] | 94.0 [90.9, 97.3] | 92.5 [89.9, 95.3] |
| Trim every 15 min | 78.3 [77.3, 79.1] | 76.7 [75.1, 78.0] | 74.5 [73.8, 75.3] | 87.6 [84.6, 89.7] | 87.0 [85.3, 88.9] | 84.8 [83.0, 86.7] |
| Trim every 120 min | 51.5 [50.4, 52.6] | 53.0 [51.7, 54.4] | 55.4 [54.6, 56.2] | 91.8 [89.3, 93.7] | 91.1 [89.6, 92.8] | 89.4 [87.8, 90.6] |
| Leverage cap at 20x and trim | 89.2 [88.4, 90.0] | 85.3 [83.3, 86.6] | 80.2 [79.4, 81.0] | 82.3 [78.6, 85.0] | 82.2 [79.6, 84.9] | 80.5 [78.2, 82.7] |
| Account stop at 0.25K | 84.7 [83.7, 85.6] | 86.4 [85.5, 87.4] | 84.1 [83.4, 84.7] | 49.2 [43.6, 54.4] | 47.2 [43.3, 51.6] | 44.8 [42.0, 48.3] |
| Proposal's loss-budget stop | 25.3 [23.7, 27.1] | 29.4 [27.0, 32.3] | 29.0 [27.9, 30.2] | 63.8 [58.7, 69.6] | 62.7 [59.0, 66.8] | 54.4 [50.9, 58.1] |
| Random refusal at the 10x cap's rate | 45.7 [44.7, 46.5] | 44.5 [43.4, 45.5] | 44.1 [43.5, 44.7] | 64.0 [62.6, 65.4] | 66.4 [65.2, 67.6] | 66.8 [65.9, 67.7] |

### Episodes losing half their collateral, and what each rule refuses

| Policy | Losing >=50% 1x | Losing >=50% 2x | Losing >=50% 5x | Orders refused 1x | Orders refused 2x | Orders refused 5x | Notional refused 1x | Notional refused 2x | Notional refused 5x | Exposure removed 1x | Exposure removed 2x | Exposure removed 5x |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| No-intervention replay | 13.2 | 12.0 | 10.9 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Leverage cap at 5x | 1.7 | 1.8 | 1.5 | 72.6 | 69.6 | 66.2 | 68.2 | 68.5 | 69.1 | 30.8 | 30.1 | 32.0 |
| Leverage cap at 10x | 4.1 | 4.3 | 3.8 | 56.9 | 54.4 | 51.4 | 48.6 | 49.3 | 49.3 | 8.5 | 9.2 | 12.9 |
| Leverage cap at 20x | 7.1 | 7.1 | 6.6 | 41.6 | 39.3 | 35.5 | 30.5 | 30.7 | 28.6 | 0.9 | 2.2 | 3.6 |
| Leverage cap at 50x | 11.4 | 10.8 | 10.3 | 17.1 | 13.2 | 6.5 | 8.8 | 7.6 | 4.2 | -0.8 | -0.3 | 0.1 |
| Exit threshold f = 50% | 13.5 | 12.4 | 11.6 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 24.0 | 21.7 | 21.3 |
| Trim every 15 min | 6.5 | 6.4 | 5.8 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 5.2 | 6.4 | 8.0 |
| Trim every 120 min | 8.7 | 8.2 | 7.1 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 4.8 | 5.8 | 7.2 |
| Leverage cap at 20x and trim | 5.7 | 5.8 | 5.4 | 39.8 | 37.7 | 34.0 | 29.8 | 30.0 | 27.7 | 5.0 | 6.1 | 8.2 |
| Account stop at 0.25K | 1.3 | 1.0 | 1.4 | 40.7 | 39.9 | 34.0 | 48.5 | 51.2 | 51.2 | 62.0 | 60.3 | 62.7 |
| Proposal's loss-budget stop | 11.5 | 10.2 | 9.4 | 21.9 | 22.6 | 20.3 | 28.3 | 29.7 | 35.3 | 55.5 | 55.5 | 58.5 |
| Random refusal at the 10x cap's rate | 5.2 | 5.2 | 5.3 | 58.4 | 56.5 | 55.2 | 39.7 | 37.9 | 35.5 | 35.8 | 33.8 | 30.8 |

## Table 5: the liquidation model, side by side

Every size is scored on the same 83,857 October-December 2024 decisions (base rate 12.4%). Skill is the percentage reduction in weighted log loss; intervals are paired over whole test traders (200 draws).

### Ranking and probability quality

| Model | Inputs | AUROC 1x | AUROC 2x | AUROC 5x | Log loss 1x | Log loss 2x | Log loss 5x | Brier 1x | Brier 2x | Brier 5x |
|---|---|---|---|---|---|---|---|---|---|---|
| Barrier probability, raw | d, sigma | 0.879 | 0.879 | 0.879 | 0.398 | 0.398 | 0.398 | 0.1337 | 0.1337 | 0.1337 |
| Barrier probability, recalibrated | d, sigma | 0.879 | 0.879 | 0.879 | 0.262 | 0.261 | 0.264 | 0.0829 | 0.0825 | 0.0837 |
| Logistic regression (position-only gate) | Pos | 0.882 | 0.882 | 0.882 | 0.257 | 0.257 | 0.261 | 0.0813 | 0.0817 | 0.0833 |
| Trees | Pos | 0.878 | 0.878 | 0.878 | 0.263 | 0.261 | 0.262 | 0.0829 | 0.0829 | 0.0835 |
| Trees | Pos, Acct | 0.881 | 0.883 | 0.882 | 0.262 | 0.256 | 0.258 | 0.0830 | 0.0815 | 0.0825 |
| Trees (tree gate) | Pos, Acct, Hist | 0.887 | 0.888 | 0.888 | 0.254 | 0.252 | 0.255 | 0.0806 | 0.0800 | 0.0812 |
| Logistic regression (logistic gate) | Pos, Acct, Hist | 0.885 | 0.886 | 0.886 | 0.255 | 0.255 | 0.262 | 0.0809 | 0.0811 | 0.0838 |
| Recalibrated barrier probability and stop flag | d, sigma, stop flag | 0.889 | 0.889 | 0.889 | 0.254 | 0.253 | 0.257 | 0.0804 | 0.0802 | 0.0818 |
| Logistic regression | Pos, Rest | 0.894 | 0.893 | 0.894 | 0.247 | 0.248 | 0.250 | 0.0782 | 0.0788 | 0.0798 |
| Trees | Pos, Acct, Hist, Rest | 0.896 | 0.896 | 0.897 | 0.246 | 0.245 | 0.247 | 0.0784 | 0.0780 | 0.0787 |
| Logistic regression | Pos, Acct, Hist, Rest | 0.894 | 0.894 | 0.895 | 0.247 | 0.248 | 0.252 | 0.0786 | 0.0788 | 0.0807 |

### Skill over the recalibrated barrier and over the position-only model

| Model | Inputs | Over barrier 1x | Over barrier 2x | Over barrier 5x | Over position-only 1x | Over position-only 2x | Over position-only 5x | Fixed-position AUROC 1x | Fixed-position AUROC 2x | Fixed-position AUROC 5x |
|---|---|---|---|---|---|---|---|---|---|---|
| Barrier probability, raw | d, sigma | – | – | – | – | – | – | 0.929 | 0.929 | 0.929 |
| Barrier probability, recalibrated | d, sigma | 0 | 0 | 0 | – | – | – | 0.929 | 0.929 | 0.929 |
| Logistic regression (position-only gate) | Pos | 1.9 [1.1, 2.9] | 1.0 [0.1, 2.1] | 0.5 [-1.1, 1.9] | 0 | 0 | 0 | 0.921 | 0.920 | 0.920 |
| Trees | Pos | -0.0 [-1.0, 1.0] | -0.5 [-1.5, 0.5] | 0.2 [-1.2, 1.5] | – | – | – | 0.917 | 0.916 | 0.915 |
| Trees | Pos, Acct | -0.0 [-1.0, 0.9] | 1.3 [0.4, 2.2] | 1.4 [-0.1, 2.8] | – | – | – | 0.915 | 0.914 | 0.913 |
| Trees (tree gate) | Pos, Acct, Hist | 2.7 [1.6, 3.9] | 3.0 [2.0, 4.2] | 3.0 [1.5, 4.5] | 0.8 [-0.3, 1.9] | 2.0 [1.1, 3.0] | 2.6 [1.6, 3.8] | 0.914 | 0.911 | 0.911 |
| Logistic regression (logistic gate) | Pos, Acct, Hist | 2.4 [1.2, 3.5] | 1.8 [0.5, 2.9] | -0.1 [-2.0, 1.6] | 0.5 [-0.5, 1.1] | 0.8 [-0.2, 1.5] | -0.6 [-1.5, 0.1] | 0.913 | 0.914 | 0.917 |
| Recalibrated barrier probability and stop flag | d, sigma, stop flag | 3.0 [2.7, 3.4] | 2.9 [2.5, 3.3] | 2.2 [1.9, 2.6] | 1.1 [0.1, 2.1] | 1.9 [0.7, 3.0] | 1.8 [0.1, 3.5] | – | – | – |
| Logistic regression | Pos, Rest | 5.7 [4.7, 6.7] | 4.6 [3.4, 5.7] | 4.7 [3.2, 6.2] | 3.8 [3.2, 4.5] | 3.6 [2.9, 4.3] | 4.3 [3.5, 5.1] | – | – | – |
| Trees | Pos, Acct, Hist, Rest | 5.5 [4.4, 6.6] | 5.5 [4.2, 6.6] | 6.0 [4.4, 7.6] | 3.6 [2.5, 4.8] | 4.5 [3.4, 5.6] | 5.5 [4.3, 6.9] | – | – | – |
| Logistic regression | Pos, Acct, Hist, Rest | 5.2 [3.8, 6.2] | 4.6 [3.2, 5.8] | 3.6 [1.7, 5.4] | 3.3 [2.1, 4.3] | 3.6 [2.4, 4.6] | 3.2 [1.8, 4.3] | – | – | – |

## Table 6: gates and rules on the scoring quarter, side by side

Same 19,162 October-December episodes at every size (no-intervention: $42.5M collateral lost, 0.54 liquidations per episode). Every number is a % of the no-intervention replay. Each size takes its gate thresholds from its own training rows, so the three columns sit at **different shares of increase orders refused** at each size (shown in the column header). Within one size all policies are compared at the same share; across sizes the shares differ, so read the gain at 5x mostly as "refusing more", not as "a better gate".


### Gates and rules: lowest refusal level

| Policy | Liq. avoided 1x (16% refused) | Liq. avoided 2x (23% refused) | Liq. avoided 5x (30% refused) | Coll. lost 1x | Coll. lost 2x | Coll. lost 5x | Notl. refused 1x | Notl. refused 2x | Notl. refused 5x |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 23.7 | 34.6 | 46.1 | 99.5 | 96.8 | 95.1 | 4.0 | 8.7 | 13.3 |
| Barrier gate | 19.9 | 30.3 | 43.2 | 98.6 | 96.5 | 93.4 | 6.8 | 11.0 | 16.6 |
| Position-only gate | 16.7 | 26.8 | 39.7 | 100.0 | 99.3 | 98.0 | 3.2 | 6.1 | 9.9 |
| Logistic gate | 22.5 | 33.0 | 46.0 | 99.3 | 98.8 | 97.0 | 4.7 | 7.6 | 11.5 |
| Leverage cap | 18.9 | 29.3 | 40.7 | 99.4 | 97.9 | 95.3 | 5.6 | 9.6 | 14.5 |
| Random refusal | 9.5 | 14.3 | 19.8 | 93.4 | 89.8 | 86.0 | 8.0 | 12.2 | 17.0 |
| Perfect-foresight bound | 82.4 | 82.4 | 82.4 | 78.0 | 78.0 | 78.0 | 11.7 | 11.7 | 11.7 |
| Trim alone, no order refused | 81.1 | 81.1 | 81.1 | 89.1 | 89.1 | 89.1 | 0 | 0 | 0 |

### Gates and rules: middle refusal level

| Policy | Liq. avoided 1x (37% refused) | Liq. avoided 2x (43% refused) | Liq. avoided 5x (50% refused) | Coll. lost 1x | Coll. lost 2x | Coll. lost 5x | Notl. refused 1x | Notl. refused 2x | Notl. refused 5x |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 54.9 | 64.3 | 72.9 | 94.4 | 88.9 | 83.3 | 16.9 | 24.0 | 31.2 |
| Barrier gate | 53.0 | 61.7 | 70.8 | 90.1 | 86.4 | 81.9 | 21.8 | 27.1 | 33.4 |
| Position-only gate | 48.3 | 58.8 | 69.5 | 93.9 | 90.7 | 86.6 | 15.8 | 21.4 | 27.1 |
| Logistic gate | 54.9 | 64.5 | 73.7 | 93.0 | 89.6 | 85.4 | 18.2 | 23.2 | 28.6 |
| Leverage cap | 56.3 | 61.5 | 74.0 | 90.6 | 88.4 | 83.7 | 21.8 | 25.1 | 31.5 |
| Random refusal | 25.0 | 30.4 | 36.8 | 82.1 | 75.9 | 70.6 | 21.8 | 26.3 | 32.2 |
| Trim alone, no order refused | 81.1 | 81.1 | 81.1 | 89.1 | 89.1 | 89.1 | 0 | 0 | 0 |

### Gates and rules: highest refusal level

| Policy | Liq. avoided 1x (50% refused) | Liq. avoided 2x (53% refused) | Liq. avoided 5x (59% refused) | Coll. lost 1x | Coll. lost 2x | Coll. lost 5x | Notl. refused 1x | Notl. refused 2x | Notl. refused 5x |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 71.8 | 77.3 | 83.1 | 85.2 | 81.1 | 75.1 | 29.4 | 33.7 | 40.5 |
| Barrier gate | 70.9 | 74.8 | 80.3 | 81.7 | 78.7 | 73.1 | 33.3 | 37.2 | 43.4 |
| Position-only gate | 67.5 | 73.3 | 81.2 | 86.1 | 82.8 | 78.0 | 27.4 | 31.5 | 37.5 |
| Logistic gate | 72.8 | 77.1 | 83.8 | 84.0 | 81.5 | 76.9 | 29.6 | 33.1 | 38.3 |
| Leverage cap | 74.0 | 78.1 | 83.8 | 83.7 | 80.6 | 75.5 | 31.5 | 35.0 | 40.8 |
| Random refusal | 36.1 | 39.6 | 45.4 | 71.7 | 69.3 | 64.1 | 32.4 | 35.1 | 40.7 |
| Trim alone, no order refused | 81.1 | 81.1 | 81.1 | 89.1 | 89.1 | 89.1 | 0 | 0 | 0 |

The perfect-foresight bound is computed at the lowest level only. The trim alone refuses no orders, so it repeats the same value at every level.


### With the trim: lowest refusal level

| Policy | Liq. avoided 1x (14% refused) | Liq. avoided 2x (20% refused) | Liq. avoided 5x (27% refused) | Coll. lost 1x | Coll. lost 2x | Coll. lost 5x | Notl. refused 1x | Notl. refused 2x | Notl. refused 5x |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate and trim | 90.4 | 91.4 | 92.2 | 88.4 | 87.7 | 86.8 | 3.5 | 7.9 | 12.3 |
| Barrier gate and trim | 91.2 | 91.9 | 92.2 | 87.9 | 87.1 | 86.1 | 6.2 | 10.0 | 15.4 |
| Leverage cap and trim | 90.3 | 91.4 | 91.9 | 88.3 | 87.7 | 86.9 | 5.0 | 8.6 | 13.0 |

### With the trim: middle refusal level

| Policy | Liq. avoided 1x (33% refused) | Liq. avoided 2x (40% refused) | Liq. avoided 5x (48% refused) | Coll. lost 1x | Coll. lost 2x | Coll. lost 5x | Notl. refused 1x | Notl. refused 2x | Notl. refused 5x |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate and trim | 92.3 | 92.9 | 93.9 | 86.1 | 84.5 | 81.2 | 15.4 | 22.8 | 30.4 |
| Barrier gate and trim | 92.5 | 93.1 | 93.9 | 84.7 | 82.5 | 79.4 | 20.7 | 26.0 | 32.8 |
| Leverage cap and trim | 92.1 | 92.3 | 93.0 | 85.7 | 85.0 | 83.0 | 20.3 | 24.1 | 30.5 |

### With the trim: highest refusal level

| Policy | Liq. avoided 1x (48% refused) | Liq. avoided 2x (52% refused) | Liq. avoided 5x (59% refused) | Coll. lost 1x | Coll. lost 2x | Coll. lost 5x | Notl. refused 1x | Notl. refused 2x | Notl. refused 5x |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate and trim | 93.6 | 94.2 | 95.5 | 82.4 | 80.5 | 74.5 | 28.4 | 33.0 | 40.2 |
| Barrier gate and trim | 93.9 | 94.5 | 95.5 | 79.0 | 76.5 | 71.5 | 32.8 | 37.0 | 43.6 |
| Leverage cap and trim | 93.0 | 93.3 | 94.3 | 83.1 | 80.9 | 76.3 | 30.4 | 34.2 | 40.5 |

## Earlier run: the liquidation model at 1x, 1.5x and 2x (CIAI job 387557)

Main target (liquidated within 24 hours), all test rows. Feature sets: A = position arithmetic, S = order and account state, T = trader history; arith_cal = recalibrated barrier probability; hgb = trees. The d columns are paired differences against 1x with whole-trader intervals; they leave out refit noise of about 0.001-0.003 AUROC. Every other target and test subset is in `results/comparison.md`.

| Features | Model | AUROC 1x | 1.5x | 2x | dAUROC 1.5x [CI] | dAUROC 2x [CI] | dLog loss 2x [CI] | dBrier 2x [CI] | AUROC midterm |
|---|---|---|---|---|---|---|---|---|---|
| arith_cal | logistic | 0.8790 | 0.8790 | 0.8790 | -0.0000 [-0.0000, +0.0000] | -0.0000 [-0.0000, -0.0000] | -0.0007 [-0.0010, -0.0005] | -0.0004 [-0.0005, -0.0003] | 0.8785 |
| A | logistic | 0.8823 | 0.8835 | 0.8820 | +0.0012 [+0.0008, +0.0016] | -0.0003 [-0.0007, +0.0001] | +0.0007 [+0.0003, +0.0012] | +0.0004 [+0.0002, +0.0006] | 0.8818 |
| A | hgb | 0.8781 | 0.8774 | 0.8780 | -0.0008 [-0.0020, +0.0007] | -0.0002 [-0.0023, +0.0021] | -0.0011 [-0.0033, +0.0008] | +0.0000 [-0.0007, +0.0008] | 0.8742 |
| A+S | logistic | 0.8810 | 0.8840 | 0.8824 | +0.0030 [+0.0024, +0.0037] | +0.0014 [+0.0007, +0.0022] | -0.0009 [-0.0017, -0.0001] | -0.0002 [-0.0005, +0.0001] | 0.8803 |
| A+S | hgb | 0.8810 | 0.8862 | 0.8834 | +0.0052 [+0.0039, +0.0065] | +0.0024 [+0.0007, +0.0045] | -0.0066 [-0.0086, -0.0046] | -0.0015 [-0.0022, -0.0008] | 0.8808 |
| A+S+T | logistic | 0.8851 | 0.8879 | 0.8862 | +0.0028 [+0.0022, +0.0034] | +0.0011 [+0.0003, +0.0019] | -0.0002 [-0.0010, +0.0005] | +0.0000 [-0.0003, +0.0003] | 0.8850 |
| A+S+T | hgb | 0.8875 | 0.8905 | 0.8880 | +0.0031 [+0.0019, +0.0043] | +0.0006 [-0.0011, +0.0023] | -0.0011 [-0.0028, +0.0005] | -0.0002 [-0.0009, +0.0004] | 0.8855 |
