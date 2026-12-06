# Feature family "regime": what each column is

181 columns, prefix `regime_`, in `features.parquet` (one row per row of
`../../liquidation_hazard/work/rows.parquet`, same order, keys `account, episode, leg_id, t_src`). Built by
`build_features.py`; nothing is fitted (no normalisation, no labels).

## Information set (the leakage rule)

- Source: Binance USD-M minute candles (BTCUSDT, ETHUSDT), rows with `open_time` in 2024-05-01 .. 2024-12-31 read with a
  pyarrow filter. The series is contiguous (352,800 minutes per asset, no gaps).
- For a decision with source time `t_src`, the last candle used is the one with `open_time = floor(t_src to the minute)
  - 1 min`. Its `feature_available_at` (= open_time + 60 s) equals `floor(t_src)`, which is asserted for every row; so
  every feature uses candles that closed at or before `floor(t_src)`. Call that candle `j`, and
  `r_i = log(close_i / close_{i-1})` the minute log return of candle i. Every window below ends at `j` and runs backwards.
- No ledger information, no label, no price after `floor(t_src)`. The side of the leg (`side`, +1 long / -1 short) is
  used only to orient the side-aware columns.
- Each value is a deterministic function of the series up to `j` (the same number a rolling computation over the full
  series gives at `j`); it is evaluated at the 120,792 distinct candles that decisions use. The vectorised tests were
  checked against scipy on 25 random candles x 4 window pairs: KS D, Wasserstein, Welch t and p, Levene p, skewness and
  kurtosis agree to 1e-13; the Fligner-Killeen -log10 p differs by at most 0.011 (ordinal instead of average ranks for
  tied returns).
- Note on the baseline: the arithmetic block (`sigma_day`, `dist`) uses the candle that opens at `floor(t_src)` and
  closes at `t_dec` (the fill minute), i.e. up to 60 s after `t_src`. This family stops one candle earlier, so it is
  strictly at least one minute staler than the A columns it is compared with.
- Data gap: Binance printed flat zero-volume candles on 2024-10-28 16:21-16:36 and 20:00-21:13 UTC (both assets). 53 test
  rows fall in or just after them; columns whose denominator is zero there (short-window log vols, F ratios, volume
  ratios, taker shares, short correlations) are NaN for those rows (at most 0.03% of rows in 31 columns; HGB treats NaN
  natively). Longer windows that cover the gap see a stretch of zero returns.

## Naming

- `regime_own_*`: the position's asset. `regime_oth_*`: the other asset (BTC for an ETH leg and vice versa).
- `regime_adv_*`: side-aware, oriented so that **larger = more adverse for this leg** (downside for longs, upside for
  shorts), unless stated otherwise.
- `regime_x_*`: the BTC-ETH pair.
- Window pair suffix `_{s}v{L}`: the recent window X = the last `s` returns (ending at `j`) against the reference window
  Y = the `L` returns immediately before it (non-overlapping). Pairs used: 30v240, 60v240, 60v1440, 240v1440.
- `nlp*` = -log10(p-value) (clipped at 300), so larger = stronger evidence of a change.
- Volatilities with an `l` prefix (`lrv`, `lpk`, `lgk`, `lewma`) are log of a daily-scaled standard deviation
  (per-minute sd x sqrt(1440)).

Why the family might predict liquidation, in one line: the arithmetic score `2 Phi(-dist / sigma_day)` treats the next
24 h as a driftless Gaussian random walk with the current 60-minute EWMA volatility. Anything that says the next 24 h
will be more volatile than that EWMA (vol term structure, vol clustering, a fresh variance break), fatter-tailed (jumps,
tail occupancy), trending (variance ratio, autocorrelation, drift against the leg) or more crowded (volume and
taker-flow surges) makes the true first-passage probability differ from the arithmetic one.

## 1. Two-sample regime tests, recent window X vs preceding window Y (14 columns x 4 pairs = 56, `regime_own_*_{s}v{L}`)

