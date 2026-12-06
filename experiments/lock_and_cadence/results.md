# Lock versus restart, and the monitor's review interval

Development period only (episodes starting 2024-07-01 to 2024-12-31 and ending by 2025-01-01): 53,701 episodes, 29,672 traders.
Every number below comes from replays in this folder; the scripts are listed at the end.

## 1. Questions

(a) The stop flattens the book at the first minute mark at or below 0.9 × the running peak and then refuses all new risk until the episode ends (the "lock"). How much of the stop's reported protection and cost is the lock itself, rather than the flatten? Compared variants: LOCK, RESTART (re-arm at once from the equity at the stop), COOLOFF_60 and COOLOFF_1440 (no new risk for 60 or 1,440 minutes, then re-arm). How much of the removed exposure falls at minutes when the as-traded account was still above its own line (interference inside the mandate)?

(b) The closed-form CPPI gate and monitor (γ = 5%, stop + lock) review the held book every 120 minutes. Is the monitor's value mostly how often it re-checks? The review interval is swept over {5, 15, 30, 60, 120, 240} minutes, for gate + monitor and for monitor only.

## 2. Answer in brief

* **Reaching the line is decided before the first stop-out, so the lock cannot change it.** Every stop variant reaches the line in 14.93% of episodes, with or without the lock. The CPPI rungs also reach the line equally often with the lock (LOCK) and without it (RESTART).
* **Most of the stop's protection comes from the single flatten, not from the lock.** RESTART flattens at the line and re-arms at once. On its own it takes mean depth past the original line from 2.72% to 0.70% and the p99 maximum drawdown from 82.2% to 27.9%. The lock takes these the rest of the way, to 0.10% and 12.0%. So the lock accounts for 23% [22, 24] of the stop's reduction in depth and in p99 drawdown, and for 32% [25, 39] of the reduction in USD lost.
* **The lock accounts for all of the stop's orders cut and about 29% of its exposure removed.** Orders cut fall from 23.5% to 0 under RESTART. Exposure removed falls from 49.4% to 35.0%: the paired difference is −14.4 points [−19.2, −9.9], so the lock's share is 29% [20, 39]. The other 35 points come from flattening positions the trader would have kept. Of all as-traded exposure (trader-capped), 49.4% lies after the first breach.
* **Interference inside the mandate is large.** 46% of what LOCK removes (22.7% of all as-traded exposure) falls at minutes when the as-traded account was back above its own line. 27% of the orders LOCK refuses (6.3 of 23.5 points) arrive while the as-traded account is above its line. Of the episodes LOCK stops, a third (33.6%) would have ended the episode above the line as traded. The as-traded account ends richer than LOCK in 45.1% of them.
* **Without the lock, a trader loses about 10% of the reset peak per cycle.** Under RESTART, 24.8% of stopped episodes are stopped again: 4.7% are stopped 6 times or more, and one episode 107 times. A 60-minute cool-off behaves almost like RESTART. A 24-hour cool-off sits between: it recovers 39% of the lock's extra depth protection and 34% of its extra p99 protection, for 41% of the lock's orders cut.
* **The monitor's value is how often it enforces a conservative cushion, not how often it looks.** With the test fixed (H = 120 minutes, γ = 5%), reviewing more often cuts line reaches steadily, with no plateau by 5 minutes:
  * gate + monitor: 10.2% at 240 min, 8.1% at 120 min, 1.43% at 5 min;
  * monitor only: 12.25% at 240 min, 10.4% at 120 min, 4.4% at 5 min.

  When the horizon is tied to the interval (H = Δ), the order reverses: gate + monitor reaches 13.3% at 5 min and 6.7% at 240 min. Re-checking often with a test that only looks as far as the next check is worth almost nothing (monitor only, 5/5: 13.8% against 14.9% for the stop alone). The protection comes from a large cushion requirement, which the horizon sets: the book is kept at or below cushion / (1.96 σ_book √H). That is a CPPI deleveraging rule, and it works better the more nearly continuously it is enforced.
* **Frequent re-checking buys fewer line touches, not less money lost.** Going from 120-minute to 5-minute reviews (gate + monitor):
  * USD lost: −$0.43M [−0.93, +0.17], not significant;
  * depth: 0.029% to 0.004%; p99: 10.8% to 10.0%;
  * monitor-trimmed notional: 4.5% to 8.1% of as-traded increase notional (monitor only: 6.4% to 16.7%);
  * reviews per episode: 32 to 977;
  * exposure removed before the as-traded account ever breached: 3.7% to 5.8%;
  * net PnL: −$1.8M [−3.2, −0.7], which depends on price direction (see caveats).

  Exposure removed hardly moves (49.0–50.5% in every B1 arm; paired differences against 120 minutes within ±0.8 points, mostly not significant). This is the "≈49% on every rung" the group reported. It measures the long-held positions after the first breach, so it cannot tell policies apart.

## 3. Data, engine and runs

* **Episodes:** the 107 shards `scratchpad/cf/episodes/episodes-*.pkl` (53,701 development episodes; 29,672 accounts).
* **Prices:** Binance BTCUSDT and ETHUSDT minute klines, read with `pretrade.escalation.MinutePrices` over [2024-06-29, 2025-01-01). The window starts two days early so the 60-minute EWMA covariance is warm on 1 July. I used 2025-01-01 instead of the 2025-01-02 in the brief so that no 2025 minute is even loaded. Every episode has end_ms ≤ 2025-01-01 (asserted), so nothing is lost.
* **Funding:** a copy of only the `year=2024` partitions of the funding dataset (`scratchpad/cf/funding_2024`), so that no 2025–2026 funding file is opened. `window()` only takes settlements inside an episode, all in 2024.
* **Engine:** `engine.Tracked` subclasses `pretrade.fast_replay.Replay` (exact accounting on one cross-margin account holding declared capital; fills at minute opens; fee 5 bp; funding; initial margin 1%, maintenance 0.5%; recorded GMX liquidations are full closes; reductions take their recorded fraction of what the leg holds; refused orders vanish). It adds two things:
  1. per-minute records of the book's gross notional, equity and running peak;
  2. the stop variants.

  `run()` and `_segment()` are copies of the base methods with recording added. There are two exact speed paths:
  * a scalar `_observe` for single marks, with the same IEEE operations in the same order;
  * skipping review times at which the book is flat (the base visits them and changes nothing).

  The CPPI monitor has an exact fast path: if the whole book passes, the grid is not evaluated. `run_arms.py` replays every episode under every arm, plus three arms on the unmodified base engine for validation. Arms ran with `stop_at_forced_exit=True`, as in the ladder.
