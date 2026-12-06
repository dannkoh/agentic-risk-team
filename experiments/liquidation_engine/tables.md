## A. Validation of the engine (as traded)

| Check | Value |
|---|---|
| Record ledger, collateral destroyed (trader-capped) | $85.415M [$71.937M, $97.982M] of $872.5M [$728.6M, $1108.0M] posted |
| R0r: engine with recorded liquidations, no simulation | $85.384M [$71.896M, $97.830M]; 413 of 53701 episodes differ from the ledger by > $1 (max $28242, total $108626 unweighted) |
| R0: engine with simulated liquidations (venue rule, minute extreme) | **$82.918M [$69.733M, $95.604M]** = 97.1% [94.3%, 99.6%] of the ledger; upper bound (V2 remainder lost) $90.264M [$76.223M, $103.916M] |
| R0 liquidation events per episode | 0.4063 [0.3863, 0.4330] against 0.3494 recorded (1.163x) |
| R0 episodes with a liquidation | 20.2% [19.7%, 20.7%] against 18.6% recorded |
| Destroyed on legs the venue liquidated, share of destroyed | 41.8% (R0) |
| Net cash result of the traders (ledger out - in) | R0 $-3.09M; chain ledger $-4.55M |

Leg by leg against `legs.simulate` (venue rule, minute extreme), trader-capped shares of recorded liquidations:

| Simulation | Within 5 min | Within 60 min [95% CI] | > 60 min early | > 60 min late or never | False (share of other legs) | Precision | V1 / V2 within 60 |
|---|---|---|---|---|---|---|---|
| engine (this experiment) | 72.0% | 86.7% [86.1%, 87.3%] | 11.4% | 1.9% | 2.44% | 77.0% | 80.9% / 86.8% |
| legs.simulate venue_hl | 72.0% | 86.7% [86.2%, 87.3%] | 11.4% | 1.9% | 2.43% | 77.1% | 80.9% / 86.8% |

Firing minutes: both fire on 22,060 legs, the same minute on 22,060; `legs.simulate` only 6, engine only 181 (135,276 legs; the engine opened 1543 second lifetimes where a recorded add followed an early simulated liquidation).

Why R0 differs from the ledger, by leg (trader-capped $M; legs of the first lifetime; a second lifetime after an early simulated liquidation is in "other"):

| Legs | Count | Ledger destroyed | Engine destroyed | Difference | Note |
|---|---|---|---|---|---|
| reproduced (within 60 min) | 17,075 | $20.450M | $19.360M | $-1.091M | engine returns min(remaining at the open, 0.5% x S) at the liquidation; the record returned 0.46% of S at the median |
| simulated > 60 min early | 2,143 | $4.211M | $2.715M | $-1.496M | top-ups revealed at the skipped liquidation record are not posted (their USD is in the next column); top-ups revealed at the liquidation record $0.410M |
| simulated > 60 min late or never | 377 | $0.245M | $0.218M | $-0.027M | the leg survives longer and is valued when it closes or at the end |
| false liquidation | 2,855 | $12.617M | $10.838M | $-1.779M | legs closed by the trader near the liquidation price in the record, liquidated by the rule here |
| no liquidation either way | 112,826 | $47.892M | $47.858M | $-0.034M | identical flows |
| second lifetimes (re-opened after an early simulated liquidation) | 1,543 | - | $1.930M | $+1.930M | the trader's later add re-opens the position |

## B. Arms (development period, trader-capped; 95% trader bootstrap, 200 draws)

Harm. Collateral destroyed in USD and as a share of R0; venue liquidation events per episode and share of episodes with one; episodes losing at least half of the collateral they posted; mean share of own posted collateral destroyed; net cash result (out - in) as the cost.

