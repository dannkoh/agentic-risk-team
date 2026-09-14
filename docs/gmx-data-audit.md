# GMX account-data audit and acquisition budget

Checked 13 September 2026. This extends the [earlier date-span review](long-history-coverage.md) with complete observed position episodes, a daily coverage screen, real liquidation and fee checks, and current infrastructure prices. The evidence is from actual public records. No fabricated accounts, trades, subscriptions or paid API calls were used.

The subsequent [collection decision](gmx-collection-decision.md) records the account-population, HTTP history and historical price/rate review. Its additional probes are separate from the completed audit totals below. It also clarifies that the illustrative paid compute workloads are optional assumptions, not an established requirement.

The later [recovery experiment and limitations](gmx-experiment-readiness.md) extends the four crypto accounts to complete indexed position histories and adds historical price, funding and rule evidence. Its acquisition and verification totals are separate from this original audit.

## Product and scope

GMX is a decentralised exchange protocol governed through GMX DAO, with contributor development. It offers real long and short perpetual positions against oracle-priced liquidity pools. The present interface advertises leverage up to 100x, subject to market-specific constraints. Positions have no scheduled expiry, but traders, liquidations, ADL and protocol closure can end them. The data is suitable for studying these venue-specific leveraged positions; collateral allocated to one position is not automatically the trader's whole GMX portfolio. [GMX overview](https://docs.gmx.io/), [position mechanics](https://docs.gmx.io/docs/trading/order-types/), [governance](https://docs.gmx.io/docs/governance/voting-power/).

V1 and V2 must retain separate contract, collateral and accounting rules. V2's public beta began on 3 August 2023. V1 was phased out in July 2025 after the 9 July incident; V2 was unaffected by that incident. A rolling five-year study therefore combines overlapping versions and labels the incident and phase-out. Matching wallet addresses does not imply transferred capital or migrated positions. [V2 announcement](https://gmxio.substack.com/p/gmx-v2-beta-is-now-live), [V1 phase-out](https://docs.gmx.io/docs/archived/trading-v1/), [incident discussion](https://gov.gmx.io/t/discussion-resolve-the-distribution-plan-for-the-recovered-funds-from-arbitrum-glp/4678).

## Calendar coverage and record inventory

The fixed window is **13 September 2021 00:00 UTC to 13 September 2026 00:00 UTC, end exclusive**. This is 1,826 complete days. Paginated V1 daily user statistics and V2 daily volume statistics contain positive margin activity on **all 1,826 days when combined**. This is an activity-gap screen, not an assertion that every transaction or account is complete. Missing rows remain different from observed zero values in the [daily CSV](../.local/gmx-audit/coverage/daily-coverage.csv).

| UTC period within the window | V1 reported margin actions | V2 position-change rows reported by indexer | Days with activity evidence in either version |
|---|---:|---:|---:|
| 13 September–31 December 2021 | 43,363 | 0 | 110 / 110 |
| 2022 | 952,312 | 0 | 365 / 365 |
| 2023 | 983,259 | 428,182 | 365 / 365 |
| 2024 | 109,636 | 1,592,231 | 366 / 366 |
| 2025 | 34,172 | 2,299,198 | 365 / 365 |
| 1 January–12 September 2026 | 6 | 1,160,498 | 255 / 255 |
| Total | 2,122,748 | 5,480,109 | 1,826 / 1,826 |

These are different counting units, not unique trades, positions or people, and cover all indexed markets rather than a BTC/ETH-only cohort. V2 reports **1,839,534 position changes in the trailing complete year**, with nine V1 margin actions in that same window. Counts are server-reported; only selected records and aggregate pages have been downloaded. The daily aggregates begin before the V2 public beta, which is not evidence of an earlier public launch. V1 reports 244 actions on 43 dates from 9 July 2025 onward; old-position closures and exceptional activity must be separated from ordinary trading through raw events.

To exclude non-crypto activity as an explanation for V2 coverage, a separate screen retrieved an actual indexed ETH executed-position action on **all 1,137 complete UTC days from the 3 August 2023 public beta through 12 September 2026**. It uses the original ETH/USD pool, positive execution prices, exact daily boundaries and transaction hashes. These daily examples have not each received independent receipt validation; selected lifecycle transactions received that deeper check. Two aggregate-volume probes and an initial 30-day execution batch timed out. Smaller 15-day batches completed the remaining screen, with all failures preserved. [ETH coverage result](../.local/gmx-audit/coverage/crypto-coverage.json), [actual daily examples](../.local/gmx-audit/coverage/v2-eth-daily-executions.json).

