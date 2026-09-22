# Local GMX dataset: storage, queries and limitations

The destination is `/Users/daniel/Datasets/gmx-arbitrum`. Its frozen configuration preserves the study interval **2021-09-13 inclusive to 2026-09-13 exclusive**, the trailing-year start **2025-09-13**, and a separate follow-up cutoff. The public collector's retained subset grows as its durable queue advances. Completed chunks and the original four-account evidence slice do not constitute the completed five-year population.

Use the destination's actual `config.json` when moving this workflow. Data, the Python environment and DuckDB spill live on the destination volume and count toward its measured allowance. The collector checks the larger of a 200 GB free reserve and 20% of the volume, subject to the configured 1.5 TB dataset ceiling. Source files stay outside Git.

## Run and resume

From the repository, the destination environment provides the needed PyArrow and DuckDB packages:

```sh
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum status
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum run
```

`run` resumes accepted cursors rather than starting a new download. It skips completed chunks and preserves errors, retry deadlines and partial progress. Inspect `reports/gaps.csv` and the checkpoint before retrying deferred work. Run only one collector per destination; the driver enforces an exclusive lock. Entity/version filters and page/chunk budgets are available for targeted troubleshooting, not a declaration that the population is complete.

For an unbounded online `run`, `parallel_service_workers=4` permits up to four service groups to progress together. Actual requests share a per-service lock, including boundary-header requests made for explorer tasks. One process still owns the destination lock, and metadata/checkpoint writes are serialized. Initial pacing remains one request per second per service; peer hosts share their service bucket and backoff. The groups are:

| Service group | Work sharing its limit |
|---|---|
| `gmx-squid` | V2 indexed positions, actions, orders, fees, claims, market inputs and counts. |
| `arbitrum-public-rpc` | Native V1 Vault/router/orderbook/feed logs, V2 oracle/configuration/accounting logs, targeted transactions/receipts and block headers. |
| `gmx-legacy-goldsky` | V1 indexed prices and funding observations. |
| `gmx-market-http` | Shared HTTP candles, including peer hosts. |
| `arbitrum-blockscout` | Candidate DataStore/Vault direct transaction history; this fifth group does not increase the four-worker cap. |

Runs bounded by `--max-pages` or `--max-chunks`, and all offline runs, remain serial. Ctrl-C requests a cooperative stop: workers finish or fail their bounded in-flight network request, commit accepted pages, and drain before the process releases its lock. An interrupt can therefore take time; committed checkpoints remain durable. Order-only Squid connections (`squid_connection_entities: ["orders"]`) and saved entity page caps reduce known query waste. Service overlap does not guarantee a particular speedup or a full-dataset ETA; both primary V2 entities still share the Squid limit.

The offline commands are:

```sh
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum verify
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum prepare
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum expand
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum prepare-acquired
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum estimate
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum report
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local.py --data-root /Users/daniel/Datasets/gmx-arbitrum compact
```

`verify` checks retained raw/checkpoint hashes, page identities, bounds, count/termination evidence and deterministic normalisation where supported. `prepare` rebuilds both selected verified V2 and V1 reference slices, including the existing exact integer evidence checks and seven selected V2 decision examples. `prepare-acquired` derives separate tentative V2 and native V1 states over currently committed acquisition plus reference records. `expand` records every newly discovered BTC/ETH account and its whole-account history queries, together with shared dependencies, in the durable queue; it performs no download. Subsequent `run` calls collect that expanded queue. Repeat expansion as activity discovery grows. `estimate` writes the scoped V2 primary-activity scenarios described below. These driver commands use the destination lock.

For a read-only snapshot while the collector holds its lock, run `scripts/gmx_local_report.py --data-root /Users/daniel/Datasets/gmx-arbitrum` with the same Python environment. It snapshots committed checkpoints and can run while collection continues. It performs no network reads and leaves `progress.json`, raw files and collection checkpoints unchanged. Active collection may have advanced when the report finishes.