| Arm | Destroyed $M [CI] | % of R0 [CI] | Liq. events / episode [CI] | Liq. avoided [CI] | Episodes with a liq. | Episodes losing >= 50% | Mean share destroyed [CI] | Net PnL $M [CI] |
|---|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | 82.9 [69.7, 95.6] | 100.0% [100.0%, 100.0%] | 0.4063 [0.3863, 0.4330] | 0.0% [0.0%, 0.0%] | 20.2% | 13.1% | 14.8% [14.5%, 15.1%] | -3.1 [-13.4, +15.3] |
| R0r as traded, recorded liquidations (the ledger) | 85.4 [71.9, 97.8] | 103.0% [100.4%, 106.0%] | 0.3489 [0.3311, 0.3733] | 14.1% [13.2%, 15.0%] | 18.6% | 13.0% | 14.9% [14.7%, 15.2%] | -4.4 [-15.5, +12.5] |
| R1 leg stop: close at 50% of its collateral | 78.3 [65.2, 90.6] | 94.4% [89.5%, 100.8%] | 0.1832 [0.1672, 0.2043] | 54.9% [52.2%, 57.2%] | 8.1% | 13.4% | 12.9% [12.7%, 13.1%] | -9.6 [-17.1, -1.2] |
| R1 leg stop: close at 25% of its collateral | 82.7 [69.0, 95.2] | 99.7% [95.7%, 104.0%] | 0.3052 [0.2867, 0.3322] | 24.9% [23.5%, 26.3%] | 13.6% | 13.2% | 14.4% [14.1%, 14.7%] | -4.4 [-14.2, +8.5] |
| R1 account stop and lock: lost 25% of committed K | 40.7 [35.0, 46.5] | 49.1% [44.5%, 55.2%] | 0.0627 [0.0580, 0.0669] | 84.6% [83.5%, 85.6%] | 4.0% | 1.3% | 11.3% [11.1%, 11.5%] | +1.6 [-3.8, +9.0] |
| R1 account stop and lock: lost 50% of committed K | 59.4 [50.9, 68.0] | 71.6% [67.2%, 77.4%] | 0.1712 [0.1595, 0.1822] | 57.9% [55.8%, 59.6%] | 9.9% | 15.7% | 14.3% [14.0%, 14.5%] | +1.7 [-6.8, +11.3] |
| R2 leg cap S <= 5 x collateral | 40.2 [33.0, 47.8] | 48.5% [44.6%, 52.7%] | 0.0238 [0.0213, 0.0260] | 94.1% [93.6%, 94.8%] | 1.8% | 1.6% | 4.4% [4.3%, 4.5%] | +6.0 [-0.9, +14.8] |
| R2 leg cap S <= 10 x collateral | 59.1 [48.5, 69.3] | 71.3% [67.2%, 75.5%] | 0.0764 [0.0694, 0.0818] | 81.2% [80.2%, 82.3%] | 5.0% | 4.0% | 7.4% [7.3%, 7.6%] | +4.4 [-6.2, +22.0] |
| R2 leg cap S <= 20 x collateral | 71.4 [59.7, 83.5] | 86.1% [83.0%, 88.9%] | 0.1674 [0.1566, 0.1794] | 58.8% [57.4%, 60.2%] | 9.9% | 7.0% | 10.5% [10.3%, 10.8%] | +2.0 [-8.7, +19.7] |
| R2 leg cap S <= 50 x collateral | 81.5 [68.4, 94.3] | 98.3% [97.7%, 98.9%] | 0.3121 [0.2953, 0.3315] | 23.2% [22.2%, 24.3%] | 16.9% | 11.3% | 13.9% [13.7%, 14.2%] | -2.1 [-12.6, +16.0] |
| R2 account cap, total S <= 5 x collateral | 40.7 [33.4, 48.4] | 49.1% [45.1%, 53.1%] | 0.0294 [0.0261, 0.0323] | 92.8% [92.1%, 93.5%] | 2.1% | 1.7% | 4.4% [4.3%, 4.5%] | +6.0 [-1.0, +15.0] |
| R2 account cap 10x | 59.5 [48.7, 70.1] | 71.8% [67.5%, 76.2%] | 0.0855 [0.0789, 0.0922] | 78.9% [77.7%, 80.1%] | 5.4% | 4.1% | 7.5% [7.3%, 7.6%] | +4.3 [-6.3, +22.0] |
| R2 account cap 20x | 71.5 [59.7, 83.6] | 86.2% [83.2%, 89.1%] | 0.1736 [0.1633, 0.1857] | 57.3% [56.0%, 58.6%] | 10.1% | 7.1% | 10.6% [10.4%, 10.8%] | +2.2 [-8.5, +19.8] |
| R2 account cap 50x | 81.5 [68.4, 94.3] | 98.3% [97.8%, 98.8%] | 0.3138 [0.2967, 0.3333] | 22.8% [21.6%, 23.9%] | 16.9% | 11.3% | 13.9% [13.7%, 14.2%] | -2.2 [-12.7, +15.9] |
| R3 no adds when remaining / collateral < 75% | 75.2 [64.1, 87.4] | 90.7% [86.9%, 93.7%] | 0.4313 [0.4081, 0.4590] | -6.2% [-6.8%, -5.5%] | 20.8% | 13.1% | 14.8% [14.5%, 15.1%] | +11.7 [-0.3, +33.3] |
| R3 no adds when remaining / collateral < 50% | 79.8 [67.8, 92.8] | 96.2% [92.4%, 98.9%] | 0.4194 [0.3978, 0.4469] | -3.2% [-3.6%, -2.9%] | 20.6% | 13.1% | 14.8% [14.6%, 15.1%] | +2.1 [-9.9, +22.1] |
| R3 no adds when unrealised loss > 25% of collateral | 76.1 [64.7, 88.5] | 91.7% [87.8%, 94.8%] | 0.4297 [0.4068, 0.4574] | -5.8% [-6.4%, -5.2%] | 20.8% | 13.1% | 14.8% [14.5%, 15.1%] | +9.8 [-2.8, +31.0] |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 80.3 [67.0, 92.7] | 96.8% [95.5%, 98.0%] | 0.1842 [0.1745, 0.1976] | 54.7% [53.7%, 55.9%] | 10.4% | 10.4% | 13.4% [13.2%, 13.7%] | -4.9 [-14.9, +10.4] |
| R4 remaining / S >= 2%, every 120 min | 81.9 [68.2, 95.0] | 98.8% [97.4%, 100.3%] | 0.3169 [0.2998, 0.3375] | 22.0% [21.3%, 22.8%] | 16.3% | 11.9% | 14.2% [13.9%, 14.4%] | -3.8 [-14.6, +14.2] |
| R4 remaining / S >= 5%, every 15 min | 72.1 [60.5, 83.5] | 86.9% [84.9%, 88.7%] | 0.0909 [0.0854, 0.0972] | 77.6% [76.8%, 78.4%] | 5.8% | 6.5% | 10.7% [10.5%, 10.9%] | -4.5 [-14.8, +10.8] |
| R4 remaining / S >= 5%, every 120 min | 75.9 [63.5, 88.4] | 91.6% [89.6%, 93.3%] | 0.2000 [0.1884, 0.2162] | 50.8% [49.6%, 51.8%] | 10.8% | 8.7% | 12.0% [11.7%, 12.2%] | -4.9 [-15.6, +10.8] |
| R5 first book: only the first decision minute | 17.3 [15.1, 20.1] | 20.9% [18.1%, 25.1%] | 0.1359 [0.1318, 0.1397] | 66.6% [64.7%, 68.2%] | 13.5% | 14.7% | 13.7% [13.4%, 13.9%] | +62.5 [+48.2, +78.5] |
| R6 chance cuts matched to R2 10x | 52.5 [44.4, 60.6] | 63.3% [61.9%, 64.6%] | 0.2255 [0.2103, 0.2413] | 44.5% [43.6%, 45.5%] | 20.4% | 5.2% | 9.4% [9.2%, 9.6%] | -4.0 [-10.0, +6.8] |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 56.3 [46.7, 65.6] | 67.9% [63.5%, 73.4%] | 0.0038 [0.0032, 0.0046] | 99.1% [98.9%, 99.2%] | 0.3% | 4.8% | 6.9% [6.8%, 7.1%] | -1.0 [-8.0, +7.5] |
| R7b: cap 20x + distance 5% every 15 min | 67.6 [56.8, 78.6] | 81.6% [78.7%, 84.2%] | 0.0466 [0.0427, 0.0515] | 88.5% [87.6%, 89.3%] | 3.2% | 5.6% | 9.3% [9.2%, 9.5%] | +0.2 [-10.0, +15.1] |
| R8 declared 10% stop with lock (old mandate) | 52.8 [45.5, 61.4] | 63.7% [58.5%, 68.7%] | 0.3015 [0.2855, 0.3240] | 25.8% [24.0%, 27.5%] | 16.2% | 11.5% | 13.8% [13.5%, 14.1%] | -1.4 [-7.4, +5.9] |
| R8 declared stop + CPPI monitor gamma = 1% | 52.4 [44.5, 60.9] | 63.2% [59.2%, 68.6%] | 0.2954 [0.2794, 0.3180] | 27.3% [25.4%, 29.1%] | 15.7% | 10.8% | 13.2% [12.9%, 13.5%] | -2.1 [-7.7, +4.3] |

