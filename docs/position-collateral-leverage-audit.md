# Position size, collateral and leverage: focused audit

17 September 2026. **Inspection only; no acquisition or simulation-setting changes.** Existing preparation, bounded source-reconstruction work and the reconstruction plan were preserved. The [preservation inventory](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/position-collateral-audit-20260917/accounting-preservation.json) identifies inspected existing artifacts.

**Yes: the prepared data contains a real $1,000 V2 opening with 10 USDC recorded as its order input.** Its remaining collateral was lower after charges. A comparable V1 opening is also recoverable. Neither example establishes an interface-selected leverage setting or the trader's total capital.

Throughout this document, **observed** means a retained source value, **calculated** means arithmetic using stated source fields, and **simulation choice** means a model assumption. Original GMX collateral and costs remain separate from hypothetical Binance account cash.

## 1. Field map

Prepared fields ending in `_raw` preserve integer strings. Original names remain in `source_values_json` and fee observations in `fee_fields_json`. A shared column name does **not** give different event types identical semantics. Source-record identities, payload hashes and raw-file references accompany the values.

### GMX V1

| Information | Recorded fields and interpretation |
|---|---|
| Executed USD size change | `size_delta_usd_raw` ← Increase/Decrease `sizeDelta`, scaled by `1e30`. This is a change, not total size. Zero-size actions can change collateral. |
| Total USD size | `source_size_usd_raw` ← Update/Close/Liquidate `size`. Update is remaining size. Close emits the old size before deletion; calculated terminal size is zero. Liquidate similarly needs terminal interpretation. Source USD size is not a continuously marked Binance notional. |
| Identity, direction, time | `account`, `position_key`, `is_long`, `index_token`, `collateral_token`; Vault contract in source JSON. Use chain + Vault + key, and a separate opening/episode identity because keys are reused. Native identity is transaction hash + log index; order is block/transaction/log index. `timestamp_seconds` includes authenticated block-header enrichment; the original event timestamp can be null. |
| Collateral balance | `collateral_amount_raw` ← state event `collateral`, **USD accounting units at 1e30**, despite a token address identifying the collateral asset. Update is post-action stored collateral. Close has mixed-phase fields: old size but collateral already zero in the inspected closes. Do not classify its entire row as pre-state. |
| Collateral change | `collateral_delta_raw` ← action `collateralDelta`. On Increase this is the gross USD-valued amount transferred into the Vault before the combined margin fee. On Decrease it is the instructed collateral removal, not necessarily the total change in stored collateral or final wallet proceeds. Losses, fees and full-close release also matter. |
| Price, PnL and costs | Action `price` is execution-price evidence; state `averagePrice` is the source entry basis. `realisedPnl` in state is cumulative; UpdatePnl `hasProfit` + `delta` gives a signed action PnL. `fee`, CollectMarginFees `feeUsd`/`feeTokens`, and `entryFundingRate` are separate evidence. The latter is a protocol index, not a selected leverage or an hourly percentage. A projected `execution_price_raw` can mean `markPrice` on other event types. |
| Before/after | Pair an action with its same-operation Update/Close using native identity/order and position key. Calculate size-before as Update size minus increase delta or plus decrease delta. Previous validated state supplies collateral-before; on Increase, `C_after = C_before + gross addition − fee`. A universal `C_before ± collateralDelta` rule does not work for decreases. |

The native state does not directly give a Binance-style coin quantity for V1. A quantity or valuation calculated from size and source entry price must be labelled derived; the later replay calculates its own quantity from preserved notional and its own fill.

### GMX V2

