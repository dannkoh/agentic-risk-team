# The simulated-liquidation engine and the rule frontier on the liquidation objective

Development period only (episodes starting 2024-07-01 .. 2025-01-01 and ending by 2025-01-01): 53,701 episodes, 29,672
traders. No 2025+ price, funding or trade data was read. All code and outputs are in this folder; the real-collateral
experiment's modules and work files are imported read-only and were not changed.

## 1. Question

The group's new mandate says: the risk event is the venue liquidating a position (a leg's remaining collateral reaching GMX's
minimum) and the harm is the trader's posted collateral destroyed. The real-collateral experiment measured that harm as
traded and showed that GMX liquidations can be re-simulated from price, size, entry and collateral (86.7% within 60 minutes).
It did not need the simulation, because a stop-only arm is exactly as traded until the stop. Any rule that changes a leg's
size (a cap at entry, a refused add, a trim) does need it: the recorded liquidations are no longer the right events for a
leg that is smaller than it was. This experiment therefore

1. builds the engine in which every held leg is liquidated by the venue rule from its own state under any policy, and
   validates it on the as-traded path against the record ledger ($85.4M destroyed) and against `legs.simulate`'s
   reproduction statistics, leg by leg;
2. replays the candidate rules of the new mandate in it: sizing at entry (R2), refusing adds to a sinking leg (R3), closing a
   leg before the venue does (R1), trimming at a cadence to keep the liquidation price away (R4), plus the first-book ceiling
   (R5), a chance control (R6), two combinations (R7) and the old declared-capital system (R8), each with its harm and its
   interference reported in separate parts;
3. decides which single rule and which combination protect most per unit of interference, and how much of the liquidation
   harm is reachable by sizing at entry rather than by acting later.

## 2. Definitions and every assumption

**Data and weights.** Development period only: the group's 53,701 episodes (29,672 traders) that start and end in H2 2024,
their fill-eligible GMX records (`real_collateral/work/records-*.parquet`, parsed by `common.parse_item`), Binance BTCUSDT /
ETHUSDT minute opens, highs, lows and closes and Binance funding up to 2025-01-01 (`common.DevPrices`; no 2025 row is read).
Every episode summary weights an episode by w = min(1, 10 / n), n = the trader's development episodes; legs carry their
episode's weight. 95% intervals: 200 bootstrap draws resampling whole traders (seed 0), the same draws for every arm, so
paired differences are paired. USD totals are trader-capped weighted sums.

**The risk event and the harm.** A *leg* is one GMX position lifetime (the engine's `leg_id`; a position re-opened by a
later recorded add after the engine liquidated it is a second lifetime of the same id). The *risk event* is the venue
liquidating a leg: its remaining collateral reaching GMX's minimum. The *harm* is the trader's posted collateral destroyed,
per leg lifetime: destroyed = max(0, wallet in - wallet out), summed over legs (isolated margin: a gain on one leg does not
offset a loss on another). *Wallet in* = the collateral the trader put behind the leg (V1: gross collateral added before the
margin fee; V2: net collateral added plus the charges GMX took from it) plus top-ups revealed by a gap between a record's
pre-collateral and the leg's previous post-collateral. *Wallet out* = proceeds of reductions (collateral released + realised
PnL - charges, floored at 0), revealed withdrawals, the remainder returned at a liquidation, the remaining collateral at a
policy close, and the value of a leg still held at the end. All as in the real-collateral experiment (its results.md,
section 2), whose ledger this engine reproduces to the dollar when it applies the recorded liquidations (R0r).

**The engine (`sim_engine.LiqReplay`, a subclass of the shared `pretrade.fast_replay.Replay`).** The parent keeps the
group's one declared-capital cross-margin account per episode (used only by the old-mandate arms R8 and the account-level
R1 line, and for the declared-line statistics reported for continuity). The subclass adds a per-leg isolated-margin book:

- *State per leg*: size S (USD at entry), average entry E, collateral C (USD at a reference minute; V2 collateral in a
  non-stable token moves with its underlying's Binance price, keeping the record's token / underlying ratio), protocol,
  market, side, holding-cost reference. While the leg is exactly as recorded (every increase admitted in full, no trim), its
  state after each applied record is the record's own post state (GMX's size, average price and collateral) and its flows are
  the record ledger's. Once a policy has clipped or trimmed it, the engine carries the state: an admitted increase adds
  f x dS at the record's execution price (derived from the record: the entry for a first increase, size / tokens added for
  an add, the base PnL for a reduction; the Binance open when the derived price is more than 5% away or missing), charges the
  position fee (7 bp V2, 10 bp V1) on the admitted size and settles the modelled holding cost into collateral; a recorded
  reduction takes its recorded fraction of what is held, valued at the record's execution price, releases the record's own
  fraction of collateral (all of it at a full close), and pays the trader collateral released + max(PnL, 0), with losses and
  fees taken from the leg's collateral.
