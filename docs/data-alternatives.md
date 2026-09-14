# Data alternatives and verified historical access

Checked 13 September 2026. This review addresses the gap between the proposed multi-year account study and the much shorter common history found in the selected Hyperliquid streams. The previous one- and five-year S3 estimates were volume extrapolations. They were not evidence of downloadable account histories of those lengths.

## Recommendation

The current data task requires **observed real account histories**. Synthetic account generation is out of scope. Binance market files are not an account-history alternative; the earlier market-source research below is retained only as excluded background evidence.

**The follow-up [five-year coverage review](long-history-coverage.md) supersedes the earlier GMX access failure and extends the Perp investigation to v2.** GMX v1/v2 now has retrieved account executions spanning September 2021–September 2026, with examples in every year and six selected receipts independently checked. Perp v2 has retrieved 2021, 2023 and 2025 account events and historical state, plus verified BTC/ETH closures on 30 December 2025. Prioritise GMX v1/v2 for a rolling five-year backfill and Perp v1/v2 for history beginning in December 2020. Neither full continuous panel has yet been assembled.

**Perpetual Protocol v1 on Gnosis has completed a bounded real-account audit.** The December 2020 window covers 20 traders: all 80 ending size/margin field checks and 116 selected post-block field checks match exactly, and 58 selected transactions reconcile actual collateral movements and fees. A May 2022 partial liquidation also reconciles against historical state, realised P&L, funding and penalties; a separate post-shutdown settlement matches prior margin and an actual USDC transfer. The [Perp v1 pilot](perp-v1-pilot.md) records the scope and evidence. These checks do not establish a representative cohort or continuous coverage across the protocol's operating period.

Keep Hyperliquid as the already audited recent account sample. Preserve venue and version identity throughout reconstruction and evaluation. Perp v1 operated from December 2020 until its trading halt on 15 May 2022; subsequent v1 settlement activity is a separate outcome. Perp v2 had already launched in November 2021 and supplies later trading history under different contracts. No manuscript specification or model has been changed by this review.

## What was actually checked

| Source | Historical evidence | Useful data | Present verdict |
|---|---|---|---|
| Perpetual Protocol v1, Gnosis | **Audited** a header-confirmed 49h34m20s December 2020 window with 20 traders and exact scoped state/cashflow checks, plus a 12 May 2022 partial liquidation and a 16 May settlement. | Actual trader/market identity, position and margin changes, fees, funding, liquidation and settlement records. | Strongest demonstrated older account source. The bounded audit is complete; no full operating-period continuity or representative cohort is established. |
| GMX v1 / v2 | Actual executed account events retrieved from September 2021 through September 2026. Six selected receipts checked; additional 2024 indexer row returned. V1 phased out July 2025; v2 remains observed in 2026. | Actual position identities, collateral/size changes, emitted position state, fees and liquidation ingredients. | Strongest demonstrated rolling five-year candidate. Earlier access failures are superseded by working routes; full continuity and account reconstruction remain unverified. |
| Perpetual Protocol v2 / Curie | Retrieved 36 position changes in a December 2021 window, 16 in May 2023 and 34 in April 2025; historical account-state reads work. BTC/ETH closures verified on 30 December 2025. | Actual account/market positions, collateral, funding and account-value ingredients under v2 rules. | Extends Perp's history beyond the v1 halt. Combined v1/v2 is a possible late-2020–late-2025 collection, not yet a certified continuous panel. |
| dYdX legacy L1 / v3 / v4 | L1 perpetuals existed in 2020; v3 began in 2021; v4 in 2023. Protocol-specific documentation and code reviewed. | L1 on-chain account events; v4 public subaccount interfaces. | Legacy L1 deserves separate archive testing. V3 public trades do not expose its authenticated private account histories. V4 cannot supply 2020 trading. |
| Drift v1 / v2 | November 2021 / late 2022 protocol dates. Original archive access was not demonstrated. | Rich subaccount, collateral, funding and liquidation event design. | Do not select from documentation alone. Current Velocity deployment is a separate fork; its tested old dates returned no rows. |

The detailed source checks are recorded in [Perp/dYdX research](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/dydx-perp.md), [GMX/Drift research](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/gmx-drift.md) and [vendor research](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/vendors.md). Protocol dates, actual retrieval and complete usable coverage are deliberately separate columns of evidence.

## Perp v1 proof and its limits

The contract and ETH market addresses came from the protocol's [official deployment metadata](https://github.com/perpetual-protocol/perpetual-protocol/blob/master/metadata/production.json). The event and position layouts were checked against the [official ClearingHouse source](https://github.com/perpetual-protocol/perpetual-protocol/blob/master/src/ClearingHouse.sol). The [Gnosis network documentation](https://docs.gnosischain.com/about/networks/mainnet) identifies the public RPC used for the read.

