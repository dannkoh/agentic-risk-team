# Crowding feature family: definitions

Prefix `crowding_`, 50 columns, one row per row of `liquidation_hazard/work/rows.parquet` (199,850), same order, with
the keys `account, episode, leg_id, t_src`. Built by `build_features.py` (one causal sweep, about 40 s); checked by
`validate.py`.

## What "the venue" is here

The book is rebuilt from the ledger records of **all 29,672 development-period panel accounts** (real-collateral
engine, `records-*.parquet`: 359,060 increase, decrease and liquidation records on 135,002 GMX BTC/ETH positions). It is
**not the whole of GMX**: accounts outside the panel, and positions in episodes outside the development window, are
missing. Their open notional is $20-110M (mean $45M in July-September, $71M in October-December), with 600-1,200
positions open. That is a fraction of GMX's real BTC+ETH open interest. A few whales dominate it: the largest other
account holds a median 22% of the same-side open notional.

## Causality rules (used for every feature)

- **Time.** T is the order's `t_src`, the on-chain event time. The book at T is the state left by every ledger record
  with `t_src < T`, strictly. Each position's state comes from its own latest record: size S (USD), average entry E,
  collateral, side and asset.
- **Own account.** Every position of the decision's own account is excluded from every quantity: book, liquidations
  and flow.
- **Own position.** The decision's own liquidation price L0 uses the order's post-fill state (S, entry, collateral).
  This is the order itself, which the rule allows (`<= t_src`).
- **Price.** P is the close of the last Binance candle that closed at or before floor(T, minute), so its open_time is
  floor(T) - 1 min. Daily volatility sigma is a 60-minute-half-life EWMA of minute log returns over those closes, times
  sqrt(1440).
- **Staleness.** A position whose last record is more than 7 days old is dropped from the book. This is a causal rule:
  it uses only the past. 4,333 positions ($66M of notional) never get a closing record, because the close was not
  fill-eligible or fell outside the panel's episodes. Without this rule they would build up as phantom open interest.
  The rule also drops about 5% of genuinely long-held quiet positions, which are mostly low-leverage.
- **Liquidation price** (`common.liq_price`) is the level at which remaining collateral (collateral + PnL - closing fee)
  reaches the venue minimum validated in the real-collateral experiment: V2 max(0.5% of S, $1), V1 $5, closing fee 7 / 10
  bp, and no accrued holding cost.
  - Stablecoin or V1 collateral: L = E (1 - side (coll - fee - thr) / S).
  - Collateral in the traded asset itself (WETH/wstETH on ETH, WBTC/tBTC on BTC; 17% of rows): the collateral moves with
    the price, so L = (side S + fee + thr) / (coll/P_rec + side S / E). There is no L when the denominator is <= 0 (a
    short hedged by its own collateral), and none for a long below 1x.
  - L is missing for 6.7% of live records and for 5.8% of decision rows (their own L0). Neighbourhood features are NaN
    on those rows.
- **Normalisation.** Shares are divided by OI_a, the open notional (USD size) of other accounts on the decision's asset,
  both sides. Nothing is fitted on any rows, so there is no train/test normalisation to leak.
- **Windows.** Liquidation and order-flow windows are [T - w, T) over records with `t_src < T`. OI changes compare the
  book at T with the same reconstruction (own account excluded, staleness relative to that time) at T - 60 min and
  T - 24 h.

Notation: s = side of the decision (+1 long, -1 short). "Same" means other positions on the same asset and side;
"opp" means the opposite side. d0 = s (P - L0) / P is the decision's own adverse distance to liquidation.

## Features

### A. Liquidation-price neighbourhood of the decision's own liquidation price

| feature | formula | why it might predict liquidation |
|---|---|---|
| `same_near_{0.5,1,2,5}pct` | sum of S_j over same-side positions with \|L_j / L0 - 1\| <= x, divided by OI_a | A crowd of same-side positions would be liquidated at the same level. On an order-book venue that is cascade fuel. On GMX (oracle-priced), it marks a "consensus" leverage and stop level. It is also a proxy for how popular the decision's own leverage is. |
| `opp_near_{0.5,1,2,5}pct` | the same over opposite-side positions | Non-zero only when both sides are highly levered around the price. A measure of two-sided fragility. |
| `same_between` | same-side S_j with L_j between P and L0 (liquidated before this position on an adverse path), / OI_a | The share of the same side that goes before this position. A large value means the position sits deep in the side's liquidation queue, which means low leverage relative to the crowd. |
| `same_past_liq` | same-side S_j with s (P - L_j) <= 0, / OI_a | Positions already at or through their (approximate) liquidation level and not yet liquidated. Liquidations are imminent, or holding costs and oracle gaps are large. |
| `opp_within_own_dist` | opposite-side S_j with L_j on the favourable side of P within d0, / OI_a | Squeeze fuel available before the decision's own adverse distance is used up. |
| `same_adverse_1sigma` | same-side S_j with 0 < s (P - L_j)/P <= sigma, / OI_a | How much of the side is wiped by a one-sigma adverse day. A pure venue-fragility measure, independent of the decision. |
| `opp_favorable_1sigma` | the same for the opposite side, on the favourable side | Opposite-side fragility. |

### B. Clusters of liquidation prices (histogram of every other position on the asset, both sides)

The histogram has 0.25% log-price bins within +-30% of P, weighted by S_j and smoothed over 3 bins (0.75%). A bin is
**dense** when its smoothed mass is >= 5% of OI_a. The median row has 10 dense bins (one concentrated spot spans up to 3 adjacent bins after
smoothing). The threshold was set on a 1-in-25 pilot of the rows by looking only at the mass distribution, never at labels.

