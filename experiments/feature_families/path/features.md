# Feature family `path`: the position's and the account's own history up to the decision

`features.parquet` has one row per row of `liquidation_hazard/work/rows.parquet`, in the same order (asserted), with the
keys `account, episode, leg_id, t_src` and the family columns, all prefixed `path_` (base features) or `pathx_`
(composites kept by the search; see the end). Built by `build_features.py` (about 20 s); `audit.py` re-derives eight
features from scratch on 600 sampled rows using only past records.

## Information rule (how every feature is cut off)

Notation: `T` = the row's order source time `t_src`; `t_dec` = the decision (fill) minute, which in this ledger is
always the next minute boundary 1-60 s after `T`, so `floor(T to the minute) = t_dec - 1 min`.

* **Prices.** Only Binance minute candles that closed at or before `floor(T)`: candle `open_time <= floor(T) - 1 min`
  (`= t_dec - 2 min`). `P0` = the close of that last candle. High and low of those candles are used for adverse /
  favourable extremes. Klines read with a pyarrow filter for 2024-05-01 .. 2024-12-31 (no gaps in that range).
* **Ledger.** Only records with `t_src < T`, plus the order itself. The order is the row's own record together with
  the earlier increases on the same leg in the same decision minute (the rows collapse them into one order). The
  pre-order state of the leg is a snapshot taken before the first record of that decision group. Records of other
  legs with `t_src == T` are not used. `legs-*.parquet` (which holds outcomes) is never read; nor are any label,
  `t_final`, episode end or other forward columns of `rows.parquet`.
* **Leg price path.** Candle `m` is valued with the leg state of the last record whose fill minute `t_dec <= m`. A
  row's path runs over candles `m <= t_dec - 2 min`; every record used there has `t_src < T`.