* **Run:** 2 worker processes, 93 minutes wall-clock. Code fingerprints (md5 of `fast_replay.py`, `system.py`, `accounts.py`, `escalation.py` and of this folder's scripts) are in `parts/manifest.json`. `fast_replay.py` was edited by someone else during this session: it added `liquidated_notional` bookkeeping and changed no accounting. The full run used the edited version (md5 8ce9e114…), and that is the version the validation below compares against.

## 4. Definitions (exact)

**Episode weights.** Each episode has w = min(1, 10 / n), where n is its account's number of development episodes. Every rate below is a ratio of w-weighted sums.

**Trader bootstrap.** 200 draws resample the 29,672 accounts with replacement. In a draw an episode's weight is w × (times its account was drawn). Intervals are the 2.5th and 97.5th percentiles; differences are paired (same draw). The price path is held fixed.

**Line.** The line is 0.9 × the running peak of equity. The running peak includes every minute mark and the marks just before and just after each minute's orders, exactly as in the engine.

**Stop variants.** All four flatten at the first minute mark at or below the line, closing every leg at that minute's open with fees.

| Variant | After the flatten |
|---|---|
| LOCK | The engine's own stop, unmodified: every later increase in the episode is refused; reviews stop. |
| RESTART | The running peak used by the line is reset to the equity just after the flatten (after its fees). The line re-arms and increases are admitted at once, including later orders in the same minute. |
| COOLOFF_m (m = 60, 1440) | Every increase arriving before stop + m minutes is refused. Then the line re-arms from the equity at the stop, as in RESTART. The book is flat throughout, so equity cannot change. |

After a stop, the trader's recorded orders are replayed as recorded. A recorded reduction on a flattened leg does nothing. An admitted increase on an existing leg starts that leg again from zero. Later reductions take their recorded fraction of whatever the leg then holds.

**Metrics.** "Original line" means 0.9 × the overall running peak, which is never reset.

| Metric | Definition |
|---|---|
| Reached the original line | The account touched the original line at least once. Identical across stop variants by construction: the path is the same until the first breach, which is at or before the first stop. |
| Stopped at least once / stop-outs per episode | Number of flattens by the stop. |
| Depth past the original line | max(0, d − 10%), with d the episode's maximum drawdown from its overall running peak, max_t(1 − E_t / P_t); weighted mean over episodes. |
| p50 / p90 / p99 | Weighted quantiles of d, computed as `pretrade.system.weighted_quantiles` does: sort, cumulate weights, `searchsorted`. |
| USD lost | Σ w · max(0, capital − final equity), in $M. For an exchange forced exit the final equity is the equity at that exit, as in the as-traded replay. |
| Net PnL | Σ w · (final equity − capital). |
| PnL vs as traded | Σ w · (final − as-traded final). |
| Orders cut | Σ w · (risk-increasing orders cut in part or in full) / Σ w · (risk-increasing orders), as in the ladder. It counts cuts by the gate and refusals while stopped. "Cut by the stop" counts only the latter. |
| Exposure removed | 1 − Σ w · exposure / Σ w · as-traded exposure. Exposure is Σ over minutes of gross notional held through the minute, valued at the minute open (the engine's own `exposure`). |
| Monitor-trimmed notional | Σ w · (gross notional the monitor closed at reviews), in $M. Also shown as a share of Σ w · (as-traded fill-eligible increase notional). A position trimmed, re-added and trimmed again counts each time. |
| Reviews per episode | Reviews actually performed (book held and the account not stopped). Reviews fall at episode start + kΔ, k ≥ 1. |

**Within-mandate interference.** Both replays record, for every minute k of the episode:
* g[k], the gross notional held through minute k (its sum equals the engine's `exposure`; the largest relative discrepancy over all arms and episodes is 1.8 × 10⁻¹³);
* for the as-traded account, its equity e₀[k] and running peak P₀[k] at the minute's last mark (after the minute's orders).

The as-traded account is *above its line at minute k* if e₀[k] > 0.9 P₀[k]. Minutes after an as-traded exchange forced exit count as not above.

| Measure | Definition |
|---|---|
| Removed while as-traded above its line | Σ_k [above₀(k)] · (g₀[k] − g₁[k]), weighted and divided by Σ w · as-traded exposure. Also reported as a share of the exposure removed. Signed: the controlled book exceeds the as-traded book only after an as-traded forced exit or an as-traded initial-margin rejection. |
| Orders cut while as-traded above its line | Cuts arriving in a minute k whose preceding minute k − 1 had the as-traded account above its line (minute 0 counts as above), over all increase orders. |
| Removed before the as-traded first breach | The same sum over the minutes before the as-traded account's first breach. This is the strictest interference measure, and it is zero for every pure stop variant. |
| Removed outside the post-stop period | The same sum over minutes before the controlled account's first stop (the whole episode if it is never stopped). Its complement, "removed after the first stop", is what flattening plus the lock or restart removes. |

**CPPI** (copied from `analysis/cppi.py`; only the horizon H became a parameter).
* σ_book: the EWMA covariance (60-minute half-life, `adjust=False`) of BTC and ETH one-minute log returns of closes, read at the bar that closes at the decision minute.
* Chance that a frozen book reaches the line within H minutes, with zero drift: p = 2Φ(−cushion / (σ_book √H)). The cushion is equity minus the line, and for the gate also minus the order's fee. p = 1 if the cushion is ≤ 0 and p = 0 for a flat book.
* The gate keeps the largest tenth of each increase with p ≤ γ. The monitor, every Δ minutes, keeps the largest tenth of every leg with p ≤ γ and never adds.
* γ = 5% throughout. B1 holds H = 120 and varies Δ. B2 sets H = Δ for both gate and monitor.

## 5. Sanity checks and validation

The replays reproduce the group's numbers (system ladder on the cluster and the local tables of sections 5.1 and 5.3):

| Check | Reproduced | Target |
|---|---|---|
| As traded: reached | 14.928% | 14.93% |
| As traded: mean depth past the line | 2.7202% | 2.72% |
| As traded: p99 max drawdown | 82.248% | 82.2% |
| Stop (LOCK): reached | 14.928% | 14.93% |
| Stop (LOCK): depth | 0.1013% | 0.10% |
| Stop (LOCK): p99 | 11.983% | 12.0% |
| Stop (LOCK): orders cut | 23.534% | 23.5% |
| Stop (LOCK): exposure removed | 49.355% | 49.36% (cluster ladder) |
| CPPI gate + monitor γ 5%, 120 min: reached / orders cut | 8.113% / 25.618% | 8.11% / 25.62% (dev_policies) |
| CPPI monitor only γ 5%, 120 min: reached / orders cut | 10.425% / 20.793% | 10.43% / 20.79% (dev_policies) |
| As traded: USD lost, unweighted | $53.887M | $53.9M (section 5.1) |

**Field-by-field validation against the unmodified engine.** Every `summary()` field of every episode matched the unmodified `Replay`, with zero mismatching values and a largest absolute difference of 0 (`validate_full.txt`, `validate_smoke.txt`):
* full run, 53,701 episodes × 21 fields: as traded, LOCK and CPPI gate + monitor at 120 min (whose base twin uses cppi.py's monitor without the fast path);
* smoke test on 3 shards, 1,312 episodes × 20 fields (run before the bookkeeping edit): additionally CPPI gate + monitor at 5 min, CPPI monitor only at 15 min with H = 15, and CPPI gate only.

## 6. Results (a): lock versus restart

#### A1. Stop variants: protection

| Arm | Stopped at least once | Stop-outs per episode | per stopped episode | Reached the original line | Depth past the original line | Max drawdown p90 | p99 [95% CI] |
|---|---|---|---|---|---|---|---|
| As traded (no stop) | 0.00% [0.00%, 0.00%] | 0.0000 | — | 14.93% | 2.720% [2.625%, 2.817%] | 14.9% | 82.2% [79.7%, 84.6%] |
| LOCK (stop, no new risk to episode end) | 14.89% [14.58%, 15.17%] | 0.1489 | 1.000 | 14.93% | 0.101% [0.097%, 0.106%] | 10.2% | 12.0% [11.9%, 12.1%] |
| RESTART (stop, peak reset, re-armed at once) | 14.89% [14.58%, 15.17%] | 0.2804 | 1.884 | 14.93% | 0.697% [0.662%, 0.729%] | 10.4% | 27.9% [26.7%, 29.0%] |
| COOLOFF_60 | 14.89% [14.58%, 15.17%] | 0.2641 | 1.774 | 14.93% | 0.647% [0.617%, 0.676%] | 10.3% | 26.9% [26.0%, 28.1%] |
| COOLOFF_1440 | 14.89% [14.58%, 15.17%] | 0.2147 | 1.442 | 14.93% | 0.464% [0.445%, 0.483%] | 10.3% | 22.5% [21.8%, 23.3%] |

#### A2. Stop variants: cost and interference

| Arm | USD lost, $M (trader-capped) | Net PnL, $M | PnL vs as traded, $M | Orders cut [95% CI] | Exposure removed [95% CI] | Removed while as-traded above its line (% of as-traded exposure) [95% CI] | ... as share of exposure removed | Orders cut while as-traded above its line |
|---|---|---|---|---|---|---|---|---|
| As traded (no stop) | 50.61 [43.14, 57.43] | +0.54 | +0.00 [+0.00, +0.00] | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% [0.0%, 0.0%] | 0.0% | 0.0% |
| LOCK (stop, no new risk to episode end) | 32.98 [28.29, 37.95] | -0.61 | -1.15 [-14.75, +7.39] | 23.5% [21.9%, 25.2%] | 49.4% [45.3%, 53.1%] | 22.7% [18.4%, 27.7%] | 46.0% | 6.3% |
| RESTART (stop, peak reset, re-armed at once) | 38.66 [32.35, 44.69] | -2.39 | -2.93 [-10.52, +3.49] | 0.0% [0.0%, 0.0%] | 35.0% [28.5%, 40.5%] | 15.1% [11.7%, 19.0%] | 43.3% | 0.0% |
| COOLOFF_60 | 38.47 [32.19, 44.20] | -1.71 | -2.25 [-9.99, +4.03] | 2.3% [1.9%, 2.9%] | 35.4% [28.6%, 41.2%] | 15.2% [11.8%, 19.2%] | 43.1% | 0.3% |
| COOLOFF_1440 | 36.95 [31.15, 42.89] | -0.31 | -0.85 [-9.17, +6.48] | 9.7% [8.9%, 10.7%] | 37.8% [31.5%, 43.4%] | 16.5% [12.7%, 20.7%] | 43.6% | 1.9% |

#### A3. Paired differences against LOCK (trader bootstrap, 200 draws)

| Arm − LOCK | Stopped share | Depth past original line | p99 max drawdown | USD lost, $M | Net PnL, $M | Orders cut | Exposure removed | Removed while as-traded above line |
|---|---|---|---|---|---|---|---|---|
| RESTART (stop, peak reset, re-armed at once) | +0.00% [+0.00%, +0.00%] | +0.595% [+0.560%, +0.626%] | +15.9% [+14.6%, +17.0%] | +5.68 [+3.93, +7.33] | -1.78 [-6.81, +7.67] | -23.5% [-25.2%, -21.9%] | -14.4% [-19.2%, -9.9%] | -7.6% [-13.2%, -3.9%] |
| COOLOFF_60 | +0.00% [+0.00%, +0.00%] | +0.546% [+0.516%, +0.574%] | +14.9% [+14.0%, +16.1%] | +5.48 [+3.71, +7.18] | -1.10 [-6.10, +8.55] | -21.2% [-22.8%, -19.5%] | -14.0% [-18.8%, -9.6%] | -7.5% [-13.2%, -3.7%] |
| COOLOFF_1440 | +0.00% [+0.00%, +0.00%] | +0.363% [+0.344%, +0.383%] | +10.5% [+9.8%, +11.3%] | +3.97 [+2.49, +5.57] | +0.30 [-4.48, +9.20] | -13.8% [-15.1%, -12.5%] | -11.5% [-17.0%, -7.4%] | -6.2% [-12.0%, -2.6%] |

**Supporting figures** (`extra.json`; trader-capped unless stated):

* **Exposure after the first breach.** The 14.89% of episodes that LOCK stops hold 70.6% of all as-traded exposure. Exposure after the first breach is 49.4% of all as-traded exposure, which equals LOCK's exposure removed: LOCK holds nothing after its stop, and the stop falls at the first breach.
* **What the as-traded account does after a breach.** 7,773 episodes reach the line (a raw count). Trader-capped:
  * 92.9% are back above their line at some later minute;
  * 33.6% end the episode above it;
  * the as-traded account ends richer than LOCK in 45.1% of them, and as-traded minus LOCK final equity sums to +$1.15M;
  * the median time above the line after the first breach is 1,923 minutes (an unweighted median).

  22 of these episodes reach the line without a stop. In each, the touch comes only from the fee of an order that leaves the book flat, so there is nothing to flatten; hence 14.89% stopped against 14.93% reached.
* **Re-entry after the stop.** The restarted book holds a fraction of the exposure the as-traded account holds after the stop:

  | Variant | Stopped episodes that take new risk after the stop | Exposure held after the stop, as a share of as-traded |
  |---|---|---|
  | RESTART | 43.6% | 29.1% |
  | COOLOFF_60 | 41.5% | 28.4% |
  | COOLOFF_1440 | 32.2% | 23.4% |

  Most post-stop exposure is the trader's pre-stop positions, which the replay does not reopen.
* **Stop-outs per stopped episode.**

  | Variant | 1 | 2 | 3–5 | 6 or more | Most in one episode |
  |---|---|---|---|---|---|
  | RESTART | 75.2% | 11.5% | 8.6% | 4.7% | 107 |
  | COOLOFF_60 | 76.1% | 11.5% | 8.4% | 4.1% | 121 |
  | COOLOFF_1440 | 80.8% | 10.6% | 6.6% | 2.0% | 58 |

  Each re-armed line sits 10% below the reset peak, so a second stop is at about 81% of the original peak and a third at about 73%.

**Reading.**
* **What the lock adds over a restart is tail protection, paid for in refused orders.**
  * It removes the repeated-stop tail: p99 falls from 27.9% to 12.0%, and depth past the original line from 0.70% to 0.10%.
  * It costs 23.5% of increase orders, and 14.4 points of exposure removed [9.9, 19.2].
  * 7.6 of those 14.4 points [3.9, 13.2] fall while the as-traded account is above its line.
* **A cool-off is a proportional compromise, not a free improvement.**
  * COOLOFF_1440 gives depth 0.46% and p99 22.5% for 9.7% orders cut.
  * COOLOFF_60 is almost identical to RESTART.
* **USD lost** (trader-capped): as traded $50.6M, LOCK $33.0M, RESTART $38.7M, COOLOFF_1440 $37.0M. LOCK saves $5.7M [3.9, 7.3] more than RESTART.
* **Net PnL** differences between the variants are not distinguishable from zero. For example, LOCK minus as traded is −$1.15M [−14.8, +7.4]; the intervals are dominated by a few heavy traders.

## 7. Results (b): the review interval

#### B1. CPPI γ = 5%, stop + lock, horizon H = 120 min, review interval swept

| Arm | Reached [95% CI] | Depth | p99 [95% CI] | USD lost, $M | Exposure removed [95% CI] | Orders cut [95% CI] | Monitor-trimmed notional, $M | ... as share of as-traded increase notional | Reviews per episode | Removed outside the post-stop period | Removed before the as-traded first breach | Removed while as-traded above line |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Stop only (LOCK) | 14.93% [14.61%, 15.22%] | 0.101% | 12.0% [11.9%, 12.1%] | 32.98 | 49.4% [45.3%, 53.1%] | 23.5% [21.9%, 25.2%] | 0.0 | 0.0% | 0.0 | 0.0% | 0.00% | 22.7% |
| CPPI gate only | 13.24% [12.91%, 13.53%] | 0.056% | 11.0% [11.0%, 11.0%] | 32.45 | 49.0% [44.5%, 52.9%] | 26.9% [25.3%, 28.4%] | 0.0 | 0.0% | 0.0 | 1.9% | 0.72% | 22.5% |
| gate + monitor, every 5 min | 1.43% [1.33%, 1.54%] | 0.004% | 10.0% [10.0%, 10.0%] | 31.23 | 50.1% [45.7%, 54.2%] | 24.2% [22.7%, 25.7%] | 778.1 | 8.1% | 977.1 | 47.9% | 5.82% | 24.5% |
| gate + monitor, every 15 min | 2.62% [2.47%, 2.76%] | 0.009% | 10.2% [10.1%, 10.2%] | 31.35 | 50.1% [45.5%, 54.0%] | 24.5% [23.0%, 26.0%] | 709.3 | 7.4% | 311.9 | 44.8% | 5.65% | 24.5% |
| gate + monitor, every 30 min | 3.98% [3.82%, 4.13%] | 0.014% | 10.4% [10.4%, 10.5%] | 31.75 | 50.2% [45.6%, 54.3%] | 24.8% [23.4%, 26.4%] | 637.7 | 6.7% | 147.9 | 36.5% | 5.40% | 24.4% |
| gate + monitor, every 60 min | 6.01% [5.77%, 6.19%] | 0.021% | 10.6% [10.5%, 10.6%] | 31.43 | 49.0% [44.3%, 53.0%] | 25.2% [23.7%, 26.7%] | 532.1 | 5.6% | 69.1 | 27.2% | 4.67% | 23.1% |
| gate + monitor, every 120 min | 8.11% [7.87%, 8.33%] | 0.029% | 10.8% [10.7%, 10.8%] | 31.66 | 49.8% [45.3%, 53.7%] | 25.6% [24.1%, 27.2%] | 433.3 | 4.5% | 31.7 | 17.8% | 3.66% | 23.8% |
| gate + monitor, every 240 min | 10.20% [9.91%, 10.44%] | 0.037% | 10.9% [10.9%, 11.0%] | 31.68 | 49.4% [45.0%, 53.6%] | 26.1% [24.6%, 27.6%] | 301.8 | 3.2% | 14.4 | 10.4% | 2.84% | 23.2% |
| monitor only, every 5 min | 4.40% [4.23%, 4.58%] | 0.039% | 10.8% [10.7%, 10.9%] | 31.66 | 50.4% [46.0%, 54.4%] | 16.0% [14.3%, 17.7%] | 1596.2 | 16.7% | 908.3 | 32.3% | 5.84% | 24.7% |
| monitor only, every 15 min | 5.75% [5.54%, 5.94%] | 0.049% | 11.3% [11.1%, 11.4%] | 31.73 | 50.5% [45.9%, 54.4%] | 17.1% [15.5%, 18.9%] | 1317.8 | 13.8% | 292.1 | 29.6% | 5.68% | 24.7% |
| monitor only, every 30 min | 7.04% [6.81%, 7.27%] | 0.059% | 11.6% [11.4%, 11.8%] | 32.18 | 50.5% [45.9%, 54.7%] | 18.3% [16.6%, 20.2%] | 1103.7 | 11.5% | 139.7 | 25.9% | 5.39% | 24.6% |
| monitor only, every 60 min | 8.71% [8.47%, 8.96%] | 0.067% | 11.8% [11.6%, 11.9%] | 31.82 | 49.3% [44.5%, 53.3%] | 19.7% [18.0%, 21.5%] | 838.6 | 8.8% | 65.8 | 18.9% | 4.61% | 23.3% |
| monitor only, every 120 min | 10.43% [10.13%, 10.69%] | 0.074% | 11.9% [11.7%, 12.0%] | 32.07 | 49.9% [45.4%, 53.9%] | 20.8% [19.1%, 22.6%] | 614.0 | 6.4% | 30.4 | 11.4% | 3.51% | 23.7% |
| monitor only, every 240 min | 12.25% [11.94%, 12.50%] | 0.084% | 12.0% [11.8%, 12.1%] | 32.12 | 49.5% [45.1%, 53.8%] | 22.0% [20.3%, 23.7%] | 390.3 | 4.1% | 13.9 | 7.2% | 2.60% | 23.2% |

#### B2. Horizon matched to the interval (H = review interval)

| Arm | Reached [95% CI] | Depth | p99 [95% CI] | USD lost, $M | Exposure removed [95% CI] | Orders cut [95% CI] | Monitor-trimmed notional, $M | ... as share of as-traded increase notional | Reviews per episode | Removed outside the post-stop period | Removed before the as-traded first breach | Removed while as-traded above line |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gate + monitor, every 5 min, H = 5 | 13.26% [12.93%, 13.54%] | 0.038% | 11.0% [10.9%, 11.0%] | 33.22 | 50.4% [46.0%, 54.6%] | 24.1% [22.4%, 25.7%] | 512.0 | 5.3% | 626.8 | 6.8% | 1.35% | 23.8% |
| gate + monitor, every 15 min, H = 15 | 11.83% [11.52%, 12.09%] | 0.036% | 11.0% [10.9%, 11.0%] | 32.80 | 47.0% [40.1%, 52.1%] | 24.3% [22.6%, 26.0%] | 471.6 | 4.9% | 219.9 | 8.3% | 1.79% | 20.5% |
| gate + monitor, every 30 min, H = 30 | 10.76% [10.48%, 11.00%] | 0.035% | 10.9% [10.8%, 11.0%] | 32.61 | 48.1% [42.8%, 52.2%] | 24.5% [22.9%, 26.1%] | 456.5 | 4.8% | 115.4 | 11.7% | 2.47% | 21.7% |
| gate + monitor, every 60 min, H = 60 | 9.35% [9.08%, 9.58%] | 0.033% | 10.9% [10.8%, 11.0%] | 32.37 | 47.3% [41.6%, 51.7%] | 25.0% [23.5%, 26.6%] | 435.7 | 4.6% | 60.8 | 13.5% | 2.98% | 21.1% |
| gate + monitor, every 120 min, H = 120 | 8.11% [7.87%, 8.33%] | 0.029% | 10.8% [10.7%, 10.8%] | 31.66 | 49.8% [45.3%, 53.7%] | 25.6% [24.1%, 27.2%] | 433.3 | 4.5% | 31.7 | 17.8% | 3.66% | 23.8% |
| gate + monitor, every 240 min, H = 240 | 6.70% [6.48%, 6.91%] | 0.023% | 10.6% [10.6%, 10.7%] | 30.83 | 48.1% [42.9%, 52.1%] | 27.3% [25.9%, 28.8%] | 410.1 | 4.3% | 16.4 | 26.1% | 5.33% | 22.5% |
| monitor only, every 5 min, H = 5 | 13.81% [13.49%, 14.08%] | 0.058% | 11.1% [11.1%, 11.3%] | 33.30 | 50.4% [46.1%, 54.6%] | 22.6% [21.0%, 24.3%] | 546.1 | 5.7% | 624.9 | 3.6% | 1.36% | 23.8% |
| monitor only, every 15 min, H = 15 | 12.86% [12.56%, 13.12%] | 0.062% | 11.3% [11.2%, 11.4%] | 32.88 | 47.1% [40.2%, 52.1%] | 22.1% [20.4%, 23.9%] | 565.5 | 5.9% | 217.6 | 6.1% | 1.80% | 20.5% |
| monitor only, every 30 min, H = 30 | 12.09% [11.79%, 12.37%] | 0.068% | 11.5% [11.4%, 11.7%] | 32.75 | 48.3% [42.9%, 52.3%] | 21.6% [19.9%, 23.5%] | 586.3 | 6.1% | 113.5 | 8.6% | 2.45% | 21.8% |
| monitor only, every 60 min, H = 60 | 11.16% [10.90%, 11.43%] | 0.072% | 11.7% [11.5%, 11.8%] | 32.55 | 47.4% [41.6%, 51.8%] | 21.3% [19.6%, 23.1%] | 607.0 | 6.3% | 59.4 | 10.0% | 2.87% | 21.0% |
| monitor only, every 120 min, H = 120 | 10.43% [10.13%, 10.69%] | 0.074% | 11.9% [11.7%, 12.0%] | 32.07 | 49.9% [45.4%, 53.9%] | 20.8% [19.1%, 22.6%] | 614.0 | 6.4% | 30.4 | 11.4% | 3.51% | 23.7% |
| monitor only, every 240 min, H = 240 | 9.89% [9.60%, 10.13%] | 0.077% | 12.0% [11.8%, 12.1%] | 31.69 | 48.5% [43.3%, 52.6%] | 20.6% [18.9%, 22.4%] | 617.7 | 6.5% | 15.4 | 18.5% | 5.02% | 22.6% |

#### B3. Paired differences against the 120-minute rung (same kind, H = 120)

| Comparison | Reached | Depth | p99 | Exposure removed | Orders cut |
|---|---|---|---|---|---|
| cppi_gm_d5 - cppi_gm_d120 | -6.68% [-6.88%, -6.48%] | -0.024% [-0.026%, -0.023%] | -0.79% [-0.83%, -0.72%] | +0.29% [-0.40%, +0.91%] | -1.42% [-1.60%, -1.25%] |
| cppi_gm_d5_h5 - cppi_gm_d120 | +5.15% [+5.00%, +5.35%] | +0.009% [+0.007%, +0.011%] | +0.16% [+0.09%, +0.22%] | +0.65% [-0.66%, +1.95%] | -1.55% [-1.92%, -1.18%] |
| cppi_gm_d15 - cppi_gm_d120 | -5.49% [-5.68%, -5.30%] | -0.020% [-0.021%, -0.018%] | -0.63% [-0.67%, -0.57%] | +0.36% [-0.18%, +0.86%] | -1.10% [-1.24%, -0.96%] |
| cppi_gm_d15_h15 - cppi_gm_d120 | +3.71% [+3.53%, +3.90%] | +0.007% [+0.006%, +0.009%] | +0.16% [+0.10%, +0.22%] | -2.77% [-8.83%, +0.86%] | -1.35% [-1.69%, -1.00%] |
| cppi_gm_d30 - cppi_gm_d120 | -4.13% [-4.31%, -3.96%] | -0.015% [-0.016%, -0.013%] | -0.38% [-0.42%, -0.32%] | +0.40% [-0.11%, +0.89%] | -0.77% [-0.90%, -0.66%] |
| cppi_gm_d30_h30 - cppi_gm_d120 | +2.64% [+2.48%, +2.81%] | +0.006% [+0.005%, +0.007%] | +0.09% [+0.05%, +0.16%] | -1.64% [-5.11%, +0.60%] | -1.15% [-1.39%, -0.87%] |
| cppi_gm_d60 - cppi_gm_d120 | -2.11% [-2.24%, -1.99%] | -0.008% [-0.008%, -0.007%] | -0.21% [-0.25%, -0.15%] | -0.77% [-2.58%, +0.28%] | -0.45% [-0.56%, -0.36%] |
| cppi_gm_d60_h60 - cppi_gm_d120 | +1.24% [+1.09%, +1.39%] | +0.004% [+0.003%, +0.005%] | +0.10% [+0.05%, +0.17%] | -2.43% [-6.66%, -0.09%] | -0.61% [-0.88%, -0.34%] |
| cppi_gm_d240 - cppi_gm_d120 | +2.09% [+1.98%, +2.20%] | +0.009% [+0.008%, +0.010%] | +0.14% [+0.10%, +0.19%] | -0.38% [-0.88%, +0.04%] | +0.45% [+0.34%, +0.58%] |
| cppi_gm_d240_h240 - cppi_gm_d120 | -1.41% [-1.54%, -1.26%] | -0.005% [-0.007%, -0.004%] | -0.16% [-0.21%, -0.10%] | -1.67% [-5.12%, +0.38%] | +1.67% [+1.48%, +1.84%] |
| cppi_mon_d5 - cppi_mon_d120 | -6.02% [-6.24%, -5.79%] | -0.035% [-0.039%, -0.032%] | -1.07% [-1.17%, -0.92%] | +0.51% [-0.17%, +1.17%] | -4.81% [-5.24%, -4.41%] |
| cppi_mon_d5_h5 - cppi_mon_d120 | +3.38% [+3.21%, +3.57%] | -0.016% [-0.019%, -0.013%] | -0.73% [-0.82%, -0.58%] | +0.58% [-0.80%, +1.88%] | +1.83% [+1.60%, +2.09%] |
| cppi_mon_d15 - cppi_mon_d120 | -4.68% [-4.84%, -4.48%] | -0.025% [-0.028%, -0.022%] | -0.60% [-0.71%, -0.48%] | +0.63% [+0.05%, +1.12%] | -3.72% [-4.11%, -3.41%] |
| cppi_mon_d15_h15 - cppi_mon_d120 | +2.43% [+2.28%, +2.60%] | -0.011% [-0.014%, -0.009%] | -0.55% [-0.66%, -0.43%] | -2.80% [-8.92%, +0.88%] | +1.31% [+1.11%, +1.57%] |
| cppi_mon_d30 - cppi_mon_d120 | -3.39% [-3.55%, -3.23%] | -0.015% [-0.018%, -0.013%] | -0.29% [-0.38%, -0.14%] | +0.63% [+0.05%, +1.06%] | -2.51% [-2.81%, -2.26%] |
| cppi_mon_d30_h30 - cppi_mon_d120 | +1.67% [+1.53%, +1.83%] | -0.006% [-0.009%, -0.004%] | -0.35% [-0.47%, -0.24%] | -1.61% [-5.03%, +0.75%] | +0.85% [+0.63%, +1.07%] |
| cppi_mon_d60 - cppi_mon_d120 | -1.72% [-1.85%, -1.59%] | -0.007% [-0.009%, -0.006%] | -0.11% [-0.19%, -0.01%] | -0.59% [-2.38%, +0.49%] | -1.13% [-1.27%, -0.98%] |
| cppi_mon_d60_h60 - cppi_mon_d120 | +0.74% [+0.59%, +0.87%] | -0.002% [-0.004%, -0.001%] | -0.19% [-0.28%, -0.09%] | -2.48% [-6.74%, -0.18%] | +0.54% [+0.32%, +0.78%] |
| cppi_mon_d240 - cppi_mon_d120 | +1.82% [+1.71%, +1.94%] | +0.010% [+0.008%, +0.012%] | +0.10% [+0.04%, +0.17%] | -0.32% [-0.85%, +0.10%] | +1.16% [+1.00%, +1.33%] |
| cppi_mon_d240_h240 - cppi_mon_d120 | -0.54% [-0.67%, -0.39%] | +0.003% [+0.002%, +0.005%] | +0.10% [+0.03%, +0.19%] | -1.37% [-4.89%, +0.61%] | -0.19% [-0.36%, -0.03%] |

#### B4. Monitor value over the stop alone and over the gate alone

| Comparison | Reached | Depth | p99 | Exposure removed | Orders cut | USD lost, $M |
|---|---|---|---|---|---|---|
| cppi_gate - lock | -1.69% [-1.80%, -1.59%] | -0.045% [-0.050%, -0.041%] | -0.95% [-1.07%, -0.84%] | -0.34% [-0.92%, +0.23%] | +3.35% [+3.00%, +3.71%] | -0.53 [-0.87, -0.21] |
| cppi_mon_d5 - lock | -10.52% [-10.80%, -10.26%] | -0.063% [-0.066%, -0.059%] | -1.18% [-1.30%, -1.05%] | +1.02% [-0.19%, +2.19%] | -7.55% [-8.09%, -7.08%] | -1.32 [-2.25, -0.48] |
| cppi_mon_d15 - lock | -9.18% [-9.41%, -8.93%] | -0.053% [-0.056%, -0.049%] | -0.71% [-0.84%, -0.60%] | +1.14% [+0.02%, +2.15%] | -6.46% [-6.97%, -6.07%] | -1.25 [-2.19, -0.35] |
| cppi_mon_d30 - lock | -7.89% [-8.10%, -7.67%] | -0.043% [-0.046%, -0.040%] | -0.40% [-0.50%, -0.23%] | +1.13% [-0.13%, +2.41%] | -5.25% [-5.65%, -4.89%] | -0.80 [-1.93, +0.60] |
| cppi_mon_d60 - lock | -6.22% [-6.42%, -6.01%] | -0.035% [-0.037%, -0.033%] | -0.22% [-0.33%, -0.09%] | -0.09% [-1.71%, +1.52%] | -3.87% [-4.21%, -3.62%] | -1.17 [-2.00, -0.50] |
| cppi_mon_d120 - lock | -4.50% [-4.68%, -4.33%] | -0.027% [-0.030%, -0.025%] | -0.11% [-0.21%, -0.03%] | +0.51% [-0.82%, +1.73%] | -2.74% [-3.05%, -2.51%] | -0.91 [-1.63, -0.37] |
| cppi_mon_d240 - lock | -2.68% [-2.83%, -2.53%] | -0.017% [-0.019%, -0.016%] | -0.01% [-0.07%, +0.05%] | +0.19% [-1.15%, +1.32%] | -1.58% [-1.83%, -1.38%] | -0.87 [-1.54, -0.35] |
| cppi_gm_d5 - cppi_gate | -11.80% [-12.09%, -11.51%] | -0.052% [-0.054%, -0.050%] | -1.02% [-1.04%, -0.99%] | +1.05% [-0.14%, +2.24%] | -2.68% [-3.00%, -2.39%] | -1.22 [-2.04, -0.51] |
| cppi_gm_d15 - cppi_gate | -10.62% [-10.90%, -10.32%] | -0.047% [-0.049%, -0.045%] | -0.85% [-0.89%, -0.81%] | +1.11% [+0.09%, +2.15%] | -2.37% [-2.65%, -2.12%] | -1.11 [-2.00, -0.29] |
| cppi_gm_d30 - cppi_gate | -9.25% [-9.52%, -9.01%] | -0.042% [-0.044%, -0.040%] | -0.61% [-0.64%, -0.57%] | +1.15% [-0.07%, +2.42%] | -2.04% [-2.29%, -1.80%] | -0.71 [-1.71, +0.72] |
| cppi_gm_d60 - cppi_gate | -7.23% [-7.46%, -7.02%] | -0.035% [-0.037%, -0.034%] | -0.44% [-0.48%, -0.39%] | -0.02% [-1.73%, +1.58%] | -1.72% [-1.95%, -1.50%] | -1.03 [-1.81, -0.39] |
| cppi_gm_d120 - cppi_gate | -5.12% [-5.32%, -4.97%] | -0.027% [-0.029%, -0.026%] | -0.23% [-0.29%, -0.19%] | +0.75% [-0.43%, +1.82%] | -1.27% [-1.47%, -1.09%] | -0.79 [-1.46, -0.34] |
| cppi_gm_d240 - cppi_gate | -3.04% [-3.21%, -2.88%] | -0.019% [-0.020%, -0.018%] | -0.09% [-0.16%, -0.04%] | +0.37% [-0.94%, +1.31%] | -0.82% [-0.95%, -0.69%] | -0.77 [-1.42, -0.35] |

#### B5. The lock inside the CPPI rungs (120-minute reviews, H = 120)

| Arm | Stopped | Stop-outs per episode | Reached | Depth past original line | p99 | USD lost, $M | Orders cut | Exposure removed | Removed after the first stop | Removed while as-traded above line |
|---|---|---|---|---|---|---|---|---|---|---|
| Stop, LOCK | 14.89% | 0.1489 | 14.93% | 0.101% [0.097%, 0.106%] | 12.0% [11.9%, 12.1%] | 32.98 | 23.5% [21.9%, 25.2%] | 49.4% [45.3%, 53.1%] | 49.4% | 22.7% |
| Stop, RESTART | 14.89% | 0.2804 | 14.93% | 0.697% [0.662%, 0.729%] | 27.9% [26.7%, 29.0%] | 38.66 | 0.0% [0.0%, 0.0%] | 35.0% [28.5%, 40.5%] | 35.0% | 15.1% |
| CPPI gate+monitor, LOCK | 8.04% | 0.0804 | 8.11% | 0.029% [0.027%, 0.030%] | 10.8% [10.7%, 10.8%] | 31.66 | 25.6% [24.1%, 27.2%] | 49.8% [45.3%, 53.7%] | 32.0% | 23.8% |
| CPPI gate+monitor, RESTART | 8.04% | 0.0995 | 8.11% | 0.200% [0.187%, 0.210%] | 17.1% [16.6%, 17.4%] | 34.66 | 19.4% [17.9%, 20.8%] | 42.3% [37.7%, 45.9%] | 24.5% | 20.4% |
| CPPI monitor, LOCK | 10.35% | 0.1035 | 10.43% | 0.074% [0.069%, 0.079%] | 11.9% [11.7%, 12.0%] | 32.07 | 20.8% [19.1%, 22.6%] | 49.9% [45.4%, 53.9%] | 38.4% | 23.7% |
| CPPI monitor, RESTART | 10.35% | 0.1875 | 10.43% | 0.526% [0.493%, 0.552%] | 24.2% [23.0%, 25.1%] | 36.57 | 0.0% [0.0%, 0.0%] | 40.2% [35.5%, 44.5%] | 28.8% | 19.5% |

| Difference | Depth | p99 | USD lost, $M | Orders cut | Exposure removed |
|---|---|---|---|---|---|
| restart - lock | +0.595% [+0.560%, +0.626%] | +15.9% [+14.6%, +17.0%] | +5.68 [+3.93, +7.33] | -23.5% [-25.2%, -21.9%] | -14.4% [-19.2%, -9.9%] |
| cppi_gm_d120_restart - cppi_gm_d120 | +0.171% [+0.160%, +0.180%] | +6.3% [+5.8%, +6.6%] | +3.00 [+1.60, +4.27] | -6.2% [-7.0%, -5.6%] | -7.4% [-10.2%, -4.9%] |
| cppi_mon_d120_restart - cppi_mon_d120 | +0.452% [+0.420%, +0.478%] | +12.3% [+11.1%, +13.2%] | +4.49 [+2.94, +5.85] | -20.8% [-22.6%, -19.1%] | -9.6% [-12.2%, -6.9%] |

#### B6. Share of each rung's effect that is the lock: (RESTART-twin − LOCK) over (as traded − LOCK) for protection, (LOCK − twin) over LOCK for cost; trader bootstrap

| LOCK rung vs twin | Depth past line | p99 drawdown | USD lost | Exposure removed | Removed while as-traded above line | Orders cut |
|---|---|---|---|---|---|---|
| lock vs restart | 23% [22%, 24%] | 23% [21%, 24%] | 32% [25%, 39%] | 29% [20%, 39%] | 33% [18%, 51%] | 100% [100%, 100%] |
| cppi_gm_d120 vs cppi_gm_d120_restart | 6% [6%, 7%] | 9% [8%, 9%] | 16% [9%, 21%] | 15% [10%, 21%] | 14% [5%, 24%] | 24% [22%, 27%] |
| cppi_mon_d120 vs cppi_mon_d120_restart | 17% [16%, 18%] | 18% [16%, 19%] | 24% [18%, 29%] | 19% [14%, 25%] | 18% [9%, 26%] | 100% [100%, 100%] |
| lock vs cooloff_1440 | 14% [13%, 14%] | 15% [14%, 16%] | 23% [15%, 29%] | 23% [15%, 34%] | 27% [12%, 46%] | 59% [56%, 61%] |
| lock vs cooloff_60 | 21% [20%, 22%] | 21% [20%, 23%] | 31% [24%, 38%] | 28% [19%, 38%] | 33% [17%, 50%] | 90% [88%, 92%] |

**Reading.**
* **Gate only.** The CPPI gate alone (no monitor) removes 1.7 points of reach against the stop alone, for +3.4 points of orders cut.
* **Monitor every 120 minutes.**
  * Added to the gate, it removes a further 5.1 points of reach and *lowers* orders cut by 1.3 points, because fewer accounts get locked.
  * On its own over the stop, it removes 4.5 points of reach and lowers orders cut by 2.7 points.
* **Every halving of the interval at H = 120 helps.**
  * gate + monitor, reach: 10.2 → 8.1 → 6.0 → 4.0 → 2.6 → 1.4% (240 → 5 min).
  * monitor only, reach: 12.25 → 10.4 → 8.7 → 7.0 → 5.75 → 4.4%.

  Depth and p99 shrink with it but are already near the line: p99 is 10.0–10.9% for gate + monitor.
* **Where the cost goes.**
  * Total exposure removed and within-mandate removal are flat across intervals.
  * The removal moves from the post-stop period into pre-emptive trims. "Removed outside the post-stop period" goes from 10.4% at 240 minutes to 47.9% at 5 minutes (gate + monitor).
  * Removal before the as-traded account ever breached rises from 2.8% to 5.8%.
  * Monitor-trimmed notional rises from 3.2% to 8.1% of increase notional (monitor only: 4.1% to 16.7%).
* **With H = Δ the ranking reverses.** A 5-minute review with a 5-minute horizon is nearly inert, while a 240-minute review with a 240-minute horizon does better than 120/120. The effective control is the cushion multiplier 1 / (1.96 σ √H): H = 120 allows about 1/√24 ≈ 0.2 times the book that H = 5 allows. Frequency then decides how closely that multiplier is enforced.
* **The lock inside the CPPI rungs matters less where the rung acts earlier.**

  | Rung | Lock's share of depth / p99 reduction | Lock's share of orders cut | Lock's share of exposure removed |
  |---|---|---|---|
  | CPPI gate + monitor | 6% / 9% | 24% | 15% |
  | CPPI monitor only | 17% / 18% | 100% | 19% |
  | Stop only | 23% / 23% | 100% | 29% |

  The orders the monitor-only rung cuts are all refusals after its stop, so they disappear without the lock.

## 8. What the result decides

1. **How much of the reported protection is the lock?**
   * None of the reach rate, at any rung.
   * About a quarter of the stop's reduction in depth and p99 drawdown (23%). The flatten does the rest.
   * Less in the CPPI rungs (6–18%).
2. **How much of the reported cost is the lock?**
   * All of the stop-only and monitor-only rungs' orders cut, and about a quarter of the gate + monitor's (24%).
   * About 15–29% of exposure removed.
3. **The ladder's "exposure removed ≈ 49% on every rung" is not a cost of the lock or of any gate.** It is mostly the as-traded exposure after the first breach, in long-held positions that any flatten removes. It should not be used to rank rungs. Better costs are:
   * orders cut by the stop versus by the gate;
   * forced-trim notional;
   * removal before the as-traded first breach;
   * removal while the as-traded account is above its line.
4. **Keeping the lock is a choice of tail over interference.** With a running-peak mandate, re-arming after a stop lets a trader lose about 10% of the reset peak per cycle (p99 27.9%). The lock prevents that, but 46% of what it removes, and 27% of the orders it refuses, fall while the as-traded account is back inside its mandate. A cool-off of a day recovers 34–39% of the lock's extra protection (p99 / depth) at 41% of its order cost. A cumulative episode budget (the stop line never resets) is the untested alternative that would remove the repeated-stop tail without refusing orders.
5. **The monitor's value is mostly re-check frequency, provided the test is conservative.** At a fixed 120-minute, 95% cushion test, reach falls from 8.1% (2-hourly) to 1.4% (every 5 minutes). Re-checking every 5 minutes with a 5-minute test does nothing.
   * The extra protection is in line touches. Depth and p99 are already near the line once the stop is in place, and USD lost does not fall significantly.
   * The extra cost is forced trading: more trimmed notional and more pre-breach removal. On this half-year, frequent trims also lowered net PnL.
   * This is CPPI deleveraging. It needs no forecast, so for this mechanism a learned model is not what matters.

## 9. Caveats

* **No trader reaction.** Refused orders vanish and the trader's later orders are replayed as recorded. Under RESTART and COOLOFF, the trader's post-stop adds are admitted as if the stop had not happened, while the flattened legs are not reopened. A real trader who was stopped (or locked) would behave differently. The lock-versus-restart difference holds only under that assumption.
* **RESTART's definition matters.** The peak resets to equity after the stop, so each re-armed line allows another 10% loss of the reset peak. Other restarts give different tails: keeping the original peak, or one cumulative budget per episode, were not run. Cool-offs are counted from the stop within the episode, and an episode can end (24 hours flat) before a 1,440-minute cool-off runs out.
* **"Above its line" is minute by minute.** It counts any minute at which the as-traded equity is above 0.9 × its running peak, so it includes brief returns just above the line. It does not mean the account would stay inside the mandate. "Ends the episode above its line" (33.6%) is the stricter figure.
* **Declared capital** (the account's usual peak position) is the harm unit; results in posted-collateral units would differ.
* **Direction.** PnL and USD figures carry H2 2024's direction (BTC about +50%). Their intervals are wide and driven by a few heavy traders. The −$1.8M PnL cost of 5-minute reviews may be a whipsaw cost (trimming into falls that then reverted) specific to this period.
* **CPPI.** γ is a raw zero-drift Gaussian chance, not calibrated. γ = 5% per check at H = Δ is not the same risk tolerance per unit time as at H = 120, so B2 tests whether frequency alone helps; it does not compare equal-risk policies.
* **Interval scope.** The bootstrap resamples traders over one fixed price path; the intervals do not cover other market regimes. Development data only, one half-year.
* **Review timing.** The review schedule is anchored on each episode's start (start + kΔ), not on the clock.

## 10. Files

All in `experiments/lock_and_cadence/`:

* `engine.py`: the `Tracked(Replay)` subclass (per-minute records, stop variants) and the CPPI gate and monitor with H as a parameter.
* `run_arms.py`: replays all arms on all shards; writes `parts/arms-<shard>.parquet` (one row per episode and arm), `parts/time-<shard>.json` and `parts/manifest.json`. Command: `python -B run_arms.py parts --workers 2`.
* `validate.py`: field-by-field comparison with the unmodified engine. Outputs are `validate_full.txt` and `validate_smoke.txt`.
* `summarize.py`: trader-capped metrics, the trader bootstrap and the tables. Command: `python -B summarize.py parts summary`; writes `summary.json`, `summary.md` and `summarize.log` (sanity checks).
* `extra.py`: stop-count distribution and re-entry figures; writes `extra.json`.
* `smoke/`: the 3-shard smoke test with extra base-engine twins.

## 11. Verification (independent adversarial check, 2026-10-22)

**Verdict: the headline numbers are confirmed.** I found no accounting, look-ahead, weighting or comparability bug, so there is no `_fixed.py`. The notes below qualify how some numbers should be read. Verification scripts and outputs are in `verify/`.

**What was checked**
* I read every line of `engine.py`, `run_arms.py`, `summarize.py`, `extra.py` and `validate.py` against `pretrade/fast_replay.py`. Checked points:
  * the RESTART and COOLOFF state: peak reset after the flatten fees, `stopped_ms` cleared or kept, re-arm at `t >= stop + m`, no line check while the book is flat in the cool-off;
  * the overall (never reset) peak in both `_observe` paths, including the flatten mark;
  * the per-minute records: `g` at the stop, maintenance and event minutes; `pk` recorded before `_observe`;
  * the flat-review skip, the `above`/`above_prev` pairing, the trader-cap weights (n counted over all development episodes of the account), the bootstrap and the quantile rule.
* `fast_replay.py` (md5 8ce9e114…, unchanged since the run) differs from the pre-run version only in `liquidated_notional` bookkeeping (commit ed81f87). It changes no accounting.
* The CPPI covariance is read at the bar closing at the decision minute, so there is no look-ahead. Fills go in at the next minute boundary after the source order. The monitor trims at the same minute-open price at which it checks, which is the engine's own convention for the stop.

**Independent recomputation 1 (from `parts/`, own code, `verify/recompute_from_parts.py`)**

Every point estimate below matches:
* reached 14.93%;
* depth: as traded 2.720%, LOCK 0.101%, RESTART 0.697%, COOLOFF_60 0.647%, COOLOFF_1440 0.464%;
* p99: 82.2%, 12.0%, 27.9%, 26.9%, 22.5% (same order);
* USD lost: $50.61M as traded, $32.98M LOCK, $38.66M RESTART;
* removed while as traded is above its line: 22.7% of as-traded exposure, 46.0% of LOCK's removal;
* CPPI gate + monitor reached: 1.43% at 5 minutes, 8.11% at 120, 10.20% at 240; with H = Δ, 13.26% (Δ = 5) and 6.70% (Δ = 240);
* monitor-trimmed share: 8.1% and 4.5%.

RESTART keeps 77.3% of the stop's depth reduction and 77.3% of its p99 reduction, but only 67.8% of its reduction in USD lost. Bootstrap with a different seed (12345):
* gate + monitor, 5 vs 120 minutes: USD lost −$0.43M [−0.90, +0.13]; net PnL −$1.78M [−3.3, −0.8];
* RESTART − LOCK, USD lost: +$5.68M [+3.87, +7.81].

**Independent recomputation 2 (fresh replays, `verify/independent_replay.py`)**

This re-implementation imports nothing from `engine.py` or `run_arms.py`:
* the unmodified `Replay`, with a logging hook on `_observe`;
* my own RESTART and COOLOFF subclass;
* per-minute gross, equity and peak rebuilt from the observation log;
* `cppi.py`'s own gate and monitor (H = 120) for the 5- and 120-minute arms.

I replayed 12 random shards (seed 7: 00006, 00024, 00031, 00032, 00058, 00061, 00068, 00079, 00086, 00089, 00091, 00094; 6,063 episodes) with 2 workers. The arms were as traded, LOCK, RESTART, COOLOFF_60, COOLOFF_1440, CPPI gate + monitor at 5 and 120 minutes, CPPI monitor only at 5 minutes, and CPPI gate + monitor with RESTART. Against `parts/`, per episode, the following fields show 0 mismatches in 6,063 × 9 arm-episodes:
* reached, maximum drawdown from the overall peak, final equity, exposure;
* removed-within-line;
* stop-outs, orders cut, increases, monitor-trimmed notional;
* ends above the line.

This also validates the copied CPPI gate and the monitor's fast path at 5 minutes against `cppi.py` itself; the builder's full-run twin covered only 120 minutes.

**Qualifications (no change to the numbers)**

1. **"Keeps 77% of the tail protection" is measured against the as-traded tail.**
   * In mandate terms, RESTART leaves 6.9× LOCK's depth past the line (0.70% vs 0.10%) and 2.3× its p99 (27.9% vs 12.0%).
   * In 9.5% of stopped episodes (trader-capped), RESTART's maximum drawdown is *worse* than as traded: the account shrinks at each stop while the recorded orders keep their size. The top RESTART episodes (67–107 stop-outs) reach 99–100% drawdown, against 86–97% as traded.
   * "Cuts no orders" refers to the policy only. Under RESTART, the exchange's initial-margin check rejects 1.56% of increase orders (trader-capped), against 0.53% as traded and 0.22% under LOCK.
2. **The 46% within-line interference depends on the definition.** I recomputed it on all 53,701 episodes with independent code: 46.0% [38.1, 55.7] of LOCK's removal. Under stricter readings of "back inside the mandate" the share is:

   | Reading | Share of LOCK's removal |
   |---|---|
   | as traded at most 5% below its running peak | 24.6% [17.7, 32.5] |
   | above the line at that minute and at every later minute of the episode | 12.7% [5.3, 26.4] |
   | above the line, in episodes that end above it | 26.5% [15.4, 39.0] |

   For RESTART the corresponding shares are 43.3% / 21.0% / 6.6% / 22.7%. About half of the 46% falls while the as-traded account sits 5–10% below its peak. The positions held then are mostly the ones that breached. "Interference inside the mandate is large" should be read with that in mind. (`verify/interference_robustness.py`, `.log`)
3. **The wording on the monitor is inconsistent between sections.** Section 2 says the value is "how often it enforces a conservative cushion, not how often it looks". Section 8.5 says "mostly re-check frequency, provided the test is conservative". B1 and B2 show the effect is an interaction of horizon H and interval Δ:
   * 120/120: 8.1%;
   * 5/120: 1.4%;
   * 240/240: 6.7%;
   * 5/5: 13.3%.

   Neither factor is "mostly" responsible on its own. Per-check γ is also not a constant risk per unit time across Δ (already a caveat).
4. **"Exposure after the first breach equals LOCK's removal" is not a separate check.** `extra.py` computes it from the LOCK arm, so the equality holds by construction.
5. **Two denominators differ slightly.** "Ends the episode above the line" (33.6%) is computed over the 7,773 as-traded reaching episodes, not the 7,751 LOCK stops. The difference is negligible.