The complete one-block response contains one `PositionChanged` event at transaction `0x7a26308fc414ace63350fa320b61c6bfd1321a1cc64c9a653810b944b2a38c6c`, with its trader and ETH market indexed in the log. The RPC supplied the matching block header and accepted a historical `getPosition` read at the same block. This is an actual historical-state observation, rather than a current snapshot projected backwards. The sampled address's owner and role are unknown. It is not evidence of a representative trader population.

Evidence for the initial single-block check is saved in [the complete block/event response](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/sources/gnosis-one-block-check.json) and [the historical state response](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/sources/gnosis-historical-state-check.json). An earlier Blockscout response exceeded its small read cap; only complete prefix records were recovered from that response. The independent Gnosis RPC response is complete and provides the primary evidence for that initial check. No account key or transaction submission was involved.

The [decoded initial December sample](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/perp-v1-decoded-sample.json) records a +5 ETH position, 292.443110777694423606 USDC of margin, 2924.43110777694423606 USDC of open notional and a 2.924431107776944236 USDC trading fee. Size, margin, notional and the last-update block agree with the historical state. Funding payment and liquidation penalty are both zero in this event; the completed wider audit provides the additional evidence below.

The December audit covers blocks **13,508,000–13,542,559**, whose headers span **14 December 2020 02:51:50 UTC–16 December 2020 04:26:10 UTC**, or **49h34m20s**. Eight consecutive block-range queries retrieved all returned ClearingHouse logs for that bounded interval: **328 logs**, comprising **267 position changes, 59 margin changes and two administrative events**. Separate market reads supplied **96 funding events**. The 20 traders across two markets form **40 trader–market pairs**, anchored at the block preceding the interval; **30 pairs** were active. All **80 ending size/margin field checks** agree exactly with historical state. [Account audit](/Users/daniel.koh/agentic-risk-team/.local/perp-v1-pilot/account-audit.json), [boundary headers](/Users/daniel.koh/agentic-risk-team/.local/perp-v1-pilot/boundaries.json).

For two selected traders, **58 account events** have **116 exact post-block size/margin field checks** and **58 successful transaction receipts**. All 58 actual collateral movements and fees agree with the reconstructed amounts at token precision. These checks validate the selected observed histories and accounting within the stated scope; they do not supply each trader's unobserved activity elsewhere or validate every field for every event. [Selected cashflow reconciliation](/Users/daniel.koh/agentic-risk-team/.local/perp-v1-pilot/selected-cashflows.json), [pilot report](perp-v1-pilot.md).

The completed later-period test retrieved **88 liquidation events across 79 trader addresses and 211 margin-change events** within 201 blocks on **12 May 2022, 03:21:00–03:37:40 UTC**. One CRV account's partial liquidation reduced its position from **1.916110910623959518** to **1.437083182967969639 CRV**. Its historical size and margin reconcile exactly with the companion position-change event, including nonzero funding and the liquidation penalty. At the previous block, its margin ratio was approximately **5.6046%**, below the historical **6.25%** maintenance ratio. This is a prior-block observation, not an immediate pre-transaction valuation.

A separate **16 May 2022** ETH settlement cleared a nonzero short and paid **1 USDC**, corroborated by the account's prior margin and a token transfer. The two examples used different historical ClearingHouse implementations. Their event shapes and arithmetic were checked, but compilation against each implementation's source was not established. The [later-period report](/Users/daniel.koh/agentic-risk-team/.local/perp-v1-pilot/later-period.md) and [decoded reconciliation](/Users/daniel.koh/agentic-risk-team/.local/perp-v1-pilot/later-period/decoded-reconciliation.json) retain the raw references, version evidence and limits.

Perp's [official closure report](https://gov.perp.fi/t/sunsetting-perp-v1/698) dates v1's release to December 2020 and trading halt to **15 May 2022**. Post-halt settlements do not extend that operating period. Neither the December nor May checks prove continuous coverage across those roughly 17 months.

Before expanding the research cohort, establish initial position/margin state, account-to-market identity, historical implementations and risk parameters, oracle/AMM price history, funding accumulation and complete cash/outcome records for each selected history. Evaluate whether the source supports a position-risk experiment or a defensible aggregate account budget; do not silently equate its per-market positions with a Hyperliquid cross-margin account. The halt also requires explicit censoring and settlement treatment.

## Excluded market-source research, retained as background

These checks established market-file access only. They are not account-history candidates for the current task, and no synthetic account experiment is proposed.

| Source | Earlier evidence retained | Reason excluded from account-history selection |
|---|---|---|
| Binance Vision, BTCUSDT USD-M perpetual | Listed all monthly trade-price, mark-price, index-price and funding files for 2020–2025; downloaded and parsed January and March 2020. | No customer identity, balances, collateral or account trajectories. |
| Tardis / BitMEX | Retrieved a free ETHUSD derivative-ticker file from 1 April 2019 containing 23,801 rows. | Market funding, open interest and prices do not supply account histories. Continuous backfill remains unpurchased. |
| Kaiko / CoinAPI | Primary product documentation reviewed; no paid access tested. | The reviewed venue-level market indicators do not resolve missing account ledgers. |

