## A. Validation of the engine (as traded)

| Check | Value |
|---|---|
| Record ledger, collateral destroyed (trader-capped) | $85.415M [$71.937M, $97.982M] of $872.5M [$728.6M, $1108.0M] posted |
| R0r: engine with recorded liquidations, no simulation | $85.384M [$71.896M, $97.830M]; 413 of 53701 episodes differ from the ledger by > $1 (max $28242, total $108626 unweighted) |
| R0: engine with simulated liquidations (venue rule, minute extreme) | **$82.966M [$69.765M, $95.599M]** = 97.1% [94.4%, 99.7%] of the ledger; upper bound (V2 remainder lost) $90.294M [$76.245M, $103.946M] |
| R0 liquidation events per episode | 0.4056 [0.3858, 0.4324] against 0.3494 recorded (1.161x) |
| R0 episodes with a liquidation | 20.2% [19.7%, 20.7%] against 18.6% recorded |
| Destroyed on legs the venue liquidated, share of destroyed | 41.8% (R0) |
| Net cash result of the traders (ledger out - in) | R0 $-3.14M; chain ledger $-4.55M |

Leg by leg against `legs.simulate` (venue rule, minute extreme), trader-capped shares of recorded liquidations:

| Simulation | Within 5 min | Within 60 min [95% CI] | > 60 min early | > 60 min late or never | False (share of other legs) | Precision | V1 / V2 within 60 |
|---|---|---|---|---|---|---|---|
| engine (this experiment) | 72.0% | 86.7% [86.1%, 87.3%] | 11.4% | 1.9% | 2.44% | 77.0% | 80.9% / 86.8% |
| legs.simulate venue_hl | 72.0% | 86.7% [86.2%, 87.3%] | 11.4% | 1.9% | 2.43% | 77.1% | 80.9% / 86.8% |

Firing minutes: both fire on 22,060 legs, the same minute on 22,060; `legs.simulate` only 6, engine only 181 (135,276 legs; the engine opened 1523 second lifetimes where a recorded add followed an early simulated liquidation).

Why R0 differs from the ledger, by leg (trader-capped $M; legs of the first lifetime; a second lifetime after an early simulated liquidation is in "other"):

| Legs | Count | Ledger destroyed | Engine destroyed | Difference | Note |
|---|---|---|---|---|---|
| reproduced (within 60 min) | 17,075 | $20.450M | $19.360M | $-1.091M | engine returns min(remaining at the open, 0.5% x S) at the liquidation; the record returned 0.46% of S at the median |
| simulated > 60 min early | 2,143 | $4.211M | $2.715M | $-1.496M | top-ups revealed at the skipped liquidation record are not posted (their USD is in the next column); top-ups revealed at the liquidation record $0.410M |
| simulated > 60 min late or never | 377 | $0.245M | $0.218M | $-0.027M | the leg survives longer and is valued when it closes or at the end |
| false liquidation | 2,855 | $12.617M | $10.838M | $-1.779M | legs closed by the trader near the liquidation price in the record, liquidated by the rule here |
| no liquidation either way | 112,826 | $47.892M | $47.858M | $-0.034M | identical flows |
| second lifetimes (re-opened after an early simulated liquidation) | 1,523 | - | $1.978M | $+1.978M | the trader's later add re-opens the position |

## B. Arms (development period, trader-capped; 95% trader bootstrap, 200 draws)

Harm. Collateral destroyed in USD and as a share of R0; venue liquidation events per episode and share of episodes with one; episodes losing at least half of the collateral they posted; mean share of own posted collateral destroyed; net cash result (out - in) as the cost.

