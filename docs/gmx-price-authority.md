# Price authority for GMX perpetual research

Decision recorded 14 September 2026: use GMX-specific evidence for GMX executions, valuation, liquidation and outcomes. The separately existing Binance USD-M perpetual candles have not been imported into this collection and must not fill missing GMX price history.

| Question | Evidence to use |
|---|---|
| What actually executed? | Versioned GMX position/order events, native transaction/log order, corroborated receipts, emitted execution price and actual settlement/fee records. |
| What price input did the contract use? | The applicable GMX oracle observations, their min/max bounds, token scales, provider/feed and block ordering. V1 legacy feeds and fast-price adjustments have different semantics from V2. |
| What was the position worth, or was it liquidatable? | Replayed position and collateral state, applicable index/collateral prices, accrued liabilities, and the deployed rules/settings effective at that historical block. Missing inputs remain explicit. |
| What market context was available before a decision? | Completed GMX candles or eligible preceding native observations, separately labelled with source, resolution, age and availability assumptions. Chart values are not executed prices. |

GMX's current [pricing documentation](https://docs.gmx.io/docs/trading/order-types/#pricing-on-gmx) describes oracle-based execution. Long increases use the upper oracle price and long decreases/liquidations use the lower one; shorts use the reverse. The chart's displayed price is the midpoint. Its candle open/close/high/low have distinct oracle-based construction. This current description is not proof that every contract version from 2021 onward used the same calculation.

The current [fee documentation](https://docs.gmx.io/docs/trading/fees/) treats net position price impact separately from the displayed execution mark price, with impact applied on decreases. Historical data must retain its native accounting regime; today's impact treatment must not be assigned to older executions. Actual charged amounts, claims and collateral paid out are retained separately from price-move PnL.

Example using hypothetical values: if the relevant oracle spread is USD 1,999–2,001, a displayed midpoint of USD 2,000 does not mean a long could open and close at USD 2,000. This illustration describes the current min/max convention before fees and other settlement effects; it is not a historical observation.

The retained audit already found two BTC execution prices outside their corresponding GMX chart candle ranges. It also corroborated eleven selected executions against the same-transaction index-token oracle bounds. This demonstrates why matching a candle by timestamp is not sufficient to reconstruct contract execution or liquidation.

For model inputs, keep decision-time information separate from later execution and outcome values. Preserve historical source/rule gaps; do not fabricate a regular minute price path from sparse oracle events. A completed download is not automatically an eligible training set.
