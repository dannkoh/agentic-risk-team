# Tables 4, 5 and 6 at each training-data size

## 1x training data

### Table 4 at 1x: rules over the 53,381 episodes starting 2024-07-01 .. 2024-12-31 (29,487 traders), collateral lost as a share of the no-intervention $82.5M

| Policy | Liquidations avoided | Collateral lost | Episodes losing >=50% | Orders refused | Notional refused | Exposure removed |
|---|---|---|---|---|---|---|
| No-intervention replay | 0 | 100 | 13.2 | 0 | 0 | 0 |
| Leverage cap at 5x | 94.2 [93.5, 94.8] | 49.5 [45.3, 53.7] | 1.7 | 72.6 | 68.2 | 30.8 |
| Leverage cap at 10x | 81.6 [80.6, 82.8] | 71.0 [66.8, 74.3] | 4.1 | 56.9 | 48.6 | 8.5 |
| Leverage cap at 20x | 59.4 [58.1, 60.9] | 86.4 [83.8, 89.1] | 7.1 | 41.6 | 30.5 | 0.9 |
| Leverage cap at 50x | 23.6 [22.6, 24.8] | 98.4 [97.6, 98.9] | 11.4 | 17.1 | 8.8 | -0.8 |
| Exit threshold f = 50% | 55.1 [52.5, 57.5] | 94.4 [88.9, 100.2] | 13.5 | 0.0 | 0.0 | 24.0 |
| Trim every 15 min | 78.3 [77.3, 79.1] | 87.6 [84.6, 89.7] | 6.5 | 0.0 | 0.0 | 5.2 |
| Trim every 120 min | 51.5 [50.4, 52.6] | 91.8 [89.3, 93.7] | 8.7 | 0.0 | 0.0 | 4.8 |
| Leverage cap at 20x and trim | 89.2 [88.4, 90.0] | 82.3 [78.6, 85.0] | 5.7 | 39.8 | 29.8 | 5.0 |
| Account stop at 0.25K | 84.7 [83.7, 85.6] | 49.2 [43.6, 54.4] | 1.3 | 40.7 | 48.5 | 62.0 |
| Proposal's loss-budget stop | 25.3 [23.7, 27.1] | 63.8 [58.7, 69.6] | 11.5 | 21.9 | 28.3 | 55.5 |
| Random refusal at the 10x cap's rate | 45.7 [44.7, 46.5] | 64.0 [62.6, 65.4] | 5.2 | 58.4 | 39.7 | 35.8 |

### Table 5 at 1x: the liquidation model on 83,857 scoring-quarter decisions (training episodes from 2024-07-01)

| Model | Inputs | AUROC | Log loss | Brier | Skill over barrier | Skill over position-only | Fixed-position AUROC |
|---|---|---|---|---|---|---|---|
| Barrier probability, raw | d, sigma | 0.879 | 0.398 | 0.1337 | – | – | 0.929 |
| Barrier probability, recalibrated | d, sigma | 0.879 | 0.262 | 0.0829 | 0 | – | 0.929 |
| Logistic regression (position-only gate) | Pos | 0.882 | 0.257 | 0.0813 | 1.9 [1.1, 2.9] | 0 | 0.921 |
| Trees | Pos | 0.878 | 0.263 | 0.0829 | -0.0 [-1.0, 1.0] | – | 0.917 |
| Trees | Pos, Acct | 0.881 | 0.262 | 0.0830 | -0.0 [-1.0, 0.9] | – | 0.915 |
| Trees (tree gate) | Pos, Acct, Hist | 0.887 | 0.254 | 0.0806 | 2.7 [1.6, 3.9] | 0.8 [-0.3, 1.9] | 0.914 |
| Logistic regression (logistic gate) | Pos, Acct, Hist | 0.885 | 0.255 | 0.0809 | 2.4 [1.2, 3.5] | 0.5 [-0.5, 1.1] | 0.913 |
| Recalibrated barrier probability and stop flag | d, sigma, stop flag | 0.889 | 0.254 | 0.0804 | 3.0 [2.7, 3.4] | 1.1 [0.1, 2.1] | – |
| Logistic regression | Pos, Rest | 0.894 | 0.247 | 0.0782 | 5.7 [4.7, 6.7] | 3.8 [3.2, 4.5] | – |
| Trees | Pos, Acct, Hist, Rest | 0.896 | 0.246 | 0.0784 | 5.5 [4.4, 6.6] | 3.6 [2.5, 4.8] | – |
| Logistic regression | Pos, Acct, Hist, Rest | 0.894 | 0.247 | 0.0786 | 5.2 [3.8, 6.2] | 3.3 [2.1, 4.3] | – |

