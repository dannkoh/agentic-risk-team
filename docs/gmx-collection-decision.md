# GMX collection decision

13 September 2026. This note records the source-selection review for the proposed gate, monitor and reflection experiments. The subsequent authorised [recovery and experiment-readiness report](gmx-experiment-readiness.md) documents recovered account histories, market observations and remaining limitations. It supersedes the unresolved recovery status below where new evidence is available. The global daily downloader remains stopped; the recovery uses targeted public reads.

## Recommendation

Use **GMX on Arbitrum** as the principal source of real account-linked perpetual history. Preserve V1 and V2 as separate accounting regimes. The requested five-year calendar window is **13 September 2021 to 13 September 2026, end exclusive**; V1 supplies the early period and V2 the later period, with an overlap. Start reconstruction with V2, whose indexed actions and accounting have already passed the selected lifecycle checks, and extend the same data-quality assessment to V1. This does not turn three years of V2 into five years of one unchanged market system.

Use public indexed history for acquisition and public chain records for corroboration. **No Alchemy subscription is presently justified.** A paid historical node becomes relevant only if a specified missing state read or extraction bottleneck survives the free routes. The earlier compute-unit illustrations assumed optional work; they were not the minimum acquisition bill.

The [completed audit](gmx-data-audit.md) demonstrates combined daily activity throughout the five-year window and an actual indexed ETH execution on each of V2's 1,137 complete days since its public beta. It also validates selected real closes and liquidations against chain receipts. It does not establish a complete account panel or a continuous historical risk-state series.

## Account population

The fresh V2 Arbitrum count supports **180,534 potential position-related account records across all markets**. Of these, 179,956 have both positive volume and recorded closures; the other 578 have positive volume and an explicitly linked non-snapshot position. A further count finds 17,271 records with at least ten recorded closures and 2,945 with at least one hundred. This is substantial evidence of repeated participation, rather than reliance on a handful of demonstration accounts.

These are address-keyed indexer records under the ID convention checked in forty distinct sample records and a point lookup. They are not a count of independent people, eligible BTC/ETH accounts or accounts active for five years. The headline `tradedUsers` counter of 304,312 has unresolved semantics and must not be substituted for this count. Actual eligibility and statistical power depend on the reconstructed cohort, outcome frequencies and evaluation split. [Exact account queries and interpretation](../.local/gmx-access-clarification/accounts/report.md), [count summary](../.local/gmx-access-clarification/accounts/summary.json).

## What one training example needs

An account need not trade for five years, and a useful example need not contain a long chain of trades. A gate example concerns one proposed increase in exposure at a particular time. Several such increases from the same account can yield several examples. A sell can open a short or reduce a long; direction alone does not define the decision. Order creation, updates, execution and any linked parts must be grouped before counting examples.

There are three separate time requirements.

| Time requirement | Meaning for this project |
|---|---|
| Calendar span | The different market conditions represented across the dataset. Different accounts may contribute in different years. |
| Input history | Enough earlier observations to establish existing exposure and compute the chosen trailing features. A reliable starting state plus subsequent changes can replace replaying an account's entire lifetime. |
| Follow-up | Enough later observations to measure the chosen outcome. Missing follow-up is not a safe outcome, and a position need not close within every forecast horizon. |

For example, an account opens a long, increases it twice and later closes it. Those three exposure increases can supply three gate examples if their preceding state and outcome windows are observable. They are related observations from the same account and episode, not three independent traders. Monitor examples can also occur while the trader does nothing: the open position's risk still changes with prices and accrued charges. Sampling every second would not create a corresponding number of independent observations.

The input lookback, forecast horizons and monitor cadence remain model-design choices. This review does not silently set them to an hour, a day or the average holding period. Collection must retain timestamps, state transitions and the available market observations so that support for each proposed horizon can be measured. Evaluation needs chronological splits, removal of overlapping training outcome windows and a separate assessment on held-out accounts.

## Required collection package

The first reconstruction cohort should use BTC and ETH exposure-increase decisions across the available years. This keeps the comparison interpretable while retaining both directions, leverage levels, holding periods and adverse outcomes. Preserve other GMX positions held by the same selected accounts when calculating account risk; filtering those positions away would understate exposure. Retain an explicit market classification so non-cryptocurrency trades cannot enter a cryptocurrency-only outcome cohort by accident. The cohort should include ordinary activity as well as liquidations; it must not be selected solely from profitable survivors or liquidated accounts.