| Arm | Destroyed $M [CI] | % of R0 [CI] | Liq. events / episode [CI] | Liq. avoided [CI] | Episodes with a liq. | Episodes losing >= 50% | Mean share destroyed [CI] | Net PnL $M [CI] |
|---|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | 83.0 [69.8, 95.6] | 100.0% [100.0%, 100.0%] | 0.4056 [0.3858, 0.4324] | 0.0% [0.0%, 0.0%] | 20.2% | 13.1% | 14.8% [14.5%, 15.1%] | -3.1 [-13.5, +15.2] |
| R0r as traded, recorded liquidations (the ledger) | 85.4 [71.9, 97.8] | 102.9% [100.4%, 105.9%] | 0.3489 [0.3311, 0.3733] | 14.0% [13.0%, 14.9%] | 18.6% | 13.0% | 14.9% [14.7%, 15.2%] | -4.4 [-15.5, +12.5] |
| R1 leg stop: close at 50% of its collateral | 78.3 [65.2, 90.6] | 94.4% [89.5%, 100.8%] | 0.1825 [0.1666, 0.2032] | 55.0% [52.3%, 57.3%] | 8.0% | 13.4% | 12.9% [12.7%, 13.1%] | -9.6 [-17.1, -1.2] |
| R1 leg stop: close at 25% of its collateral | 82.7 [69.0, 95.3] | 99.6% [95.7%, 104.0%] | 0.3046 [0.2862, 0.3316] | 24.9% [23.5%, 26.3%] | 13.6% | 13.2% | 14.4% [14.1%, 14.7%] | -4.4 [-14.2, +8.5] |
| R1 account stop and lock: lost 25% of committed K | 40.7 [35.0, 46.5] | 49.1% [44.5%, 55.1%] | 0.0627 [0.0580, 0.0669] | 84.6% [83.5%, 85.6%] | 4.0% | 1.3% | 11.3% [11.1%, 11.5%] | +1.6 [-3.8, +9.0] |
| R1 account stop and lock: lost 50% of committed K | 59.4 [50.9, 68.0] | 71.6% [67.2%, 77.4%] | 0.1709 [0.1593, 0.1820] | 57.9% [55.8%, 59.6%] | 9.9% | 15.7% | 14.3% [14.0%, 14.5%] | +1.7 [-6.8, +11.3] |
| R2 leg cap S <= 5 x collateral | 41.0 [33.9, 48.3] | 49.5% [45.4%, 53.7%] | 0.0237 [0.0204, 0.0264] | 94.2% [93.5%, 94.9%] | 1.7% | 1.7% | 4.4% [4.3%, 4.5%] | +5.3 [-1.7, +14.2] |
| R2 leg cap S <= 10 x collateral | 58.9 [48.6, 69.3] | 71.0% [67.2%, 74.6%] | 0.0745 [0.0676, 0.0799] | 81.6% [80.6%, 82.8%] | 4.8% | 4.0% | 7.4% [7.3%, 7.6%] | +4.8 [-5.7, +22.0] |
| R2 leg cap S <= 20 x collateral | 71.7 [59.8, 83.7] | 86.4% [83.5%, 88.9%] | 0.1646 [0.1538, 0.1764] | 59.4% [58.1%, 60.8%] | 9.7% | 7.0% | 10.5% [10.3%, 10.8%] | +1.8 [-8.8, +19.7] |
| R2 leg cap S <= 50 x collateral | 81.6 [68.5, 94.3] | 98.3% [97.8%, 99.0%] | 0.3100 [0.2938, 0.3296] | 23.6% [22.5%, 24.7%] | 16.8% | 11.3% | 13.9% [13.7%, 14.2%] | -2.2 [-12.8, +16.0] |
| R2 account cap, total S <= 5 x collateral | 41.5 [34.1, 48.8] | 50.0% [45.9%, 54.4%] | 0.0299 [0.0263, 0.0333] | 92.6% [91.9%, 93.5%] | 1.9% | 1.7% | 4.4% [4.3%, 4.5%] | +5.2 [-1.8, +14.3] |
| R2 account cap 10x | 59.3 [48.7, 69.9] | 71.4% [67.1%, 75.2%] | 0.0840 [0.0765, 0.0911] | 79.3% [78.2%, 80.6%] | 5.3% | 4.1% | 7.5% [7.3%, 7.6%] | +4.8 [-5.9, +21.9] |
| R2 account cap 20x | 71.7 [59.9, 83.8] | 86.5% [83.6%, 89.2%] | 0.1717 [0.1614, 0.1833] | 57.7% [56.4%, 59.0%] | 9.9% | 7.1% | 10.6% [10.4%, 10.8%] | +2.0 [-8.7, +19.9] |
| R2 account cap 50x | 81.6 [68.6, 94.4] | 98.4% [97.9%, 99.0%] | 0.3127 [0.2963, 0.3325] | 22.9% [21.8%, 24.0%] | 16.9% | 11.3% | 13.9% [13.7%, 14.2%] | -2.3 [-12.9, +15.7] |
| R3 no adds when remaining / collateral < 75% | 78.5 [66.1, 90.8] | 94.6% [90.5%, 97.9%] | 0.4329 [0.4098, 0.4606] | -6.7% [-7.5%, -6.0%] | 20.8% | 13.1% | 14.9% [14.6%, 15.2%] | -1.2 [-11.5, +15.7] |
| R3 no adds when remaining / collateral < 50% | 81.3 [68.8, 94.3] | 98.0% [94.6%, 100.3%] | 0.4187 [0.3972, 0.4461] | -3.2% [-3.6%, -2.9%] | 20.6% | 13.2% | 14.9% [14.6%, 15.2%] | -2.1 [-12.7, +15.3] |
| R3 no adds when unrealised loss > 25% of collateral | 79.1 [67.0, 91.6] | 95.4% [91.3%, 98.4%] | 0.4307 [0.4075, 0.4586] | -6.2% [-6.9%, -5.5%] | 20.8% | 13.2% | 14.9% [14.6%, 15.2%] | -1.6 [-11.8, +15.3] |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 80.6 [67.3, 93.1] | 97.2% [96.0%, 98.4%] | 0.1806 [0.1710, 0.1936] | 55.5% [54.5%, 56.7%] | 10.3% | 10.4% | 13.4% [13.2%, 13.7%] | -5.1 [-15.0, +9.9] |
| R4 remaining / S >= 2%, every 120 min | 81.6 [68.2, 94.4] | 98.4% [97.7%, 99.1%] | 0.3130 [0.2969, 0.3340] | 22.8% [22.1%, 23.7%] | 16.2% | 11.9% | 14.2% [13.9%, 14.4%] | -3.5 [-13.9, +14.3] |
| R4 remaining / S >= 5%, every 15 min | 72.6 [60.8, 84.5] | 87.6% [85.4%, 89.4%] | 0.0882 [0.0825, 0.0944] | 78.3% [77.4%, 79.1%] | 5.6% | 6.5% | 10.7% [10.5%, 10.9%] | -4.9 [-15.1, +10.1] |
| R4 remaining / S >= 5%, every 120 min | 76.2 [63.8, 88.4] | 91.8% [89.6%, 93.6%] | 0.1965 [0.1850, 0.2129] | 51.5% [50.3%, 52.7%] | 10.6% | 8.7% | 12.0% [11.7%, 12.2%] | -5.0 [-15.8, +10.6] |
| R5 first book: only the first decision minute | 18.5 [16.2, 21.5] | 22.3% [19.6%, 26.2%] | 0.1372 [0.1333, 0.1408] | 66.2% [64.4%, 67.9%] | 13.7% | 14.8% | 14.1% [13.9%, 14.4%] | +7.5 [+2.8, +12.9] |
| R6 chance cuts matched to R2 10x | 52.8 [44.7, 60.8] | 63.7% [62.2%, 65.0%] | 0.2194 [0.2053, 0.2360] | 45.9% [45.0%, 46.8%] | 20.1% | 5.2% | 9.4% [9.2%, 9.6%] | -4.5 [-10.5, +6.3] |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 56.4 [46.6, 65.6] | 68.0% [63.5%, 73.4%] | 0.0038 [0.0030, 0.0047] | 99.1% [98.8%, 99.3%] | 0.3% | 4.8% | 6.9% [6.8%, 7.1%] | -0.9 [-7.6, +7.3] |
| R7b: cap 20x + distance 5% every 15 min | 68.2 [57.1, 79.1] | 82.2% [79.6%, 84.9%] | 0.0437 [0.0399, 0.0484] | 89.2% [88.3%, 89.9%] | 3.0% | 5.6% | 9.3% [9.2%, 9.5%] | -0.2 [-10.0, +14.7] |
| R8 declared 10% stop with lock (old mandate) | 52.8 [45.5, 61.5] | 63.7% [58.5%, 68.7%] | 0.3012 [0.2852, 0.3238] | 25.7% [23.9%, 27.5%] | 16.2% | 11.5% | 13.8% [13.5%, 14.1%] | -1.5 [-7.4, +5.9] |
| R8 declared stop + CPPI monitor gamma = 1% | 52.4 [44.5, 60.9] | 63.2% [59.2%, 68.6%] | 0.2945 [0.2785, 0.3172] | 27.4% [25.5%, 29.2%] | 15.7% | 10.8% | 13.2% [12.9%, 13.5%] | -2.1 [-7.7, +4.3] |

