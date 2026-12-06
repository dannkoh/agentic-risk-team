# The learned liquidation gate in the simulated-liquidation engine, against rules at matched interference

Test quarter of the development period only: the 19,421 episodes (9,176 traders, 92 calendar days) that start and end
between 2024-10-01 and 2025-01-01. The hazard models were fitted on episodes starting 2024-07-01 .. 2024-09-30. No 2025+
price, funding or trade data was read. Every arm, R0 included, is replayed on exactly these episodes in the verifier's
fixed engine (`liquidation_engine/sim_engine_fixed.py`, `LIQ_FIXES='AB'`). All code and outputs are in this folder;
nothing outside it was changed.

## 1. Question

The group's mandate is now: the risk event is GMX liquidating a leg, the harm is the trader's posted collateral destroyed,
and the risk team should prevent it at the least interference. The liquidation-hazard experiment showed that a learned
model (HistGradientBoosting on the leg's arithmetic, the order/account state and the trader's history, "A+S+T") ranks
24 h liquidations slightly better than arithmetic, and its verifier showed that a 14-coefficient logistic on the
arithmetic block alone (set A) matches it in Brier score. Both were static rankings. This experiment puts the scores
inside the replay as a pre-trade gate, re-simulates every liquidation, and asks:

1. Does the learned gate (G1) avoid more liquidations and destroy less collateral than the leverage cap (S <= N x
   collateral) **at the same intervention cost** (orders cut; separately, notional clipped)?
2. Does it beat the arithmetic-only logistic (G2) and the fit-free first-passage formula (G3) at the same cost?
3. With the distance monitor on top (the team), does the learned gate still add anything?
4. How much of a perfect-foresight oracle's gain does each gate capture at the same cut rate, and how far are they above
   random cuts?

## 2. Definitions and every assumption