`compact` creates a queryable acquisition snapshot with larger Zstandard Parquet parts, default target 128 MiB when volume warrants it. It pins checkpoint-committed inputs, verifies raw/Parquet checksums, preserves conflicting source values and writes an occurrence-level provenance table. The atomic `manifests/analysis-compaction.json` pointer identifies its complete generation under `analysis/`. Small entities remain smaller. Original raw evidence and page files stay intact; this is a storage improvement, not certification of accounting or training eligibility. Stop the collector cleanly before compaction.

The enabled `additional_history_collection` and `additional_accounting_collection` flags add V1 router/orderbook requests and emitted settings, legacy native feed observations, account-wide V2 claims/funding transfers, and native account/market/impact/funding updates. Existing account batches are upgraded through separate durable planning markers. Previously accepted positions seed reusable fixed 10,000-block accounting queries; new observations add dependencies before cursor advancement. Indexed actions without a block still require native corroboration. These collectors do not establish silent historical settings, every deployment, complete external token/native-ETH movement, or reconciled account capital.

`header_evidence_reuse` enables reuse of already committed native block headers from the same Arbitrum RPC source. The original task remains immutable. Before a request, its checkpoint records a fixed plan separating exact number/hash matches from the blocks still needed. Reused evidence is checked against its original request, response, native result, checkpoint and Parquet part; only an actual residual RPC response creates a new acquisition page. A wholly reused task has status `available_evidence_reused`, zero new pages and zero newly collected rows. Its coverage names the original source proofs. Mixed batches retain their actual `request_blocks` and report reused and newly collected headers separately. Offline verification replays both kinds, including interrupted plans. These statuses establish the requested header evidence only, not complete account chronology or independent chain consensus. Reuse remains bounded by the configured index capacity; unindexed blocks continue through normal acquisition.

`direct_rule_history_collection` adds candidate DataStore/Vault explorer transaction listings. A successful short page certifies only that bounded endpoint listing; a conservative 10,000-row cap splits the block range and leaves the parent `superseded_by_split`. A single-block cap is `source_limited`, never completed history. Internal controller calls, deployments, initial storage and effective rule intervals still need separate evidence. Exact direct-setter arguments are retained without assigning unverified economic units or historical implementation applicability.

`targeted_transaction_collection` durably records each evidence reason in `manifests/transaction-evidence-tickets.jsonl`, then schedules method/hash batches of at most 20. Previously assigned hashes keep their immutable task; later reasons remain independently journalled and checked against native result anchors. Selected, checksum-verified reference replies are reused in `tables/reference/transaction_evidence/` and `manifests/reference-transaction-evidence.json`, not labelled as new network requests. `tables/reference/rule_transaction_history/` contains the 696-row reference listing plus its matching corroborations. The collector does not request a receipt for every position row, and receipt success does not prove payment to the account.

`claim_receipt_collection` adds automatic receipt recovery for authenticated ClaimFunding observations belonging to the observed account cohort. It requires targeted transaction recovery. Startup authenticates previously committed legacy and account-filtered claim pages; new source pages leave durable hints before cursor commit, then are authenticated after their raw and Parquet are committed. Cohort growth re-filters compact observations. The default high-water eight and low-water two are outstanding batch bounds, with at most 20 hashes per batch. Refills wait for source workers to drain and run independently of the primary-activity discovery threshold. Pure claim batches rotate with ordinary and accounting bulk work, sharing the existing RPC pacing. Deferred assignments retain backpressure and remain explicit; a full deferred batch window can require retry recovery before more claims are scheduled. `checkpoints/claim-recovery-v1.json` reports the actual backlog and conflicts.

Config log tasks yield after one accepted page because splitting and exact-block recovery can require several source attempts. Other tasks retain the existing eight-page quantum. This is runtime scheduling; stored task/query fingerprints remain unchanged.