Adapted from the structural-break solution's pre/post tests: here "post" is the most recent `s` minutes and "pre" is the
`L` minutes before it.

| Column | Formula | Why it might matter |
|---|---|---|
| `logF` | log(var(X) / var(Y)), sample variances (ddof 1) | variance break: the EWMA lags a vol jump or a vol collapse |
| `nlpF` | -log10 of the two-sided F-test p, F(s-1, L-1) | evidence strength of the same break (monotone in abs(logF) for fixed s, L) |
| `tabs` | Welch t of mean abs(X) vs mean abs(Y) (signed: > 0 = recent window more active) | robust dispersion shift (f01 / f20 of the solution) |
| `nlp_tabs` | -log10 Welch p (Satterthwaite df) | |
| `nlp_lev` | -log10 Brown-Forsythe / Levene p (median-centred) | dispersion break robust to fat tails |
| `nlp_fk` | -log10 Fligner-Killeen p (median-centred, normal scores of ranks, chi2(1)) | rank-based dispersion break (f05 / f32) |
| `ksD` | two-sample Kolmogorov-Smirnov D (ties handled) | any change in the return distribution |
| `nlp_ks` | -log10 asymptotic KS p with Stephens' correction | |
| `w1` | Wasserstein-1 distance between X and Y, divided by sd(Y) | size of the distribution shift in reference-sd units (f45) |
| `jsd` | Jensen-Shannon divergence (nats) of 14-bin histograms of X/sd(Y) and Y/sd(Y), edges 0, +-0.25, 0.5, 1, 1.5, 2, 3 | shape change (f08 / f41) |
| `tail2`, `tail3` | share of X with abs(r) > 2 sd(Y) (resp. 3 sd(Y)) | tail occupancy: the recent window is producing moves the reference scale calls rare |
| `maxabs` | max abs(X) / sd(Y) | jump size in reference units |
| `quiet_diff` | share of abs(X) <= 0.1 sd(Y) minus the same share of Y | near-zero occupancy shift (f15 / f26): quiet markets going loud or the reverse |

Side-aware versions per pair (`regime_adv_*_{s}v{L}`, 12 columns):

| Column | Formula |
|---|---|
| `adv_tail2` | share of X beyond 2 sd(Y) in the adverse direction (r < -2 sd(Y) for longs, r > 2 sd(Y) for shorts) |
| `adv_maxjump` | largest adverse one-minute move in X / sd(Y) (max(-r) for longs, max(r) for shorts) |
| `adv_tmean` | -side x Welch t of mean(X) vs mean(Y): a recent location shift against the leg |

## 2. Single-window distribution, dependence and break statistics of the own asset (38 columns)

Windows: `L240` = last 240 returns, `L1440` = last 1440, `R1440` = the 1440 returns before `L240`; `s1440` = sd(L1440).

