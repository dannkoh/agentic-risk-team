# A real-leverage cap on the development episodes

Script: `analysis/real_leverage.py`; the rung itself is `real_leverage_cap` in `scripts/pretrade/system.py`
(added to the ladder as `real_leverage_cap_10x/20x/50x`, each with the stop). Development period, 53,701 episodes,
29,672 traders, each trader counted as at most 10 episodes.

**Rule.** Each risk-increasing order is cut to the largest tenth that keeps the leg's notional within N times the
collateral the trader posted on GMX for that leg (`collateral_usd` on the record, the collateral after the order;
the trader is taken to post it in full whatever part of the size is admitted). Every increase in the data carries
collateral, a pre-order size and a leverage ratio that agree with each other.

**What the engine can and cannot show.** The replay closes a leg at every recorded GMX liquidation minute in every
arm, so a cap cannot avoid a liquidation event here; it can only shrink what the venue liquidates. The last column,
the notional the arm still held at recorded liquidation minutes relative to as traded, is therefore the honest
measure of the cap's effect on real harm until the real-collateral experiment re-simulates liquidations per leg.
`liquidation episodes` counts episodes in which a recorded liquidation closed a leg the arm still held.

| Arm | Reached the line | Depth past line | p99 drawdown | USD lost (M) | Mean return | Orders cut | Exposure removed | Liquidations per episode | Liquidation episodes | Liquidated notional vs as traded |
|---|---|---|---|---|---|---|---|---|---|---|
| As traded | 14.9% | 2.72% | 82.2% | 53.9 | +0.20% | 0% | 0% | 0.340 | 18.3% | 100% |
| Stop (with lock) | 14.9% | 0.10% | 12.0% | 35.9 | 0.00% | 23.5% | 48.8% | 0.247 | 14.2% | 64.5% |
| Real cap 50×, no stop | 14.7% | 2.67% | 82.0% | 52.3 | +0.23% | 19.0% | 1.1% | 0.341 | 18.3% | 73.2% |
| Real cap 20×, no stop | 13.5% | 2.48% | 78.8% | 46.9 | +0.32% | 43.9% | 6.0% | 0.343 | 18.3% | 39.7% |
| Real cap 10×, no stop | 11.9% | 2.21% | 72.2% | 39.6 | +0.47% | 61.0% | 16.9% | 0.344 | 18.3% | 22.1% |
| Stop + real cap 50× | 14.7% | 0.10% | 11.9% | 34.9 | +0.02% | 38.2% | 49.5% | 0.256 | 14.3% | 47.1% |
| Stop + real cap 20× | 13.5% | 0.08% | 11.6% | 31.3 | +0.07% | 56.5% | 52.0% | 0.279 | 14.9% | 28.3% |
| Stop + real cap 10× | 11.9% | 0.08% | 11.4% | 26.4 | +0.11% | 69.1% | 54.1% | 0.296 | 15.6% | 16.4% |

For comparison (same episodes): stop + 1× declared-capital cap: reached 8.5%, USD lost 30.4M, orders cut 42.5%;
stop + CPPI gate and monitor at γ=1%: reached 5.3%, USD lost 33.5M, orders cut 26.4%.

**Reading.**
- The real cap barely moves the declared-capital metrics (reached, depth, p99): those are set by the price path on a
  declared-capital book, which the cap does not change much. It moves the real-money ones: at 10× the notional the venue
  liquidated falls to 22% of as traded (16% with the stop), and the stop + 10× cap has the lowest USD loss of any
  stop arm so far (26.4M against 30.4M for the 1× declared cap and 33.5M for the CPPI team).
- "Orders cut" counts every order clipped by any amount. At 10×, 61% of increase orders sit above the cap, matching
  the leverage distribution (66% of orders at ≥10× in the pre-2025 sample); the cut is mostly partial.
- Mean return rises with the cap (+0.47% at 10× against +0.20% as traded): the removed exposure lost money on
  average in H2 2024.
- A cap keeps the leg's size in proportion to the collateral; it does not stop the trader from being liquidated on
  what remains, and the engine cannot say whether a smaller leg would have survived. That needs the per-leg
  collateral replay (experiment `real_collateral`).
