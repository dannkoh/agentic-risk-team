# Five-year account-history coverage

Checked 13 September 2026. **The downloaded dataset remains incomplete, but Perp v1's 17-month lifetime is not the limit of the available sources.** Perp v2 continued after 2022. GMX v1 and v2 now have retrieved, account-linked executions spanning more than five years, with examples in every year from 2021 through 2026. This supersedes the earlier unsuccessful GMX access tests.

The evidence supports a longer acquisition project. It does not certify a ready-made, complete five-year account panel. Synthetic account generation and anonymous market-only substitutes remain excluded.

## Which sources cover which years

| Source | Relevant operating history | Retrieved evidence | Five-year assessment |
|---|---|---|---|
| Perp v1 plus Perp v2 | V1 began December 2020; v2 launched November 2021 and overlapped v1 before v1's May 2022 halt. Original v2 BTC/ETH market closures occurred on 30 December 2025. | V1's December 2020 account audit and May 2022 outcomes; v2 position events in December 2021, May 2023 and April 2025, historical account states, and receipt-confirmed BTC/ETH closure events. | A possible late-2020–late-2025 collection across two versions. Full daily coverage and all market closure dates remain unverified. It does not supply January–November 2020. |
| GMX v1 plus GMX v2 | V1 from September 2021; phased out July 2025. V2 public beta began 3 August 2023 and has observed trading in September 2026. | Real executions from 11 September 2021 through 13 September 2026, with dated examples in every intervening year. | Strongest demonstrated route for a rolling five-year dataset ending in 2026. Requires a continuous backfill and account reconstruction across versions. |
| Gains Network / gTrade, Polygon | Ethereum launch January 2021; Polygon April 2021; Arbitrum December 2022. | Current Polygon API returned 27 actual actions across nine wallets, including three liquidations. A 2021 event was not recovered. | Polygon has sufficient operating age; retained five-year account coverage remains unverified. Arbitrum alone is too young. |
| Synthetix / Kwenta perps | Perpetual beta launched 15 March 2022. | Official launch history checked. No new account download in this review. | Can contribute to a post-2022 study, but is about four and a half years old today. |
| dYdX Chain / v4 | Trading began November 2023. | Public account APIs document fills, transfers, historical positions and funding. Earlier local work verified current indexer reachability, not historical account coverage. | A later-period source, not five years. V3's private account history cannot be treated as a public bridge back to 2021. |