| Data to retain | Purpose and boundary |
|---|---|
| Orders and their changes, executions, position changes, block/transaction/event identifiers | Establish decision grouping, ordering, exposure, collateral and realised outcomes. Include reductions, cancellations and failed/abandoned instructions where observed. |
| All relevant concurrent GMX exposure for the selected account | Establish account concentration and liabilities. A complete selected position is not proof of a complete portfolio. |
| Fees, funding, borrowing, claims, collateral transfers and custody credits | Separate liabilities, earned-but-unclaimed amounts and actual payments. Null historical fields stay unknown rather than becoming zero. |
| Timestamped historical prices and rates, with source and resolution | Supply backward-looking features and observations between trades. Trade execution prices alone do not describe the intervening risk path. |
| Applicable contracts, market/token definitions and changing risk parameters | Interpret different versions and calculate historical constraints where supported. Today's settings cannot be assigned to old trades. |
| Starting-state evidence, end-of-window status and provenance | Distinguish known-flat openings, reconstructed carry-in positions and unresolved history; identify incomplete follow-up and retain reproducible source references. |

“Account” here means the defined GMX trading portfolio. It does not require reconstructing a person's assets on unrelated platforms. Any claim about returns on total capital would additionally require a defensible capital boundary and cash-flow treatment. Protocol exposure and allocated collateral can support narrower measurements without inventing total wealth.

## Which conclusions the data can support

| Proposed result | Required evidence |
|---|---|
| A recorded close, liquidation or realised position PnL | Complete relevant position events and settlement accounting. A recorded liquidation remains observable even when the exact preceding liquidation buffer cannot be replayed. |
| Downside or drawdown between trades | A sufficiently resolved and correctly interpreted price path, accrued charges, and all exposure changes in the outcome window. |
| Exact historical margin buffer or liquidation threshold | Historical prices and applicable rules, parameters, position state and relevant fee accumulators. Market candles alone do not establish the contract's liquidation valuation. |
| Account risk | The relevant concurrent positions and liabilities, including positions with no trades in the selected window. |
| Returns or Sharpe on account capital | A defined equity series with transfers, claims and custody movements treated consistently. |
| Improvement from the gate or monitor | An explicit intervention replay. Observed trader actions do not reveal what the trader would have done after a rejected opening or an early forced close. |

Historical state checks are a way to establish or corroborate a starting point and resolve specific ambiguities. They are not automatically two paid calls for every trade. Where observed state-emitting events and a complete earlier history suffice, replay can establish the state; where they do not, mark the interval unresolved or obtain the particular missing anchor. Never assume an empty account merely because the downloaded window begins there.

## Collection status

This review recommends the source and minimum data requirements above. The endpoint findings below distinguish acquisition work from evidence still needed to support particular labels.

## Endpoint selection and fallbacks

| Surface | Role in acquisition | Historical limitation |
|---|---|---|
| V2 public GraphQL indexer | Primary account action, position-change, fee and related indexed history; explicit filters and pagination | Indexed fields and completeness require validation. Different entities can have different historical coverage. |
| V1 indexed statistics and Vault chain logs | Earlier activity inventory and V1 account reconstruction | Separate schemas, contracts and fee/funding mechanics; the V2 routes do not supply V1 accounting. |
| GMX HTTP `GET /trades` and `POST /trades/search` | Convenient account history reads and additional comparisons | Search is a filtered trade-history view, not a complete cash or position ledger. |
| GMX HTTP `GET /prices/ohlcv` | Candle history for market context at the returned resolution | Candles are not the exact contract valuation path; requesting an old start does not necessarily return the oldest matching rows first. |
| GMX HTTP `GET /rates` and historical GraphQL rate entities | Funding/borrowing observations, with the entity's actual time coverage recorded | The HTTP route exposes period-based history rather than arbitrary start/end dates. Historical snapshots are indexed calculations, not independent proof of every accrued charge. |
| Current `/positions`, `/markets/config`, `/markets/info` and `/markets/values` | Current inventory and interpretation of the API | These do not retrieve the state that existed at a chosen historical date. |
| Public Arbitrum RPC | Receipts, ordered logs, headers and selective state corroboration | Historical storage availability varies; a returned chain receipt is not an arbitrary-time account snapshot. |