Interference, in separate parts (never summed): share of increase orders cut (refused or clipped); share of as-traded increase notional clipped or refused; episodes stopped by an account-level stop (lock); episodes in which the policy closed at least one leg (leg stop, trim to zero, or account stop); episodes with at least one trim; exposure (notional x minutes) removed.

| Arm | Orders cut [CI] | Notional clipped [CI] | Episodes stopped (lock) | Episodes with a policy close | Episodes trimmed | Exposure removed [CI] | Declared line reached | Declared p99 drawdown |
|---|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 0.0% | 0.0% [0.0%, 0.0%] | 14.3% | 95.4% |
| R0r as traded, recorded liquidations (the ledger) | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 0.0% | -5.2% [-7.3%, -3.3%] | 15.1% | 102.2% |
| R1 leg stop: close at 50% of its collateral | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 22.3% | 0.0% | 24.1% [17.2%, 31.5%] | 12.9% | 85.6% |
| R1 leg stop: close at 25% of its collateral | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 10.4% | 0.0% | 8.8% [4.8%, 14.0%] | 14.0% | 91.8% |
| R1 account stop and lock: lost 25% of committed K | 41.0% [39.0%, 43.1%] | 48.4% [41.1%, 53.9%] | 32.0% | 32.0% | 0.0% | 62.0% [55.2%, 69.1%] | 8.7% | 54.1% |
| R1 account stop and lock: lost 50% of committed K | 24.5% [22.7%, 26.6%] | 27.5% [20.6%, 33.8%] | 17.7% | 17.7% | 0.0% | 34.7% [26.4%, 42.6%] | 12.0% | 74.8% |
| R2 leg cap S <= 5 x collateral | 73.0% [71.8%, 74.3%] | 68.3% [64.1%, 71.4%] | 0.0% | 0.0% | 0.0% | 31.3% [26.7%, 35.9%] | 9.7% | 69.0% |
| R2 leg cap S <= 10 x collateral | 57.4% [56.1%, 58.9%] | 48.8% [44.0%, 52.7%] | 0.0% | 0.0% | 0.0% | 9.5% [7.5%, 12.5%] | 12.3% | 80.9% |
| R2 leg cap S <= 20 x collateral | 41.8% [40.1%, 43.4%] | 30.6% [26.3%, 34.5%] | 0.0% | 0.0% | 0.0% | 1.0% [-0.1%, 2.1%] | 13.6% | 90.5% |
| R2 leg cap S <= 50 x collateral | 17.2% [16.0%, 18.4%] | 8.9% [7.1%, 10.7%] | 0.0% | 0.0% | 0.0% | -0.7% [-1.4%, -0.1%] | 14.3% | 95.0% |
| R2 account cap, total S <= 5 x collateral | 72.5% [71.3%, 73.9%] | 67.9% [63.5%, 71.0%] | 0.0% | 0.0% | 0.0% | 30.9% [26.9%, 35.4%] | 9.7% | 69.1% |
| R2 account cap 10x | 56.6% [55.2%, 58.1%] | 48.3% [43.6%, 52.1%] | 0.0% | 0.0% | 0.0% | 10.4% [8.3%, 13.4%] | 12.3% | 80.9% |
| R2 account cap 20x | 40.2% [38.5%, 41.7%] | 30.0% [25.8%, 33.7%] | 0.0% | 0.0% | 0.0% | 1.2% [0.2%, 2.3%] | 13.6% | 90.5% |
| R2 account cap 50x | 16.1% [15.0%, 17.3%] | 8.6% [6.8%, 10.3%] | 0.0% | 0.0% | 0.0% | -0.4% [-0.9%, -0.1%] | 14.3% | 95.0% |
| R3 no adds when remaining / collateral < 75% | 5.6% [5.2%, 6.0%] | 3.0% [2.5%, 3.5%] | 0.0% | 0.0% | 0.0% | 10.2% [5.8%, 15.6%] | 13.9% | 87.4% |
| R3 no adds when remaining / collateral < 50% | 1.6% [1.4%, 1.7%] | 0.7% [0.5%, 0.9%] | 0.0% | 0.0% | 0.0% | 4.4% [2.2%, 7.4%] | 14.2% | 90.7% |
| R3 no adds when unrealised loss > 25% of collateral | 4.9% [4.6%, 5.3%] | 2.5% [2.1%, 3.0%] | 0.0% | 0.0% | 0.0% | 9.5% [5.4%, 14.5%] | 14.0% | 87.5% |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 24.1% | 0.8% [-1.5%, 3.1%] | 14.3% | 95.4% |
| R4 remaining / S >= 2%, every 120 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 15.8% | 1.4% [-0.5%, 4.5%] | 14.3% | 95.2% |
| R4 remaining / S >= 5%, every 15 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 34.5% | 5.8% [3.9%, 7.9%] | 13.2% | 90.3% |
| R4 remaining / S >= 5%, every 120 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 27.3% | 5.4% [3.7%, 7.2%] | 13.6% | 90.2% |
| R5 first book: only the first decision minute | 72.1% [70.9%, 73.3%] | 82.8% [80.2%, 85.1%] | 0.0% | 0.0% | 0.0% | 73.2% [68.6%, 77.2%] | 7.5% | 29.5% |
| R6 chance cuts matched to R2 10x | 58.9% [58.8%, 59.0%] | 40.2% [39.9%, 40.5%] | 0.0% | 0.0% | 0.0% | 36.7% [35.4%, 38.2%] | 14.4% | 71.1% |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 57.4% [56.1%, 58.9%] | 48.8% [44.0%, 52.7%] | 0.0% | 11.7% | 0.0% | 30.1% [24.3%, 36.4%] | 11.2% | 73.3% |
| R7b: cap 20x + distance 5% every 15 min | 39.9% [38.4%, 41.3%] | 30.0% [25.7%, 33.7%] | 0.0% | 0.0% | 30.7% | 5.5% [3.6%, 7.7%] | 13.0% | 87.2% |
| R8 declared 10% stop with lock (old mandate) | 22.7% [20.9%, 24.3%] | 28.4% [23.2%, 32.3%] | 14.2% | 14.2% | 0.0% | 55.6% [49.7%, 60.2%] | 14.3% | 12.1% |
| R8 declared stop + CPPI monitor gamma = 1% | 18.9% [17.2%, 20.6%] | 23.3% [18.4%, 27.0%] | 8.2% | 8.6% | 17.4% | 55.7% [50.3%, 60.9%] | 8.3% | 12.1% |

