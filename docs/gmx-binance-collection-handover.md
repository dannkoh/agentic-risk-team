# Final collection handover — GMX accounts and Binance perpetual market data

Agreed acquisition scope · 15 September 2026 · for the agent already collecting on the Mac Studio

## 1. Objective and authority

Continue the existing download, preserve completed work, and deliver three organised, verified datasets:

1. **Account activity:** real GMX V1/V2 BTC/ETH exposure changes and the identifiers/state fields needed to interpret them.
2. **Market data:** Binance BTCUSDT and ETHUSDT USD-M perpetual **trade-price candles**, initially one minute, with finer observations where genuinely available and practical.
3. **Funding and fees:** historical Binance funding events, retained observed GMX fee evidence, and a small separately labelled reference for later commission/slippage assumptions.

The research will use the real GMX-derived trading sequence to test a gate before exposure increases and a monitor that can continue, reduce or close exposure in a common simulated market. It needs price observations between trades as well as the actions themselves. It does not require this collector to reproduce actual GMX earnings or develop a trading strategy.

This is a **collection and data-preparation assignment**. A later agent will reconstruct portfolios, calculate indicators and PnL, implement margin/capital scenarios and run the experiment. Do not make completion of those later tasks a condition for delivering the data.

This document supersedes acquisition requirements in the [14 September collection brief](gmx-mac-studio-data-collection-brief.md) wherever they conflict, including mandatory separate mark-price/GMX-oracle histories, full historical GMX cost and capital reconstruction, and a complete original-account portfolio across other assets. Retain earlier reports as evidence, not as instructions to restore the previous scope.

The owner has accepted **one trade-price series per asset as the later simulation's common reference for execution, valuation, margin and funding valuation**. Do not add separate mark-price, spot-price or exact GMX-price acquisition as a prerequisite. These prices remain correctly labelled Binance perpetual trade prices; they are not relabelled as observed exchange mark prices. This is a deliberately simplified perpetual environment, not exact historical GMX or Binance replication.

## 2. Continue the existing work

Use the current Mac Studio checkout, virtual environment, collector and dataset. The review brief reported:

- Repository: `/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/agentic-risk-team`
- Dataset: `/Users/daniel/Datasets/gmx-arbitrum`
- Machine: M2 Ultra, 192 GiB RAM and a 2 TB drive.

Confirm those paths against the running configuration; do not create a replacement checkout or a duplicate dataset merely because a path has changed. Preserve local changes when fetching this handover branch. The old reference archive remains frozen and does not need downloading or extracting again if already present.

The receiving agent's 15 September review snapshot describes substantial acquired data and deployed improvements. Treat it as a dated report, then inspect current local progress. Do not substitute this originating repository's older stopped-collector status for the live Mac Studio state. Heterogeneous accepted row occurrences are not unique trades or research examples.

Before changing task priorities or storage paths, record the running process, checkpoints and queue state. Maintain a single writer for any output partition. Let active writes finish or stop them cleanly before migration; do not launch a competing collector. Apply the revised scope to pending work and retain the original task accounting.

## 3. Dates, instruments and population

| Boundary | Definition |
|---|---|
| Study window | `2021-09-13T00:00:00Z` inclusive to `2026-09-13T00:00:00Z` exclusive. |
| Existing follow-up cutoff | `2026-09-14T00:00:00Z` exclusive. Keep this separate from the study window; do not silently roll it forward. |
| Account source | GMX V1 and V2 on Arbitrum One, chain ID 42161. Preserve overlap and version identity. |
| Target activity | BTC/ETH position-related activity, including both directions, additions, reductions, closures and liquidations. |
| Market/funding instruments | Binance USD-M perpetual `BTCUSDT` and `ETHUSDT`. Exclude spot, COIN-M and dated delivery contracts from the canonical market tables. |

Retain earlier account records where needed to identify a position already open at the boundary. Fetch preceding price context where cheaply available, such as the August 2021 monthly candle files, and label it as prehistory. This does not select model lookbacks or forecast horizons. Retain full downloaded monthly originals but filter canonical views using explicit UTC boundaries.

Aim for the available BTC/ETH activity population across the five-year interval, not only a few audit wallets. An address need not trade for all five years. Include still-open positions and ordinary outcomes; do not select accounts solely because they eventually closed, profited or liquidated.

Other GMX markets already downloaded can stay in the archive, labelled appropriately. Exhaustive collection of those markets or unrelated wallet assets is no longer required for a later BTC/ETH virtual portfolio. Do not describe the resulting selection as each trader's complete real account.

If acquisition remains partial, report exactly which versions, accounts and intervals are covered. Five-year Binance price coverage does not establish five-year GMX activity completeness.

## 4. Dataset one — account activity