`erc20_boundary_collection` adds two-direction token Transfer queries for observed GMX position account/collateral/counterparty/month combinations. Each filter fixes one token and one GMX counterparty, with at most 100 eligible accounts in the opposite topic. Frozen account batches and authenticated source references are journalled before either query; monthly block cutoffs require retained header and predecessor proofs. Account discovery extends this plan during normal full runs. A direct boundary filter misses intermediate escrow/custody legs and does not establish full cash history, deployment applicability or starting balances.

The offline `prepare-transfers` command reuses selected original receipts and committed acquired receipt pages. It publishes `manifests/transfer-evidence-preparation.json` after immutable Parquet generations under `derived/transfer_evidence/generations/`. Physical transfers, source occurrences, decode gaps and conflicting versions are separate tables. Amounts remain exact strings; block/transaction/log order is typed. `plan-transfers` explicitly extends the durable candidate query plan without network calls. These commands require the exclusive writer lock. Source receipt success, a WETH burn or custody credit does not by itself prove wallet payment or native ETH delivery.

The measured swap-tail timeout persists even with a two-row connection witness. `squid_terminal_connection_entities` therefore remains empty. `representative_batches_before_bulk=2` bounds how long dependency batches stay ahead of bulk work per service. The two known slow Squid swap families use one request attempt per dispatch and task-specific transport-timeout deferral. HTTP 429, Retry-After and server failures continue to apply shared service backoff; source queries, count checks and accepted rows are unchanged.

For a read-only workload audit, run `scripts/gmx_local_workload.py --data-root /Users/daniel/Datasets/gmx-arbitrum --output-dir /absolute/workspace/report-directory`. It separates per-service rates, backlog and primary activity from mixed row totals. Its count-defined request bounds and days/week planning allowance are not a measured whole-job ETA.

For incremental funding-claim evidence while collection continues, run the following standalone preparer. The output must be outside the acquisition and reference roots:

```sh
/Users/daniel/Datasets/gmx-arbitrum/work/.venv/bin/python scripts/gmx_local_claim_prepare.py --data-root /Users/daniel/Datasets/gmx-arbitrum --output-root /Users/daniel/Datasets/gmx-claim-evidence --max-missing-receipts 20
```

It authenticates original receipt and ClaimFunding requests, source hashes and the observed account cohort before publishing immutable incremental Parquet. `manifests/claim-delivery-preparation.json` pins the current generation. Receipt versions, source occurrences, direct recipient links, unresolved interpretations and conflicts remain separate tables; consumers must join the current conflict table before accepting a link. Separate designated-receiver tables retain uniquely matched positive payments to another explicitly named receiver, and zero-claim tables retain observed zero amounts without calling them deliveries. Native observation identities remain stable across equivalent hexadecimal spellings; differing original encodings stay in occurrence provenance. The preparer makes no source requests or acquisition writes, enforces the disk reserve and bounded scratch storage, and proposes missing receipts without scheduling them. Exactly matched ERC20 delivery to a named recipient does not establish account control, native ETH delivery, full account cash or earnings allocated to a position. The separately enabled automatic collector handles sustained receipt scheduling; this offline preparer remains a distinct interpretation snapshot.

Config pages use `normalization_version: 2` for corrected typed boolean values. Version 1 accidentally left `value_bool` null while preserving the true/false value in `value_raw` and `event_fields_raw_json`. An absent page version means legacy version 1; explicit nulls or unsupported versions are invalid. Offline verification reconstructs each page using its recorded version. New version-2 Parquet paths are distinct, so a restart can retain an uncommitted legacy part and commit a corrected part without overwriting evidence. Previously committed raw and Parquet files remain unchanged. The separate authenticated rule-evidence correction generation provides a query view for affected old observations; correcting a typed boolean does not establish historical rule applicability or a complete effective interval.

GMX native execution and settlement evidence, applicable oracle bounds, and historical rules are the pricing authority. GMX chart candles are separately labelled context. The pre-existing Binance files were not imported and must not fill missing GMX prices. See [the price authority policy](gmx-price-authority.md).