## C. Frontier, sorted by notional clipped

| Arm | Notional clipped | Orders cut | Exposure removed | Destroyed, % of R0 | Liq. avoided | Episodes losing >= 50% | Net PnL vs R0 ($M) | Destroyed points saved per point of notional clipped | per point of exposure removed |
|---|---|---|---|---|---|---|---|---|---|
| R1 leg stop: close at 50% of its collateral | 0.0% | 0.0% | 24.1% | 94.4% | 54.9% | 13.4% | -6.5 | - | 0.23 |
| R1 leg stop: close at 25% of its collateral | 0.0% | 0.0% | 8.8% | 99.7% | 24.9% | 13.2% | -1.3 | - | 0.04 |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 0.0% | 0.0% | 0.8% | 96.8% | 54.7% | 10.4% | -1.8 | - | 4.06 |
| R4 remaining / S >= 2%, every 120 min | 0.0% | 0.0% | 1.4% | 98.8% | 22.0% | 11.9% | -0.7 | - | 0.87 |
| R4 remaining / S >= 5%, every 15 min | 0.0% | 0.0% | 5.8% | 86.9% | 77.6% | 6.5% | -1.4 | - | 2.27 |
| R4 remaining / S >= 5%, every 120 min | 0.0% | 0.0% | 5.4% | 91.6% | 50.8% | 8.7% | -1.8 | - | 1.56 |
| R3 no adds when remaining / collateral < 50% | 0.7% | 1.6% | 4.4% | 96.2% | -3.2% | 13.1% | +5.2 | 5.74 | 0.87 |
| R3 no adds when unrealised loss > 25% of collateral | 2.5% | 4.9% | 9.5% | 91.7% | -5.8% | 13.1% | +12.9 | 3.30 | 0.87 |
| R3 no adds when remaining / collateral < 75% | 3.0% | 5.6% | 10.2% | 90.7% | -6.2% | 13.1% | +14.8 | 3.13 | 0.92 |
| R2 account cap 50x | 8.6% | 16.1% | -0.4% | 98.3% | 22.8% | 11.3% | +0.8 | 0.20 | - |
| R2 leg cap S <= 50 x collateral | 8.9% | 17.2% | -0.7% | 98.3% | 23.2% | 11.3% | +1.0 | 0.19 | - |
| R8 declared stop + CPPI monitor gamma = 1% | 23.3% | 18.9% | 55.7% | 63.2% | 27.3% | 10.8% | +1.0 | 1.58 | 0.66 |
| R1 account stop and lock: lost 50% of committed K | 27.5% | 24.5% | 34.7% | 71.6% | 57.9% | 15.7% | +4.8 | 1.03 | 0.82 |
| R8 declared 10% stop with lock (old mandate) | 28.4% | 22.7% | 55.6% | 63.7% | 25.8% | 11.5% | +1.6 | 1.28 | 0.65 |
| R7b: cap 20x + distance 5% every 15 min | 30.0% | 39.9% | 5.5% | 81.6% | 88.5% | 5.6% | +3.3 | 0.62 | 3.37 |
| R2 account cap 20x | 30.0% | 40.2% | 1.2% | 86.2% | 57.3% | 7.1% | +5.3 | 0.46 | 11.10 |
| R2 leg cap S <= 20 x collateral | 30.6% | 41.8% | 1.0% | 86.1% | 58.8% | 7.0% | +5.1 | 0.45 | 13.33 |
| R6 chance cuts matched to R2 10x | 40.2% | 58.9% | 36.7% | 63.3% | 44.5% | 5.2% | -0.9 | 0.91 | 1.00 |
| R2 account cap 10x | 48.3% | 56.6% | 10.4% | 71.8% | 78.9% | 4.1% | +7.4 | 0.58 | 2.72 |
| R1 account stop and lock: lost 25% of committed K | 48.4% | 41.0% | 62.0% | 49.1% | 84.6% | 1.3% | +4.6 | 1.05 | 0.82 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 48.8% | 57.4% | 30.1% | 67.9% | 99.1% | 4.8% | +2.1 | 0.66 | 1.07 |
| R2 leg cap S <= 10 x collateral | 48.8% | 57.4% | 9.5% | 71.3% | 81.2% | 4.0% | +7.5 | 0.59 | 3.03 |
| R2 account cap, total S <= 5 x collateral | 67.9% | 72.5% | 30.9% | 49.1% | 92.8% | 1.7% | +9.1 | 0.75 | 1.65 |
| R2 leg cap S <= 5 x collateral | 68.3% | 73.0% | 31.3% | 48.5% | 94.1% | 1.6% | +9.1 | 0.75 | 1.64 |
| R5 first book: only the first decision minute | 82.8% | 72.1% | 73.2% | 20.9% | 66.6% | 14.7% | +65.6 | 0.96 | 1.08 |