Daily queries use bounded timestamp cursors, unique-ID/timestamp checks and terminal pages. All responses have exact request records and SHA-256 hashes. The indexers were current at retrieval, but these endpoints do not expose a common frozen snapshot for all queries; later reindexing can revise historical aggregates. [Coverage summary](../.local/gmx-audit/coverage/summary.json).

## What the live accounting checks establish

The detailed [V1 audit](../.local/gmx-audit/v1/report.md) and [V2 audit](../.local/gmx-audit/v2/report.md) retain event references, receipt comparisons, exact integer arithmetic, skipped checks and access failures.

V1's continuous 10 September 2022 window spans 21:58:26–23:54:05 UTC and contains 6,448 Vault logs. It yields **81 observed opening-to-close episodes across 63 wallets**, with 1.10x–30.52x stored-collateral leverage. A bounded earlier scan recovers one complete opening-to-liquidation episode; all eleven explicit liquidations in the main window have receipts. Across 187 successful receipts, 4,861 heterogeneous offline assertions pass without mismatches. The assertions cover size/collateral transitions, integer-rounded PnL, fee allocation, funding checkpoints, receipt/header identity and token conversion consistency. They are related checks, not independent observations.

All 81 normal episodes satisfy an internal USD ledger identity. That calculation uses payouts derived from the same collateral/PnL/fee equations, while actual token transfers corroborate compatible conversion intervals. It does not independently observe historical dollar settlement, complete wallet cashflows or gas. The inferred 10-basis-point V1 fee parameter and liquidation fee bounds were not read from historical storage. The complete liquidation's opening state and marked loss explain a fee-buffer breach, with an actual 5 USDC liquidator payment. The other ten liquidations have no recovered opening in the bounded lookback. Historical runtime calls failed. These limits remain explicit in the V1 report.

V2's final cohort contains **four complete cryptocurrency position lifecycles**, plus an explicitly excluded WTIOIL control. Together they have 39 order-state rows, 13 executions and 35 successful transaction receipts. The cryptocurrency episodes cover an ETH close in August 2023, an AVAX liquidation after a nine-day holding period in March–April 2024, a PEPE liquidation in January 2025 and a BTC close in September 2026. Their opening leverage is approximately 2x, 6x, 50x and 80x respectively, using collateral valued at execution. This is observed leverage, not a continuous maximum-risk measure.

All **788 applicable V2 checks pass** after correcting field mappings identified during review. A complete unfiltered interval containing 111 EventEmitter logs corroborates the short 2023 episode's action ordering. The older executed-order event omits account identity, so it must be joined to the observed creation by order key. Nested referral discounts resolve the recent BTC fee totals. Nullable indexed output fields are retained as unavailable and do not replace actual token transfers. The initial mapping diagnostics remain preserved in the V2 evidence.

Funding and borrowing checkpoint arithmetic matches non-insolvent executions. Four solvent terminal settlements reconcile at raw token precision, including the solvent PEPE liquidation and the WTIOIL control. The AVAX liquidation separately emits an insolvency event; zero finally collected fee fields do not mean no accrued liability. Positive funding earned remains claimable until a separate claim. One observed claim pays balances from five markets and must not be attributed wholly to the selected position. The BTC close credits 434.344273 USDC through a custody transfer and an account-credit event, rather than paying the owner address directly. Wrapped-token burns establish unwrapping, but absent native traces leave ultimate native-currency receipt unverified.

The account inventory check finds zero other open indexed positions before the 2023 episode, six before the 2024 episode and three before the WTIOIL control. The two busier cryptocurrency wallets reach the 301-row prehistory bound, so their full initial exposure is unresolved. Initial claimable balances are not fully anchored. Only four of 36 historical storage calls succeeded, all for the WTIOIL control; no cryptocurrency episode has a complete independent storage anchor. Emitted state supports the tested position reconstruction, but does not replace a complete arbitrary-time account state or historical risk-rule series.

