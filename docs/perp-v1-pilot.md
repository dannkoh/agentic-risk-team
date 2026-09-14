# Perpetual Protocol v1 observed-account pilot

Checked 13 September 2026. **The bounded reconstruction test passed.** We retrieved an uninterrupted block range containing real account events in December 2020, anchored each observed trader's ETH/BTC positions to historical starting state, and reconciled the resulting size and margin against historical ending state. Two selected accounts also passed transaction-by-transaction checks against actual USDC transfers. Separate May 2022 checks recovered a liquidation and a post-halt settlement.

Synthetic account generation is outside this task. Binance and other market-only archives do not supply the required account histories and are excluded as substitutes.

## Timeframe

Perp v1 launched in **December 2020** and halted trading on **15 May 2022 UTC**, giving roughly **17 months of protocol operation**. It cannot supply January–November 2020 or five years of trading. The calendar year 2021 falls inside its operating period, but a complete 2021 account dataset has not yet been downloaded or certified. Post-halt settlement events are separate outcomes. [Official incident and sunset report](https://gov.perp.fi/t/sunsetting-perp-v1/698).

| Retrieved window | What was checked |
|---|---|
| 14 December 2020 02:51:50 to 16 December 2020 04:26:10 UTC | 34,560 consecutive blocks, covering 49 hours 34 minutes 20 seconds between boundary timestamps; all ClearingHouse logs in that range |
| 12 May 2022 03:21:00–03:37:40 UTC | A 201-block query returned 88 liquidations across 79 trader addresses and 211 margin changes; one liquidation was reconciled in detail |
| 16 May 2022 02:59:25–05:05:35 UTC | A 1,501-block query returned ten settlements; one was reconciled against position state and an actual payout |

These separated windows demonstrate working access at the beginning and near the end of the protocol's life. They do not prove archive continuity throughout the intervening 17 months.

## December account reconstruction

Eight consecutive, non-overlapping queries returned **328 ClearingHouse logs**. Of these, **326 are account events** and two are administrative events, identified as an implementation upgrade and ownership transfer. No response reached the local size or result-count cap; event identities were unique and within the requested blocks. The public Gnosis archive supplied all requested account position snapshots.

| Observation or check | Result |
|---|---:|
| Distinct trader addresses | 20 |
| Markets with account events | ETH/USDC and BTC/USDC |
| Active trader/market pairs | 30 |
| Position changes | 267 |
| Margin changes | 59 |
| Funding-rate updates from the two AMMs | 96, all nonzero |
| Account actions reporting nonzero funding payments | 98 |
| Opens / increases / reductions / reversals / closes | 73 / 75 / 46 / 18 / 55 |
| Margin additions / removals | 5 / 54 |
| Position-size continuity checks | 267 passed |
| Ending size and margin checks | 80 passed, zero raw-unit differences |

For every observed trader, both markets were queried at block **13,507,999**, immediately before the collection, and at block **13,542,559**, its end. These 40 trader/market pairs had observed zero starting position size and margin. Zero was returned by the historical getter; it was not assumed. Ten pairs had no account actions during the window.

The event sequence is ordered by block, transaction index and log index. Each position change's exchanged size reconciles with the preceding size and reported resulting size. Margin changes apply the signed collateral movement and funding payment to preceding margin. Position-change events supply their reported resulting margin; the test does not claim to derive every trade's execution independently from AMM reserves. Final size and margin match the independent historical getter for all 40 pairs. Eighteen positions remain open at the end, so their eventual outcomes are not included. This is evidence of an observed event timeline, not a complete execution simulator. Open notional, cumulative funding indices and risk equity have not been independently reconstructed for every account action.

### Two complete selected timelines within the window

The first account was retained from the initial historical-access proof. The second adds collateral withdrawals, reductions and reversals to the mechanics tested. Selection was deliberate for accounting coverage, not random or based on profitability. Both account owners and roles are unknown.

| Trader address | Observed actions |
|---|---|
| `0x9602686bf53a17baed60c48ba34ed4219a532381` | 29 actions, including 12 opens, five increases and 12 closes |
| `0xe8913568dd98e1967c1063d04657a79a13964665` | 29 actions, including seven opens, nine increases, three reductions, two reversals, five closes and three margin withdrawals |

All **58 actions** have successful transaction receipts, exact block hashes and timestamps, and matching historical post-block size and margin. There were 58 distinct selected account/market/block checkpoints, so all **116 size and margin comparisons** passed. The implementation compares the last selected action for a pair within a block, since historical block getters return the state at the end of that block.

All **58 transaction-level collateral movements and fees** match actual USDC transfer logs at USDC's six-decimal precision. Protocol events use 18-decimal amounts. The check keeps the raw integers and explicitly truncates the inferred signed collateral transfer towards zero at token precision. For these transactions, both collateral and fee residuals are zero. The check covers transfers in the selected protocol-action receipts; it does not recover every unrelated wallet transfer.

The collateral consistency calculation is `margin after − margin before − realised P&L + funding payment − bad debt + liquidation penalty`, with signed margin changes used directly for collateral-only actions. Its result is checked against independent token transfer logs. Positive funding payments are paid by the trader, and negative payments credit the trader. This accounting identity is not asserted to handle every later contract version or transaction pattern.

### Funding and historical risk

At block **13,510,977**, the first selected account closed a **5.214999999999999999 ETH** long. Its preceding position size and the exact change in the cumulative funding index predict **−0.215983852725534410 USDC** of funding payment. That equals the emitted payment with **zero raw-unit difference**, and the position is cleared afterwards. The separate [funding audit](../.local/perp-v1-pilot/funding-market.md) retains the calculation and historical oracle, AMM-price and risk-parameter reads.

There is a material version difference. At the preceding block, the historical contract returns a margin ratio of **0.100821329402296593**. Dividing the measured equity by historical open notional reproduces that value. Applying the denominator in the saved current source instead gives **0.100745717725935322**. This numerical check identifies a mismatch; it is not proof of the complete historical implementation. A larger risk dataset must use contemporaneous contract rules and preserve upgrade boundaries.

The earliest boundary's oracle getter returned “no price data”. That missing value is preserved. Historical prices were available for the selected funding/risk example and the closing boundary. The pilot has not reconstructed every oracle update or every exact cumulative funding index. Multiplying a rounded funding rate back by its published price is not accepted as an exact funding-index reconstruction.

## May liquidation and settlement

On **12 May 2022**, one CRV position fell from **1.916110910623959518** to **1.437083182967969639 CRV** in a partial liquidation. The size change equals the integer-floor quarter of the previous position. Historical remaining size and margin agree exactly with the companion event. Margin also reconciles with realised P&L, funding and the liquidation penalty, leaving zero raw-unit residual. Its preceding-block margin ratio was approximately **5.6046%**, below the historical **6.25%** maintenance requirement.

On **16 May**, one ETH settlement cleared a nonzero short and returned **1 USDC**, corroborated by the prior margin and an actual **1,000,000-unit** token transfer. This small settlement is not evidence that all participants were made whole. The [later-period report](../.local/perp-v1-pilot/later-period.md) records both transactions, exact values and the differing historical implementation addresses.

## What this supports

Perp v1 now has demonstrated access to the ingredients of an **observed, account-linked position-risk dataset**: identities, ordered actions, historical starting positions and margins, fees, collateral transfers, funding, liquidations and settlements. A calendar-year study is a plausible acquisition target within its operating dates, subject to a continuous backfill and coverage audit. This pilot does not establish sample adequacy for model training.

Perp v1 uses isolated margin for each market. A trader's aggregate locked margin is not automatically the trader's total wealth or a Hyperliquid-style cross-margin capital pool. The current timeline omits unrelated wallet assets, other venues, gas expenditure, unqueried markets and intervening oracle states. Any account-level budget must define which observed collateral is included, without inventing starting capital or trade instructions.

The launch window is small and concentrated. The official deployment metadata labels the most active address as an arbitrageur; it accounts for **151 of 326 account events**, approximately **46.3%**. Twenty addresses do not establish twenty independent people or a representative trading population. The May liquidation sample establishes that real adverse outcomes are accessible, but it is selected from a stressed period and is not a prevalence estimate.

Before treating a longer backfill as analysis-ready, it must resolve contract and market deployment/upgrade boundaries, continuous event coverage, initial states, the chosen collateral scope, historical risk and oracle rules, and terminal settlement/censoring. The data-access and bounded account-reconciliation tests themselves are complete.

## Local results and reproducibility

- [Readable two-account timeline, 58 rows](../.local/perp-v1-pilot/selected-account-timeline.csv), suitable for opening in a spreadsheet. Decimal strings in the CSV are for viewing; use the JSON raw integers when exact precision matters.
- [All 326 account timeline events](../.local/perp-v1-pilot/account-timeline.json), with exact raw values and event references.
- [Account audit results](../.local/perp-v1-pilot/account-audit.json), [boundary states](../.local/perp-v1-pilot/account-boundaries.json) and [58 transaction cash-flow checks](../.local/perp-v1-pilot/selected-cashflows.json).
- [Funding evidence](../.local/perp-v1-pilot/funding-market.json) and [later-period liquidation/settlement evidence](../.local/perp-v1-pilot/later-period/decoded-reconciliation.json).

Everything is stored locally under `.local/perp-v1-pilot/`, not in AWS. The root, funding and later-period ledgers record **52 HTTP RPC/explorer requests, 389 logical RPC methods and 1,412,304 response bytes** in total. Documentation browsing is separate. No paid API, AWS request, key or state-changing transaction was used. The local evidence directory occupies about **3.1 MB**, including repeated decoded representations; this is not an estimate of a full-year dataset. Launch-period event density and a crisis-window burst are unsuitable bases for an annual storage forecast.

The bounded collector is [perp_v1_pilot.py](../scripts/perp_v1_pilot.py). To repeat the account checks entirely from saved evidence, run `.venv/bin/python scripts/perp_v1_account_audit.py --offline` from the repository. Missing evidence causes an error rather than a network request. Live mode shares a persistent ceiling of 64 HTTP attempts, 400 logical methods and 32 MiB of response data for the root collector/auditor; the two additional probes have their own recorded bounds. Cached root records preserve request parameters, returned JSON data, timestamps and response-byte hashes. They are local observations from one provider, not independently verified chain proofs.