`exact_block_log_fallback_url`, when enabled as `https://arbitrum.drpc.org`, permits a narrowly scoped settings recovery. Only an explicit Config `eth_getLogs` application timeout after narrowing to one block qualifies. The collector verifies that block's original-RPC header, then asks the evidenced fallback for the same address/topic filter using `blockHash`. Both requests retain the original service bucket and cooldown. HTTP429, transport failures and other sources do not qualify. Each accepted page pins its strategy, native header/hash and raw request evidence; offline `verify` replays both numerical and block-hash requests without requiring the fallback to remain enabled. An empty response advances only its verified single block and does not certify full settings history. See [EIP-234](https://eips.ethereum.org/EIPS/eip-234).

`gmx_local_claim_delivery.match_receipt` is a separate interpretation helper for authenticated native receipts. It links known funding-claim events only to unambiguous exact ERC20 deliveries to the named account. It does not infer native ETH, beneficial ownership, position allocation or full cash reconciliation. `gmx_local_v1_terminal_evidence.py --data-root /Users/daniel/Datasets/gmx-arbitrum --output-dir /absolute/separate/output --maximum-pages 512` produces a read-only, bounded V1 transaction-link diagnostic. It retains explicit unresolved outer-call layouts and page-cap omissions rather than guessing request keys. Both preserve native evidence provenance.

Representative requests rotate per service between settings, block headers, targeted transactions and other representative work. Within each group, requests retain FIFO order. This prevents large transaction/header inventories from delaying another group for hours after a retry or restart. The existing two-representative-batches-to-one-bulk allowance, ordinary/accounting bulk alternation, service pacing and backoff remain in effect. Task definitions and durable query fingerprints do not change.

The packaged V1 deployment evidence keeps exact source-registry responses and constructor candidates separate from native corroboration. Two targeted creation transactions and receipts can corroborate creation input, deployed address, block/order and constructor router; this does not establish every historical runtime, mutable feed role or global order-queue membership. A source-registry runtime match alone is not an individual order-key link.

## What is stored