Interference, in separate parts (never summed): share of increase orders cut (refused or clipped); share of as-traded increase notional clipped or refused; episodes stopped by an account-level stop (lock); episodes in which the policy closed at least one leg (leg stop, trim to zero, or account stop); episodes with at least one trim; exposure (notional x minutes) removed.

| Arm | Orders cut [CI] | Notional clipped [CI] | Episodes stopped (lock) | Episodes with a policy close | Episodes trimmed | Exposure removed [CI] | Declared line reached | Declared p99 drawdown |
|---|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 0.0% | 0.0% [0.0%, 0.0%] | 14.3% | 95.4% |
| R0r as traded, recorded liquidations (the ledger) | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 0.0% | -5.1% [-7.3%, -3.2%] | 15.1% | 102.2% |
| R1 leg stop: close at 50% of its collateral | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 22.3% | 0.0% | 24.1% [17.1%, 31.4%] | 12.9% | 85.6% |
| R1 leg stop: close at 25% of its collateral | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 10.4% | 0.0% | 8.7% [4.8%, 13.9%] | 14.0% | 91.8% |
| R1 account stop and lock: lost 25% of committed K | 41.0% [39.0%, 43.1%] | 48.4% [41.1%, 53.9%] | 32.0% | 32.0% | 0.0% | 62.0% [55.2%, 69.1%] | 8.7% | 54.1% |
| R1 account stop and lock: lost 50% of committed K | 24.5% [22.7%, 26.6%] | 27.5% [20.6%, 33.8%] | 17.7% | 17.7% | 0.0% | 34.7% [26.4%, 42.6%] | 12.0% | 74.8% |
| R2 leg cap S <= 5 x collateral | 72.9% [71.7%, 74.2%] | 68.2% [64.0%, 71.3%] | 0.0% | 0.0% | 0.0% | 30.9% [26.3%, 35.6%] | 9.7% | 69.0% |
| R2 leg cap S <= 10 x collateral | 57.2% [55.9%, 58.6%] | 48.6% [43.9%, 52.6%] | 0.0% | 0.0% | 0.0% | 8.5% [6.6%, 11.5%] | 12.3% | 81.0% |
| R2 leg cap S <= 20 x collateral | 41.6% [39.9%, 43.3%] | 30.4% [26.1%, 34.2%] | 0.0% | 0.0% | 0.0% | 0.9% [-0.2%, 2.0%] | 13.6% | 90.6% |
| R2 leg cap S <= 50 x collateral | 17.0% [15.8%, 18.2%] | 8.9% [7.1%, 10.6%] | 0.0% | 0.0% | 0.0% | -0.8% [-1.6%, -0.2%] | 14.3% | 95.2% |
| R2 account cap, total S <= 5 x collateral | 72.4% [71.2%, 73.8%] | 67.8% [63.4%, 71.0%] | 0.0% | 0.0% | 0.0% | 30.4% [26.2%, 34.9%] | 9.7% | 69.7% |
| R2 account cap 10x | 56.3% [54.8%, 57.7%] | 48.0% [43.3%, 52.0%] | 0.0% | 0.0% | 0.0% | 8.6% [6.6%, 11.1%] | 12.3% | 81.2% |
| R2 account cap 20x | 39.8% [38.1%, 41.2%] | 29.5% [25.6%, 33.1%] | 0.0% | 0.0% | 0.0% | 1.0% [-0.0%, 2.1%] | 13.7% | 90.7% |
| R2 account cap 50x | 15.8% [14.7%, 17.0%] | 8.1% [6.6%, 9.5%] | 0.0% | 0.0% | 0.0% | -0.5% [-0.8%, -0.1%] | 14.3% | 95.2% |
| R3 no adds when remaining / collateral < 75% | 5.5% [5.2%, 5.9%] | 3.0% [2.5%, 3.7%] | 0.0% | 0.0% | 0.0% | 8.5% [5.7%, 12.2%] | 13.9% | 88.2% |
| R3 no adds when remaining / collateral < 50% | 1.5% [1.4%, 1.7%] | 0.6% [0.5%, 0.8%] | 0.0% | 0.0% | 0.0% | 3.8% [1.9%, 7.3%] | 14.2% | 91.2% |
| R3 no adds when unrealised loss > 25% of collateral | 4.9% [4.5%, 5.2%] | 2.6% [2.1%, 3.2%] | 0.0% | 0.0% | 0.0% | 8.1% [5.4%, 11.8%] | 14.0% | 88.2% |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 24.1% | 0.5% [-1.8%, 2.8%] | 14.3% | 96.2% |
| R4 remaining / S >= 2%, every 120 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 15.8% | 0.1% [-0.7%, 0.9%] | 14.3% | 95.4% |
| R4 remaining / S >= 5%, every 15 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 34.5% | 5.2% [3.5%, 7.4%] | 13.3% | 90.5% |
| R4 remaining / S >= 5%, every 120 min | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | 27.3% | 4.9% [3.3%, 6.7%] | 13.6% | 90.5% |
| R5 first book: only the first decision minute | 72.1% [70.9%, 73.3%] | 82.8% [80.2%, 85.1%] | 0.0% | 0.0% | 0.0% | 73.4% [68.8%, 77.5%] | 7.5% | 29.6% |
| R6 chance cuts matched to R2 10x | 58.9% [58.8%, 59.0%] | 40.2% [39.9%, 40.5%] | 0.0% | 0.0% | 0.0% | 36.3% [34.8%, 37.8%] | 14.4% | 71.0% |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 57.2% [55.8%, 58.6%] | 48.6% [43.9%, 52.6%] | 0.0% | 11.6% | 0.0% | 29.5% [23.9%, 35.9%] | 11.2% | 73.9% |
| R7b: cap 20x + distance 5% every 15 min | 39.7% [38.1%, 41.1%] | 29.7% [25.5%, 33.4%] | 0.0% | 0.0% | 30.7% | 5.0% [3.1%, 7.2%] | 13.1% | 87.5% |
| R8 declared 10% stop with lock (old mandate) | 22.7% [20.9%, 24.3%] | 28.4% [23.2%, 32.3%] | 14.2% | 14.2% | 0.0% | 55.6% [49.7%, 60.2%] | 14.3% | 12.1% |
| R8 declared stop + CPPI monitor gamma = 1% | 18.9% [17.2%, 20.6%] | 23.3% [18.4%, 27.0%] | 8.2% | 8.6% | 17.4% | 55.7% [50.3%, 60.9%] | 8.3% | 12.1% |