- *Venue rule, every minute while held*: remaining = C + side x S x (P / E - 1) - closing fee (7 bp V2 / 10 bp V1 of S)
  - holding cost accrued since the reference (`legs.Calibration`: per-market, per-side V2 borrowing + funding curves; V1
  cumulative funding per collateral token). V2 liquidates when remaining <= max(0.5% x S, $1); V1 when
  C + min(PnL, 0) - fee - accrued < $5. P is the minute's adverse extreme (low for a long, high for a short; the primary
  variant, as `legs.simulate`'s `venue` / `hl`) or the minute open (sensitivity). The check runs over every minute between
  events with array arithmetic, and on the minute of each event after the trader's orders of that minute. The record's own
  `source_liquidation` items are skipped. Recorded reductions still apply as fractions of what is held; a reduction on a leg
  the venue has already liquidated does nothing.
- *What a liquidation destroys*: the leg's wallet in minus what is returned. Main measure: V2 returns min(remaining at the
  minute open, the threshold max(0.5% x S, $1)), floored at 0 (the liquidation fires at the threshold; GMX's own remainders at
  recorded liquidations have median 0.46% of S); V1 returns nothing. Upper bound (`destroyed_ub`): nothing returned.
- *Policy actions*: a leg stop or an account stop closes the leg at the minute open and returns its remaining collateral
  (floored at 0); a trim keeps the collateral in the leg (that is what moves the liquidation price away), realises the PnL of
  the part closed into the collateral and charges the closing fee on it; the account stop locks the episode (every later
  increase is refused), as in the group's engine. Policies act at minute opens, before the trader's orders of that minute; the
  venue's extreme comes after them.
- *Clipped increases*: the trader is taken to post the record's full collateral behind the smaller size (main; this is the
  clip's whole effect: lower leverage). Bracket (`collateral='scaled'`): the posted collateral scales with the admitted
  fraction; for a fresh leg this makes a cap binary (scaling size and collateral together leaves the leverage unchanged, so
  an order above the cap is refused in full), so the bracket is a refusal rule, not a clip. A refused order (fraction 0) posts
  nothing; a revealed top-up is posted in full in both conventions.
- *Window*: minutes from the episode's start to its `end_ms` plus 60 minutes (clamped to 2025-01-01). An episode whose last
  record is a liquidation ends at that record's time, so the liquidation minute itself lies past `end_ms`; the extension
  covers it and the venue's grace, as `legs.simulate` does. Legs still held at the extended end are valued there (remaining
  collateral, floored at 0). The declared account is marked over the same window.