| Information | Recorded fields and interpretation |
|---|---|
| USD size and quantity | `size_delta_usd_raw` ← `sizeDeltaUsd`; `source_size_usd_raw` ← `sizeInUsd` (post-action), both scaled by `1e30`. `size_delta_tokens_raw`/`source_size_tokens_raw` retain `sizeDeltaInTokens`/`sizeInTokens` in index-token units. |
| Identity, direction, time | `account`, `market`, `position_key`, `order_key`, `collateral_token`, `is_long`, `timestamp_seconds`, `block_number`. Keep version/market/direction/collateral and a separate lifecycle. Indexed execution time/block are present; native within-block order is not established by sorting IDs. |
| Collateral balance | `collateral_amount_raw` ← `collateralAmount`: remaining **token-unit balance after the action**, not USD and not original deposit. |
| Executed collateral change | On position changes, `collateral_delta_raw` ← `collateralDeltaAmount`. Increase records a **signed net addition after charges**; decrease records the reduction from initial to final collateral balance. The latter can include costs/losses/release, rather than equal wallet proceeds. |
| Order-input collateral | Trade-action `initialCollateralDeltaAmount` and `initialCollateralTokenAddress` must be interpreted by event. In the example below, OrderCreated preserves 10 USDC, while OrderExecuted's same-named field contains 9.639969 USDC. A swap path can further separate input token/amount from final position collateral. |
| Valuation and costs | Source JSON includes contemporaneous `collateralTokenPriceMin`; matched execution metadata may also include max/index prices, `positionFeeAmount`, `borrowingFeeAmount`, `fundingFeeAmount`, `traderDiscountAmount`, `liquidationFeeAmount` and `collateralTotalCostAmount`. Presence is field/event dependent. `feesAmount` is another description, not an extra charge. |
| Before/after and PnL | Calculate `size_before = post_size − increase_delta` or `post_size + decrease_delta`. Similarly derive collateral-before from the signed net increase or net decrease, subject to consistency/order checks. `basePnlUsd` is an action-level component, not V1-style cumulative realised PnL. Execution price and USD/token sizes support an effective entry-basis calculation with verified scales; do not assume source PnL includes every fee/impact component. |

For a collateral token with `d` decimals, the retained GMX price convention uses `30−d` decimals. Thus `collateral_USD = amount_raw × price_raw / 1e30`. Preserve the price, timestamp and valuation basis; do not assume stablecoins equal $1. Unsupported token/price/scale conversions remain null. A last-observed source balance is not a fresh, continuous source-equity estimate.

## 2. Traceable opening examples

### V2: exactly $1,000, with 10 USDC order input

Account `0x5e82d096ca805a97a561746cd2bf5876003d99ec`, ETH short, **2025-10-22 15:12:14 UTC**, block 392246798. The [complete example](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/position-collateral-audit-20260917/v2/example.json) contains the position key, order link, source records and provenance. Primary position-change ID: `42161:v2:positionChanges:0x90f5109d125ca9edc2bf4a71bd969a8121b1ceb2ef9a1ebf549d099f5b826562`.

| Observed evidence | Value |
|---|---:|
| Executed size delta = post-size; calculated pre-size | $1,000; zero |
| OrderCreated input, USDC with six decimals | 10,000,000 raw = **10 USDC** |
| Position fee less trader discount | 400,034 − 40,003 = **360,031 raw**, matching `feesAmount` |
| Post-action collateral | 9,639,969 raw = **9.639969 USDC** |
| Execution-time collateral minimum price | **$0.999912896960584 per USDC** |

The token-unit reconciliation is exact: `10 − 0.360031 = 9.639969`. Valued at that execution-time price, gross input is approximately **$9.999129**, while remaining collateral is **$9.6391293294**. Calculated size/remaining-collateral is **103.743810×**; size/gross-input value is approximately **100.008711×**. These different ratios describe the same opening.

The empty swap path, matching created/executed order and net balance corroborate the input-to-position relationship. This is not an independent reconstruction of every wallet transfer, gas cost or keeper payment. `initialCollateralDeltaAmount` on the executed row already equals the net amount; using it as the original input would lose the distinction. Do not add `feesAmount` again on top of the same position fee less discount.

### V1: $1,020.37 size, $11.24 added, $10.22 remaining

Account `0x88bf869f5a18d118c28f052cfa51e617532cb410`, ETH short using USDC.e collateral, **2023-07-29 18:07:17 UTC**. Transaction `0x09fb3443e632306d507aba1f5c31e3c035b0169dfe3667b4268c1fcc69555d2e`: Increase log **20**, Update **21**, corroborating CollectMarginFees **18**. See [exact evidence](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/position-collateral-audit-20260917/v1/evidence.json).

The opening records **$1,020.371492727…** size, **$11.23872** gross collateral addition and **$1.020371492727…** combined margin fee. Their difference is the recorded **$10.218348507272…** stored collateral. The raw-integer equation passes exactly. Calculated size/gross-addition is **90.790721×**; size/stored-collateral is **99.856791×**.