| Column | Formula | Why |
|---|---|---|
| `skew240`, `kurt240`, `skew1440`, `kurt1440` | biased sample skewness and excess kurtosis | fat tails / asymmetry the Gaussian score ignores |
| `dskew240v1440` | skew(L240) - skew(R1440) | change of asymmetry |
| `rskew240` | (q90 + q10 - 2 q50) / (q90 - q10) of L240 | robust (quantile) skew |
| `ac1_240`, `ac5_240` | lag-1 / lag-5 autocorrelation of L240 | trending (> 0) or mean-reverting (< 0) minutes change first-passage odds |
| `ac1_prev1440`, `ac5_prev1440` | the same on R1440 | baseline dependence |
| `dac1`, `dac5` | ac(L240) - ac(R1440) | change in dependence (f46 / f55) |
| `nlp_dac1` | -log10 p of the Fisher-z test of equal lag-1 autocorrelation | evidence of that change |
| `acabs1_240` | lag-1 autocorrelation of abs(L240) | volatility clustering: today's vol persists into the horizon |
| `vr10_1440` | Lo-MacKinlay variance ratio: var of overlapping 10-minute sums / (10 var of 1-minute returns), L1440 | > 1 = trending, so 24 h moves exceed sqrt(time) scaling |
| `vr5_240` | the same with 5-minute sums on L240 | short-horizon trending |
| `hent240` | Shannon entropy of the 14-bin histogram of standardised L240 / log 14 | shape concentration (f25) |
| `pent240` | permutation entropy of order 3 on L240 / log 6 | serial predictability of the ordering of moves |
| `quiet_share240` | share of L240 with abs(r) <= 0.5 s1440 | quiet-market occupancy |
| `quiet_run240` | mean run length of those quiet minutes | persistence of quiet periods (f51) |
| `since_jump3` | minutes since the last abs(r) > 3 s1440 within L1440 (1440 if none) | how fresh the last shock is |
| `njump3_1440` | count of abs(r) > 3 s1440 in L1440 | jump frequency |
| `tail2own_1440` | share of abs(r) > 2 s1440 in L1440 | baseline tail heaviness (f10) |
| `rv_bv240`, `rv_bv1440` | realised variance / bipower variation (pi/2 sum abs(r_i) abs(r_{i-1})) | jump share of variance (> 1 = jumps) |
| `cusum240`, `cusum1440` | max_k abs(sum_{i<=k} (r_i - mean)) / (sd sqrt(n)) | Brownian-bridge CUSUM: mean break (drift regime) inside the window |
| `cusum_rec240`, `cusum_rec1440` | (n - 1 - argmax) / n | how far back the CUSUM peak sits (0 = at the end, a break now) |
| `cusumsq240`, `cusumsq1440` | max_k abs(C_k - k/n), C_k = cumulative share of sum r^2 | CUSUM of squares: variance break (f39) |
| `cusumsq_rec240`, `cusumsq_rec1440` | recency of that peak | |
| `drift15`, `drift60`, `drift240`, `drift1440` | sum of the last n returns / (s1440 sqrt(n)) (signed: > 0 = price up) | location / trend z-score |
| `rs240` | rescaled range of demeaned cumulative L240 / (sd sqrt(240)) | Hurst-type persistence |

## 3. Volatility levels, term structure and range estimators of the own asset (27 columns, rolling sums over the full series)

