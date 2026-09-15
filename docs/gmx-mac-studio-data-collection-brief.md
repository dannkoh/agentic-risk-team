# GMX historical dataset for a 2 TB Mac Studio

Agent execution brief · prepared 14 September 2026

**Superseded acquisition scope, 15 September 2026:** use the [final GMX/Binance collection handover](gmx-binance-collection-handover.md). The owner now wants collection/preparation of GMX BTC/ETH activity, one Binance perpetual trade-price family and funding/fee evidence in three folders. Exact GMX reconstruction and simulation belong to later work. This older brief remains historical context; its conflicting requirements must not restore the previous collection scope.

This document is a reusable instruction for a data-collection agent. Preparing this brief does not start a download. When the user gives an agent this brief with an instruction to execute it, carry out the collection, local preparation and verification described below. Do not stop after writing another plan or retrieving a handful of demonstration accounts.

## 1. Objective

Work in the existing `agentic-risk-team` repository. Build a reproducible, locally stored historical dataset for research on a risk gate before exposure increases and a monitor of open GMX perpetual positions.

The principal decision markets are **BTC and ETH on Arbitrum One, chain ID 42161**. Cover the agreed five-year study window using **GMX V1 and V2**, retaining their different accounting rules. Download the actual account activity, relevant GMX prices and historical trading conditions. Reconstruct position histories, produce joinable analysis tables and show which observations support which experiments.

Store the data on the user's **2 TB Mac Studio**, or a local volume they explicitly designate. Use public read-only sources first. AWS storage, a full blockchain node and an Alchemy subscription are not prerequisites.

Keep the implementation small: Python, compressed raw files, Parquet tables and DuckDB for local queries. No hosted database, orchestration platform, message queue, dashboard or distributed processing system is needed.

The result must answer practical questions: what was downloaded, which accounts and dates it covers, which prices can be joined to each decision, what remains missing, how much disk it occupies and how to resume or query it.

## 2. Scope and collection boundaries

### Dates and protocol versions

- Preserve the existing study interval, **2021-09-13 00:00:00 UTC inclusive to 2026-09-13 00:00:00 UTC exclusive**. This is a fixed research window, not a date range that moves every time the collector restarts.
- Produce a trailing-year view for **2025-09-13 to 2026-09-13**, end exclusive, from the same stored data. Do not download that year twice.
- Fetch earlier records where needed to establish opening state and trailing price context. For each account, use a defensible starting-state anchor or replay the available relevant history from inception. Merely reaching the start date is insufficient if positions already exist.
- Fetch available later records needed to establish outcomes. Freeze a separate follow-up cutoff no later than the latest complete UTC day available when the run starts. Positions without sufficient follow-up remain censored; never invent future observations.
- V1 and V2 overlap. Collect each version's genuine activity during its applicable periods. Do not force an artificial handover date or represent a V1 position as a V2 position.
- Preserve deployment, upgrade, incident and market-closure boundaries where they affect interpretation. An API path containing `/v1` is not evidence that its data belong to trading protocol V1.

### Accounts and markets

Aim to collect **all available BTC/ETH position-related activity and its address population within the window**, then recover the relevant GMX histories of those accounts. Include longs, shorts, ordinary closes, losses, liquidations and accounts with positions still open at the boundary.

Start with representative batches to validate the pipeline, then expand. The first batch is a milestone, not the final dataset. An address need not have traded throughout all five years. Address counts are not counts of independent people.

For selected accounts, retain other concurrent GMX exposures and liabilities needed for account-risk calculations, including V1/V2 overlap. The initial target decisions remain BTC/ETH, but deleting another open position would understate account risk. If comprehensive cross-version account state cannot be established, report a narrower version-specific portfolio boundary explicitly.

Resolve markets by **chain, protocol version, contract/market identifier, index token and collateral token**, not ticker alone. Include historical BTC/ETH markets that no longer appear in today's listed-market endpoint. Keep other asset classes labelled and outside the cryptocurrency decision cohort.

This project does not require all assets in a person's wallet, all exchanges, all blockchains or all Arbitrum transactions. Retain relevant GMX transfers and settlement movements; do not attempt to infer total personal wealth.

If full eligible-account recovery exceeds measured capacity or practical endpoint access, keep the complete affordable inventory, expand a reproducible subset across years and account activity levels, and publish exact selection rules and remaining work. Never quietly replace the requested population with a few convenient wallets or claim the partial export is complete.

## 3. Raw data to acquire