## C. Frontier, sorted by notional clipped

| Arm | Notional clipped | Orders cut | Exposure removed | Destroyed, % of R0 | Liq. avoided | Episodes losing >= 50% | Net PnL vs R0 ($M) | Destroyed points saved per point of notional clipped | per point of exposure removed |
|---|---|---|---|---|---|---|---|---|---|
| R1 leg stop: close at 50% of its collateral | 0.0% | 0.0% | 24.1% | 94.4% | 55.0% | 13.4% | -6.5 | - | 0.23 |
| R1 leg stop: close at 25% of its collateral | 0.0% | 0.0% | 8.7% | 99.6% | 24.9% | 13.2% | -1.2 | - | 0.04 |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 0.0% | 0.0% | 0.5% | 97.2% | 55.5% | 10.4% | -2.0 | - | 6.00 |
| R4 remaining / S >= 2%, every 120 min | 0.0% | 0.0% | 0.1% | 98.4% | 22.8% | 11.9% | -0.3 | - | 27.03 |
| R4 remaining / S >= 5%, every 15 min | 0.0% | 0.0% | 5.2% | 87.6% | 78.3% | 6.5% | -1.8 | - | 2.37 |
| R4 remaining / S >= 5%, every 120 min | 0.0% | 0.0% | 4.9% | 91.8% | 51.5% | 8.7% | -1.9 | - | 1.68 |
| R3 no adds when remaining / collateral < 50% | 0.6% | 1.5% | 3.8% | 98.0% | -3.2% | 13.2% | +1.0 | 3.07 | 0.51 |
| R3 no adds when unrealised loss > 25% of collateral | 2.6% | 4.9% | 8.1% | 95.4% | -6.2% | 13.2% | +1.6 | 1.76 | 0.57 |
| R3 no adds when remaining / collateral < 75% | 3.0% | 5.5% | 8.5% | 94.6% | -6.7% | 13.1% | +1.9 | 1.77 | 0.63 |
| R2 account cap 50x | 8.1% | 15.8% | -0.5% | 98.4% | 22.9% | 11.3% | +0.8 | 0.20 | - |
| R2 leg cap S <= 50 x collateral | 8.9% | 17.0% | -0.8% | 98.3% | 23.6% | 11.3% | +1.0 | 0.19 | - |
| R8 declared stop + CPPI monitor gamma = 1% | 23.3% | 18.9% | 55.7% | 63.2% | 27.4% | 10.8% | +1.0 | 1.58 | 0.66 |
| R1 account stop and lock: lost 50% of committed K | 27.5% | 24.5% | 34.7% | 71.6% | 57.9% | 15.7% | +4.9 | 1.03 | 0.82 |
| R8 declared 10% stop with lock (old mandate) | 28.4% | 22.7% | 55.6% | 63.7% | 25.7% | 11.5% | +1.7 | 1.28 | 0.65 |
| R2 account cap 20x | 29.5% | 39.8% | 1.0% | 86.5% | 57.7% | 7.1% | +5.2 | 0.46 | 12.94 |
| R7b: cap 20x + distance 5% every 15 min | 29.7% | 39.7% | 5.0% | 82.2% | 89.2% | 5.6% | +3.0 | 0.60 | 3.56 |
| R2 leg cap S <= 20 x collateral | 30.4% | 41.6% | 0.9% | 86.4% | 59.4% | 7.0% | +4.9 | 0.45 | 15.01 |
| R6 chance cuts matched to R2 10x | 40.2% | 58.9% | 36.3% | 63.7% | 45.9% | 5.2% | -1.4 | 0.90 | 1.00 |
| R2 account cap 10x | 48.0% | 56.3% | 8.6% | 71.4% | 79.3% | 4.1% | +8.0 | 0.59 | 3.31 |
| R1 account stop and lock: lost 25% of committed K | 48.4% | 41.0% | 62.0% | 49.1% | 84.6% | 1.3% | +4.7 | 1.05 | 0.82 |
| R2 leg cap S <= 10 x collateral | 48.6% | 57.2% | 8.5% | 71.0% | 81.6% | 4.0% | +8.0 | 0.60 | 3.39 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 48.6% | 57.2% | 29.5% | 68.0% | 99.1% | 4.8% | +2.2 | 0.66 | 1.08 |
| R2 account cap, total S <= 5 x collateral | 67.8% | 72.4% | 30.4% | 50.0% | 92.6% | 1.7% | +8.3 | 0.74 | 1.64 |
| R2 leg cap S <= 5 x collateral | 68.2% | 72.9% | 30.9% | 49.5% | 94.2% | 1.7% | +8.4 | 0.74 | 1.64 |
| R5 first book: only the first decision minute | 82.8% | 72.1% | 73.4% | 22.3% | 66.2% | 14.8% | +10.7 | 0.94 | 1.06 |