### Table 6 at 1x: gates and rules on the 19,162 scoring-quarter episodes at equal shares of increase orders refused, in % of the no-intervention replay ($42.5M lost, 0.54 liquidations per episode)

| Policy | 16% refused: Liq. avoided | Coll. lost | Notl. refused | 37% refused: Liq. avoided | Coll. lost | Notl. refused | 50% refused: Liq. avoided | Coll. lost | Notl. refused |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 23.7 | 99.5 | 4.0 | 54.9 | 94.4 | 16.9 | 71.8 | 85.2 | 29.4 |
| Barrier gate | 19.9 | 98.6 | 6.8 | 53.0 | 90.1 | 21.8 | 70.9 | 81.7 | 33.3 |
| Position-only gate | 16.7 | 100.0 | 3.2 | 48.3 | 93.9 | 15.8 | 67.5 | 86.1 | 27.4 |
| Logistic gate | 22.5 | 99.3 | 4.7 | 54.9 | 93.0 | 18.2 | 72.8 | 84.0 | 29.6 |
| Leverage cap | 18.9 | 99.4 | 5.6 | 56.3 | 90.6 | 21.8 | 74.0 | 83.7 | 31.5 |
| Random refusal | 9.5 | 93.4 | 8.0 | 25.0 | 82.1 | 21.8 | 36.1 | 71.7 | 32.4 |
| Perfect-foresight bound | 82.4 | 78.0 | 11.7 |  |  |  |  |  |  |
| Trim alone, no order refused | 81.1 | 89.1 | 0 | | | | | | |

| With the trim | 14% refused: Liq. avoided | Coll. lost | Notl. refused | 33% refused: Liq. avoided | Coll. lost | Notl. refused | 48% refused: Liq. avoided | Coll. lost | Notl. refused |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate and trim | 90.4 | 88.4 | 3.5 | 92.3 | 86.1 | 15.4 | 93.6 | 82.4 | 28.4 |
| Barrier gate and trim | 91.2 | 87.9 | 6.2 | 92.5 | 84.7 | 20.7 | 93.9 | 79.0 | 32.8 |
| Leverage cap and trim | 90.3 | 88.3 | 5.0 | 92.1 | 85.7 | 20.3 | 93.0 | 83.1 | 30.4 |

## 2x training data

### Table 4 at 2x: rules over the 90,735 episodes starting 2024-03-20 .. 2024-12-31 (49,855 traders), collateral lost as a share of the no-intervention $132.0M

| Policy | Liquidations avoided | Collateral lost | Episodes losing >=50% | Orders refused | Notional refused | Exposure removed |
|---|---|---|---|---|---|---|
| No-intervention replay | 0 | 100 | 12.0 | 0 | 0 | 0 |
| Leverage cap at 5x | 93.0 [91.7, 93.9] | 49.3 [46.0, 52.8] | 1.8 | 69.6 | 68.5 | 30.1 |
| Leverage cap at 10x | 77.2 [75.3, 78.5] | 71.4 [67.4, 74.6] | 4.3 | 54.4 | 49.3 | 9.2 |
| Leverage cap at 20x | 54.1 [52.4, 55.3] | 86.8 [84.1, 89.2] | 7.1 | 39.3 | 30.7 | 2.2 |
| Leverage cap at 50x | 19.6 [18.6, 20.5] | 98.7 [98.1, 99.1] | 10.8 | 13.2 | 7.6 | -0.3 |
| Exit threshold f = 50% | 60.4 [58.5, 62.3] | 94.0 [90.9, 97.3] | 12.4 | 0.0 | 0.0 | 21.7 |
| Trim every 15 min | 76.7 [75.1, 78.0] | 87.0 [85.3, 88.9] | 6.4 | 0.0 | 0.0 | 6.4 |
| Trim every 120 min | 53.0 [51.7, 54.4] | 91.1 [89.6, 92.8] | 8.2 | 0.0 | 0.0 | 5.8 |
| Leverage cap at 20x and trim | 85.3 [83.3, 86.6] | 82.2 [79.6, 84.9] | 5.8 | 37.7 | 30.0 | 6.1 |
| Account stop at 0.25K | 86.4 [85.5, 87.4] | 47.2 [43.3, 51.6] | 1.0 | 39.9 | 51.2 | 60.3 |
| Proposal's loss-budget stop | 29.4 [27.0, 32.3] | 62.7 [59.0, 66.8] | 10.2 | 22.6 | 29.7 | 55.5 |
| Random refusal at the 10x cap's rate | 44.5 [43.4, 45.5] | 66.4 [65.2, 67.6] | 5.2 | 56.5 | 37.9 | 33.8 |

