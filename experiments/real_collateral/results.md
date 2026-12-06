# Harm in real posted collateral, with GMX isolated-margin liquidations

Development period only (episodes starting 2024-07-01 .. 2025-01-01 and ending by 2025-01-01): 53,701 episodes,
29,672 traders, 359,060 fill-eligible records, 135,391 legs (position lifecycles; 135,276 after dropping 115
carry-in legs), 19,611 recorded GMX liquidations (19,595 on tracked legs).
No 2025+ price, funding or trade data was read. All code and outputs are in this folder.

## 1. Question

The group's replay holds a *declared capital* (about 8x the first order's posted collateral at the median) on one
cross-margin account, and judges harm by a 10% running-peak drawdown of that capital. Real GMX positions are
isolated: each leg has its own posted collateral and is liquidated when collateral + PnL - charges falls below the
venue minimum. This experiment asks:

1. **Accounting.** How much posted collateral did traders actually destroy, episode by episode, and how does that
   relate to the declared-capital drawdown (in particular the 13.2% of episodes with a GMX liquidation that never
   reach the declared line)?
2. **Validation.** Can GMX liquidations be re-simulated from price, size, entry and collateral, so that harm in
   collateral units can be computed for counterfactual arms?
3. **Mandates in collateral units** (run only because step 2 passed its gate): stop and lock when the episode has
   lost phi in {25, 50, 75}% of its committed collateral, against the current declared-capital stop.

## 2. Definitions and every assumption

**Episodes, weights, intervals.** Episodes, items and declared capital are exactly the group's
(`cf/episodes/episodes-*.pkl`). Every episode summary weights an episode by w = min(1, 10 / n), n = the trader's
development episodes; leg-level shares use the weight of the leg's episode. 95% intervals: 200 bootstrap draws that
resample whole traders (seed 0). USD totals are trader-capped weighted sums (unweighted totals are in `results.json`).

**Legs.** A leg is the engine's `leg_id` (one GMX position lifecycle, from its opening increase to its full close or
liquidation). 115 legs whose first record in the episode is not an increase (carry-in from an earlier episode) are
ignored, as the engine ignores them. Only fill-eligible records are used, as in the engine.

**USD valuation of collateral (per record, `common.parse_item`).**
- V1: GMX V1 stores collateral in USD (1e30 scale), fixed at deposit; pre-collateral is the observed previous
  state (or post - gross addition + fee), post-collateral is the following UpdatePosition/Close state. No token price
  is needed.
- V2: collateral is a token amount. Token amounts (`source_pre/post_collateral_raw`) are divided by the token's
  decimals (the pipeline's dated official token config) and multiplied by the collateral token's execution min price
  recorded in the same event (`collateralTokenPriceMin`, the price `collateral_usd` already uses). All V2 records
  were valued (USDC, USDe, WETH, wstETH, WBTC, tBTC). Between records, non-stable collateral is moved with the
  Binance price of its underlying (WETH, wstETH -> ETH; WBTC, tBTC -> BTC; the record's own token/underlying ratio
  is kept, so wstETH's premium is preserved).

**Ledger per leg (wallet in / wallet out, `legs.leg_states`).**
- *Wallet in* at an increase: V1 the gross USD collateral added before the margin fee (`collateralDelta`); V2 the net
  collateral added (post - pre) plus the charges GMX took from it (`feesAmount`: position fee, borrowing and funding
  settled, minus discount). For V2 this equals the created order's input to machine precision on all 12,261
  increases checked (every tenth shard) where the order paid in the collateral token with no swap.
- *Wallet out* at a reduction: collateral released + realised PnL - charges, floored at zero. V2:
  (pre - post collateral) + basePnlUsd + priceImpactUsd - feesAmount (the executed `pnlUsd` equals
  basePnl + impact - fees to within 1 bp of size on 94% of reductions, median difference 0). V1: profit (UpdatePnl,
  hasProfit) + requested withdrawal (partial) or remaining collateral after loss (full close) - the DecreasePosition fee.
- *Liquidation*: V1 LiquidatePosition pays the user nothing (collateral to the pool). V2: the remainder
  (collateral + PnL + impact - charges; median 0.46% of size) is treated as returned in the main measure and as lost
  in the upper bound (`_ub`). Whether GMX V2 sent it to the wallet is not verified in the evidence
  (`wallet_delivery_verified: False`).
- *Collateral-only changes* (top-ups and withdrawals) are not items, but every record carries its own
  pre-collateral, so a gap between a record's pre-collateral and the previous record's post-collateral on the same
  leg reveals them (token units for V2, so the gap is exact; relative tolerance 1e-6). Positive gaps are added to
  wallet in, negative gaps to wallet out, at the record that reveals them (their exact time is unknown for V2).
- *Destroyed* = max(0, wallet in - wallet out) per leg; an episode's collateral destroyed is the sum over its legs
  (isolated margin: a loss on one leg is not offset by a gain on another). A leg still held at the episode end
  (rare) is valued at the last minute (see `value` below).
- *Posted collateral* of an episode = sum of wallet in. *Committed collateral* K(t) = running peak, over the episode's
  records in source order, of (wallet in so far - wallet out so far): the least bankroll the trader needed.

**Liquidation re-simulation (`legs.simulate`).** From each record's post state (size S in USD, average entry E —
V2 sizeInUsd/sizeInTokens, V1 averagePrice — and collateral), every later minute until the leg's next record is
marked with Binance BTC/ETH prices: remaining = collateral value + side x S x (P/E - 1) - closing fee - holding cost
accrued since the record. Closing fee: 7 bp of size (V2), 10 bp (V1). Holding cost (`calibrate.py`): V1 =
S x (cumulative funding rate - the record's entryFundingRate) / 1e6, with each collateral token's cumulative rate
interpolated from every V1 record's entryFundingRate; V2 = S x the integral of a per-market, per-side hourly rate
built from the borrowing + funding fees GMX settled at every record over the interval since the leg's previous
record (in-sample check on 20,000 intervals: Spearman 0.92, median predicted/actual 0.97, total 1.05; longs pay about
10 bp of size per day, shorts about 1 bp). Thresholds (variants):
- `m05`, `m10`: remaining <= 0.5% / 1% of S;
- `venue`: V2 remaining <= max(0.5% x S, $1). The raw evidence carries a `minCollateralFactorForLiquidation` field,
  but it is "0" in all 341,111 executed development events (`scan_min_collateral.py`), so the convention was read
  from GMX's own numbers at execution: remaining / size at the 19,344 V2 liquidations has median 0.46%, quartiles
  0.40-0.49%, 90th percentile 0.52% — liquidations fire just under a 0.5% minimum collateral factor. The $1 floor is
  GMX V2's minimum collateral in USD (from the protocol configuration, not from this data). V1: the
  LiquidatePosition rule collateral - loss (profit not counted) - margin fees (10 bp + accrued funding) < $5;
- `m05_nocost`: `m05` without holding cost (ablation).
Each variant is marked with the minute open (`open`) and with the minute's adverse extreme (`hl`: low for a long,
high for a short). The last segment of a liquidated leg is marked until 60 minutes after the recorded liquidation.
A recorded liquidation is *reproduced within x minutes* when the leg's first simulated liquidation is within x
minutes of the minute of the recorded one; a simulation more than 60 minutes before it is *early* (this includes
simulated liquidations before a later recorded order of the same leg). A *false liquidation* is a simulated
liquidation on a leg with no recorded liquidation, while it was held. Precision = reproduced within 60 / (reproduced
within 60 + early + false). **The primary variant (`venue`, `hl`) and the 70%-within-60-minutes gate were fixed
before the reproduction rates were read.** The holding-cost curves and the 0.5% factor are market-level quantities
estimated on the same development records (one scalar factor, no per-trader fitting).

**Engine and arms (`legs.CollReplay`, a subclass of the shared `fast_replay.Replay`).** The subclass records which
records the engine applied and the legs a stop closed, and adds a collateral line. Arms (all with the lock: no new
risk after the stop until the episode ends; refused orders vanish and the trader does not react, as in the group's
replay):
- `as traded (records)`: the chain ledger above, no engine.
- `declared stop (shared engine)`: the group's stop, `Policy()` with `EXCHANGE` (initial 1%, maintenance 0.5% on
  declared capital).