Retain the source events and produce a deduplicated, documented Parquet representation. Use the existing verified V1 log decoding and V2 indexed entities rather than restarting source discovery.

| Field group | What to retain |
|---|---|
| Identity | Chain, protocol version, emitting contract, source entity/event ID, account, market/index token, collateral token, native position key and order key where available. |
| Time and order | Original timestamp and units, normalised UTC time, block number/hash, transaction hash/index and log index or other verified within-transaction ordering. Missing ordering remains explicit. |
| Action | Opening/increase, decrease, closure, liquidation, collateral-only adjustment, order status and reason where observed. Keep automatic liquidation distinguishable from a voluntary close. |
| Amounts | Exact USD-size delta; source size before/after where emitted or already reliably derived; available token quantities; direction; collateral amounts and their units. |
| Relationships | Order creation/update/execution references, grouping metadata and source records connecting position changes, execution parts and related fees. |
| Preserved evidence | Recorded GMX execution prices, actual PnL and available fee fields remain source evidence. Their presence does not make them future simulated PnL or costs. |
| Coverage | Requested and returned intervals, pagination termination, unresolved carry-in state, missing dependencies, and source references. |

Keep distinctions between event records and executions. Several events can describe one execution; several executions can belong to one instruction. Position keys can be reused after a close. Preserve the fields that permit a later agent to identify those relationships without inventing them now.

The later experiment may treat observed executed changes as arriving instructions. Consequently, exhaustive recovery of every cancelled/unexecuted order or every original submission is not required before delivery. Keep order evidence already available and acquire links needed to interpret executed changes. Do not label executed-only coverage as a complete submitted-order population.

Use efficient shared time-range or batched collection and local reuse where supported. Retain deployed optimisations that have passed checks. Staged optimisations are not automatically production-ready: validate identity/count equivalence on a bounded slice before relying on them. Avoid reconstructing a large account-by-month request queue when equivalent shared records are already retained.

## 5. Dataset two — market candles and optional finer observations

### Required baseline

Complete the **one-minute perpetual trade-candle** inventory for both symbols over the study and follow-up intervals, plus retained prehistory. Prefer official monthly archives for completed months and daily archives for the final partial month. Preserve original archives and supplied checksums; avoid overlapping daily/monthly downloads when a verified copy already covers the date.

Keep symbol, exchange/product type, interval, opening/closing timestamps, OHLC, base volume, quote volume, trade count and taker-volume fields where supplied. Preserve source units and decimal text; document normalised fields. Distinguish candle intervals from the time their completed values become usable.

