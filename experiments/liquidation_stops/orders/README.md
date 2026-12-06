# GMX V2 stop-loss and take-profit orders, BTC and ETH, created 2024-06-01 .. 2024-12-31 UTC

`stop_orders.parquet` has one row per GMX V2 BTC or ETH order of `orderType` 5 (limit decrease, used for take-profit) or
6 (stop-loss decrease) created between 2024-06-01 00:00 and 2024-12-31 23:59:59 UTC. That is **91,584 orders**:
51,883 stop-losses and 39,701 take-profits, from 6,310 accounts on 12,542 position keys. Each row carries every
`OrderUpdated` event and the order's state at 2025-01-01. The position-change reader that feeds the hazard rows drops
these orders. This table adds them for the liquidation-stops experiment. It holds no 2025 information (see "Leakage").

## How it was made

- `cluster/stops.py` (with `cluster/keccak.py`) ran on DANA as Slurm job 336459 (`cluster/stops.sbatch`: cscc-cpu-p,
  cscc-cpu-qos, 8 CPUs, 64 GB; 113 s). Its log is `cluster/stops-336459.log`. Its side outputs are in `cluster/out/`.
  The parquet was copied back with scp, and the SHA-256 is the same on both sides (894d1bfa...ebc4).
  An earlier run (336454) gave the same rows without the two lifecycle-id columns. It was superseded.
- Inputs: `tables/acquisition/orders/protocol=v2`, partitions `year=2023`, `year=2024` and `time=unknown`. These are
  exactly the census inputs, which lets the job recompute the census tables first. `year=2025/month=01` was read only
  for events of the selected orders (below).
- Only `source_entity = 'tradeActions'` events with `source_timestamp_seconds < 1735689600` and `decision_asset` in
  BTC/ETH are used. This is the census filter. The 303,304 `source_entity = 'orders'` rows were not used: they are
  snapshot rows in `time=unknown` with no event time, and their status is as of a later snapshot.
- `cluster/probe.py` and `cluster/probe2.py` (jobs 336435 and 336439) inspected the schema, the fill rate of each
  column per event, the price magnitudes per market and the error selectors before the main job. Their logs hold only
  aggregates. `probe2` also counted all rows of the 2025-01 partition by whether they were dated before 2025. The
  answer was none: the earliest is 2025-01-01 00:04 UTC. That count is the only aggregate over 2025 rows outside the
  selected orders.
- `validate.py` runs locally and writes `checks.json` and `validate.log`. It reads the parquet, the census tables, the
  Binance minute klines (2024-06-01 .. 2024-12-31 only), the hazard rows and the real-collateral records.

## Leakage

- Selection is by creation time. Every event used is dated before 2025-01-01 UTC.
- No event dated 2024 was stored in the 2025-01 partition: 0 such events for these orders. No row dated 2025+ was
  found in the 2024 partition.
- Terminal events dated 2025 are **not** stored. An order with no execution or cancellation before 2025-01-01 has
  `status = 'live'`. As an aggregate check only: 337 of the 1,742 orders that were live or frozen at the end terminate
  in January 2025 (264 cancelled, 73 executed). No per-row 2025 information exists.
- Updates dated 2025 are not in `updates`.

## Price scaling

GMX V2 stores a price as USD × 10^(30 − index-token decimals). The index token is BTC with 8 decimals and ETH (WETH)
with 18, so:

- **BTC: USD = raw / 1e22**
- **ETH: USD = raw / 1e12**

This scaling applies to `triggerPrice`, `acceptablePrice`, `executionPrice` and `indexTokenPriceMin/Max`. All three
BTC markets and all three ETH markets use it. The job derived the exponent per market from the executed orders: of
the exponents {22, 24, 12, 18, 20, 14}, exactly one puts the median `indexTokenPriceMin` inside the asset's H2 2024
range, and it equals the rule in every market (`cluster/out/price_scale.csv`):

| Market | Asset | Executed orders since June | Median index price (USD) | Exponent |
|---|---|---|---|---|
| 0x47c0…0703 (BTC-USDC) | BTC | 244,200 | 65,696 | 22 |
| 0x7c11…9a77 (BTC-BTC) | BTC | 26,298 | 68,477 | 22 |
| 0xd620…c663 (tBTC) | BTC | 722 | 72,503 | 22 |
| 0x70d9…6336 (WETH-USDC) | ETH | 215,602 | 3,107 | 12 |
| 0x450b…c541 (WETH-WETH) | ETH | 23,578 | 3,152 | 12 |
| 0x0cf1…03e5 (wstETH-USDe) | ETH | 4,262 | 2,643 | 12 |