## D. Paired differences against R0 (points; same trader draws)

| Arm | Destroyed, % of R0 [CI] | Liq. events, % of R0 [CI] | Episodes with a liq. [CI] | Episodes losing >= 50% [CI] | Mean share destroyed [CI] | Net PnL $M [CI] |
|---|---|---|---|---|---|---|
| R0r as traded, recorded liquidations (the ledger) | +2.9% [+0.4%, +5.9%] | -14.0% [-14.9%, -13.0%] | -1.6% [-1.8%, -1.5%] | -0.1% [-0.2%, -0.0%] | +0.1% [+0.1%, +0.2%] | -1.3 [-4.0, +1.0] |
| R1 leg stop: close at 50% of its collateral | -5.6% [-10.5%, +0.8%] | -55.0% [-57.3%, -52.3%] | -12.2% [-12.5%, -11.8%] | +0.3% [+0.1%, +0.4%] | -1.8% [-2.0%, -1.7%] | -6.5 [-23.6, +2.8] |
| R1 leg stop: close at 25% of its collateral | -0.4% [-4.3%, +4.0%] | -24.9% [-26.3%, -23.5%] | -6.6% [-6.8%, -6.4%] | +0.0% [-0.1%, +0.1%] | -0.4% [-0.4%, -0.3%] | -1.2 [-6.4, +2.9] |
| R1 account stop and lock: lost 25% of committed K | -50.9% [-55.5%, -44.9%] | -84.6% [-85.6%, -83.5%] | -16.2% [-16.7%, -15.9%] | -11.8% [-12.2%, -11.5%] | -3.5% [-3.6%, -3.3%] | +4.7 [-11.5, +13.9] |
| R1 account stop and lock: lost 50% of committed K | -28.4% [-32.8%, -22.6%] | -57.9% [-59.6%, -55.8%] | -10.3% [-10.6%, -10.0%] | +2.6% [+2.4%, +2.8%] | -0.5% [-0.6%, -0.4%] | +4.9 [-7.8, +12.3] |
| R2 leg cap S <= 5 x collateral | -50.5% [-54.6%, -46.3%] | -94.2% [-94.9%, -93.5%] | -18.5% [-19.1%, -18.1%] | -11.5% [-11.8%, -11.1%] | -10.4% [-10.6%, -10.2%] | +8.4 [-0.2, +14.2] |
| R2 leg cap S <= 10 x collateral | -29.0% [-32.8%, -25.4%] | -81.6% [-82.8%, -80.6%] | -15.4% [-15.8%, -14.9%] | -9.1% [-9.4%, -8.8%] | -7.4% [-7.6%, -7.2%] | +8.0 [+5.0, +10.5] |
| R2 leg cap S <= 20 x collateral | -13.6% [-16.5%, -11.1%] | -59.4% [-60.8%, -58.1%] | -10.5% [-10.9%, -10.2%] | -6.1% [-6.4%, -5.8%] | -4.2% [-4.4%, -4.1%] | +4.9 [+3.0, +6.9] |
| R2 leg cap S <= 50 x collateral | -1.7% [-2.2%, -1.0%] | -23.6% [-24.7%, -22.5%] | -3.4% [-3.6%, -3.2%] | -1.8% [-1.9%, -1.7%] | -0.8% [-0.9%, -0.8%] | +1.0 [+0.2, +1.7] |
| R2 account cap, total S <= 5 x collateral | -50.0% [-54.1%, -45.6%] | -92.6% [-93.5%, -91.9%] | -18.3% [-18.8%, -17.8%] | -11.5% [-11.8%, -11.1%] | -10.4% [-10.6%, -10.1%] | +8.3 [-0.2, +13.8] |
| R2 account cap 10x | -28.6% [-32.9%, -24.8%] | -79.3% [-80.6%, -78.2%] | -14.9% [-15.4%, -14.5%] | -9.1% [-9.3%, -8.7%] | -7.3% [-7.5%, -7.1%] | +8.0 [+4.9, +10.4] |
| R2 account cap 20x | -13.5% [-16.4%, -10.8%] | -57.7% [-59.0%, -56.4%] | -10.2% [-10.6%, -9.9%] | -6.1% [-6.4%, -5.8%] | -4.2% [-4.3%, -4.1%] | +5.2 [+3.2, +7.2] |
| R2 account cap 50x | -1.6% [-2.1%, -1.0%] | -22.9% [-24.0%, -21.8%] | -3.3% [-3.5%, -3.1%] | -1.8% [-1.9%, -1.7%] | -0.8% [-0.9%, -0.8%] | +0.8 [+0.2, +1.5] |
| R3 no adds when remaining / collateral < 75% | -5.4% [-9.5%, -2.1%] | +6.7% [+6.0%, +7.5%] | +0.6% [+0.6%, +0.7%] | +0.0% [-0.0%, +0.1%] | +0.1% [+0.1%, +0.2%] | +1.9 [-0.7, +5.5] |
| R3 no adds when remaining / collateral < 50% | -2.0% [-5.4%, +0.3%] | +3.2% [+2.9%, +3.6%] | +0.4% [+0.4%, +0.5%] | +0.0% [-0.0%, +0.1%] | +0.1% [+0.1%, +0.1%] | +1.0 [-0.9, +4.1] |
| R3 no adds when unrealised loss > 25% of collateral | -4.6% [-8.7%, -1.6%] | +6.2% [+5.5%, +6.9%] | +0.6% [+0.5%, +0.7%] | +0.0% [-0.0%, +0.1%] | +0.1% [+0.1%, +0.2%] | +1.6 [-1.1, +5.1] |
| R4 distance monitor: remaining / S >= 2%, every 15 min | -2.8% [-4.0%, -1.6%] | -55.5% [-56.7%, -54.5%] | -9.9% [-10.3%, -9.6%] | -2.7% [-2.9%, -2.6%] | -1.3% [-1.4%, -1.3%] | -2.0 [-4.7, -0.2] |
| R4 remaining / S >= 2%, every 120 min | -1.6% [-2.3%, -0.9%] | -22.8% [-23.7%, -22.1%] | -4.0% [-4.1%, -3.8%] | -1.2% [-1.3%, -1.1%] | -0.6% [-0.6%, -0.6%] | -0.3 [-1.4, +0.4] |
| R4 remaining / S >= 5%, every 15 min | -12.4% [-14.6%, -10.6%] | -78.3% [-79.1%, -77.4%] | -14.6% [-15.0%, -14.2%] | -6.7% [-6.9%, -6.4%] | -4.1% [-4.2%, -3.9%] | -1.8 [-4.7, +0.8] |
| R4 remaining / S >= 5%, every 120 min | -8.2% [-10.4%, -6.4%] | -51.5% [-52.7%, -50.3%] | -9.6% [-9.9%, -9.3%] | -4.4% [-4.7%, -4.2%] | -2.8% [-2.9%, -2.7%] | -1.9 [-4.7, +0.6] |
| R5 first book: only the first decision minute | -77.7% [-80.4%, -73.8%] | -66.2% [-67.9%, -64.4%] | -6.5% [-6.8%, -6.2%] | +1.7% [+1.5%, +1.9%] | -0.7% [-0.8%, -0.5%] | +10.7 [-6.2, +20.1] |
| R6 chance cuts matched to R2 10x | -36.3% [-37.8%, -35.0%] | -45.9% [-46.8%, -45.0%] | -0.1% [-0.1%, -0.0%] | -7.9% [-8.2%, -7.6%] | -5.4% [-5.5%, -5.3%] | -1.4 [-10.2, +3.7] |
| R7a: cap 10x + no adds < 50% + leg stop 50% | -32.0% [-36.5%, -26.6%] | -99.1% [-99.3%, -98.8%] | -19.9% [-20.4%, -19.4%] | -8.4% [-8.7%, -8.0%] | -7.9% [-8.1%, -7.7%] | +2.2 [-15.2, +11.3] |
| R7b: cap 20x + distance 5% every 15 min | -17.8% [-20.4%, -15.1%] | -89.2% [-89.9%, -88.3%] | -17.2% [-17.7%, -16.8%] | -7.5% [-7.8%, -7.2%] | -5.4% [-5.6%, -5.3%] | +3.0 [-0.3, +5.4] |
| R8 declared 10% stop with lock (old mandate) | -36.3% [-41.5%, -31.3%] | -25.7% [-27.5%, -23.9%] | -4.0% [-4.2%, -3.8%] | -1.7% [-1.8%, -1.5%] | -1.0% [-1.1%, -0.9%] | +1.7 [-13.3, +11.4] |
| R8 declared stop + CPPI monitor gamma = 1% | -36.8% [-40.8%, -31.4%] | -27.4% [-29.2%, -25.5%] | -4.5% [-4.7%, -4.3%] | -2.3% [-2.4%, -2.2%] | -1.6% [-1.7%, -1.5%] | +1.0 [-14.1, +10.9] |