- `frictionless` arms run the same engine with no account-level maintenance close-out and no initial-margin
  rejection (`initial = maintenance = -inf`). On GMX every leg is isolated, so only the recorded liquidations close
  legs; the declared account's own close-out is an artifact of the declared-capital convention: it closes everything
  once losses use up the declared capital, which comes before a collateral line whenever phi x K exceeds the declared
  capital (0.9% of episodes are force-closed as traded in the shared engine).
  `declared stop (frictionless)` is the like-for-like baseline for the collateral arms; it differs from the shared
  engine's stop by at most 0.5 points on every measure.
- `collateral stop, phi`: flatten at the first minute mark where engine equity - declared capital <= -phi x K(t),
  K(t) as above over the records the engine applied (the stop is on cumulative PnL against committed collateral, not
  on a running peak, as specified).
- `declared or collateral phi` (an addition beyond the brief): stop at whichever line comes first.

Collateral destroyed in an arm (`run_shards.hybrid`): the ledger over the records the arm applied, plus, for a leg the
stop closed, its value at the stop minute's Binance open from its last applied record's state (collateral + PnL -
closing fee - accrued holding cost, floored at 0). Before a stop every arm is exactly as traded, so this needs no
simulated liquidations; the frictionless as-traded engine run reproduces the record ledger to the dollar
($85.415M both). A recorded liquidation is *avoided* only when the stop fired at or before the start of the minute in
which GMX liquidated (the engine applies a record at the next minute boundary, so a stop in that later minute is
counted as not avoiding it; this strict rule lowers "avoided" by 0.8 points for the declared stop and by up to 5.4
points for the collateral arms). Orders cut = weighted cut increase orders / weighted increase orders, as in the
group's summary.

## 3. Sanity checks