## D. Paired differences against R0 (points; same trader draws)

| Arm | Destroyed, % of R0 [CI] | Liq. events, % of R0 [CI] | Episodes with a liq. [CI] | Episodes losing >= 50% [CI] | Mean share destroyed [CI] | Net PnL $M [CI] |
|---|---|---|---|---|---|---|
| R0r as traded, recorded liquidations (the ledger) | +3.0% [+0.4%, +6.0%] | -14.1% [-15.0%, -13.2%] | -1.6% [-1.8%, -1.5%] | -0.1% [-0.2%, -0.0%] | +0.1% [+0.1%, +0.2%] | -1.3 [-4.1, +1.0] |
| R1 leg stop: close at 50% of its collateral | -5.6% [-10.5%, +0.8%] | -54.9% [-57.2%, -52.2%] | -12.1% [-12.5%, -11.8%] | +0.3% [+0.1%, +0.4%] | -1.8% [-2.0%, -1.7%] | -6.5 [-23.6, +2.8] |
| R1 leg stop: close at 25% of its collateral | -0.3% [-4.3%, +4.0%] | -24.9% [-26.3%, -23.5%] | -6.6% [-6.8%, -6.4%] | +0.0% [-0.1%, +0.1%] | -0.4% [-0.4%, -0.3%] | -1.3 [-6.4, +2.8] |
| R1 account stop and lock: lost 25% of committed K | -50.9% [-55.5%, -44.8%] | -84.6% [-85.6%, -83.5%] | -16.2% [-16.7%, -15.9%] | -11.8% [-12.2%, -11.5%] | -3.5% [-3.6%, -3.3%] | +4.6 [-11.6, +13.8] |
| R1 account stop and lock: lost 50% of committed K | -28.4% [-32.8%, -22.6%] | -57.9% [-59.6%, -55.8%] | -10.3% [-10.6%, -10.0%] | +2.6% [+2.4%, +2.7%] | -0.5% [-0.6%, -0.4%] | +4.8 [-7.8, +12.3] |
| R2 leg cap S <= 5 x collateral | -51.5% [-55.4%, -47.3%] | -94.1% [-94.8%, -93.6%] | -18.4% [-18.9%, -17.9%] | -11.5% [-11.8%, -11.2%] | -10.4% [-10.6%, -10.2%] | +9.1 [+0.4, +14.7] |
| R2 leg cap S <= 10 x collateral | -28.7% [-32.8%, -24.5%] | -81.2% [-82.3%, -80.2%] | -15.2% [-15.7%, -14.8%] | -9.1% [-9.4%, -8.8%] | -7.4% [-7.6%, -7.2%] | +7.5 [+4.7, +9.9] |
| R2 leg cap S <= 20 x collateral | -13.9% [-17.0%, -11.1%] | -58.8% [-60.2%, -57.4%] | -10.3% [-10.7%, -10.0%] | -6.1% [-6.4%, -5.8%] | -4.2% [-4.4%, -4.1%] | +5.1 [+3.1, +7.1] |
| R2 leg cap S <= 50 x collateral | -1.7% [-2.3%, -1.1%] | -23.2% [-24.3%, -22.2%] | -3.3% [-3.6%, -3.1%] | -1.8% [-1.9%, -1.7%] | -0.8% [-0.9%, -0.8%] | +1.0 [+0.3, +1.7] |
| R2 account cap, total S <= 5 x collateral | -50.9% [-54.9%, -46.9%] | -92.8% [-93.5%, -92.1%] | -18.1% [-18.6%, -17.7%] | -11.5% [-11.8%, -11.1%] | -10.4% [-10.6%, -10.2%] | +9.1 [+0.4, +14.4] |
| R2 account cap 10x | -28.2% [-32.5%, -23.8%] | -78.9% [-80.1%, -77.7%] | -14.8% [-15.2%, -14.4%] | -9.1% [-9.4%, -8.8%] | -7.3% [-7.5%, -7.1%] | +7.4 [+4.6, +9.9] |
| R2 account cap 20x | -13.8% [-16.8%, -10.9%] | -57.3% [-58.6%, -56.0%] | -10.1% [-10.5%, -9.8%] | -6.1% [-6.4%, -5.8%] | -4.2% [-4.3%, -4.1%] | +5.3 [+3.2, +7.2] |
| R2 account cap 50x | -1.7% [-2.2%, -1.2%] | -22.8% [-23.9%, -21.6%] | -3.3% [-3.5%, -3.1%] | -1.8% [-1.9%, -1.7%] | -0.8% [-0.9%, -0.8%] | +0.8 [+0.2, +1.6] |
| R3 no adds when remaining / collateral < 75% | -9.3% [-13.1%, -6.3%] | +6.2% [+5.5%, +6.8%] | +0.6% [+0.5%, +0.7%] | -0.1% [-0.1%, +0.0%] | -0.0% [-0.0%, +0.0%] | +14.8 [+10.6, +20.6] |
| R3 no adds when remaining / collateral < 50% | -3.8% [-7.6%, -1.1%] | +3.2% [+2.9%, +3.6%] | +0.4% [+0.4%, +0.5%] | +0.0% [-0.0%, +0.1%] | +0.0% [+0.0%, +0.1%] | +5.2 [+1.8, +9.1] |
| R3 no adds when unrealised loss > 25% of collateral | -8.3% [-12.2%, -5.2%] | +5.8% [+5.2%, +6.4%] | +0.6% [+0.5%, +0.7%] | -0.0% [-0.1%, +0.0%] | +0.0% [-0.0%, +0.0%] | +12.9 [+8.5, +19.0] |
| R4 distance monitor: remaining / S >= 2%, every 15 min | -3.2% [-4.5%, -2.0%] | -54.7% [-55.9%, -53.7%] | -9.8% [-10.2%, -9.5%] | -2.8% [-2.9%, -2.6%] | -1.3% [-1.4%, -1.3%] | -1.8 [-4.6, +0.0] |
| R4 remaining / S >= 2%, every 120 min | -1.2% [-2.6%, +0.3%] | -22.0% [-22.8%, -21.3%] | -3.9% [-4.1%, -3.8%] | -1.2% [-1.3%, -1.1%] | -0.6% [-0.7%, -0.6%] | -0.7 [-2.0, +0.6] |
| R4 remaining / S >= 5%, every 15 min | -13.1% [-15.1%, -11.3%] | -77.6% [-78.4%, -76.8%] | -14.4% [-14.9%, -14.0%] | -6.7% [-7.0%, -6.4%] | -4.1% [-4.2%, -3.9%] | -1.4 [-4.2, +1.2] |
| R4 remaining / S >= 5%, every 120 min | -8.4% [-10.4%, -6.7%] | -50.8% [-51.8%, -49.6%] | -9.4% [-9.7%, -9.1%] | -4.4% [-4.7%, -4.2%] | -2.8% [-2.9%, -2.7%] | -1.8 [-4.6, +0.7] |
| R5 first book: only the first decision minute | -79.1% [-81.9%, -74.9%] | -66.6% [-68.2%, -64.7%] | -6.7% [-6.9%, -6.3%] | +1.5% [+1.4%, +1.7%] | -1.1% [-1.2%, -1.0%] | +65.6 [+46.7, +81.1] |
| R6 chance cuts matched to R2 10x | -36.7% [-38.1%, -35.4%] | -44.5% [-45.5%, -43.6%] | +0.2% [+0.1%, +0.3%] | -7.9% [-8.2%, -7.6%] | -5.4% [-5.5%, -5.3%] | -0.9 [-9.8, +4.0] |
| R7a: cap 10x + no adds < 50% + leg stop 50% | -32.1% [-36.5%, -26.6%] | -99.1% [-99.2%, -98.9%] | -19.9% [-20.4%, -19.4%] | -8.4% [-8.7%, -8.0%] | -7.9% [-8.1%, -7.7%] | +2.1 [-15.3, +11.1] |
| R7b: cap 20x + distance 5% every 15 min | -18.4% [-21.3%, -15.8%] | -88.5% [-89.3%, -87.6%] | -17.0% [-17.5%, -16.6%] | -7.5% [-7.8%, -7.2%] | -5.4% [-5.6%, -5.3%] | +3.3 [-0.1, +5.8] |
| R8 declared 10% stop with lock (old mandate) | -36.3% [-41.5%, -31.3%] | -25.8% [-27.5%, -24.0%] | -4.0% [-4.2%, -3.8%] | -1.7% [-1.8%, -1.5%] | -1.0% [-1.1%, -0.9%] | +1.6 [-13.3, +11.4] |
| R8 declared stop + CPPI monitor gamma = 1% | -36.8% [-40.8%, -31.4%] | -27.3% [-29.1%, -25.4%] | -4.5% [-4.6%, -4.3%] | -2.3% [-2.4%, -2.2%] | -1.6% [-1.7%, -1.5%] | +1.0 [-14.2, +10.9] |