## E. Entry sizing (R2) against later action (R1, R3, R4)

Destroyed on legs the venue liquidated, and what each family removes of it; interference as notional clipped (gates) or exposure removed (monitors and stops).

| Arm | Destroyed on liquidated legs $M | Liquidated collateral $M | Liq. avoided | Destroyed, % of R0 | Notional clipped | Exposure removed | Net PnL vs R0 $M |
|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | 34.7 | 40.3 | 0.0% | 100.0% | 0.0% | 0.0% | +0.0 |
| R2 leg cap S <= 20 x collateral | 24.5 | 25.6 | 59.4% | 86.4% | 30.4% | 0.9% | +4.9 |
| R2 leg cap S <= 10 x collateral | 15.5 | 15.8 | 81.6% | 71.0% | 48.6% | 8.5% | +8.0 |
| R2 leg cap S <= 5 x collateral | 6.6 | 7.2 | 94.2% | 49.5% | 68.2% | 30.9% | +8.4 |
| R2 account cap 10x | 17.1 | 16.0 | 79.3% | 71.4% | 48.0% | 8.6% | +8.0 |
| R3 no adds when remaining / collateral < 75% | 34.2 | 40.4 | -6.7% | 94.6% | 3.0% | 8.5% | +1.9 |
| R3 no adds when remaining / collateral < 50% | 36.1 | 41.9 | -3.2% | 98.0% | 0.6% | 3.8% | +1.0 |
| R1 leg stop: close at 50% of its collateral | 4.9 | 8.2 | 55.0% | 94.4% | 0.0% | 24.1% | -6.5 |
| R1 leg stop: close at 25% of its collateral | 14.4 | 18.9 | 24.9% | 99.6% | 0.0% | 8.7% | -1.2 |
| R4 distance monitor: remaining / S >= 2%, every 15 min | 18.9 | 15.4 | 55.5% | 97.2% | 0.0% | 0.5% | -2.0 |
| R4 remaining / S >= 5%, every 15 min | 8.1 | 6.7 | 78.3% | 87.6% | 0.0% | 5.2% | -1.8 |
| R4 remaining / S >= 5%, every 120 min | 15.1 | 15.9 | 51.5% | 91.8% | 0.0% | 4.9% | -1.9 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | 0.1 | 0.1 | 99.1% | 68.0% | 48.6% | 29.5% | +2.2 |
| R7b: cap 20x + distance 5% every 15 min | 6.7 | 4.6 | 89.2% | 82.2% | 29.7% | 5.0% | +3.0 |
| R5 first book: only the first decision minute | 8.3 | 9.6 | 66.2% | 22.3% | 82.8% | 73.4% | +10.7 |
| R6 chance cuts matched to R2 10x | 16.4 | 18.7 | 45.9% | 63.7% | 40.2% | 36.3% | -1.4 |
| R8 declared 10% stop with lock (old mandate) | 16.3 | 20.3 | 25.7% | 63.7% | 28.4% | 55.6% | +1.7 |
| R8 declared stop + CPPI monitor gamma = 1% | 15.2 | 19.1 | 27.4% | 63.2% | 23.3% | 55.7% | +1.0 |