These dollar values are emitted Vault accounting values, not a new token-price conversion or an assumption that USDC.e equals $1. The addition is gross at the Vault boundary, not independently proven original wallet funding before routing costs. The observed combined fee is recoverable; its historical component split is not asserted here.

**Selected leverage is not recovered in either example.** The retained V2 position-change, trade-action, order and position-fee schemas have no explicit selected-leverage field. `minCollateralFactorForLiquidation` is a protocol-rule observation, not a trader's chosen setting. Even V1's retained `getPositionLeverage` function calculates `floor(size × 10,000 / collateral)`; its name does not make it an interface-selection record. Fees, later additions/removals and valuation changes can all change a measured ratio. Position collateral does not establish account wealth, and these records do not justify attaching Binance “cross” or “isolated” labels to GMX positions.

## 3. One running position

V1 BTC long, account `0x5f799f365fa8a2b60ac0429c48b153ca5a6f0cf8`, key `0x40860b8f5c0cff4e25886e99dae5f42145c54c04589d7037023c03e9e37be856`. All four actions, companion state/PnL/fee records and exact values are in the V1 evidence linked above. Values below are rounded USD; size-after at close is calculated from terminal semantics.

| UTC action | Executed size change | Size after | Stored collateral after | Source average entry | Action realised PnL | Combined margin fee |
|---|---:|---:|---:|---:|---:|---:|
| 2021-10-20 07:18:11 open | +318.057073 | 318.057073 | 63.613013 | 63,931.07 | 0 | 0.318057 |
| 2021-10-21 06:54:55 increase | +1,942.861919 | 2,260.918992 | 474.381187 | 64,674.71 | 0 | 2.564663 |
| 2021-10-21 07:00:56 partial reduction | −1,000.000000 | 1,260.918992 | 265.720284 | 64,674.71 | −0.066873 | 1.223831 |
| 2021-10-28 13:55:01 close | −1,260.918992 | 0 | 0 | 64,674.71, terminal evidence | −63.649838 | 16.370511 |

The increase adds $413.3328378745 gross collateral and deducts $2.564663497453 in fees from the preceding $63.61301292675. The partial reduction removes $208.594030198139 collateral and realises a $0.066873125523 loss, leaving $265.720283980135. Its $1.223830980257 fee is paid from the distribution, **not subtracted again from the retained balance**. Closing cumulative source realised PnL is −$63.716711586369, separately from costs.

Native action IDs end in `96afe…529fd5:8`, `f1f2a…7909ad:16`, `66a329…ecc7bc:6`, and `f7775…f1f7da:5`; the evidence contains full hashes. Update/Close, UpdatePnl and CollectMarginFees describe the same operations, rather than extra fills. In other V1 cases a decrease can pay a fee from retained collateral while its action `fee` reports zero, so companion fees and state are necessary. For V2, position change is the primary execution; matched OrderExecuted metadata enriches it without creating another fill.

This history supplies source identity, size transitions, entry basis, realised-PnL observations and action costs. It does not establish continuously accrued source fees or full account cash. The Binance replay must calculate its **own** quantity, weighted entry, realised/unrealised PnL, commission and funding from its own fills and market series; it must not import this source PnL or charge these GMX fees again.

## 4. Coverage and limits

All checks use committed generation `3f7e1e57403d77aa308de1a8`, manifest SHA256 `960a2856c054ff7840fb706e3649fd3d87b591dc4f2c9c9fb2b6141b41b04c19`.

- **V2 prepared-population field coverage:** all **2,312,799** position changes contain collateral token, balance, delta and a positive integer collateral-min price; **1,578,329** have positive collateral, allowing a finite observation-level ratio arithmetically. **9,911 increases have negative collateral deltas**; **734,470 decreases have zero post-collateral**, including seven with nonzero recorded size. A zero denominator is undefined, not zero leverage. These are field-presence counts, not a proof of every lifecycle or wallet cash flow. [Queries/results](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/position-collateral-audit-20260917/v2/checks.json) and [supplement](/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/position-collateral-audit-20260917/v2/supplement.json).
- **V1 bounded sample:** three months—October 2021, July 2023 and November 2023—contain **385,872** records. All **61,824 increases and 46,956 decreases** have size/collateral deltas; all **71,053 Updates and 37,727 Closes** have size/collateral balances. Required position actions in this slice have timestamps/native order. Detailed arithmetic checks cover the selected opening and four-action history; this is not a five-year collateral-reconciliation percentage.
- Retained metadata gives decimals for the six observed V2 collateral addresses: USDC, WETH, WBTC, USDe, wstETH and tBTC. This is dated source metadata, not a new historical-block token audit. The selected V2 example was also checked against original retained raw responses. Source-code snapshots explain semantics but do not certify every deployed historical version.
- Missing V2 within-block order, source carry-in, uncollected wallet activity and continuously accrued source costs remain explicit. Last observed collateral and its timestamp can be retained even when a complete source equity/ROI measure is unavailable. No selected-leverage-setting coverage claim is made from calculated ratios.