**Episodes, weights, intervals.** The group's episodes (`cf/episodes/episodes-*.pkl`) whose start is at or after
2024-10-01 00:00 UTC (all end by 2025-01-01): 19,421 episodes of 9,176 traders, which are exactly the hazard experiment's
test-quarter traders. Weight per episode w = min(1, 10 / the trader's test-quarter episodes); legs and orders carry their
episode's weight. Two bootstraps, both 200 draws and paired across arms (the same draws for every arm): (i) resampling whole
traders (seed 0), (ii) resampling calendar days of episode start (92 days, seed 1). Point estimates use the full sample.
Every interval in the matched comparisons is given for both; where a conclusion is stated, it holds under the wider one.

**Engine.** `sim_engine_fixed.replay_episode` with its defaults (venue rule on the minute's adverse extreme, V2 liquidation
remainder returned, posted collateral of a clipped order kept in full, no account-level close-out), as in the verifier's
`verify/run_arms_fixed.py`, whose per-shard loop this runner reuses (`prepare_records` once per episode, every arm on the
same records). Fix A (a refused increase on a held leg posts nothing and makes the leg engine-carried) matters here because
every gate refuses some orders outright. The engine's harm and interference fields are used unchanged.

**The three scores, computed inside the replay.** At every risk-increasing order (an increase record the engine sizes),
for each candidate tenth f in {1.0, 0.9, ..., 0.1} the leg's state after admitting f of the order at the open of the
decision minute is built exactly as the engine would build it: for an as-recorded leg at f = 1 the record's own post state
(size, average entry, collateral); otherwise size S_held + f x dS, entry averaged at the record's execution price,
collateral = the leg's current collateral net of accrued holding cost and revealed withdrawals + the order's full posted
collateral + revealed top-up - 7 / 10 bp position fee on f x dS (the engine's `collateral='same'` convention). From that
state the hazard experiment's raw features are computed with its own formulas (`hazard_model.arithmetic`; EWMA sigma of
minute log closes with a 60-minute half-life through the previous minute, as `build_rows.ewma_sigma`; holding-cost rate
over the previous 24 h from the calibration curves; fee rate of the record), the state block from the replay (open legs
and the collateral in them at the order, this leg's share, whether it adds to a held leg, unrealised return of the held
leg, earlier increases on the leg as recorded, hours since the episode's first record and since the leg's first record, legs
touched in the decision minute, asset, side, protocol, order kind, collateral kind, hour, weekday), and the trader trait
row of the episode (`episode_traits.parquet`: built only from the trader's development episodes that ended before this
episode started, as traded). Scores:
- **G1**: the students' model, HGB on A+S+T for `y24` (`models.pkl`, key `('y24', 'A+S+T', 'hgb')`);
- **G2**: the arithmetic-only logistic regression on set A (14 columns, `('y24', 'A', 'logistic')`), evaluated with its
  stored standardization;
- **G3**: the fit-free zero-drift first-passage probability p = 2 Phi(-dist / sigma_day) of the leg's own liquidation level
  within 24 h, used as log p without the stored 1e-6 floor (47% of weighted training decisions sit at that floor; log p
  keeps the same ranking without ties).

**Gate.** At each order, keep the largest tenth f whose score <= threshold; refuse the order (f = 0) if none qualifies.
Orders of carry-in or unsimulable legs and records with a non-positive size delta are admitted (70 of 87,399 increase
orders), exactly as the leg cap does. Scores of identical states are cached within an episode, so arms that have not
diverged share model calls; the cache key is the order plus the exact leg and account state.

**Thresholds, fixed before the replay.** For each score, the weighted quantile of that score over the 113,818
training-quarter decision rows (`rows_train.parquet`, weights w) at 1 - q, for q in {3, 6, 10, 15, 22, 30, 45, 60}%: a
share q of training decisions would be cut at full size. Nothing from October-December was used to choose them.
Calibration therefore plays no role (a fixed monotone recalibration leaves every quantile threshold's cut set unchanged); no
rolling recalibration on test-quarter data was done.

**Arms** (all on the same 19,421 episodes):

| Arm | Rule |
|---|---|
| R0 | as traded, simulated liquidations (the engine's R0; replayed with an always-admit probe that records every order's f = 1 features and scores) |
| Leg cap N | clip an increase to the largest tenth with S <= N x the collateral behind the leg after the order (the engine's `leg_cap`), N in {5, 7, 10, 15, 20, 30, 50, 75, 100}; N = 75 and 100 were added to the requested grid so that the frontier reaches low cut rates (N = 100 cuts 0.05% of orders: it is R0) |
| Distance monitor | every 15 minutes trim each leg to the largest tenth with remaining / S >= 5% (`distance_monitor(0.05)`), alone |
| Leg stop | close a leg at the first minute open where remaining <= 50% of its collateral, alone |
| G1 / G2 / G3 q | the gate on each score at each of the 8 thresholds |
| Teams | G1 + monitor, G2 + monitor, G3 + monitor at each threshold (G3 + monitor added beyond the request), and cap N + monitor for every N |
| Chance | at three G1 thresholds (train q = 10%, 22%, 30%; test orders cut 14.9%, 33.5%, 47.2%): cut each order with probability equal to G1's weighted orders cut, keeping a tenth drawn from G1's own kept tenths among its cut orders (episode-weighted); 5 seeds, averaged per episode |
| Oracle 24 h | refuse in full an order whose leg lifetime (the one it joins in R0) R0's venue rule liquidates within 24 h of the order, with probability q = min(1, G1's orders cut / pi), pi = 15.0% = the weighted share of increase orders that are such positives; 5 seeds when q < 1. q = 0.996 at the first level; at the other two q = 1 and the oracle cuts only 15.0% of orders (it has no more positives to cut) |
| Oracle episode | the same with orders whose leg lifetime R0 liquidates at any later time (pi = 19.2%; q = 0.776 at the first level), added because the 24 h oracle runs out of positives |

**Harm measures** (each separately): venue liquidation events per episode and the share avoided against R0
(1 - events / R0 events, weighted); collateral destroyed (USD, and % of R0's); share of episodes losing >= 50% of the
collateral they posted in that arm; mean share of own posted collateral destroyed; share of episodes with a liquidation.
**Cost measures** (each separately, never summed): share of increase orders cut (refused or clipped); share of as-traded
increase notional clipped or refused; exposure (notional x minutes, declared account) removed against R0; share of
episodes with a policy close or trim. Net cash result (wallet out - wallet in) against R0 is reported as a cost, not an
objective.

**Matched comparisons.** A frontier is a family of arms ordered by cost: the leg cap (anchored at R0 = N -> infinity), the
cap + monitor (anchored at the monitor alone), and each gate family (anchored at R0, or at the monitor for the teams). Inside
each bootstrap draw, each harm measure of the family is interpolated piecewise-linearly at the compared arm's own cost in
that draw (orders cut, and separately notional clipped), and the paired difference arm - interpolated family is taken.
A comparison outside the family's cost range is not reported. G1 - G2 and G1 - G3 interpolate the G2 and G3 families at
G1's cost.

**Assumptions** (all as in the engine experiment): refused or clipped orders vanish and the trader does not react (no
re-sizing, no top-up, no re-entry elsewhere); a clipped order still posts its full collateral (so a clip only lowers
leverage); later recorded orders are applied as recorded, reductions as fractions of what is held; prices and fills are
Binance minute data (the venue checks the minute's adverse extreme, policies act at minute opens); the V2 liquidation
remainder is returned to the trader; holding costs and the 0.5% venue factor are the in-sample market-level calibration;
the trader trait inside the replay is the trader's *as-traded* history (earlier episodes are not themselves re-played
under the policy); the models are applied as fitted on the training quarter, with no refit and no test-period
recalibration.

## 3. Sanity checks

| Check | Result |
|---|---|
| Fast feature transform and scorers against `HazardModel.predict`, all 86,032 test-quarter rows (`thresholds.py`) | transform identical column for column; G1 and G2 max abs difference 0.0; exp(G3) equals the stored `p_arith` to 4e-16 above its floor |
| Thresholds | from 113,818 training rows (latest episode start 2024-09-30 23:51 UTC); fixed before any replay (`work/thresholds.json`) |
| Episode selection | 19,421 episodes start in 2024-10-01 .. 2024-12-31 and end by 2025-01-01; 9,176 traders, the hazard experiment's test traders |
| Reproduction of the verifier's fixed-engine rows on the same episodes (R0, caps 5 / 10 / 20 / 50, leg stop 50%, monitor 5% / 15 min, cap 20 + monitor) | identical on all 19,421 episodes: max abs difference 0 in destroyed, liquidation events, orders cut, notional cut, exposure, net cash, trims |
| In-replay features at f = 1 on R0 against the stored test rows (`check_probe.py`; 84,719 orders with a single increase on the leg in the minute) | on the 82,990 orders of a first leg lifetime: size, collateral, distance and p_arith identical on 100%; G1 identical (1e-6) on 95.5% and within 0.01 on 98.1%, G2 identical on 99.7%; the difference is the account state, taken at the order here and at the end of the minute in the stored rows (acct_coll identical on 90.3%; the hazard verifier flagged the end-of-minute convention as a small leak). The other 1,729 orders join legs that R0's venue rule had already liquidated (re-opened lifetimes), whose state is the engine's |
| Orders sized by the gates | 87,329 of 87,399 increase orders; the other 70 (carry-in or unsimulable legs) are admitted, as by the leg cap |
| Completeness | every stage ran on 107 of 107 shards and 19,421 episodes; `analyze.py` asserts that every arm has every episode |
| Chance matching | realised orders cut 14.9% / 33.4% / 47.2% against G1's 14.9% / 33.5% / 47.2% |

## 4. Results

### 4.1 Thresholds and what they cut in the test quarter

| Score | Training share cut q | Threshold | Test orders cut | Test notional clipped | Team (with monitor) orders cut |
|---|---|---|---|---|---|
| G1 gate, HGB A+S+T | 3% | 0.56370 | 4.1% | 0.4% | 3.7% |
| G1 gate, HGB A+S+T | 6% | 0.42928 | 9.1% | 1.5% | 8.0% |
| G1 gate, HGB A+S+T | 10% | 0.31572 | 14.9% | 3.2% | 12.9% |
| G1 gate, HGB A+S+T | 15% | 0.20588 | 22.4% | 6.4% | 19.5% |
| G1 gate, HGB A+S+T | 22% | 0.09619 | 33.5% | 13.5% | 30.0% |
| G1 gate, HGB A+S+T | 30% | 0.02830 | 47.2% | 27.2% | 45.0% |
| G1 gate, HGB A+S+T | 45% | 0.00347 | 65.8% | 46.0% | 65.7% |
| G1 gate, HGB A+S+T | 60% | 0.00075 | 79.3% | 62.4% | 79.3% |
| G2 gate, logistic A | 3% | 0.47549 | 7.8% | 0.9% | 5.7% |
| G2 gate, logistic A | 6% | 0.39510 | 13.0% | 2.1% | 9.8% |
| G2 gate, logistic A | 10% | 0.30578 | 20.5% | 4.8% | 16.0% |
| G2 gate, logistic A | 15% | 0.21631 | 29.2% | 10.0% | 24.1% |
| G2 gate, logistic A | 22% | 0.11795 | 42.2% | 20.6% | 39.0% |
| G2 gate, logistic A | 30% | 0.05870 | 54.2% | 32.0% | 53.2% |
| G2 gate, logistic A | 45% | 0.01047 | 71.5% | 52.9% | 71.4% |
| G2 gate, logistic A | 60% | 0.00183 | 86.7% | 68.9% | 86.7% |
| G3 gate, first-passage formula | 3% | log p = -0.095 (p = 0.909; dist/sigma_day = 0.11) | 4.3% | 1.1% | 3.9% |
| G3 gate, first-passage formula | 6% | log p = -0.149 (p = 0.861; dist/sigma_day = 0.17) | 8.8% | 2.7% | 7.8% |
| G3 gate, first-passage formula | 10% | log p = -0.252 (p = 0.777; dist/sigma_day = 0.28) | 15.3% | 6.1% | 13.4% |
| G3 gate, first-passage formula | 15% | log p = -0.440 (p = 0.644; dist/sigma_day = 0.46) | 23.5% | 11.6% | 20.5% |
| G3 gate, first-passage formula | 22% | log p = -0.883 (p = 0.414; dist/sigma_day = 0.82) | 34.7% | 20.5% | 31.2% |
| G3 gate, first-passage formula | 30% | log p = -1.913 (p = 0.148; dist/sigma_day = 1.45) | 47.9% | 32.0% | 45.9% |
| G3 gate, first-passage formula | 45% | log p = -7.194 (p = 0.000751; dist/sigma_day = 3.37) | 68.6% | 53.6% | 68.5% |
| G3 gate, first-passage formula | 60% | log p = -25.636 (p = 7.35e-12; dist/sigma_day = 6.85) | 82.4% | 71.4% | 82.4% |

The quarter shift matters: every score cuts more in October-December than its training quantile (the test quarter
liquidates 1.5x more often, hazard results.md 4.4). The linear G2 overshoots most (train q = 10% cuts 20.5% of test
orders, against 14.9% for G1 and 15.3% for G3), so equal thresholds are not equal interference; every comparison below is
made at matched cost.

### 4.2 Every arm

Harm: venue liquidation events avoided vs R0, collateral destroyed as % of R0, share of episodes losing >= 50% of posted collateral, mean share of own posted collateral destroyed, episodes with a liquidation. Cost (each separately): orders cut, notional clipped, exposure removed, episodes with a policy close or trim; net PnL vs R0 as a cost.

| Arm | Liq. events / episode | Liq. avoided | Destroyed $M | Destroyed, % of R0 | Episodes losing >= 50% | Mean share destroyed | Episodes with a liq. | Orders cut | Notional clipped | Exposure removed | Episodes with a policy close | Episodes trimmed | Net PnL vs R0 $M |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 as traded (simulated liquidations) | 0.533 | 0.0% [0.0%, 0.0%] | 42.8 | 100.0% [100.0%, 100.0%] | 16.7% [16.0%, 17.3%] | 19.0% [18.4%, 19.4%] | 27.2% | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% | +0.00 [+0.00, +0.00] |
| Per-leg stop at 50% of collateral | 0.237 | 55.5% [52.4%, 58.3%] | 42.7 | 99.9% [91.9%, 108.5%] | 17.0% [16.3%, 17.5%] | 16.9% [16.5%, 17.3%] | 10.8% | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 27.2% [17.1%, 36.8%] | 30.6% | 0.0% | -9.72 [-20.42, +0.32] |
| Distance monitor: remaining / S >= 5%, every 15 min | 0.101 | 81.0% [79.9%, 82.2%] | 38.1 | 89.1% [85.5%, 93.6%] | 7.2% [6.8%, 7.6%] | 13.0% [12.7%, 13.3%] | 6.5% | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 6.4% [3.8%, 9.0%] | 0.0% | 49.4% | -3.13 [-6.52, -0.88] |
| Leg cap S <= 100 x collateral | 0.533 | 0.0% [0.0%, 0.0%] | 42.8 | 100.0% [100.0%, 100.0%] | 16.7% [16.0%, 17.3%] | 19.0% [18.4%, 19.4%] | 27.2% | 0.0% [0.0%, 0.1%] | 0.0% [0.0%, 0.0%] | 0.0% [-0.0%, 0.0%] | 0.0% | 0.0% | -0.00 [-0.01, +0.00] |
| Leg cap S <= 75 x collateral | 0.480 | 10.0% [9.1%, 10.8%] | 42.8 | 100.0% [99.7%, 100.2%] | 15.9% [15.2%, 16.5%] | 18.8% [18.2%, 19.2%] | 25.8% | 11.6% [10.1%, 13.2%] | 2.5% [1.6%, 3.3%] | -0.1% [-0.4%, -0.0%] | 0.0% | 0.0% | +0.06 [-0.08, +0.19] |
| Leg cap S <= 50 x collateral | 0.404 | 24.2% [22.8%, 25.5%] | 42.3 | 98.8% [98.0%, 99.5%] | 14.3% [13.7%, 14.8%] | 17.8% [17.2%, 18.2%] | 22.5% | 18.3% [16.5%, 20.4%] | 7.6% [5.3%, 9.4%] | -0.3% [-0.8%, 0.1%] | 0.0% | 0.0% | +0.11 [-0.34, +0.43] |
| Leg cap S <= 30 x collateral | 0.282 | 47.1% [45.3%, 48.9%] | 39.9 | 93.3% [91.4%, 95.2%] | 10.7% [10.1%, 11.1%] | 15.3% [14.8%, 15.6%] | 16.4% | 32.6% [30.4%, 35.0%] | 17.5% [12.6%, 21.5%] | -0.0% [-0.9%, 0.9%] | 0.0% | 0.0% | +1.27 [-0.05, +2.58] |
| Leg cap S <= 20 x collateral | 0.195 | 63.4% [61.6%, 65.3%] | 37.4 | 87.5% [84.6%, 90.5%] | 7.9% [7.6%, 8.3%] | 12.8% [12.5%, 13.2%] | 11.8% | 44.4% [42.0%, 46.9%] | 26.3% [19.6%, 32.0%] | 1.9% [1.1%, 3.2%] | 0.0% | 0.0% | +1.59 [+0.02, +2.88] |
| Leg cap S <= 15 x collateral | 0.125 | 76.5% [74.9%, 78.0%] | 35.1 | 82.0% [78.0%, 85.4%] | 6.1% [5.8%, 6.5%] | 10.8% [10.5%, 11.1%] | 8.4% | 51.2% [49.0%, 53.4%] | 33.4% [25.7%, 39.7%] | 3.9% [2.0%, 6.0%] | 0.0% | 0.0% | +1.72 [+0.24, +3.16] |
| Leg cap S <= 10 x collateral | 0.072 | 86.5% [85.2%, 87.7%] | 30.6 | 71.6% [66.9%, 76.0%] | 3.7% [3.5%, 3.9%] | 8.4% [8.1%, 8.6%] | 4.9% | 62.5% [60.6%, 64.2%] | 44.7% [38.6%, 50.4%] | 11.0% [8.6%, 14.2%] | 0.0% | 0.0% | +2.14 [-0.55, +4.25] |
| Leg cap S <= 7 x collateral | 0.024 | 95.4% [94.7%, 96.1%] | 25.6 | 59.9% [54.2%, 65.5%] | 2.1% [2.0%, 2.4%] | 5.8% [5.6%, 6.0%] | 1.9% | 74.9% [73.2%, 76.4%] | 57.0% [50.3%, 62.3%] | 23.1% [17.9%, 27.0%] | 0.0% | 0.0% | +0.20 [-3.88, +4.18] |
| Leg cap S <= 5 x collateral | 0.016 | 97.0% [96.5%, 97.6%] | 21.2 | 49.6% [44.2%, 54.8%] | 1.1% [0.9%, 1.3%] | 4.5% [4.4%, 4.7%] | 1.2% | 79.4% [78.1%, 80.8%] | 65.5% [59.0%, 70.1%] | 34.9% [28.9%, 39.7%] | 0.0% | 0.0% | -0.86 [-6.34, +4.14] |
| Cap 100x + distance monitor | 0.101 | 81.0% [79.9%, 82.2%] | 38.1 | 89.1% [85.5%, 93.6%] | 7.2% [6.8%, 7.6%] | 13.0% [12.7%, 13.3%] | 6.5% | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 6.4% [3.8%, 9.0%] | 0.0% | 49.4% | -3.13 [-6.52, -0.88] |
| Cap 75x + distance monitor | 0.065 | 87.9% [87.0%, 88.8%] | 37.9 | 88.7% [85.0%, 93.2%] | 6.8% [6.5%, 7.2%] | 12.8% [12.5%, 13.1%] | 4.5% | 10.2% [9.1%, 11.5%] | 2.3% [1.5%, 3.0%] | 6.3% [3.7%, 9.0%] | 0.0% | 49.9% | -3.00 [-6.41, -0.72] |
| Cap 50x + distance monitor | 0.048 | 91.0% [90.0%, 91.9%] | 37.6 | 88.0% [84.1%, 92.5%] | 6.4% [6.1%, 6.8%] | 12.3% [12.0%, 12.6%] | 3.3% | 15.8% [14.3%, 17.5%] | 6.9% [5.0%, 8.6%] | 6.3% [3.6%, 8.9%] | 0.0% | 50.2% | -2.73 [-6.11, -0.51] |
| Cap 30x + distance monitor | 0.043 | 92.0% [91.0%, 92.9%] | 36.9 | 86.3% [82.4%, 91.1%] | 6.1% [5.8%, 6.5%] | 11.7% [11.4%, 12.0%] | 3.0% | 29.3% [27.4%, 31.7%] | 16.4% [12.1%, 20.3%] | 6.2% [3.6%, 8.8%] | 0.0% | 50.2% | -1.97 [-5.11, +0.29] |
| Cap 20x + distance monitor | 0.041 | 92.3% [91.2%, 93.2%] | 36.2 | 84.8% [80.5%, 89.6%] | 5.9% [5.6%, 6.2%] | 11.2% [10.9%, 11.5%] | 2.9% | 42.4% [39.8%, 44.8%] | 25.7% [19.2%, 31.2%] | 6.4% [3.8%, 9.2%] | 0.0% | 43.9% | -1.12 [-4.31, +1.02] |
| Cap 15x + distance monitor | 0.037 | 93.1% [92.2%, 94.0%] | 34.9 | 81.6% [77.1%, 86.9%] | 5.3% [5.0%, 5.6%] | 10.2% [9.9%, 10.4%] | 2.7% | 50.7% [48.5%, 53.0%] | 33.2% [25.5%, 39.4%] | 7.5% [4.9%, 10.3%] | 0.0% | 23.6% | -0.31 [-3.44, +1.91] |
| Cap 10x + distance monitor | 0.027 | 94.9% [94.2%, 95.6%] | 30.9 | 72.3% [67.4%, 77.0%] | 3.6% [3.3%, 3.8%] | 8.2% [8.0%, 8.4%] | 2.0% | 62.3% [60.5%, 64.1%] | 44.7% [38.5%, 50.3%] | 11.3% [8.6%, 15.0%] | 0.0% | 10.0% | +1.42 [-1.52, +3.74] |
| Cap 7x + distance monitor | 0.009 | 98.2% [97.8%, 98.7%] | 25.6 | 59.8% [54.2%, 65.2%] | 2.1% [1.9%, 2.3%] | 5.8% [5.6%, 6.0%] | 0.7% | 74.9% [73.2%, 76.4%] | 57.0% [50.3%, 62.3%] | 23.4% [18.4%, 27.2%] | 0.0% | 3.5% | +0.20 [-3.66, +4.10] |
| Cap 5x + distance monitor | 0.008 | 98.5% [98.0%, 99.1%] | 21.3 | 49.8% [44.3%, 55.0%] | 1.1% [0.9%, 1.2%] | 4.5% [4.4%, 4.7%] | 0.5% | 79.4% [78.1%, 80.8%] | 65.5% [59.0%, 70.1%] | 34.6% [28.6%, 39.7%] | 0.0% | 1.4% | -0.92 [-6.51, +4.14] |
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | 0.510 | 4.4% [3.9%, 5.2%] | 42.8 | 100.0% [99.9%, 100.1%] | 16.1% [15.4%, 16.7%] | 18.8% [18.3%, 19.2%] | 26.4% | 4.1% [3.6%, 4.9%] | 0.4% [0.2%, 0.6%] | -0.0% [-0.2%, 0.1%] | 0.0% | 0.0% | -0.03 [-0.10, +0.04] |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | 0.473 | 11.3% [10.3%, 12.6%] | 42.9 | 100.4% [99.8%, 101.5%] | 15.2% [14.6%, 15.8%] | 18.4% [17.8%, 18.8%] | 25.0% | 9.1% [8.1%, 10.5%] | 1.5% [1.0%, 2.0%] | 0.1% [-0.1%, 0.4%] | 0.0% | 0.0% | -0.27 [-0.91, +0.06] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | 0.425 | 20.4% [19.1%, 21.9%] | 42.7 | 99.9% [99.1%, 101.2%] | 14.0% [13.4%, 14.5%] | 17.7% [17.2%, 18.1%] | 23.1% | 14.9% [13.6%, 16.6%] | 3.2% [2.1%, 4.1%] | 0.4% [-0.0%, 0.9%] | 0.0% | 0.0% | -0.20 [-0.84, +0.25] |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | 0.357 | 33.1% [31.6%, 34.9%] | 42.1 | 98.5% [97.2%, 99.9%] | 12.3% [11.7%, 12.8%] | 16.6% [16.1%, 17.0%] | 20.4% | 22.4% [20.7%, 24.7%] | 6.4% [4.5%, 8.1%] | 0.2% [-0.3%, 0.7%] | 0.0% | 0.0% | +0.13 [-0.70, +0.74] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | 0.263 | 50.8% [48.6%, 52.6%] | 40.9 | 95.6% [93.3%, 97.8%] | 9.7% [9.2%, 10.1%] | 14.6% [14.1%, 14.9%] | 15.8% | 33.5% [31.4%, 35.8%] | 13.5% [10.2%, 16.9%] | 1.2% [0.5%, 2.1%] | 0.0% | 0.0% | -0.04 [-1.34, +0.87] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | 0.161 | 69.9% [68.1%, 71.7%] | 37.2 | 87.1% [83.1%, 90.3%] | 6.8% [6.4%, 7.2%] | 11.7% [11.4%, 12.0%] | 10.2% | 47.2% [44.9%, 49.4%] | 27.2% [20.8%, 32.7%] | 3.3% [2.0%, 4.9%] | 0.0% | 0.0% | +0.43 [-1.60, +2.04] |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | 0.059 | 88.9% [87.8%, 90.0%] | 30.2 | 70.5% [65.0%, 75.2%] | 3.0% [2.7%, 3.2%] | 7.4% [7.1%, 7.6%] | 4.1% | 65.8% [64.1%, 67.4%] | 46.0% [39.0%, 52.1%] | 14.3% [11.8%, 17.0%] | 0.0% | 0.0% | +0.42 [-2.39, +2.67] |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | 0.022 | 95.9% [95.2%, 96.7%] | 22.4 | 52.4% [47.4%, 57.9%] | 1.2% [1.1%, 1.4%] | 4.5% [4.4%, 4.7%] | 1.6% | 79.3% [78.0%, 80.6%] | 62.4% [55.1%, 68.4%] | 35.0% [28.7%, 41.0%] | 0.0% | 0.0% | -2.37 [-8.36, +2.95] |
| G1 gate, HGB A+S+T + monitor, p <= 0.5637 | 0.081 | 84.8% [83.9%, 85.7%] | 38.1 | 89.1% [85.4%, 93.6%] | 6.9% [6.6%, 7.2%] | 12.9% [12.6%, 13.2%] | 5.5% | 3.7% [3.1%, 4.5%] | 0.3% [0.2%, 0.5%] | 6.4% [3.7%, 9.0%] | 0.0% | 49.8% | -3.12 [-6.49, -0.88] |
| G1 gate, HGB A+S+T + monitor, p <= 0.4293 | 0.065 | 87.9% [86.8%, 88.6%] | 38.0 | 88.9% [85.2%, 93.4%] | 6.6% [6.3%, 7.0%] | 12.7% [12.4%, 13.0%] | 4.5% | 8.0% [7.1%, 9.3%] | 1.2% [0.8%, 1.7%] | 6.3% [3.7%, 9.0%] | 0.0% | 49.9% | -3.05 [-6.41, -0.76] |
| G1 gate, HGB A+S+T + monitor, p <= 0.3157 | 0.052 | 90.3% [89.3%, 91.1%] | 37.9 | 88.6% [84.8%, 93.0%] | 6.4% [6.1%, 6.7%] | 12.4% [12.1%, 12.7%] | 3.6% | 12.9% [11.7%, 14.4%] | 2.7% [1.8%, 3.6%] | 6.3% [3.6%, 8.9%] | 0.0% | 49.9% | -2.96 [-6.31, -0.69] |
| G1 gate, HGB A+S+T + monitor, p <= 0.2059 | 0.045 | 91.5% [90.4%, 92.3%] | 37.6 | 88.0% [84.2%, 92.6%] | 6.1% [5.8%, 6.5%] | 12.1% [11.7%, 12.4%] | 3.2% | 19.5% [18.0%, 21.4%] | 5.6% [3.9%, 7.1%] | 6.3% [3.6%, 8.9%] | 0.0% | 49.5% | -2.74 [-6.09, -0.50] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0962 | 0.042 | 92.2% [91.2%, 93.1%] | 37.1 | 86.8% [82.9%, 91.5%] | 5.9% [5.6%, 6.3%] | 11.5% [11.2%, 11.8%] | 2.9% | 30.0% [28.1%, 32.1%] | 12.2% [9.0%, 15.2%] | 6.2% [3.6%, 8.9%] | 0.0% | 47.3% | -2.25 [-5.55, -0.04] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0283 | 0.034 | 93.5% [92.8%, 94.3%] | 35.6 | 83.2% [78.7%, 88.3%] | 5.2% [4.8%, 5.5%] | 10.3% [10.0%, 10.6%] | 2.5% | 45.0% [42.8%, 47.2%] | 25.9% [19.7%, 31.4%] | 7.0% [4.4%, 9.7%] | 0.0% | 36.6% | -1.32 [-4.55, +0.85] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0035 | 0.020 | 96.2% [95.7%, 96.7%] | 30.2 | 70.7% [65.5%, 76.2%] | 2.7% [2.5%, 3.0%] | 7.2% [7.0%, 7.4%] | 1.6% | 65.7% [64.0%, 67.3%] | 45.9% [38.9%, 52.0%] | 15.3% [12.1%, 18.6%] | 0.0% | 9.4% | -0.56 [-4.16, +2.11] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0008 | 0.011 | 98.0% [97.5%, 98.6%] | 22.9 | 53.6% [47.8%, 59.7%] | 1.2% [1.0%, 1.3%] | 4.5% [4.3%, 4.6%] | 0.7% | 79.3% [78.0%, 80.6%] | 62.4% [55.1%, 68.3%] | 34.4% [28.1%, 40.5%] | 0.0% | 2.4% | -3.00 [-8.93, +2.32] |
| G2 gate, logistic A, p <= 0.4755 (train cut 3%) | 0.506 | 5.1% [4.2%, 6.1%] | 42.8 | 100.0% [99.6%, 100.3%] | 16.2% [15.5%, 16.7%] | 18.8% [18.3%, 19.2%] | 26.4% | 7.8% [6.7%, 8.9%] | 0.9% [0.6%, 1.3%] | 0.2% [0.0%, 0.4%] | 0.0% | 0.0% | -0.11 [-0.33, +0.09] |
| G2 gate, logistic A, p <= 0.3951 (train cut 6%) | 0.473 | 11.4% [10.1%, 13.0%] | 42.9 | 100.2% [99.2%, 101.7%] | 15.4% [14.7%, 16.0%] | 18.5% [17.9%, 18.9%] | 25.2% | 13.0% [11.5%, 14.7%] | 2.1% [1.5%, 2.8%] | 0.4% [0.1%, 0.8%] | 0.0% | 0.0% | -0.35 [-1.15, +0.18] |
| G2 gate, logistic A, p <= 0.3058 (train cut 10%) | 0.419 | 21.5% [19.8%, 23.3%] | 42.6 | 99.7% [98.0%, 102.2%] | 14.2% [13.6%, 14.7%] | 17.9% [17.3%, 18.2%] | 23.2% | 20.5% [18.5%, 22.5%] | 4.8% [3.4%, 6.0%] | 0.6% [0.1%, 1.2%] | 0.0% | 0.0% | -0.36 [-1.75, +0.47] |
| G2 gate, logistic A, p <= 0.2163 (train cut 15%) | 0.345 | 35.4% [33.2%, 37.6%] | 41.9 | 97.9% [95.8%, 100.4%] | 12.3% [11.7%, 12.8%] | 16.6% [16.1%, 17.0%] | 19.9% | 29.2% [27.0%, 31.4%] | 10.0% [7.4%, 12.1%] | 0.8% [-0.2%, 1.7%] | 0.0% | 0.0% | -0.40 [-1.91, +0.57] |
| G2 gate, logistic A, p <= 0.1179 (train cut 22%) | 0.231 | 56.7% [54.4%, 59.1%] | 38.7 | 90.5% [87.8%, 93.6%] | 9.2% [8.8%, 9.6%] | 13.9% [13.5%, 14.3%] | 14.2% | 42.2% [39.8%, 44.6%] | 20.6% [15.8%, 24.3%] | 2.1% [1.1%, 3.7%] | 0.0% | 0.0% | +1.12 [-0.74, +2.44] |
| G2 gate, logistic A, p <= 0.0587 (train cut 30%) | 0.142 | 73.3% [71.5%, 75.0%] | 35.4 | 82.7% [79.0%, 86.3%] | 6.4% [6.1%, 6.8%] | 11.2% [10.9%, 11.5%] | 9.4% | 54.2% [51.9%, 56.2%] | 32.0% [25.7%, 36.8%] | 4.9% [2.7%, 7.4%] | 0.0% | 0.0% | +1.32 [-0.92, +2.70] |
| G2 gate, logistic A, p <= 0.0105 (train cut 45%) | 0.051 | 90.4% [89.3%, 91.3%] | 27.4 | 64.1% [58.5%, 68.9%] | 3.0% [2.8%, 3.2%] | 7.0% [6.8%, 7.3%] | 3.8% | 71.5% [69.8%, 72.9%] | 52.9% [45.9%, 58.4%] | 17.8% [14.6%, 23.2%] | 0.0% | 0.0% | +1.16 [-2.97, +3.76] |
| G2 gate, logistic A, p <= 0.0018 (train cut 60%) | 0.017 | 96.8% [95.9%, 97.7%] | 18.7 | 43.7% [38.0%, 49.6%] | 0.8% [0.7%, 1.0%] | 3.6% [3.4%, 3.7%] | 1.1% | 86.7% [85.7%, 87.8%] | 68.9% [62.0%, 74.0%] | 38.2% [34.2%, 45.6%] | 0.0% | 0.0% | -0.80 [-5.02, +3.21] |
| G2 gate, logistic A + monitor, p <= 0.4755 | 0.070 | 86.9% [85.9%, 87.8%] | 38.0 | 88.9% [85.2%, 93.4%] | 6.8% [6.5%, 7.2%] | 12.8% [12.5%, 13.1%] | 4.9% | 5.7% [5.0%, 6.6%] | 0.7% [0.4%, 1.0%] | 6.4% [3.8%, 9.1%] | 0.0% | 49.9% | -3.05 [-6.42, -0.77] |
| G2 gate, logistic A + monitor, p <= 0.3951 | 0.057 | 89.4% [88.4%, 90.3%] | 37.9 | 88.6% [84.9%, 93.2%] | 6.6% [6.2%, 6.9%] | 12.6% [12.3%, 12.9%] | 4.1% | 9.8% [8.8%, 11.1%] | 1.6% [1.1%, 2.1%] | 6.3% [3.7%, 9.0%] | 0.0% | 50.1% | -2.95 [-6.31, -0.69] |
| G2 gate, logistic A + monitor, p <= 0.3058 | 0.047 | 91.1% [90.1%, 92.0%] | 37.8 | 88.3% [84.5%, 92.8%] | 6.4% [6.1%, 6.8%] | 12.4% [12.0%, 12.6%] | 3.3% | 16.0% [14.7%, 17.7%] | 3.8% [2.8%, 4.7%] | 6.3% [3.7%, 9.0%] | 0.0% | 50.1% | -2.81 [-6.21, -0.57] |
| G2 gate, logistic A + monitor, p <= 0.2163 | 0.044 | 91.7% [90.7%, 92.6%] | 37.3 | 87.2% [83.4%, 91.8%] | 6.2% [5.8%, 6.5%] | 12.0% [11.6%, 12.3%] | 3.1% | 24.1% [22.3%, 25.9%] | 8.3% [6.1%, 10.0%] | 6.3% [3.6%, 8.9%] | 0.0% | 49.9% | -2.41 [-5.68, -0.20] |
| G2 gate, logistic A + monitor, p <= 0.1179 | 0.040 | 92.4% [91.4%, 93.3%] | 36.4 | 85.0% [80.9%, 90.3%] | 5.8% [5.5%, 6.1%] | 11.2% [10.9%, 11.5%] | 2.9% | 39.0% [36.6%, 41.3%] | 18.8% [14.4%, 22.2%] | 6.6% [4.0%, 9.3%] | 0.0% | 45.3% | -1.60 [-4.80, +0.62] |
| G2 gate, logistic A + monitor, p <= 0.0587 | 0.033 | 93.8% [93.1%, 94.6%] | 34.4 | 80.5% [75.9%, 86.6%] | 4.9% [4.6%, 5.3%] | 9.9% [9.6%, 10.2%] | 2.4% | 53.2% [50.9%, 55.2%] | 31.3% [25.1%, 36.2%] | 8.7% [6.2%, 11.6%] | 0.0% | 30.9% | -0.70 [-4.30, +1.78] |
| G2 gate, logistic A + monitor, p <= 0.0105 | 0.016 | 96.9% [96.3%, 97.5%] | 27.4 | 64.1% [58.5%, 69.6%] | 2.7% [2.5%, 3.0%] | 6.8% [6.6%, 7.0%] | 1.3% | 71.4% [69.7%, 72.9%] | 52.8% [45.8%, 58.2%] | 19.0% [15.4%, 24.2%] | 0.0% | 9.1% | +0.18 [-3.66, +3.11] |
| G2 gate, logistic A + monitor, p <= 0.0018 | 0.011 | 97.9% [97.1%, 98.7%] | 19.0 | 44.4% [39.0%, 50.5%] | 0.8% [0.7%, 1.0%] | 3.5% [3.4%, 3.7%] | 0.7% | 86.7% [85.7%, 87.8%] | 68.8% [61.9%, 74.0%] | 37.5% [33.4%, 45.0%] | 0.0% | 1.5% | -1.14 [-5.75, +2.70] |
| G3 gate, first-passage formula, log p <= -0.10 (p <= 0.91) (train cut 3%) | 0.514 | 3.7% [3.2%, 4.2%] | 42.8 | 100.0% [99.8%, 100.1%] | 16.5% [15.8%, 17.1%] | 18.9% [18.4%, 19.4%] | 26.8% | 4.3% [3.8%, 5.0%] | 1.1% [0.7%, 1.5%] | -0.1% [-0.2%, -0.0%] | 0.0% | 0.0% | +0.08 [-0.02, +0.21] |
| G3 gate, first-passage formula, log p <= -0.15 (p <= 0.86) (train cut 6%) | 0.488 | 8.5% [7.6%, 9.4%] | 42.7 | 99.8% [99.5%, 100.0%] | 16.2% [15.5%, 16.7%] | 18.8% [18.3%, 19.2%] | 26.1% | 8.8% [7.7%, 9.9%] | 2.7% [1.7%, 3.5%] | -0.1% [-0.3%, -0.0%] | 0.0% | 0.0% | +0.07 [-0.12, +0.26] |
| G3 gate, first-passage formula, log p <= -0.25 (p <= 0.78) (train cut 10%) | 0.436 | 18.2% [16.9%, 19.5%] | 42.3 | 98.9% [98.3%, 99.5%] | 15.0% [14.4%, 15.6%] | 18.2% [17.7%, 18.7%] | 24.1% | 15.3% [13.8%, 17.0%] | 6.1% [4.2%, 7.4%] | -0.3% [-0.8%, -0.0%] | 0.0% | 0.0% | +0.03 [-0.54, +0.44] |
| G3 gate, first-passage formula, log p <= -0.44 (p <= 0.64) (train cut 15%) | 0.362 | 32.1% [30.5%, 33.7%] | 41.1 | 96.2% [94.9%, 97.5%] | 13.1% [12.5%, 13.7%] | 17.1% [16.5%, 17.5%] | 20.9% | 23.5% [21.8%, 25.7%] | 11.6% [8.3%, 14.0%] | -0.3% [-0.9%, 0.2%] | 0.0% | 0.0% | +0.59 [-0.67, +1.97] |
| G3 gate, first-passage formula, log p <= -0.88 (p <= 0.41) (train cut 22%) | 0.262 | 50.9% [49.1%, 53.0%] | 39.1 | 91.4% [88.7%, 94.1%] | 10.2% [9.8%, 10.7%] | 14.9% [14.4%, 15.3%] | 15.9% | 34.7% [32.6%, 37.1%] | 20.5% [15.6%, 24.0%] | 0.5% [-0.4%, 1.4%] | 0.0% | 0.0% | +0.88 [-1.09, +2.22] |
| G3 gate, first-passage formula, log p <= -1.91 (p <= 0.15) (train cut 30%) | 0.162 | 69.6% [67.9%, 71.5%] | 35.4 | 82.7% [79.0%, 86.4%] | 7.1% [6.8%, 7.5%] | 12.0% [11.6%, 12.3%] | 10.6% | 47.9% [45.9%, 50.1%] | 32.0% [25.5%, 36.6%] | 3.9% [2.3%, 5.8%] | 0.0% | 0.0% | +1.16 [-0.72, +2.55] |
| G3 gate, first-passage formula, log p <= -7.19 (p <= 0.00075) (train cut 45%) | 0.058 | 89.2% [88.2%, 90.3%] | 27.2 | 63.7% [58.3%, 68.4%] | 3.2% [3.0%, 3.5%] | 7.4% [7.1%, 7.6%] | 4.3% | 68.6% [66.9%, 70.2%] | 53.6% [46.8%, 58.8%] | 18.1% [14.9%, 22.5%] | 0.0% | 0.0% | +0.87 [-3.29, +3.48] |
| G3 gate, first-passage formula, log p <= -25.64 (p <= 7.4e-12) (train cut 60%) | 0.017 | 96.8% [96.1%, 97.4%] | 18.1 | 42.4% [37.7%, 47.5%] | 1.2% [1.0%, 1.3%] | 4.1% [4.0%, 4.3%] | 1.3% | 82.4% [81.1%, 83.6%] | 71.4% [65.1%, 76.3%] | 40.7% [36.9%, 46.2%] | 0.0% | 0.0% | -0.41 [-5.94, +3.71] |
| G3 gate, first-passage formula + monitor, log p <= -0.10 (p <= 0.91) | 0.074 | 86.0% [85.1%, 87.0%] | 38.0 | 88.9% [85.2%, 93.4%] | 7.0% [6.6%, 7.4%] | 12.9% [12.6%, 13.2%] | 5.2% | 3.9% [3.4%, 4.4%] | 1.1% [0.6%, 1.4%] | 6.3% [3.7%, 9.0%] | 0.0% | 49.8% | -3.03 [-6.40, -0.75] |
| G3 gate, first-passage formula + monitor, log p <= -0.15 (p <= 0.86) | 0.059 | 89.0% [88.0%, 89.9%] | 37.9 | 88.5% [84.8%, 93.0%] | 6.8% [6.4%, 7.1%] | 12.8% [12.4%, 13.1%] | 4.2% | 7.8% [7.0%, 8.7%] | 2.5% [1.6%, 3.3%] | 6.3% [3.6%, 8.9%] | 0.0% | 50.0% | -2.91 [-6.31, -0.65] |
| G3 gate, first-passage formula + monitor, log p <= -0.25 (p <= 0.78) | 0.048 | 91.1% [90.1%, 92.0%] | 37.6 | 88.0% [84.1%, 92.6%] | 6.4% [6.1%, 6.8%] | 12.5% [12.2%, 12.8%] | 3.4% | 13.4% [12.2%, 14.8%] | 5.6% [3.8%, 7.1%] | 6.2% [3.5%, 8.8%] | 0.0% | 50.1% | -2.73 [-6.04, -0.50] |
| G3 gate, first-passage formula + monitor, log p <= -0.44 (p <= 0.64) | 0.043 | 91.9% [90.9%, 92.8%] | 37.2 | 87.0% [83.1%, 91.8%] | 6.2% [5.8%, 6.6%] | 12.1% [11.8%, 12.4%] | 3.0% | 20.5% [19.0%, 22.3%] | 10.8% [7.5%, 13.1%] | 6.2% [3.5%, 8.8%] | 0.0% | 50.0% | -2.36 [-5.57, -0.08] |
| G3 gate, first-passage formula + monitor, log p <= -0.88 (p <= 0.41) | 0.041 | 92.3% [91.3%, 93.2%] | 36.4 | 85.2% [81.0%, 90.4%] | 5.8% [5.5%, 6.2%] | 11.5% [11.2%, 11.8%] | 2.9% | 31.2% [29.4%, 33.5%] | 19.4% [14.5%, 22.8%] | 6.3% [3.6%, 8.9%] | 0.0% | 47.8% | -1.61 [-4.89, +0.63] |
| G3 gate, first-passage formula + monitor, log p <= -1.91 (p <= 0.15) | 0.034 | 93.6% [92.8%, 94.4%] | 34.2 | 80.1% [75.4%, 85.4%] | 5.1% [4.8%, 5.4%] | 10.3% [10.0%, 10.5%] | 2.5% | 45.9% [44.1%, 47.9%] | 31.3% [25.0%, 35.8%] | 7.8% [5.3%, 10.4%] | 0.0% | 36.6% | -0.38 [-3.74, +2.13] |
| G3 gate, first-passage formula + monitor, log p <= -7.19 (p <= 0.00075) | 0.016 | 97.0% [96.4%, 97.5%] | 27.2 | 63.6% [58.1%, 68.6%] | 2.9% [2.7%, 3.1%] | 7.0% [6.9%, 7.3%] | 1.3% | 68.5% [66.8%, 70.1%] | 53.5% [46.7%, 58.7%] | 18.9% [15.6%, 23.3%] | 0.0% | 10.9% | +0.20 [-3.69, +3.19] |
| G3 gate, first-passage formula + monitor, log p <= -25.64 (p <= 7.4e-12) | 0.009 | 98.2% [97.7%, 98.8%] | 18.3 | 42.8% [38.0%, 47.6%] | 1.1% [1.0%, 1.3%] | 4.1% [3.9%, 4.2%] | 0.7% | 82.4% [81.2%, 83.6%] | 71.4% [65.1%, 76.3%] | 40.3% [36.2%, 46.2%] | 0.0% | 2.3% | -0.58 [-6.05, +3.72] |
| Chance cuts matched to g1_q0.1 | 0.490 | 8.1% [7.7%, 8.5%] | 40.3 | 94.2% [93.3%, 95.0%] | 15.5% [14.8%, 16.0%] | 18.1% [17.6%, 18.5%] | 27.4% | 14.9% [14.8%, 15.0%] | 6.6% [6.4%, 6.8%] | 4.7% [3.9%, 5.7%] | 0.0% | 0.0% | -0.91 [-2.33, +0.20] |
| Oracle 24 h (refuse orders whose leg R0 liquidates within 24 h), matched to g1_q0.1 | 0.096 | 82.0% [80.7%, 83.5%] | 33.4 | 78.1% [73.8%, 82.7%] | 7.1% [6.8%, 7.5%] | 10.9% [10.6%, 11.2%] | 9.0% | 14.9% [13.7%, 16.1%] | 11.7% [8.5%, 14.2%] | 1.6% [1.1%, 2.5%] | 0.0% | 0.0% | +9.40 [+6.86, +12.62] |
| Oracle episode (refuse orders whose leg R0 liquidates later in the episode), matched to g1_q0.1 | 0.146 | 72.7% [71.9%, 73.5%] | 29.4 | 68.8% [62.0%, 75.6%] | 11.9% [11.4%, 12.3%] | 14.6% [14.2%, 14.9%] | 22.1% | 14.9% [13.9%, 15.9%] | 10.9% [8.1%, 13.2%] | 7.7% [5.4%, 10.8%] | 0.0% | 0.0% | +13.34 [+9.66, +18.70] |
| Chance cuts matched to g1_q0.22 | 0.412 | 22.7% [22.0%, 23.3%] | 35.9 | 83.9% [81.8%, 86.2%] | 12.6% [11.9%, 13.1%] | 16.1% [15.6%, 16.4%] | 27.5% | 33.4% [33.3%, 33.5%] | 19.4% [19.0%, 19.8%] | 17.9% [15.3%, 20.6%] | 0.0% | 0.0% | -3.50 [-6.87, -0.50] |
| Oracle 24 h (refuse orders whose leg R0 liquidates within 24 h), matched to g1_q0.22 | 0.094 | 82.4% [81.1%, 83.9%] | 33.4 | 78.0% [73.7%, 82.7%] | 6.9% [6.6%, 7.3%] | 10.8% [10.5%, 11.1%] | 8.2% | 15.0% [13.7%, 16.2%] | 11.7% [8.5%, 14.2%] | 1.6% [1.1%, 2.5%] | 0.0% | 0.0% | +9.41 [+6.88, +12.63] |
| Oracle episode (refuse orders whose leg R0 liquidates later in the episode), matched to g1_q0.22 | 0.000 | 100.0% [100.0%, 100.0%] | 25.8 | 60.4% [52.6%, 68.4%] | 2.2% [1.9%, 2.4%] | 6.3% [6.1%, 6.5%] | 0.0% | 19.2% [17.9%, 20.5%] | 13.9% [10.5%, 16.8%] | 10.1% [7.2%, 14.1%] | 0.0% | 0.0% | +16.84 [+12.31, +22.76] |
| Chance cuts matched to g1_q0.3 | 0.350 | 34.3% [33.6%, 35.1%] | 31.3 | 73.3% [71.2%, 75.9%] | 9.6% [9.1%, 10.0%] | 14.2% [13.8%, 14.6%] | 27.2% | 47.2% [47.1%, 47.4%] | 30.4% [29.6%, 31.3%] | 27.6% [24.3%, 31.1%] | 0.0% | 0.0% | -2.46 [-6.54, +1.01] |
| Oracle 24 h (refuse orders whose leg R0 liquidates within 24 h), matched to g1_q0.3 | 0.094 | 82.4% [81.1%, 83.9%] | 33.4 | 78.0% [73.7%, 82.7%] | 6.9% [6.6%, 7.3%] | 10.8% [10.5%, 11.1%] | 8.2% | 15.0% [13.7%, 16.2%] | 11.7% [8.5%, 14.2%] | 1.6% [1.1%, 2.5%] | 0.0% | 0.0% | +9.41 [+6.88, +12.63] |
| Oracle episode (refuse orders whose leg R0 liquidates later in the episode), matched to g1_q0.3 | 0.000 | 100.0% [100.0%, 100.0%] | 25.8 | 60.4% [52.6%, 68.4%] | 2.2% [1.9%, 2.4%] | 6.3% [6.1%, 6.5%] | 0.0% | 19.2% [17.9%, 20.5%] | 13.9% [10.5%, 16.8%] | 10.1% [7.2%, 14.1%] | 0.0% | 0.0% | +16.84 [+12.31, +22.76] |

R0 on the test quarter: 19,421 episodes, 9,176 traders; collateral destroyed $42.77M [33.97, 54.13] of $537.2M posted; 0.5334 venue liquidations per episode, 27.2% of episodes with one, 16.7% losing >= 50%, mean share destroyed 19.0%; net PnL $7.81M.

### 4.3 Headline: paired differences at three interference levels

| Level | Comparison | Matched on | Liq. avoided diff | Destroyed (% of R0) diff | Episodes losing >= 50% diff |
|---|---|---|---|---|---|
| g1_q0.1 (14.9% cut) | G1 - leg cap | orders cut 14.9% | +3.3 [+2.1, +4.7]* [+2.3, +4.5] | +0.6 [-0.3, +2.0]* [-0.3, +1.6] | -1.1 [-1.4, -0.8]* [-1.3, -0.9] |
| g1_q0.1 (14.9% cut) | G1 - leg cap | notional clipped 3.2% | +8.4 [+6.5, +10.2]* [+6.7, +9.8] | +0.1 [-0.6, +1.3]* [-0.6, +1.2] | -1.7 [-2.0, -1.4]* [-2.0, -1.4] |
| g1_q0.1 (14.9% cut) | G1 - G2 (logistic A) | orders cut 14.9% | +6.5 [+5.3, +7.7]* [+5.4, +7.3] | -0.1 [-0.8, +0.6] [-0.9, +0.5]* | -1.1 [-1.4, -0.9]* [-1.4, -0.9] |
| g1_q0.1 (14.9% cut) | G1 - G2 (logistic A) | notional clipped 3.2% | +5.0 [+1.9, +8.4]* [+2.5, +7.1] | -0.1 [-0.8, +0.7]* [-0.9, +0.6] | -1.0 [-1.4, -0.6]* [-1.3, -0.6] |
| g1_q0.1 (14.9% cut) | G1 - G3 (formula) | orders cut 14.9% | +2.8 [+1.9, +3.5]* [+1.9, +3.5] | +1.0 [+0.2, +2.3]* [+0.3, +2.0] | -1.1 [-1.3, -0.9] [-1.3, -0.9]* |
| g1_q0.1 (14.9% cut) | G1 - G3 (formula) | notional clipped 3.2% | +10.5 [+8.8, +12.1] [+8.7, +12.1]* | +0.3 [-0.4, +1.5]* [-0.5, +1.4] | -2.0 [-2.4, -1.7] [-2.4, -1.7]* |
| g1_q0.1 (14.9% cut) | G1 + monitor - (cap + monitor) | orders cut 12.9% | +0.9 [+0.5, +1.2]* [+0.6, +1.3] | +0.2 [+0.1, +0.4] [+0.0, +0.4]* | -0.2 [-0.3, -0.1]* [-0.3, -0.1] |
| g1_q0.1 (14.9% cut) | G1 + monitor - (cap + monitor) | notional clipped 2.7% | +2.1 [+1.6, +2.6] [+1.5, +2.8]* | -0.1 [-0.2, -0.0] [-0.2, -0.0]* | -0.4 [-0.5, -0.3] [-0.5, -0.2]* |
| g1_q0.1 (14.9% cut) | G1 + monitor - (G2 + monitor) | orders cut 12.9% | +0.1 [-0.2, +0.4]* [-0.2, +0.3] | +0.1 [-0.0, +0.3] [-0.1, +0.3]* | -0.1 [-0.2, +0.0]* [-0.2, -0.0] |
| g1_q0.1 (14.9% cut) | G1 + monitor - (G3 + monitor) | orders cut 12.9% | -0.6 [-0.8, -0.3]* [-0.8, -0.3] | +0.5 [+0.3, +0.8]* [+0.3, +0.8] | -0.1 [-0.1, +0.0]* [-0.1, +0.0] |
| g1_q0.1 (14.9% cut) | G1 - chance | orders cut (same rate) | +12.3 [+10.9, +13.9] [+10.9, +14.2]* | +5.7 [+4.6, +7.0] [+4.5, +6.9]* | -1.5 [-1.8, -1.2] [-1.8, -1.1]* |
| g1_q0.22 (33.5% cut) | G1 - leg cap | orders cut 33.5% | +2.4 [+1.0, +3.7] [+1.0, +3.7]* | +2.7 [+1.0, +4.4] [+1.0, +4.6]* | -0.8 [-1.0, -0.5] [-1.2, -0.5]* |
| g1_q0.22 (33.5% cut) | G1 - leg cap | notional clipped 13.5% | +12.8 [+10.4, +15.2] [+10.0, +15.5]* | +0.0 [-1.3, +1.7]* [-1.1, +1.7] | -2.4 [-2.9, -1.9] [-3.0, -1.9]* |
| g1_q0.22 (33.5% cut) | G1 - G2 (logistic A) | orders cut 33.5% | +8.3 [+6.8, +9.4]* [+7.2, +9.5] | +0.1 [-1.0, +1.2]* [-1.1, +1.1] | -1.6 [-1.9, -1.3] [-1.9, -1.3]* |
| g1_q0.22 (33.5% cut) | G1 - G2 (logistic A) | notional clipped 13.5% | +8.3 [+5.4, +11.2]* [+5.6, +10.7] | +0.2 [-0.9, +1.1] [-0.9, +1.2]* | -1.6 [-2.1, -1.1]* [-2.0, -1.1] |
| g1_q0.22 (33.5% cut) | G1 - G3 (formula) | orders cut 33.5% | +1.9 [+0.8, +3.0]* [+0.9, +3.1] | +3.6 [+2.0, +5.1] [+2.1, +5.3]* | -0.9 [-1.1, -0.6] [-1.2, -0.6]* |
| g1_q0.22 (33.5% cut) | G1 - G3 (formula) | notional clipped 13.5% | +14.6 [+11.6, +17.8]* [+11.8, +17.4] | +0.4 [-1.0, +2.1]* [-1.0, +1.8] | -2.8 [-3.5, -2.3]* [-3.3, -2.3] |
| g1_q0.22 (33.5% cut) | G1 + monitor - (cap + monitor) | orders cut 30.0% | +0.2 [+0.1, +0.4]* [+0.1, +0.4] | +0.5 [+0.2, +0.8]* [+0.3, +0.8] | -0.2 [-0.3, -0.1] [-0.3, -0.1]* |
| g1_q0.22 (33.5% cut) | G1 + monitor - (cap + monitor) | notional clipped 12.2% | +0.6 [+0.5, +0.9]* [+0.5, +0.8] | -0.3 [-0.5, -0.1]* [-0.5, -0.1] | -0.3 [-0.4, -0.2] [-0.5, -0.2]* |
| g1_q0.22 (33.5% cut) | G1 + monitor - (G2 + monitor) | orders cut 30.0% | +0.2 [+0.0, +0.3]* [+0.0, +0.3] | +0.4 [-0.2, +1.2]* [-0.1, +1.1] | -0.1 [-0.1, +0.0] [-0.2, +0.0]* |
| g1_q0.22 (33.5% cut) | G1 + monitor - (G3 + monitor) | orders cut 30.0% | -0.1 [-0.2, +0.1]* [-0.2, +0.1] | +1.3 [+0.8, +1.9]* [+1.0, +1.8] | +0.0 [-0.0, +0.1] [-0.0, +0.2]* |
| g1_q0.22 (33.5% cut) | G1 - chance | orders cut (same rate) | +28.0 [+25.9, +29.8] [+25.6, +31.0]* | +11.6 [+9.5, +13.7] [+8.8, +13.8]* | -2.9 [-3.2, -2.5] [-3.3, -2.4]* |
| g1_q0.3 (47.2% cut) | G1 - leg cap | orders cut 47.2% | +1.0 [-0.6, +2.7]* [-0.6, +2.6] | +1.9 [+0.5, +3.8] [+0.4, +4.0]* | -0.4 [-0.7, -0.2] [-0.8, +0.0]* |
| g1_q0.3 (47.2% cut) | G1 - leg cap | notional clipped 27.2% | +4.8 [+2.9, +6.6] [+2.7, +7.0]* | +0.3 [-1.3, +2.2] [-1.3, +2.4]* | -0.9 [-1.2, -0.6] [-1.4, -0.3]* |
| g1_q0.3 (47.2% cut) | G1 - G2 (logistic A) | orders cut 47.2% | +6.2 [+5.0, +7.3]* [+5.2, +7.3] | -0.1 [-1.6, +1.6]* [-1.5, +1.2] | -1.3 [-1.5, -1.0]* [-1.5, -1.0] |
| g1_q0.3 (47.2% cut) | G1 - G2 (logistic A) | notional clipped 27.2% | +3.5 [+1.3, +6.2]* [+1.7, +5.4] | +1.1 [-0.6, +2.7]* [-0.3, +2.7] | -0.8 [-1.3, -0.4]* [-1.1, -0.4] |
| g1_q0.3 (47.2% cut) | G1 - G3 (formula) | orders cut 47.2% | +1.2 [+0.2, +2.5] [+0.0, +2.7]* | +3.9 [+2.3, +6.1]* [+2.6, +5.6] | -0.5 [-0.8, -0.2] [-0.8, -0.1]* |
| g1_q0.3 (47.2% cut) | G1 - G3 (formula) | notional clipped 27.2% | +8.1 [+5.6, +10.8]* [+6.0, +10.0] | +0.7 [-0.5, +1.9]* [-0.3, +1.7] | -1.6 [-2.1, -1.1]* [-2.0, -1.2] |
| g1_q0.3 (47.2% cut) | G1 + monitor - (cap + monitor) | orders cut 45.0% | +1.0 [+0.7, +1.3] [+0.7, +1.4]* | -0.6 [-1.0, -0.0] [-1.2, +0.0]* | -0.6 [-0.7, -0.4] [-0.8, -0.3]* |
| g1_q0.3 (47.2% cut) | G1 + monitor - (cap + monitor) | notional clipped 25.9% | +1.3 [+0.9, +1.6] [+0.9, +1.8]* | -1.5 [-1.9, -0.9]* [-1.9, -1.1] | -0.7 [-0.9, -0.6] [-1.0, -0.4]* |
| g1_q0.3 (47.2% cut) | G1 + monitor - (G2 + monitor) | orders cut 45.0% | +0.5 [+0.2, +0.8]* [+0.3, +0.8] | +0.1 [-0.9, +1.1]* [-0.7, +1.0] | -0.3 [-0.4, -0.1] [-0.5, -0.1]* |
| g1_q0.3 (47.2% cut) | G1 + monitor - (G3 + monitor) | orders cut 45.0% | +0.0 [-0.2, +0.2]* [-0.2, +0.2] | +2.8 [+1.8, +3.9]* [+1.9, +3.7] | +0.0 [-0.1, +0.2] [-0.3, +0.4]* |
| g1_q0.3 (47.2% cut) | G1 - chance | orders cut (same rate) | +35.6 [+33.7, +37.3] [+33.4, +38.1]* | +13.8 [+10.2, +17.6] [+9.4, +16.9]* | -2.8 [-3.2, -2.4] [-3.4, -2.2]* |

### 4.4 Gates against the leg-cap frontier, at every threshold

**Matched on orders cut** (each gate arm against the leg-cap frontier interpolated at its own orders cut):

| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |
|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | cap | orders cut | 4.1% | 4.4% / 3.6% / +0.9 [+0.3, +1.4] [+0.4, +1.5] | +0.0 [-0.1, +0.2] [-0.1, +0.2] | -0.3 [-0.5, -0.2] [-0.5, -0.2] |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | cap | orders cut | 9.1% | 11.3% / 7.9% / +3.4 [+2.7, +4.4] [+2.6, +4.4] | +0.4 [-0.2, +1.7] [-0.2, +1.5] | -0.9 [-1.1, -0.7] [-1.1, -0.7] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | cap | orders cut | 14.9% | 20.4% / 17.1% / +3.3 [+2.1, +4.7] [+2.3, +4.5] | +0.6 [-0.3, +2.0] [-0.3, +1.6] | -1.1 [-1.4, -0.8] [-1.3, -0.9] |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | cap | orders cut | 22.4% | 33.1% / 30.9% / +2.2 [+0.9, +3.5] [+0.9, +3.4] | +1.3 [+0.2, +2.6] [+0.3, +2.5] | -0.9 [-1.2, -0.6] [-1.2, -0.6] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | cap | orders cut | 33.5% | 50.8% / 48.4% / +2.4 [+1.0, +3.7] [+1.0, +3.7] | +2.7 [+1.0, +4.4] [+1.0, +4.6] | -0.8 [-1.0, -0.5] [-1.2, -0.5] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | cap | orders cut | 47.2% | 69.9% / 68.8% / +1.0 [-0.6, +2.7] [-0.6, +2.6] | +1.9 [+0.5, +3.8] [+0.4, +4.0] | -0.4 [-0.7, -0.2] [-0.8, +0.0] |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | cap | orders cut | 65.8% | 88.9% / 88.9% / +0.0 [-0.8, +0.8] [-1.0, +1.1] | +2.1 [+0.5, +4.2] [+0.3, +4.2] | -0.3 [-0.5, -0.1] [-0.8, +0.1] |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | cap | orders cut | 79.3% | 95.9% / 97.0% / -1.1 [-1.4, -0.7] [-1.4, -0.7] | +2.4 [-0.2, +5.2] [-0.7, +5.1] | +0.1 [-0.1, +0.2] [-0.1, +0.3] |
| G2 gate, logistic A, p <= 0.4755 (train cut 3%) | cap | orders cut | 7.8% | 5.1% / 6.7% / -1.6 [-2.7, -0.6] [-2.6, -0.7] | -0.0 [-0.5, +0.4] [-0.4, +0.4] | -0.0 [-0.1, +0.1] [-0.2, +0.2] |
| G2 gate, logistic A, p <= 0.3951 (train cut 6%) | cap | orders cut | 13.0% | 11.4% / 13.0% / -1.6 [-3.6, +0.1] [-2.9, -0.2] | +0.5 [-0.7, +1.9] [-0.6, +1.9] | -0.2 [-0.4, +0.1] [-0.4, +0.0] |
| G2 gate, logistic A, p <= 0.3058 (train cut 10%) | cap | orders cut | 20.5% | 21.5% / 27.8% / -6.4 [-8.0, -4.7] [-7.7, -5.0] | +1.8 [-0.1, +4.5] [+0.1, +4.4] | +0.5 [+0.3, +0.8] [+0.3, +0.7] |
| G2 gate, logistic A, p <= 0.2163 (train cut 15%) | cap | orders cut | 29.2% | 35.4% / 41.7% / -6.3 [-8.1, -4.6] [-7.9, -4.9] | +3.2 [+1.4, +5.4] [+1.2, +5.8] | +0.8 [+0.5, +1.0] [+0.5, +1.1] |
| G2 gate, logistic A, p <= 0.1179 (train cut 22%) | cap | orders cut | 42.2% | 56.7% / 60.4% / -3.6 [-5.2, -2.0] [-5.2, -2.2] | +1.9 [-0.3, +3.8] [+0.1, +4.4] | +0.8 [+0.5, +1.0] [+0.4, +1.2] |
| G2 gate, logistic A, p <= 0.0587 (train cut 30%) | cap | orders cut | 54.2% | 73.3% / 79.2% / -5.8 [-6.9, -4.4] [-7.2, -4.4] | +3.5 [+1.1, +5.7] [+1.4, +6.1] | +1.0 [+0.7, +1.2] [+0.6, +1.3] |
| G2 gate, logistic A, p <= 0.0105 (train cut 45%) | cap | orders cut | 71.5% | 90.4% / 93.0% / -2.6 [-3.3, -1.8] [-3.5, -1.9] | +1.0 [-1.1, +3.4] [-1.1, +3.0] | +0.4 [+0.2, +0.6] [+0.1, +0.7] |
| G2 gate, logistic A, p <= 0.0018 (train cut 60%) | cap | orders_cut | 86.7% | outside the cap frontier's range | | |
| G3 gate, first-passage formula, log p <= -0.10 (p <= 0.91) (train cut 3%) | cap | orders cut | 4.3% | 3.7% / 3.7% / -0.1 [-0.4, +0.4] [-0.5, +0.3] | -0.0 [-0.2, +0.1] [-0.2, +0.1] | +0.1 [-0.0, +0.2] [-0.0, +0.2] |
| G3 gate, first-passage formula, log p <= -0.15 (p <= 0.86) (train cut 6%) | cap | orders cut | 8.8% | 8.5% / 7.6% / +1.0 [+0.4, +1.7] [+0.1, +1.8] | -0.2 [-0.6, +0.0] [-0.5, +0.1] | +0.1 [-0.1, +0.2] [-0.1, +0.2] |
| G3 gate, first-passage formula, log p <= -0.25 (p <= 0.78) (train cut 10%) | cap | orders cut | 15.3% | 18.2% / 17.8% / +0.3 [-0.7, +1.4] [-0.8, +1.3] | -0.5 [-0.9, -0.0] [-0.8, -0.1] | -0.0 [-0.2, +0.2] [-0.2, +0.2] |
| G3 gate, first-passage formula, log p <= -0.44 (p <= 0.64) (train cut 15%) | cap | orders cut | 23.5% | 32.1% / 32.6% / -0.6 [-1.7, +0.4] [-1.9, +0.6] | -0.6 [-1.4, +0.1] [-1.3, +0.0] | +0.2 [-0.0, +0.4] [-0.1, +0.5] |
| G3 gate, first-passage formula, log p <= -0.88 (p <= 0.41) (train cut 22%) | cap | orders cut | 34.7% | 50.9% / 50.1% / +0.9 [-0.3, +2.0] [-0.7, +2.4] | -0.9 [-1.9, +0.2] [-1.7, +0.0] | +0.1 [-0.1, +0.3] [-0.4, +0.5] |
| G3 gate, first-passage formula, log p <= -1.91 (p <= 0.15) (train cut 30%) | cap | orders cut | 47.9% | 69.6% / 70.2% / -0.6 [-2.2, +1.5] [-2.2, +1.1] | -1.9 [-4.8, +0.4] [-3.8, +0.7] | +0.1 [-0.2, +0.4] [-0.5, +0.6] |
| G3 gate, first-passage formula, log p <= -7.19 (p <= 0.00075) (train cut 45%) | cap | orders cut | 68.6% | 89.2% / 90.9% / -1.7 [-2.5, -0.9] [-2.7, -0.8] | -2.1 [-3.9, -0.1] [-3.7, -0.5] | +0.3 [+0.1, +0.5] [-0.1, +0.7] |
| G3 gate, first-passage formula, log p <= -25.64 (p <= 7.4e-12) (train cut 60%) | cap | orders_cut | 82.4% | outside the cap frontier's range | | |

**Matched on notional clipped:**

| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |
|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | cap | notional clipped | 0.4% | 4.4% / 1.6% / +2.9 [+2.1, +3.6] [+2.1, +3.7] | +0.0 [-0.1, +0.2] [-0.0, +0.2] | -0.5 [-0.6, -0.4] [-0.7, -0.4] |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | cap | notional clipped | 1.5% | 11.3% / 5.9% / +5.4 [+3.7, +6.9] [+3.8, +6.8] | +0.4 [-0.2, +1.7] [-0.2, +1.4] | -1.1 [-1.3, -0.9] [-1.3, -0.8] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | cap | notional clipped | 3.2% | 20.4% / 12.0% / +8.4 [+6.5, +10.2] [+6.7, +9.8] | +0.1 [-0.6, +1.3] [-0.6, +1.2] | -1.7 [-2.0, -1.4] [-2.0, -1.4] |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | cap | notional clipped | 6.4% | 33.1% / 20.9% / +12.2 [+9.7, +14.5] [+9.5, +14.7] | -0.6 [-1.7, +0.9] [-1.5, +0.7] | -2.4 [-2.7, -2.0] [-2.8, -1.8] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | cap | notional clipped | 13.5% | 50.8% / 37.9% / +12.8 [+10.4, +15.2] [+10.0, +15.5] | +0.0 [-1.3, +1.7] [-1.1, +1.7] | -2.4 [-2.9, -1.9] [-3.0, -1.9] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | cap | notional clipped | 27.2% | 69.9% / 65.1% / +4.8 [+2.9, +6.6] [+2.7, +7.0] | +0.3 [-1.3, +2.2] [-1.3, +2.4] | -0.9 [-1.2, -0.6] [-1.4, -0.3] |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | cap | notional clipped | 46.0% | 88.9% / 87.4% / +1.5 [+0.2, +3.0] [-0.4, +3.1] | +0.2 [-1.3, +1.7] [-1.6, +1.9] | -0.6 [-0.9, -0.3] [-1.1, -0.0] |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | cap | notional clipped | 62.4% | 95.9% / 96.5% / -0.6 [-1.0, -0.1] [-1.1, -0.1] | -0.9 [-3.1, +1.5] [-3.4, +1.6] | -0.2 [-0.5, -0.0] [-0.5, +0.1] |
| G2 gate, logistic A, p <= 0.4755 (train cut 3%) | cap | notional clipped | 0.9% | 5.1% / 3.7% / +1.4 [-0.3, +2.9] [+0.2, +2.7] | -0.0 [-0.4, +0.3] [-0.4, +0.3] | -0.3 [-0.4, -0.1] [-0.4, -0.1] |
| G2 gate, logistic A, p <= 0.3951 (train cut 6%) | cap | notional clipped | 2.1% | 11.4% / 8.5% / +2.8 [+0.1, +5.3] [+0.9, +4.9] | +0.2 [-0.9, +1.7] [-0.8, +1.6] | -0.6 [-0.9, -0.3] [-0.9, -0.4] |
| G2 gate, logistic A, p <= 0.3058 (train cut 10%) | cap | notional clipped | 4.8% | 21.5% / 16.4% / +5.0 [+2.8, +7.1] [+3.2, +6.7] | +0.3 [-1.6, +2.9] [-1.4, +2.9] | -0.9 [-1.2, -0.6] [-1.2, -0.6] |
| G2 gate, logistic A, p <= 0.2163 (train cut 15%) | cap | notional clipped | 10.0% | 35.4% / 29.7% / +5.6 [+3.1, +7.9] [+3.5, +7.5] | +0.4 [-1.6, +2.9] [-1.3, +3.1] | -1.1 [-1.5, -0.7] [-1.6, -0.7] |
| G2 gate, logistic A, p <= 0.1179 (train cut 22%) | cap | notional clipped | 20.6% | 56.7% / 52.8% / +3.9 [+0.8, +6.4] [+1.9, +6.1] | -0.8 [-2.6, +1.4] [-2.5, +1.9] | -0.5 [-0.9, +0.0] [-1.0, -0.0] |
| G2 gate, logistic A, p <= 0.0587 (train cut 30%) | cap | notional clipped | 32.0% | 73.3% / 73.9% / -0.5 [-3.5, +2.2] [-3.3, +2.6] | -0.4 [-2.7, +2.3] [-2.8, +2.6] | -0.1 [-0.5, +0.4] [-0.6, +0.5] |
| G2 gate, logistic A, p <= 0.0105 (train cut 45%) | cap | notional clipped | 52.9% | 90.4% / 92.4% / -2.1 [-3.1, -1.0] [-3.2, -1.1] | +0.2 [-1.7, +2.6] [-1.6, +1.6] | +0.3 [+0.1, +0.6] [-0.1, +0.7] |
| G2 gate, logistic A, p <= 0.0018 (train cut 60%) | cap | notional_clipped | 68.9% | outside the cap frontier's range | | |
| G3 gate, first-passage formula, log p <= -0.10 (p <= 0.91) (train cut 3%) | cap | notional clipped | 1.1% | 3.7% / 4.5% / -0.8 [-2.2, +0.4] [-2.1, +0.2] | -0.0 [-0.2, +0.1] [-0.2, +0.1] | +0.1 [-0.0, +0.3] [-0.0, +0.3] |
| G3 gate, first-passage formula, log p <= -0.15 (p <= 0.86) (train cut 6%) | cap | notional clipped | 2.7% | 8.5% / 10.6% / -2.1 [-3.6, -0.4] [-3.4, -0.5] | -0.2 [-0.6, +0.2] [-0.5, +0.2] | +0.3 [+0.1, +0.6] [+0.1, +0.6] |
| G3 gate, first-passage formula, log p <= -0.25 (p <= 0.78) (train cut 10%) | cap | notional clipped | 6.1% | 18.2% / 20.0% / -1.9 [-4.1, +0.4] [-4.4, +0.2] | -0.3 [-0.8, +0.2] [-0.7, +0.1] | +0.3 [-0.1, +0.5] [-0.0, +0.6] |
| G3 gate, first-passage formula, log p <= -0.44 (p <= 0.64) (train cut 15%) | cap | notional clipped | 11.6% | 32.1% / 33.4% / -1.4 [-4.2, +1.3] [-4.3, +1.0] | -0.4 [-1.5, +0.4] [-1.3, +0.5] | +0.3 [-0.1, +0.8] [-0.2, +0.9] |
| G3 gate, first-passage formula, log p <= -0.88 (p <= 0.41) (train cut 22%) | cap | notional clipped | 20.5% | 50.9% / 52.7% / -1.8 [-4.1, +0.7] [-4.6, +0.8] | +0.1 [-1.2, +1.5] [-0.9, +1.4] | +0.5 [+0.1, +0.9] [-0.1, +1.1] |
| G3 gate, first-passage formula, log p <= -1.91 (p <= 0.15) (train cut 30%) | cap | notional clipped | 32.0% | 69.6% / 73.9% / -4.3 [-7.4, -0.9] [-7.4, -1.4] | -0.3 [-2.6, +2.2] [-2.5, +2.6] | +0.6 [+0.1, +1.1] [-0.1, +1.3] |
| G3 gate, first-passage formula, log p <= -7.19 (p <= 0.00075) (train cut 45%) | cap | notional clipped | 53.6% | 89.2% / 92.9% / -3.7 [-4.9, -2.6] [-4.9, -2.6] | +0.5 [-1.3, +3.0] [-1.2, +2.1] | +0.6 [+0.4, +0.9] [+0.2, +1.0] |
| G3 gate, first-passage formula, log p <= -25.64 (p <= 7.4e-12) (train cut 60%) | cap | notional_clipped | 71.4% | outside the cap frontier's range | | |

### 4.5 G1 against G2 and G3, at every threshold

**Matched on orders cut** (the G2 and G3 frontiers interpolated at G1's orders cut; the last rows compare G2 with G3):

| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |
|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | g2 | orders cut | 4.1% | 4.4% / 2.7% / +1.7 [+1.2, +2.2] [+1.2, +2.2] | +0.1 [-0.1, +0.2] [-0.1, +0.2] | -0.3 [-0.5, -0.2] [-0.5, -0.2] |
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | g3 | orders cut | 4.1% | 4.4% / 3.5% / +0.9 [+0.4, +1.4] [+0.4, +1.4] | +0.1 [-0.0, +0.2] [-0.0, +0.2] | -0.4 [-0.5, -0.3] [-0.6, -0.3] |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | g2 | orders cut | 9.1% | 11.3% / 6.7% / +4.6 [+3.6, +5.6] [+3.8, +5.4] | +0.4 [-0.2, +1.3] [-0.2, +1.1] | -0.8 [-1.0, -0.6] [-1.0, -0.6] |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | g3 | orders cut | 9.1% | 11.3% / 9.1% / +2.2 [+1.4, +2.9] [+1.6, +2.9] | +0.7 [+0.0, +1.9] [+0.0, +1.7] | -0.9 [-1.1, -0.7] [-1.1, -0.7] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | g2 | orders cut | 14.9% | 20.4% / 13.9% / +6.5 [+5.3, +7.7] [+5.4, +7.3] | -0.1 [-0.8, +0.6] [-0.9, +0.5] | -1.1 [-1.4, -0.9] [-1.4, -0.9] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | g3 | orders cut | 14.9% | 20.4% / 17.6% / +2.8 [+1.9, +3.5] [+1.9, +3.5] | +1.0 [+0.2, +2.3] [+0.3, +2.0] | -1.1 [-1.3, -0.9] [-1.3, -0.9] |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | g2 | orders cut | 22.4% | 33.1% / 24.6% / +8.5 [+6.8, +9.8] [+7.3, +9.5] | -0.8 [-2.2, +0.3] [-2.5, +0.4] | -1.5 [-1.7, -1.2] [-1.8, -1.2] |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | g3 | orders cut | 22.4% | 33.1% / 30.3% / +2.8 [+1.7, +3.9] [+1.9, +3.8] | +2.0 [+0.7, +3.2] [+0.9, +3.4] | -1.1 [-1.3, -0.8] [-1.3, -0.8] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | g2 | orders cut | 33.5% | 50.8% / 42.4% / +8.3 [+6.8, +9.4] [+7.2, +9.5] | +0.1 [-1.0, +1.2] [-1.1, +1.1] | -1.6 [-1.9, -1.3] [-1.9, -1.3] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | g3 | orders cut | 33.5% | 50.8% / 48.8% / +1.9 [+0.8, +3.0] [+0.9, +3.1] | +3.6 [+2.0, +5.1] [+2.1, +5.3] | -0.9 [-1.1, -0.6] [-1.2, -0.6] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | g2 | orders cut | 47.2% | 69.9% / 63.7% / +6.2 [+5.0, +7.3] [+5.2, +7.3] | -0.1 [-1.6, +1.6] [-1.5, +1.2] | -1.3 [-1.5, -1.0] [-1.5, -1.0] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | g3 | orders cut | 47.2% | 69.9% / 68.6% / +1.2 [+0.2, +2.5] [+0.0, +2.7] | +3.9 [+2.3, +6.1] [+2.6, +5.6] | -0.5 [-0.8, -0.2] [-0.8, -0.1] |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | g2 | orders cut | 65.8% | 88.9% / 84.7% / +4.2 [+3.5, +5.0] [+3.3, +4.9] | +0.3 [-1.2, +1.8] [-0.9, +1.6] | -1.2 [-1.3, -1.0] [-1.5, -0.9] |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | g3 | orders cut | 65.8% | 88.9% / 86.5% / +2.4 [+1.6, +3.1] [+1.4, +3.2] | +4.2 [+2.9, +5.6] [+2.9, +6.0] | -0.8 [-1.0, -0.6] [-1.1, -0.5] |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | g2 | orders cut | 79.3% | 95.9% / 93.6% / +2.3 [+1.9, +2.7] [+1.7, +2.8] | -1.4 [-2.6, +0.3] [-3.0, -0.1] | -0.7 [-0.8, -0.5] [-0.8, -0.5] |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | g3 | orders cut | 79.3% | 95.9% / 95.0% / +0.9 [+0.5, +1.3] [+0.3, +1.4] | +5.1 [+3.2, +7.1] [+3.0, +6.8] | -0.4 [-0.5, -0.3] [-0.6, -0.2] |
| G2 gate, logistic A, p <= 0.4755 (train cut 3%) | g3 | orders cut | 7.8% | 5.1% / 7.4% / -2.4 [-3.3, -1.5] [-2.9, -1.8] | +0.2 [-0.2, +0.5] [-0.2, +0.4] | -0.1 [-0.2, +0.0] [-0.2, +0.0] |
| G2 gate, logistic A, p <= 0.3951 (train cut 6%) | g3 | orders cut | 13.0% | 11.4% / 14.8% / -3.4 [-4.6, -2.3] [-4.0, -2.8] | +1.0 [-0.0, +2.5] [+0.0, +2.3] | -0.0 [-0.2, +0.2] [-0.2, +0.2] |
| G2 gate, logistic A, p <= 0.3058 (train cut 10%) | g3 | orders cut | 20.5% | 21.5% / 27.0% / -5.6 [-6.9, -4.1] [-6.3, -4.7] | +2.5 [+0.6, +4.9] [+0.9, +5.1] | +0.4 [+0.2, +0.6] [+0.2, +0.6] |
| G2 gate, logistic A, p <= 0.2163 (train cut 15%) | g3 | orders cut | 29.2% | 35.4% / 41.6% / -6.2 [-7.7, -4.7] [-7.2, -5.1] | +4.1 [+2.2, +6.3] [+2.2, +6.6] | +0.6 [+0.4, +0.8] [+0.3, +0.9] |
| G2 gate, logistic A, p <= 0.1179 (train cut 22%) | g3 | orders cut | 42.2% | 56.7% / 61.5% / -4.8 [-6.1, -3.4] [-5.9, -3.6] | +4.0 [+2.8, +5.1] [+2.8, +5.2] | +0.8 [+0.5, +1.0] [+0.5, +1.1] |
| G2 gate, logistic A, p <= 0.0587 (train cut 30%) | g3 | orders cut | 54.2% | 73.3% / 75.6% / -2.2 [-3.3, -1.2] [-3.2, -1.5] | +5.7 [+4.5, +6.8] [+4.3, +7.2] | +0.5 [+0.3, +0.7] [+0.2, +0.8] |
| G2 gate, logistic A, p <= 0.0105 (train cut 45%) | g3 | orders cut | 71.5% | 90.4% / 90.8% / -0.4 [-0.8, -0.0] [-0.9, -0.1] | +4.9 [+3.7, +6.0] [+3.8, +5.7] | +0.2 [+0.1, +0.3] [+0.1, +0.3] |
| G2 gate, logistic A, p <= 0.0018 (train cut 60%) | g3 | orders_cut | 86.7% | outside the g3 frontier's range | | |

**Matched on notional clipped:**

| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |
|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | g2 | notional clipped | 0.4% | 4.4% / 2.2% / +2.3 [+1.0, +3.1] [+1.3, +3.0] | +0.1 [-0.1, +0.2] [-0.1, +0.2] | -0.4 [-0.5, -0.2] [-0.5, -0.2] |
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | g3 | notional clipped | 0.4% | 4.4% / 1.3% / +3.1 [+2.4, +3.8] [+2.4, +3.9] | +0.1 [-0.0, +0.2] [-0.0, +0.2] | -0.5 [-0.7, -0.4] [-0.7, -0.4] |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | g2 | notional clipped | 1.5% | 11.3% / 8.0% / +3.4 [+0.6, +5.7] [+0.8, +5.1] | +0.3 [-0.2, +1.1] [-0.2, +1.0] | -0.6 [-1.0, -0.3] [-0.9, -0.3] |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | g3 | notional clipped | 1.5% | 11.3% / 4.7% / +6.6 [+5.2, +8.0] [+5.4, +7.8] | +0.5 [-0.1, +1.6] [-0.1, +1.5] | -1.2 [-1.5, -1.0] [-1.5, -1.1] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | g2 | notional clipped | 3.2% | 20.4% / 15.4% / +5.0 [+1.9, +8.4] [+2.5, +7.1] | -0.1 [-0.8, +0.7] [-0.9, +0.6] | -1.0 [-1.4, -0.6] [-1.3, -0.6] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | g3 | notional clipped | 3.2% | 20.4% / 9.9% / +10.5 [+8.8, +12.1] [+8.7, +12.1] | +0.3 [-0.4, +1.5] [-0.5, +1.4] | -2.0 [-2.4, -1.7] [-2.4, -1.7] |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | g2 | notional clipped | 6.4% | 33.1% / 25.7% / +7.4 [+4.4, +10.3] [+5.0, +10.0] | -0.6 [-2.1, +0.4] [-2.1, +0.4] | -1.3 [-1.8, -0.8] [-1.7, -0.9] |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | g3 | notional clipped | 6.4% | 33.1% / 18.9% / +14.2 [+11.9, +16.4] [+12.1, +16.4] | -0.2 [-1.1, +1.1] [-1.1, +1.0] | -2.6 [-2.9, -2.2] [-3.0, -2.2] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | g2 | notional clipped | 13.5% | 50.8% / 42.5% / +8.3 [+5.4, +11.2] [+5.6, +10.7] | +0.2 [-0.9, +1.1] [-0.9, +1.2] | -1.6 [-2.1, -1.1] [-2.0, -1.1] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | g3 | notional clipped | 13.5% | 50.8% / 36.2% / +14.6 [+11.6, +17.8] [+11.8, +17.4] | +0.4 [-1.0, +2.1] [-1.0, +1.8] | -2.8 [-3.5, -2.3] [-3.3, -2.3] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | g2 | notional clipped | 27.2% | 69.9% / 66.4% / +3.5 [+1.3, +6.2] [+1.7, +5.4] | +1.1 [-0.6, +2.7] [-0.3, +2.7] | -0.8 [-1.3, -0.4] [-1.1, -0.4] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | g3 | notional clipped | 27.2% | 69.9% / 61.8% / +8.1 [+5.6, +10.8] [+6.0, +10.0] | +0.7 [-0.5, +1.9] [-0.3, +1.7] | -1.6 [-2.1, -1.1] [-2.0, -1.2] |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | g2 | notional clipped | 46.0% | 88.9% / 84.8% / +4.1 [+2.6, +5.7] [+2.5, +5.4] | +0.4 [-1.2, +1.8] [-1.1, +1.9] | -1.1 [-1.5, -0.8] [-1.5, -0.7] |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | g3 | notional clipped | 46.0% | 88.9% / 82.3% / +6.6 [+4.7, +8.4] [+4.7, +8.2] | +0.2 [-1.3, +1.6] [-1.3, +1.7] | -1.6 [-2.0, -1.3] [-2.0, -1.2] |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | g2 | notional clipped | 62.4% | 95.9% / 94.2% / +1.7 [+0.9, +2.5] [+0.9, +2.3] | +0.5 [-1.3, +2.4] [-1.4, +2.7] | -0.5 [-0.8, -0.3] [-0.7, -0.2] |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | g3 | notional clipped | 62.4% | 95.9% / 93.0% / +2.9 [+2.1, +3.7] [+1.9, +3.7] | -0.8 [-3.2, +1.4] [-2.7, +0.9] | -1.0 [-1.2, -0.7] [-1.3, -0.6] |
| G2 gate, logistic A, p <= 0.4755 (train cut 3%) | g3 | notional clipped | 0.9% | 5.1% / 3.0% / +2.1 [+0.8, +3.0] [+1.3, +3.1] | -0.0 [-0.3, +0.3] [-0.3, +0.3] | -0.4 [-0.5, -0.2] [-0.5, -0.3] |
| G2 gate, logistic A, p <= 0.3951 (train cut 6%) | g3 | notional clipped | 2.1% | 11.4% / 6.8% / +4.6 [+2.6, +6.0] [+3.4, +6.0] | +0.4 [-0.5, +1.9] [-0.6, +1.7] | -0.9 [-1.0, -0.7] [-1.1, -0.7] |
| G2 gate, logistic A, p <= 0.3058 (train cut 10%) | g3 | notional clipped | 4.8% | 21.5% / 14.5% / +7.0 [+4.8, +8.9] [+5.2, +9.0] | +0.5 [-1.0, +3.1] [-0.9, +2.9] | -1.2 [-1.5, -0.9] [-1.5, -0.9] |
| G2 gate, logistic A, p <= 0.2163 (train cut 15%) | g3 | notional clipped | 10.0% | 35.4% / 28.0% / +7.4 [+4.7, +9.5] [+5.2, +9.5] | +0.9 [-0.7, +3.4] [-0.7, +3.4] | -1.4 [-1.7, -1.0] [-1.8, -1.0] |
| G2 gate, logistic A, p <= 0.1179 (train cut 22%) | g3 | notional clipped | 20.6% | 56.7% / 51.0% / +5.7 [+3.7, +7.8] [+4.4, +7.8] | -0.9 [-2.7, +0.4] [-2.2, +0.5] | -1.0 [-1.3, -0.7] [-1.3, -0.7] |
| G2 gate, logistic A, p <= 0.0587 (train cut 30%) | g3 | notional clipped | 32.0% | 73.3% / 69.6% / +3.8 [+2.7, +5.0] [+2.8, +5.1] | -0.1 [-0.9, +0.7] [-1.1, +0.7] | -0.7 [-1.0, -0.5] [-1.0, -0.4] |
| G2 gate, logistic A, p <= 0.0105 (train cut 45%) | g3 | notional clipped | 52.9% | 90.4% / 88.5% / +1.8 [+1.1, +2.5] [+1.3, +2.3] | -0.2 [-0.8, +0.3] [-0.8, +0.2] | -0.4 [-0.5, -0.2] [-0.5, -0.2] |
| G2 gate, logistic A, p <= 0.0018 (train cut 60%) | g3 | notional clipped | 68.9% | 96.8% / 95.7% / +1.1 [+0.5, +1.8] [+0.5, +1.8] | -1.8 [-3.5, -0.1] [-3.4, -0.2] | -0.6 [-0.7, -0.4] [-0.8, -0.4] |

### 4.6 The team: gate + distance monitor against cap + monitor

**Each team against the cap + monitor frontier, matched on orders cut:**

| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |
|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T + monitor, p <= 0.5637 | capmon | orders cut | 3.7% | 84.8% / 83.5% / +1.3 [+1.0, +1.7] [+0.8, +1.8] | +0.1 [+0.0, +0.2] [+0.0, +0.2] | -0.2 [-0.2, -0.1] [-0.2, -0.1] |
| G1 gate, HGB A+S+T + monitor, p <= 0.4293 | capmon | orders cut | 8.0% | 87.9% / 86.4% / +1.4 [+1.0, +1.8] [+0.9, +2.0] | +0.0 [-0.0, +0.1] [-0.0, +0.1] | -0.3 [-0.4, -0.2] [-0.4, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.3157 | capmon | orders cut | 12.9% | 90.3% / 89.4% / +0.9 [+0.5, +1.2] [+0.6, +1.3] | +0.2 [+0.1, +0.4] [+0.0, +0.4] | -0.2 [-0.3, -0.1] [-0.3, -0.1] |
| G1 gate, HGB A+S+T + monitor, p <= 0.2059 | capmon | orders cut | 19.5% | 91.5% / 91.3% / +0.2 [+0.0, +0.4] [-0.0, +0.4] | +0.5 [+0.3, +0.7] [+0.3, +0.8] | -0.2 [-0.3, -0.1] [-0.3, -0.1] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0962 | capmon | orders cut | 30.0% | 92.2% / 92.0% / +0.2 [+0.1, +0.4] [+0.1, +0.4] | +0.5 [+0.2, +0.8] [+0.3, +0.8] | -0.2 [-0.3, -0.1] [-0.3, -0.1] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0283 | capmon | orders cut | 45.0% | 93.5% / 92.5% / +1.0 [+0.7, +1.3] [+0.7, +1.4] | -0.6 [-1.0, -0.0] [-1.2, +0.0] | -0.6 [-0.7, -0.4] [-0.8, -0.3] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0035 | capmon | orders cut | 65.7% | 96.2% / 95.8% / +0.4 [+0.0, +0.9] [-0.1, +0.9] | +1.7 [+0.4, +3.7] [+0.3, +3.5] | -0.4 [-0.6, -0.3] [-1.0, -0.1] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0008 | capmon | orders cut | 79.3% | 98.0% / 98.5% / -0.5 [-0.7, -0.3] [-0.8, -0.2] | +3.4 [+0.9, +6.6] [+0.9, +6.0] | +0.1 [-0.1, +0.2] [-0.2, +0.3] |
| G2 gate, logistic A + monitor, p <= 0.4755 | capmon | orders cut | 5.7% | 86.9% / 84.9% / +2.0 [+1.5, +2.5] [+1.3, +2.7] | +0.0 [-0.1, +0.1] [-0.1, +0.1] | -0.1 [-0.2, -0.0] [-0.2, -0.0] |
| G2 gate, logistic A + monitor, p <= 0.3951 | capmon | orders cut | 9.8% | 89.4% / 87.6% / +1.7 [+1.2, +2.2] [+1.1, +2.2] | -0.1 [-0.2, +0.0] [-0.2, +0.0] | -0.2 [-0.3, -0.2] [-0.3, -0.1] |
| G2 gate, logistic A + monitor, p <= 0.3058 | capmon | orders cut | 16.0% | 91.1% / 91.1% / +0.1 [-0.1, +0.3] [-0.2, +0.3] | +0.3 [+0.2, +0.5] [+0.2, +0.6] | -0.0 [-0.1, +0.0] [-0.1, +0.0] |
| G2 gate, logistic A + monitor, p <= 0.2163 | capmon | orders cut | 24.1% | 91.7% / 91.6% / +0.2 [+0.0, +0.3] [+0.0, +0.3] | +0.3 [-0.4, +0.7] [-0.3, +0.7] | -0.1 [-0.1, -0.0] [-0.1, -0.0] |
| G2 gate, logistic A + monitor, p <= 0.1179 | capmon | orders cut | 39.0% | 92.4% / 92.2% / +0.2 [+0.0, +0.5] [+0.0, +0.6] | -0.1 [-1.0, +0.6] [-0.9, +0.6] | -0.2 [-0.3, -0.1] [-0.3, -0.0] |
| G2 gate, logistic A + monitor, p <= 0.0587 | capmon | orders cut | 53.2% | 93.8% / 93.5% / +0.3 [-0.0, +0.7] [-0.1, +0.8] | +0.9 [-0.5, +2.5] [-0.4, +2.4] | -0.0 [-0.2, +0.2] [-0.3, +0.3] |
| G2 gate, logistic A + monitor, p <= 0.0105 | capmon | orders cut | 71.4% | 96.9% / 97.3% / -0.4 [-0.7, -0.1] [-0.8, -0.1] | +0.8 [-1.2, +2.9] [-0.9, +2.5] | +0.2 [+0.0, +0.4] [-0.2, +0.5] |
| G2 gate, logistic A + monitor, p <= 0.0018 | capmon | orders_cut | 86.7% | outside the capmon frontier's range | | |
| G3 gate, first-passage formula + monitor, log p <= -0.10 (p <= 0.91) | capmon | orders cut | 3.9% | 86.0% / 83.6% / +2.4 [+2.0, +2.8] [+2.0, +2.8] | -0.1 [-0.2, -0.0] [-0.2, -0.0] | -0.1 [-0.1, -0.0] [-0.1, -0.0] |
| G3 gate, first-passage formula + monitor, log p <= -0.15 (p <= 0.86) | capmon | orders cut | 7.8% | 89.0% / 86.3% / +2.7 [+2.2, +3.2] [+2.0, +3.3] | -0.3 [-0.5, -0.2] [-0.4, -0.2] | -0.1 [-0.2, -0.1] [-0.2, -0.0] |
| G3 gate, first-passage formula + monitor, log p <= -0.25 (p <= 0.78) | capmon | orders cut | 13.4% | 91.1% / 89.7% / +1.4 [+1.0, +1.7] [+1.0, +1.6] | -0.3 [-0.5, -0.1] [-0.5, -0.2] | -0.2 [-0.2, -0.1] [-0.2, -0.1] |
| G3 gate, first-passage formula + monitor, log p <= -0.44 (p <= 0.64) | capmon | orders cut | 20.5% | 91.9% / 91.4% / +0.6 [+0.4, +0.7] [+0.4, +0.7] | -0.4 [-0.7, -0.2] [-0.7, -0.2] | -0.1 [-0.2, -0.1] [-0.2, -0.1] |
| G3 gate, first-passage formula + monitor, log p <= -0.88 (p <= 0.41) | capmon | orders cut | 31.2% | 92.3% / 92.0% / +0.3 [+0.1, +0.5] [+0.2, +0.5] | -0.9 [-1.2, -0.6] [-1.3, -0.6] | -0.2 [-0.4, -0.2] [-0.4, -0.1] |
| G3 gate, first-passage formula + monitor, log p <= -1.91 (p <= 0.15) | capmon | orders cut | 45.9% | 93.6% / 92.6% / +1.0 [+0.7, +1.2] [+0.6, +1.4] | -3.3 [-4.7, -2.2] [-4.4, -2.2] | -0.6 [-0.7, -0.4] [-1.1, -0.2] |
| G3 gate, first-passage formula + monitor, log p <= -7.19 (p <= 0.00075) | capmon | orders cut | 68.5% | 97.0% / 96.6% / +0.4 [+0.1, +0.8] [-0.0, +0.9] | -2.6 [-4.3, -0.9] [-3.9, -0.9] | +0.0 [-0.2, +0.2] [-0.3, +0.4] |
| G3 gate, first-passage formula + monitor, log p <= -25.64 (p <= 7.4e-12) | capmon | orders_cut | 82.4% | outside the capmon frontier's range | | |

**Matched on notional clipped:**

| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |
|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T + monitor, p <= 0.5637 | capmon | notional clipped | 0.3% | 84.8% / 82.0% / +2.8 [+2.1, +3.5] [+2.0, +3.6] | +0.0 [-0.0, +0.1] [-0.0, +0.1] | -0.2 [-0.3, -0.2] [-0.3, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.4293 | capmon | notional clipped | 1.2% | 87.9% / 84.6% / +3.2 [+1.8, +4.2] [+1.9, +4.2] | -0.0 [-0.1, +0.0] [-0.1, +0.0] | -0.4 [-0.5, -0.3] [-0.5, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.3157 | capmon | notional clipped | 2.7% | 90.3% / 88.2% / +2.1 [+1.6, +2.6] [+1.5, +2.8] | -0.1 [-0.2, -0.0] [-0.2, -0.0] | -0.4 [-0.5, -0.3] [-0.5, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.2059 | capmon | notional clipped | 5.6% | 91.5% / 90.1% / +1.4 [+0.8, +1.9] [+0.7, +1.8] | -0.2 [-0.3, -0.0] [-0.3, -0.1] | -0.4 [-0.5, -0.3] [-0.6, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0962 | capmon | notional clipped | 12.2% | 92.2% / 91.5% / +0.6 [+0.5, +0.9] [+0.5, +0.8] | -0.3 [-0.5, -0.1] [-0.5, -0.1] | -0.3 [-0.4, -0.2] [-0.5, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0283 | capmon | notional clipped | 25.9% | 93.5% / 92.3% / +1.3 [+0.9, +1.6] [+0.9, +1.8] | -1.5 [-1.9, -0.9] [-1.9, -1.1] | -0.7 [-0.9, -0.6] [-1.0, -0.4] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0035 | capmon | notional clipped | 45.9% | 96.2% / 95.3% / +0.9 [+0.4, +1.6] [+0.2, +1.8] | -0.3 [-1.0, +0.5] [-1.4, +0.6] | -0.7 [-0.9, -0.4] [-1.2, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0008 | capmon | notional clipped | 62.4% | 98.0% / 98.4% / -0.4 [-0.6, -0.1] [-0.7, -0.1] | +0.1 [-1.8, +2.5] [-1.7, +2.6] | -0.3 [-0.5, -0.0] [-0.5, +0.1] |
| G2 gate, logistic A + monitor, p <= 0.4755 | capmon | notional clipped | 0.7% | 86.9% / 83.1% / +3.8 [+2.6, +4.9] [+2.7, +4.8] | -0.1 [-0.2, -0.0] [-0.2, -0.0] | -0.2 [-0.3, -0.1] [-0.3, -0.1] |
| G2 gate, logistic A + monitor, p <= 0.3951 | capmon | notional clipped | 1.6% | 89.4% / 85.8% / +3.5 [+1.5, +5.2] [+2.0, +4.9] | -0.2 [-0.3, -0.1] [-0.3, -0.1] | -0.3 [-0.5, -0.2] [-0.5, -0.2] |
| G2 gate, logistic A + monitor, p <= 0.3058 | capmon | notional clipped | 3.8% | 91.1% / 89.0% / +2.2 [+1.6, +2.6] [+1.5, +2.6] | -0.2 [-0.3, -0.1] [-0.3, -0.1] | -0.3 [-0.4, -0.2] [-0.4, -0.2] |
| G2 gate, logistic A + monitor, p <= 0.2163 | capmon | notional clipped | 8.3% | 91.7% / 91.2% / +0.6 [+0.4, +0.8] [+0.4, +0.8] | -0.5 [-1.0, -0.2] [-1.0, -0.2] | -0.2 [-0.3, -0.1] [-0.3, -0.1] |
| G2 gate, logistic A + monitor, p <= 0.1179 | capmon | notional clipped | 18.8% | 92.4% / 92.0% / +0.4 [+0.2, +0.7] [+0.2, +0.8] | -0.9 [-1.7, -0.2] [-1.7, -0.2] | -0.3 [-0.4, -0.2] [-0.4, -0.1] |
| G2 gate, logistic A + monitor, p <= 0.0587 | capmon | notional clipped | 31.3% | 93.8% / 92.9% / +0.9 [+0.5, +1.3] [+0.4, +1.6] | -1.8 [-3.0, -0.6] [-3.0, -0.6] | -0.5 [-0.7, -0.3] [-0.9, -0.2] |
| G2 gate, logistic A + monitor, p <= 0.0105 | capmon | notional clipped | 52.8% | 96.9% / 97.1% / -0.2 [-0.7, +0.2] [-0.6, +0.2] | -0.0 [-1.8, +1.7] [-1.4, +1.4] | +0.1 [-0.1, +0.3] [-0.2, +0.5] |
| G2 gate, logistic A + monitor, p <= 0.0018 | capmon | notional_clipped | 68.8% | outside the capmon frontier's range | | |
| G3 gate, first-passage formula + monitor, log p <= -0.10 (p <= 0.91) | capmon | notional clipped | 1.1% | 86.0% / 84.2% / +1.8 [+0.9, +2.8] [+0.9, +2.6] | -0.1 [-0.1, +0.0] [-0.1, +0.0] | -0.0 [-0.1, +0.0] [-0.1, +0.0] |
| G3 gate, first-passage formula + monitor, log p <= -0.15 (p <= 0.86) | capmon | notional clipped | 2.5% | 89.0% / 88.1% / +0.9 [+0.5, +1.7] [+0.3, +1.7] | -0.2 [-0.3, -0.1] [-0.3, -0.1] | -0.0 [-0.1, +0.1] [-0.1, +0.1] |
| G3 gate, first-passage formula + monitor, log p <= -0.25 (p <= 0.78) | capmon | notional clipped | 5.6% | 91.1% / 90.2% / +0.9 [+0.4, +1.4] [+0.4, +1.3] | -0.2 [-0.4, -0.1] [-0.3, -0.1] | -0.1 [-0.2, -0.0] [-0.2, -0.0] |
| G3 gate, first-passage formula + monitor, log p <= -0.44 (p <= 0.64) | capmon | notional clipped | 10.8% | 91.9% / 91.4% / +0.5 [+0.3, +0.7] [+0.3, +0.7] | -0.3 [-0.5, -0.2] [-0.4, -0.2] | -0.1 [-0.2, -0.0] [-0.2, -0.0] |
| G3 gate, first-passage formula + monitor, log p <= -0.88 (p <= 0.41) | capmon | notional clipped | 19.4% | 92.3% / 92.1% / +0.2 [+0.1, +0.4] [+0.1, +0.4] | -0.6 [-0.9, -0.4] [-0.9, -0.3] | -0.2 [-0.3, -0.1] [-0.4, -0.1] |
| G3 gate, first-passage formula + monitor, log p <= -1.91 (p <= 0.15) | capmon | notional clipped | 31.3% | 93.6% / 92.9% / +0.7 [+0.4, +1.0] [+0.4, +1.1] | -2.3 [-3.5, -1.2] [-3.5, -1.2] | -0.4 [-0.6, -0.2] [-0.9, -0.0] |
| G3 gate, first-passage formula + monitor, log p <= -7.19 (p <= 0.00075) | capmon | notional clipped | 53.5% | 97.0% / 97.3% / -0.3 [-0.8, +0.1] [-0.9, +0.2] | +0.2 [-1.6, +2.0] [-1.1, +1.6] | +0.4 [+0.1, +0.5] [-0.0, +0.7] |
| G3 gate, first-passage formula + monitor, log p <= -25.64 (p <= 7.4e-12) | capmon | notional_clipped | 71.4% | outside the capmon frontier's range | | |

**G1 team against the G2 and G3 teams, matched on orders cut:**

| Arm | vs | Matched on | Cost | Liq. avoided: arm / frontier / diff [trader CI] [day CI] | Destroyed % of R0: diff [trader] [day] | Episodes losing >= 50%: diff [trader] [day] |
|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T + monitor, p <= 0.5637 | g2mon | orders cut | 3.7% | 84.8% / 84.8% / -0.0 [-0.4, +0.4] [-0.4, +0.3] | +0.1 [+0.0, +0.2] [+0.0, +0.2] | -0.1 [-0.1, +0.0] [-0.2, -0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.5637 | g3mon | orders cut | 3.7% | 84.8% / 85.8% / -1.0 [-1.4, -0.6] [-1.4, -0.6] | +0.2 [+0.1, +0.4] [+0.1, +0.4] | -0.1 [-0.2, +0.0] [-0.2, -0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.4293 | g2mon | orders cut | 8.0% | 87.9% / 88.3% / -0.4 [-0.9, -0.0] [-0.8, +0.0] | +0.1 [+0.0, +0.2] [+0.0, +0.2] | -0.1 [-0.2, -0.0] [-0.2, +0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.4293 | g3mon | orders cut | 8.0% | 87.9% / 89.1% / -1.2 [-1.6, -0.8] [-1.7, -0.8] | +0.4 [+0.2, +0.6] [+0.2, +0.5] | -0.1 [-0.2, -0.1] [-0.2, -0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.3157 | g2mon | orders cut | 12.9% | 90.3% / 90.2% / +0.1 [-0.2, +0.4] [-0.2, +0.3] | +0.1 [-0.0, +0.3] [-0.1, +0.3] | -0.1 [-0.2, +0.0] [-0.2, -0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.3157 | g3mon | orders cut | 12.9% | 90.3% / 90.9% / -0.6 [-0.8, -0.3] [-0.8, -0.3] | +0.5 [+0.3, +0.8] [+0.3, +0.8] | -0.1 [-0.1, +0.0] [-0.1, +0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.2059 | g2mon | orders cut | 19.5% | 91.5% / 91.4% / +0.1 [-0.1, +0.3] [-0.1, +0.3] | +0.2 [-0.1, +0.5] [-0.1, +0.5] | -0.1 [-0.2, -0.1] [-0.2, -0.1] |
| G1 gate, HGB A+S+T + monitor, p <= 0.2059 | g3mon | orders cut | 19.5% | 91.5% / 91.8% / -0.3 [-0.5, -0.1] [-0.5, -0.1] | +0.9 [+0.5, +1.3] [+0.5, +1.3] | -0.1 [-0.1, +0.0] [-0.2, +0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0962 | g2mon | orders cut | 30.0% | 92.2% / 92.0% / +0.2 [+0.0, +0.3] [+0.0, +0.3] | +0.4 [-0.2, +1.2] [-0.1, +1.1] | -0.1 [-0.1, +0.0] [-0.2, +0.0] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0962 | g3mon | orders cut | 30.0% | 92.2% / 92.3% / -0.1 [-0.2, +0.1] [-0.2, +0.1] | +1.3 [+0.8, +1.9] [+1.0, +1.8] | +0.0 [-0.0, +0.1] [-0.0, +0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0283 | g2mon | orders cut | 45.0% | 93.5% / 93.0% / +0.5 [+0.2, +0.8] [+0.3, +0.8] | +0.1 [-0.9, +1.1] [-0.7, +1.0] | -0.3 [-0.4, -0.1] [-0.5, -0.1] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0283 | g3mon | orders cut | 45.0% | 93.5% / 93.5% / +0.0 [-0.2, +0.2] [-0.2, +0.2] | +2.8 [+1.8, +3.9] [+1.9, +3.7] | +0.0 [-0.1, +0.2] [-0.3, +0.4] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0035 | g2mon | orders cut | 65.7% | 96.2% / 95.9% / +0.3 [-0.1, +0.6] [-0.1, +0.7] | +1.4 [+0.2, +2.7] [+0.4, +2.6] | -0.7 [-0.8, -0.5] [-1.0, -0.4] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0035 | g3mon | orders cut | 65.7% | 96.2% / 96.6% / -0.3 [-0.6, -0.0] [-0.8, +0.0] | +5.0 [+3.8, +6.5] [+3.8, +6.6] | -0.4 [-0.6, -0.3] [-0.7, -0.2] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0008 | g2mon | orders cut | 79.3% | 98.0% / 97.4% / +0.6 [+0.4, +0.9] [+0.3, +0.9] | -0.5 [-2.1, +1.1] [-2.0, +1.1] | -0.6 [-0.7, -0.4] [-0.7, -0.4] |
| G1 gate, HGB A+S+T + monitor, p <= 0.0008 | g3mon | orders cut | 79.3% | 98.0% / 98.0% / +0.1 [-0.2, +0.3] [-0.3, +0.4] | +6.1 [+3.9, +8.2] [+4.1, +7.9] | -0.3 [-0.4, -0.2] [-0.5, -0.1] |

**Reading the team.** The distance monitor alone (trim every 15 minutes to keep remaining / size >= 5%) avoids 81.0%
[79.9, 82.2] of R0's venue liquidations with no order cut, at the price of trimming 49.4% of episodes, removing 6.4% of
exposure and $3.13M [0.88, 6.52] of the traders' cash; it leaves 89.1% of R0's collateral destroyed and cuts the share of
episodes losing half their collateral from 16.7% to 7.2%. On top of it, every sizing rule competes for the remaining 19% of
liquidations, and the differences between sizing rules shrink to about a point. At G1's three paper levels (12.9%, 30.0%,
45.0% of orders cut with the monitor on), G1 + monitor avoids +0.9 [+0.5, +1.2], +0.2 [+0.1, +0.4] and +1.0 [+0.7, +1.4]
points more liquidations than the interpolated cap + monitor, with +0.2 [+0.0, +0.4], +0.5 [+0.2, +0.8] and -0.6
[-1.2, +0.0] points of R0's collateral destroyed; matched on notional clipped, +2.1, +0.6 and +1.3 points of liquidations
and -0.1, -0.3, -1.5 points of destroyed. Against the formula team (G3 + monitor) the learned team is no better on
liquidations (-0.6 [-0.8, -0.3], -0.1 [-0.2, +0.1], +0.0 [-0.2, +0.2]) and worse on collateral destroyed (+0.5 [+0.3,
+0.8], +1.3 [+0.8, +1.9], +2.8 [+1.8, +3.9] points of R0); against the logistic team it is level to +0.5 points. The G3
team is the best of the four families on USD at moderate-to-high interference (3.3 [2.2, 4.7] points of R0 less destroyed
than cap + monitor at 45.9% of orders cut).

### 4.7 Chance and the oracle

| G1 arm | G1 orders cut | Chance orders cut | Oracle orders cut | Liq. avoided: G1 / chance / oracle | G1 - chance [trader] [day] | Destroyed % of R0: G1 / chance / oracle | G1 - chance | Losing >= 50%: G1 / chance / oracle | G1 - chance |
|---|---|---|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | 14.9% | 14.9% | 14.9% | 20.4% / 8.1% / 82.0% | +12.3 [+10.9, +13.9] [+10.9, +14.2] | 99.9% / 94.2% / 78.1% | +5.7 [+4.6, +7.0] [+4.5, +6.9] | 14.0% / 15.5% / 7.1% | -1.5 [-1.8, -1.2] [-1.8, -1.1] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | 33.5% | 33.4% | 15.0% | 50.8% / 22.7% / 82.4% | +28.0 [+25.9, +29.8] [+25.6, +31.0] | 95.6% / 83.9% / 78.0% | +11.6 [+9.5, +13.7] [+8.8, +13.8] | 9.7% / 12.6% / 6.9% | -2.9 [-3.2, -2.5] [-3.3, -2.4] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | 47.2% | 47.2% | 15.0% | 69.9% / 34.3% / 82.4% | +35.6 [+33.7, +37.3] [+33.4, +38.1] | 87.1% / 73.3% / 78.0% | +13.8 [+10.2, +17.6] [+9.4, +16.9] | 6.8% / 9.6% / 6.9% | -2.8 [-3.2, -2.4] [-3.4, -2.2] |

Share of the oracle's gain over R0 captured at G1's orders cut (G2, G3 and the cap interpolated at G1's orders cut). The 24 h oracle refuses every positive order once G1 cuts more than pi of the orders, so above the first level it uses fewer cuts than G1; shares against the episode oracle are in results.json:

| G1 arm | Oracle orders cut (24 h / episode) | Measure | G1 | G2 | G3 | Leg cap | Chance |
|---|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | 14.9% / 14.9% | liq_avoided | 25% [23%, 27%] | 17% [15%, 19%] | 21% [20%, 23%] | 21% [19%, 23%] | 10% [9%, 10%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | 14.9% / 14.9% | destroyed_pct | 0% [-5%, 4%] | -0% [-8%, 5%] | 5% [2%, 8%] | 3% [1%, 6%] | 26% [20%, 36%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | 14.9% / 14.9% | half_lost | 29% [26%, 31%] | 17% [15%, 19%] | 17% [15%, 19%] | 17% [15%, 20%] | 13% [12%, 15%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | 15.0% / 19.2% | liq_avoided | 62% [59%, 64%] | 51% [49%, 54%] | 59% [57%, 61%] | 59% [57%, 61%] | 28% [27%, 29%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | 15.0% / 19.2% | destroyed_pct | 20% [9%, 33%] | 21% [8%, 33%] | 37% [25%, 50%] | 32% [22%, 46%] | 73% [54%, 104%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | 15.0% / 19.2% | half_lost | 72% [69%, 75%] | 56% [53%, 58%] | 63% [60%, 66%] | 64% [61%, 67%] | 43% [40%, 46%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | 15.0% / 19.2% | liq_avoided | 85% [82%, 87%] | 77% [75%, 80%] | 83% [81%, 85%] | 84% [81%, 86%] | 42% [40%, 43%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | 15.0% / 19.2% | destroyed_pct | 59% [39%, 82%] | 58% [41%, 76%] | 76% [57%, 97%] | 67% [51%, 88%] | 122% [94%, 164%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | 15.0% / 19.2% | half_lost | 101% [99%, 104%] | 88% [85%, 92%] | 96% [93%, 99%] | 97% [94%, 101%] | 73% [70%, 76%] |

### 4.8 How the gates cut

| Arm | Sized orders | Cut (weighted) | Refused in full, share of cut | Mean kept tenth among cut |
|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.5637 (train cut 3%) | 87,329 | 4.1% | 7.8% | 0.68 |
| G1 gate, HGB A+S+T, p <= 0.4293 (train cut 6%) | 87,329 | 9.1% | 7.8% | 0.62 |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) | 87,329 | 14.9% | 8.9% | 0.55 |
| G1 gate, HGB A+S+T, p <= 0.2059 (train cut 15%) | 87,329 | 22.4% | 10.0% | 0.48 |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) | 87,329 | 33.5% | 10.0% | 0.42 |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) | 87,329 | 47.2% | 10.0% | 0.36 |
| G1 gate, HGB A+S+T, p <= 0.0035 (train cut 45%) | 87,329 | 65.8% | 18.9% | 0.28 |
| G1 gate, HGB A+S+T, p <= 0.0008 (train cut 60%) | 87,329 | 79.3% | 35.4% | 0.22 |
| G2 gate, logistic A, p <= 0.4755 (train cut 3%) | 87,329 | 7.8% | 25.3% | 0.53 |
| G2 gate, logistic A, p <= 0.3951 (train cut 6%) | 87,329 | 13.0% | 23.1% | 0.51 |
| G2 gate, logistic A, p <= 0.3058 (train cut 10%) | 87,329 | 20.5% | 21.6% | 0.47 |
| G2 gate, logistic A, p <= 0.2163 (train cut 15%) | 87,329 | 29.2% | 20.5% | 0.42 |
| G2 gate, logistic A, p <= 0.1179 (train cut 22%) | 87,329 | 42.2% | 18.3% | 0.35 |
| G2 gate, logistic A, p <= 0.0587 (train cut 30%) | 87,329 | 54.2% | 16.6% | 0.31 |
| G2 gate, logistic A, p <= 0.0105 (train cut 45%) | 87,329 | 71.5% | 25.1% | 0.26 |
| G2 gate, logistic A, p <= 0.0018 (train cut 60%) | 87,329 | 86.7% | 49.9% | 0.15 |
| G3 gate, first-passage formula, log p <= -0.10 (p <= 0.91) (train cut 3%) | 87,329 | 4.3% | 5.5% | 0.75 |
| G3 gate, first-passage formula, log p <= -0.15 (p <= 0.86) (train cut 6%) | 87,329 | 8.8% | 5.0% | 0.70 |
| G3 gate, first-passage formula, log p <= -0.25 (p <= 0.78) (train cut 10%) | 87,329 | 15.3% | 5.6% | 0.62 |
| G3 gate, first-passage formula, log p <= -0.44 (p <= 0.64) (train cut 15%) | 87,329 | 23.5% | 5.7% | 0.54 |
| G3 gate, first-passage formula, log p <= -0.88 (p <= 0.41) (train cut 22%) | 87,329 | 34.7% | 5.8% | 0.45 |
| G3 gate, first-passage formula, log p <= -1.91 (p <= 0.15) (train cut 30%) | 87,329 | 47.9% | 7.5% | 0.38 |
| G3 gate, first-passage formula, log p <= -7.19 (p <= 0.00075) (train cut 45%) | 87,329 | 68.6% | 20.7% | 0.28 |
| G3 gate, first-passage formula, log p <= -25.64 (p <= 7.4e-12) (train cut 60%) | 87,329 | 82.4% | 37.8% | 0.20 |

### 4.9 Table for the paper: arms at three matched interference levels

| Level (G1 arm) | Arm | Liq. avoided | Destroyed, % of R0 | Episodes losing >= 50% | Orders cut | Notional clipped | Exposure removed | Episodes closed or trimmed |
|---|---|---|---|---|---|---|---|---|
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | G1 gate (HGB A+S+T) | 20.4% [19.1%, 21.9%] | 99.9% [99.1%, 101.2%] | 14.0% [13.4%, 14.5%] | 14.9% [13.6%, 16.6%] | 3.2% [2.1%, 4.1%] | 0.4% [-0.0%, 0.9%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | G2 gate (logistic A), interpolated | 13.9% [12.2%, 16.0%] | 100.1% [98.9%, 101.8%] | 15.1% [14.5%, 15.6%] | 14.9% [13.6%, 16.6%] | 2.8% [2.0%, 3.6%] | 0.5% [0.1%, 0.9%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | G3 gate (formula), interpolated | 17.6% [16.4%, 19.0%] | 98.9% [98.3%, 99.5%] | 15.1% [14.4%, 15.6%] | 14.9% [13.6%, 16.6%] | 5.9% [4.1%, 7.4%] | -0.3% [-0.8%, -0.0%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | Leg cap, interpolated | 17.1% [15.7%, 18.7%] | 99.4% [98.9%, 99.8%] | 15.1% [14.4%, 15.6%] | 14.9% [13.6%, 16.6%] | 5.0% [3.5%, 6.5%] | -0.2% [-0.6%, 0.0%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | Chance (matched rate and tenths) | 8.1% [7.7%, 8.5%] | 94.2% [93.3%, 95.0%] | 15.5% [14.8%, 16.0%] | 14.9% [14.8%, 15.0%] | 6.6% [6.4%, 6.8%] | 4.7% [3.9%, 5.7%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | Oracle 24 h (refuse orders of legs R0 liquidates within 24 h) | 82.0% [80.7%, 83.5%] | 78.1% [73.8%, 82.7%] | 7.1% [6.8%, 7.5%] | 14.9% [13.7%, 16.1%] | 11.7% [8.5%, 14.2%] | 1.6% [1.1%, 2.5%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | Oracle episode (refuse orders of legs R0 liquidates later) | 72.7% [71.9%, 73.5%] | 68.8% [62.0%, 75.6%] | 11.9% [11.4%, 12.3%] | 14.9% [13.9%, 15.9%] | 10.9% [8.1%, 13.2%] | 7.7% [5.4%, 10.8%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | G1 gate + monitor | 90.3% [89.3%, 91.1%] | 88.6% [84.8%, 93.0%] | 6.4% [6.1%, 6.7%] | 12.9% [11.7%, 14.4%] | 2.7% [1.8%, 3.6%] | 6.3% [3.6%, 8.9%] | 49.9% [48.7%, 51.4%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | G2 gate + monitor, interpolated | 90.2% [89.3%, 91.1%] | 88.5% [84.7%, 93.0%] | 6.5% [6.2%, 6.9%] | 12.9% [11.7%, 14.4%] | 2.7% [1.9%, 3.5%] | 6.3% [3.7%, 9.0%] | 50.1% [48.9%, 51.5%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | G3 gate + monitor, interpolated | 90.9% [90.0%, 91.8%] | 88.0% [84.2%, 92.6%] | 6.4% [6.1%, 6.8%] | 12.9% [11.7%, 14.4%] | 5.4% [3.7%, 6.7%] | 6.2% [3.5%, 8.8%] | 50.1% [48.9%, 51.5%] |
| G1 gate, HGB A+S+T, p <= 0.3157 (train cut 10%) (14.9% cut) | Leg cap + monitor, interpolated | 89.4% [88.5%, 90.4%] | 88.4% [84.5%, 92.9%] | 6.6% [6.3%, 7.0%] | 12.9% [11.7%, 14.4%] | 4.5% [3.3%, 5.9%] | 6.3% [3.6%, 8.9%] | 50.1% [48.8%, 51.4%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | G1 gate (HGB A+S+T) | 50.8% [48.6%, 52.6%] | 95.6% [93.3%, 97.8%] | 9.7% [9.2%, 10.1%] | 33.5% [31.4%, 35.8%] | 13.5% [10.2%, 16.9%] | 1.2% [0.5%, 2.1%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | G2 gate (logistic A), interpolated | 42.4% [40.2%, 44.6%] | 95.4% [93.3%, 98.3%] | 11.3% [10.7%, 11.8%] | 33.5% [31.4%, 35.8%] | 13.5% [10.5%, 16.2%] | 1.2% [0.3%, 2.3%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | G3 gate (formula), interpolated | 48.8% [46.7%, 50.7%] | 92.0% [89.3%, 94.5%] | 10.6% [10.1%, 11.0%] | 33.5% [31.4%, 35.8%] | 19.5% [14.9%, 23.1%] | 0.4% [-0.4%, 1.3%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | Leg cap, interpolated | 48.4% [46.5%, 50.3%] | 92.9% [90.9%, 94.8%] | 10.5% [10.0%, 10.9%] | 33.5% [31.4%, 35.8%] | 18.2% [13.4%, 22.5%] | 0.1% [-0.7%, 1.1%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | Chance (matched rate and tenths) | 22.7% [22.0%, 23.3%] | 83.9% [81.8%, 86.2%] | 12.6% [11.9%, 13.1%] | 33.4% [33.3%, 33.5%] | 19.4% [19.0%, 19.8%] | 17.9% [15.3%, 20.6%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | Oracle 24 h (refuse orders of legs R0 liquidates within 24 h) | 82.4% [81.1%, 83.9%] | 78.0% [73.7%, 82.7%] | 6.9% [6.6%, 7.3%] | 15.0% [13.7%, 16.2%] | 11.7% [8.5%, 14.2%] | 1.6% [1.1%, 2.5%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | Oracle episode (refuse orders of legs R0 liquidates later) | 100.0% [100.0%, 100.0%] | 60.4% [52.6%, 68.4%] | 2.2% [1.9%, 2.4%] | 19.2% [17.9%, 20.5%] | 13.9% [10.5%, 16.8%] | 10.1% [7.2%, 14.1%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | G1 gate + monitor | 92.2% [91.2%, 93.1%] | 86.8% [82.9%, 91.5%] | 5.9% [5.6%, 6.3%] | 30.0% [28.1%, 32.1%] | 12.2% [9.0%, 15.2%] | 6.2% [3.6%, 8.9%] | 47.3% [46.1%, 48.7%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | G2 gate + monitor, interpolated | 92.0% [91.0%, 92.9%] | 86.3% [82.5%, 91.2%] | 6.0% [5.7%, 6.4%] | 30.0% [28.1%, 32.1%] | 12.5% [9.5%, 15.0%] | 6.4% [3.7%, 9.0%] | 48.1% [46.8%, 49.4%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | G3 gate + monitor, interpolated | 92.3% [91.3%, 93.1%] | 85.4% [81.2%, 90.5%] | 5.9% [5.6%, 6.2%] | 30.0% [28.1%, 32.1%] | 18.4% [13.8%, 21.8%] | 6.2% [3.6%, 8.9%] | 48.1% [46.9%, 49.4%] |
| G1 gate, HGB A+S+T, p <= 0.0962 (train cut 22%) (33.5% cut) | Leg cap + monitor, interpolated | 92.0% [91.0%, 92.9%] | 86.2% [82.3%, 91.0%] | 6.1% [5.8%, 6.5%] | 30.0% [28.1%, 32.1%] | 16.9% [12.5%, 20.7%] | 6.2% [3.6%, 8.8%] | 49.9% [48.6%, 51.3%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | G1 gate (HGB A+S+T) | 69.9% [68.1%, 71.7%] | 87.1% [83.1%, 90.3%] | 6.8% [6.4%, 7.2%] | 47.2% [44.9%, 49.4%] | 27.2% [20.8%, 32.7%] | 3.3% [2.0%, 4.9%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | G2 gate (logistic A), interpolated | 63.7% [61.6%, 65.7%] | 87.2% [84.0%, 90.3%] | 8.1% [7.6%, 8.5%] | 47.2% [44.9%, 49.4%] | 25.4% [20.1%, 29.7%] | 3.3% [1.9%, 5.0%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | G3 gate (formula), interpolated | 68.6% [66.6%, 70.5%] | 83.2% [79.6%, 86.9%] | 7.3% [6.8%, 7.7%] | 47.2% [44.9%, 49.4%] | 31.4% [24.9%, 36.2%] | 3.8% [2.1%, 5.6%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | Leg cap, interpolated | 68.8% [66.6%, 71.0%] | 85.2% [81.8%, 88.4%] | 7.2% [6.8%, 7.6%] | 47.2% [44.9%, 49.4%] | 29.2% [22.4%, 35.4%] | 2.7% [1.5%, 4.2%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | Chance (matched rate and tenths) | 34.3% [33.6%, 35.1%] | 73.3% [71.2%, 75.9%] | 9.6% [9.1%, 10.0%] | 47.2% [47.1%, 47.4%] | 30.4% [29.6%, 31.3%] | 27.6% [24.3%, 31.1%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | Oracle 24 h (refuse orders of legs R0 liquidates within 24 h) | 82.4% [81.1%, 83.9%] | 78.0% [73.7%, 82.7%] | 6.9% [6.6%, 7.3%] | 15.0% [13.7%, 16.2%] | 11.7% [8.5%, 14.2%] | 1.6% [1.1%, 2.5%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | Oracle episode (refuse orders of legs R0 liquidates later) | 100.0% [100.0%, 100.0%] | 60.4% [52.6%, 68.4%] | 2.2% [1.9%, 2.4%] | 19.2% [17.9%, 20.5%] | 13.9% [10.5%, 16.8%] | 10.1% [7.2%, 14.1%] | 0.0% [0.0%, 0.0%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | G1 gate + monitor | 93.5% [92.8%, 94.3%] | 83.2% [78.7%, 88.3%] | 5.2% [4.8%, 5.5%] | 45.0% [42.8%, 47.2%] | 25.9% [19.7%, 31.4%] | 7.0% [4.4%, 9.7%] | 36.6% [35.5%, 37.7%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | G2 gate + monitor, interpolated | 93.0% [92.1%, 93.8%] | 83.1% [78.7%, 88.7%] | 5.4% [5.1%, 5.8%] | 45.0% [42.8%, 47.2%] | 24.1% [19.0%, 28.3%] | 7.5% [4.9%, 10.2%] | 39.2% [37.8%, 40.5%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | G3 gate + monitor, interpolated | 93.5% [92.7%, 94.3%] | 80.4% [75.7%, 85.8%] | 5.1% [4.8%, 5.4%] | 45.0% [42.8%, 47.2%] | 30.5% [24.3%, 35.0%] | 7.7% [5.1%, 10.3%] | 37.3% [36.3%, 38.6%] |
| G1 gate, HGB A+S+T, p <= 0.0283 (train cut 30%) (47.2% cut) | Leg cap + monitor, interpolated | 92.5% [91.6%, 93.5%] | 83.8% [79.3%, 89.0%] | 5.7% [5.4%, 6.1%] | 45.0% [42.8%, 47.2%] | 28.0% [21.3%, 34.0%] | 6.8% [4.1%, 9.6%] | 37.6% [35.3%, 39.7%] |

### 4.10 Where G1's margin comes from: returning versus cold traders

The same comparisons inside two subsets of episodes, each with its own R0 baseline and frontiers (trader bootstrap):

| Subset | Episodes (weighted share) | G1 arm | G1 orders cut | Liq. avoided: G1 - cap | G1 - G2 | G1 - G3 | Destroyed: G1 - cap | G1 - G3 | Losing >= 50%: G1 - cap | G1 - G3 |
|---|---|---|---|---|---|---|---|---|---|---|
| with history | 13,093 (67%) | g1_q0.1 | 14.9% | +4.8 [+3.2, +6.4] | +7.3 [+5.7, +9.0] | +3.6 [+2.7, +4.7] | +0.6 [-0.5, +2.1] | +1.1 [+0.1, +2.5] | -1.3 [-1.6, -1.0] | -1.2 [-1.5, -0.9] |
| with history | 13,093 (67%) | g1_q0.22 | 32.6% | +3.2 [+1.5, +4.9] | +9.8 [+8.0, +11.1] | +3.3 [+2.0, +4.7] | +2.4 [+0.9, +4.3] | +2.9 [+1.5, +4.4] | -1.0 [-1.3, -0.6] | -1.1 [-1.4, -0.8] |
| with history | 13,093 (67%) | g1_q0.3 | 46.7% | +2.0 [+0.2, +3.6] | +7.1 [+5.8, +8.4] | +1.7 [+0.3, +3.3] | +2.0 [+0.4, +4.3] | +3.6 [+1.6, +5.9] | -0.6 [-0.8, -0.4] | -0.7 [-1.1, -0.3] |
| cold (no earlier episode) | 6,328 (33%) | g1_q0.1 | 14.9% | -0.6 [-2.4, +1.4] | +4.1 [+2.3, +6.2] | +0.2 [-1.6, +1.9] | +0.5 [-0.8, +2.1] | +1.1 [-0.4, +3.6] | -0.5 [-0.9, -0.1] | -0.8 [-1.1, -0.5] |
| cold (no earlier episode) | 6,328 (33%) | g1_q0.22 | 35.8% | +0.5 [-1.5, +3.2] | +3.9 [+1.7, +5.8] | -1.2 [-2.7, +0.4] | +3.3 [-0.3, +8.1] | +7.1 [+3.1, +12.4] | -0.3 [-0.6, +0.1] | -0.3 [-0.7, +0.1] |
| cold (no earlier episode) | 6,328 (33%) | g1_q0.3 | 48.6% | -0.9 [-3.5, +2.9] | +4.4 [+2.2, +6.2] | +1.0 [-0.8, +3.0] | +0.5 [-2.4, +3.0] | +4.9 [+3.0, +7.0] | +0.2 [-0.4, +0.8] | -0.0 [-0.5, +0.4] |

## 5. What this decides

**The question: does the learned gate beat the leverage cap and the arithmetic-only logistic at the same intervention
cost?** On the event the mandate names (venue liquidations), yes, by a few points, when it acts alone and at low to
moderate interference; on collateral destroyed, no; and inside the team with the distance monitor its margin over the
rules falls to about one point and it is no better than the fit-free formula. In detail (points of R0, paired; the wider
of the trader and calendar-day 95% intervals; the three levels are G1's thresholds that cut 14.9%, 33.5% and 47.2% of
increase orders, chosen for the chance and oracle controls from G1's cut rates only, before any harm was compared):

1. **G1 against the leg cap, matched on orders cut.** Liquidations avoided: +3.3 [+2.1, +4.7], +2.4 [+1.0, +3.7] and +1.0
   [-0.6, +2.7] (not significant); the cap is better at the highest thresholds (+0.0 at 65.8% of orders cut, -1.1 [-1.4,
   -0.7] at 79.3%). Episodes losing at least half their posted collateral (R0 16.7%): -1.1 [-1.4, -0.8], -0.8 [-1.2, -0.5],
   -0.4 [-0.8, +0.0]. Collateral destroyed: **worse than the cap**, +0.6 [-0.3, +2.0], +2.7 [+1.0, +4.6], +1.9 [+0.4, +4.0]
   points of R0's destroyed collateral. For scale, the cap itself avoids 17.1%, 48.4% and 68.8% of liquidations at those
   cut rates.
2. **Matched on notional clipped instead**, the gate's liquidation margin over the cap is larger, +8.4 [+6.5, +10.2],
   +12.8 [+10.0, +15.5], +4.8 [+2.7, +7.0], and the USD difference vanishes (+0.1, +0.0, +0.3, all intervals across zero),
   because the model clips small, high-leverage orders: at 33.5% of orders cut it clips 13.5% of increase notional, the
   cap 18.2%. Which interference unit the group charges is a mandate choice; under neither does the learned gate destroy
   less collateral than the cap.
3. **G1 against the arithmetic-only logistic G2, matched on orders cut:** +6.5 [+5.3, +7.7], +8.3 [+6.8, +9.4], +6.2
   [+5.0, +7.3] points of liquidations, collateral destroyed level (-0.1, +0.1, -0.1), episodes losing half -1.1 to -1.6.
   This does **not** show that state and trait are what matter: G2 is the weakest gate in the replay, 2.2-6.2 points of
   liquidations *below* the formula G3 at matched orders cut between 8% and 54% of orders cut, although it matched the full model in the static Brier test.
   As a gate it fails twice: its linear extrapolation overshoots its cut rate in the higher-risk quarter (train q = 10%
   cuts 20.5% of test orders, against 14.9% for G1 and 15.3% for G3), and it refuses 17-25% of the orders it cuts outright
   (G1 8-10%, G3 5-8%; section 4.8), partly because shrinking an add lowers order_vs_S, which carries a negative
   coefficient, so the smaller add scores riskier.
   The honest arithmetic gate is the formula.
4. **G1 against the fit-free formula G3, matched on orders cut:** +2.8 [+1.9, +3.5], +1.9 [+0.8, +3.0], +1.2 [+0.0, +2.7]
   points of liquidations, -1.1, -0.9, -0.5 points of episodes losing half, and **+1.0 [+0.2, +2.3], +3.6 [+2.1, +5.3],
   +3.9 [+2.3, +6.1] points more collateral destroyed**. Matched on notional clipped: +10.5, +14.6, +8.1 points of
   liquidations, USD level.
5. **Where the margin comes from: the trader's own history.** In the 67% (by weight) of episodes whose trader has an
   earlier development episode, G1 beats the cap by +4.8 [+3.2, +6.4], +3.2 [+1.5, +4.9], +2.0 [+0.2, +3.6] and the formula
   by +3.6, +3.3, +1.7 points of liquidations; in the 33% of cold episodes (no trait) by -0.6 [-2.4, +1.4], +0.5 [-1.5,
   +3.2], -0.9 [-3.5, +2.9] and +0.2, -1.2, +1.0 (trader bootstrap; section 4.10). This is the hazard
   experiment's finding (the trader's own liquidation record is the one signal learned beyond arithmetic) surviving the
   replay, and nothing else does.
6. **With the distance monitor**, which by itself avoids 81.0% of liquidations without cutting an order, the learned gate
   adds +0.2 to +1.0 points over cap + monitor and -0.6 to 0.0 over formula + monitor at the three levels (-0.5 to +1.4 and
   -1.2 to +0.1 over all eight thresholds), and destroys 0.5-2.8 points more collateral than the formula team at those levels
   (up to 6.1 at the tightest threshold; section 4.6). If the group deploys the monitor, the choice of entry gate is second
   order, and the formula is at least as good as the learned model.
7. **Distance from perfect foresight.** Refusing the 15.0% of orders whose leg R0 liquidates within 24 h avoids 82.0% of
   liquidations and 21.9% of collateral destroyed. At the same 14.9% of orders cut G1 captures 25% [23, 27] of that
   liquidation gain (cap 21%, formula 21%, logistic 17%, chance 10%), 29% [26, 31] of the gain in episodes losing half,
   and about 0% of the USD gain. At 47% of orders cut G1 still avoids fewer liquidations (69.9%) than the oracle does at
   15%. **Against chance** at the same orders cut and tenths, G1 avoids +12.3, +28.0, +35.6 points more liquidations but
   destroys +5.7, +11.6, +13.8 points *more* collateral: random cuts hit large orders and remove 5-28% of exposure, G1
   0.4-3%.

**Plainly:** the students' learned gate beats the leverage cap on liquidation counts by about 2-3 points of R0's events
at 15-33% of orders cut (up to 13 points if interference is charged as notional clipped), and beats the arithmetic-only
logistic by 6-8 points, with intervals that exclude zero under both bootstraps. It does not beat either rule on
collateral destroyed (it is 2-4 points worse than the cap and the formula in the middle of the range), its margin is
carried by traders with history, and once the distance monitor is running the margin over the cap is about one point and
over the formula nil. The defensible claim for the paper is "a learned memory of the trader's own liquidations buys a
small, measurable reduction in liquidation events per order refused, mostly for returning traders"; the claim "the
learned model is what protects traders" is not supported: the monitor and the arithmetic rules do most of the work.

## 6. Caveats

- **The trader does not react.** A refused or clipped order vanishes; the trader does not top up, re-size, split the
  order, or trade elsewhere. A gate that refuses 10-35% of the orders it cuts in full (section 4.8) is the most exposed to
  this: a real trader might simply resubmit a smaller order. Clipped orders post their full collateral (the conservative
  reading; with collateral scaling with the admitted size a clip would act as a refusal).
- **Simulated liquidations are a model** (72% of recorded liquidations within 5 minutes, 87% within 60, 2.4% false), and
  under a gate they are applied to legs the simulation was not validated on (re-sized legs).
- **One quarter, one regime, no refit.** Q4 2024 liquidated 1.5x more often than the training quarter; G2's linear
  extrapolation overshoots its cut rate most. A rolling refit or recalibration was not tried; thresholds were fixed on Q3.
  The test quarter is the second half of the development period, not the sealed period.
- **The trait is the as-traded history.** Under a policy, a trader's earlier episodes would have gone differently; the
  replay feeds the gate the trader's actual record (as a deployed system would observe it only if the system had not
  been running before).
- **Count versus USD.** The models were fitted on trader-capped decision counts and favour small, high-leverage orders;
  every gate result is better in liquidation counts and per-episode shares than in USD destroyed, which is carried by
  large, well-collateralised legs (wide USD intervals, heavy tails).
- **Interpolated frontiers.** Matched comparisons interpolate linearly between neighbouring arms of a family (9 caps,
  8 thresholds); the curvature between points is not known. Comparisons outside a family's range are not reported.
- **Oracle.** The 24 h oracle runs out of positives at 15.0% of orders; above that it is a ceiling at fewer cuts, not at the
  same cut rate. The episode oracle (19.2%) has the same limit. The oracle's labels come from R0's simulated path.
- **Exposure and closes.** The gates remove little exposure (they clip small orders); the teams' monitor trims are counted
  as episodes trimmed, not as orders cut.

## 7. Files and reproduction

- `policy_lib.py`: the gate agent (features inside the replay, the three scorers, the score cache, the probe, the oracle).
- `thresholds.py` -> `work/thresholds.json` (training-quarter thresholds and the scorer checks).
- `run_policy.py`: per-shard replays with 3 workers; stages `main` (R0 probe, caps, leg stop, G1 / G2 / G3 gates; about 8
  minutes), `match` (chance and oracles, needs `work/match.json`; about 4 minutes), `team` (monitor alone, cap + monitor,
  gate + monitor; about 92 minutes). Outputs `work/arms_{main,match,team}-SHARD.parquet` (one row per episode x arm x seed:
  the engine's summary fields), `work/probe-SHARD.parquet` (every order of R0 with its f = 1 features and scores and its
  oracle labels), `work/kept-SHARD.pkl` (kept tenths of every gate arm), logs `work/run_*.log`.
- `match_setup.py g1_q0.1 g1_q0.22 g1_q0.3` -> `work/match.json`; `check_probe.py` -> `work/check_probe.json`.
- `analyze.py` -> `tables.md`, `results.json` (every arm with both bootstraps, every matched comparison, controls, the
  paper table), `frontier.csv` (family, arm, parameter, the four cost and three harm measures with trader and day
  intervals); `make_paper.py` -> `paper.json`; `build_results.py` assembles this file from `results_src.md` and `tables.md`.
- Re-run from this folder with `python3 -B` and `OMP_NUM_THREADS=1`: `thresholds.py`,
  `run_policy.py main all`, `match_setup.py g1_q0.1 g1_q0.22 g1_q0.3`, `run_policy.py match all`, `run_policy.py team all`,
  `check_probe.py`, `analyze.py`, `make_paper.py`, `build_results.py`.
- Read-only imports: `liquidation_engine/sim_engine_fixed.py` (and through it `real_collateral/common.py`, `legs.py`, their
  `work/` records and calibration), `liquidation_hazard/hazard_model.py`, `work/models.pkl`, `work/episode_traits.parquet`,
  `work/rows_train.parquet`, `work/rows_test.parquet`, `work/preds_test.parquet`.

## 8. Verification (adversarial verifier, 2026-10-23)

**Verdict: corrected.** The pipeline is sound and reproduces exactly. Two of the headline comparisons do not survive
checks the builder did not run:

- **G1 against the cap at 33.5% of orders cut.** The builder interpolated a 9-point cap frontier. The cap frontier is
  jagged, so with 5 more caps the +2.4 [+1.0, +3.7] becomes +1.2 [-0.7, +3.4], which is not significant.
- **G1 against the formula at 47.2%.** The hazard model was fitted on some test-quarter data. Refitted without it, the
  +1.2 [+0.0, +2.7] becomes -0.0 [-1.5, +1.1].

At 14.9% of orders cut, G1's margin over the cap gets larger under both checks: +4.3 [+3.1, +5.6] against the denser
cap grid, and +4.7 [+3.5, +5.9] with the embargoed model. Every other conclusion stands. All verifier code and outputs
are in `verify/`. Nothing the builder wrote was changed, except that this section was appended (also to
`results_src.md`, so a rebuild keeps it) and a `verification` key was added to `paper.json`.

### 8.1 What was re-run and recomputed

| Check | Result |
|---|---|
| Re-ran `run_policy.shard` on 10 shards (00001, 00011, ..., 00091; 1,696 test-quarter episodes), all three stages, same seeds, 2 workers (`verify/rerun10.py`, `verify/compare_rerun.py`) | `arms_main` (35 arms), `arms_match` (9 arms x seeds), `arms_team` (34 arms), `probe-*` and `kept-*` **bit-identical** to the stored files (max abs difference 0 in every numeric column) |
| Independent recomputation from the per-episode rows with my own code and bootstrap seeds (`verify/indep_headline.py`) | R0: $42.77M destroyed of $537.2M posted, 0.5334 venue liquidations per episode, 27.24% of episodes with one, 16.75% losing >= 50%: identical. Every headline paired difference (G1 - cap, G1 - G2, G1 - G3; orders cut and notional clipped; liquidations, destroyed, losing half) has an identical point estimate. Intervals agree within 0.3 points (different seeds) |
| Distance monitor alone, recomputed | 81.0% of liquidations avoided, 89.1% of R0 destroyed, 7.2% losing half, 0 orders cut, 49.4% of episodes trimmed, net -$3.13M: identical |
| Thresholds (`verify/run_extra.py thresholds`) | Recomputed from `rows_train.parquet`: max abs difference 0 from `work/thresholds.json`. That file is time-stamped 01:20:55, before the smoke run (01:23) and the main stage (01:26). No test-quarter number entered them |
| Same episodes and engine for every arm | Every arm has 19,421 rows. `policy_lib` asserts `FIX_REFUSED and FIX_RELFRAC`, every run log reports `engine fixes AB`, and only `sim_engine_fixed` is imported. Logs show 107/107 shards in every stage. No `try/except` in any script |
| Trait look-ahead (`verify/check_lookahead.py`) | All 19,421 test episodes find their trait row (same start). Against a strict recomputation from `real_collateral` static ("earlier episodes that ended by this episode's start"), no counted episode ends after the episode starts, apart from the 1-minute tolerance of `build_rows`. The 16 `t_n_prev` mismatches are pairs of episodes starting in the same minute, where the stored trait is the *more* conservative count |
| Sigma | `pc.sigma[k - 1]`: an EWMA of minute closes through the previous minute, in both `policy_lib` and `build_rows`. `sigma_day` equals the stored rows on 100% of probe orders |
| Does the gate score the state the engine then holds? (`verify/check_state.py`: `LiqReplay._apply_increase` patched in-process, G1 and G2 at q = 0.22, shards 00011 and 00051) | 4,179 admitted orders, 1,726 of them partial tenths: post-order size and collateral equal the engine's leg within 1e-9 relative, and entry price within 1e-6, on **100%**. The liquidation simulation runs on the state that was scored |

### 8.2 Finding 1: the hazard model's training rows reach into the test quarter (look-ahead; small in effect)

`models.pkl` was fitted on every decision of episodes that *start* before 2024-10-01. Many of those episodes run into
Q4:

- **7,463 training decisions are dated in Q4** (2.7% of training weight; the latest is 2024-12-28). Another 8,652 rows
  have a 24 h label window that reaches into Q4.
- **802 of the 12,069 positive `y24` labels are Q4 liquidations.**

So G1 and G2 were fitted partly on the test quarter's market, but G3 and the cap were not. The fix was to re-run G1 and
G2 on all 107 shards with `models_embargo.pkl`, which drops training episodes ending after 2024-09-30 (96,730 rows). Thresholds
were re-fixed from those rows with the same rule and q grid (`verify/run_extra.py`, arms `g1e_q*` and `g2e_q*`).

| Matched on orders cut (points of R0's liquidations; wider of trader / day 95% CI) | Level 1 | Level 2 | Level 3 |
|---|---|---|---|
| Orders cut by G1 / embargoed G1e | 14.9% / 14.9% | 33.5% / 32.8% | 47.2% / 46.9% |
| G1e - G1 (G1 frontier interpolated) | +0.4 [-0.1, +1.0] | +0.1 [-0.6, +0.8] | **-1.2 [-1.9, -0.6]** |
| G1e - cap (builder's 9 caps) | +3.8 [+2.5, +5.0] | +2.4 [+1.0, +3.9] | -0.1 [-2.3, +1.8] |
| G1e - G3 | +3.1 [+2.3, +4.2] | +2.1 [+0.9, +3.2] | **-0.0 [-1.5, +1.1]** (G1: +1.2 [+0.0, +2.7]) |
| G1e - G2e (both embargoed) | +6.3 [+5.2, +7.5] | +7.5 [+6.5, +8.8] | +4.2 [+3.1, +5.1] |
| G1e - G3, collateral destroyed (% of R0) | +1.0 [+0.0, +2.1] | +3.5 [+1.9, +5.3] | +3.9 [+2.7, +5.2] |

The overlap does not inflate G1 at 15-33% of orders cut. At 47%, however, it accounts for all of G1's edge over the
formula.

### 8.3 Finding 2: the cap frontier is jagged, and the 9-point interpolation overstates G1 at 33.5% (material)

Between neighbouring caps from N = 75 to N = 10, liquidations avoided per point of orders cut range from 0.8 to 2.7, because traders'
leverage clusters at round values. Linear interpolation between the builder's caps N = {100, 75, 50, 30, 20, 15, 10, 7,
5} therefore misstates the cap by up to about one point. I added N = 60, 40, 25, 17 and 12 on all 107 shards (same code
path; `verify/run_extra.py`). Their points are in `verify/frontier_extra.csv`.

| Cap | 75 | 60 | 50 | 40 | 30 | 25 | 20 | 17 | 15 | 12 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Orders cut | 11.6% | 16.0% | 18.3% | 27.8% | 32.6% | 35.8% | 44.4% | 48.8% | 51.2% | 58.5% | 62.5% |
| Liq. avoided | 10.0% | 18.0% | 24.2% | 35.1% | 47.1% | 55.9% | 63.4% | 73.6% | 76.5% | 83.2% | 86.5% |
| Destroyed, % of R0 | 100.0% | 99.5% | 98.8% | 96.9% | 93.3% | 90.8% | 87.5% | 84.0% | 82.0% | 76.3% | 71.6% |

**G1 - cap with the 14-point cap frontier** (points; wider of trader / day 95% CI; builder's 9-point value in
parentheses):

| G1 threshold (orders cut) | Liq. avoided | Destroyed, % of R0 | Episodes losing >= 50% |
|---|---|---|---|
| q = 0.03 (4.1%) | +0.9 [+0.3, +1.4] (+0.9) | +0.1 (+0.0) | -0.3 (-0.3) |
| q = 0.06 (9.1%) | +3.4 [+2.6, +4.3] (+3.4) | +0.4 (+0.4) | -0.9 (-0.9) |
| **q = 0.10 (14.9%)** | **+4.3 [+3.1, +5.6]** (+3.3 [+2.1, +4.7]) | +0.4 [-0.6, +1.5] (+0.6) | -1.3 [-1.5, -1.0] (-1.1) |
| q = 0.15 (22.4%) | +4.1 [+2.8, +5.3] (+2.2) | +0.6 [-0.4, +1.7] (+1.3) | -1.2 (-0.9) |
| **q = 0.22 (33.5%)** | **+1.2 [-0.7, +3.4]** (+2.4 [+1.0, +3.7]) | +2.9 [+1.2, +5.1] (+2.7) | -0.6 [-1.0, -0.2] (-0.8) |
| **q = 0.30 (47.2%)** | **-0.1 [-2.3, +1.9]** (+1.0 [-0.6, +2.7]) | +1.9 [+0.0, +3.9] (+1.9) | -0.3 [-0.8, +0.0] (-0.4) |
| q = 0.45 (65.8%) | +0.0 [-1.1, +1.3] (+0.0) | +2.1 (+2.1) | -0.3 (-0.3) |
| q = 0.60 (79.3%) | -1.1 [-1.5, -0.7] (-1.1) | +2.4 (+2.4) | +0.1 (+0.1) |

- **Matched on notional clipped**, the dense grid barely moves anything: +8.4 [+6.6, +9.9], +12.2 [+9.8, +15.0] and
  +4.6 [+2.3, +7.0] points of liquidations, with destroyed +0.1, -0.3 and +0.2 (all n.s.).
- **With the embargoed model**, G1e minus the dense cap is +4.7 [+3.5, +5.9], +2.1 [-0.1, +4.2] and -1.1 [-3.6, +0.9]
  at its three levels.

The G2 and G3 families are threshold sweeps of continuous scores and their frontiers are smooth, so the G1 - G2 and
G1 - G3 comparisons do not have this problem.

**The team frontier is robust.** Dense cap + monitor arms (the same five extra N plus the monitor, all 107 shards;
`verify/run_capmon_dense.py`, `verify/team_dense.py`) give these differences for G1 + monitor minus cap + monitor:

- **Matched on orders cut:** +0.8 [+0.3, +1.2], +0.2 [+0.1, +0.4] and +0.9 [+0.6, +1.3] points of liquidations, with
  destroyed +0.1, +0.6 and -0.7. The builder had +0.9, +0.2, +1.0 and +0.2, +0.5, -0.6.
- **Matched on notional clipped:** +2.1, +0.5 and +1.3 points.

G1 + monitor minus G3 + monitor is unchanged: -0.6 [-0.8, -0.2], -0.1 and +0.0 points of liquidations, and +0.5, +1.3
and +2.8 points of destroyed.

### 8.4 Other checks

- **Returning versus cold traders.** I ran a formal test of the builder's claim (`verify/subset_interaction.py`; paired
  trader bootstrap, builder's cap grid). The difference "G1 margin with history - G1 margin cold" in liquidations is:
  - against the cap: +5.4 [+2.8, +8.0], +2.7 [+0.2, +5.4] and +2.9 [-0.5, +6.5];
  - against G3: +3.4 [+1.6, +5.4], +4.6 [+2.4, +6.9] and +0.7 [-1.8, +2.5].

  The claim holds at the two lower levels, not at the third. "Level with the cap for cold traders" means
  indistinguishable, with intervals of about ±2-3 points.
- **Weights.** I also counted each trader's episodes over the whole development period (`real_collateral` static)
  instead of the test quarter only (`WDEV=1 verify/indep_headline.py`). G1 - cap is then +3.1, +2.3, +0.7 on the
  builder's grid and +4.1, +0.7, -0.5 on the dense grid. G1 - G3 is +2.6, +1.6, +1.0 [-0.4, +2.1]. The conclusions
  are unchanged.
- **Minor points (not corrected):**
  - **Execution price.** The score uses the record's execution price (accepted within 5% of the minute open) as the
    post-order entry, and a strictly pre-trade gate would know only a quote. All three gates do this, as did the
    training rows.
  - **Divide-by-zero warnings.** These come from `policy_lib.py:280` (`leg_share_acct` when collateral <= 0). They
    become NaN, which the model treats as missing, the same as in training.
  - **`paper.json` is not compact** (188 KB; it holds every arm).
  - **Choice of the three paper levels.** `match.json` was written one minute after the main stage finished, and its
    docstring example names q = 0.45 where q = 0.30 was used. All eight thresholds are reported, so this cannot hide a
    result.

### 8.5 Corrected reading for the paper

**Liquidations.** On venue liquidation events at matched orders cut, the learned gate beats the leverage cap by
**+3.4 to +4.3 points of R0's liquidations between 9% and 22% of orders cut** (+4.3 [+3.1, +5.6] at 14.9%; +4.7 with
the embargoed model). It does **not** beat the cap at 33.5% (+1.2 [-0.7, +3.4]) or above. Matched on notional clipped,
the margin is +8.4, +12.2 and +4.6 points at the three paper levels.

**Against the logistic and the formula.**
- It beats the arithmetic-only logistic by +6 to +8 points; G2 is a weak gate.
- It beats the formula G3 by +2.8 and +1.9 points at 14.9% and 33.5% (embargoed: +3.1, +2.1). The +1.2 at 47% vanishes
  with the embargoed model.

**Collateral destroyed.** The gate is not better than the cap and is worse than the formula: +2.9 [+1.2, +5.1] and
+3.6 [+2.1, +5.5] points of R0's destroyed collateral at 33.5%.

**With the distance monitor** the gate adds +0.2 to +0.9 points over cap + monitor and nothing over formula + monitor.

**Where the margin comes from.** It is significantly larger for returning traders at 15-33% of orders cut.

### 8.6 Verifier files

- **Scripts in `verify/`:**
  - `rerun10.py` and `compare_rerun.py`: the 10-shard re-run.
  - `check_lookahead.py`: traits and training window.
  - `check_state.py`: scored state against the engine's state.
  - `indep_headline.py`: independent headline, dense caps, embargo, `WDEV` weights.
  - `run_extra.py`: embargo thresholds, the `g1e` / `g2e` gates and the dense caps, all shards.
  - `run_capmon_dense.py` and `team_dense.py`: the team against dense cap + monitor.
  - `subset_interaction.py`: history against cold.
  - `frontier_extra.py`: writes `frontier_extra.csv`.
- **Outputs in `verify/work/`:**
  - `arms_extra-*.parquet` and `arms_capmonx-*.parquet` (107 shards each, 19,421 episodes);
  - `thresholds_embargo.json`, `lookahead.json`, `check_state.json`, `indep_headline_*.json`, `team_dense.json`,
    `subset_interaction.json`;
  - the 10-shard re-run outputs and logs.
- **Compute:** about 45 minutes of replay wall time at 2 workers. Only test-quarter episodes were replayed; no 2025+
  data was read.