R2 10x against chance cuts at its rate and tenths (10 seeds): destroyed +7.3% [+3.4%, +11.2%] of R0, liquidation events -35.7% [-36.9%, -34.5%] of R0, at orders cut 57.2% vs 58.9% and notional clipped 48.6% vs 40.2%.

## F. Bracket: posted collateral scales with the admitted size

| Arm | Collateral posted | Destroyed $M | % of R0 | Liq. avoided | Episodes losing >= 50% | Orders cut | Notional clipped | Posted $M |
|---|---|---|---|---|---|---|---|---|
| R2 leg cap S <= 5 x collateral | same (main) | 41.0 | 49.5% | 94.2% | 1.7% | 72.9% | 68.2% | 839.9 |
| R2 leg cap S <= 5 x collateral | scaled | 20.5 | 24.8% | 96.2% | 1.0% | 73.5% | 87.2% | 443.7 |
| R2 leg cap S <= 10 x collateral | same (main) | 58.9 | 71.0% | 81.6% | 4.0% | 57.2% | 48.6% | 864.0 |
| R2 leg cap S <= 10 x collateral | scaled | 40.8 | 49.2% | 90.0% | 2.8% | 58.1% | 69.7% | 642.7 |
| R2 leg cap S <= 20 x collateral | same (main) | 71.7 | 86.4% | 59.4% | 7.0% | 41.6% | 30.4% | 864.0 |
| R2 leg cap S <= 20 x collateral | scaled | 57.1 | 68.9% | 79.8% | 5.3% | 42.3% | 52.6% | 750.3 |
| R2 leg cap S <= 50 x collateral | same (main) | 81.6 | 98.3% | 23.6% | 11.3% | 17.0% | 8.9% | 864.2 |
| R2 leg cap S <= 50 x collateral | scaled | 74.9 | 90.3% | 50.3% | 10.1% | 17.3% | 21.3% | 838.6 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | same (main) | 56.4 | 68.0% | 99.1% | 4.8% | 57.2% | 48.6% | 861.5 |
| R7a: cap 10x + no adds < 50% + leg stop 50% | scaled | 38.9 | 46.8% | 98.9% | 3.5% | 58.1% | 69.7% | 641.9 |
| R7b: cap 20x + distance 5% every 15 min | same (main) | 68.2 | 82.2% | 89.2% | 5.6% | 39.7% | 29.7% | 870.8 |
| R7b: cap 20x + distance 5% every 15 min | scaled | 55.6 | 67.0% | 93.2% | 4.7% | 41.6% | 52.2% | 757.1 |