- *Frictionless*: no account-level initial-margin rejection or maintenance close-out (legs are isolated; the declared
  account's close-out was shown to be an artifact in the real-collateral experiment). The R8 declared stop is therefore the
  frictionless variant, which differs from the shared-engine stop by at most 0.5 points on every measure there.
- *Carry-in legs* (115, first record not an increase) and legs with an unvalued state (none) are not tracked in the book,
  as in the ledger; the shared engine still applies their records to the declared account. The 519 "hidden carry-in" legs
  (first record an increase on an already-open position) are adopted with the record's full post state, as the ledger does
  (its known +1.4% bias on destroyed, real-collateral results.md 10.4).

**Arms** (all in this engine; declared capital sets only the declared account's starting equity):

| Arm | Rule |
|---|---|
| R0 | as traded, simulated liquidations (the reference for every "% of as traded") |
| R0r | as traded, recorded liquidations and no simulation (the ledger) |
| R1 leg f | close a leg at the first minute open where remaining <= f x its collateral, f in {50%, 25%}; no lock |
| R1 account phi | flatten and lock when declared equity - declared capital <= -phi x K, K = running peak of net committed collateral over applied records (the real-collateral arms), phi in {25%, 50%} |
| R2 leg N | clip an increase to the largest tenth with (held S + f x dS) <= N x (collateral behind the leg after the order), N in {5, 10, 20, 50}; a record without collateral is admitted |
| R2 account N | the same with the sum of held S and the sum of collateral over held legs |
| R3 g | refuse an increase to a held leg whose remaining / collateral < g at the open, g in {75%, 50%}; R3 loss: refuse when the unrealised loss exceeds 25% of the leg's collateral; a fresh leg is always admitted |
| R4 m, cadence | every 15 or 120 minutes, trim each leg to the largest tenth h with remaining >= m x h x S, m in {2%, 5%} (collateral stays in the leg) |
| R5 | admit only the increases of the episode's first decision minute |
| R6 | random cuts at R2 10x's cut rate, fractions drawn from R2 10x's kept tenths (10 seeds, averaged per episode) |
| R7a | R2 leg 10x + R3 50% + R1 leg 50% |
| R7b | R2 leg 20x + R4 5% every 15 minutes |
| R8 | the declared 10% running-peak stop with lock; and the stop + the closed-form CPPI monitor at gamma = 1% every 120 minutes (`analysis/cppi.py`, EWMA covariance half-life 60 minutes) |
| brackets | R2 leg N and R7a, R7b with collateral scaled to the admitted size |
| sensitivity | R0, R1 leg 50%, R2 leg 10x, R4 5%/15, R7a with the venue check at the minute open (first 20 shards, 10,090 episodes) |

**Interference** (separate parts, never summed): share of increase orders cut (refused or clipped, including orders
refused by a lock); share of as-traded increase notional clipped or refused; episodes stopped by an account-level stop
(lock); episodes in which the policy closed at least one leg (leg stop, trim to zero, account stop); episodes with at
least one trim; exposure (gross notional x minutes, declared account at Binance opens) removed relative to R0.

**Harm measures**: collateral destroyed (USD and % of R0, with intervals); venue liquidation events per episode and share
of episodes with one; "liquidations avoided" = 1 - events / R0's events; liquidated collateral (collateral in legs the venue
liquidated); share of episodes losing >= 50% of the collateral they posted in that arm; mean share of own posted collateral
destroyed; net cash result (wallet out - wallet in, summed over legs: the trader's PnL in posted-collateral terms) as the
cost, and its difference from R0.

**Assumptions to keep in mind.** Refused orders vanish and the trader does not react (no re-sizing, no top-up, no
re-entry elsewhere); later recorded orders are applied as recorded (reductions as fractions of what is held); prices are
Binance minute data, not GMX's oracle; the V2 liquidation remainder is returned to the trader (main measure); holding costs
and the 0.5% factor are the real-collateral experiment's in-sample calibration; price impact is ignored on engine-valued
closes; the engine's own fills (clipped legs) use record-derived execution prices.

## 3. Sanity checks

| Check | Result |
|---|---|
| R0r (recorded liquidations, no simulation, window not extended) against the record ledger, first 3 shards, 1,312 episodes (`check_engine.py 3`) | destroyed $0.8833M in both; one episode differs, by $6.25 (a 28-second episode whose two records fall at its end minute, which the engine never applies) |
| R0r against the shared engine's frictionless as-traded rows (`real_collateral/work/arms_b`, `as_traded_nf`), same 1,312 episodes | reached, max drawdown, final equity and exposure identical on every episode (max difference 0) |
| R0r, all 53,701 episodes, window extended by 60 minutes | destroyed $85.384M against the ledger's $85.415M (trader-capped); 413 episodes differ by more than $1 (total $108,626 unweighted, largest $28,242): legs still held at the episode's end are valued 60 minutes later, and the records of the end minute are now applied |
| Engine's first simulated liquidation minute against `legs.simulate` (`venue`, `hl`), all 135,276 non-carry-in legs | both fire on 22,060 legs, the same minute on all 22,060; `legs.simulate` only: 6 legs; engine only: 181 (legs held past a record the engine does not apply or into the 60-minute extension) |
| Reproduction statistics, trader-capped | within 5 min 72.0% / 72.0%, within 60 min 86.7% / 86.7%, early 11.4% / 11.4%, late or never 1.9% / 1.9%, false 2.44% / 2.43%, precision 77.0% / 77.1% (engine / `legs.simulate`) |
| R8 declared stop against the real-collateral `stop_nf` arm, 3 shards | same stop minute on 98.6% of episodes; the rest differ because the simulated liquidations move the declared account's equity path (stopped 13.2% vs 13.7%) |
| Declared-account baselines (continuity) | R0r reaches the declared line in 15.1% of episodes, as the frictionless shared engine does (stop_nf 15.1%; the shared engine with its margin rules 14.93%) |
| Chance matching | R2 10x sized 202,948 orders and cut 58.95% of them; the kept tenths among cut orders: 0.1 29.1%, 0.2 21.5%, 0.4 13.1%, 0.5 8.1%, 0.6 7.8%, 0.3 7.3%, 0.9 3.8%, 0.7 3.6%, 0.0 2.9%, 0.8 2.8% |

## 4. Step 1 - the engine on the as-traded path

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

**Reading.** With the recorded liquidations applied the engine is the ledger ($85.384M against $85.415M; the residue is the
60-minute window extension on legs held at the end). With the venue rule replacing the recorded liquidations it destroys
**$82.9M [69.7, 95.6], 97.1% [94.3, 99.6] of the ledger**, with 16% more liquidation events than the record (0.406 against
0.349 per episode; 20.2% of episodes against 18.6%). The leg-by-leg reproduction is `legs.simulate`'s to the decimal
(72.0% within 5 minutes, 86.7% within 60, 2.44% false), as it must be: the same rule, the same states, the same minutes; the
181 extra engine firings are legs the engine holds longer (past a record it does not apply, or into the extension). The 2.9%
shortfall has four parts: the engine returns the 0.5%-of-size threshold at a V2 liquidation where GMX returned 0.46% at the
median (-$1.1M on reproduced legs); on legs liquidated more than an hour early the top-ups the trader made before the real
liquidation are not posted (-$1.5M, of which $0.4M is revealed at the skipped record) while the trader's later recorded
adds re-open 1,543 of these positions and lose $1.9M there; the 2,855 false liquidations destroy $1.8M less than the ledger,
because those legs were closed by the trader at a loss near the liquidation price anyway (39% within 5 minutes of their
recorded close) and the engine returns the threshold remainder. The engine's own convention therefore runs about 3 points
below the record on USD and 16% above it on event counts; every arm below is compared with R0, the same convention.

## 5. Step 2 - the arms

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

## 6. Frontier, paired differences, controls and sensitivities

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

**Reading the open-price sensitivity.** Checking the venue rule at the minute open instead of the adverse extreme changes R0
little (destroyed +2%, events -13%) and R2, R4, R7a little. It changes R1 a lot: the leg stop at 50% of collateral avoids
56.9% of liquidations under the extreme check and 98.3% under the open check. The reason is leverage: at 50x the collateral
is 2% of size, so "half the collateral left" (1% of size) is half a minute's move away from the venue's line (0.5% of size),
and the minute's extreme crosses both before the policy's next look at the open. A pre-liquidation stop protects a leg only
if the policy reacts faster than the price can travel the gap; the two numbers bracket the truth for a one-minute reaction.

## 7. What this decides

1. **The engine works and can be used for size-changing rules.** It reproduces the record ledger exactly when it applies the
   recorded liquidations and `legs.simulate`'s liquidation minutes exactly when it simulates them; its as-traded total is
   97.1% [94.3, 99.6] of the ledger, with the gap accounted for. `sim_engine.replay_episode(episode, policy)` is the
   interface for the learned-policy work.

2. **Which single rule protects most per unit of interference depends on which harm is meant, and the two harms disagree.**
   On the liquidation objective the rule is the **leg cap at entry (R2)**: at 10x it removes 81.2% [80.2, 82.3] of venue
   liquidations and 28.7 points [24.5, 32.8] of collateral destroyed, cuts the share of episodes losing half their
   collateral from 13.1% to 4.0% and the mean share destroyed from 14.8% to 7.4%, for 57.4% of increase orders cut, 48.8%
   of increase notional clipped and 9.5% of exposure removed, and it costs the traders nothing in cash (net PnL +$7.5M
   [+4.7, +9.9]: the clipped parts lost money). At 20x it removes 58.8% of liquidations and 13.9 points of destroyed for
   41.8% / 30.6% / 1.0%; at 5x, 94.1% and 51.5 points for 73.0% / 68.3% / 31.3%. Account-level caps are the same to within
   two points. Against random cuts at its own rate and tenths (R6), the 10x cap removes 36.7 points [35.7, 37.9] more of the
   liquidation events but 8.0 points [3.6, 12.3] *less* of the USD destroyed: it targets the thin legs, and the USD is
   carried by well-collateralised legs that lose without being liquidated. So in USD a cap is not better than chance; in
   liquidations it is the best single rule, and the difference is the mandate's choice of harm, as the real-collateral
   verifier already found for the collateral line.

3. **Later action reaches liquidation events but not the collateral.** The distance monitor (R4) is the cheapest rule per unit
   of exposure: trimming every 15 minutes to keep remaining / size >= 2% removes 54.7% [53.7, 55.9] of liquidations for
   0.8% of exposure removed and no order cut, and the 5% version removes 77.6% [76.8, 78.4] for 5.8% of exposure, with
   13.1 points [11.3, 15.1] of destroyed; its cash cost is small and not significant (-$1.4M [-4.2, +1.2]). The
   pre-liquidation leg stop (R1) at 50% of collateral removes 54.9% of liquidations but 5.6 points [-0.8, +10.5] of
   destroyed, not significant, and costs $6.5M [-2.8, +23.6] of cash: it moves the loss from the venue to the stop. Of the
   $34.7M destroyed on liquidated legs as traded, R2 10x removes $16.7M of it and $23.8M overall; R4 5%/15 removes $23.5M of
   it but only $10.8M overall; R1 50% removes $29.8M of it and $4.6M overall. **Refusing adds to a sinking leg (R3) raises
   liquidation events (+6.2% [+5.5, +6.8] at g = 75%)**: on GMX an add to a losing position carries collateral, and that
   collateral is what keeps the leg alive; refusing it leaves the leg thinner. R3 lowers USD destroyed (-9.3 points) only
   because less money is posted, and it saves $14.8M [10.6, 20.6] of cash, which is price direction in a +50% half-year,
   not protection.

4. **The combination.** R7b (cap at 20x + distance 5% every 15 minutes) removes 88.5% [87.6, 89.3] of liquidations and 18.4
   points [15.8, 21.3] of destroyed, cuts the share of episodes losing half their collateral to 5.6%, for 39.9% of orders,
   30.0% of notional and 5.5% of exposure, with no cash cost (+$3.3M [-0.1, +5.8]). R7a (cap 10x + no adds below 50% + leg
   stop 50%) removes 99.1% of liquidations (0.3% of episodes still see one) and 32.1 points of destroyed for 57.4% / 48.8%
   / 30.1%. Per unit of interference R7b is the recommendation; R7a is the ceiling.

5. **Where the old system stands.** The declared 10% stop with lock removes 25.8% [24.0, 27.5] of liquidations and 36.3
   points of destroyed, for 22.7% of orders, 28.4% of notional and 55.6% of exposure removed; the CPPI monitor adds 1.5
   points of liquidations avoided. Its USD saving comes from the lock removing exposure, not from reaching liquidations: a
   20x cap removes 2.3x as many liquidations with similar orders cut and 1% of exposure. The first-book ceiling (R5) shows
   how much of everything is in the later adds: 79.1 points of destroyed, 66.6% of liquidations and $65.6M [46.7, 81.1] of
   the traders' cash, at 72% of orders, 83% of notional and 73% of exposure.

6. **What the bracket says.** If a clipped trader posted collateral in proportion to the admitted size instead of in full, a
   cap would be a refusal rule (a scaled order has the same leverage), clip 70% of notional at 10x instead of 49%, and
   destroy 48.9% of R0 instead of 71.3% because $221M less is posted. The main convention (same collateral, smaller size)
   is the conservative reading of what a cap does.

## 8. Caveats

- **Counterfactual reactions are not modelled.** A refused or clipped order vanishes; a trader whose leg was closed by a
  stop or trimmed by a monitor does not re-enter, top up or move to another venue. The record's later orders are applied as
  recorded. This is the group's convention in every replay and it cuts both ways: R3's result (refusing adds to a sinking leg
  raises liquidations because the add carried collateral) assumes the trader would not post that collateral as a plain
  top-up instead; R2's result assumes the trader posts the same collateral behind a smaller size (the bracket where the
  collateral scales shows a cap would then act as a refusal of every order above N x).
- **Simulated liquidations are a model.** 72% of recorded liquidations are reproduced within 5 minutes and 87% within 60; 11%
  fire more than an hour early and 2.4% of other legs are liquidated falsely (precision 77%). On the as-traded path these
  errors change the total destroyed by a few percent (section 3 decomposes it). Under a policy the same model is applied to
  legs it has not been validated on (smaller, re-sized legs), and long-held legs are the least reliable (real-collateral
  results.md, section 5). Holding costs and the 0.5% factor are in-sample market-level calibrations.
- **Prices and fills.** Binance minute data, not GMX's oracle; engine fills of clipped legs at record-derived execution prices
  (within 0.2% of the Binance open at the median); price impact ignored on engine-valued closes; policies act at minute
  opens, the venue at the minute's extreme.
- **USD totals are heavy-tailed** and dominated by a few large accounts (wide intervals, trader bootstrap); the per-episode
  share measures are the complement and sometimes point the other way (R1 leg stops lower the mean share destroyed while
  raising the USD total).
- **The development half-year is one regime** (BTC +50%): the cost of pre-liquidation stops (recoveries forgone) and the sign
  of the net-PnL changes are period-specific; long/short mix and holding costs too.
- **V2 remainders** are treated as returned in the main measure (upper bound: lost); whether GMX sent them to the wallet is
  not verified in the evidence.
- **The declared account is kept only for continuity**: its line and p99 drawdown say nothing about collateral harm (rank
  correlation 0.26 in the real-collateral experiment).
- **Not done tonight**: the minute-open sensitivity and the brackets ran on the arms named in section 2, not on every arm; no
  per-trader or per-protocol breakdown of the frontier; no sweep of R4's cadence below 15 minutes or of R1 between 25% and 50%.

## 9. Files

- `sim_engine.py` - the engine (`LiqReplay`), `LiqPolicy`, `prepare_records`, `replay_episode(episode, policy, ...) ->
  summary dict` (with `keep_legs=True`, per-leg rows), the rule factories (`leg_cap`, `account_cap`, `no_adds_sinking`,
  `distance_monitor`, `first_book`, `chance`, `combine`, `cppi_monitor`) and `arms()`.
- `run_arms.py` - per-shard replays, 2 workers: `main` (every arm, R0 leg rows, R2 10x kept fractions), `chance 107 10`,
  `open 20`. Outputs `work/arms_{main,chance,open}-*.parquet`, `work/legs_R0-*.parquet`, `work/kept-*.pkl`,
  `work/chance_match.pkl`, logs `work/run_*.log`.
- `check_engine.py` - the smoke checks (ledger reproduction, leg-by-leg agreement with `legs.simulate`, timing) on the first
  shards: `python -B check_engine.py 3`.
- `analyze.py` - every table (`tables.md`), all numbers with intervals (`results.json`), the headline numbers (`paper.json`).
- Re-run, from this folder with `python3 -B` and `OMP_NUM_THREADS=2`: `run_arms.py main`,
  `run_arms.py chance 107 10`, `run_arms.py open 20`, `analyze.py` (about 50 + 10 + 2 minutes with 2 workers).
- Imports (read-only) from `../real_collateral`: `common.py` (DevPrices, parse_item, constants) and `legs.py`
  (`Calibration`, `leg_states`), and its `work/records-*.parquet`, `work/calibration.npz`, `work/static-*.parquet`,
  `work/legs-*.parquet`. Nothing there was changed.



## 10. Verification (adversarial re-check, 2026-10-22)

Re-run from this folder with at most 2 worker processes, development data only. Verifier code and outputs are in
`verify/` and `sim_engine_fixed.py`; the builder's scripts, `work/`, `tables.md`, `results.json` and `paper.json` were
not changed. Verdict: **the engine validation and the R0, R1, R2, R4, R7b and R8 numbers hold (reproduced exactly and
recomputed independently); one accounting bug contaminates every arm that refuses orders outright (R3, R5, R7a, and
mildly R2, R6, R7b), and two conclusions are not supported by the numbers as stated.** The bug is fixed in
`sim_engine_fixed.py`; corrected full-sample tables are in 10.4 and `verify/tables_fixed.md`.

### 10.1 Reproduction

- `check_engine.py 3`: identical to section 3 (R0r = ledger $0.8833M, one episode differs by $6.25; 308 of 308 common
  legs fire within a minute of `legs.simulate`).
- `run_arms.py main` re-run with the unchanged `sim_engine.py` on shards 00001-00012 (5,539 episodes, 32 arms,
  `verify/run_arms_fixed.py orig main 12`): every numeric column of every arm identical to the builder's
  `work/arms_main-*.parquet` (max abs difference 0). The engine is deterministic and the builder's files are what the
  code produces.
- `analyze.py`'s aggregation re-done with my own weights (recomputed from the episode pickles), my own trader bootstrap
  (seed 0, 200 draws) and no shared code (`verify/reagg.py`): 53,701 episodes, 29,672 traders; R0 destroyed
  $82.9182M, 0.4063 events per episode, 20.2% of episodes; ledger $85.4150M; R2 10x 71.3% [67.2, 75.5] / 81.2%
  [80.2, 82.3] / 57.4% / 48.8% / 9.5% / +$7.5M [4.7, 9.9]; R4 5%/15 86.9% / 77.6%; R7b 81.6% / 88.5%; R8 63.7% /
  25.8% / 55.6% exposure. All to the decimal. The "same firing minute on 22,060 of 22,060 common legs" is exact to the
  millisecond (not merely within a minute); 181 engine-only, 6 simulate-only.

### 10.2 Independent recomputation (own code, no `sim_engine`; `verify/indep.py`, shards 00001-00012)

| Number | Engine | Verifier (independent) |
|---|---|---|
| R0 destroyed per first-lifetime leg, rebuilt from the records and `legs.simulate`'s first `venue_hl` minute (wallet in up to that minute - wallet out before it - the V2 threshold remainder; the ledger otherwise) | $6.5465M | $6.5450M; 99.3% of 12,672 legs within $1, 98.2% within 1%; the rest are legs held past the episode's end (valued 60 minutes later by the engine) |
| R2 10x cut decisions, recomputed from the records alone on the 4,597 episodes (83%) whose increases all open fresh legs | 3,367 orders cut, $146.934M clipped | 3,367 and $146.934M; identical count on 100% of episodes, max per-episode notional difference $0.00 |
| R2 10x on the 3,872 "simple" episodes (every leg = one increase, then nothing or one full close): my own minute-by-minute venue simulation of the capped legs | 8 liquidation events (65 as traded), destroyed $0.6616M | 8 events, identical on 100% of episodes; destroyed $0.6611M, 94% of episodes within $1 |

### 10.3 Material bug: a refused order re-enters the leg at its next recorded reduction

In `LiqReplay._instruction`, an increase the policy refuses in full (`keep <= 0`) returns before `_apply_increase`, so a
held leg keeps `exact=True` with its pre-order state. `_apply_reduction` trusts `exact` and, at the leg's next recorded
reduction, loads the record's real post-state (size, collateral) and credits the record's real proceeds, which belong to
the real position *including the refused add*. The refused size and collateral silently come back; wallet-out is credited
with collateral that was never posted; destroyed is understated and net PnL overstated. Example (shard 00001,
`0x06d4f27d...` episode 12): as traded the leg posts $39,234 and gets back $21,763 (destroyed $17,471); with the second
add ($19,706 of collateral) refused, the builder's engine posts $19,528 but still pays out $21,763 -> destroyed $0 and a
$2,235 "gain". A second, smaller inconsistency: the revealed collateral-only top-up of a refused record is dropped
although the deposit was not part of the refused order.

`sim_engine_fixed.py` (switch `LIQ_FIXES`, default `AB`): **A** a refused increase on a held leg makes the leg carried
at its own state, posts nothing for the order and applies the record's revealed top-up / withdrawal; **B** (minor) the
released-collateral fraction of a partial reduction on a carried leg is `(pre - post + min(PnL, 0) - fees) / pre`
instead of `(pre - post) / pre`, which on GMX includes the loss and fees taken from collateral and was then subtracted a
second time (the leg's total value was conserved, only the split between paid out and kept changed, so carried legs
were liquidated a little too often). The as-traded run is unaffected by A (no refusals) and changed by B only on the
1,543 re-opened second lifetimes.

Effect on shards 00001-00012 (5,539 episodes, full-sample weights; `verify/compare.py`, `verify/compare_tables.md`):

12 shards (5539 episodes; full-sample weights), builder / fixed_A / fixed_AB:

| Arm | Destroyed, % of R0 | Liq. avoided | Orders cut | Exposure removed | Net PnL vs R0 $M | Refused orders that hit a held leg (fixed_AB) | Their revealed top-ups $M |
|---|---|---|---|---|---|---|---|
| R0_as_traded | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | 0.0% / 0.0% / 0.0% | 0.0% / 0.0% / 0.0% | +0.00 / +0.00 / +0.00 | 0 | 0.000 |
| R0r_recorded | 107.0% / 107.0% / 107.0% | 100.0% / 100.0% / 100.0% | 0.0% / 0.0% / 0.0% | -5.0% / -5.0% / -5.0% | -0.39 / -0.39 / -0.38 | 0 | 0.000 |
| R1_leg_f50 | 102.4% / 102.4% / 102.4% | 56.2% / 56.2% / 56.3% | 0.0% / 0.0% / 0.0% | 21.3% / 21.3% / 21.2% | -1.58 / -1.58 / -1.57 | 0 | 0.000 |
| R1_acct_phi25 | 49.8% / 49.8% / 49.8% | 85.5% / 85.5% / 85.5% | 37.8% / 37.8% / 37.8% | 71.3% / 71.3% / 71.3% | -0.58 / -0.58 / -0.58 | 0 | 0.000 |
| R2_leg_N5 | 42.5% / 42.5% / 42.7% | 92.8% / 92.3% / 92.8% | 70.0% / 70.0% / 69.8% | 34.1% / 34.1% / 33.6% | +0.49 / +0.46 / +0.52 | 915 | 0.026 |
| R2_leg_N10 | 68.2% / 68.4% / 68.5% | 81.2% / 81.0% / 81.7% | 55.4% / 55.4% / 55.0% | 15.1% / 15.0% / 14.1% | +0.19 / +0.18 / +0.33 | 412 | 0.000 |
| R2_leg_N20 | 84.4% / 84.5% / 84.5% | 58.6% / 58.4% / 59.4% | 41.3% / 41.4% / 40.8% | 3.8% / 3.8% / 3.5% | +0.17 / +0.16 / +0.16 | 250 | 0.000 |
| R2_leg_N50 | 98.9% / 98.9% / 99.0% | 23.2% / 23.1% / 23.6% | 17.0% / 17.0% / 16.8% | -0.4% / -0.4% / -0.4% | +0.02 / +0.02 / +0.01 | 86 | 0.000 |
| R3_g75 | 98.9% / 100.3% / 100.2% | -6.6% / -8.1% / -6.6% | 5.0% / 4.9% / 4.8% | 9.3% / 9.3% / 9.2% | +0.48 / -0.49 / -0.48 | 960 | 0.157 |
| R3_g50 | 105.5% / 105.9% / 105.8% | -3.2% / -4.1% / -3.1% | 1.3% / 1.3% / 1.3% | 3.4% / 3.5% / 3.4% | -0.44 / -0.56 / -0.56 | 262 | 0.024 |
| R3_loss25 | 102.7% / 103.9% / 103.8% | -6.2% / -7.7% / -5.9% | 4.4% / 4.3% / 4.3% | 8.6% / 8.7% / 8.6% | +0.17 / -0.74 / -0.74 | 860 | 0.135 |
| R4_m2_15 | 98.8% / 98.8% / 98.8% | 53.3% / 53.3% / 54.2% | 0.0% / 0.0% / 0.0% | 1.9% / 1.9% / 1.5% | -0.80 / -0.80 / -0.70 | 0 | 0.000 |
| R4_m5_15 | 89.1% / 89.1% / 89.0% | 77.1% / 77.1% / 77.6% | 0.0% / 0.0% / 0.0% | 11.1% / 11.1% / 10.4% | -1.09 / -1.09 / -0.95 | 0 | 0.000 |
| R5_first_book | 26.3% / 27.1% / 27.1% | 62.1% / 61.7% / 61.8% | 68.5% / 68.5% / 68.5% | 67.6% / 67.7% / 67.7% | +3.44 / -0.08 / -0.08 | 1307 | 0.116 |
| R7a_N10_g50_f50 | 64.0% / 64.0% / 64.1% | 98.7% / 98.6% / 98.9% | 55.4% / 55.4% / 55.1% | 26.2% / 26.2% / 25.7% | -0.16 / -0.17 / -0.12 | 408 | 0.000 |
| R7b_N20_m5_15 | 83.4% / 83.4% / 83.4% | 88.4% / 88.4% / 89.0% | 40.1% / 40.1% / 39.5% | 10.8% / 10.8% / 10.2% | -0.71 / -0.71 / -0.57 | 87 | 0.000 |
| R8_declared_stop | 67.6% / 67.6% / 67.6% | 25.0% / 25.0% / 25.1% | 17.5% / 17.5% / 17.5% | 56.9% / 56.9% / 56.9% | -0.76 / -0.76 / -0.76 | 0 | 0.000 |
| R8_declared_stop_cppi1 | 66.2% / 66.2% / 66.2% | 26.6% / 26.6% / 26.8% | 14.4% / 14.4% / 14.4% | 52.8% / 52.8% / 52.8% | -0.33 / -0.33 / -0.32 | 0 | 0.000 |
| R2_leg_N10_scaled | 38.5% / 38.6% / 38.6% | 88.3% / 87.7% / 88.0% | 56.1% / 56.1% / 56.0% | 35.2% / 34.7% / 34.1% | +1.42 / +1.10 / +1.23 | 623 | 0.000 |

Reading: arms without refusals (R0, R1, R4, R8) are unchanged by A; B moves them by at most 1 point of liquidations
avoided. The cap arms move by under 1 point (2.9% of their cuts are full refusals). **R3 and R5 are the contaminated
arms**: R3 g75's "cash saved" flips from +$0.48M to -$0.48M and its destroyed rises 1.3 points; R5's "cash saved"
collapses from +$3.44M to -$0.08M (its first-book legs received 1,307 refused adds whose collateral the builder's engine
paid back at the close). Fix A alone raises R3's liquidation events further (-8.1% avoided, the leg stays thin); fix B
brings them back to -6.6%.

### 10.4 Corrected full-sample tables (fixed engine, all 107 shards, 10 chance seeds, 20 open-price shards)

All 107 shards replayed with `sim_engine_fixed.py` (LIQ_FIXES=AB): main stage (shards 00001-00104 by the verifier, 00105-00107 completed afterwards with the same command after the verifier's session ended), chance stage (10 seeds, all shards, matched to the builder's R2 10x rate 0.5895) and the 20-shard open-price stage; `verify/analyze_fixed.py` (path to the engine folder corrected; otherwise unchanged). Sections A-G in `verify/tables_fixed.md`; B-D below.

#### B. Arms (development period, trader-capped; 95% trader bootstrap, 200 draws)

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

#### C. Frontier, sorted by notional clipped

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

#### D. Paired differences against R0 (points; same trader draws)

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



### 10.5 Conclusions the numbers do not support as stated

1. **R3's cash saving and USD saving are artifacts.** Section 7.3 says refusing adds to a sinking leg "saves $14.8M
   [10.6, 20.6] of cash" and lowers USD destroyed by 9.3 points. Both come from refused collateral being credited back
   at the next close. Corrected: see 10.4. The direction of the liquidation result (refusing adds raises liquidation
   events, because the add carried collateral) survives and is, if anything, stronger under fix A alone.
2. **R5's "$65.6M lost on later adds" is an artifact of the same bug** (every later add to a first-book leg is a refused
   order on a held leg). Corrected: see 10.4.