| Location | Contents and interpretation |
|---|---|
| `config.json` | Fixed study/follow-up dates, destination, safety allowance and public-source configuration. |
| `checkpoints/inventory.json` | Deterministic requested population and shared-input tasks. A task is not an observation. |
| `manifests/related-tasks.jsonl` | Additional stable order/fee/swap queries discovered from accepted activity. Related queries can overlap. |
| `checkpoints/chunks/*.json` | Committed page references, cursor, accepted row counts, before/latest indexer counts, termination and failure/retry state. |
| `manifests/requests.jsonl` | Started and finished public attempts, response sizes, duration, success/error and checksums. A started attempt can still be in flight. |
| `raw/{protocol}/{entity}/.../*.jsonl.gz` | Immutable gzip envelopes containing the original response text, exact request and body checksum. Failed responses are retained under `raw/errors/`. |
| `tables/acquisition/{table}/protocol=.../year=.../month=.../*.parquet` | Zstandard Parquet derived from accepted pages. Partitions describe query bounds; untimed entities use `time=unknown`. |
| `analysis/generation=.../protocol=.../entity=.../{records,provenance}/` | Compacted acquisition snapshot selected by `manifests/analysis-compaction.json`; use records for analysis and provenance to trace every observed occurrence. |
| `work/reference-handoff-2026-09-14/` | Frozen transferred evidence. Its raw and derived originals remain intact, with the original validation trail. |
| `tables/reference_evidence/*.parquet` | Typed copy of selected verified source records, with references and hashes pointing into the preserved handoff. |
| `derived/reference_evidence/*.parquet` | Reference lifecycles, post-block account intervals, holding intervals, seven request-time candidates, separate outcomes, feature demonstration and selected-window price coverage. |
| `tables/reference_v1/`, `derived/reference_v1/` | Separate preserved V1 native Vault events, legacy prices/funding, transfer/header evidence, 82 selected lifecycles and their accounting/observed outcomes. See `manifests/reference-v1-preparation.json`. |
| `derived/acquired_v2/generation=.../` | Tentative reconstruction over deduplicated acquired and reference V2 position records: state observations, lifecycle fragments, holding/account intervals, order-group candidate inventory and separate execution-part outcomes. Only the generation in `manifests/acquired-preparation.json` is current. |
| `derived/acquired_v1/generation=.../` | Native V1 event and state observations, key identities, tentative lifecycle/holding intervals, contract-action candidate inventory and separate outcomes. Only `manifests/acquired-v1-preparation.json` identifies the current generation. |
| `reports/coverage.parquet` | Requested-chunk rows, observed unique month/asset rows and separate reference eligibility counts. Distinguish rows using `coverage_kind`. |
| `reports/gaps.csv` | Exact pending/deferred/failed requested intervals, plus unresolved reconstruction components. |
| `reports/coverage-summary.json` | Unique source counts, cross-origin overlap, task status, seven independent eligibility dimensions and measured budget. |
| `reports/data-dictionary.json` | Actual column names and DuckDB types for every logical source table present in the snapshot. |
| `reports/query-setup.sql` | Reproducible views pinned to the report's committed Parquet files. Run this before the count/account examples below. |
| `reports/query-examples.json` | The exact queries actually executed and their result rows. |
| `reports/inspection-sample.csv` | At most twenty inspection rows; with the reference slice present these show candidate-to-preceding-oracle joins. |
| `reports/budget.md`, `reports/validation.md` | Measured bytes, requests and source counts, tests performed, coverage and practical limitations. |
| `reports/v2-activity-estimate.json`, `reports/v2-activity-estimate.md` | Scoped V2 BTC/ETH primary position/order-action storage and active-request scenarios, with sample sizes and explicit exclusions. |
| `tables/discovery/accounts-*.parquet`, `tables/discovery/account-markets-*.parquet` | Immutable account and dependency discovery snapshots; these do not establish complete account histories. |

Large native monetary values are **decimal integer strings**. Never cast arbitrary uint256 values to `BIGINT` or `DOUBLE`. The original source fields remain available; selected reference price/monetary decimal representations also remain strings. Floating-point values are used for explicitly derived statistics only. UTC event times are seconds in normalized time columns, while source timestamp units remain separately identified. For example, the verified OHLC route's original timestamps are milliseconds. Null, explicit zero, unavailable, uncollected and not applicable have different meanings.

A single chart response can span several actual months. Its checkpoint page can therefore list multiple `parquet_parts` with individual paths, hashes and row counts, in addition to the older single `parquet_ref` representation. The report reads both forms and counts the compressed raw response once. A chart task with status `available_response_collected` has retrieved its finite response; this does **not** establish the requested historical interval. Its `coverage.gaps` become exact cadence-gap intervals in the report. Rows beyond the frozen cutoff remain preserved and flagged for exclusion from completed observations.

DuckDB spill is explicitly limited in preparation and reporting. The `duckdb_prepare_max_temp_bytes` and `duckdb_report_max_temp_bytes` settings accept positive integer byte counts and default to 10 GiB and 8 GiB. Each session uses the smaller configured limit, free space above the reserve, and remaining dataset allowance, after preserving 256 MiB for output. Preparation reserves its spill budget from the writer allowance. Reporting closes its first session and rechecks the limit before replay. Saved query setup includes the measured cap; rerun reporting before reusing it after substantial disk changes. A concurrent report uses a space snapshot, so collection can change available capacity while it runs.

Reporting has separate memory and CPU settings so its whole-snapshot distinct queries can grow without changing collector limits. `duckdb_report_memory_bytes` defaults to 12 GiB and accepts positive integer bytes up to 64 GiB; `duckdb_report_threads` defaults to four and accepts integers from one through sixteen. The report no longer inherits `duckdb_memory_limit`. These caps apply to both sequential query sessions and are recorded in `report_query_resources` and the saved query setup. DuckDB's memory limit bounds its managed query memory, not the entire Python process. A failed query leaves the previously published dated report available.

