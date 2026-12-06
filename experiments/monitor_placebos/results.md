# Monitor placebos: does the CPPI monitor contain anything a trim-to-size rule does not?

Development period only (episodes starting 2024-07-01 to 2024-12-31 and ending by 2025-01-01 00:00):
53,701 episodes, 29,672 traders. Every number is trader-capped (each trader counts at most 10 episodes)
unless a row says otherwise. Intervals are 95% trader-bootstrap intervals (whole traders resampled,
200 draws, seed 0; every arm and every interpolation is recomputed inside each draw, so differences are paired).

## 1. Question

The briefing's monitor (closed-form CPPI chance of touching the 10% running-peak line within 120 minutes,
reviewed every 120 minutes, trimming the held book to the largest tenth whose chance is ≤ γ) roughly
halves line reaches on top of the stop. Is that because it knows *when and where* to trim, or would any
trim of similar size do the same? Concretely:

1. At matched interference, does the CPPI monitor reach the line less than (a) a constant trim of every
   leg at every review, (b) a trim to a size cap in declared capital, (e) random trims at the CPPI's own
   trim rate and trim sizes?
2. Does an event-triggered CPPI (check every 5 minutes, act only when the chance exceeds γ) beat a
   fixed-cadence CPPI with the same number of reviews?

## 2. Answer in brief

- **Yes, the CPPI monitor knows where to act, and none of the specified placebos does.** At 120-minute reviews,
  88% of its acted reviews, and 90% of the notional it sells, fall in the 14.9% of episodes that reach the line
  under the stop alone. The rate- and size-matched random trim puts 47% of its acted reviews and 54% of its sold
  notional there. A 1× size cap puts 52% and 74% there.
- **Whether that makes it better "at matched interference" depends on the unit of interference.** At γ = 5%,
  against the placebo family interpolated to the CPPI's own level:
  - Per acted review, per share of the episode's own notional, and per unit of exposure-time removed, the CPPI
    reaches the line 0.9 to 4.3 points less than constant trim, size only and random trim (size only on
    exposure removed is the one interval crossing zero). At γ = 1% the margins are larger (2.1 to 6.4 points).
    At γ = 20%, on acted reviews and share sold, they shrink to 0.1 to 0.3 points and size only edges ahead on
    share sold. The CPPI γ = 20% still removes less exposure than the stop alone.
  - Per dollar sold, measured in declared capital, it is worse than blanket trimming. Constant trim at the same
    notional sold reaches the line 2.9 points less [2.6, 3.1], and random trim 2.4 points less [2.2, 2.6]. The
    CPPI acts late and on large books (1.9× capital at an acted review, against 0.7× for random). Blanket trims
    shave small books early, and the shaved exposure stays off for the rest of the episode. The same property
    shows up elsewhere. At about the CPPI's reach rate, keep-0.99 trimming and 2× random remove 58% and 60% of
    exposure-time against 50%, and lower mean return (−0.04% and −0.06% against +0.01%).
- **Size-only trimming is beaten on every unit at γ = 1% and 5%** except exposure removed at γ = 5%, where the
  size-only curve is not monotone and the interval spans zero.
- **Most of the targeting comes from the cushion, not from volatility.** An added control that keeps gross ≤ M ×
  (equity − line), with no volatility estimate, targets as well: 91% of its acted reviews fall in stop-reaching
  episodes. The CPPI's volatility scaling adds about 1.5 points of reach rate at equal acted reviews or equal
  notional sold in capital units, and nothing at equal share of notional (γ = 5%, 120 minutes).
- **Event triggering beats fixed cadence at an equal number of reviews by a wide margin.** The 5-minute-check CPPI
  acts 2.5 times per episode at γ = 5%. A fixed cadence with 2.5 scheduled reviews per episode (T = 1,124 minutes)
  reaches the line in 14.5% of episodes, against 4.4% for the event monitor: −10.1 points [−10.4, −9.8]. p99
  drawdown is 1.2 points lower [−1.3, −1.1]. The same holds at γ = 1% (−11.0) and γ = 20% (−8.3).
- **That win is a cadence effect, which only the event design makes affordable.** Its free 5-minute checks find
  nothing 99.7% of the time. The fixed-cadence grid shows the same lever: γ = 5% at 120 → 60 → 30 → 15 minutes
  gives 10.4 → 8.7 → 7.0 → 5.75% reached.
- **The event monitor is not free.** It sells 3.3× the notional of the 120-minute monitor (1.22 against 0.37×
  capital per episode) and costs 0.08 points of mean return, while leaving exposure removed unchanged
  (+0.5 points, n.s.).
- **The CPPI is not interchangeable with other rules even at 5-minute checks.** A vol-free cushion rule
  checked every 5 minutes sells the same notional as the event CPPI γ = 5% (1.23 against 1.22× capital) and
  still reaches the line 2.0 points more [1.8, 2.1]. A 1× size cap checked every 5 minutes reaches 8.3%,
  against 4.4%, while selling 1.5× as much. With frequent checks the volatility term matters more than at
  120 minutes.

## 3. Setup, definitions and every assumption

**Data and engine.** The group's 107 development shards and `scripts/pretrade/fast_replay.Replay`
unchanged: one cross-margin account per episode holding the declared capital; fills at the Binance
minute open; fee 5 bp on every fill, trim and stop; Binance funding; initial margin 1%, maintenance
0.5%; recorded GMX liquidations replayed as full closes of the leg; recorded reductions take their
recorded fraction of whatever the replay still holds; risk-increasing orders are replayed as recorded
(there is **no gate in any arm**), except that after the stop fires every later increase is refused
until the episode's recorded end (the lock). Prices are read from the klines with
`open_time` in [2024-06-29, 2025-01-01); funding settlements are read only inside the same window
(`DevPrices` in `run_arms.py` copies `MinutePrices.__init__` but filters funding by time instead of
reading every year; the window slices are identical, only the order of the BTC and ETH settlement at
the same minute differs, which does not change any result at the reported precision; the sanity
baselines below reproduce exactly). Nothing from 2025 or later is read.