There are three main input groups. The tables below are logical tables; small related entities may share a file or module.

### A. Account activity and accounting

| Table | Required content | Purpose |
|---|---|---|
| `orders` | Observed creation, update, cancellation, freezing/failure and execution records; account; order key/type; intended size/collateral; direction; trigger/acceptable price; grouping identifiers; native timestamps and transaction references | Recover proposed decisions and their relationship to actual executions. A cancelled order is not a successful trade or a safe outcome. |
| `position_events` | Increases, decreases, closures, liquidations and collateral-only changes; position key; market; collateral token; USD notional and token quantity, both changes and emitted post-event values; collateral; entry/average-price state; execution price; realised PnL | Reconstruct exposure and position lifecycles in native event order. |
| `charges_and_claims` | Actual position, borrowing, funding, liquidation, swap and relevant execution/UI charges; rebates; funding credits; claim updates and claims; raw units and settlement references | Distinguish charged amounts, pending liabilities, earned-but-unclaimed balances and amounts actually received. |
| `cash_movements` | Relevant deposits, withdrawals, collateral transfers, order escrow, refunds and proceeds through the defined GMX account boundary | Reconcile capital movements where evidence permits. A transfer count alone does not establish equity. |
| `state_anchors` | Known-flat evidence or historical opening balances/positions; each position's entry borrowing/funding/claimable-index checkpoints where applicable; block and source | Establish carry-in state and identify accounts whose initial state remains unresolved. |

Keep order creation and execution separately. An executed trade can follow an order by a substantial delay. Preserve relationships between orders, execution parts, fees, swaps and positions rather than joining everything on transaction hash alone.

Actual historical charges take precedence over estimates using today's fee schedule. Keep zero, missing, not applicable and not yet collected distinct. Do not count the same funding credit again when it is claimed.

Retain the position-specific accumulator checkpoints when they change as well as the shared market accumulators. Both can be needed to calculate what an open position owes; a market-wide rate series alone is insufficient.

### B. Shared market prices

| Table | Required content | Purpose |
|---|---|---|
| `oracle_observations` | GMX-relevant index and collateral-token price inputs; min/max where provided; raw value; decimals/scale; feed/provider; source timestamp; block/event order where available | Mark positions and investigate the risk path between account actions. |
| `candles` | Available GMX historical OHLC at each genuinely returned resolution; interval start/end; construction and source | Calculate trailing market features and describe broader market conditions. |

Store BTC/ETH history **once**, shared by all accounts. Add the price series required by other concurrent exposures and collateral tokens. Do not silently fix a stablecoin collateral price to USD 1.

Acquire the finest genuine historical observations that can be obtained at reasonable cost. Preserve native observations so future feature windows remain possible. Record exactly which assets and periods support minute, hourly, four-hour or daily analysis; do not upsample sparse prices into purported minute-level evidence.

Keep these meanings separate:

- A historical execution price describes a particular trade.
- An oracle observation is a price input at its stated time; it need not equal the final executable price after contract rules and impact.
- A candle summarises an interval; it does not describe every path taken inside that interval.

For V1, collect the applicable legacy feed and fast-price inputs and the rules selecting/adjusting them where recoverable. For V2, retain the actual oracle implementation and price semantics applicable to the period. Today's oracle arrangement cannot simply be assigned to all earlier years.

### C. Historical rules and market state

| Table | Required content | Purpose |
|---|---|---|
| `market_definitions` | Historical contracts and markets, index/collateral tokens, decimals, identifiers, active intervals and version | Interpret amounts and avoid joining incompatible markets. |
| `risk_parameters` | Effective-dated liquidation/margin settings, leverage/collateral constraints, fee and impact parameters, borrowing/funding configuration, deployed implementation | Apply the rules actually in force. |
| `market_state` | Relevant open interest, pool amounts/utilisation, funding and borrowing accumulators/rate snapshots, impact-pool or related state required by the applicable formula | Reconstruct accrued charges and assess hypothetical execution where supported. |

Collect these inputs for the markets relevant to the cohort, reusing shared market histories. If a formula depends on another market or shared inventory, retain that dependency explicitly. Do not scan the whole blockchain merely because one field is missing.

Use indexed history and event replay first, then specific historical state reads to fill demonstrated gaps. Historical reads are not automatically required for every trade. A current market endpoint is useful for discovery, but cannot supply old configuration or balances.

Outstanding long/short positions and pool utilisation affect GMX costs. Therefore some market-state fields are accounting inputs even if they are never used as predictive indicators. The applicable version's formulas determine what is necessary. [GMX fee documentation](https://docs.gmx.io/docs/trading/fees/)