### Table 5 at 2x: the liquidation model on 83,857 scoring-quarter decisions (training episodes from 2024-03-20)

| Model | Inputs | AUROC | Log loss | Brier | Skill over barrier | Skill over position-only | Fixed-position AUROC |
|---|---|---|---|---|---|---|---|
| Barrier probability, raw | d, sigma | 0.879 | 0.398 | 0.1337 | – | – | 0.929 |
| Barrier probability, recalibrated | d, sigma | 0.879 | 0.261 | 0.0825 | 0 | – | 0.929 |
| Logistic regression (position-only gate) | Pos | 0.882 | 0.257 | 0.0817 | 1.0 [0.1, 2.1] | 0 | 0.920 |
| Trees | Pos | 0.878 | 0.261 | 0.0829 | -0.5 [-1.5, 0.5] | – | 0.916 |
| Trees | Pos, Acct | 0.883 | 0.256 | 0.0815 | 1.3 [0.4, 2.2] | – | 0.914 |
| Trees (tree gate) | Pos, Acct, Hist | 0.888 | 0.252 | 0.0800 | 3.0 [2.0, 4.2] | 2.0 [1.1, 3.0] | 0.911 |
| Logistic regression (logistic gate) | Pos, Acct, Hist | 0.886 | 0.255 | 0.0811 | 1.8 [0.5, 2.9] | 0.8 [-0.2, 1.5] | 0.914 |
| Recalibrated barrier probability and stop flag | d, sigma, stop flag | 0.889 | 0.253 | 0.0802 | 2.9 [2.5, 3.3] | 1.9 [0.7, 3.0] | – |
| Logistic regression | Pos, Rest | 0.893 | 0.248 | 0.0788 | 4.6 [3.4, 5.7] | 3.6 [2.9, 4.3] | – |
| Trees | Pos, Acct, Hist, Rest | 0.896 | 0.245 | 0.0780 | 5.5 [4.2, 6.6] | 4.5 [3.4, 5.6] | – |
| Logistic regression | Pos, Acct, Hist, Rest | 0.894 | 0.248 | 0.0788 | 4.6 [3.2, 5.8] | 3.6 [2.4, 4.6] | – |

### Table 6 at 2x: gates and rules on the 19,162 scoring-quarter episodes at equal shares of increase orders refused, in % of the no-intervention replay ($42.5M lost, 0.54 liquidations per episode)

| Policy | 23% refused: Liq. avoided | Coll. lost | Notl. refused | 43% refused: Liq. avoided | Coll. lost | Notl. refused | 53% refused: Liq. avoided | Coll. lost | Notl. refused |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 34.6 | 96.8 | 8.7 | 64.3 | 88.9 | 24.0 | 77.3 | 81.1 | 33.7 |
| Barrier gate | 30.3 | 96.5 | 11.0 | 61.7 | 86.4 | 27.1 | 74.8 | 78.7 | 37.2 |
| Position-only gate | 26.8 | 99.3 | 6.1 | 58.8 | 90.7 | 21.4 | 73.3 | 82.8 | 31.5 |
| Logistic gate | 33.0 | 98.8 | 7.6 | 64.5 | 89.6 | 23.2 | 77.1 | 81.5 | 33.1 |
| Leverage cap | 29.3 | 97.9 | 9.6 | 61.5 | 88.4 | 25.1 | 78.1 | 80.6 | 35.0 |
| Random refusal | 14.3 | 89.8 | 12.2 | 30.4 | 75.9 | 26.3 | 39.6 | 69.3 | 35.1 |
| Perfect-foresight bound | 82.4 | 78.0 | 11.7 |  |  |  |  |  |  |
| Trim alone, no order refused | 81.1 | 89.1 | 0 | | | | | | |