3. **"The best single rule is the leg cap at entry" is a choice of harm unit and of interference unit, not a result.**
   On the liquidation objective R4 (distance monitor 5% every 15 min) avoids 77.6% of venue liquidations against the
   cap's 81.2% with no order cut, no notional clipped and 5.8% of exposure removed against the cap's 57.4% / 48.8% /
   9.5%: it is dominated on no interference part and gives 96% of the cap's liquidation result. The cap wins only on
   USD destroyed (28.7 against 13.1 points) and on episodes losing half their collateral (4.0% against 6.5%), and the
   builder's own control shows the USD result does not beat chance at matched orders cut. The frontier table also
   divides by exposure removed when it is 1.0% [-0.1, 2.1] (R2 20x: "13.33 points saved per point"), a ratio with a
   near-zero, noisy denominator.
4. **"In USD a cap does not beat chance" is at matched orders cut only.** The chance arm removes 36.7% of exposure
   against the cap's 9.5% and clips 40.2% of notional against 48.8%: it is not interference-matched on either of the
   other parts the report says must be kept separate. Per point of exposure removed the cap saves 3.0 points of
   destroyed against chance's 1.0. The right statement is that random cuts of the same number of orders reach the
   large, well-collateralised legs that lose without being liquidated, which the cap leaves alone by design.