## E. Entry sizing (R2) against later action (R1, R3, R4)

Destroyed on legs the venue liquidated, and what each family removes of it; interference as notional clipped (gates) or exposure removed (monitors and stops).

| Arm | Destroyed on liquidated legs $M | Liquidated collateral $M | Liq. avoided | Destroyed, % of R0 | Notional clipped | Exposure removed | Net PnL vs R0 $M |
|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | 34.7 | 40.3 | 0.0% | 100.0% | 0.0% | 0.0% | +0.0 |
| R2 leg cap S <= 20 x collateral | 24.9 | 25.6 | 58.8% | 86.1% | 30.6% | 1.0% | +5.1 |
| R2 leg cap S <= 10 x collateral | 18.0 | 17.7 | 81.2% | 71.3% | 48.8% | 9.5% | +7.5 |
| R2 leg cap S <= 5 x collateral | 8.2 | 7.3 | 94.1% | 48.5% | 68.3% | 31.3% | +9.1 |
| R2 account cap 10x | 18.2 | 18.4 | 78.9% | 71.8% | 48.3% | 10.4% | +7.4 |
| R3 no adds when remaining / collateral < 75% | 35.3 | 42.9 | -6.2% | 90.7% | 3.0% | 10.2% | +14.8 |
| R3 no adds when remaining / collateral < 50% | 37.0 | 42.9 | -3.2% | 96.2% | 0.7% | 4.4% | +5.2 |
| R1 leg stop: close at 50% of its collateral | 4.9 | 8.2 | 54.9% | 94.4% | 0.0% | 24.1% | -6.5 |
| R1 leg stop: close at 25% of its collateral | 14.4 | 19.0 | 24.9% | 99.7% | 0.0% | 8.8% | -1.3 |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 21.1 | 15.8 | 54.7% | 96.8% | 0.0% | 0.8% | -1.8 |
| R4 remaining / S >= 5%, every 15 min | 11.2 | 7.2 | 77.6% | 86.9% | 0.0% | 5.8% | -1.4 |
| R4 remaining / S >= 5%, every 120 min | 18.9 | 17.4 | 50.8% | 91.6% | 0.0% | 5.4% | -1.8 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 0.1 | 0.1 | 99.1% | 67.9% | 48.8% | 30.1% | +2.1 |
| R7b: cap 20x + distance 5% every 15 min | 9.8 | 5.0 | 88.5% | 81.6% | 30.0% | 5.5% | +3.3 |
| R5 first book: only the first decision minute | 8.4 | 10.8 | 66.6% | 20.9% | 82.8% | 73.2% | +65.6 |
| R6 chance cuts matched to R2 10x | 19.7 | 19.8 | 44.5% | 63.3% | 40.2% | 36.7% | -0.9 |
| R8 declared 10% stop with lock (old mandate) | 16.3 | 20.4 | 25.8% | 63.7% | 28.4% | 55.6% | +1.6 |
| R8 declared stop + CPPI monitor gamma = 1% | 15.3 | 19.1 | 27.3% | 63.2% | 23.3% | 55.7% | +1.0 |