The independent check is in `validate.py`. Every one of the 41,578 execution prices was compared with the Binance
minute of its execution:

- 26,387 lie inside that minute's low-high range.
- 41,345 lie within 0.25% of it, and 41,571 within 1%.
- The median ratio to the Binance close is 1.0002 for both assets.

## Schema

All addresses and keys are lowercase hex. Times are UTC epoch seconds. The nullable time columns are int64 with nulls
in the parquet, so pandas reads them as float.

| Column | Meaning |
|---|---|
| `account` | trader address |
| `asset` | `BTC` / `ETH` |
| `market` | GMX market address |
| `is_long` | side of the position the order decreases |
| `order_type` | 5 = limit decrease (take-profit), 6 = stop-loss decrease |
| `order_key` | GMX order key |
| `collateral_token` | `initialCollateralTokenAddress`: for a decrease order, the collateral token of the position |
| `position_key` | keccak256(abi.encode(account, market, collateral_token, is_long)), computed |
| `position_key_recorded` | `positionKey` as recorded on the creation event |
| `position_key_matches_recorded` | computed = recorded (true for all rows) |
| `position_lifecycle_id_at_creation`, `..._at_terminal` | the vendor's `positionLifecycleId` (`positionKey:hash`) on the creation event and on the execution or cancellation event. Its semantics are undocumented, and it does **not** match the hazard rows' leg ids (0 of 86,247). It is null at creation for 5,337 orders and differs between creation and terminal for 25,248 of 85,075. Do not join on it. |
| `created_ts`, `created_tx` | time and transaction of `OrderCreated` |
| `trigger_price_raw` | `triggerPrice` at creation as recorded (exact integer string) |
| `trigger_price_usd` | trigger at creation, in USD |
| `acceptable_price_usd` | acceptable price at creation, in USD. 17,633 orders carry the uint256 maximum (about 1.16e65 after scaling), meaning "any price"; 0 means no bound on the other side |
| `size_delta_usd` | `sizeDeltaUsd` / 1e30 at creation. It can exceed the position size: GMX caps it at execution |
| `initial_collateral_delta_raw` | collateral to withdraw with the decrease, in collateral-token units (string) |
| `decrease_position_swap_type` | GMX `decreasePositionSwapType` |
| `kind` | census classification: `stop-loss decrease`, `limit decrease (take profit)`, or `collateral withdrawal only` (1 type-6 order with size 0) |
| `census_terminal` | the census label (`executed` / `cancelled` / `frozen only` / `created only`) |
| `updates` | list of {`ts`, `trigger_price_usd`, `trigger_price_raw`, `acceptable_price_usd`, `size_delta_usd`} from `OrderUpdated` events, in time then log order. 43,669 updates on 20,555 orders; the maximum is 165 on one order |
| `n_updates` | length of `updates` |
| `status` | `executed`, `cancelled`, `frozen` (frozen at least once and neither executed nor cancelled by the end: not final in GMX), or `live` (still resting at 2025-01-01) |
| `executed_ts`, `cancelled_ts`, `frozen_ts` | first event of each kind (null if none) |
| `n_frozen` | number of `OrderFrozen` events |
| `terminal_ts` | `executed_ts`, else `cancelled_ts`, else `frozen_ts`, else null |
| `cancel_reason` | `USER_INITIATED_CANCEL` or `AUTO_CANCEL`. These are the only two reasons in 2024 |
| `cancel_reason_selector` | first 4 bytes of the cancel `reasonBytes` (`0x` for every 2024 cancel) |
| `frozen_reason` | custom error decoded from the freeze `reasonBytes`: `OrderNotFulfillableAtAcceptablePrice`, `LiquidatablePosition`, `InsufficientFundsToPayForCosts` or `InsufficientOutputAmount`. Selectors are matched by keccak of the GMX error signatures. It is set whenever the order was ever frozen, including frozen-then-executed and frozen-then-cancelled |
| `execution_price_raw`, `execution_price_usd` | `executionPrice` of the execution event. It includes GMX price impact |
| `exec_index_price_min_usd`, `exec_index_price_max_usd` | oracle index price at execution |
| `executed_size_delta_usd` | size actually decreased |
| `executed_tx` | transaction of the execution |
| `position_size_after_exec_usd` | `positionSizeInUsd` on the execution event |
| `cancel_index_price_min_usd` | index price on the cancel event (present for 12,279 cancels) |
| `trigger_price_usd_at_terminal` | trigger in force at `terminal_ts`: the creation trigger, then the last update at or before it |
| `trigger_price_usd_last` | trigger after the last update before 2025 |
| `updates_after_terminal` | updates dated after `terminal_ts` (0 for every row) |