**Every arm keeps the stop and the lock.** Arms differ only in the monitor. A *review* happens at
episode start + j·T minutes (j ≥ 1), at the minute open, after that minute's funding settlement, mark,
maintenance check and line check, and before that minute's orders; it happens only while the book is
held and the stop has not fired (the engine's `reviews` counter). The review returns a kept fraction
k ≤ 1 and every leg is cut to k of its quantity at the minute open, paying the 5 bp fee. A review with
k < 1 is an *acted review*.

| Arm | Exact rule at each review | Cadence |
|---|---|---|
| Stop + lock only | no review | — |
| (a) Constant trim, keep q | k = q, q ∈ {0.9, 0.8, 0.7, 0.5}; **added** q ∈ {0.99, 0.97, 0.95} to cover the low-interference end | 120 min |
| (b) Size only, m | k = largest tenth with k · gross ≤ m · declared capital (k = 1 if already within), m ∈ {1, 2}; **added** m ∈ {0.5, 1.5, 3} | 120 min |
| (c) CPPI monitor, γ | k = largest tenth with 2Φ(−c / (σ_book √120)) ≤ γ, where c = equity − 0.9 · max(peak, equity), σ_book² = b′Σb for the net BTC/ETH notional b of the kept book and Σ the EWMA (60-minute half-life) covariance of one-minute log returns known at the close of the previous minute; k = 0 if no tenth qualifies. Code copied from `analysis/cppi.py`. γ ∈ {1, 5, 20}% | 120 min |
| (d) Event-triggered CPPI, γ | the same rule checked every 5 minutes; it acts only when the full book's chance exceeds γ, because k = 1 whenever the full book qualifies. It is therefore exactly the CPPI monitor at T = 5; what differs is the count: its "reviews" are its **acted** checks | 5 min |
| (d) Fixed-cadence CPPI, γ, T | the CPPI rule at T ∈ {15, 30, 60, 120, 240, 480, 960, 1440, 2880} (γ = 5%) and {120, 480, 1440, 2880, 5760} (γ = 1%, 20%), plus T* per γ chosen so its scheduled reviews of a held book per episode equal the event monitor's acted reviews per episode | T |
| (e) Random trim, x× | with probability x · p trim to a tenth drawn from the CPPI γ = 5% monitor's acted-review distribution; p = 1.478% of reviews (trader-capped acted / reviews of the 120-minute γ = 5% monitor; the pooled, unweighted rate is 1.475%). 20 seeds at 1×, 5 seeds each at 2×, 4×, 8× | 120 min |
| Vol-free cushion, M (**added control**, not in the brief) | k = largest tenth with k · gross ≤ M · max(c, 0), M ∈ {100, 70, 50, 35, 20}: the CPPI's trigger (distance to the line) without any volatility estimate | 120 min |

Distribution of the kept tenth over the CPPI γ = 5% monitor's acted reviews (trader-capped), used by the random
placebo: keep 0.0: 1.2%, 0.1: 2.6%, 0.2: 4.3%, 0.3: 6.4%, 0.4: 8.2%, 0.5: 10.3%, 0.6: 12.5%, 0.7: 15.0%,
0.8: 18.5%, 0.9: 21.0%. Random draws use `numpy.random.default_rng([seed, crc32(account), episode, crc32(arm key)])`.

**Outcomes.** *Reached*: equity touched 90% of its running peak at a minute mark (with the stop this is
also when the book is flattened). *Depth*: mean of max(max drawdown − 10%, 0). *p99*: trader-capped 99th
percentile of the episode's maximum drawdown from its running peak.

**Interference measures** (the brief asks for exposure removed, orders cut and monitor-trimmed notional;
the last is reported in three normalisations because they disagree, and two measures are added):

| Measure | Definition |
|---|---|
| Exposure removed | 1 − Σ w·exposure / Σ w·exposure as traded; exposure = gross notional × minutes held (the briefing's definition; it is dominated by the post-stop lock, 49.4% for the stop alone, and by large, long-held books) |
| Orders cut | Σ w·(increase orders cut) / Σ w·(increase orders). With no gate, every cut order is a lock refusal after a stop, so for a monitor this is a by-product of how many stops it avoids, not something the monitor itself does |
| Acted reviews / episode | trader-capped mean count of acted reviews (added; the random placebo is matched on it by construction) |
| Sold by monitor, share | mean over episodes of (notional the monitor sold) / (the episode's as-traded increase notional) |
| Sold by monitor, × capital | mean over episodes of (notional the monitor sold) / declared capital |
| Sold by monitor + stop, × capital | the same with the notional the stop flattened added (added: a trim that prevents a stop replaces the stop's sale) |

The pooled share Σ w·sold / Σ w·increase notional is in `tables.md`.

**Matched-interference comparison.** For each placebo family the arms, with the stop-only arm as the
family's zero-interference end, are sorted by the interference measure and linearly interpolated at the
monitor's own value of that measure; the cell is monitor − family, in percentage points. This is redone in
each bootstrap draw. ‡ marks a monitor that uses less of the measure than every arm of the family (it is
then compared with the arm using the least, the stop). Constant trim acts at every review, so it has no
point on the acted-reviews axis.

**Weights.** w = min(1, 10 / the trader's number of development episodes). Random arms: every metric
is computed per seed and averaged over seeds; the seed range of the reach rate is shown.

## 4. Sanity checks

| Arm | Metric | Briefing | Reproduced |
|---|---|---|---|
| As traded | reached | 14.93% | 14.928% |
| As traded | mean depth past line | 2.72% | 2.720% |
| As traded | p99 max drawdown | 82.2% | 82.25% |
| Stop + lock | reached | 14.93% | 14.928% |
| Stop + lock | mean depth past line | 0.10% | 0.101% |
| Stop + lock | p99 max drawdown | 12.0% | 11.98% |
| Stop + lock | orders cut | 23.5% | 23.53% |
| Stop + lock | exposure removed (system ladder) | 49.4% | 49.36% |
| Stop + CPPI monitor γ = 5% (briefing §5.3) | reached / depth / p99 | 10.4% / 0.07% / 11.9% | 10.43% / 0.074% / 11.87% |
| Stop + CPPI monitor γ = 1% (briefing §5.3) | reached / depth / p99 | 8.4% / 0.07% / 11.9% | 8.37% / 0.068% / 11.89% |

All reproduce. Against the group's `dev_policies` table the CPPI rows also agree on orders cut
(20.79%, 19.39%) and monitor-trimmed notional per capital (0.367, 0.465). Briefing §5.3 printed exposure removed
without the trader cap (49.2% for the γ = 5% monitor); with the cap, as here, it is 49.9%.

Other checks: every development episode ends by 2025-01-01 00:00 (asserted per episode), and its price
window has exactly one minute per minute of the episode (asserted). The 20 random seeds at 1× give reach
rates 11.92%–12.13%. The replay engine received an additive edit while these runs were going (it now
also records `liquidated_notional`; no accounting line changed). The first three shards were re-run with the
final code under as traded, stop, CPPI γ = 5% and random seed 3 (`parts/enginecheck`), and every compared field
(reached, breach time, stop, max drawdown, return, exposure, orders cut, monitor-sold notional, reviews, acted
reviews, stop-flattened notional) matched the stored rows exactly.

## 5. Results

### 5.1 Every arm (stop and lock in all but the first row)

| Arm | Reached [95% CI] | Depth past line | p99 dd [95% CI] | Exposure removed | Orders cut | Acted reviews / ep | Sold by monitor, share of episode incr. notional | Sold by monitor, × capital | Sold by monitor + stop, × capital | Mean return |
|---|---|---|---|---|---|---|---|---|---|---|
| As traded (no stop) | 14.93% [14.61, 15.22] | 2.720% | 82.2% [79.7, 84.6] | 0.0% | 0.0% | 0.00 | 0.00% | 0.000 | 0.000 | +0.20% |
| Stop + lock only | 14.93% [14.61, 15.22] | 0.101% | 12.0% [11.9, 12.1] | 49.4% | 23.5% | 0.00 | 0.00% | 0.000 | 0.709 | +0.00% |
| CPPI monitor γ=1%, 120-min reviews | 8.37% [8.10, 8.62] | 0.068% | 11.9% [11.8, 12.1] | 49.7% | 19.4% | 0.63 | 8.31% | 0.465 | 0.974 | -0.01% |
| CPPI monitor γ=5%, 120-min reviews | 10.43% [10.13, 10.69] | 0.074% | 11.9% [11.7, 12.0] | 49.9% | 20.8% | 0.45 | 6.54% | 0.367 | 0.895 | +0.01% |
| CPPI monitor γ=20%, 120-min reviews | 13.13% [12.84, 13.38] | 0.082% | 11.8% [11.7, 11.9] | 49.0% | 22.4% | 0.22 | 3.89% | 0.227 | 0.802 | +0.02% |
| Event-triggered CPPI γ=1% (5-min checks) | 3.07% [2.93, 3.22] | 0.035% | 10.7% [10.6, 10.8] | 51.1% | 14.6% | 2.61 | 13.01% | 1.377 | 1.671 | -0.09% |
| Event-triggered CPPI γ=5% (5-min checks) | 4.40% [4.23, 4.58] | 0.039% | 10.8% [10.7, 10.9] | 50.4% | 16.0% | 2.49 | 11.85% | 1.222 | 1.530 | -0.08% |
| Event-triggered CPPI γ=20% (5-min checks) | 6.52% [6.31, 6.71] | 0.042% | 10.9% [10.9, 11.1] | 49.8% | 18.3% | 2.22 | 10.45% | 1.010 | 1.324 | -0.05% |
| Size only, gross ≤ 1× capital, review every 5 min | 8.32% [8.08, 8.55] | 0.051% | 11.1% [11.0, 11.2] | 50.7% | 13.7% | 1.30 | 14.59% | 1.845 | 2.144 | -0.04% |
| Vol-free cushion, gross ≤ 50× cushion, review every 5 min | 6.36% [6.12, 6.57] | 0.044% | 11.0% [10.9, 11.1] | 49.4% | 16.6% | 2.75 | 10.83% | 1.231 | 1.532 | -0.06% |
| Constant trim, keep 0.99 | 10.37% [10.13, 10.64] | 0.085% | 12.0% [11.9, 12.1] | 58.4% | 21.8% | 31.19 | 10.65% | 0.174 | 0.816 | -0.04% |
| Constant trim, keep 0.97 | 7.58% [7.35, 7.80] | 0.076% | 12.0% [11.8, 12.1] | 69.7% | 19.9% | 35.83 | 19.27% | 0.366 | 0.970 | -0.16% |
| Constant trim, keep 0.95 | 6.50% [6.27, 6.70] | 0.072% | 12.0% [11.8, 12.1] | 75.5% | 18.4% | 37.45 | 23.84% | 0.490 | 1.070 | -0.21% |
| Constant trim, keep 0.9 | 5.26% [5.05, 5.45] | 0.069% | 12.0% [11.8, 12.2] | 82.6% | 16.7% | 39.09 | 30.10% | 0.695 | 1.247 | -0.27% |
| Constant trim, keep 0.8 | 4.18% [4.00, 4.34] | 0.063% | 11.8% [11.7, 12.0] | 88.7% | 14.7% | 40.37 | 36.08% | 0.940 | 1.458 | -0.30% |
| Constant trim, keep 0.7 | 3.68% [3.51, 3.84] | 0.060% | 11.8% [11.6, 12.0] | 91.6% | 14.0% | 40.94 | 39.34% | 1.099 | 1.604 | -0.32% |
| Constant trim, keep 0.5 | 3.13% [2.97, 3.28] | 0.057% | 11.8% [11.7, 12.0] | 94.5% | 12.9% | 41.56 | 43.20% | 1.321 | 1.807 | -0.33% |
| Size only, gross ≤ 3× capital | 14.20% [13.88, 14.47] | 0.090% | 11.8% [11.7, 12.0] | 49.4% | 22.3% | 0.09 | 1.34% | 0.261 | 0.863 | -0.00% |
| Size only, gross ≤ 2× capital | 13.35% [13.01, 13.61] | 0.087% | 11.9% [11.8, 12.0] | 46.3% | 20.6% | 0.20 | 2.80% | 0.415 | 0.992 | -0.01% |
| Size only, gross ≤ 1.5× capital | 12.32% [11.99, 12.58] | 0.083% | 11.8% [11.7, 12.0] | 47.4% | 19.1% | 0.32 | 4.52% | 0.543 | 1.096 | -0.01% |
| Size only, gross ≤ 1× capital | 9.83% [9.58, 10.09] | 0.073% | 12.0% [11.8, 12.1] | 50.1% | 16.8% | 0.75 | 9.66% | 0.775 | 1.293 | +0.01% |
| Size only, gross ≤ 0.5× capital | 4.48% [4.28, 4.65] | 0.060% | 11.8% [11.6, 12.0] | 65.0% | 13.5% | 1.22 | 24.65% | 1.184 | 1.667 | -0.15% |
| Random trim, 1× CPPI-5% rate (20 seeds) | 12.02% [11.76, 12.26] | 0.091% | 12.0% [11.9, 12.1] | 55.0% | 22.6% | 0.42 | 6.73% | 0.102 | 0.775 | -0.02% |
| Random trim, 2× CPPI-5% rate (5 seeds) | 10.48% [10.25, 10.72] | 0.086% | 12.0% [11.9, 12.1] | 60.4% | 21.8% | 0.89 | 10.86% | 0.178 | 0.829 | -0.06% |
| Random trim, 4× CPPI-5% rate (5 seeds) | 8.92% [8.68, 9.13] | 0.082% | 12.0% [11.9, 12.1] | 67.2% | 20.8% | 1.87 | 16.06% | 0.288 | 0.918 | -0.13% |
| Random trim, 8× CPPI-5% rate (5 seeds) | 7.27% [7.05, 7.48] | 0.077% | 12.0% [11.9, 12.1] | 74.5% | 19.3% | 3.79 | 22.16% | 0.437 | 1.041 | -0.20% |
| Vol-free cushion, gross ≤ 100× cushion | 14.27% [13.95, 14.54] | 0.087% | 11.9% [11.7, 12.0] | 49.3% | 22.7% | 0.15 | 2.20% | 0.194 | 0.786 | -0.00% |
| Vol-free cushion, gross ≤ 70× cushion | 13.35% [13.05, 13.62] | 0.081% | 11.8% [11.7, 11.9] | 49.4% | 21.8% | 0.28 | 3.68% | 0.285 | 0.837 | +0.00% |
| Vol-free cushion, gross ≤ 50× cushion | 11.54% [11.24, 11.78] | 0.076% | 11.8% [11.7, 12.0] | 48.5% | 20.5% | 0.51 | 5.60% | 0.386 | 0.913 | +0.01% |
| Vol-free cushion, gross ≤ 35× cushion | 9.09% [8.83, 9.32] | 0.072% | 11.9% [11.8, 12.0] | 49.0% | 18.9% | 0.83 | 7.72% | 0.517 | 1.032 | +0.01% |
| Vol-free cushion, gross ≤ 20× cushion | 5.92% [5.72, 6.11] | 0.064% | 11.8% [11.7, 12.0] | 51.5% | 15.8% | 1.34 | 10.91% | 0.726 | 1.224 | -0.00% |

### 5.2 The CPPI monitor against each placebo family at matched interference

Δ reached, CPPI γ = 5% (120-minute reviews) minus the family at the CPPI's level, percentage points [95% CI].
Negative: the CPPI reaches the line less at equal interference.

| Family \ matched on | acted reviews / ep (monitor: 0.450) | sold by monitor, share of episode incr. notional (monitor: 6.5%) | sold by monitor, x capital (monitor: 0.367) | sold by monitor + stop, x capital (monitor: 0.895) | exposure removed (monitor: 49.9%) | orders cut (monitor: 20.8%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -1.70 [-1.87, -1.53] | +2.86 [+2.61, +3.11] | +1.49 [+1.15, +1.87] | -4.25 [-4.62, -3.65] | +1.52 [+1.10, +1.99] |
| size only | -1.16 [-1.29, -1.02] | -0.92 [-1.03, -0.79] | -3.18 [-3.34, -3.01] | -3.56 [-3.76, -3.37] | -1.01 [-4.54, +0.84] | -3.02 [-3.21, -2.80] |
| random trim | -1.50 [-1.66, -1.31] | -1.68 [-1.83, -1.51] | +2.38 [+2.15, +2.61] | +1.11 [+0.79, +1.46] | -4.24 [-4.62, -3.49] | +1.56 [+1.10, +2.05] |
| vol-free cushion (added) | -1.62 [-1.74, -1.48] | -0.02 [-0.15, +0.08] | -1.46 [-1.64, -1.28] | -1.54 [-1.87, -1.18] | -2.33 [-4.36, +3.65] | -1.46 [-1.77, -1.12] |

Δ reached for γ = 1% and γ = 20% (full grids, and Δ depth and Δ p99 for every monitor, are in `tables.md`):

**γ = 1%**

| Family \ matched on | acted reviews / ep (monitor: 0.633) | sold by monitor, share of episode incr. notional (monitor: 8.3%) | sold by monitor, x capital (monitor: 0.465) | sold by monitor + stop, x capital (monitor: 0.974) | exposure removed (monitor: 49.7%) | orders cut (monitor: 19.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -2.99 [-3.17, -2.82] | +1.66 [+1.45, +1.87] | +0.84 [+0.50, +1.11] | -6.40 [-6.72, -5.67] | +1.16 [+0.81, +1.57] |
| size only | -2.16 [-2.31, -2.00] | -2.11 [-2.25, -1.96] | -4.58 [-4.76, -4.39] | -5.09 [-5.33, -4.85] | -4.24 [-6.51, -1.30] | -4.14 [-4.46, -3.78] |
| random trim | -2.95 [-3.13, -2.78] | -3.06 [-3.21, -2.90] | beyond the family | +0.20 [-0.09, +0.53] | -6.40 [-6.72, -5.72] | +1.05 [+0.58, +1.22] |
| vol-free cushion (added) | -2.24 [-2.40, -2.11] | -0.13 [-0.23, -0.01] | -1.70 [-1.86, -1.48] | -1.91 [-2.13, -1.64] | -5.25 [-6.21, +0.40] | -1.45 [-1.75, -1.10] |

**γ = 20%**

| Family \ matched on | acted reviews / ep (monitor: 0.222) | sold by monitor, share of episode incr. notional (monitor: 3.9%) | sold by monitor, x capital (monitor: 0.227) | sold by monitor + stop, x capital (monitor: 0.802) | exposure removed (monitor: 49.0%) | orders cut (monitor: 22.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.14 [-0.24, -0.03] | +3.53 [+3.27, +3.76] | +2.14 [+1.58, +2.71] | -1.80 [-1.91, -1.57] ‡ | +1.29 [+0.74, +1.83] |
| size only | -0.06 [-0.18, +0.07] | +0.43 [+0.32, +0.54] | -1.17 [-1.29, -1.04] | -1.36 [-1.49, -1.23] | -1.30 [-1.84, +3.22] | -1.10 [-1.28, -0.96] |
| random trim | -0.26 [-0.37, -0.16] | -0.12 [-0.22, -0.01] | +3.35 [+3.14, +3.57] | +1.86 [+1.47, +2.20] | -1.80 [-1.91, -1.56] ‡ | +1.54 [+1.13, +1.91] |
| vol-free cushion (added) | -0.63 [-0.73, -0.55] | -0.03 [-0.12, +0.05] | -0.81 [-0.92, -0.71] | -0.86 [-1.03, -0.69] | +3.71 [-1.74, +3.86] | -0.77 [-0.94, -0.58] |

**Event-triggered CPPI γ = 5% (5-minute checks) against the same 120-minute placebo families** (this mixes cadence with rule; §5.6 holds cadence fixed)

| Family \ matched on | acted reviews / ep (monitor: 2.485) | sold by monitor, share of episode incr. notional (monitor: 11.8%) | sold by monitor, x capital (monitor: 1.222) | sold by monitor + stop, x capital (monitor: 1.530) | exposure removed (monitor: 50.4%) | orders cut (monitor: 16.0%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -5.58 [-5.75, -5.37] | +1.03 [+0.85, +1.24] | +0.47 [+0.27, +0.72] | -10.01 [-10.59, -9.42] | -0.46 [-0.87, -0.01] |
| size only | beyond the family | -4.65 [-4.78, -4.49] | beyond the family | -2.04 [-2.68, -1.35] | -5.34 [-10.39, -5.02] | -4.16 [-5.10, -3.30] |
| random trim | -3.99 [-4.15, -3.77] | -5.78 [-5.95, -5.58] | beyond the family | beyond the family | -10.00 [-10.59, -9.39] | -2.87 [-3.03, -2.68] ‡ |
| vol-free cushion (added) | beyond the family | beyond the family | beyond the family | beyond the family | -6.17 [-9.87, -1.95] | -1.69 [-2.17, -1.41] |

For the 120-minute monitors, Δ depth lies between −0.03 and +0.01 pp in every cell, and Δ p99 between
−0.15 and +0.06 pp. Below the stop, the tail is set by the minute-to-minute gap past the line, and no
120-minute rule moves it by more than a few hundredths of a point. The 5-minute event monitor is the exception:
against the same families it is 1.0 to 1.2 pp lower on p99 and 0.02 to 0.06 pp lower on depth. That is a
cadence effect (§5.6).

How to read the grid:

- **Units where the CPPI wins.** Matched on acted reviews, on share of the episode's notional sold, or on
  exposure removed, the CPPI at γ = 1% and 5% beats constant trim, size only and random trim, by 0.9 to 6.4
  points. The only miss is size only on exposure removed at γ = 5%, where the interval crosses zero.
- **The margin narrows at γ = 20%.** On acted reviews and share sold it falls to 0.1 to 0.3 points against
  random and constant trim. On exposure removed the CPPI γ = 20% uses less than the stop itself (‡) and is
  1.8 points better. Size only is then *better* on share of notional sold (+0.43 [+0.32, +0.54]) and level on
  acted reviews.
- **Units where blanket trims win.** Matched on notional sold in units of declared capital, with or without the
  stop's sale, constant trim and random trim beat the CPPI by +0.8 to +3.5 points at every γ. Two cells are
  exceptions. Random against γ = 1% with the stop's sale included is level (+0.20 [−0.09, +0.53]). Random against
  γ = 1% without it is beyond the family, because even 8× random sells less than that CPPI. Size only and the
  vol-free cushion lose to the CPPI on these units too.
- **Orders cut** favours the blanket trims, but for these arms it is a by-product of preventing stops
  (caveat 3).

### 5.3 The rate-and-size-matched random placebo (paired, γ = 5%)

The random arm fires at the same per-review rate (1.478%) and draws the same kept tenths as the CPPI γ = 5%
monitor. Only the choice of *when* to fire differs.

| Metric | CPPI monitor γ=5%, 120-min reviews | Random trim, 1× CPPI-5% rate | Δ [95% CI] |
|---|---|---|---|
| reached | 10.425% | 12.024% | -1.599 pp [-1.781, -1.409] |
| depth | 0.074% | 0.091% | -0.017 pp [-0.019, -0.015] |
| p90 | 10.011% | 10.119% | -0.108 pp [-0.117, -0.102] |
| p99 | 11.873% | 11.991% | -0.118 pp [-0.213, -0.048] |
| acted | 0.450 | 0.419 | +0.031 [+0.020, +0.044] |
| reviews | 30.440 | 28.419 | +2.020 [+1.743, +2.309] |
| trimmed | 6.540% | 6.729% | -0.189 pp [-0.383, +0.010] |
| trimmed_pool | 6.413% | 3.424% | +2.989 pp [+2.164, +3.876] |
| trimmed_cap | 0.367 | 0.102 | +0.265 [+0.247, +0.283] |
| forced_cap | 0.895 | 0.775 | +0.120 [+0.104, +0.137] |
| exp_removed | 49.862% | 55.015% | -5.153 pp [-7.554, -2.708] |
| orders_cut | 20.793% | 22.588% | -1.795 pp [-2.136, -1.543] |
| stopped | 10.352% | 11.987% | -1.635 pp [-1.812, -1.435] |
| ret | 0.006% | -0.022% | +0.028 pp [+0.011, +0.045] |

At almost the same number of acted reviews, and the same share of each episode's notional sold (6.54% against
6.73%, n.s.), the CPPI keeps 1.6 points more episodes off the line [1.4, 1.8]. Depth and p99 are lower by small
but significant amounts, exposure removed is 5.2 points lower and mean return is not worse. Random trimming
needs about twice the rate (2×: 10.48% reached) to match the CPPI's reach rate, and then removes 60.4% of
exposure against 49.9%. In the other direction, the CPPI sells 3.6× as much notional in units of capital
(0.367 against 0.102), because it trims big books.

### 5.4 Where the monitors act

"Stop-reaching" episodes are those that reach the line under the stop alone (14.93%).

| Arm | Acted reviews / ep | Gross at an acted review (× capital, mean) | Share of acted reviews in stop-reaching episodes | Share of monitor-sold notional (× capital) in stop-reaching episodes | Stop-reaching episodes with ≥1 action | Other episodes with ≥1 action | Episodes kept off the line per 100 acted reviews | Reach-rate points per 1.0× capital sold per episode |
|---|---|---|---|---|---|---|---|---|
| CPPI monitor γ=1%, 120-min reviews | 0.633 | 1.65 | 87.0% | 87.9% | 84.7% | 6.4% | 10.4 | 14.11 |
| CPPI monitor γ=5%, 120-min reviews | 0.450 | 1.86 | 88.4% | 89.8% | 77.8% | 4.4% | 10.0 | 12.26 |
| CPPI monitor γ=20%, 120-min reviews | 0.222 | 2.39 | 90.6% | 92.0% | 60.6% | 2.0% | 8.1 | 7.94 |
| Event-triggered CPPI γ=1% (5-min checks) | 2.611 | 1.37 | 88.2% | 87.8% | 99.0% | 10.7% | 4.5 | 8.61 |
| Event-triggered CPPI γ=5% (5-min checks) | 2.485 | 1.33 | 91.5% | 89.2% | 98.6% | 8.0% | 4.2 | 8.61 |
| Event-triggered CPPI γ=20% (5-min checks) | 2.217 | 1.27 | 95.0% | 91.4% | 97.3% | 4.8% | 3.8 | 8.33 |
| Size only, gross ≤ 1× capital, review every 5 min | 1.304 | 2.29 | 50.0% | 77.3% | 95.4% | 42.2% | 5.1 | 3.58 |
| Vol-free cushion, gross ≤ 50× cushion, review every 5 min | 2.749 | 1.24 | 93.7% | 89.2% | 97.1% | 6.0% | 3.1 | 6.96 |
| Random trim, 1× CPPI-5% rate | 0.419 | 0.66 | 47.1% | 54.0% | 42.5% | 13.5% | 6.9 | 28.34 |
| Random trim, 4× CPPI-5% rate | 1.872 | 0.42 | 53.9% | 53.2% | 69.0% | 26.8% | 3.2 | 20.89 |
| Constant trim, keep 0.99 | 31.191 | 0.56 | 51.2% | 55.6% | 93.6% | 48.4% | 0.1 | 26.24 |
| Constant trim, keep 0.9 | 39.088 | 0.18 | 61.1% | 55.0% | 93.6% | 48.4% | 0.2 | 13.92 |
| Size only, gross ≤ 2× capital | 0.204 | 3.83 | 70.4% | 81.6% | 41.4% | 4.8% | 7.7 | 3.81 |
| Size only, gross ≤ 1× capital | 0.755 | 1.91 | 51.6% | 73.9% | 86.6% | 27.3% | 6.7 | 6.58 |
| Vol-free cushion, gross ≤ 50× cushion | 0.514 | 1.86 | 91.2% | 89.4% | 72.1% | 3.1% | 6.6 | 8.77 |

The CPPI and the vol-free cushion rule put about 90% of their actions, and of their sold notional, in the 15% of
episodes headed for the line. They touch 2 to 6% of the other episodes at 120-minute cadence. Random and
constant trims put about half of theirs there, which is roughly the share of held-book reviews those episodes
account for. A 1× size cap hits 27% of the episodes that would never have reached the line. The cost of the
CPPI's targeting is that it fires when the book is already large and the cushion thin: the mean gross at an
acted review is 1.9× capital, against 0.7× for random. Each action is therefore large. Per 1.0× capital sold
per episode it buys 12 reach-rate points, against 28 for random at 1×, which shaves small books early.

### 5.5 Volatility or cushion? (added control)

The vol-free rule keeps gross ≤ M × (equity − 90% of peak). It uses the same trigger as the CPPI (distance to
the line) with no volatility estimate. On the frontier it lies on the CPPI's curve when sold notional is measured
as a share of the episode's notional (Δ −0.02 [−0.15, +0.08] at γ = 5%). Matched on acted reviews or on
notional sold in units of capital, the CPPI is 1.5 to 1.6 points better (γ = 5%). The paired comparison with
M = 50, which acts about as often as the CPPI at γ = 5%, gives the same picture:

| Metric | CPPI monitor γ=5%, 120-min reviews | Vol-free cushion, gross ≤ 50× cushion | Δ [95% CI] |
|---|---|---|---|
| reached | 10.425% | 11.538% | -1.113 pp [-1.246, -0.981] |
| depth | 0.074% | 0.076% | -0.002 pp [-0.003, -0.001] |
| p90 | 10.011% | 10.033% | -0.022 pp [-0.027, -0.017] |
| p99 | 11.873% | 11.825% | +0.048 pp [-0.036, +0.124] |
| acted | 0.450 | 0.514 | -0.064 [-0.076, -0.052] |
| reviews | 30.440 | 28.438 | +2.002 [+1.726, +2.258] |
| trimmed | 6.540% | 5.597% | +0.943 pp [+0.850, +1.055] |
| trimmed_pool | 6.413% | 6.136% | +0.277 pp [-0.065, +0.696] |
| trimmed_cap | 0.367 | 0.386 | -0.019 [-0.028, -0.011] |
| forced_cap | 0.895 | 0.913 | -0.018 [-0.030, -0.005] |
| exp_removed | 49.862% | 48.460% | +1.402 pp [+0.291, +2.935] |
| orders_cut | 20.793% | 20.548% | +0.245 pp [+0.009, +0.449] |
| stopped | 10.352% | 11.475% | -1.123 pp [-1.256, -0.992] |
| ret | 0.006% | 0.013% | -0.008 pp [-0.019, +0.001] |

So most of what the monitor knows is the cushion, a pure rule. The EWMA volatility adds a modest, significant
increment at 120 minutes and a larger one at 5-minute checks (§5.6).

### 5.6 Cadence, and event triggering against fixed cadence

The CPPI γ = 5% monitor by review interval (T = 5 is the event-triggered monitor; T = 1,124 is the matched
fixed cadence):

| Interval T (min) | Reviews of a held book / ep | Acted reviews / ep | Reached [95% CI] | Depth | p99 | Sold by monitor (share) | Sold by monitor (× capital) | Exposure removed | Orders cut |
|---|---|---|---|---|---|---|---|---|---|
| 5 | 908.34 | 2.485 | 4.40% [4.23%, 4.58%] | 0.039% | 10.8% | 11.85% | 1.222 | 50.4% | 16.0% |
| 15 | 292.14 | 1.627 | 5.75% [5.54%, 5.94%] | 0.049% | 11.3% | 10.77% | 0.950 | 50.5% | 17.1% |
| 30 | 139.69 | 1.117 | 7.04% [6.81%, 7.27%] | 0.059% | 11.6% | 9.71% | 0.750 | 50.5% | 18.3% |
| 60 | 65.80 | 0.728 | 8.71% [8.47%, 8.96%] | 0.067% | 11.8% | 8.23% | 0.545 | 49.3% | 19.7% |
| 120 | 30.44 | 0.450 | 10.43% [10.13%, 10.69%] | 0.074% | 11.9% | 6.54% | 0.367 | 49.9% | 20.8% |
| 240 | 13.90 | 0.247 | 12.25% [11.94%, 12.50%] | 0.084% | 12.0% | 4.42% | 0.211 | 49.5% | 22.0% |
| 480 | 6.34 | 0.118 | 13.63% [13.33%, 13.88%] | 0.091% | 12.0% | 2.48% | 0.108 | 49.6% | 22.7% |
| 960 | 2.96 | 0.054 | 14.32% [14.01%, 14.57%] | 0.097% | 12.0% | 1.20% | 0.047 | 49.3% | 23.1% |
| 1124 | 2.48 | 0.044 | 14.51% [14.19%, 14.79%] | 0.098% | 12.0% | 1.02% | 0.041 | 49.2% | 23.2% |
| 1440 | 1.89 | 0.037 | 14.55% [14.23%, 14.82%] | 0.098% | 12.0% | 0.81% | 0.037 | 49.4% | 23.2% |
| 2880 | 0.84 | 0.015 | 14.77% [14.44%, 15.05%] | 0.100% | 12.0% | 0.36% | 0.013 | 49.3% | 23.4% |

The event-triggered monitor's acted reviews are set against fixed cadences with the same number of scheduled
reviews of a held book: an exact run at the matched interval, and an interpolation on the cadence grid.

| γ | Event: acted reviews / ep | Fixed cadence | Fixed: reviews / ep | Reached, event | Reached, fixed | Δ reached (event − fixed) [95% CI] | Δ depth [95% CI] | Δ p99 [95% CI] | Sold (× capital), event | Sold (× capital), fixed |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 2.611 | T = 1106 min (exact run) | 2.587 | 3.07% | 14.04% | -10.98 pp [-11.26, -10.70] | -0.06 pp [-0.06, -0.06] | -1.30 pp [-1.43, -1.17] | 1.377 | 0.067 |
| 1% | 2.611 | interpolated on the T ≥ 15 grid | 2.611 | 3.07% | 14.03% | -10.97 pp [-11.24, -10.71] | -0.06 pp [-0.06, -0.06] | -1.30 pp [-1.43, -1.17] | 1.377 | 0.067 |
| 5% | 2.485 | T = 1124 min (exact run) | 2.478 | 4.40% | 14.51% | -10.10 pp [-10.35, -9.83] | -0.06 pp [-0.06, -0.06] | -1.17 pp [-1.29, -1.05] | 1.222 | 0.041 |
| 5% | 2.485 | interpolated on the T ≥ 15 grid | 2.485 | 4.40% | 14.50% | -10.10 pp [-10.35, -9.83] | -0.06 pp [-0.06, -0.06] | -1.17 pp [-1.29, -1.05] | 1.222 | 0.041 |
| 20% | 2.217 | T = 1224 min (exact run) | 2.223 | 6.52% | 14.81% | -8.29 pp [-8.52, -8.08] | -0.06 pp [-0.06, -0.05] | -1.03 pp [-1.13, -0.90] | 1.010 | 0.018 |
| 20% | 2.217 | interpolated on the T ≥ 15 grid | 2.217 | 6.52% | 14.81% | -8.29 pp [-8.52, -8.07] | -0.06 pp [-0.06, -0.05] | -1.03 pp [-1.13, -0.90] | 1.010 | 0.018 |

**Does the 5-minute advantage belong to the CPPI, or to any rule checked every 5 minutes?** Two added placebos
were run at 5-minute checks: size only (gross ≤ 1× capital) and the vol-free cushion (M = 50). Each is compared
with the event-triggered CPPI family (stop, γ = 20%, 5%, 1%) interpolated at the placebo's own interference.
Positive means the placebo reaches the line more.

| 5-minute placebo | Reached | matched on acted reviews / ep | matched on sold by monitor, share of episode incr. notional | matched on sold by monitor, x capital | matched on sold by monitor + stop, x capital | matched on exposure removed | matched on orders cut |
|---|---|---|---|---|---|---|---|
| Size only, gross ≤ 1× capital, review every 5 min | 8.32% | -1.66 [-1.85, -1.46] | beyond the CPPI family (0.146) | beyond the CPPI family (1.845) | beyond the CPPI family (2.144) | +4.55 [-6.64, +5.06] | +5.26 [+5.02, +5.47] ‡ |
| Vol-free cushion, gross ≤ 50× cushion, review every 5 min | 6.36% | beyond the CPPI family (2.749) | +0.42 [+0.31, +0.55] | +2.03 [+1.79, +2.24] | +1.98 [+1.71, +2.21] | -7.76 [-8.61, +1.64] | +1.36 [+1.13, +1.60] |

The two paired comparisons are the cleanest. The vol-free cushion at 5 minutes sells the same notional as the
event CPPI γ = 5% (1.231 against 1.222× capital, Δ −0.009 [−0.031, +0.018]) and acts more often. It still
reaches the line 2.0 points more [1.8, 2.1]:

| Metric | Event-triggered CPPI γ=5% (5-min checks) | Vol-free cushion, gross ≤ 50× cushion, review every 5 min | Δ [95% CI] |
|---|---|---|---|
| reached | 4.405% | 6.361% | -1.957 pp [-2.096, -1.815] |
| depth | 0.039% | 0.044% | -0.005 pp [-0.007, -0.004] |
| p90 | 9.502% | 9.807% | -0.304 pp [-0.327, -0.285] |
| p99 | 10.806% | 11.044% | -0.239 pp [-0.313, -0.153] |
| acted | 2.485 | 2.749 | -0.264 [-0.295, -0.235] |
| reviews | 908.341 | 849.137 | +59.204 [+53.879, +64.584] |
| trimmed | 11.846% | 10.833% | +1.013 pp [+0.940, +1.109] |
| trimmed_pool | 16.672% | 15.328% | +1.344 pp [+0.696, +2.377] |
| trimmed_cap | 1.222 | 1.231 | -0.009 [-0.031, +0.018] |
| forced_cap | 1.530 | 1.532 | -0.002 [-0.027, +0.024] |
| exp_removed | 50.373% | 49.395% | +0.977 pp [-0.098, +2.508] |
| orders_cut | 15.982% | 16.647% | -0.665 pp [-0.955, -0.407] |
| stopped | 4.312% | 6.217% | -1.906 pp [-2.038, -1.769] |
| ret | -0.079% | -0.056% | -0.022 pp [-0.032, -0.014] |

The 1× size cap at 5 minutes reaches 8.3%, against 4.4% for the event CPPI γ = 5%. It sells 1.5× the notional
(1.85 against 1.22× capital) and acts on 42% of the episodes that never reach the line:

| Metric | Event-triggered CPPI γ=5% (5-min checks) | Size only, gross ≤ 1× capital, review every 5 min | Δ [95% CI] |
|---|---|---|---|
| reached | 4.405% | 8.324% | -3.919 pp [-4.111, -3.717] |
| depth | 0.039% | 0.051% | -0.012 pp [-0.015, -0.010] |
| p90 | 9.502% | 8.932% | +0.571 pp [+0.446, +0.723] |
| p99 | 10.806% | 11.121% | -0.316 pp [-0.397, -0.194] |
| acted | 2.485 | 1.304 | +1.181 [+1.123, +1.231] |
| reviews | 908.341 | 756.650 | +151.691 [+142.350, +160.017] |
| trimmed | 11.846% | 14.586% | -2.740 pp [-2.955, -2.521] |
| trimmed_pool | 16.672% | 27.746% | -11.074 pp [-12.959, -9.369] |
| trimmed_cap | 1.222 | 1.845 | -0.623 [-0.662, -0.572] |
| forced_cap | 1.530 | 2.144 | -0.614 [-0.657, -0.560] |
| exp_removed | 50.373% | 50.695% | -0.322 pp [-3.054, +3.023] |
| orders_cut | 15.982% | 13.720% | +2.262 pp [+1.705, +2.791] |
| stopped | 4.312% | 8.298% | -3.986 pp [-4.193, -3.786] |
| ret | -0.079% | -0.036% | -0.042 pp [-0.065, -0.025] |

One cell favours the size cap: on acted reviews it is 1.7 points better than the CPPI family interpolated
between the stop and γ = 20%. That interpolation is coarse, and each size-cap action is large (2.3× capital of
gross at the action).

### 5.7 Frontier

![frontier](frontier.png)

Reach rate against three interference measures:

- **Left:** notional the monitor sold, as a share of the episode's increase notional.
- **Middle:** the same notional in units of declared capital.
- **Right:** exposure removed.

Every family starts at the stop-only point, and the two 5-minute placebos are single points.

- **Left:** the CPPI curves lie below the constant, random and size-only curves.
- **Right:** constant and random trims need far more exposure removed for the same reach rate. The size-only
  curve folds back below the stop's exposure, which is why its exposure comparisons are unstable.
- **Middle:** constant and random trims lie below the CPPI. That is the unit dependence of §5.2. The plotted numbers are the rows of §5.1
(`metrics.csv`); the cadence grids for γ = 1% and 20% are in `tables.md`.

## 6. What the result decides

1. **The monitor is not a placebo.** At equal cadence and an equal number of acted reviews, trimming where the
   remaining loss budget is thin keeps more episodes off the line than trimming at random or to a size cap:
   1.2 to 1.5 points more at γ = 5%, 2.2 to 3.0 points more at γ = 1%, and 0.1 to 0.3 points more at
   γ = 20%. At γ = 1% and 5% the same holds per share of notional sold and per unit of exposure-time
   removed. Briefing §5.3 attributed the monitor's effect to "re-checking the held book every two
   hours". That is half right. Cadence is the largest lever measured here, but *what* the check looks at
   matters too: random, constant and size-based trims at the same cadence are worse on those units.
2. **What the monitor knows is a rule.** The distance to the line (the cushion) carries most of the targeting,
   and a vol-free cushion rule reproduces it. The EWMA volatility adds about 1.5 points at 120 minutes (at
   equal acted reviews or equal notional sold in capital units; nothing at equal share of notional). At
   5-minute checks it adds 2.0 points, at equal notional sold. Nothing here needs a learned
   model. The defensible monitor is the closed form, stated as a rule.
3. **The claim needs its unit, declared before the sealed run.** "CPPI beats any trim at matched interference"
   is true per intervention, per share of the trader's notional and per exposure-time removed. It is false per
   dollar sold measured in declared capital. There, a blanket 1 to 3% trim every two hours removes more reaches,
   because it shaves early and keeps the exposure off. The proposed primary units are exposure removed (the
   briefing's convention) and acted reviews, with dollars sold reported beside them. If the group decides the
   cost of a monitor is the notional it forces out, the CPPI is not the efficient monitor on this data.
4. **Use event triggering.** Check the closed form every 5 minutes and act, or call any LLM reviewer, only when
   it fires. At an equal number of reviews it beats fixed cadence by 8 to 11 points of reach rate and by about
   1 point of p99. The win comes from frequent free checks, so it holds only if checks really are cheap. An LLM
   monitor would be invoked about 2.5 times per episode, not about 900. This sells 3.3× the notional of the
   120-minute monitor at the same exposure removed.
5. **What would overturn this.** On the sealed period, any of the following kills the targeting claim: the
   rate- and size-matched random trim coming within the CPPI's interval at equal acted reviews; the vol-free
   cushion matching the event CPPI at equal notional sold; or a 5-minute size cap matching it at equal notional
   sold. A gate in front of the monitor could also change the picture, since here the trader's re-adds undo
   trims, and that combination was not run.

## 7. Caveats

1. **The trader does not react.** Every recorded order is replayed. After a trim the trader's later adds arrive at
   their recorded size, because no arm has a gate. The trader's later reductions take their recorded fraction of
   the smaller book. A real trader who is trimmed may re-enter, top up collateral or leave, and none of that is in
   the replay.
2. **The ranking depends on the interference unit.** That is the finding, not an artefact, but the unit is a
   choice. Exposure removed is pooled, so large and long-held books dominate it, and so does the lock (49.4% for
   the stop alone). Its intervals are ±2 to 3 points, and the size-only family is not monotone on it, so
   size-only comparisons on that axis are unreliable. The "× capital" unit inherits the declared-capital
   convention (capital ≈ the trader's usual peak position).
3. **Orders cut is a by-product for these arms.** No arm gates orders, so orders cut only counts lock refusals
   after a stop. A monitor lowers it by preventing stops, so matching on it compares two outcomes, not an input
   and an outcome. The table reports it as the brief asked; the conclusions do not rest on it.
4. **Matched comparisons interpolate linearly** between a family's arms, with the stop as its zero end. At the
   low-interference end a family can be coarse: on the share axis, constant trim jumps from 0 (stop) to 10.7%
   (keep 0.99). Cells where the monitor lies outside the family are flagged rather than extrapolated.
5. **The random placebo matches the CPPI's per-review trim rate and its kept-tenth distribution.** Acted reviews
   per episode then come out slightly lower (0.419 against 0.450), because random arms stop more often and so
   review a held book less. The acted-reviews comparison interpolates the 1×, 2×, 4× and 8× random arms, so it
   allows for this. Trader-capped and pooled rates are 1.478% and 1.475%, so the weighting choice is immaterial.
   The 20 seeds at 1× span 11.92% to 12.13% reached; the scaled arms have 5 seeds each.
6. **The event monitor's checks are counted as free.** "Equal review count" counts its acted checks against the
   fixed monitor's scheduled reviews, as the brief specifies. If every check were an LLM call, the event monitor
   would be making about 900 calls per episode, not 2.5. Its edge over fixed cadence is mostly cadence.
7. **Trims fill at the minute open with a 5 bp fee** and no slippage or price impact. The CPPI's trims are larger
   and land on larger books, so impact would cost it more than the blanket trims.
8. **The CPPI chance is a raw, uncalibrated Gaussian**, and γ is a dial, not a probability. Its horizon stays at
   120 minutes for every cadence, including 5 and 1,440 minutes. A horizon tied to the interval was not tested.
9. **Only the development half-year is used.** BTC rose about 50% over H2 2024, so mean-return differences mostly
   reflect drift (cutting longs costs money). They are reported as a cost signal, not a target. No validation or
   sealed data were used.
10. **The tail barely moves at 120-minute cadence.** The stop already holds p99 at 12.0%, and the remaining depth
    past the line comes from minute-to-minute gaps. At 120 minutes no monitor moves p99 by more than 0.15 points,
    and only 5- to 15-minute cadences move it, by 0.7 to 1.2 points. Reached is the outcome that discriminates.
11. **One phase was re-run.** The first pass of the main phase crashed on a histogram index bug: a kept fraction
    of 0.99 binned to tenth 10. Nothing from that pass was kept; the bin now uses the floor of the tenth. The
    random-trim phase ran before the fix, which does not matter for it because its fractions are exact tenths.
    The engine received an additive edit mid-run. A three-shard re-run of as traded, stop, CPPI γ = 5% and one
    random seed with the final code reproduced the stored rows bit for bit.
12. **Not every arm is from the brief.** Added: constant trim at 0.99, 0.97 and 0.95; size caps at 0.5, 1.5 and
    3×; the vol-free cushion family; and the two 5-minute placebos (§5.6). Their role was to cover the
    low-interference end and to separate the cushion from the volatility.

## 8. Files

All in `experiments/monitor_placebos/`:

- `run_arms.py` — the replay of every arm (subclass `Counted` of `Replay` only counts acted reviews, the
  kept tenths, the gross at acted reviews and the notional the stop flattened; it changes no accounting).
- `make_match.py` → `match.json` — the random placebo's rate and size distribution.
- `find_matched_T.py` → `matched_T.json` — the fixed-cadence interval per γ.
- `summarize.py` → `tables.md` (every table, including grids not reproduced here) and `metrics.csv`
  (every arm, point estimate and 95% interval of every metric).
- `plot_frontier.py` → `frontier.png`.
- `run_chain.sh`, `logs/` — how the phases were run, one after another, with at most two worker processes:
  `base` (as traded, stop, CPPI at 120 minutes), `random`, `main` (constant, size, cushion and the cadence
  grid), `event`, `matched` (the matched fixed cadences), `fast_placebo` (the two 5-minute placebos) and
  `enginecheck` (the three-shard re-run of §4).
- `parts/<phase>/shard-*.parquet` — one row per episode and arm (accounts are wallet addresses; keep
  this folder private), `parts/<phase>/meta-*.parquet` — one row per episode.

## Verification (adversarial check, 2026-10-22)

The verifier read every script and the engine, re-ran the code and recomputed the numbers independently. Scripts and logs
are in `verify/`. No file above this section was changed.

### What was checked and holds

- **Re-run.** `verify/rerun.py` imports `run_arms.py` unchanged and re-ran 12 shards (every 9th; 5,605 episodes) under 10 arms:
  as traded, stop, CPPI γ = 5% at 120 / 5 / 1,124 minutes, random seeds 0 and 7, constant 0.97, size 1× and cushion 50.
  All 56,050 rows match the stored rows on every field (`verify/compare_rerun.log`).
- **Independent implementation.** `verify/independent.py` has its own price and funding loader (development window only),
  its own EWMA (recursive filter), its own CPPI chance (`norm.sf`) and its own size cap, on the unchanged engine. It matches
  the stored rows episode for episode (reached, max drawdown, monitor-sold notional, reviews, exposure, return, orders
  cut) for stop, CPPI γ = 5% at T = 120, 5 and 1,124, and size 1×. It also has its own random trim with a different RNG
  (10 seeds). On the subset that trim gives the same CPPI − random gap as the builder's 20 seeds (−2.02 pp against −2.02 pp).
- **Recomputation from stored rows** (`verify/recompute.py`, own weights and percentiles, no `summarize.py` code). The
  sanity baselines, every row of §5.1 and the matched cells (−1.70, +2.86, −4.25 / +2.38, −1.68, −1.50, −4.24 /
  −1.16, −0.92, −3.18) all reproduce. So do the random rate (1.478% of held-book reviews) and the targeting shares
  (CPPI 88.4%, random 46.9–47.0%, size 1× 51.6%, cushion 91.2%; `verify/targeting.log`).
- **Code review.** The `Counted` subclass only counts and changes no accounting. Reviews decide on the minute-`k` open, as
  the stop does, and use the EWMA through the bar that closes at `t`, so there is no look-ahead beyond the engine's own
  convention. Every episode is present exactly once in every arm (asserted). Funding in the window has no duplicates and
  comes from a single exchange. No 2025 data is read. No accounting, weighting or indexing bug was found, so no
  `_fixed.py` copy was needed.

### What does not hold: the interpretation

**1. The CPPI's advantage on "reached" comes from dodging the line, not from smaller losses.** The episodes the CPPI γ = 5%
keeps off the line (reached under the stop alone, not under the CPPI; 4.5% of episodes) end with a median max drawdown of
**9.61%**. 57% of them end in [9.5%, 10%) and 78% at 9% or more. The episodes that random, constant (0.97) and size-1×
trims keep off end at medians of 7.4%, 5.9% and 7.5% (`verify/saved.log`). Matched on the builder's own interference
units, the CPPI loses to every blanket placebo on any drawdown threshold below about 9.5%, and on mean max drawdown
(`verify/thresholds.py`; pp, monitor − family, 200-draw trader bootstrap):

| CPPI γ = 5%, 120 min, vs | matched on | reached (10%) | dd ≥ 9.5% | dd ≥ 9% | dd ≥ 8% | dd ≥ 5% | mean max dd |
|---|---|---|---|---|---|---|---|
| random trim | acted reviews | −1.50 [−1.65, −1.35] | +0.76 [+0.63, +0.88] | +1.54 [+1.38, +1.66] | +2.22 [+2.11, +2.34] | +2.19 [+2.11, +2.28] | +0.13 [+0.12, +0.13] |
| random trim | share sold | −1.68 [−1.81, −1.54] | +0.57 [+0.43, +0.70] | +1.34 [+1.19, +1.48] | +2.03 [+1.91, +2.16] | +2.01 [+1.93, +2.09] | +0.11 [+0.11, +0.12] |
| constant trim | share sold | −1.70 [−1.84, −1.56] | +0.57 [+0.43, +0.68] | +1.43 [+1.28, +1.56] | +2.27 [+2.13, +2.40] | +2.77 [+2.66, +2.89] | +0.12 [+0.12, +0.13] |
| size only | acted reviews | −1.16 [−1.30, −1.02] | +1.06 [+0.93, +1.21] | +1.77 [+1.64, +1.91] | +2.40 [+2.27, +2.54] | +2.57 [+2.40, +2.73] | +0.14 [+0.13, +0.15] |
| vol-free cushion | acted reviews | −1.62 [−1.74, −1.51] | −0.86 [−0.97, −0.75] | −0.55 [−0.64, −0.47] | −0.13 [−0.18, −0.06] | −0.00 [−0.02, +0.03] | −0.02 [−0.02, −0.01] |
| random 1× (paired, same rate and sizes) | — | −1.60 [−1.76, −1.44] | +0.66 [+0.53, +0.79] | +1.43 [+1.30, +1.54] | +2.11 [+1.99, +2.21] | +2.07 [+1.99, +2.15] | +0.12 [+0.11, +0.13] |

γ = 1% and 20% show the same pattern (`verify/thresholds_matched.csv`). The CPPI's trigger is the distance to the 10%
line, so it acts just before the line. It turns would-be stop-outs into near-misses at about 9.6%, and it avoids the lock.
"Keeps more episodes off the line" is literally true. "Targets better" and "knows where to act" are not supported as
harm reduction: at equal interference, the blanket placebos leave fewer episodes with deep drawdowns. Only the vol-free
cushion, another line-aware rule, is beaten on the 9% threshold too.

**2. The "dollars sold" result depends on how episodes are averaged, not only on the unit.** The × capital axis is a mean
of per-episode ratios. For the CPPI, the top 1% of episodes carry 42% of it (constant trim: 14%; max 78× capital;
`verify/units.log`). Pooled dollars, Σ w·sold / Σ w·capital, give the same matched result as the pooled share of notional,
because the two differ by a constant (`verify/units_matched.py`):

| CPPI γ = 5% vs | sold × capital, episode mean (builder) | pooled dollars sold (Σ w·sold / Σ w·capital or / Σ w·incr. notional) | × capital, winsorised at 5× |
|---|---|---|---|
| constant trim, reached | +2.86 [+2.56, +3.11] | **+0.29 [−0.20, +0.64]** | +1.32 [+1.16, +1.48] |
| random trim, reached | +2.38 [+2.16, +2.66] | **+0.07 [−0.42, +0.42]** | +1.16 [+1.01, +1.33] |
| size only, reached | −3.18 [−3.36, −3.00] | −2.82 [−3.24, −2.36] | −2.46 [−2.63, −2.28] |
| constant trim, dd ≥ 9% | +6.37 [+6.07, +6.64] | +3.51 [+3.08, +3.89] | +4.65 [+4.43, +4.84] |
| random trim, dd ≥ 9% | +5.89 [+5.60, +6.19] | +3.24 [+2.77, +3.64] | +4.49 [+4.26, +4.71] |

On line touches, then, constant and random trims "beat the CPPI per dollar" by 2.4 to 2.9 points under the episode
mean and tie under pooled dollars. The CPPI's "win per share of notional" (−1.7) likewise rests on the episode-mean
share. On pooled share the random 1× arm sells about half as much (3.4% against 6.4%), and the comparison becomes the
pooled-dollars column. Neither direction is robust on line touches. On the 9% threshold, constant and random trims
beat the CPPI on every dollar normalisation.

**3. Event against fixed cadence: right sign, overstated size.** At T = 1,124 (equal counted reviews), event − fixed is
−10.10 pp on reached [−10.34, −9.85] but −3.86 [−4.03, −3.70] on dd ≥ 9%, −2.07 [−2.19, −1.95] on dd ≥ 8%, and −0.19 pp
on mean max dd. Most of the 8–11 point gap is line-dodging again. The rest comes from the event monitor's ~908 checks per
episode, which are not counted (caveat 6). With every check counted, the event monitor is the fixed-cadence CPPI at T = 5.
The 5-minute CPPI against the 5-minute vol-free cushion (−1.96 reached) holds at lower thresholds: −1.46 at 9%, −0.69 at 8%.

### Corrected reading

- Every number in §§4–5 is reproduced exactly. The interpretation in §2 and §6.1/6.3/6.4 needs the corrections above.
- At matched acted reviews or share sold, the CPPI monitor touches the 10% line 1.2–1.7 pp less than random, constant or
  size trims. It does so by de-risking just before the line. At the same interference it leaves 1.3–1.8 pp *more*
  episodes past 9% drawdown, 2.0–2.8 pp more past 5–8%, and a 0.11–0.14 pp higher mean max drawdown. What it buys is mainly
  avoided stop-outs and locks, not smaller losses.
- Per dollar sold, the ranking flips with the averaging. Under episode-mean capital units blanket trims win by 2.4 to 2.9 pp;
  under pooled dollars it is a tie.
- Event triggering beats fixed cadence at equal counted reviews by 10.1 pp on line touches, 3.9 pp on 9% drawdowns and
  0.19 pp on mean max drawdown. That rests on counting its ~900 checks per episode as free.
- Before the sealed run, the group should declare the outcome as well as the interference unit. A line-touch outcome
  rewards any rule that watches the line. A drawdown-distribution outcome (for example dd ≥ 8–9%, or mean max dd)
  should be the primary outcome or a co-primary.