## 5. Information to retain for individual and joint assessment

Keep one identifiable row/state per simulated leg, with shared account totals alongside it. A well-capitalized account can contain a deteriorating position; the individual position's price return, dollar loss, age and costs remain visible regardless of the account's solvency. This requires reporting context, not new loss limits.

| Level | Retain |
|---|---|
| Each position | Account, protocol, market, direction, collateral identity, source lifecycle and simulated leg IDs; signed quantity; executed increase notional, remaining entry notional and current marked notional (USDT); weighted entry/current price; age since simulated opening and last increase; realised and unrealised dollar PnL; commissions, settled funding and other declared costs separately; net lifecycle PnL contribution. |
| Position percentages/margin | Name each numerator and denominator. Report remaining-leg unrealised return as `q × (P−A) / (abs(q) × A)` when defined. This is a price return, not capital ROI. Retain applicable `IM_rate × abs(q) × P` and `MM_rate × abs(q) × P` as this leg's contributions to shared requirements. A return-on-margin percentage requires a declared entry/current margin denominator; it is not automatically isolated capital. |
| Original source context | Raw size/collateral before/after and changes; gross input where recoverable; token units; contemporaneous USD conversion and its time; source entry/PnL/fees; separately named size-to-gross-input and size-to-stored-collateral ratios; provenance, unknown-state/order flags and staleness. No automatic simulated cash credit. |
| Account | Cash, equity, realised/unrealised totals and costs; **total long and total short marked notional (USDT) separately**, BTC/ETH breakdown, gross exposure and net exposure; effective gross leverage `gross marked exposure / equity` for positive equity; initial/maintenance requirements and headroom. Undefined ratios remain flagged. |

Net simulated lifecycle PnL means realised + unrealised PnL + signed funding − commissions − other declared cash charges. Fill-embedded slippage is not subtracted again. Do not divide cumulative realised plus remaining unrealised PnL by only the remaining position's collateral and call it lifecycle ROI. Do not net equal long/short legs to zero and hide their gross exposure or costs. Under shared margin, a leg's margin contribution is calculable; a unique standalone liquidation price or allocated capital is not implied. Post-action source values used to validate accounting also need explicit availability rules before becoming pre-decision model inputs.

## 6. What the proposed 10% margin means

The unchanged proposal requires `equity_after_costs ≥ 0.10 × gross_marked_exposure` when admitting an increase. For positive post-cost equity this implies **gross exposure / equity ≤ 10×** under the model. A $1,000 position requires roughly **$100** of initial margin capacity, not $10; the account must also absorb its costs. Margin is a constraint/reservation, not an additional cash debit. Subsequent losses can raise effective leverage; maintenance is a separate rule.

Preserving GMX's $1,000 notional therefore **does not preserve an original 100× setting**, nor does the data establish such a selected setting. The replay's shared capital and margin assumptions determine its leverage conditions.

Studying different conditions would require explicitly choosing initial-margin rates, compatible maintenance/breach treatment, capital scenarios and any per-position capital allocation. Mathematically a 1% initial requirement corresponds to a roughly 100× admission ceiling before costs, but **this audit does not adopt 1% or any other new percentage**. Lowering initial margin alone while keeping a higher maintenance requirement would be inconsistent. Making source collateral economically binding would be a separate model change; retaining it as context does not require that change.

## Questions requiring modelling decisions

1. Which leverage conditions should the later replay study: the current proposed shared-margin regime alone, or explicitly agreed alternatives? No percentages are changed by this audit.
2. For position-level assessment, should the monitor use price-return percentage, a separately defined return-on-margin percentage, or both? Dollar PnL and costs can remain visible in every case.
3. Should causally available original collateral/size ratios be model inputs, or retained only as explanatory source context? Either choice keeps them separate from simulated capital.