| With the trim | 20% refused: Liq. avoided | Coll. lost | Notl. refused | 40% refused: Liq. avoided | Coll. lost | Notl. refused | 52% refused: Liq. avoided | Coll. lost | Notl. refused |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate and trim | 91.4 | 87.7 | 7.9 | 92.9 | 84.5 | 22.8 | 94.2 | 80.5 | 33.0 |
| Barrier gate and trim | 91.9 | 87.1 | 10.0 | 93.1 | 82.5 | 26.0 | 94.5 | 76.5 | 37.0 |
| Leverage cap and trim | 91.4 | 87.7 | 8.6 | 92.3 | 85.0 | 24.1 | 93.3 | 80.9 | 34.2 |

## 5x training data

### Table 4 at 5x: rules over the 215,366 episodes starting 2023-07-01 .. 2024-12-31 (123,130 traders), collateral lost as a share of the no-intervention $280.3M

| Policy | Liquidations avoided | Collateral lost | Episodes losing >=50% | Orders refused | Notional refused | Exposure removed |
|---|---|---|---|---|---|---|
| No-intervention replay | 0 | 100 | 10.9 | 0 | 0 | 0 |
| Leverage cap at 5x | 92.0 [91.4, 92.5] | 45.8 [43.0, 48.8] | 1.5 | 66.2 | 69.1 | 32.0 |
| Leverage cap at 10x | 73.9 [73.0, 74.8] | 69.3 [66.4, 72.0] | 3.8 | 51.4 | 49.3 | 12.9 |
| Leverage cap at 20x | 48.4 [47.6, 49.4] | 86.4 [84.3, 88.2] | 6.6 | 35.5 | 28.6 | 3.6 |
| Leverage cap at 50x | 11.5 [10.9, 12.2] | 99.2 [98.8, 99.4] | 10.3 | 6.5 | 4.2 | 0.1 |
| Exit threshold f = 50% | 65.8 [64.8, 66.9] | 92.5 [89.9, 95.3] | 11.6 | 0.0 | 0.0 | 21.3 |
| Trim every 15 min | 74.5 [73.8, 75.3] | 84.8 [83.0, 86.7] | 5.8 | 0.0 | 0.0 | 8.0 |
| Trim every 120 min | 55.4 [54.6, 56.2] | 89.4 [87.8, 90.6] | 7.1 | 0.0 | 0.0 | 7.2 |
| Leverage cap at 20x and trim | 80.2 [79.4, 81.0] | 80.5 [78.2, 82.7] | 5.4 | 34.0 | 27.7 | 8.2 |
| Account stop at 0.25K | 84.1 [83.4, 84.7] | 44.8 [42.0, 48.3] | 1.4 | 34.0 | 51.2 | 62.7 |
| Proposal's loss-budget stop | 29.0 [27.9, 30.2] | 54.4 [50.9, 58.1] | 9.4 | 20.3 | 35.3 | 58.5 |
| Random refusal at the 10x cap's rate | 44.1 [43.5, 44.7] | 66.8 [65.9, 67.7] | 5.3 | 55.2 | 35.5 | 30.8 |

### Table 5 at 5x: the liquidation model on 83,857 scoring-quarter decisions (training episodes from 2023-07-01)