An independently emitted WETH oracle update precedes the selected 2023 order by **21 seconds**, with its own successful receipt and block header. This demonstrates one backward-looking alignment; upstream publication delay and a continuous price path throughout all holding periods remain unverified. Execution prices and final realised PnL must not be used as information available before the order.

| Capability | Audit decision |
|---|---|
| Actual leveraged perpetual accounts | Demonstrated in the selected crypto episodes. |
| Five-year operating/activity span | Demonstrated by daily combined activity; V2 additionally has daily ETH execution examples. |
| Position recurrence, closure and liquidation | Demonstrated in the selected complete lifecycles, with version-specific semantics. |
| Fees, collateral and funding | Substantially demonstrated at event/settlement level; claimables, custody and insolvency remain separate components. |
| Full initial GMX account state | Partially supported; busy-wallet history and initial claimables remain unresolved. |
| Historical prices and risk parameters | Partially supported at selected events; full paths and historical mutable settings remain unresolved. |
| Complete five-year cryptocurrency training dataset | Not yet acquired or certified. All-market indexer counts are not such a dataset. |

The result supports using GMX for a version-aware cryptocurrency-history collection. It does not support applying one unchanged margin system across five years or defining reliable account-risk labels before the remaining state and market inputs are reconstructed.

## Data cost and trading fees