The main V2 indexer is `https://gmx.squids.live/gmx-synthetics-arbitrum:prod/api/graphql`. GMX explicitly recommends GraphQL for full indexed history and custom analytics in its [integration guide](https://docs.gmx.io/docs/api/integration-guide/). Its [schema notes](https://docs.gmx.io/docs/api/graphql/) also document historical nulls, funding semantics and schema changes. The live schema must be checked when extracting fields.

The two GMX HTTP bases are `https://arbitrum.gmxapi.io/v1` and `https://arbitrum.gmxapi.ai/v1`. They are peer deployments of that HTTP API. The Oracle API has a separate primary, `https://arbitrum-api.gmxinfra.io`, and documented fallbacks at `https://arbitrum-api-fallback.gmxinfra.io` and `https://arbitrum-api-fallback.gmxinfra2.io`. Those hosts apply to their respective APIs; they are not documented replacements for the GraphQL endpoint. In SDK version 1.8.0 the packaged fallback list is empty, so applications must supply the peer host. [Official fallback and peer documentation](https://docs.gmx.io/docs/api/rest-api/fallback-urls/).

A downloader can run over several days with resumable pages, conservative pacing and backoff. An absent published numeric quota is not evidence of either severe throttling or unlimited access. The reviewed docs publish no public SLA; observed timeouts and server errors justify retries but do not establish a requests-per-second limit. Fallbacks improve availability and do not establish missing historical retention. [Troubleshooting](https://docs.gmx.io/docs/api/troubleshooting/).

The additional live HTTP comparison retrieved all four known August 2023 ETH actions and all six January 2025 PEPE actions through `GET /trades` on both peers. The peers returned equal records. Search returned only two and three rows respectively by default; enabling debug restored more rows but still omitted the PEPE liquidation creation event, even when explicitly requested. The broader GraphQL reference also contains position identifiers and post-action size fields absent from the HTTP schema. This is the concrete reason to use GraphQL for reconstruction and HTTP GET for narrower secondary reads. Matching peers demonstrate service consistency, not independent evidence of the original trades. [Comparison report](../.local/gmx-access-clarification/rest-history/report.md).

The GET pagination check required a third, empty page after two full two-row pages. Both full pages still reported more data. A timestamp-boundary check returned two liquidation events in the same second. Acquisition must follow the returned cursor to termination, deduplicate by event ID and retain native transaction/log order for ties; a list sorted only by timestamp is insufficient for accounting.

All probes in this review used public reads without login, paid credits or trading gas. Saving and analysing the acquired data on the Mac Studio or HPC does not require AWS storage. The earlier measured V2 selected-field estimate is roughly 4.89 GB for V2's portion of the five-year window, before the other required tables and raw evidence. It fits comfortably within 1 TB, but is not a full-dataset size quotation. No additional paid-provider estimate is warranted until an actual missing workload is identified.

## Historical market data actually returned

The bounded [price and rate check](../.local/gmx-access-clarification/market-history/report.md) provides the following concrete coverage evidence. These are returned intervals, not promises about every market or resolution.

| Input | Observed result | Consequence |
|---|---|---|
| ETH daily chart candles | Every date from 8 August 2023 through 13 September 2026; 1,133 rows | Useful daily context. The final candle was unfinished when fetched. |
| BTC daily chart candles | 1,785 consecutive dates from 25 October 2021 through 13 September 2026, despite requesting a September 2021 start | This route did not reach the beginning of the proposed five-year window. One candle on 1 April 2024 fails a conventional OHLC screen; GMX's documented previous-close opening convention means this does not establish corruption. See the later chart-interpretation correction. |
| BTC hourly chart candles | 33 consecutive hours from 12 September 2026 00:00 through 13 September 08:00 | Recent hourly data work; this narrow check does not establish years of intraday coverage. |
| ETH funding on 8 August 2023 | All 24 hourly indexed snapshots, with explicit zero values on both sides | Old funding rows are accessible. Hourly sampled rates do not replace observed accrued fee events. |
| ETH borrowing on 8 August 2023 | Empty; earliest returned ETH borrowing snapshot is 25 September 2023 11:00 UTC | Earlier accrual requires the event/accounting route or further historical reconstruction; absence is not a zero charge. |
| BTC funding and borrowing on 12 September 2026 | All 24 hourly snapshots; four rate fields agree exactly with HTTP over 16 overlapping hours | A useful historical rate path, with numerical scaling still to be verified before calculating percentages or accrued charges. |
| Indexed prices on the two sampled days | One late-day snapshot per day, no returned non-snapshot rows | This entity does not supply the complete intraday oracle path required for exact monitoring replay. |

The chart route named `ohlcv` actually returns OHLC prices without a volume field in the inspected schema and responses. It uses milliseconds; the separate Oracle candles route uses seconds. Its `since` is a lower bound with newest-first selection: requesting three rows since 2023 returned the latest three rows, while a sufficiently large daily limit reached 2023. No end-time cursor is documented for this route. The Oracle candles route documents a maximum of 10,000 rows and no absolute historical time selector. Full intraday backfill must not assume that these behave like the trade-history cursor.

For time-specific rates, use GraphQL `fundingRateSnapshots` and `borrowingRateSnapshots` with explicit timestamp bounds. Their address fields differ, and exact address comparisons are case-sensitive in the tested service: preserving the returned checksum spelling resolved initially empty queries. Keep the raw integer strings, rate units and snapshot times. Current market configuration routes do not fill the missing historical parameter series.

An entire day's candle is unavailable at the middle of that day. Its eventual high, low and close cannot enter a decision made earlier. Likewise, the sampled ETH indexed price occurs after the selected afternoon order. Use preceding completed observations for features and retain the original event and snapshot timestamps. Historical first-public availability is not established by these timestamps alone; retrospective timing assumptions must remain explicit. Chart candles also lack evidence that they equal the contract's exact liquidation valuation. The prior audit's independently observed pre-order oracle event remains useful evidence for one decision, not a continuous price path.

## What happens next

The recommended next work is **account reconstruction and an eligibility inventory**, beginning with the V2 BTC/ETH cohort and then adding V1 for the early years. Its output should contain the actual account and decision counts, required surrounding history, reconciled exposure/collateral, and market-data coverage for each interval. Save the raw evidence and compact local analysis tables; continue from cached pages rather than repeatedly downloading them.

Keep three distinct completion statuses in that inventory: a position event outcome can be verified, an account state can be complete, and an intraday risk path can be complete. One status must not imply the others. Recorded liquidations and closes can supply observed outcomes when their surrounding histories pass the relevant checks. Exact historical margin-buffer calculations and monitor replay remain pending until their oracle, charge and rule inputs are supported. Missing early data must not silently shorten the promised five-year analysis or become fabricated values.

The source-selection review is complete. The five-year training dataset and intervention experiment are not yet complete. The concrete route is public GMX account history plus the corresponding historical market and accounting evidence, with selective chain reconstruction for the identified gaps. There is no present reason to buy Alchemy or start a full archive node.

## Verification and saved evidence

The new account-count, HTTP-history and market-history checks used **42 instrumented public HTTP attempts and 1,854,734 saved response bytes**. Documentation browsing is additional and is recorded in the individual reports. The account continuation includes two timeouts; smaller queries succeeded. The earlier account-count probes, current-market inventory, completed 245-request audit and interrupted bulk attempt retain their own ledgers and are excluded from this new total.

The REST comparison reproduces offline, verifies 41 saved file hashes and passes 868 repeated common-field comparisons with no mismatches. The market check verifies saved hashes and bytes, daily/hourly cadence, conventional candle bounds and overlapping rate values. Its flagged BTC candle is retained unchanged. The [14 September chart-interpretation correction](gmx-experiment-readiness.md#historical-price-recovery) supersedes the earlier classification of an out-of-range candle open as necessarily invalid. The account report preserves exact joint filters, count decomposition, ID-convention checks and unsuccessful queries. [Account evidence](../.local/gmx-access-clarification/accounts/report.md), [HTTP history evidence](../.local/gmx-access-clarification/rest-history/report.md), [market-history evidence](../.local/gmx-access-clarification/market-history/report.md).

No bulk collection was resumed, and no paid service was used. The source review does not change the model, forecast horizons, risk policy or manuscript.