| Model | Inputs | AUROC | Log loss | Brier | Skill over barrier | Skill over position-only | Fixed-position AUROC |
|---|---|---|---|---|---|---|---|
| Barrier probability, raw | d, sigma | 0.879 | 0.398 | 0.1337 | – | – | 0.929 |
| Barrier probability, recalibrated | d, sigma | 0.879 | 0.264 | 0.0837 | 0 | – | 0.929 |
| Logistic regression (position-only gate) | Pos | 0.882 | 0.261 | 0.0833 | 0.5 [-1.1, 1.9] | 0 | 0.920 |
| Trees | Pos | 0.878 | 0.262 | 0.0835 | 0.2 [-1.2, 1.5] | – | 0.915 |
| Trees | Pos, Acct | 0.882 | 0.258 | 0.0825 | 1.4 [-0.1, 2.8] | – | 0.913 |
| Trees (tree gate) | Pos, Acct, Hist | 0.888 | 0.255 | 0.0812 | 3.0 [1.5, 4.5] | 2.6 [1.6, 3.8] | 0.911 |
| Logistic regression (logistic gate) | Pos, Acct, Hist | 0.886 | 0.262 | 0.0838 | -0.1 [-2.0, 1.6] | -0.6 [-1.5, 0.1] | 0.917 |
| Recalibrated barrier probability and stop flag | d, sigma, stop flag | 0.889 | 0.257 | 0.0818 | 2.2 [1.9, 2.6] | 1.8 [0.1, 3.5] | – |
| Logistic regression | Pos, Rest | 0.894 | 0.250 | 0.0798 | 4.7 [3.2, 6.2] | 4.3 [3.5, 5.1] | – |
| Trees | Pos, Acct, Hist, Rest | 0.897 | 0.247 | 0.0787 | 6.0 [4.4, 7.6] | 5.5 [4.3, 6.9] | – |
| Logistic regression | Pos, Acct, Hist, Rest | 0.895 | 0.252 | 0.0807 | 3.6 [1.7, 5.4] | 3.2 [1.8, 4.3] | – |

### Table 6 at 5x: gates and rules on the 19,162 scoring-quarter episodes at equal shares of increase orders refused, in % of the no-intervention replay ($42.5M lost, 0.54 liquidations per episode)

| Policy | 30% refused: Liq. avoided | Coll. lost | Notl. refused | 50% refused: Liq. avoided | Coll. lost | Notl. refused | 59% refused: Liq. avoided | Coll. lost | Notl. refused |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 46.1 | 95.1 | 13.3 | 72.9 | 83.3 | 31.2 | 83.1 | 75.1 | 40.5 |
| Barrier gate | 43.2 | 93.4 | 16.6 | 70.8 | 81.9 | 33.4 | 80.3 | 73.1 | 43.4 |
| Position-only gate | 39.7 | 98.0 | 9.9 | 69.5 | 86.6 | 27.1 | 81.2 | 78.0 | 37.5 |
| Logistic gate | 46.0 | 97.0 | 11.5 | 73.7 | 85.4 | 28.6 | 83.8 | 76.9 | 38.3 |
| Leverage cap | 40.7 | 95.3 | 14.5 | 74.0 | 83.7 | 31.5 | 83.8 | 75.5 | 40.8 |
| Random refusal | 19.8 | 86.0 | 17.0 | 36.8 | 70.6 | 32.2 | 45.4 | 64.1 | 40.7 |
| Perfect-foresight bound | 82.4 | 78.0 | 11.7 |  |  |  |  |  |  |
| Trim alone, no order refused | 81.1 | 89.1 | 0 | | | | | | |

| With the trim | 27% refused: Liq. avoided | Coll. lost | Notl. refused | 48% refused: Liq. avoided | Coll. lost | Notl. refused | 59% refused: Liq. avoided | Coll. lost | Notl. refused |
|---|---|---|---|---|---|---|---|---|---|
| Tree gate and trim | 92.2 | 86.8 | 12.3 | 93.9 | 81.2 | 30.4 | 95.5 | 74.5 | 40.2 |
| Barrier gate and trim | 92.2 | 86.1 | 15.4 | 93.9 | 79.4 | 32.8 | 95.5 | 71.5 | 43.6 |
| Leverage cap and trim | 91.9 | 86.9 | 13.0 | 93.0 | 83.0 | 30.5 | 94.3 | 76.3 | 40.5 |