**The public GMX indexer and official Arbitrum reads used here have no data fee, GMX trading fee or transaction gas charge.** Offline analysis of the saved files needs no continuing provider subscription or AWS storage. Free public access has no verified unlimited capacity or retention promise. Arbitrum explicitly offers no uptime, latency or rate-limit guarantee on its public endpoint. [GMX public endpoints](https://docs.gmx.io/docs/api/graphql/), [Arbitrum endpoint policy](https://docs.arbitrum.io/arbitrum-essentials/reference/node-providers).

| Optional acquisition route | Published USD price, before tax | Relevant constraint |
|---|---|---|
| Existing public endpoints | $0 | Best-effort access; a bulk page failed during this audit. |
| Alchemy Free | $0, 30 million compute units per month | Arbitrum log queries are limited to 10 blocks per call. |
| Alchemy Pay As You Go | $0.525 per million compute units | A log query costs 60 units, a receipt 20 and a state call 26. Historical Classic state support still needs a keyed test. |
| QuickNode Build | $49 for one month, 80 million credits included | Standard Arbitrum calls cost 20 credits; excess credits cost $0.62 per million. Paid log queries have a 10,000-block limit. |

Prices are from the current [Alchemy pricing page](https://www.alchemy.com/pricing), [Alchemy method table](https://www.alchemy.com/docs/reference/compute-unit-costs), [QuickNode pricing page](https://www.quicknode.com/pricing) and [QuickNode Arbitrum method table](https://www.quicknode.com/api-credits/arb). These infrastructure subscriptions are independent of the number of historical years stored locally. A one-time five-year acquisition does not require five years of subscription payments. The paid routes were researched, not purchased or live-tested with a private endpoint.

To make the scale concrete, the following are **explicit request-workload illustrations**, not complete dataset quotations. They assume one extra receipt lookup for every reported count unit, or that receipt plus two historical state calls. Deduplicating transactions lowers some calls; order creation/execution pairs, transfers, price/rule history and retries add others. Indexed rows themselves do not incur these RPC charges.

| Assumed paid workload on Alchemy | Trailing year, about 1.84 million count units | Five-year combined span, about 7.60 million count units |
|---|---:|---:|
| One receipt lookup per count unit | About $19 | About $80 |
| One receipt plus two state calls per count unit | About $70 | About $287 |

The examples exclude log scans, headers, other methods, tax and optional extra throughput. Raw log-range extraction or public indexed export with sampled validation can need far fewer paid calls. Conversely an all-account state and oracle reconstruction may need considerably more. The [machine-readable budget basis](../.local/gmx-audit/coverage/budget-basis.json) preserves the counts and assumptions. No complete acquisition bill is guaranteed from the present checks.

Actual traders currently pay a base position fee of 0.04% or 0.06% of changed notional in most markets, with exceptions and discounts, plus applicable funding, borrowing, price impact, swaps and network execution costs. These are amounts to reconstruct in historical account returns, not download fees. Historical observed charges take precedence over today's fee schedule. [Current trading fee schedule](https://docs.gmx.io/docs/trading/fees/).

## Storage and one-hour throughput

A standard selection of 21 V2 position-change fields averaged roughly 877–898 bytes per row as compact JSON across 100 early-year records from each of 2023–2026. Combining these measured sizes with the reported counts gives **about 1.61–1.65 GB for the trailing year's selected V2 fields** and **4.89 GB for all V2 rows within the five-year study window**. The latter covers V2's shorter lifetime, not five years of V2 trading. These are convenience-sample payload estimates, not confidence intervals or Parquet sizes. Transaction/order joins, detailed fees, claims, V1, raw receipts, market paths and working files are additional. The 1 TB local disk readily accommodates these selected tables; a complete raw dataset has not been sized.

The lifecycle cohort illustrates the additional storage layers: 39 selected trade-action rows average about 2.01 kB each, while 35 full receipts average 64.19 kB each as compact JSON. Request, update, cancellation and execution rows occur in different proportions, so multiplying every position-change count by these averages would not estimate a complete export reliably. Retaining all uncompressed receipts can dominate the compact analysis tables. Compression and a crypto-only selection need a separate measured inventory before setting the full 1 TB retention policy.

The separate sequential download test retrieved four 500-row pages, then the fifth returned HTTP 502. It retained 2,000 rows and 1,763,648 response bytes including the failed response. Network time plus one second between attempts was 21.48 seconds. Mechanical extrapolation is roughly **335,000 selected rows or 0.30 GB per hour**, including that failure's time. This five-attempt measurement is not sustained throughput, and the interrupted pagination is not a complete export. At that rate the selected trailing-year V2 table alone takes about 5.5 hours, before joins and validation. A paid provider's advertised request rate is not a measured end-to-end download rate. [Throughput evidence](../.local/gmx-audit/coverage/throughput.json).

A filtered local dataset is different from a full Arbitrum archive node. Arbitrum's current Nitro archive snapshot guidance is approximately 3.7 TB before Classic history and working space, exceeding this disk. No node was started. [Archive-node requirements](https://docs.arbitrum.io/run-arbitrum-node/more-types/run-archive-node).

## Reproduction and evidence

The collector is [scripts/gmx_coverage_audit.py](../scripts/gmx_coverage_audit.py). It uses the standard library, bounded requests, retained error responses and exact-byte caches. These commands replay the completed coverage reads and the partial benchmark without network access:

```sh
.venv/bin/python scripts/gmx_coverage_audit.py collect --offline
.venv/bin/python scripts/gmx_coverage_audit.py benchmark --offline
.venv/bin/python scripts/gmx_coverage_audit.py crypto_coverage --offline
.venv/bin/python .local/gmx-audit/v1/audit.py
.venv/bin/python .local/gmx-audit/v2/verify_offline.py
```

The corresponding live modes use only public read-only endpoints and enforce cumulative coverage limits of 150 HTTP attempts and 30 MiB response data, a 1 MiB per-response cap and at least one second between new calls. The V1/V2 audit reports document their separate bounded budgets. Raw records and generated checks remain in the ignored `.local/gmx-audit/` directory. The pricing report and [source register](../.local/gmx-audit/pricing/sources.json) retain the commercial-source review. No model, forecast horizon, risk policy or manuscript was changed.

The completed data/source probes used **245 HTTP attempts and 17,996,412 response-body bytes** across the coverage, V1 and V2 investigations. The RPC components contain 570 logical methods; GraphQL aliases are separate indexed queries, not RPC methods. These figures exclude web-search transport and HTTP headers. The coverage ledger includes one HTTP 502 and three timeouts, alongside successful smaller-query recovery; historical RPC error responses remain in the V1/V2 evidence. Paid-service expenditure was zero. Coverage reruns passed with network calls disabled and validated 103 retained body hashes plus three recorded timeouts. The V1 replay again passed 4,861 assertions and 78 recorded response hashes. V2's offline verifier checked 165 immutable inputs and reproduced eight outputs identically, including 788 passing applicable checks, without network requests. The [central manifest](../.local/gmx-audit/manifest.json), [audit summary](../.local/gmx-audit/audit.json) and [report index](../.local/gmx-audit/report.md) link the complete retained evidence.