R2 10x against chance cuts at its rate and tenths (10 seeds): destroyed +8.0% [+3.6%, +12.3%] of R0, liquidation events -36.7% [-37.9%, -35.7%] of R0, at orders cut 57.4% vs 58.9% and notional clipped 48.8% vs 40.2%.

## F. Bracket: posted collateral scales with the admitted size

| Arm | Collateral posted | Destroyed $M | % of R0 | Liq. avoided | Episodes losing >= 50% | Orders cut | Notional clipped | Posted $M |
|---|---|---|---|---|---|---|---|---|
| R2 leg cap S <= 5 x collateral | same (main) | 40.2 | 48.5% | 94.1% | 1.6% | 73.0% | 68.3% | 839.4 |
| R2 leg cap S <= 5 x collateral | scaled | 20.2 | 24.3% | 96.7% | 1.0% | 73.5% | 87.2% | 443.3 |
| R2 leg cap S <= 10 x collateral | same (main) | 59.1 | 71.3% | 81.2% | 4.0% | 57.4% | 48.8% | 863.6 |
| R2 leg cap S <= 10 x collateral | scaled | 40.5 | 48.9% | 90.4% | 2.8% | 58.2% | 69.8% | 642.3 |
| R2 leg cap S <= 20 x collateral | same (main) | 71.4 | 86.1% | 58.8% | 7.0% | 41.8% | 30.6% | 863.8 |
| R2 leg cap S <= 20 x collateral | scaled | 57.1 | 68.9% | 80.1% | 5.3% | 42.4% | 52.6% | 750.2 |
| R2 leg cap S <= 50 x collateral | same (main) | 81.5 | 98.3% | 23.2% | 11.3% | 17.2% | 8.9% | 864.1 |
| R2 leg cap S <= 50 x collateral | scaled | 74.9 | 90.3% | 50.5% | 10.1% | 17.4% | 21.4% | 838.5 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | same (main) | 56.3 | 67.9% | 99.1% | 4.8% | 57.4% | 48.8% | 861.7 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | scaled | 38.6 | 46.6% | 99.1% | 3.5% | 58.2% | 69.8% | 641.6 |
| R7b: cap 20x + distance 5% every 15 min | same (main) | 67.6 | 81.6% | 88.5% | 5.6% | 39.9% | 30.0% | 870.5 |
| R7b: cap 20x + distance 5% every 15 min | scaled | 55.3 | 66.7% | 93.1% | 4.7% | 41.7% | 52.3% | 756.8 |