5. Minor: the engine checks the venue on the minute of a record (after the orders) while `legs.simulate` starts at the
   next minute; because the engine applies records at the minute boundary after the fill, the two coincide and 415
   liquidations fire in the minute a leg was opened. The R0r exposure of -5.2% is R0 liquidating earlier, not a bug.

### 10.6 Corrected headline

On the fixed engine, as traded destroys $82.966M [69.765, 95.599] (97.1% of the ledger; 0.4056 liquidation events per episode). The leg cap at 10x avoids 81.6% [80.6, 82.8] of venue liquidations and 29.0 points [25.4, 32.8] of collateral destroyed, for 57.2% of orders cut, 48.6% of notional clipped and 8.5% of exposure removed. The distance monitor (remaining / S >= 5%, every 15 min) avoids 78.3% [77.4, 79.1] with no order cut and 5.2% of exposure removed but saves only 12.4 points [10.6, 14.6]; every 120 min, 51.5%. Cap 20x + monitor: 89.2% avoided, 17.8 points saved, 39.7% / 29.7% / 5.0%. Chance cuts at the cap's rate and tenths avoid 45.9% and save 36.3 points (7.3 points [3.4, 11.2] more than the cap) at 36.3% exposure removed; the cap avoids 35.7 points [34.5, 36.9] more liquidations. Refusing adds to a sinking leg (R3) raises liquidation events by 3.2-6.7% and saves 2.0-5.4 points of collateral, with no significant cash effect (+$1.0M to +$1.9M, intervals include 0), not the builder's +$14.8M. First book only (R5) destroys 22.3% of R0 at 72.1% orders cut and 73.4% exposure removed, net +$10.7M [-6.2, +20.1], not +$65.6M. No rule dominates: the cap wins on collateral destroyed and on episodes losing half their stake, the monitor on liquidations per unit of interference.

Verifier files: `sim_engine_fixed.py`; `verify/run_arms_fixed.py` (per-shard replays, orig or fixed engine),
`verify/compare.py`, `verify/compare_full.py` (tables), `verify/reagg.py` (independent aggregation), `verify/indep.py`
(independent recomputation), `verify/analyze_fixed.py` (the builder's analyze.py on the fixed outputs ->
`verify/tables_fixed.md`, `verify/results_fixed.json`, `verify/paper_fixed.json`); outputs in `verify/work/`.
Re-run (from this folder, `python3 -B`, `OMP_NUM_THREADS=2`): `verify/run_arms_fixed.py
fixed main all`, `... fixed chance all 10`, `... fixed open 20` (about 50 + 5 + 2 minutes), then `verify/analyze_fixed.py`,
`verify/compare_full.py`.