| Check | Result |
|---|---|
| Shared-engine baselines (trader-capped) | as traded: reached 14.93%, depth 2.72%, p99 82.2%; stop: reached 14.93%, depth 0.10%, p99 12.0%, orders cut 23.5% — all four baselines reproduced exactly |
| Per episode against `dev_policies` (as_traded and stop, all 53,701 episodes) | reached, max drawdown (max abs difference 2e-16) and cut orders identical; GMX liquidation counts and first-order collateral identical to `dev_episodes` |
| Recorded liquidations with no line reach | 13.22% of episodes (briefing: 13.2%); median declared max drawdown 2.3% (briefing 2.2%) |
| Median declared capital / first order's collateral | 8.44 (briefing 8.4) |
| Ledger against the frictionless engine (Binance prices, 5 bp fees, Binance funding), episode net PnL | Pearson 0.946, Spearman 0.933, median abs difference 1.0% of posted collateral, 81% of episodes within 5%; totals -$2.08M (engine) against -$4.55M (chain: GMX fees, borrowing and price impact are higher than the engine's) |
| V2 PnL identity | executed pnlUsd = basePnl + impact - fees within 1 bp of size on 94% of 148,197 reductions |
| Engine version | `fast_replay.py` gained an additive `liquidated_notional` counter (someone else's edit) during this session; every stage was re-run after it with identical file hashes (`work/engine_sha256_*.txt`) and the baselines re-checked. |

## 4. Step 1 — collateral destroyed as traded

| Measure (trader-capped) | Value [95% CI] |
|---|---|
| Posted collateral (wallet in) | $872.5M [728.6, 1108.0]; revealed top-ups 4.0% of it, revealed withdrawals 3.5% |
| Collateral destroyed (V2 liquidation remainder returned) | **$85.4M [71.9, 98.0]** = 9.8% [8.3, 11.5] of posted |
| Upper bound (V2 remainder lost) | $89.6M [75.8, 103.2] |
| ... of which on legs GMX liquidated | 29.2% [25.1, 33.3] |
| Declared replay's USD loss, max(0, capital - final equity), shared engine | $50.6M [43.1, 57.4]; collateral destroyed is 1.69x [1.59, 1.80] of it |
| Per episode: share of own posted collateral destroyed | mean 14.9% [14.6, 15.2], median 0.6%, 90th pct 59.8%; 70.5% of episodes destroy some; 13.0% destroy at least half |
| Rank correlation, share destroyed vs declared max drawdown | **0.257 [0.249, 0.265]**; within liquidated episodes 0.084 |
| Rank correlation, USD destroyed vs declared USD loss | 0.751 [0.745, 0.758] (both scale with account size) |
| Episodes in the top decile of share destroyed that reach the declared line | 30.0% |

Why the declared replay's loss ($50.6M) understates collateral destroyed ($85.4M), weighted $M: shared-engine loss
50.6 -> frictionless engine 56.7 (+6.1: the declared account's forced close-out caps losses at declared capital)
-> chain ledger netted per episode 60.1 (+3.4: GMX's fees, borrowing and impact) -> per leg, not netted 85.4 (+25.3:
isolation; a losing leg's collateral is gone even when another leg of the episode gains).

| Group (as traded) | Episodes [95% CI] | Share of collateral destroyed [95% CI] | Share of liquidated collateral | Mean share of own posted collateral destroyed | Declared max drawdown: mean / median |
|---|---|---|---|---|---|
| liquidated, never reached the line | 13.2% [12.8, 13.7] | 14.6% [11.6, 18.1] | 41.4% | 57.0% (quartiles 35% / 58% / 81%) | 3.2% / 2.3% |
| liquidated and reached | 5.4% [5.2, 5.6] | 30.6% [25.2, 35.7] | 58.6% | 59.1% | 30.5% / 20.5% |
| reached, no liquidation | 9.6% [9.3, 9.8] | 35.2% [28.8, 41.4] | 0% | 11.2% | 26.9% / 18.0% |
| neither | 71.8% [71.3, 72.3] | 19.6% [16.4, 23.3] | 0% | 4.3% | 1.6% / 0.3% |

The 13.2% of episodes that GMX liquidates without the declared line ever being touched lose 57% of their posted
collateral on average (median 58%) while their declared drawdown is 2.3% at the median; they hold 41% of all
liquidated collateral. Episodes that never reach the line hold 34.2% of all collateral destroyed.

## 5. Step 2 — re-simulating GMX liquidations

19,595 liquidated legs (V1 251, V2 19,344); 115,681 legs without a liquidation; every leg was simulable.

| Variant | Price | Within 5 min | Within 60 min [95% CI] | Simulated >60 min early | >60 min late or never | V1 within 5 / 60 | V2 within 5 / 60 | Unweighted within 60 | False liquidations (share of other legs) | False per recorded | Precision |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **venue (primary)** | **hl** | **72.0%** | **86.7% [86.2, 87.3]** | 11.4% | 1.9% | 65.1% / 80.9% | 72.1% / 86.8% | 87.2% | 2.43% | 0.14 | 77.1% |
| venue | open | 71.1% | 87.2% [86.7, 87.8] | 6.4% | 6.4% | 78.9% / 87.7% | 71.0% / 87.2% | 87.6% | 0.83% | 0.05 | 88.6% |
| 0.5% of size | hl | 70.2% | 85.1% [84.4, 85.7] | 10.5% | 4.4% | 35.9% / 54.0% | 70.7% / 85.5% | 85.6% | 2.47% | 0.15 | 77.1% |
| 0.5% of size | open | 68.7% | 85.1% [84.3, 85.7] | 5.8% | 9.2% | 36.4% / 52.3% | 69.2% / 85.5% | 85.6% | 0.82% | 0.05 | 88.9% |
| 1% of size | hl | 17.2% | 56.5% [55.7, 57.4] | 41.7% | 1.8% | 40.7% / 61.2% | 16.9% / 56.5% | 56.7% | 13.6% | 0.81 | 31.6% |
| 1% of size | open | 23.0% | 60.6% [59.8, 61.5] | 37.3% | 2.1% | 44.6% / 60.2% | 22.7% / 60.6% | 60.8% | 11.8% | 0.70 | 36.1% |
| 0.5%, no holding cost | hl | 67.6% | 82.9% [82.1, 83.7] | 9.0% | 8.0% | 33.4% / 48.6% | 68.1% / 83.4% | 83.7% | 2.29% | 0.14 | 78.5% |
| 0.5%, no holding cost | open | 63.3% | 81.4% [80.5, 82.3] | 4.9% | 13.7% | 30.2% / 44.8% | 63.7% / 81.9% | 82.2% | 0.74% | 0.04 | 89.8% |

**Gate: the primary variant reproduces 86.7% of recorded liquidations within 60 minutes (>= 70%), so step 3 was
run.** A 1%-of-size maintenance threshold fails (56.5%); the
evidence-based 0.5% convention with holding costs is what works, and V1 needs its own rule (fees + $5): a flat 0.5%
reproduces only 54% of V1 liquidations. False liquidations: 39% of them fire within 5 minutes of the leg's recorded
final close, which is a market decrease (1,705 of 2,842), a stop-loss (827) or a decrease without an order type
(167, of which 166 on V1 legs; V1's "max-leverage" forced close is recorded as a DecreasePosition, not as a
liquidation, so recorded V1 liquidations are a lower bound on V1 forced closes) — traders or their stops closing
at the liquidation price, not necessarily simulation errors.

**How much missing collateral-only top-ups limit validity.**
- Revealed top-ups are rare: 2.0% of legs, 3.2% of liquidated legs, and 2.2% of liquidated legs had one between
  their last record and the liquidation; they are 4.0% of posted collateral USD.
- Where they occur they matter: liquidated legs with a top-up before the liquidation are reproduced within 60 minutes
  45% of the time, against 88% without.
- Recorded liquidation later than the simulated one: by more than 5 minutes for 23.7% of liquidated legs, by more
  than 60 minutes for 11.4%. Only 10.4% of the latter had a revealed top-up before the liquidation (78% fire in the
  last segment before it).
- Giving the simulation the true pre-liquidation collateral (from the liquidation record, i.e. including every unseen
  top-up and withdrawal since the last record) raises within-60 from 86.7% to 87.7% (+1.0 point), within-5 from 72.0%
  to 73.2%.
- The error grows with the time since the leg's last record: within 60 minutes 96.7% when the liquidation comes
  within an hour of it (35% of liquidations), 84.5% for 1 h-1 day (46%), 75.7% for 1-7 days (15%), 67.6% beyond a
  week (5%); early simulations rise from 1.8% to 30.5%. The residual is holding-cost and oracle-versus-Binance price
  error over long holds, not missing top-ups.
- For the ledger (step 1) the top-ups are not missing at all in USD: every one is revealed at the leg's next record;
  only its timing is unknown (V2). For the collateral stop, K therefore lags a top-up until the next record.

## 6. Step 3 — mandates in collateral units (with lock)

| Arm | Collateral destroyed $M [95% CI] | % of as traded [95% CI] | Recorded liquidations avoided [95% CI] | Liquidated collateral avoided | Orders cut [95% CI] | Episodes stopped | Declared line reached | Declared p99 drawdown |
|---|---|---|---|---|---|---|---|---|
| as traded (records) | 85.4 [71.9, 98.0] | 100% | 0% | 0% | 0% | 0% | 14.9% | 82.2% |
| declared stop (shared engine) | 52.6 [45.2, 60.7] | 61.6% [56.5, 66.8] | 28.4% [26.7, 30.0] | 50.8% | 23.5% [21.9, 25.2] | 14.9% | 14.9% | 12.0% |
| declared stop (frictionless) | 52.7 [45.3, 60.8] | 61.7% [56.6, 66.8] | 28.5% [26.8, 30.1] | 51.3% | 23.7% [22.1, 25.4] | 15.0% | 15.1% | 12.2% |
| collateral stop, phi = 25% | 40.2 [34.4, 45.7] | 47.1% [42.9, 52.8] | 90.0% [89.2, 91.0] | 92.9% | 42.1% [40.1, 44.2] | 33.2% | 8.7% | 53.7% |
| collateral stop, phi = 50% | 57.7 [49.5, 66.2] | 67.6% [62.8, 73.3] | 71.7% [70.2, 73.3] | 78.3% | 27.9% [25.8, 29.9] | 21.1% | 12.1% | 75.3% |
| collateral stop, phi = 75% | 70.1 [59.7, 79.8] | 82.1% [77.4, 87.4] | 43.4% [41.4, 45.5] | 54.4% | 14.8% [12.8, 16.9] | 11.2% | 13.9% | 87.5% |
| declared or collateral 25% | 33.4 [28.5, 39.2] | 39.1% [35.2, 45.0] | 91.8% [91.0, 92.6] | 95.0% | 47.2% [45.4, 49.2] | 37.5% | 8.7% | 11.8% |
| declared or collateral 50% | 42.8 [36.8, 49.2] | 50.1% [46.2, 55.6] | 76.3% [74.9, 77.5] | 88.1% | 38.0% [36.0, 40.1] | 28.7% | 12.1% | 12.0% |
| declared or collateral 75% | 48.4 [41.4, 55.4] | 56.6% [52.2, 63.0] | 54.0% [52.0, 55.5] | 72.7% | 30.4% [28.5, 32.4] | 21.6% | 13.9% | 12.2% |

Paired differences against the declared stop (frictionless, same engine), in points:

| Arm | Collateral destroyed, % of as traded [95% CI] | Liquidations avoided [95% CI] | Orders cut [95% CI] |
|---|---|---|---|
| collateral 25% | -14.6 [-20.2, -8.9] | +61.5 [+59.8, +63.7] | +18.4 [+16.6, +20.1] |
| collateral 50% | **+5.9 [+0.5, +11.1]** | +43.2 [+41.4, +45.7] | +4.2 [+2.4, +6.0] |
| collateral 75% | +20.4 [+14.2, +25.6] | +14.9 [+12.9, +17.3] | -8.9 [-10.9, -7.0] |
| declared or collateral 25% | -22.5 [-26.8, -18.0] | +63.3 [+61.7, +65.3] | +23.5 [+22.0, +24.9] |
| declared or collateral 50% | **-11.5 [-14.9, -8.2]** | **+47.8 [+46.3, +50.0]** | +14.3 [+13.1, +15.4] |
| declared or collateral 75% | -5.0 [-8.5, -1.4] | +25.5 [+23.9, +27.3] | +6.7 [+5.8, +7.7] |

Harm per episode (each episode's own share of posted collateral destroyed, not dominated by large accounts):

| Arm | Mean share destroyed [95% CI] | Episodes losing >= 50% of posted collateral | Of the destroyed USD that remains, share in episodes that never reach the declared line |
|---|---|---|---|
| as traded | 14.9% [14.6, 15.2] | 13.0% | 34.2% |
| declared stop (shared engine) | 13.3% [13.0, 13.6] | 10.9% | 53.9% |
| collateral 25% / 50% / 75% | 8.6% / 12.0% / 14.0% | 0.7% / 10.7% / 12.1% | 49.1% / 41.7% / 39.5% |
| declared or collateral 25% / 50% / 75% | 8.1% / 11.1% / 12.8% | 0.7% / 9.1% / 10.3% | 57.9% / 54.5% / 54.7% |

Why a collateral line alone does not beat the declared line in USD: the declared 10% line sits at
phi_eff = 0.1 x declared capital / K of the trader's own committed collateral, and phi_eff is spread over two
orders of magnitude (10th / 25th / 50th / 75th / 90th percentiles 0.11 / 0.20 / 0.55 / 2.1 / 6.7).

| phi_eff (declared line in own collateral) | Episodes | Share of as-traded destroyed USD | Episodes with a liquidation | Destroyed, % of tier as traded: declared / coll 50% / both 50% | Liquidations avoided: declared / coll 50% / both 50% | Orders cut: declared / coll 50% |
|---|---|---|---|---|---|---|
| <= 25% (low leverage) | 34.1% | 33.3% | 4.4% | 23% / 53% / 21% | 89% / 76% / 94% | 48% / 27% |
| 25-50% | 13.9% | 17.3% | 10.2% | 70% / 77% / 65% | 76% / 80% / 89% | 30% / 30% |
| 50-100% | 15.4% | 24.4% | 16.6% | 74% / 72% / 57% | 58% / 81% / 88% | 17% / 30% |
| > 100% (line beyond own collateral) | 36.6% | 25.0% | 35.8% | 95% / 76% / 73% | 5% / 68% / 69% | 2% / 27% |

("declared" in this table is the declared stop on the frictionless engine; K is the episode's committed collateral
as traded.) For the 36.6% of episodes whose declared line lies beyond everything they posted, the current stop avoids 5% of their
liquidations, cuts 2% of their orders and leaves 95% of their destroyed collateral; for the 34.1% of low-leverage
episodes it is tighter than a 25% collateral stop (and cuts 48% of their orders).

## 7. What this decides

1. **Harm must be measured in collateral.** The declared-capital drawdown ranks episodes' real harm poorly
   (rank correlation 0.26 with the share of posted collateral destroyed; 0.08 among liquidated episodes; only 30% of
   the worst-decile episodes ever touch the line). In USD the declared replay reports $50.6M of losses where traders
   destroyed $85.4M of posted collateral, mostly because isolated legs do not net. The step-2 validation (86.7% of
   GMX liquidations reproduced within 60 minutes, 72% within 5; V1 81% / 65%, V2 87% / 72%) is good enough to
   re-simulate liquidations in arms that change leg sizes (gates, monitors), with the caveat that long holds are less
   reliable; the stop-only arms here do not need it.
2. **How much real harm the current mandate misses.** With its stop and lock, 61.6% [56.5, 66.8] of the
   collateral destroyed as traded is still destroyed, 71.6% of GMX liquidations still happen (28.4% [26.7, 30.0]
   avoided) and 49% of liquidated collateral is still lost. 34.2% of collateral destroyed sits in episodes that never
   touch the line (13.2% of episodes are liquidated without it, losing 57% of their collateral on average). The miss
   grows with leverage: of the 61.7 points that remain (frictionless), 23.8 come from the 36.6% of episodes whose
   declared line lies beyond their own committed collateral (the stop leaves 95% of their harm and avoids 5% of their
   liquidations) and 18.0 from the 15.4% whose line sits at 50-100% of it.
3. **A collateral line is not a replacement for the declared line; it is the missing second line.** On its own,
   phi = 50% avoids 2.5x as many liquidations (71.7% vs 28.5%) but destroys more USD (+5.9 points [+0.5, +11.1]),
   because for low-leverage accounts the declared line is the tighter one. Stopping at whichever line comes first
   dominates the current stop on both harm measures: at phi = 50%, -11.5 points [-14.9, -8.2] of collateral
   destroyed and +47.8 points [+46.3, +50.0] of liquidations avoided, for +14.3 points [+13.1, +15.4] of orders cut
   (38.0% vs 23.7%); at phi = 75%, -5.0 / +25.5 / +6.7. Whether the extra interference is worth it is a mandate
   choice the data cannot make; this table is the trade-off curve.

## 8. Caveats

- Counterfactual arms assume the trader does not react to a stop or a refused order (as in all of the group's
  replays); a stopped trader may re-enter elsewhere. The lock applies within the episode only.
- USD totals are heavy-tailed (wide intervals) and dominated by large accounts; the per-episode share table is the
  complement. Development half-year only (BTC +50%), so long/short mix and holding costs are period-specific.
- V2 liquidation remainders: main measure assumes they were returned; the upper bound ($89.6M) assumes they were lost.
- The holding-cost curves and the 0.5% factor are estimated in-sample (market-level, one scalar); the $1 V2 floor
  and the 7 / 10 bp closing fees are protocol constants from outside the data; price impact on closing is ignored in
  the simulation and in the value of a leg closed by a stop.
- Prices are Binance minute opens (and highs/lows), not GMX's oracle; stops are evaluated at minute opens as in the
  shared engine. The value of a leg closed by a stop uses its last applied record's state and the modelled holding
  cost, not a GMX fill.
- K is the peak net committed collateral over applied records; top-ups enter it only when the next record reveals
  them (V2 timing unknown; 4% of posted collateral). Other stake definitions (cumulative deposits, currently posted)
  would change what phi means.
- V1 is small in this period (251 liquidations; V1 rules use the record's own fields). V1's max-leverage forced closes
  appear as decreases, so recorded V1 liquidations understate V1 forced closes and some V1 "false" simulated
  liquidations may be real forced closes.
- The shared engine's declared-capital rules (initial margin, maintenance) are kept in the group's stop arm and
  dropped in the frictionless arms; the two declared-stop rows show this changes the comparison by at most 0.5 points.

## 9. Files

- `common.py` — prices restricted to the development window (`DevPrices`, a `MinutePrices` subclass that also keeps
  highs/lows and reads funding only from the 2024 partition), record parsing and USD valuation.
- `parse_records.py` — stage 0: `work/records-*.parquet` (one row per record), `work/episodes-*.parquet`.
- `calibrate.py` — holding-cost curves (`work/calibration.npz`, `work/calibration.json`).
- `legs.py` — ledger, liquidation simulation, `CollReplay` (Replay subclass with the collateral line).
- `run_shards.py` — stage a (ledger, simulation, as traded and declared stop), b (frictionless as traded, declared
  stop, collateral stops), c (declared-or-collateral stops); 2 workers. Outputs `work/legs-*`, `work/static-*`,
  `work/arms_{a,b,c}-*.parquet`, logs and engine hashes.
- `scan_min_collateral.py` — the V2 minimum-collateral field scan (`work/scan_min_collateral.txt`).
- `analyze.py` — every table here (`tables.md`) and all numbers with intervals (`results.json`).

Re-run: `parse_records.py`, `calibrate.py`, `run_shards.py a`, `run_shards.py b`, `run_shards.py c`, `analyze.py`
(all with `python3 -B`, from this folder; about 6 minutes in total with 2 workers).

## 10. Verification (adversarial re-check, 2026-10-22)

Everything below was re-run from this folder with at most 2 worker processes, on development data only. Verifier
code and outputs are in `verify/` (nothing outside the folder was changed; the builder's scripts and `work/` are
untouched). Verdict: **the numbers hold; conclusion 3 (section 7) and the framing of the 1.69x ratio need
correcting.** The one code defect found (10.4, hidden carry-in legs) moves the headline by about 1.4%, so no `_fixed.py` was needed; the
material finding is a missing interference-matched control, now run (`verify/control.py`, `verify/control2.py`).

### 10.1 Reproduction

- Stages 0, a, b and c re-run on 12 shards into `verify/work` (copies of the scripts; only `WORK` changed in
  `verify/common.py`): records, static, legs and arms_a/b/c parquet files are identical to the builder's for all 12
  shards (relative tolerance 1e-12). `analyze.py` re-run on the full `work/` (`verify/analyze_rerun.py`):
  `tables.md` and `results.json` identical.
- Sanity baselines with the **unmodified** `fast_replay.Replay` and my own driver (`verify/indep.py`): as traded
  14.93% / 2.72% / 82.2%; stop 14.93% / 0.10% / 12.0% / 23.5% orders cut. Exact.

### 10.2 Independent recomputation (no shared code with `common.parse_item`, `legs.py` or `run_shards.py`)

`verify/indep.py` values each leg by USD conservation instead of the wallet-in / wallet-out ledger:
destroyed = max(0, charges at increases (executed position + borrowing + funding fee - discount) - executed pnlUsd at
reductions - collateral-token revaluation between records [+ collateral still in the leg - its value if held]); V1
from margin fees, UpdatePnl deltas and the collateral lost at LiquidatePosition. Legs a stop closes are valued at
the stop minute's Binance open without holding cost. Weights min(1, 10/n) recomputed from the pickles.

| Number (trader-capped) | Builder | Verifier (independent) |
|---|---|---|
| Collateral destroyed as traded | $85.4M | $86.3M (stable-collateral legs: $57.51M vs $57.51M; non-stable: $27.73M vs $27.45M; 519 "hidden carry-in" legs: $0.17M vs $1.34M, see 10.4) |
| Declared-replay USD loss / ratio | $50.6M / 1.69x | $50.6M / 1.71x |
| Spearman, share destroyed vs declared max drawdown | 0.257 (0.084 within liquidated) | 0.253 weighted-rank, 0.258 unweighted (0.098 within liquidated) |
| Liquidated, never reached: episodes / mean share lost / median declared dd / share of destroyed USD | 13.2% / 57.0% / 2.3% / 14.6% | 13.2% / 57.4% / 2.3% / 14.8% |
| Destroyed USD in episodes never reaching the line | 34.2% | 34.5% |
| Declared stop: destroyed remaining / liquidations avoided / orders cut | 61.6% / 28.4% / 23.5% | 61.8% / 28.4% (29.0% if a stop in the engine minute that applies the liquidation counts) / 23.5% |
| Collateral stop phi 50%: destroyed / avoided / orders cut | 67.6% / 71.7% / 27.9% | 67.9% / 71.1% / 27.0% |
| Declared or collateral 50%: destroyed / avoided / orders cut | 50.1% / 76.3% / 38.0% | 50.1% / 75.9% / 37.6% |

The phi = 50% check (`verify/coll_check.py`) is a different design: my own K (deposits and outputs from my parse, no
revealed top-ups or withdrawals), stop time found on a traced as-traded run, then the unmodified engine flattened
exactly there. Stop minutes agree on 99.3% (collateral) and 99.6% (declared or collateral) of weighted episodes; the
rest are episodes with revealed top-ups (my K is smaller, I stop earlier) or withdrawals (the builder's K grows less,
it stops earlier), i.e. the stake definition, not a bug.

Step 2: `verify/sim_check.py` re-simulates V2 liquidations from its own parse (0.5% of size, 7 bp close fee, no
holding cost, minute extreme). Its first simulated minute equals the builder's `m05_nocost_hl` on 100% of 129,652 V2
legs: 68.1% within 5 minutes, 83.4% within 60, false liquidations 2.18% of other legs. So the 70% gate is passed
even without the in-sample holding-cost curves; those add 3.4 points (venue variant, 86.8% for V2).

Also checked and found correct: no look-ahead in K (deposits, outputs and revealed gaps enter when the engine applies
the record, at the next minute boundary); the frictionless engine has no maintenance or initial-margin events;
collateral arms are nested as they should be (phi 25% never stops later than 50%, 50% never later than 75%, the
"either line" arm never later than either line alone); the as-traded frictionless arm reproduces the record ledger
(565 episodes differ, by at most $125 and $484 in total: each has a record whose decision minute falls at or after
the episode's last marked minute, which the engine never applies); the loss
decomposition 50.6 -> 56.7 -> 60.1 -> 85.4 ($M); no V2 record unvalued, no NaN or negative wallet input.

### 10.3 Material: the "second line" conclusion is not interference-matched

Section 7.3 compares "declared or collateral" with the 10% declared stop, which cuts fewer orders (23.7% vs 38.0% at
phi 50%). The fair control spends the same interference on a tighter declared line. I ran declared running-peak stops
with lock at rho in {50, 30, 20, 15, 10, 7.5, 5, 3, 2, 1}% on the builder's own frictionless engine and `hybrid()`
accounting (`RhoReplay`, a `CollReplay` subclass; rho = 10% reproduces `stop_nf` exactly on every episode).

| Arm | Destroyed, % of as traded | Liquidations avoided | Liquidated collateral avoided | Mean share of own collateral destroyed | Episodes losing >= 50% | Orders cut | Stopped |
|---|---|---|---|---|---|---|---|
| declared rho 50% | 88.9% | 6.0% | 12.8% | 14.6% | 12.7% | 7.0% | 2.3% |
| declared rho 30% | 84.0% | 9.8% | 21.6% | 14.5% | 12.4% | 10.5% | 4.2% |
| collateral 75% | 82.1% | 43.4% | 54.4% | 14.0% | 12.1% | 14.8% | 11.2% |
| declared rho 20% | 76.0% | 15.2% | 30.1% | 14.2% | 12.1% | 15.0% | 7.0% |
| declared rho 15% | 69.5% | 20.1% | 39.1% | 13.9% | 11.7% | 18.3% | 10.0% |
| declared rho 10% (current) | 61.7% | 28.5% | 51.3% | 13.3% | 10.9% | 23.7% | 15.0% |
| declared rho 7.5% | 56.3% | 35.2% | 61.7% | 12.7% | 10.2% | 27.9% | 19.1% |
| collateral 50% | 67.6% | 71.7% | 78.3% | 12.0% | 10.7% | 27.9% | 21.1% |
| declared or collateral 75% | 56.6% | 54.0% | 72.7% | 12.8% | 10.3% | 30.4% | 21.6% |
| declared rho 5% | 45.6% | 44.6% | 71.4% | 11.8% | 8.8% | 34.3% | 27.0% |
| declared or collateral 50% | 50.1% | 76.3% | 88.1% | 11.1% | 9.1% | 38.0% | 28.7% |
| collateral 25% | 47.1% | 90.0% | 92.9% | 8.6% | 0.7% | 42.1% | 33.2% |
| declared rho 3% | 33.0% | 56.8% | 81.2% | 10.0% | 7.1% | 42.1% | 35.2% |
| declared or collateral 25% | 39.1% | 91.8% | 95.0% | 8.1% | 0.7% | 47.2% | 37.5% |
| declared rho 2% | 26.0% | 65.3% | 86.5% | 8.7% | 5.7% | 47.7% | 41.3% |
| declared rho 1% | 16.0% | 79.1% | 93.7% | 6.6% | 3.7% | 55.8% | 50.6% |

Paired difference against the declared-rho frontier interpolated at the arm's own orders cut (points; 95% trader
bootstrap, 200 draws, seed 0; `verify/control_summary.txt`):

| Arm | Collateral destroyed (USD) | Liquidations avoided | Mean share of own collateral destroyed |
|---|---|---|---|
| collateral 25% | +14.0 [+10.4, +17.8] | +33.3 [+31.0, +35.8] | -1.5 [-1.8, -1.1] |
| collateral 50% | +11.3 [+6.3, +16.0] | +36.6 [+33.9, +39.3] | -0.7 [-1.0, -0.5] |
| collateral 75% | +5.8 [-0.2, +12.1] | +28.4 [+25.6, +31.1] | -0.2 [-0.3, +0.0] |
| declared or collateral 25% | +12.5 [+9.7, +15.8] | +27.2 [+25.6, +28.9] | -0.7 [-1.0, -0.4] |
| declared or collateral 50% | **+10.5 [+7.5, +13.3]** | **+26.0 [+24.4, +27.7]** | +0.1 [-0.1, +0.3] |
| declared or collateral 75% | +4.5 [+1.7, +6.8] | +15.1 [+13.7, +16.7] | +0.4 [+0.3, +0.5] |

What this changes: for the USD of collateral destroyed, every collateral arm is *worse* than simply tightening the
declared line at the same orders cut. "Declared or collateral 50%" beats the 10% stop on USD only because it
interferes more; at its 38% orders cut a ~4% declared line leaves 39.6% of the destroyed USD, against its 50.1%. The
collateral line's own value is in **liquidation count** (+26 to +37 points at matched interference; partly mechanical,
since a line on collateral loss fires before a leg's collateral is exhausted), liquidated collateral, and, at phi =
25% only, in almost removing episodes that lose half their collateral (0.7% against about 6-7% on the declared
frontier at the same orders cut). Per-episode mean share destroyed barely moves (within 1.5 points). So the data *do*
speak to the trade-off section 7.3 leaves open: if the harm unit is USD of collateral, spend the interference on a
tighter declared line; a collateral line is justified only if the mandate's object is liquidations themselves (or
catastrophic per-episode loss at phi = 25%).

### 10.4 Other findings

- **Gross vs net (framing, material for the headline).** $85.4M is the sum over legs of each losing leg's loss, not
  netted against gains on the episode's other legs; the same wallet receives both. Netted per episode the chain ledger
  gives $60.1M (70% of gross), 1.19x the declared replay's $50.6M and 1.06x the frictionless engine's $56.7M. Results.md
  section 4 has this decomposition, but the headline and section 7.1 present $85.4M vs $50.6M as harm the declared
  replay misses. Both should be quoted. The ranking result does not depend on it: Spearman of the net share with the
  declared max drawdown is 0.123 (lower still); liquidated-never-reached episodes lose 51.9% of posted collateral net
  (57.0% gross).
- **Hidden carry-in legs (minor bug).** 519 legs (0.4%; 491 episodes, 43 liquidated) start in the episode with an
  increase on an already-open position (pre-size and pre-collateral > 0; $8.0M of pre-existing collateral,
  unweighted). `legs.leg_states` treats them as fresh legs, so the pre-existing collateral leaves as wallet out without
  having come in, and their loss is masked ($0.17M destroyed vs $1.34M by conservation, weighted). Effect on the
  headline: about +$1.2M (+1.4%). The shared engine also opens these legs at the order's delta size only, a
  pipeline-wide data issue outside this experiment.
- **Minor.** phi_eff quantiles (0.11 / 0.55 / 6.7) are unweighted; trader-capped they are 0.11 / 0.50 / 6.2. The
  denominator of "liquidations avoided" includes the 16 liquidations on carry-in legs that no arm can avoid
  (negligible). Step 3 never uses the step-2 simulation, so "good enough to re-simulate liquidations in arms that change
  leg sizes" is an untested extrapolation (precision 77%, 0.14 false per recorded liquidation).

### 10.5 Corrected headline

Per leg, traders lost $85.4M [71.9, 98.0] of posted collateral in H2 2024 ($60.1M net of gains on their other legs in
the same episode), against the $50.6M the declared-capital replay reports; the declared drawdown ranks collateral harm
poorly (Spearman 0.26 gross, 0.12 net). With the current stop and lock, 61.6% [56.5, 66.8] of that collateral loss and
71.6% of GMX liquidations remain. GMX liquidations re-simulate (86.7% within 60 minutes; 83.4% even without the
in-sample holding-cost curves). A collateral line is not an efficient second line for USD harm: at matched orders cut,
"declared or collateral 50%" destroys 10.5 points [7.5, 13.3] more collateral than a tighter declared line, while
avoiding 26.0 points [24.4, 27.7] more liquidations. It earns its place only if liquidations themselves (or, at phi =
25%, episodes losing half their collateral) are the mandate's object.

Verifier files: `verify/indep.py`, `verify/indep_summary.py`, `verify/sim_check.py`, `verify/coll_check.py`,
`verify/collcheck_summary.py`, `verify/control.py`, `verify/control2.py`, `verify/control_summary.py` (+ `.txt`,
`control_frontier.csv`), `verify/compare_small.py`, `verify/debug_ep.py`, `verify/analyze_rerun.py`; outputs in `verify/work/`.
Re-run (from this folder, `python3 -B`): `verify/indep.py`, `verify/sim_check.py`,
`verify/coll_check.py`, `verify/control.py`, `verify/control2.py` (each about 1-2 minutes with 2 workers), then the
three `*_summary.py` scripts.