* **No fitted transforms** in the base features (all are ratios / counts / differences of the row's own past). The
  composites use clipping bounds, medians and IQRs fitted on the training rows only.
* **Missing values.** Leg-history features are NaN for a fresh leg (the order opens the leg: 68% of rows); price-path
  features are NaN when no candle has closed since the leg's first fill (69% of rows); episode-return features are
  NaN for the first order of an episode; history escalation features are NaN for an account's first episode.

Notation for the leg: `S` size (USD), `coll` collateral in the position (USD at the record), `E` average entry,
`C` posted collateral so far (wallet inflows + revealed top-ups, seeded with the collateral at the leg's first
in-episode record, as in `build_rows.py`; equals the rows' `C` after the order, asserted), `side` = +1 / -1.
`buffer(P) = (coll + side*S*(P/E - 1) - closing fee) / C` (remaining collateral share); `P_liq` and
`dist(P) = side*(P - P_liq)/P` as in `hazard_model.arithmetic` (V2 floor max(0.5% S, $1), V1 $5; no accrued holding
cost). "pre" = the leg before this order, "post" = after it.

## Leg ledger history (records of this leg before the order)

| Feature | Formula | Why it might predict liquidation |
|---|---|---|
| `path_leg_hours_open` | (T - t_src of the leg's first record) / 1 h; 0 for a fresh leg | old positions are the ones that have been allowed to drift; a trader still adding hours later is committed |
| `path_leg_prev_incs` | earlier increase decisions on the leg (opening included) | pyramiding / averaging habit |
| `path_leg_partials` | earlier partial decreases on the leg | a trader who trims manages risk |
| `path_leg_dec_share` | sum of earlier decrease notional / peak size so far | same, scaled |
| `path_leg_size_growth` | S_pre / opening notional | how far the position has been grown since it opened |
| `path_leg_order_vs_first` | order notional / opening notional | escalation inside the leg |
| `path_leg_order_vs_last` | order notional / previous increase on the leg | martingale doubling |
| `path_leg_adds_losing` | earlier adds made while the leg was under water (each marked at the last candle closed by that add's own floor(t_src)) | averaging down is the classic route to liquidation |
| `path_add_losing_now` | 1 if side*(P0/E_pre - 1) < 0 (this add goes into a losing leg) | same, now |
| `path_unreal_pre_C` | side*S_pre*(P0/E_pre - 1) / C_pre | how deep under water the leg is, in posted collateral |
| `path_avg_shift` | side*(E_pre - E_post)/E_pre | positive = the add moves the average entry towards the price because it is adverse (averaging into a loser) |
| `path_leg_net_C` | (proceeds so far + coll_pre - C_pre) / C_pre | realised result of the leg so far, net of fees and of collateral already spent on realised losses |
| `path_leg_fees_C` | sum of fees on earlier records / C_pre | churn on the leg |
| `path_leg_hold_C` | sum of borrowing + funding charged on earlier records / C_pre (V2) | carry already paid erodes the cushion |
| `path_leg_topups` | number of collateral top-ups revealed before the order | a trader who defends positions with new money |
| `path_leg_topup_C` | top-up USD / C_pre | same, scaled |
| `path_leg_withdraw_C` | collateral withdrawn / C_pre | stripping collateral raises leverage |
| `path_order_newcoll_share` | (C_post - C_pre) / C_post; 1 for a fresh leg | does the order come with new money? |
| `path_order_lev_marginal` | order notional / new collateral posted with it (capped at 1e4) | an add funded by no new collateral is infinitely levered at the margin |
| `path_lev_jump` | (S_post/C_post) / (S_pre/C_pre) | how much the order raises the leg's leverage |
| `path_buf_pre` | buffer of the pre-order leg at P0 | remaining collateral share before the order |
| `path_dist_pre` | dist of the pre-order leg at P0 | cushion before the order |
| `path_dist_post` | dist of the post-order leg at P0 | the A distance re-measured at the strict cutoff (corr 0.9999995 with the rows' `dist`) |
| `path_dist_jump` | dist_post / dist_pre | how much of the cushion this order consumes |

## Leg price path (Binance candles since the leg's first fill, valued with the leg's past states)

| Feature | Formula | Window | Why |
|---|---|---|---|
| `path_mae_C` | 1 - min buffer at the candle's adverse extreme (low for long, high for short) | since opening | maximum adverse excursion as a share of posted collateral: a leg that has already lost most of its collateral without the trader closing reveals loss tolerance |
| `path_mfe_C` | max buffer at the favourable extreme - 1 | since opening | profits the trader did not take |
| `path_min_dist` | min dist at the adverse extreme | since opening | closest approach to the liquidation price |
| `path_min_dist_rel` | path_min_dist / dist at the first candle | since opening | MAE as a share of the initial distance (1 = never moved against, 0 = touched the liquidation level) |
| `path_giveback` | max buffer at close - current buffer | since opening | round-tripped gains |
| `path_recovery` | current buffer - min adverse buffer | since opening | bounce off the worst point |
| `path_h_since_worst` | hours since the minute of the worst adverse buffer | since opening | is the leg at its worst right now? |
| `path_path_hours` | hours of closed candles since the first fill | since opening | path length |
| `path_buf_now`, `path_dist_now` | buffer and dist at the last closed candle's close | now | pre-order state at the cutoff |
| `path_hours_near1/2/5` | hours with adverse-extreme dist < 1 / 2 / 5% | since opening | time spent near the liquidation price |
| `path_share_near5` | share of the leg's minutes with dist < 5% | since opening | same, as a share |
| `path_buf_min_{1,4,24}h`, `path_dist_min_{1,4,24}h` | min adverse buffer / dist | last 1 / 4 / 24 h (within the leg's life) | recent stress |
| `path_buf_slope_{1,4,24}h`, `path_dist_slope_{1,4,24}h` | (value now - value at the window start, or at the first candle if later) / elapsed hours | last 1 / 4 / 24 h | trajectory of the cushion: is the leg sliding towards liquidation? |

## Episode book and result (the account's other legs in this episode before the order; this leg after it)

| Feature | Formula | Why |
|---|---|---|
| `path_ep_hours` | hours since the episode's first record | session length / fatigue |
| `path_ep_legs_opened` | legs opened in the episode before the order | churn |
| `path_ep_decisions` | earlier decision rows in the episode | activity |
| `path_ep_open_other` | other open legs | book size |
| `path_ep_same_side_asset_other` | other open legs, same asset and side | doubled exposure on one market |
| `path_ep_opp_side_other` | other open legs on the opposite side | hedged book (opposite legs rarely both liquidate) |
| `path_ep_btc_eth_same_side` | after the order the book holds BTC and ETH on the same side | correlated book: one move hits both |
| `path_ep_net_dir_share` | abs(sum side*S) / sum S after the order | directional concentration |
| `path_ep_gross_lev_post` | sum S / sum coll over open legs after the order | account-level leverage |
| `path_ep_gross_over_posted` | sum S of open legs / collateral posted in the episode so far (incl. the order) | exposure against everything committed |
| `path_ep_leg_share_S` | S_post / sum S | is this leg the whole book? |
| `path_ep_ret_pre` | (realised net of all episode legs + unrealised PnL of open legs at P0) / episode posted collateral before the order | episode PnL so far: chasing losses |
| `path_ep_realised_ret_pre`, `path_ep_unreal_ret_pre` | the two parts | |
| `path_ep_liqs` | liquidations earlier in the episode | a trader already liquidated today |
| `path_ep_liq_coll_share` | collateral in those legs at liquidation / episode posted before the order | |
| `path_ep_posted_vs_hist` | episode posted so far / median posted collateral of the account's earlier episodes | re-loading beyond habit |
| `path_ep_posted_post` | episode posted collateral so far, USD | scale |

## Account urgency and escalation

| Feature | Formula | Why |
|---|---|---|
| `path_acct_dec_10m`, `_1h`, `_24h` | earlier decision minutes of the account (any leg, any episode) with source time in (T - window, T); the current decision minute excluded | urgency / overtrading |
| `path_acct_red_1h` | decrease records in the last hour | active management or panic |
| `path_acct_h_since_dec` | hours since the previous decision | |
| `path_acct_h_since_red` | hours since the last decrease | |
| `path_acct_h_since_liq` | hours since the account's last recorded liquidation (from 1 July 2024) | revenge trading |
| `path_acct_liqs_24h`, `_7d` | recorded liquidations of the account in the last 24 h / 7 days | |
| `path_esc_ep_med`, `path_esc_ep_max` | order notional / median, max of earlier order notionals in this episode | escalation within the session |
| `path_esc_hist_med`, `path_esc_hist_max` | order notional / median, max of order notionals in earlier episodes | escalation against habit |
| `path_esc_last` | order notional / the account's previous order | doubling |
| `path_esc_lev_ep`, `path_esc_lev_hist` | post-order leverage S/C / median leverage of earlier decisions (episode / earlier episodes) | leverage escalation |
| `path_esc_newcoll_ep`, `path_esc_newcoll_hist` | new collateral with this order / median new collateral of earlier orders | money escalation |