The same bounded-response status can describe block-header retrieval or monthly indexer count observations. These are separate entities, not trades. A monthly count tells how many indexed records a specific filter reports; downloading that count does not download those records. Requested interval and filter fields remain explicit in `coverage_kind=indexer_count_observation` rows.

## Identity and joins

`source_id` identifies a source entity record; `source_ref`/`row_index` identify a newly acquired raw response and its row. The V2 adapter additionally supplies `source_identity`, `source_entity`, `source_entity_id`, `source_task_id`, canonical addresses and stable order/position keys. Reference rows supply `origin`, `provenance_path`, `provenance_sha256` and a row index, alongside source identities or stable links to the position/order records used in reconstruction.

For V2 positions, `squid:42161:v2:positionChanges:<id>` in the reference tables and the acquisition driver's `source_id` refer to the same record. The adapter's `42161:v2:positionChanges:<id>` is equivalent after removing only the dialect prefix. The reporter normalizes these conventions and deduplicates within each origin, then across origins. Origin is provenance, not another trade. The report's combined counts remove repeated identities but do not reconcile disputed values from different indexer snapshots.

Chart identity includes the source family, source symbol, native period in seconds and interval start. Preserved primary HTTP charts can overlap newly acquired primary charts. The separate Oracle chart API family remains separate, even when its numbers agree. These symbol-based charts are market context and do not independently verify a wrapped token's peg or collateral valuation.

V1 chain log identities retain their transaction hash and native log index. Indexer entity IDs are not fabricated native log indexes. Same-position order ties need receipt/native order evidence before accounting replay. A reusable position key can cover multiple separately identified lifecycles.

Compaction deduplicates within each source family. The same physical native event can be returned by account, market and block filters: deduplicate across those families using the chain, emitting contract, transaction hash and log index (`native_source_id` is provided by the accounting adapter) before allocating money. Summing source-table row counts is not a cash ledger.

`tradeActions`, `positionChanges`, `orders`, fee entities and swap entities are separate record types. Count each separately. Do not add their counts as a trade population, sum monthly account counts as unique people, or join fees to orders solely by transaction hash. A transaction can have multiple orders, execution parts, transfers and fees. First deduplicate each entity, establish the correct join cardinality, and only then perform exact accounting. A funding claim is not another earned funding credit, and finally collected zero fees can coexist with an insolvent unpaid liability.

## Tested DuckDB queries

The reporter executes every saved example and repeats them in a second DuckDB session using only `reports/query-setup.sql`. That setup defines `records`, `unique_by_origin` and `unique_all_origins` over the exact committed files in its snapshot; it uses the report's bounded memory/thread settings and destination-local spill. Rerun the reporter to include newly committed parts.

With a DuckDB connection, execute the full contents of `reports/query-setup.sql` first. Then these examples work without a second database copy:

```sql
-- Returned time ranges: these do not imply coverage of every intervening time.
SELECT origin,protocol,entity,
       min(observed_timestamp) first_timestamp,
       max(observed_timestamp) last_timestamp,
       count(*) source_records
FROM unique_by_origin
GROUP BY origin,protocol,entity
ORDER BY origin,protocol,entity;

-- Address inventory; acquired market activity is not complete account history.
SELECT origin,protocol,account,count(*) position_change_records,
       min(observed_timestamp) first_timestamp,
       max(observed_timestamp) last_timestamp
FROM unique_by_origin
WHERE entity='positionChanges' AND account IS NOT NULL
GROUP BY origin,protocol,account
ORDER BY position_change_records DESC,account
LIMIT 20;

-- Explain records present in both acquisition and preserved evidence.
SELECT entity,source_identity,count(DISTINCT origin) origins
FROM unique_by_origin
GROUP BY entity,source_identity
HAVING count(DISTINCT origin)>1
ORDER BY entity,source_identity
LIMIT 20;
```

