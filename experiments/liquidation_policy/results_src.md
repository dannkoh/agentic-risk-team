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

<<section: T. Thresholds>>

The quarter shift matters: every score cuts more in October-December than its training quantile (the test quarter
liquidates 1.5x more often, hazard results.md 4.4). The linear G2 overshoots most (train q = 10% cuts 20.5% of test
orders, against 14.9% for G1 and 15.3% for G3), so equal thresholds are not equal interference; every comparison below is
made at matched cost.

### 4.2 Every arm

<<section: A. Every arm>>

### 4.3 Headline: paired differences at three interference levels

<<section: F. Headline>>

### 4.4 Gates against the leg-cap frontier, at every threshold

**Matched on orders cut** (each gate arm against the leg-cap frontier interpolated at its own orders cut):

<<section: Gate minus leg-cap frontier, matched on orders cut>>

**Matched on notional clipped:**

<<section: Gate minus leg-cap frontier, matched on notional clipped>>

### 4.5 G1 against G2 and G3, at every threshold

**Matched on orders cut** (the G2 and G3 frontiers interpolated at G1's orders cut; the last rows compare G2 with G3):

<<section: G1 minus G2 and G1 minus G3 (their frontiers interpolated at G1), matched on orders cut>>

**Matched on notional clipped:**

<<section: G1 minus G2 and G1 minus G3 (their frontiers interpolated at G1), matched on notional clipped>>

### 4.6 The team: gate + distance monitor against cap + monitor

**Each team against the cap + monitor frontier, matched on orders cut:**

<<section: Team (gate + monitor) minus cap + monitor frontier, matched on orders cut>>

**Matched on notional clipped:**

<<section: Team (gate + monitor) minus cap + monitor frontier, matched on notional clipped>>

**G1 team against the G2 and G3 teams, matched on orders cut:**

<<section: G1 team minus G2 / G3 team, matched on orders cut>>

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

<<section: C. Chance and oracle>>

### 4.8 How the gates cut

<<section: E. How the gates cut>>

### 4.9 Table for the paper: arms at three matched interference levels

<<section: D. Paper table>>

### 4.10 Where G1's margin comes from: returning versus cold traders

The same comparisons inside two subsets of episodes, each with its own R0 baseline and frontiers (trader bootstrap):

<<section: G. Subsets>>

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