## 4. Sources and verified limitations

Read the existing [collection decision](gmx-collection-decision.md), [experiment-readiness report](gmx-experiment-readiness.md), [data audit](gmx-data-audit.md) and [design](design.md) before implementing. Later corrections in the readiness report supersede earlier interpretations.

Use the following as starting points, checking availability and the live schema when execution begins:

| Source | Role |
|---|---|
| `https://gmx.squids.live/gmx-synthetics-arbitrum:prod/api/graphql` | V2 indexed historical entities. Use verified filters and pagination for each entity. |
| `https://api.goldsky.com/api/public/project_cmgptuc4qhclc01rh9s4q554a/subgraphs/gmx-arbitrum-stats/synts-stats-230627214534-0265e1f/gn` | Previously tested legacy V1 statistics/price schema. This single endpoint is not a complete V1 account ledger. Discover the appropriate V1 account/event sources from the retained audit and official code. |
| `https://arbitrum.gmxapi.io/v1` and `https://arbitrum.gmxapi.ai/v1` | GMX HTTP peers for suitable trade, chart and rate reads, and comparisons. |
| `https://arbitrum-api.gmxinfra.io` | Oracle API for its documented market/price routes. |
| `https://arbitrum-api-fallback.gmxinfra.io` and `https://arbitrum-api-fallback.gmxinfra2.io` | Documented Oracle API fallbacks. |
| Public Arbitrum RPC and official versioned contracts/subgraph code | Targeted logs, receipts, block ordering and historical-rule interpretation. Verify the current official RPC URL instead of inventing a host. |

