## Sanity baselines (shared engine, declared capital)

| Arm | Episodes | Traders | Reached | Mean depth past line | p99 max drawdown | Orders cut |
|---|---|---|---|---|---|---|
| as_traded | 53,701 | 29,672 | 14.93% | 2.72% | 82.2% | 0.0% |
| stop | 53,701 | 29,672 | 14.93% | 0.10% | 12.0% | 23.5% |

## Step 1: collateral destroyed by declared-line status

| Group | Episodes [95% CI] | Share of collateral destroyed [95% CI] | Share of liquidated collateral | Mean share of own posted collateral destroyed | Declared max drawdown: mean / median |
|---|---|---|---|---|---|
| liquidated, never reached | 13.2% [12.8%, 13.7%] | 14.6% [11.6%, 18.1%] | 41.4% | 57.0% | 3.2% / 2.3% |
| liquidated and reached | 5.4% [5.2%, 5.6%] | 30.6% [25.2%, 35.7%] | 58.6% | 59.1% | 30.5% / 20.5% |
| reached, no liquidation | 9.6% [9.3%, 9.8%] | 35.2% [28.8%, 41.4%] | 0.0% | 11.2% | 26.9% / 18.0% |
| neither | 71.8% [71.3%, 72.3%] | 19.6% [16.4%, 23.3%] | 0.0% | 4.3% | 1.6% / 0.3% |

## Step 2: recorded liquidations reproduced by the re-simulation

| Variant | Price | Within 5 min | Within 60 min [95% CI] | Simulated >60 min early | >60 min late or never | V1 within 60 | V2 within 60 | Unweighted within 60 | False liquidations (share of other legs) | False / recorded | Precision |
|---|---|---|---|---|---|---|---|---|---|---|---|
| venue | hl | 72.0% | 86.7% [86.2%, 87.3%] | 11.4% | 1.9% | 80.9% | 86.8% | 87.2% | 2.43% | 0.14 | 77.1% |
| venue | open | 71.1% | 87.2% [86.7%, 87.8%] | 6.4% | 6.4% | 87.7% | 87.2% | 87.6% | 0.83% | 0.05 | 88.6% |
| m05 | hl | 70.2% | 85.1% [84.4%, 85.7%] | 10.5% | 4.4% | 54.0% | 85.5% | 85.6% | 2.47% | 0.15 | 77.1% |
| m05 | open | 68.7% | 85.1% [84.3%, 85.7%] | 5.8% | 9.2% | 52.3% | 85.5% | 85.6% | 0.82% | 0.05 | 88.9% |
| m10 | hl | 17.2% | 56.5% [55.7%, 57.4%] | 41.7% | 1.8% | 61.2% | 56.5% | 56.7% | 13.60% | 0.81 | 31.6% |
| m10 | open | 23.0% | 60.6% [59.8%, 61.5%] | 37.3% | 2.1% | 60.2% | 60.6% | 60.8% | 11.80% | 0.70 | 36.1% |
| m05_nocost | hl | 67.6% | 82.9% [82.1%, 83.7%] | 9.0% | 8.0% | 48.6% | 83.4% | 83.7% | 2.29% | 0.14 | 78.5% |
| m05_nocost | open | 63.3% | 81.4% [80.5%, 82.3%] | 4.9% | 13.7% | 44.8% | 81.9% | 82.2% | 0.74% | 0.04 | 89.8% |

Primary variant (declared before results were read): venue, minute extreme. Gate for step 3: within 60 min >= 70% -> PASSED (86.7%).

## Step 3: arms (collateral destroyed, real liquidations avoided, orders cut)