## G. Sensitivity: venue check at the minute open instead of the minute's adverse extreme (first 20 shards)

| Arm | Price | Destroyed $M | % of its as traded | Liq. events / episode | Liq. avoided | Orders cut | Notional clipped | Exposure removed |
|---|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | extreme (primary) | 11.92 | 100.0% | 0.3589 | 0.0% | 0.0% | 0.0% | 0.0% |
| R0 as traded (simulated liquidations) | open | 12.18 | 100.0% | 0.3138 | 0.0% | 0.0% | 0.0% | 0.0% |
| R1 leg stop: close at 50% of its collateral | extreme (primary) | 11.64 | 97.7% | 0.1547 | 56.9% | 0.0% | 0.0% | 16.8% |
| R1 leg stop: close at 50% of its collateral | open | 11.69 | 96.0% | 0.0054 | 98.3% | 0.0% | 0.0% | 18.7% |
| R2 leg cap S <= 10 x collateral | extreme (primary) | 7.90 | 66.3% | 0.0741 | 79.4% | 54.1% | 57.9% | 7.7% |
| R2 leg cap S <= 10 x collateral | open | 7.50 | 61.6% | 0.0676 | 78.5% | 54.1% | 57.9% | 9.1% |
| R4 remaining / S >= 5%, every 15 min | extreme (primary) | 10.33 | 86.7% | 0.0804 | 77.6% | 0.0% | 0.0% | 5.2% |
| R4 remaining / S >= 5%, every 15 min | open | 10.08 | 82.8% | 0.0531 | 83.1% | 0.0% | 0.0% | 7.2% |
| R7a: cap 10x + no adds < 50% + leg stop 50% | extreme (primary) | 7.34 | 61.6% | 0.0035 | 99.0% | 54.2% | 57.9% | 20.6% |
| R7a: cap 10x + no adds < 50% + leg stop 50% | open | 7.34 | 60.3% | 0.0024 | 99.3% | 54.2% | 57.9% | 22.5% |