The standalone candidate-price example uses the actual index token, excludes observations in the same second when request/native order is not established, and retains the observation's age. The saved result is exported to `reports/inspection-sample.csv`. It is an inspection join, **not a declaration that the price is fresh enough or that off-chain publication preceded the order**. Apply the explicit freshness condition for a particular derived view.

```sql
SELECT c.decision_id,c.decision_asset,c.information_cutoff_timestamp,
       o.block_timestamp oracle_block_timestamp,
       c.information_cutoff_timestamp-o.block_timestamp age_seconds,
       o.min_price_usd,o.max_price_usd,o.source_id oracle_source_id
FROM read_parquet('/Users/daniel/Datasets/gmx-arbitrum/derived/reference_evidence/gate_candidates.parquet') c
LEFT JOIN LATERAL (
    SELECT *
    FROM read_parquet('/Users/daniel/Datasets/gmx-arbitrum/tables/reference_evidence/oracle_observations.parquet') p
    WHERE lower(p.token)=lower(c.index_token)
      AND p.block_timestamp<c.information_cutoff_timestamp
    ORDER BY p.block_timestamp DESC,p.onchain_observation_block DESC,
             p.transaction_index DESC,p.log_index DESC
    LIMIT 1
) o ON true
ORDER BY c.information_cutoff_timestamp;
```

The reference feature demonstration separately uses six **completed** candle closes at the genuinely returned cadence. It records the latest observation age and requires no missing cadence steps and no more than one native candle period of staleness. It calculates first-to-last return, distance from the six-close mean and unannualised sample standard deviation of consecutive log returns. Its lookback/freshness settings demonstrate mechanics; they do not choose an experiment horizon or monitoring schedule. Chart prices, oracle bounds and execution prices remain separate.

## What the evidence supports

The verified reference slice has 8,069 exact position-size transitions from four selected V2 accounts, 3,427 inferred lifecycles, 3,422 observed closes and five open lifecycles censored at their individual case cutoffs. It preserves 6,071 chart rows, including all six conventional-screen flags whose opens match their preceding closes, and 2,888 chain oracle observations. Its seven audited exposure increases include two BTC/ETH decisions. The reference order table also retains the excluded non-crypto control; it does not silently become part of the cryptocurrency decision cohort.

The V1 reference preparation separately preserves 6,450 unique native Vault logs and 82 selected complete lifecycles: 81 ordinary closes and one anchored liquidation. Native transaction/log ordering is retained. Exact matching header timestamps are present for 1,565 logs and unavailable for 4,885; no interior block time is interpolated. The 81 ordinary USD accounting identities and actual token transfer observations have their documented settlement limits. Another ten liquidation observations lack recovered openings. None of this establishes complete V1 account capital or continuous historical margin paths.

`prepare_acquired(store, tasks)` in `scripts/gmx_local_acquired_prepare.py` is an offline callable for the driver's locked, guarded destination. It reads committed source parts and prepared reference tables, then writes an immutable generation and commits its manifest last. It does not acquire missing history. New GraphQL native order stays unverified. It splits tentative fragments at unknown same-position block ties, uncollected intervals and inconsistent size transitions. A first sampled-day increase may imply a local zero pre-size algebraically, but remains carry-in unresolved unless an audited opening, covered prior zero, or complete all-market indexed inception history supplies the anchor.

The acquired account interval tables distinguish partial sums of last observed sizes from verified indexed V2 size at a supported starting snapshot. An interval's state remains unsupported when uncollected history intervenes. Account equity, cross-version exposure, complete historical charges/rules and prices remain independently unresolved. Potential candidate rows are grouped by observed order key; complete amendments/TWAP grouping remains unverified. Retrospective amendment counts and multiple execution-part flags live in the outcomes table. That table has one row per observed execution part, so it can have several rows per candidate. Missing request time stays null; execution prices and terminal outcomes never become pre-request inputs.