| Arm | Collateral destroyed $M [95% CI] | % of as traded [95% CI] | Recorded liquidations avoided [95% CI] | Liquidated collateral avoided | Orders cut [95% CI] | Episodes stopped | Declared line reached | Declared p99 drawdown |
|---|---|---|---|---|---|---|---|---|
| as traded (records) | 85.4 [71.9, 98.0] | 100% | 0% | 0% | 0% | 0% | 14.9% | 82.2% |
| declared stop (shared engine) | 52.6 [45.2, 60.7] | 61.6% [56.5%, 66.8%] | 28.4% [26.7%, 30.0%] | 50.8% | 23.5% [21.9%, 25.2%] | 14.9% | 14.9% | 12.0% |
| declared stop (frictionless) | 52.7 [45.3, 60.8] | 61.7% [56.6%, 66.8%] | 28.5% [26.8%, 30.1%] | 51.3% | 23.7% [22.1%, 25.4%] | 15.0% | 15.1% | 12.2% |
| collateral stop, phi = 25% | 40.2 [34.4, 45.7] | 47.1% [42.9%, 52.8%] | 90.0% [89.2%, 91.0%] | 92.9% | 42.1% [40.1%, 44.2%] | 33.2% | 8.7% | 53.7% |
| collateral stop, phi = 50% | 57.7 [49.5, 66.2] | 67.6% [62.8%, 73.3%] | 71.7% [70.2%, 73.3%] | 78.3% | 27.9% [25.8%, 29.9%] | 21.1% | 12.1% | 75.3% |
| collateral stop, phi = 75% | 70.1 [59.7, 79.8] | 82.1% [77.4%, 87.4%] | 43.4% [41.4%, 45.5%] | 54.4% | 14.8% [12.8%, 16.9%] | 11.2% | 13.9% | 87.5% |
| declared or collateral 25% | 33.4 [28.5, 39.2] | 39.1% [35.2%, 45.0%] | 91.8% [91.0%, 92.6%] | 95.0% | 47.2% [45.4%, 49.2%] | 37.5% | 8.7% | 11.8% |
| declared or collateral 50% | 42.8 [36.8, 49.2] | 50.1% [46.2%, 55.6%] | 76.3% [74.9%, 77.5%] | 88.1% | 38.0% [36.0%, 40.1%] | 28.7% | 12.1% | 12.0% |
| declared or collateral 75% | 48.4 [41.4, 55.4] | 56.6% [52.2%, 63.0%] | 54.0% [52.0%, 55.5%] | 72.7% | 30.4% [28.5%, 32.4%] | 21.6% | 13.9% | 12.2% |

### Paired differences against the declared stop (frictionless engine)

| Arm | Destroyed, change in % of as traded [95% CI] | Liquidations avoided, change [95% CI] | Orders cut, change [95% CI] |
|---|---|---|---|
| coll_25 | -14.6% [-20.2%, -8.9%] | 61.5% [59.8%, 63.7%] | 18.4% [16.6%, 20.1%] |
| coll_50 | 5.9% [0.5%, 11.1%] | 43.2% [41.4%, 45.7%] | 4.2% [2.4%, 6.0%] |
| coll_75 | 20.4% [14.2%, 25.6%] | 14.9% [12.9%, 17.3%] | -8.9% [-10.9%, -7.0%] |
| both_25 | -22.5% [-26.8%, -18.0%] | 63.3% [61.7%, 65.3%] | 23.5% [22.0%, 24.9%] |
| both_50 | -11.5% [-14.9%, -8.2%] | 47.8% [46.3%, 50.0%] | 14.3% [13.1%, 15.4%] |
| both_75 | -5.0% [-8.5%, -1.4%] | 25.5% [23.9%, 27.3%] | 6.7% [5.8%, 7.7%] |

### Harm per episode, and where the remaining harm sits

| Arm | Mean share of own posted collateral destroyed [95% CI] | Episodes losing >= 50% of posted collateral | Remaining destroyed USD in episodes that never reach the declared line (as traded) |
|---|---|---|---|
| as traded (records) | 14.9% [14.6%, 15.2%] | 13.0% | 34.2% |
| declared stop (shared engine) | 13.3% [13.0%, 13.6%] | 10.9% | 53.9% |
| declared stop (frictionless) | 13.3% [13.0%, 13.6%] | 10.9% | 53.9% |
| collateral stop, phi = 25% | 8.6% [8.5%, 8.7%] | 0.7% | 49.1% |
| collateral stop, phi = 50% | 12.0% [11.8%, 12.2%] | 10.7% | 41.7% |
| collateral stop, phi = 75% | 14.0% [13.8%, 14.3%] | 12.1% | 39.5% |
| declared or collateral 25% | 8.1% [8.0%, 8.2%] | 0.7% | 57.9% |
| declared or collateral 50% | 11.1% [10.9%, 11.3%] | 9.1% | 54.5% |
| declared or collateral 75% | 12.8% [12.5%, 13.0%] | 10.3% | 54.7% |

### By where the declared 10% line sits in the trader's own committed collateral (phi_eff = 0.1 x declared capital / K)

| phi_eff | Episodes | Share of as-traded destroyed USD | Episodes with a liquidation | Destroyed, % of tier as traded: declared stop / coll 50% / declared or coll 50% | Liquidations avoided: declared stop / coll 50% / declared or coll 50% | Orders cut: declared stop / coll 50% |
|---|---|---|---|---|---|---|
| <= 25% | 34.1% | 33.3% | 4.4% | 23% / 53% / 21% | 89% / 76% / 94% | 48% / 27% |
| 25-50% | 13.9% | 17.3% | 10.2% | 70% / 77% / 65% | 76% / 80% / 89% | 30% / 30% |
| 50-100% | 15.4% | 24.4% | 16.6% | 74% / 72% / 57% | 58% / 81% / 88% | 17% / 30% |
| > 100% | 36.6% | 25.0% | 35.8% | 95% / 76% / 73% | 5% / 68% / 69% | 2% / 27% |