| feature | formula | why |
|---|---|---|
| `cluster_dist_pct` | min over dense bins of \|log(L0/P) - centre\|, in % | How far the decision's liquidation level is from the nearest dense cluster. |
| `cluster_dist_sigma` | `cluster_dist_pct` / 100 / sigma | The same distance in daily-volatility units. |
| `adv_cluster_dist_pct` | distance from P to the nearest dense bin on the adverse side, in % | How far price must move against the position before it reaches a dense liquidation zone. |
| `adv_cluster_ratio` | `adv_cluster_dist` / (-s log(L0/P)) | Below 1: a dense cluster sits between the price and this position's liquidation level. |
| `adv_cluster_mass` | smoothed mass of that nearest adverse dense bin, / OI_a | The size of that cluster. |
| `adv_max_cluster_5pct` | largest smoothed mass on the adverse side within 5% of P, / OI_a | A threshold-free version of the above. |

### C. Positioning of the book

| feature | formula | why |
|---|---|---|
| `oi_skew_own` | (OI_same - OI_opp) / OI_a | Long/short skew, signed toward the decision's side. Crowded sides are said to be squeezed. |
| `log_oi_asset` | log OI_a (USD) | Venue scale. **Not stationary**: it trends with panel coverage, so treat it as a regime indicator. |
| `own_share` | S_own / (OI_a + S_own) | The position's size relative to the book. |
| `share_lev20`, `share_lev50` | share of OI_a with S_j / collateral_j > 20x, > 50x | Venue-wide leverage appetite. |
| `same_share_lev20`, `same_share_lev50` | the same within the same side, / OI_same | Leverage appetite on the decision's side. |
| `log_same_agg_lev`, `log_opp_agg_lev` | log(sum S_j / sum collateral_j) per side | Aggregate leverage of each side. |
| `log1p_same_traders` | log(1 + distinct other accounts holding the same side) | Breadth of the crowd. |
| `same_top_acct_share` | largest single other account's share of OI_same | Whale concentration of the crowd. |

### D. Recent liquidations (other accounts, records with t_src in [T - w, T))

| feature | formula | why |
|---|---|---|
| `liq_n_{15,60,240}m` | count of liquidations on the asset (both sides) | Liquidation waves come with violent, trending moves. |
| `liq_usd_share_{15,60,240}m` | their size (USD, from the reconstructed book; ledger size when the position was not in the book) / OI_a | The same, as a share of open notional. |
| `liq_same_n_60m`, `liq_opp_n_60m` | liquidations of the decision's side / of the opposite side in the last hour | Same-side liquidations mean the price is moving against this side right now (momentum). |
| `liq_same_usd_share_60m` | same-side liquidated notional in the last hour / OI_a | The same, as a share of open notional. |
| `liq_all_assets_n_60m` | liquidations on both assets in the last hour | Venue-wide stress. |
| `log_mins_since_same_liq` | log(1 + minutes since the last same-asset, same-side liquidation), capped at 7 days | Recency of adverse liquidations. |

### E. Order flow and change of open interest

| feature | formula | why |
|---|---|---|
| `flow_same_60m`, `flow_opp_60m` | increase notional of other accounts on the asset in the last hour, by side, / OI_a | Herding into the same side just before the decision. |
| `flow_imbalance_60m` | (same - opp) / (same + opp) | The direction of that flow. |
| `oi_chg_1h`, `oi_same_chg_1h`, `oi_opp_chg_1h` | OI(T) / OI(T - 1h) - 1, total and per side, clipped to [-1, 5] | Building or unwinding of leverage. |
| `skew_chg_1h` | change of `oi_skew_own` over the hour | Skew building toward or away from this side. |
| `oi_chg_24h`, `skew_chg_24h` | the same over 24 h | Slower build-up. |

## Known limitations

- **Panel, not venue.** Non-panel GMX traders and other venues (Binance perps, where cascades actually move the price)
  are invisible. GMX fills at oracle prices, so GMX liquidations do not themselves push the Binance price. A "cascade"
  can only act through correlated positioning elsewhere.
- **Edges.**
  - The book starts empty on 2024-07-01 and fills over about 5 days ($5M on day 1, $35M by day 5). 11,628 training rows
    fall before 2024-07-08.
  - It thins after about 2024-12-19, because episodes must end by 2025-01-01, so positions held over year-end are
    missing: open positions fall from about 550 to 130, and open notional to $1-9M on December 28-31. 2,377 test rows
    fall after 2024-12-25.
  - Shares normalised by OI_a are partly robust to this. Levels and counts are not.
- **Accuracy of the liquidation price.**
  - Holding costs are ignored (about 10 bp/day for longs), as are partial closes that left no record. Stale positions are
    dropped after 7 days without a record.
  - At recorded liquidations the reconstructed price checks out: the Binance adverse extreme in the 15 minutes before
    is within 1% of L for 99.5% of them (98.3% within 0.5%; the median overshoot is 0.13%). On the same positions 3
    days earlier, the figure is 41%.
- **Correlation with the arithmetic.**
  - Features that compare other positions with the decision's own liquidation level (`same_between`,
    `opp_within_own_dist`, `adv_cluster_ratio`, `opp_near_5pct`) are strongly rank-correlated with the leg's own
    distance in volatility units (Spearman |rho| 0.79-0.83, training rows).
  - Liquidation counts are correlated with volatility (rho 0.6-0.73 with `sigma_day`).
  - Results must therefore be read as an increment over A, not as univariate strength.