GraphQL is an API, not a guarantee of unlimited historical retention. GMX recommends it for full indexed history and custom analytics. Query its actual schema; historical fields may be absent or null. The Oracle fallbacks are not replacements for the GraphQL endpoint. [Integration guide](https://docs.gmx.io/docs/api/integration-guide/), [GraphQL documentation](https://docs.gmx.io/docs/api/graphql/), [fallback documentation](https://docs.gmx.io/docs/api/rest-api/fallback-urls/)

For V2, the existing collectors already exercise `tradeActions` and `positionChanges`; extend these with the related accounting entities after schema inspection. For V1, the successful chain-log audit used Vault `0x489ee077994B6658eAfA855C308275EAd8097C4A`, including `IncreasePosition`, `DecreasePosition`, `UpdatePosition`, `ClosePosition`, `LiquidatePosition`, `CollectMarginFees` and `UpdateFundingRate`. Reuse the matching ABI and decoding evidence under `.local/gmx-audit/v1/` where present. Verify applicable contracts and event signatures across the requested years rather than assuming that one audited deployment describes every period.

Existing observations to preserve in the implementation:

- The tested `/prices/ohlcv` route selects newest-first after applying its lower bound. A very old `since` does not establish a forward historical cursor. Default limits can return only a recent portion of history.
- That response contained OHLC **without a volume field**. The two chart API families also use different timestamp units. Inspect and preserve units per source.
- Older intraday candle coverage remains limited in the tested routes. Do not interpret a request with an old date as proof that the response covers it.
- GMX's documented chart open can equal the preceding candle's close, while the current high/low reflect oracle bounds within the interval. An open outside the current high/low is therefore not sufficient evidence of corruption. Retain such rows and apply source-aware checks. [Chart construction](https://docs.gmx.io/docs/trading/order-types/#charts)
- Indexed oracle events can be irregular. No matching event in a scanned interval is not evidence that the price stayed constant, nor necessarily evidence of missing blockchain blocks.
- Matching responses from peer servers are useful consistency checks, but not independent proof against the chain.
- Observed endpoint failures do not establish a numerical rate limit. No unlimited-capacity assumption is justified. Respect service responses and documented policy. [Troubleshooting](https://docs.gmx.io/docs/api/troubleshooting/)

Useful local implementation references:

- [Existing V2 exporter](../scripts/gmx_download.py): exports all-market V2 indexed order history. It currently writes uncompressed responses, JSONL and CSV, and does not provide the complete price/account/rule dataset or a disk-space safeguard. Its resume path reuses cached queries rather than persisting a direct next-page cursor.
- [Working V1 price query](../scripts/gmx_v1_price_query.py): demonstrates legacy BTC/ETH feed retrieval. It is a small example, not a resumable bulk collector. Its `10^8` conversion is specific to those checked legacy feed series.
- [Existing evidence builder](../scripts/gmx_experiment_evidence.py): preserves selected accounting and timing checks.
- Ignored `.local/gmx-recovery/`, `.local/gmx-audit/`, `.local/gmx-access-clarification/` and `.local/gmx-graphql-prices/`: inspect and reuse verified evidence if present on this machine. They may not arrive with a Git checkout.

Do not assume these scripts are already production-ready. Extend their useful code with a small shared request/cache layer and separate V1/V2 interpretation where needed. Preserve existing evidence and unrelated repository changes.

## 5. Execution sequence

### Stage 1 — Set up the local destination and freeze the configuration

Confirm the executing machine is the intended Mac Studio. Resolve the repository from the environment. Unless the user supplies a destination, use a local directory such as `~/Datasets/gmx-arbitrum`; expand it to an absolute path in the saved configuration. Avoid an iCloud-synchronised Desktop/Documents directory.

Measure the destination volume's capacity and **currently available** space; a 2 TB drive is not necessarily an empty drive. Record these practical defaults in one JSON configuration:

```json
{
  "chain_id": 42161,
  "protocol_versions": ["v1", "v2"],
  "decision_assets": ["BTC", "ETH"],
  "study_start_utc": "2021-09-13T00:00:00Z",
  "study_end_exclusive_utc": "2026-09-13T00:00:00Z",
  "trailing_year_start_utc": "2025-09-13T00:00:00Z",
  "followup_end_exclusive_utc": null,
  "data_root": null,
  "public_reads_only": true,
  "paid_provider_budget_usd": 0,
  "initial_requests_per_second_per_service": 1,
  "initial_concurrent_requests_per_service": 1,
  "reserve_disk_fraction": 0.20,
  "minimum_free_bytes": 200000000000,
  "maximum_dataset_bytes": 1500000000000
}
```

Fill the two null configuration values before acquisition. These pacing values are starting settings, not claims about a published quota. `maximum_dataset_bytes` is a safety ceiling, not a forecast or a target to fill.

Set the free-space reserve to the larger of 200 GB and 20% of the destination volume. The total dataset allowance is the smaller of 1.5 TB and `existing_dataset_bytes + currently_available_bytes - reserve_bytes`. Check current free space independently on every run, and stop cleanly if the reserve cannot be maintained. This avoids counting already retained files twice on resume. Include raw data, derived tables, working files and DuckDB spill in the allowance. On a nominal 2 TB volume, the reserve is approximately 400 GB.

If running on another machine without access to the intended destination, prepare the code and instructions there, but do not launch the bulk transfer to an assumed local disk. This is a destination issue, not a reason to redo the research.

### Stage 2 — Establish the inventory and measure representative chunks

1. Capture the relevant schemas and market/token/contract mappings, including historical markets.
2. Build an inventory by month, version and decision asset: available event counts where exposed, earliest/latest observations, distinct-account discovery progress and endpoint coverage.
3. Validate a small but useful set of complete chunks across early V1, early V2, a recent period and busy/adverse periods. Reuse existing verified chunks. Exercise BTC and ETH and both directions; do not spend the whole run repeating isolated access probes.
4. Measure response bytes, compressed raw bytes, Parquet bytes, elapsed time, retries, decoded row counts and peak temporary disk use.
5. Write an initial size/time estimate and continue automatically if the public endpoints and disk allowance support the work. There is no arbitrary one-hour or one-gigabyte collection target.

A temporary API failure or an unavailable price entity should not halt unrelated account collection. Record the exact unresolved interval and pursue an appropriate alternative source while other ready chunks progress.

### Stage 3 — Download shared inputs and the main activity inventory

Collect BTC/ETH market histories and relevant rules once. Download position-related activity in bounded time chunks to discover accounts and orders. Prefer efficient time-range/batched queries where supported instead of issuing one request for every trade or rediscovering the same account repeatedly.

Use V2 first to establish the working pipeline, then V1 for the earlier years, with both retained in overlap periods. The acquisition order is not permission to abandon V1 or reduce the study to V2's shorter history.

### Stage 4 — Complete account histories and required market dependencies

For each discovered account, retrieve the missing relevant positions, orders, charges and cash history, including pre-window anchors and concurrent exposures. Cache identities globally so overlapping account requests do not repeatedly fetch the same transaction, market record or block header.

Add the extra market and collateral-token histories that account reconstruction actually requires. Where detailed custody accounting cannot yet be established, retain the observed position dataset and mark account-equity eligibility separately.

For unresolved rule histories, inspect the authorised setting-changing contracts and their events, including internal/controller-originated changes where applicable. A list of direct transactions to a configuration store is not proof that every setting change was recovered.

### Stage 5 — Normalise, join and validate incrementally

Process complete chunks into Parquet; do not wait for all five years to finish before checking interpretation. Build lifecycles and coverage reports as chunks become available. Resolve cross-month carry-in state rather than resetting balances at file boundaries.

Create candidate-decision tables and a small demonstration of joined inputs. Retain source data for later feature and outcome choices. Final modelling, policy backtesting and manuscript changes are separate work.

### Stage 6 — Finish or provide a precise partial handover

Continue across the declared inventory until complete or until a demonstrated source/storage constraint prevents further dependent work. Do not finish with only a plan, empty schema or access test.

If blocked, finish independent tables, save the queue and checkpoints, and report the specific entities, accounts, date intervals and missing inputs. Distinguish an endpoint failure from a source that genuinely lacks the required records. Do not buy a service, narrow the study dates or delete source evidence to make a completion flag turn green.

## 6. Reliable downloading without excessive machinery

- Use one collector process with resumable chunk tasks. A JSON checkpoint per active chunk plus an append-only request ledger is sufficient; add a small SQLite catalogue only if measurements show the file-based inventory becoming awkward.
- Start with daily request windows for busy event entities and monthly windows for sparse entities. Storage partitions need not match request windows. Split oversized requests adaptively.
- For each entity, use a verified stable cursor or `(timestamp, unique ID)` ordering. Do not assume timestamp alone is unique. Follow the endpoint's termination rule; where there is no explicit cursor termination, obtain an empty page. Offset pagination over changing data is a fallback, not a default.
- Save source, query/variables, fixed time bounds, page cursor, response status, fetch time, byte count and checksum. Persist a successful response before advancing its checkpoint. On restart, verify the last committed output and resume from the saved cursor without duplicating accepted rows.
- Treat GraphQL responses containing `errors` as unsuccessful for that chunk even when HTTP status is 200. Retain partial/error responses as evidence, but do not declare their pages complete.
- Use request timeouts, an identifying user agent and bounded response sizes. On 429, honour `Retry-After`; otherwise use exponential backoff with jitter for transient failures. After several failed attempts, defer the chunk and continue independent work. Do not retry forever or hammer a broken endpoint.
- Begin at one request per second with one in flight per service. Adapt to measured stable performance and documented policy. Treat peer deployments as one service for initial pacing; fallbacks improve availability, not permission to evade throttling.
- Keep counters across restarts: successful pages, attempts, transferred bytes, stored bytes, deferred chunks and elapsed time. A per-process counter alone can conceal the total workload.
- Use atomic file replacement and a destination lock to prevent two collectors writing the same chunk. Check disk headroom before committing each chunk and before a large conversion/compaction.
- Resume manually or through the user's chosen goal runner. A foreground terminal or an existing persistent terminal session is sufficient. Do not create a recurring automation or background service just to download a fixed historical dataset.

## 7. Required joins and derived state

**Yes, joins are required.** Store the source tables separately and connect them using stable identifiers and time. The number of price rows does not need to equal the number of transaction rows.

### Identifiers and exact accounting

Every normalised record should retain its source entity ID, chain ID, protocol version, source reference and relevant account/market/position/order identifiers. Preserve original address spelling for case-sensitive source queries; use a consistent canonical address for local joins.

Use `(chain_id, transaction_hash, log_index)` for actual log identity, plus contract/sub-event identifiers where needed. A transaction can contain many legitimate events. Indexer entities that are not individual logs need their own source-qualified identity and a mapping to supporting events, rather than a fabricated log index.

Sort state changes by block number, transaction index, log index and any verified within-log sub-event order. Retrieve ordering evidence for ambiguous ties. Pagination order by ID is not necessarily accounting order, and equal timestamps do not authorise an arbitrary order.

Position keys can be reused after a closure. Build a lifecycle identity from the versioned position identity and a verified opening event or episode sequence; do not merge a close and later reopening into one position history.

### Joining prices and rules to decisions

1. Reconstruct all relevant position state **immediately before** the decision. For order-submission examples, exclude the later execution from inputs. Retain execution time for a separately defined execution-time analysis.
2. Attach the latest preceding eligible price for the correct asset, source/regime and time. If a same-block observation cannot be shown to precede the decision, do not assume it was available.
3. Retain the joined observation's age, source timestamp, block time, candle completion time and any known publication time. Historical download time is not historical public availability. When publication latency is unknown, state the retrospective assumption.
4. Use completed candles only. At 10:15, the eventual high/low/close of the 10:00–11:00 candle are unavailable.
5. Apply the rule/state record effective at that block or interval. Preserve unresolved initial settings and historical gaps. Do not carry today's configuration backwards.
6. Use a declared freshness tolerance for each derived view; expose stale/missing joins. Do not forward-fill across arbitrary price gaps or interpolate a fabricated liquidation path.

Also prepare **holding intervals** between account actions, with state and shared-price references. The monitor must be able to observe an open position when the trader does nothing. Avoid materialising a minute-by-minute row for every account across all five years; expand only relevant open intervals at a later chosen cadence.

### Features and outcomes remain separate

Create joinable `position_lifecycles`, `account_state_intervals`, `gate_candidates` and `coverage` tables. Keep future outcome records in a separate table keyed by the candidate/lifecycle so execution prices, closing PnL and future high/low values cannot accidentally enter pre-decision inputs.

For each observed outcome, retain its definition, observation-window start/end, observed or censored status, intervening trader actions, and the time the outcome matured or became available under the declared convention. Keep unknown availability explicit. A terminal outcome under the trader's actual actions is not automatically a fixed-horizon or counterfactual label. These fields also let later reflection retrieve only outcomes that had already matured.

Do not call every order event a training example. Group linked execution parts and TWAP/order metadata under a documented decision definition. Retain cancelled and unsuccessful instructions without inventing their unobserved outcomes.

## 8. Efficient local storage

Use two durable representations:

1. **Compressed raw evidence**, preserving the fetched source values and enough request information to replay interpretation.
2. **Parquet analysis tables with Zstandard compression**, containing typed, normalised records and source references.

Do not also keep full uncompressed JSON, full CSV and duplicated joined exports for the whole dataset. Small CSV samples are useful for inspection. DuckDB can query Parquet directly; a second database copy of every row is unnecessary.

Suggested layout, relative to the resolved data root:

```text
gmx-arbitrum/
  config.json
  README.md
  manifests/
    sources.json
    schemas/
    requests.jsonl
    files.jsonl
  checkpoints/
  raw/
    v1/<entity>/year=2021/month=09/part-000001.jsonl.gz
    v2/<entity>/year=2023/month=08/part-000001.jsonl.gz
    chain/<entity>/year=2023/month=08/part-000001.jsonl.gz
  tables/
    <table>/protocol=v1/year=2021/month=09/part-000001.parquet
    <table>/protocol=v2/year=2023/month=08/part-000001.parquet
    shared/<small_reference_table>.parquet
  derived/
    position_lifecycles/
    account_state_intervals/
    gate_candidates/
    features_demo/
    observed_outcomes/
  reports/
    progress.json
    coverage.parquet
    gaps.csv
    validation.md
    budget.md
    handover.md
  work/
```

Practical storage rules:

- Partition large tables by protocol/year/month. Keep account and market as columns. Avoid a directory per wallet or per minute; that creates excessive small files.
- Aim for reasonably sized compressed parts, approximately 64–256 MiB when volume warrants it. Sparse months can be smaller. Batch small completed chunks without holding an entire year in RAM.
- For raw JSONL, an envelope per fetched page can retain request metadata and the original response body as text, together with its checksum. Alternatively retain compressed original response files with a manifest. Choose one scheme; do not retain both indefinitely. Make completed raw parts immutable and checkpoints refer to durable committed pages.
- Record checksums for retained raw parts and original response bodies where preserved. Keep source-to-Parquet record references. Rebuilding a derived table should not require another network download.
- Keep monetary integers and their scales exact. Arbitrary `uint256` values do not fit an ordinary 64-bit integer, and some exceed fixed decimal types. Use lossless integer strings for raw values and validated decimal columns where representable. Use floats only for appropriately derived statistical features.
- Preserve nulls and explicit units. Store UTC timestamps consistently and preserve original timestamp units/source values. Do not apply the V1 feed's eight-decimal conversion to unrelated V2 fields.
- Stream downloads and conversions. Use a modest configurable DuckDB memory limit, initially around 4 GB, and place its temporary files under `work/` so disk usage is counted.
- Reserve temporary space before compaction. Verify replacement file counts/checksums before removing superseded generated parts. Never delete the sole copy of source evidence or unrelated user files to free space.
- Keep bulk data outside Git. Record code/configuration and compact documentation in the repository; do not commit keys, raw wallet datasets or generated multi-gigabyte files.

Use the existing Python environment where suitable. Add only the dependencies actually needed, normally PyArrow and DuckDB alongside the existing HTTP approach, and record tested versions. Do not install a large analytics stack solely to convert JSON to Parquet.

## 9. Indicators and optional enrichment

Calculate indicators locally from trailing eligible observations. Initial demonstrations should cover recent returns, moving-average distance/trend and realised volatility, alongside reconstructed position size, collateral and unrealised PnL. Margin buffer, accrued costs and account equity require their additional validated inputs.

Record formulas, lookback, input cadence, minimum observations and missing-data treatment. Do not calculate a regular one-minute volatility series from irregular oracle events as though they were evenly spaced. A demonstration can use a supported regular candle interval without fixing the eventual experiment cadence.

Do not finalise forecast horizons, monitor frequency, model choice or risk thresholds during collection. Preserve enough genuine inputs to assess those choices afterwards.

| Extra data | Collection decision |
|---|---|
| GMX market volume | Useful but optional. Prefer a verified historical market aggregate. If calculated from trades, use the full relevant market activity, count each executed notional change once and label increases/decreases and inclusions. A selected-account sum is cohort volume, not total GMX market volume. |
| GMX long/short open-interest ratio | Optional feature derived from validated outstanding notional/token amounts. State its definition and treatment of a zero denominator. It is not a ratio of independent people, and transaction flow is not outstanding interest. |
| Cross-exchange volume, Binance prices, other venues' long/short ratios | Outside the initial scope. Do not substitute them for missing GMX oracle history. |
| Order books, news, social sentiment and precomputed indicator services | Outside the initial scope; no need to acquire them to finish the core dataset. |

Unknown spare cash may later be represented by explicitly labelled experimental capital scenarios, as discussed with the user. Preserve real trades and allocated position collateral. Do not insert random starting balances into factual tables or create three supposed independent examples from one trajectory. Scenario variants must remain grouped with their original episode in evaluation splits.

## 10. Validation and eligibility

Validate every completed chunk structurally, and validate accounting across chunk boundaries. Add focused tests for real failure modes rather than a broad testing framework.

| Check | Required result or explicit limitation |
|---|---|
| Download completion | Valid response, advancing cursor, correct inclusive/exclusive bounds and demonstrated pagination termination. Compare counts before/after where the indexer exposes reliable counts. |
| Restart | Interrupt and resume a representative chunk; accepted IDs, counts and outputs match uninterrupted processing without duplicate rows. |
| Exactness | Raw large integers, decimals and nulls survive the round trip. Missing charges never become zero. |
| Uniqueness and joins | No unintended duplicate source records; order/position/fee joins have the intended cardinality rather than multiplying money through many-to-many joins. |
| Chronology | Same-second events and same-key close/reopen cases use verified native order. Pre-decision features contain no later execution or incomplete candle information. |
| Accounting | Replayed sizes and collateral reconcile to emitted states where present; fees, claims and settlement amounts are treated once. Reconcile by version and handle insolvency as owed versus collected amounts. |
| Initial and terminal state | Carry-in positions and liabilities are anchored or flagged; still-open positions and inadequate follow-up remain censored. |
| Price/rule coverage | Per asset/version/month, report first/last observations, boundary coverage, gaps, staleness and supported resolution; distinguish absent source data from unattempted or failed collection. |
| Independent corroboration | Check representative opens, closes, liquidations, upgrades and ambiguous cases against original receipts/logs and versioned code. Cache corroboration by transaction/block. |
| Offline rebuild | Rebuild a representative normalised/joined slice from retained raw data with network disabled and reproduce its accounting results. |

Count agreement with an indexer establishes consistency with that query, not proof of a complete chain index. A gapless list of UTC dates likewise does not establish continuous usable prices.

Store separate eligibility fields, with reasons, for:

- complete indexed extraction;
- reconstructed position state;
- reconstructed defined-account exposure;
- supported market-price path at a declared resolution;
- supported historical rules and cost calculations;
- reconciled account capital/cash flows;
- adequate outcome follow-up.

These statuses must be independent. A recorded liquidation may be established when its exact preceding margin-buffer path cannot. An account can support position analysis while remaining ineligible for an account-return/Sharpe calculation. Publish usable counts for each experiment instead of one misleading global completeness percentage.

Historical outcomes do not reveal how a trader would respond to our hypothetical rejection or early exit. Exact policy comparisons still require an explicit intervention convention for later instructions, released collateral, execution delay and costs. Collection should preserve the inputs, not fabricate counterfactual outcomes.

Preserve account/lifecycle grouping and chronology for later evaluation. Repeated observations and scenario variants are dependent; eventual train/validation/test splits must prevent overlapping future outcome windows and memory records from leaking across time.

## 11. Size, duration, cost and progress

The 2 TB drive is a capacity constraint, not a reason to collect irrelevant data. Do not promise that the full dataset occupies a particular number of gigabytes before measuring all required tables.

Earlier measurements estimated approximately **4.89 GB of uncompressed selected V2 fields** for V2's portion of the study window. That excludes V1, related entities, detailed prices/rules, raw evidence and working files. It is neither the complete dataset size nor a measured Parquet size. See the [existing budget evidence](gmx-data-audit.md).

Build a measured estimate by entity and period:

```text
estimated retained bytes
  = sum(estimated rows in each stratum
        × measured compressed bytes per row in that stratum)
    + manifests + derived tables + temporary-space allowance

estimated acquisition time
  = estimated remaining pages / measured successful pages per hour
    + measured conversion and validation time
```

Use early/recent and quiet/busy samples, not one unusually small response. Report low/base/high estimates with assumptions. Separate transfer bytes, compressed disk bytes, temporary peak space and source request counts. Daily compact tables and full transaction receipts have very different sizes; do not download a receipt per row by default.

Report the trailing-year and five-year scopes separately, identifying shared tables and prehistory/follow-up overhead. Derive them as views/filter counts of one dataset, with size allocation described rather than duplicating their files.

After the first sustained hour, report actual new rows, completed chunks, distinct accounts, calendar coverage, transferred/stored bytes and retries. Project remaining duration as an estimate with uncertainty. A process can run over several days; a one-hour benchmark is not the completion criterion.

Public reads used by the earlier audit incurred no provider data fee. Keep the collection's paid-service budget at **USD 0**. Internet access, local electricity and disk already owned are separate from provider billing. If a paid source becomes necessary, first identify the exact missing workload, test its capability where possible without spending, and present a concrete capped proposal for the user's approval. Do not purchase a subscription or assume old quoted pricing still applies.

Update `reports/progress.json` periodically and provide concise milestone messages. Include completed/pending/deferred chunks, dates covered, exact disk use, free space, throughput and the next useful work. Do not narrate each request or leave a days-long process with no inspectable progress.

## 12. Deliverables and completion criteria

Deliver the following on the Mac Studio:

1. The compressed source evidence, Parquet tables, configuration, manifests and resumable checkpoints under the resolved data root.
2. A small runnable collector/preparation interface with the actual commands for fresh collection, resume, offline verification, normalisation and inspection. Document only commands that have been implemented and exercised.
3. A data dictionary explaining each table, key, unit, time field, source, price interpretation and quality flag.
4. Coverage and gap reports by month, version, asset and relevant account cohort, including the original requested interval and the actual returned interval.
5. Separate counts of addresses, orders, executions, position lifecycles, exposure-increase candidates and examples eligible for each supported analysis. Do not equate these counts.
6. A measured storage/time/cost report, including trailing-year and five-year views and the remaining work where incomplete.
7. A small end-to-end demonstration: select a BTC or ETH account, show an ordered position lifecycle, join pre-decision prices and completed features, retain another concurrent exposure if present, and show a separately labelled observed outcome. Reproduce it offline.
8. A short `README.md` explaining how to open the data with DuckDB/Python and export a small CSV sample. Include tested examples for inspecting earliest/latest coverage, viewing one account and joining a candidate to preceding prices. The user should not need to understand Parquet internals to inspect their data.
9. A final handover with absolute local paths, achieved scope, material limitations and the exact resume command if work remains.

Call the acquisition complete only for entities and intervals whose declared extraction and validation criteria pass. Call the **five-year research dataset complete** only if the requested joint account/price/rule coverage supports the stated experiments; otherwise give the actual achieved scope and an explicit gap inventory. A useful partial dataset should be delivered and clearly labelled, not discarded or relabelled as five-year continuous evidence.

Proceed autonomously through ordinary public reads, local processing and reversible implementation work once instructed to execute this brief. Do not seek repeated permission for those steps. Ask only for a genuinely missing destination, an unavoidable user choice that changes the experiment, or a new paid/external action that lacks authorisation; complete independent work while that issue is outstanding.