Binance's official public-data repository documents daily/monthly archives, futures trade/candle fields and checksum files. It also records corrections to historical archives, so save the downloaded version's checksum and fetch date. [Official archive documentation](https://github.com/binance/binance-public-data)

### Seconds and finer data

The owner accepts minute or second-level data. Minute history is the required baseline, not a ban on finer data.

1. Check whether the **correct USD-M perpetual product** offers native finer candles for the dates in question. A spot API's `1s` support does not establish futures support.
2. If needed, use archived futures trades or aggregate trades to construct second-level candles locally. Distinguish derived candles from provider-native candles and preserve aggregation rules and raw source references.
3. Measure archive coverage, bytes and processing time before expanding fine-grained extraction. Collect it where practical within the local budget; do not turn optional second-level history into a new requirement to download five years of every trade.
4. Keep progressing on complete one-minute coverage while resolving finer coverage. A result with full minute history and a separately identified finer subset is acceptable.

Choose trades **or** aggregate trades for a given finer-data purpose rather than automatically downloading both. Their semantics differ. For old history, use the archive routes; a current API's recent-history window is not an arbitrary five-year backfill route. [Binance market-data reference](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)

Do not interpolate one-minute candles into purported observed second-level paths. An empty second has no observed trade; distinguish an explicit missing interval from any optional carried-forward analytical view. Keep finer records in their own interval/source partition. They are another resolution of the chosen trade-price family, not another venue valuation model.

Do not collect separate mark candles, spot prices, global long/short ratios, cross-exchange volume, order books, news or paid oracle history for this assignment. Preserve already downloaded copies without making their further completion part of the queue.

## 6. Dataset three — funding and fees

This folder has three clearly distinguished components. It must not mix actual source charges with future model assumptions.

### Historical Binance funding

Collect funding records for both perpetual symbols over the matching dates. Prefer available official bulk archives and use the historical funding endpoint for specific missing intervals. Retain:

- symbol and product;
- settlement timestamp and original units;
- signed funding rate, with explicit decimal/percentage interpretation;
- funding interval if provided;
- source identifiers, checksum and provenance;
- associated price or other supplied fields as raw evidence, without requiring a separate mark-price collection.

Preserve zero and missing separately. Do not manufacture zero rates for an absent file or assume every settlement is eight hours apart. Check actual settlement intervals and explain irregularities using available source evidence. The collector stores rates and events; it does not calculate payments for hypothetical positions. Keep settlement time distinct from download time and any known publication time; a realised future funding rate must not later be treated as information already known before settlement.

Binance's historical funding endpoint documents timestamp filters and funding records. Check its current pagination behaviour when filling gaps. [Funding API within the market-data reference](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data#get-funding-rate-history)

### Observed GMX fees already available

Preserve existing fee records and fee fields returned with required account events. Keep version, event type, units, source identity and links to the execution/position. Distinguish collected fees, informational fee calculations, credits and claims; if classification is unresolved, say so.

Do not require exhaustive new GMX fee, borrowing, funding-accumulator, pool or claim/custody reconstruction to finish this revised collection. Existing actual GMX costs remain useful evidence, but will not be added to the later Binance-based model by default.

### Fee references and future assumptions

Save a small cited public commission reference, including retrieval date and relevant product. Start with [Binance's futures fee explanation](https://www.binance.com/en/support/faq/detail/360033544231) and its linked current USD-M schedule. This is a reference, not proof of every trader's historical commission/VIP tier. Private account commission endpoints, account credentials and a five-year reconstruction of Binance fee tiers are not required.

Create a short assumption-status note explaining that commission rate, adverse slippage and any model-specific forced-close charge are to be set by the reconstruction agent. Do not fill unset values with zero, invent historical fee observations, or execute a simulation to produce fees during collection. Historical funding is observed data; these execution-cost settings are later declared assumptions.

## 7. Folder layout and storage

Use the existing dataset root. The three substantive datasets should be visible as three top-level folders. A small separate control folder contains manifests, checkpoints and reports.

```text
gmx-arbitrum/
  account_activity/
    raw/gmx_v1/<entity>/year=2021/month=09/...
    raw/gmx_v2/<entity>/year=2023/month=08/...
    tables/<table>/protocol=v1/year=2021/month=09/part-*.parquet
    tables/<table>/protocol=v2/year=2023/month=08/part-*.parquet
  market_data/
    raw/binance_usdm/<symbol>/<stream>/<interval>/...
    tables/candles/symbol=BTCUSDT/interval=1m/year=2021/month=09/...
    tables/candles/symbol=ETHUSDT/interval=1m/year=2021/month=09/...
    tables/finer_observations/...
  funding_and_fees/
    funding/raw/binance_usdm/<symbol>/...
    funding/tables/symbol=BTCUSDT/year=2021/month=09/...
    funding/tables/symbol=ETHUSDT/year=2021/month=09/...
    observed_gmx_fees/tables/...
    references/fee-reference.md
    references/assumptions-pending.md
  _control/
    collection-config.json
    manifests/
    checkpoints/
    reports/
    work/
```

The tree is a destination convention, not an instruction to rewrite all existing files immediately. Inspect current path dependencies first. Reuse files in place through a catalogue while transitioning. Before any physical moves, checkpoint and stop the existing collector, then relocate completed partitions, verify counts/hashes and update path references. Restart that same collector from preserved progress only after those checks pass. Do not double the whole dataset simply to rearrange folders, delete original provenance, or reset queue ledgers.

If a raw response contains both account and fee information, store it once and reference it from both derived tables. The same applies to shared receipts and headers. Each market-price series is shared across accounts; do not make per-wallet copies.

Keep original ZIP/GZIP/Zstandard files compressed and use Parquet with Zstandard for analytical tables. Do not retain full uncompressed CSV, JSON and database duplicates of the entire history. Small CSV previews are fine. DuckDB should query Parquet directly.

Partition by entity/version/symbol/interval and month as appropriate, not by wallet or second. Avoid millions of tiny output files. Keep arbitrary protocol integers lossless, generally as raw integer strings with recorded scales; use validated decimal fields where representable. Preserve nulls and original timestamps.

Stream conversion and bound working memory. Use the existing proven Python/Parquet/DuckDB implementation; no Iceberg, hosted database or distributed platform is required. Respect actual disk headroom, including raw data, Parquet and temporary spill. Retain the existing free-space safeguard if adequate; otherwise leave at least the larger of 200 GB or 20% of volume capacity free. A nominal 2 TB capacity is not the amount available today.

## 8. Preparation and joins now versus reconstruction later

### Complete during collection

- Validate checksums, response success and pagination; bind caches to source/query/variables, not merely a reused label.
- Normalise units and time, decode required events, deduplicate appropriately and retain raw-to-table references.
- Preserve native event order. Query receipt/header evidence selectively where necessary to resolve meaningful ordering gaps, reusing cached records.
- Produce small market/token mappings. Map GMX BTC/ETH activity to the selected Binance symbols without losing the original contract, collateral and version identity.
- Perform bounded identifier joins to confirm that events, order references and available fee records connect without accidental many-to-many multiplication.
- Compare timestamps and coverage across the three datasets. Demonstrate that an account event can be associated with an earlier completed candle and that funding dates fall within the available market history.

These are acquisition-quality checks, not an account simulator. Native state fields and already verified size-transition checks are useful preparation and should be preserved. Do not build a giant account-by-minute-by-funding table or insist on complete simulated portfolios before handing off.

### Leave to the reconstruction agent

- Final lifecycle/decision grouping and reconstruction of pre-action state where not already available.
- Repricing the preserved USD instructions into simulated coin quantities.
- Maintaining each policy's positions, cash, equity, funding payments and execution costs.
- Indicator calculation, eligibility for particular forecast horizons, labels, interventions and evaluation splits.
- Shared USDT margin rules, starting-capital scenarios and treatment of unobserved intervals.

Preserve these agreed downstream intentions in the data dictionary: increases retain the source USD notional; BTC/ETH share simulated USDT capital; reductions act on the remaining simulated exposure, with no action when already flat; later increases are fresh gate requests. The owner is open to a handful of declared starting-capital scenarios. Their numerical values are **not finalised** and should not be generated, used to filter collection, or counted as additional real accounts now.

## 9. Queue priorities and deferred work

Prioritise in this order, allowing independent families to progress together:

1. Reuse verified existing data and establish the revised inventory.
2. Complete the Binance one-minute candle and funding package.
3. Finish deduplicated BTC/ETH GMX activity over declared contiguous intervals, including required ordering and surrounding position evidence.
4. Produce Parquet tables and coverage reports incrementally.
5. Add practical finer price coverage without blocking delivery of the baseline package.

Defer pending tasks whose sole purpose is exact GMX oracle paths, historical borrowing/funding/pool accumulators, mutable liquidation parameters, full custody cash, exhaustive unrelated-market portfolios or unexecuted-order recovery. Also defer separate Binance mark/spot streams. Mark these tasks **deferred by revised scope**, not successfully downloaded, and retain acquired outputs.

Keep the collector's already tested service-specific pacing, backoff and resume behaviour. Respect 429/`Retry-After`, transient failures and published limits. Do not restart from the original conservative probe settings or increase rates indiscriminately. Public reads have a USD 0 new-provider budget; no paid subscription or credential setup is required by this handover.

Do not promise a three-day, seven-day or one-month completion from row counts or a brief throughput probe. Measure remaining required archive files/query scopes and current successful throughput. Report completed chunks, retries, stored bytes, disk headroom and remaining dependencies. Continue useful independent work when one source is deferred or temporarily unavailable.

Where useful, report the trailing-year slice `[2025-09-13, 2026-09-13)` alongside the full five-year inventory, deriving counts and storage estimates from the same files. Do not make a duplicate annual dataset or confuse transferred bytes with retained compressed size.

## 10. Delivery and completion criteria

Deliver the three folders and the following small handoff documents:

| Deliverable | Required content |
|---|---|
| Dataset README | Absolute root, the three folder roles, table list and tested commands to inspect one account, one candle interval and funding records. |
| Data dictionary | Keys, units, time conventions, source/derived distinctions, and the single trade-price convention intended for later simulation. |
| Coverage matrix | Required versus returned dates by dataset/version/symbol/resolution; completed, partial, failed, absent and deferred scopes. Separate prehistory, study and follow-up. |
| Account inventory | Deduplicated account/action counts by version and period, relevant state-field availability, ordering gaps and carry-in concerns. Do not label source rows as training samples. |
| Integrity report | File checksums, pagination and duplicate checks, candle timestamp coverage, funding-event checks, bounded relationship tests and an offline rebuild of a representative slice. |
| Operational handover | Running/stopped state, exact resume/preparation commands, remaining jobs, actual disk use, measured throughput and uncertainties. |
| Later-agent notes | Preserved assumptions, unresolved reconstruction questions and which actual GMX fields must not be mixed with simulated results. |

Validate the two symbols and each stream separately. A successful file checksum does not prove uninterrupted time coverage. Report missing candles and unresolved funding periods explicitly. Count source records, unique events, accounts and overlapping representations separately.

The **core acquisition package** is complete when its declared five-year BTC/ETH activity extraction, one-minute market data and funding inventory have passed their collection checks, with required fields and known limitations documented. Optional finer coverage and preserved GMX fees have their own statuses. If any core interval remains unavailable or incomplete, deliver the useful partial package with exact gaps and a resumable queue; do not silently shorten the requested dates.

Do not require or claim a completed five-year risk experiment. Do not delete older evidence, fabricate missing values, multiply accounts through synthetic capital settings, or begin model training. Finish the authorised collection and preparation work, then hand the reusable data to the reconstruction agent.