## Checks

**1. Census reproduction (exact).** The job rebuilt the census lifecycle from the same events with the census SQL and
compared it, cell by cell on `n` and `accounts`, with the saved tables in `/nfs-stor/.../census/out`. It found 0
mismatched rows in all three tables: `v2_lifecycle_by_kind_terminal` (25 rows), `v2_stop_loss_summary` (4) and
`v2_lifecycle_by_year` (61). The recomputed tables are in `cluster/out/census_repro_*.csv`.

**2. Counts by type and status, period (equal).** The census has no monthly breakdown. The job therefore applied the
census classification to the orders created in the period (`cluster/out/period_lifecycle.csv`). The parquet's counts
equal that table in every cell, for both `n` and `accounts`. `status` maps one-to-one onto the census labels with no
off-diagonal cell.

| Type | Kind | Status (census label) | Orders | Accounts | Census, all pre-2025 | Census, first event 2024 |
|---|---|---|---|---|---|---|
| 6 | stop-loss | executed | 31,025 | 3,297 | 54,035 | 46,337 |
| 6 | stop-loss | cancelled | 20,303 | 2,972 | 37,922 | 31,329 |
| 6 | stop-loss | live (created only) | 550 | 467 | 1,220 | 1,032 |
| 6 | stop-loss | frozen (frozen only) | 4 | 3 | 12 | 10 |
| 6 | collateral withdrawal only | cancelled | 1 | 1 | 5,447 (all types 4-6) | 5,433 |
| 5 | take-profit | executed | 10,553 | 2,362 | 21,195 | 17,307 |
| 5 | take-profit | cancelled | 27,960 | 3,853 | 50,320 | 42,581 |
| 5 | take-profit | live (created only) | 1,188 | 934 | 2,800 | 2,359 |

Every period count is at or below its census total. The "first event 2024" column adds the census year rows 2024 and
2025. The census `strftime` year is in the cluster's local time zone (UTC+4), so its "2025" rows are late-December 2024
events. The period's stop-losses that were cancelled waited a median 2.53 h (mean 35.2 h) before cancellation. The
census figures over 2023-2024 are 3.52 h and 58.4 h.

**3. Prices in range.** Binance 1-minute range for 2024-06..12: BTC 48,888 - 108,367, ETH 2,112 - 4,110.

- Execution prices, and index min/max at execution: all in range (23,913 BTC and 17,665 ETH).
- Index prices on cancel events: all in range (7,269 BTC and 5,010 ETH).
- Trigger prices are typed by traders, so not all are in range:

  | Asset | Triggers in range | Within 0.5x - 2x of the range | Beyond 1/10 of the low or 10x of the high | Zero |
  |---|---|---|---|---|
  | BTC | 52,280 of 53,284 (98.1%) | 53,132 (99.7%) | 43 | 2 |
  | ETH | 37,298 of 38,300 (97.4%) | 38,132 (99.6%) | 43 | 0 |

  The outliers are scattered across all markets (BTC: 129 / 22 / 1 outside 0.5x - 2x; ETH: 150 / 12 / 6). They are
  "never" take-profits such as $100M BTC or 3.55e21 ETH, and stops far away. They are not scaling errors: a wrong
  exponent would move a whole market by 10^6 or more, and every execution price is in range. The updated triggers
  behave the same way (BTC 24,683 of 25,210 in range; ETH 18,048 of 18,459).

**4. Executed stop-losses against their trigger.** The trigger compared is the one in force at execution:

- Random sample of 200 (seed 0): **200 of 200 within 2%**. The median deviation is 0.022%, and the maximum 0.26%.
  Using the creation trigger and ignoring updates, only 192 of 200 pass. 55 of the 200 had been updated, so the
  update list matters.