Seven eligibility dimensions stay separate: completed indexed extraction, reconstructed position state, reconstructed defined-account exposure, supported market-price path, historical rules/costs, reconciled account capital/cash flows, and adequate outcome follow-up. Reference size replay supports narrow V2 exposure analysis. It does not certify full cross-version exposure, complete equity, continuous risk paths or complete rule/cost histories. The acquired inventory gets only its actual query-extraction status until the additional reconstruction checks pass.

Observed terminal outcomes live in a separate table from candidate inputs. They describe the lifecycle under subsequent observed trader actions, not fixed-horizon safety or hypothetical intervention outcomes. Open and insufficiently followed-up positions stay censored. Candles and irregular oracle emissions do not establish the path between observations, and an empty response is not a zero price or zero charge. Current market snapshots never establish historical effective rules.

Budget reports use actual transferred, compressed-raw, Parquet, working and filesystem bytes. Full size/time forecasts remain unknown while unattempted intervals lack counts. Descriptive low/base/high remaining-byte estimates require at least ten nonempty pages across three sampled dates and apply only to remaining rows with known counts. They are not confidence intervals and do not substitute a few convenient wallets for the requested population.

The separate `estimate` command uses the available monthly filtered indexer counts and measured successful pages to build explicitly scoped V2 BTC/ETH primary-activity scenarios. Its reports disclose the sample and uncertainty. Account expansion, related fees/swaps, V1, shared prices/rules/receipts, and derived research tables are excluded from those scenarios. Active request seconds do not predict wall-clock completion; full-dataset storage and completion remain unknown.

The workload report separately shows an illustrative request backlog: pending, active and deferred queries divided by each service's observed successful responses per hour, assuming one fresh response per query. Services operate in parallel, so these durations are not added. Superseded parent queries and terminal source gaps are reported separately. Cache reuse and batching may reduce work; pagination, retries and new dependencies may increase it. These conditional durations are neither bounds nor a whole-job ETA, and do not include unresolved historical availability or reconstruction.

Indexed Config collection uses `gmx_local_indexed_rules` and its dedicated runner. It requires explicitly journaled tasks or opt-in configuration with exact block ranges; defaults add no requests. Public Blockscout GET responses retain their original bytes, request fingerprints and bounds, and produce the separate `indexed_risk_parameter_observations` Parquet table. A response with exactly 1,000 records retains a raw witness, then splits into durably scheduled disjoint child ranges. Parent records are not duplicated into analysis tables. Saturation within one block stays an explicit source gap. Byte-overflow errors defer without advancing coverage. Application-level rate limits stop the first attempt and persist the shared source cooldown.

An uncapped indexed response means that the requested endpoint response was collected. It does not prove complete native history, silent configuration changes, historical deployment applicability or an effective fee/rule interval. Missing block hashes, removed flags and verified header timestamps remain null. Compare indexed observations to native logs through a separate explicit proof; never silently combine them with native risk-parameter evidence or apply current rules to older positions. All indexed requests use the owning Store and its existing service/concurrency budgets.

The offline V1 callable `prepare_v1_acquired(store, tasks)` in `scripts/gmx_local_v1_acquired_prepare.py` verifies committed raw/Parquet hashes and retained reference evidence before reconstruction. It joins headers by both block number and hash; other timestamps remain null. Native log order supplies within-key ordering. Emitted `entryFundingRate` remains an exact accumulator string, separate from historical funding-rule coverage. `ClosePosition` and `LiquidatePosition` emit stored predelete size; a separate postdelete zero requires the hash-verified retained Vault source semantics. This does not establish historical bytecode at every event. A `ClosePosition` can also arise through the liquidation entry point, so it is not automatically classified as voluntary or nonliquidated. First sampled openings remain carry-in unresolved. Its seven eligibility dimensions are reported separately by table, including null when a dimension is unassessed. No full account exposure/equity or router-request eligibility follows from these native position fragments.