The version chronology comes from [Perp's own project history](https://docs.nekodex.org/nekodex-playground/all-about-perp/project-overview/about-us), [GMX's v1 phaseout notice](https://docs.gmx.io/docs/archived/trading-v1/), [GMX's v2 launch announcement](https://gmxio.substack.com/p/gmx-v2-beta-is-now-live), [Gains' first-party grant application](https://forum.arbitrum.foundation/t/gains-network-final-stip-round-1/17422), [Synthetix's launch announcement](https://blog.synthetix.io/synthetix-perpetual-futures/) and [dYdX's chain chronology](https://www.dydx.foundation/blog/new-trading-pairs-permissionless-markets-on-the-dydx-chain). Current protocol observations and their limits are retained in the local evidence linked below.

## What happened after Perp v1 stopped

The May 2022 halt affected **v1**. V2 had already launched on Optimism in November 2021. Its different contracts expose trader-linked positions, funding settlements and collateral activity; it is not merely a renamed v1 archive. The successful Optimism queries returned **36 position-change events** in a December 2021 window, **16** in May 2023 and **34** in April 2025. Historical pre/post position reads reconcile a December 2021 ETH close and an April 2025 BTC change. The 2025 account also has historical collateral and account-value reads. Taker position and stored Vault balance are not a reconstruction of maker inventory or every pending account component.

The current original Curie BTC and ETH market contracts both report closed. Their stored pause timestamps are **30 December 2025 at 08:29:41 and 08:42:03 UTC**, respectively. Separate closure events, corroborated by successful receipts, put BTC's closure at **08:34:21 UTC**, block **145,742,442**, and ETH's at **08:45:35 UTC**, block **145,742,779**, on that same date. All **20 markets in the saved official configuration** currently report closed; this is not a separate census of every later market, and the two exact closure dates must not be extended to all of them. The ClearingHouse's global pause flag was false, demonstrating why checking that flag alone would give a misleading impression of trading availability. [Perp v2 investigation](../.local/long-history/perp-v2.md).

Thus v2 is a substantive extension of the available Perp history after 2022. It should have been included in the original coverage answer. The present `perp.com` website or a new deployment is not used as evidence that the original Curie contracts still trade.

## GMX now supplies dated examples across the five-year span

| Version | Actual execution timestamp, UTC | Evidence checked |
|---|---|---|
| V1 | 11 September 2021 11:34:03 | Executed increase and resulting position-state event in a successful receipt; matching block header |
| V1 | 10 September 2022 21:58:27 | Same checks |
| V2 | 20 July 2023 18:34:04 | Executed decrease; indexed account/position fields matched raw receipt events and header |
| V2 | 1 January 2024 00:01:13 | Dated executed-order row returned by the protocol's configured indexer; independent receipt request failed with HTTP 403 |
| V2 | 1 January 2025 00:00:10 | Executed decrease; indexed fields matched raw receipt events and header |
| V1 | 25 April 2025 08:07:23 | Executed increase and resulting position-state event in a successful receipt; matching header |
| V2 | 13 September 2026 05:56:38 | Executed increase; indexed fields matched raw receipt events and header |

The July 2023 v2 transaction predates the public beta announcement; it is evidence of an on-chain execution, not a revised public launch date or a representative user sample. In total, three selected v1 and three selected v2 transactions were corroborated by successful receipts. For v2, all **24 selected position-field and nine fee-field comparisons** passed. The position checks cover account, position key, executed size and price, resulting size, side, market and collateral token. The separate 2024 row remains at the indexer-observation level.

V1's sampled receipts include contemporaneous `UpdatePosition` values for size, collateral, average price, funding index, reserve amount and realised P&L. Those values provide observed state after the action even though the free RPC rejected historical state queries. All three v1 samples increase existing positions; assuming zero starting exposure would be incorrect. The historical event has seven ABI arguments including its position key, while the saved current source has eight. Version-specific decoding is required.

Working reads used the official Arbitrum RPC and a Subsquid endpoint published in GMX's frontend configuration. Some other routes returned HTTP 403 or required a personal archive token. Access failures on those routes are retained; they no longer justify saying that GMX history cannot be obtained. [GMX investigation](../.local/long-history/gmx.md), [decoded validation](../.local/long-history/gmx-evidence/decoded-validation.json), [2024 response](../.local/long-history/provider-checks/gmx-v2-2024.json).

This established that the **required date span and actual account records exist and can be retrieved**. The subsequent [GMX data audit](gmx-data-audit.md) adds a daily activity screen over all 1,826 days, complete observed position episodes, liquidation/fee checks and a row/byte inventory with conditional acquisition budgets. It retains the distinction between complete selected positions and full five-year account reconstruction; historical risk parameters and complete market paths remain material limits.

## Other sites and access services

gTrade's records are actual users' transactions. Its documentation's word “synthetic” describes the financial instrument architecture, not generated accounts. It uses oracle-priced leveraged exposures with different collateral, funding and settlement rules, and lists non-crypto markets as well. The current sample is useful access evidence; nine old-date queries of today's sampled wallets returned no rows and do not establish the archive's earliest date. Recovering a genuine 2021 Polygon contract/event is the missing historical check. [gTrade evidence and limits](../.local/long-history/other-venues.md).

Data services such as Dune can provide indexed blockchain logs and decoded contract events. They are potential extraction routes for these same protocols, not exchanges with additional trading years. Their general blockchain-history coverage does not by itself guarantee a complete account-risk dataset or historical oracle/state snapshots. [Dune data catalogue](https://docs.dune.com/data-catalog/overview).

SQD also documents filtered historical event streams. Three metadata tests of its public Portal returned HTTP 403 here. Its Optimism catalogue explicitly excludes blocks before the Bedrock boundary, so this particular dataset cannot simply replace the early Curie archive. No subscription or API key was obtained. [SQD stream documentation](https://docs.sqd.dev/en/portal/evm/quickstart), [Optimism coverage](https://docs.sqd.dev/en/data/evm/optimism-mainnet).

## Dataset interpretation and current decision

A dataset can span five years while individual accounts are active for shorter periods. Each observed account retains its real chronological actions and its own entry/exit dates. We do not need to fabricate a trader who operated continuously throughout all five years. The identifiers should include chain, protocol version, wallet and position/subaccount key; migration, closure and protocol rules remain explicit. Matching wallet addresses across versions may support linkage, but the source does not automatically transfer positions, capital or account identity between versions.

**Prioritise GMX v1/v2 for the rolling five-year coverage requirement, and Perp v1/v2 for older history beginning in December 2020.** Both now have actual historical account evidence. Keep gTrade Polygon as a further candidate pending its early-period test. The next acquisition work is the continuous event backfill and accounting audit for a selected source, not another market-price substitute or synthetic portfolio proposal. No five-year download, complete cohort or storage quotation is claimed from these small probes.