- All 31,025 executed stop-losses: 31,008 within 2% and 30,960 within 0.5%. The quantiles are 0.022% (median), 0.11%
  (90th percentile), 0.26% (99th percentile) and 1.15% (99.9th percentile).
- 17 stop-losses executed beyond 2% of their trigger (maximum 37%). Matched against the tracked legs on the same
  position key:
  - 14 executed within about a minute of the first record of a new leg on that key. The stop fired the moment a new
    position opened. 12 of these 14 had rested more than 2 days, and many were created while an earlier position on
    the key was open. One example is a BTC short stop at 66,752, created in June and executed in November at 87,638
    as a new short opened (see caveat 1).
  - 1 was created with its trigger already crossed and executed 3 s later, at market, 4% past the trigger.
  - 2 have no tracked leg at execution.
- Executed take-profits: 10,522 of 10,553 within 2%.
- Executions fall on the triggering side of the trigger, or within 0.1% of it, for 99.8% of long stops and 99.85% of
  short stops. The figures for take-profits are 98.2% (long) and 93% (short): GMX adds price impact to the execution
  price.

**5. Keys and time.**

- The computed position key equals the recorded one for 91,584 of 91,584 orders. The same keccak code reproduces 300
  of 300 hazard leg keys locally.
- Every `created_ts` is in [2024-06-01, 2025-01-01), and every `terminal_ts` is before 2025 and at or after
  `created_ts`. All updates are in time order, after creation, and before 2025. No update follows a terminal event.
  Each `order_key` appears once, with one creation event.

**6. Join coverage to the tracked V2 legs** (real-collateral records, episodes starting July - December).

- 38,737 orders were created while a leg on the same position key was open, between its first and last record.
- 21,486 more were created at most 10 minutes before such a leg's first record. These are stops placed together with
  the opening increase, which the keeper executes a few seconds later.
- Together, 60,223 orders (66%) attach to a tracked leg: 0% of the June orders (legs are tracked from July) and 67-79%
  per month from July to December.
- Of 129,372 tracked V2 legs, 37,149 have an attached order and 27,321 an attached stop-loss.
- Of 19,353 legs the venue liquidated, **539 (2.8%)** had an attached stop-loss, against 21% of all legs. This is
  descriptive: an attached order may have been created after a given decision.

## Caveats for using it as a decision-time feature

1. **A position key is not a position.** The key is per (account, market, collateral token, side) and is reused by
   every position the trader later opens on it. An order that outlives its position stays `live`. It rests on an empty
   key and executes at once when a new position opens on that key with the trigger already crossed. This explains 14 of
   the 17 stop-losses executed more than 2% from their trigger. Attach orders to legs by time, as in check
   6, not by key alone. A `live` order protects nothing while its key has no open position.
2. **Orders placed with an opening increase exist before the position does.** `created_ts` can be seconds earlier
   than the leg's first record.
3. **`AUTO_CANCEL` marks a position closing**, and the closing can be a liquidation: 11,488 orders. The cancel time
   therefore carries outcome information. At a decision time t, use only orders created at or before t, with their
   trigger as of t (from `updates`), counted as resting if `terminal_ts` is null or after t.
4. **`LiquidatablePosition` freezes:** 123 stop-losses fired while their position was already liquidatable. Of those,
   67 executed later, 55 were cancelled and 1 was still frozen at the end. A stop placed near the liquidation price
   may not protect.
5. **Window start.** The table starts on 2024-06-01. Of the orders created before that date, 2,007 take-profits and
   833 stop-losses were still resting on 2024-07-01. Some of them may sit on stale keys (caveat 1). They are not in
   this table, so early-July decisions may under-count resting orders. Extending the window back means changing only
   `START` in `stops.py`: the 2023 partition is already read.
6. `acceptable_price_usd` and `size_delta_usd` are what the trader submitted. GMX bounds the actual decrease by the
   position size.
7. V1 OrderBook stop and take-profit orders are not included (V1 is 5% of the hazard rows).

## Reproduce

On DANA, from `$DATA_ROOT/census/stops/` (copies of `cluster/stops.py`, `keccak.py` and
`stops.sbatch`), run `sbatch stops.sbatch`. It writes to `out/`. Then copy `out/*` back and run locally:
`OMP_NUM_THREADS=2 python3 -B validate.py`.