### Preserved Binance inventory and sample quality

The official [download documentation](https://github.com/binance/binance-public-data) specifies public daily/monthly files and SHA-256 checksum companions. The inspected streams are `klines`, `markPriceKlines`, `indexPriceKlines` at one-minute resolution, and `fundingRate`, all for BTCUSDT USD-M perpetuals. Four bounded, untruncated listings returned 80 ZIP files per stream, January 2020 through August 2026. This verifies file presence and sizes, not the absence of missing rows inside every file.

| Exact period, BTCUSDT and these four streams only | ZIP files | Listed compressed bytes | Decimal MB |
|---|---:|---:|---:|
| January–December 2020 | 48 | 52,640,642 | 52.6 |
| January 2020–December 2024, five calendar years | 240 | 254,902,742 | 254.9 |
| January 2020–December 2025, six calendar years | 288 | 302,362,575 | 302.4 |

These are sums of existing object sizes, not daily-volume extrapolations. They exclude trade-by-trade files, order books, other instruments, decoded copies, features and model checkpoints. A 1 TB local disk easily accommodates this particular minute-level market collection; it says nothing about the size of every exchange's full event history. Inventory evidence and the exact arithmetic are in [inventory.json](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/binance/inventory.json) and [measured-volume.json](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/binance/measured-volume.json).

The eight downloaded January/March objects total **9,075,391 compressed bytes**, or **26,847,608 decoded bytes**, and all eight matched their official SHA-256 companions. Both trade-price months have 44,640 unique, ordered minute rows. March mark/index files also have all 44,640 minutes; January mark/index files each lack 29 minutes. Each funding month contains 93 distinct eight-hour settlement buckets, although some recorded timestamps differ from the nominal grid by 1–6 milliseconds. Those offsets are not missing payments and must not be silently rewritten. No gaps have been filled or prices fabricated. [Sample validation](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/binance/sample-validation.json).

The downloaded [March trade-price CSV](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/binance/sample/trade_1m/BTCUSDT-1m-2020-03.csv), [mark-price CSV](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/binance/sample/mark_1m/BTCUSDT-1m-2020-03.csv), [index-price CSV](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/binance/sample/index_1m/BTCUSDT-1m-2020-03.csv) and [funding CSV](/Users/daniel.koh/agentic-risk-team/.local/data-alternatives/binance/sample/funding/BTCUSDT-fundingRate-2020-03.csv) are preserved as supplied. The bar files have no header in these samples; their columns follow the official documentation.

Binance's current dataset terms provide free access for the stated non-commercial uses, including academic research, under CC BY-NC-SA 4.0 and additional dataset terms. The GitHub repository's MIT label should not be substituted for the dataset's terms. Commercial deployment requires a separate licence. This academic pilot made unauthenticated public reads without using the user's AWS credentials or a Requester Pays plan. [Dataset terms, updated 26 August 2026](https://data.binance.vision/Binance_Vision-Terms_of_Use.pdf).

Public market data contains no account identity, starting equity or per-account deposits and funding payments. Funding rates alone cannot recover those payments without contemporaneous positions. Historical one-minute bars also cannot reveal execution order within a minute. Open interest remains a separate coverage check; the current REST endpoint only offers recent history, so it is not a verified 2020 input. [Binance market API documentation](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data).

## Remaining observed-account questions

1. **Perp v1 cohort adequacy:** use the completed December audit and May liquidation/settlement checks to assess a wider observed cohort. Validate starting state, cash movements and outcomes for each additional history; the current scoped successes do not establish representative participation or continuous coverage.
2. **Venue comparability:** retain Hyperliquid as a separate recent cohort. Reconstructed Perp v1 positions and Hyperliquid accounts require their own margin, execution and outcome semantics; joining the periods does not create one continuous account trajectory.
3. **Longer real-account coverage:** extend the now verified GMX v1/v2 and Perp v2 access into continuous event collections, preserving exact dates and source-specific accounting. gTrade Polygon has sufficient operating age and working current account data, but its 2021 edge remains unverified. Market-only archives cannot replace those histories.

Continue from the completed bounded [Perp v1 pilot](perp-v1-pilot.md) and the [five-year coverage findings](long-history-coverage.md), expanding a selected protocol/version into a continuous account collection before quoting full dataset size or cost. The task remains real-account data acquisition and validation; synthetic account generation and a Binance account-history substitute are out of scope.

No subscription, purchase, live trade, user-key access, bulk account collection or manuscript rewrite was performed. Small public files and RPC responses were obtained to make the alternatives concrete and reviewable.