## G. Sensitivity: venue check at the minute open instead of the minute's adverse extreme (first 20 shards)

| Arm | Price | Destroyed $M | % of its as traded | Liq. events / episode | Liq. avoided | Orders cut | Notional clipped | Exposure removed |
|---|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | extreme (primary) | 11.93 | 100.0% | 0.3584 | 0.0% | 0.0% | 0.0% | 0.0% |
| R0 as traded (simulated liquidations) | open | 12.18 | 100.0% | 0.3136 | 0.0% | 0.0% | 0.0% | 0.0% |
| R1 leg stop: close at 50% of its collateral | extreme (primary) | 11.65 | 97.7% | 0.1541 | 57.0% | 0.0% | 0.0% | 16.8% |
| R1 leg stop: close at 50% of its collateral | open | 11.70 | 96.1% | 0.0050 | 98.4% | 0.0% | 0.0% | 18.7% |
| R2 leg cap S <= 10 x collateral | extreme (primary) | 7.93 | 66.5% | 0.0715 | 80.0% | 53.9% | 57.6% | 5.9% |
| R2 leg cap S <= 10 x collateral | open | 7.53 | 61.9% | 0.0648 | 79.3% | 53.9% | 57.6% | 7.3% |
| R4 remaining / S >= 5%, every 15 min | extreme (primary) | 10.35 | 86.8% | 0.0788 | 78.0% | 0.0% | 0.0% | 4.0% |
| R4 remaining / S >= 5%, every 15 min | open | 10.10 | 83.0% | 0.0513 | 83.6% | 0.0% | 0.0% | 5.9% |
| R7a: cap 10x + no adds < 50% + leg stop 50% | extreme (primary) | 7.38 | 61.9% | 0.0028 | 99.2% | 53.9% | 57.6% | 19.7% |
| R7a: cap 10x + no adds < 50% + leg stop 50% | open | 7.38 | 60.6% | 0.0016 | 99.5% | 53.9% | 57.6% | 21.7% |