| Column | Formula | Why |
|---|---|---|
| `lrv{W}`, W in 5, 15, 30, 60, 240, 1440, 4320, 10080 | 0.5 log(sum of r^2 over the last W minutes / W x 1440) | realised vol from 5 minutes to one week |
| `lewma` | log daily EWMA sd of r, 60-minute half-life, through candle j (the model's `sigma_day` recomputed one minute earlier; corr. 0.998 with log `sigma_day`) | anchor for the ratios |
| `rv{W}_ewma`, W in 5, 15, 60, 240, 1440, 10080 | lrv{W} - lewma | **vol term structure against the vol the arithmetic uses**: if the week is much more volatile than the last hour, the EWMA under-forecasts the next 24 h |
| `ts60_1440`, `ts240_4320`, `ts1440_10080` | lrv60 - lrv1440, lrv240 - lrv4320, lrv1440 - lrv10080 | term-structure slope |
| `vov_hour24` | sd over the last 24 hourly blocks of 0.5 log(hourly sum r^2) | vol of vol |
| `vov_10m6h` | the same over the last 36 ten-minute blocks | short-horizon vol of vol |
| `lpk60`, `lpk240`, `lpk1440` | Parkinson: 0.5 log(sum ln(H/L)^2 / (4 ln 2) / W x 1440) | range vol, sees intra-minute wicks that hit liquidation levels |
| `pk_rv60`, `pk_rv1440` | lpk - lrv (same W) | wickiness: range vol relative to close-to-close vol |
| `lgk60`, `lgk240` | Garman-Klass: 0.5 log(sum (0.5 ln(H/L)^2 - (2 ln 2 - 1) ln(C/O)^2) / W x 1440) | efficient range vol |

## 4. Activity and order flow of the own asset (12 columns)

| Column | Formula | Why |
|---|---|---|
| `volsurge30`, `volsurge60`, `volsurge240` | log(mean volume per minute over the last s / mean over the 1440 minutes before them) | volume surge: crowding, liquidation cascades elsewhere |
| `trdsurge30`, `trdsurge60` | the same with trade counts | |
| `tradesize60` | log(volume/trades over the last 60 / the same over the preceding 1440) | change in average trade size (large players vs retail) |
| `taker30`, `taker60`, `taker240` | taker-buy base volume / volume over the last s, minus 0.5 | taker imbalance (> 0 = aggressive buying) |
| `dtaker30`, `dtaker60`, `dtaker240` | that share minus the share over the preceding 1440 | imbalance shift |

## 5. Side-aware single-window columns (`regime_adv_*`, 15 columns)

| Column | Formula |
|---|---|
| `adv_drift{n}`, n in 15, 60, 240, 1440 | -side x drift{n}: the recent price trend against the leg, in sd units |
| `adv_skew240`, `adv_rskew240` | -side x skew240 (resp. rskew240): > 0 = the tail points against the leg |
| `adv_semivar240` | share of sum r^2 in L240 from adverse-direction returns |
| `adv_es1440` | expected shortfall at 5% in the adverse direction over L1440 (mean of the 72 most adverse returns) / s1440 |
| `adv_es_asym1440` | adverse ES minus favourable ES (same units) |
| `adv_dd240`, `adv_dd1440` | adverse excursion: for longs (max log price in the window - current) / (s1440 sqrt(n)); for shorts (current - min) |
| `adv_taker30`, `adv_taker60`, `adv_taker240` | -side x (taker-buy share - 0.5): aggressive flow against the leg |
| `adv_dtaker60` | -side x dtaker60 |

## 6. The other asset (15 columns)

`regime_oth_lrv60`, `_lrv1440`, `_logF_60v1440`, `_nlp_fk_60v1440`, `_ksD_60v1440`, `_tail2_60v1440`,
`_maxabs_60v1440`, `_drift60`, `_drift240`, `_volsurge60`, `_dtaker60`, `_ts60_1440` (same formulas as above, on the
other asset), and side-aware against the leg's side: `regime_adv_oth_drift60`, `regime_adv_oth_drift240` (-side x the
other asset's drift) and `regime_adv_oth_tail2_60v1440` (the other asset's adverse tail occupancy). Why: BTC and ETH
co-move; a break in one often leads the other.

## 7. Cross-asset (6 columns)

| Column | Formula | Why |
|---|---|---|
| `x_corr60`, `x_corr240` | Pearson correlation of BTC and ETH minute returns over the last 60 / 240 | market-wide vs idiosyncratic moves |
| `x_corr_prev1440` | the same over the 1440 minutes before the last 240 | baseline |
| `x_dcorr240` | atanh(corr240) - atanh(corr_prev1440) | correlation break (stress raises correlation) |
| `x_cojump240` | minutes in the last 240 where both abs(r_BTC) and abs(r_ETH) exceed 2x their own trailing-1440 sd (sd through the previous minute) | systemic shocks |
| `x_relvol_shift` | (lrv60_own - lrv60_oth) - (lrv1440_own - lrv1440_oth) | the leg's asset becoming relatively more volatile |

## Redundancy, stated plainly

Several columns are monotone transforms of each other for fixed window lengths (`nlpF` vs abs(`logF`), `nlp_tabs` vs
abs(`tabs`), `nlp_ks` vs `ksD`); they are kept because the brief asked for statistics and p-values and trees are
indifferent. The volatility levels (`lrv*`, `lpk*`, `lgk*`, `lewma`) overlap heavily with `log_sigma_day` in A; their
value, if any, is in the ratios.
