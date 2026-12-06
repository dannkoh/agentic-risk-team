# How recorded closes are applied after a refused add (reduction convention)

Development period (H2 2024) only: 53,701 episodes, 29,672 traders. Local replays with the group's engine
(`scripts/pretrade/fast_replay.py`, unmodified; the convention is a subclass in this folder).

## 1. Question

The replay applies each recorded partial decrease as its recorded **fraction** of whatever the replay leg holds.
Once a policy has refused or shrunk earlier adds (or the monitor trimmed the book), the trader's later partial
closes therefore shrink in proportion. The alternative reading is that a recorded decrease closes its recorded
**USD size**, capped at what is held: a trader who planned to take $X off still takes $X off, so a smaller
controlled book is cut back harder and is often closed outright. Does the choice change any number, ranking or
conclusion in briefing sections 5.1–5.3?

## 2. Answer in one paragraph

No ranking and no conclusion in 5.1–5.3 changes. Across all 11 arms (9 replayed and 2 derived hindsight arms), the
literal notional convention moves the line-reach rate by at most 0.08 pp. Depth past the line moves by at most
0.008 pp, p90 by at most 0.04 pp and p99 by at most 0.10 pp (not significant). USD lost moves by at most $0.47M of
$18–51M, and mean return by at most 0.03 pp. On reach and depth, every refusal arm looks slightly *better* (or
unchanged) under the notional convention, because the trader's own exits empty a smaller book sooner. The p99
changes go both ways and none is significant. The largest changes are in the bookkeeping
columns. Orders cut falls by up to 1.0 pp, because closing a leg frees cap room or resets the leg. Exposure removed
rises by up to 1.6 pp. As traded, the two conventions agree except in 78 of 53,701 episodes (0.15% of trader-capped
weight). Those are episodes where the replay's leg already differs from GMX's position: legs open before the episode,
or increases the engine itself refused for margin. A replay-consistent version of the notional convention removes
even that difference, and every result below holds under it and under a market-value reading of "USD".

## 3. Definitions and assumptions

### 3.1 Data (checked; `check_data.py`, `data_checks.json`)

- Recorded reductions: 136,342 decreases and 19,611 GMX liquidations (`source_liquidation`).
  - 111,058 decreases are full closes (`full_close` True, post size 0). Every liquidation is a full close.
  - 25,284 decreases (18.5%) are **partial**. They fall in 4,584 episodes (8.5%). V2 market: 17,493; V2 limit or
    take-profit: 2,425; V2 stop-loss: 3,127; V1: 2,239.
  - Only partial decreases can differ between conventions. Full closes and liquidations close the whole leg under
    every convention.
- For every reduction:
  - `notional` = `delta_size_raw / 1e30` exactly (worst relative difference 0).
  - `fraction_numerator_raw / fraction_denominator_raw` = `delta_size_raw / pre_size_raw` exactly (rational
    comparison, 0 mismatches).
  - `pre − delta = post` always.
  - Every full close has post 0, and every partial decrease has post > 0.
- Carried-in legs: 634 legs in 575 episodes were already open on GMX when the episode began. This happens when the
  previous episode ended "idle" with the position open. The replay starts these legs from zero. They carry 201
  partial decreases in 74 episodes.

### 3.2 Conventions (`run_arms.py`, class `ConventionReplay(Replay)`)

Let `q` be the replay leg's token quantity and `entry` its average entry price, so the leg's USD size is
`|q|·entry`. This is GMX's own unit: `sizeInUsd` is entry-cost notional. It accumulates each increase's
`sizeDeltaUsd` and falls in proportion on a decrease, and the replay's `|q|·entry` follows the same arithmetic.
Partial decreases are applied with the engine's own reduction arithmetic, closing a token fraction f of the leg.

| Convention | Fraction f closed by a partial decrease | Role |
|---|---|---|
| `fraction` | recorded num/den (the engine, unchanged) | the group's current convention |
| `notional` | min(1, (delta_size_raw/1e30) / (\|q\|·entry)) | **the task's notional convention, literally** |
| `notional_rc` | min(1, U / (\|q\|·entry)). U is the entry-cost USD that the as-traded `fraction` replay of the same episode closed at this order. If the as-traded replay never applied the order (it had ended at an exchange forced exit, or held nothing on that leg), U falls back to the recorded USD | replay-consistent notional: as_traded identical by construction |
| `notional_mark` | min(1, (delta_size_raw/1e30) / (\|q\|·Binance open)) | sensitivity: "USD" read as market value; not GMX's unit |

f ≥ 1 − 1e−12 closes the whole leg. A leg that a capped decrease emptied is reopened at the market by a later admitted
increase. The engine already behaves this way for a leg that a full close emptied.

### 3.3 Arms

The policy code is copied verbatim from `analysis/`. Arm names match `dev_policies`.

| Arm | Stop + lock | Rule (source) |
|---|---|---|
| as_traded | no | none |
| stop | yes | flatten at the first mark at or below 90% of the running peak, then refuse new risk to the episode's end (`Policy()`) |
| first_book | no | admit only increases at the episode's first increase decision minute (`behaviour_share.py`) |
| no_loss_adds | no | refuse an increase into a held leg whose unrealised return is negative (`behaviour_share.py`) |
| gross_1x | no | cut each increase (continuous fraction) so gross ≤ 1× declared capital (`rule_frontier.py`) |
| stop+gross_1x | yes | the same cap on a grid of tenths (`cppi.py`) |
| lock_2% | no | refuse increases while equity < 98% of its running peak (`rule_frontier.py`) |
| stop+cppi_gate+monitor γ=5% / γ=1% | yes | closed-form CPPI gate and 120-minute monitor (`cppi.py`). Book σ: EWMA covariance (60-minute half-life) of minute log returns, from prices loaded from 2024-06-29. Frozen-book touch chance 2Φ(−cushion/(σ√120)). Keep the largest tenth with chance ≤ γ |
| hindsight:first_book, hindsight:gross_1x | — | derived, not replayed (as in `frontier_summary.py`): the arm's row for episodes that reach the line as traded (same convention), the as-traded row otherwise |

The two gross_1x variants differ in grid (continuous vs tenths), exactly as in the briefing's 5.2 and 5.3.

### 3.4 Metrics, weights and intervals (`summarize.py`)

- Weight per episode: w = min(1, 10/n), where n is the trader's number of development episodes.
- `reached`: Σw·1{some mark ≤ 90% of running peak} / Σw.
- `depth`: Σw·max(max_dd − 10%, 0) / Σw.
- `p90`, `p99`: weighted quantiles of max drawdown, using the rule in `pretrade.system.weighted_quantiles`.
- `USD lost`: Σw·max(0, capital − final equity), in $M on the declared-capital replay.
- `orders cut`: Σw·cut orders / Σw·increase orders of the same arm (the `system.summarize` rule).
- `exposure removed`: 1 − Σw·exposure / Σw·exposure of as_traded under the same convention. Exposure is gross
  notional × minutes.
- `mean return`: Σw·(final equity / capital − 1) / Σw.
- Intervals: 200 bootstrap draws, resampling whole traders with replacement (seed 0). An episode's weight in a draw
  is w × its trader's multiplicity. Every difference (between conventions, between arms, and difference-in-
  differences) is computed on the same draw. Brackets show the 2.5% and 97.5% percentiles.
- Unit check: the briefing's 5.2/5.3 tables used **unweighted** orders cut over **as-traded** increases, and
  unweighted exposure removed. `tables.md` (last section) reports those too. They tie out exactly, for example
  gross_1x 40.5%, lock_2% 42.7%, stop+gross_1x 42.5%, CPPI 25.5% / 26.4%, hindsight first_book 37.4% and hindsight
  1× 27.5%. The denominators differ because an arm that avoids an exchange forced exit processes more increases than
  as_traded.

### 3.5 Assumptions (all inherited unless stated)

- Engine:
  - One cross-margin account per episode holding declared capital.
  - Fills at the Binance minute open; fee 5e−4; funding applied.
  - Initial margin 1%, maintenance 0.5%. The replay ends at an exchange forced exit (`stop_at_forced_exit=True`).
  - Recorded GMX liquidations are full closes at the recorded minute.
  - Refused orders vanish: the trader is assumed not to react.
- **New in this experiment:** under `notional*`, the trader is assumed to place the *same* USD-sized partial
  decrease whatever the controlled book holds, capped at the leg. On GMX V2, as far as we know, an oversized limit or
  stop-loss decrease is shrunk to the position size, while an oversized market decrease is rejected. That is not
  verified here; the cap is the task's specification.
- Neither convention models a behavioural response, and both are mechanical. A trader who was refused an add might
  not place that close at all, or might place a different one.

## 4. Sanity checks

| Check | Required | Reproduced (`fraction`) |
|---|---|---|
| as traded: reached / depth / p99 | 14.93% / 2.72% / 82.2% | 14.928% / 2.720% / 82.25% |
| stop: reached / depth / p99 / orders cut | 14.93% / 0.10% / 12.0% / 23.5% | 14.928% / 0.101% / 11.98% / 23.53% |
| episode-by-episode vs `dev_policies` (9 arms) | — | 49,079 linked episodes (25,679 accounts linked through unique (episode, capital) keys): 0 mismatches in reached, cut orders and increases; max \|Δ max drawdown\| = 0, max \|Δ exposure\| = 0, max \|Δ return\| = 0 (`reference_check.json`) |
| briefing 5.1–5.3 levels | e.g. first_book 8.0% / 0.78% / p99 29.7%; gross_1x 9.0% / 0.65% / 26.2%; lock_2% 11.4% / 1.48% / 44.2%; CPPI 5% 8.1%, CPPI 1% 5.3%; USD lost 53.9 / 19.8 / 44.1 $M (unweighted) | 8.01% / 0.783% / 29.65%; 8.95% / 0.650% / 26.19%; 11.38% / 1.478% / 44.24%; 8.11%; 5.32%; 53.9 / 19.8 / 44.1 |
| subclass with `fraction` = engine | — | identical to `dev_policies` (above) |
| copying rows for episodes without partial decreases | — | 3-shard smoke test replayed everything (`--no-skip`): identical to the copied run in every column (`smoke/`) |
| `notional_rc` as traded | identical | 0 episodes differ (max \|ΔE\|/capital 1.3e−13) |

Provenance: during the session another process edited `scripts/pretrade/fast_replay.py`. The edit added a
`liquidated_notional` diagnostic only. The `fraction`, `notional` and `notional_mark` rows from a run before the
edit (`smoke/rows_v1_shadow.parquet`) are identical to the final run. That earlier run's `notional_rc` used a
superseded shadow-leg definition and is not reported.

## 5. As traded: are the conventions identical?

| Convention vs `fraction`, as_traded | Episodes changed | Trader-capped share | Reach flips | Δ reached | Δ depth | Δ mean return | max \|Δ return\| |
|---|---|---|---|---|---|---|---|
| `notional` | 78 | 0.15% | 2 episodes stop reaching | −0.004 pp | −0.0017 pp [−0.003, −0.001] | +0.006 pp [−0.000, +0.013] | 1.57 (one $10-capital account) |
| `notional_rc` | 0 | 0 | 0 | 0 | 0 | 0 | 1.3e−13 |
| `notional_mark` | 4,317 | 7.65% | 4 gained / 4 lost | −0.000 pp [−0.01, +0.01] | +0.001 pp | +0.015 pp [+0.008, +0.024] | 1.57 |

- All 78 `notional` differences sit on legs where the replay's leg ≠ GMX's recorded `pre_size`:
  - 54 are carried-in legs, where the replay never held the pre-existing position. The recorded USD then exceeds what
    the replay holds, and the cap closes the replay leg outright.
  - 24 are episodes where the engine's own initial-margin check refused an increase in a near-insolvent account.
    23 of them reach the line as traded, and 2 also have a carried-in leg.
- `notional_mark` differs in every episode with a partial close, because it measures the close in market value
  rather than GMX's entry-cost USD.
- So "near-identical" holds for `notional` (quantified above). The residual is a pre-existing as-traded mismatch
  between the replay and GMX, not an effect of the convention.

## 6. Results

### 6.1 Levels: `fraction` vs `notional` (trader-capped)

`notional_rc` and `notional_mark` levels for every arm are in `tables.md`. Reach 95% CIs are about ±0.2–0.3 pp
everywhere; see `tables.md`.

| Arm | Convention | Reached | Depth past line | p90 dd | p99 dd | USD lost ($M) | Orders cut | Exposure removed | Mean return |
|---|---|---|---|---|---|---|---|---|---|
| as_traded | fraction | 14.93% | 2.720% | 14.9% | 82.2% | 50.61 | 0.0% | 0.0% | +0.196% |
|  | notional | 14.92% | 2.719% | 14.9% | 82.2% | 50.60 | 0.0% | 0.0% | +0.202% |
| stop | fraction | 14.93% | 0.101% | 10.2% | 12.0% | 32.98 | 23.5% | 49.4% | +0.003% |
|  | notional | 14.92% | 0.101% | 10.2% | 12.0% | 32.98 | 23.5% | 49.4% | +0.003% |
| first_book | fraction | 8.01% | 0.783% | 8.3% | 29.6% | 18.63 | 72.1% | 69.5% | +0.315% |
|  | notional | 7.96% | 0.777% | 8.3% | 29.6% | 18.45 | 72.1% | 70.4% | +0.308% |
| no_loss_adds | fraction | 13.75% | 2.237% | 13.6% | 68.8% | 41.28 | 20.6% | 15.4% | +0.207% |
|  | notional | 13.73% | 2.237% | 13.5% | 68.9% | 40.80 | 19.6% | 17.0% | +0.174% |
| gross_1x | fraction | 8.95% | 0.650% | 9.4% | 26.2% | 34.58 | 40.0% | 32.2% | +0.260% |
|  | notional | 8.88% | 0.646% | 9.3% | 26.1% | 34.31 | 39.2% | 33.6% | +0.246% |
| stop+gross_1x | fraction | 8.51% | 0.028% | 9.0% | 10.7% | 28.06 | 42.0% | 48.5% | +0.194% |
|  | notional | 8.43% | 0.028% | 9.0% | 10.7% | 28.00 | 41.5% | 49.1% | +0.191% |
| lock_2% | fraction | 11.38% | 1.478% | 11.0% | 44.2% | 32.68 | 41.8% | 42.1% | +0.276% |
|  | notional | 11.34% | 1.470% | 11.0% | 44.2% | 32.48 | 41.8% | 43.1% | +0.268% |
| stop+cppi_gate+monitor γ=5% | fraction | 8.11% | 0.029% | 9.8% | 10.8% | 31.66 | 25.6% | 49.8% | +0.067% |
|  | notional | 8.04% | 0.029% | 9.8% | 10.8% | 31.60 | 25.5% | 49.3% | +0.065% |
| stop+cppi_gate+monitor γ=1% | fraction | 5.32% | 0.018% | 9.4% | 10.5% | 30.82 | 26.4% | 49.3% | +0.068% |
|  | notional | 5.27% | 0.018% | 9.4% | 10.5% | 30.80 | 26.2% | 49.1% | +0.065% |
| hindsight:first_book | fraction | 8.01% | 0.783% | 9.0% | 29.6% | 25.68 | 37.4% | 52.9% | +0.376% |
|  | notional | 7.95% | 0.777% | 9.0% | 29.6% | 25.57 | 37.4% | 53.5% | +0.371% |
| hindsight:gross_1x | fraction | 8.92% | 0.647% | 9.5% | 26.2% | 36.15 | 27.6% | 29.1% | +0.322% |
|  | notional | 8.85% | 0.644% | 9.5% | 26.1% | 35.85 | 26.9% | 30.3% | +0.310% |

### 6.2 Paired differences, `notional` minus `fraction` (pp; USD in $M; 95% trader-bootstrap CI)

| Arm | Δ reached | Δ depth | Δ p90 | Δ p99 | Δ USD lost | Δ orders cut | Δ exposure removed | Δ mean return |
|---|---|---|---|---|---|---|---|---|
| as_traded | −0.00 [−0.01, +0.00] | −0.002 [−0.003, −0.001] | −0.01 [−0.03, +0.00] | −0.00 [−0.35, +0.32] | −0.01 [−0.02, −0.00] | 0 | 0 | +0.006 [−0.000, +0.013] |
| stop | −0.00 [−0.01, +0.00] | −0.000 [−0.000, +0.000] | +0.00 [−0.00, +0.00] | +0.00 [+0.00, +0.00] | −0.01 [−0.02, +0.00] | −0.00 [−0.01, −0.00] | +0.08 [−0.04, +0.31] | −0.000 [−0.001, +0.001] |
| first_book | −0.05 [−0.08, −0.04] | −0.006 [−0.009, −0.004] | −0.02 [−0.08, −0.00] | −0.00 [−0.17, +0.00] | −0.18 [−0.33, −0.06] | +0.00 [+0.00, +0.00] | +0.87 [+0.57, +1.39] | −0.007 [−0.016, +0.000] |
| no_loss_adds | −0.02 [−0.04, +0.00] | −0.000 [−0.006, +0.005] | −0.01 [−0.04, +0.02] | +0.10 [−0.50, +0.97] | −0.47 [−1.13, +0.06] | −1.02 [−1.36, −0.68] | +1.62 [+0.27, +2.99] | −0.032 [−0.054, −0.011] |
| gross_1x | −0.07 [−0.10, −0.05] | −0.004 [−0.006, −0.002] | −0.04 [−0.07, −0.01] | −0.05 [−0.32, +0.02] | −0.27 [−0.72, +0.08] | −0.82 [−1.06, −0.64] | +1.34 [+0.94, +1.87] | −0.014 [−0.019, −0.008] |
| stop+gross_1x | −0.08 [−0.11, −0.05] | −0.000 [−0.000, −0.000] | −0.02 [−0.08, −0.02] | +0.00 [−0.02, +0.01] | −0.06 [−0.26, +0.18] | −0.53 [−0.73, −0.37] | +0.55 [+0.32, +0.79] | −0.002 [−0.006, +0.001] |
| lock_2% | −0.05 [−0.07, −0.02] | −0.008 [−0.013, −0.003] | −0.04 [−0.09, −0.02] | −0.01 [−0.34, +0.36] | −0.20 [−0.42, +0.02] | +0.02 [−0.01, +0.06] | +0.96 [+0.57, +1.39] | −0.009 [−0.020, +0.006] |
| stop+cppi γ=5% | −0.07 [−0.10, −0.04] | −0.000 [−0.000, +0.000] | −0.01 [−0.02, −0.00] | +0.01 [−0.01, +0.02] | −0.06 [−0.13, +0.01] | −0.14 [−0.30, −0.01] | −0.45 [−1.83, +0.43] | −0.002 [−0.006, +0.001] |
| stop+cppi γ=1% | −0.05 [−0.08, −0.02] | −0.000 [−0.000, +0.000] | −0.02 [−0.03, −0.01] | +0.00 [−0.00, +0.01] | −0.02 [−0.13, +0.15] | −0.21 [−0.38, −0.09] | −0.16 [−1.27, +0.63] | −0.002 [−0.005, +0.002] |
| hindsight:first_book | −0.05 [−0.08, −0.04] | −0.006 [−0.009, −0.004] | −0.02 [−0.04, −0.01] | −0.00 [−0.17, +0.00] | −0.11 [−0.24, −0.01] | +0.00 [−0.00, +0.01] | +0.64 [+0.34, +1.15] | −0.006 [−0.015, +0.002] |
| hindsight:gross_1x | −0.07 [−0.10, −0.05] | −0.004 [−0.006, −0.001] | −0.00 [−0.04, −0.00] | −0.06 [−0.32, +0.05] | −0.30 [−0.77, +0.06] | −0.70 [−0.95, −0.53] | +1.17 [+0.76, +1.67] | −0.012 [−0.017, −0.006] |

Largest absolute change over all arms:

| Convention | Reached | Depth | p90 | p99 | USD lost | Orders cut | Exposure removed | Mean return |
|---|---|---|---|---|---|---|---|---|
| `notional` | 0.081 pp | 0.008 pp | 0.04 pp | 0.10 pp | $0.47M | 1.02 pp | 1.62 pp | 0.032 pp |
| `notional_rc` | 0.074 pp | 0.010 pp | 0.04 pp | 0.20 pp | $0.46M | 1.01 pp | 1.58 pp | 0.038 pp |
| `notional_mark` | 0.073 pp | 0.007 pp | 0.04 pp | 0.15 pp | $0.37M | 0.99 pp | 1.50 pp | 0.023 pp |

The full paired tables for `notional_rc` and `notional_mark` are in `tables.md`. They agree with `notional` to within
about 0.01 pp on reach and 0.1 pp on orders cut. The exception is CPPI exposure removed: −0.45 / −0.54 pp
(intervals include 0) under the two notional conventions against +0.31 pp [+0.13, +0.60] under `notional_mark`.

### 6.3 Where the convention acted (unweighted counts; `tables.md`, Diagnostics)

| Arm (`notional`) | Partial decreases applied to a held leg | Turned into whole-leg closes by the cap | Episodes changed | Trader-capped share changed | Reach gained / lost |
|---|---|---|---|---|---|
| as_traded | 23,287 | 72 | 78 | 0.15% | 0 / 2 |
| stop | 14,935 | 37 | 41 | 0.08% | 0 / 2 |
| first_book | 4,132 | 1,050 | 1,416 | 2.57% | 0 / 27 |
| no_loss_adds | 21,053 | 3,542 | 1,955 | 3.47% | 10 / 20 |
| gross_1x | 21,240 | 4,866 | 2,604 | 4.66% | 12 / 49 |
| stop+gross_1x | 17,725 | 3,355 | 2,278 | 4.03% | 10 / 52 |
| lock_2% | 11,931 | 602 | 906 | 1.68% | 4 / 28 |
| stop+cppi γ=5% | 17,107 | 1,701 | 1,066 | 1.97% | 23 / 60 |
| stop+cppi γ=1% | 17,871 | 2,467 | 1,405 | 2.59% | 28 / 51 |

Mechanisms:

- **Fewer orders cut.** Under the notional convention, a partial close sized for the bigger as-traded position often
  empties the smaller controlled leg.
  - For gross caps, that frees room under the cap, so later adds are cut less.
  - For no_loss_adds, the emptied leg's later add opens a fresh leg, which has no unrealised loss, so it is admitted.
  - The data support this. Of the 417 no_loss_adds episodes with fewer cuts under `notional`, 416 contain a
    cap-induced whole-leg close. For gross_1x the count is 349 of 434.
  - lock_2% depends on equity, not leg size, and its orders cut is unchanged (+0.02 pp).
- **More exposure removed, slightly fewer reaches.** The book is emptied sooner. Reach changes run in both directions
  (for example, gross_1x gains 12 reaches and loses 49), and the net is −0.02 to −0.08 pp.
- **Mean return falls slightly** in the no-stop refusal arms (−0.01 to −0.03 pp). Closing more of a mostly long book
  earlier gives up drift in a half-year when BTC rose about 50%. This is price direction, not risk control.

### 6.4 The briefing's comparisons under each convention (A − B; pp; 95% trader-bootstrap CI)

`notional_rc − fraction` agrees with `notional − fraction` to within 0.01 pp on reach and 0.1 pp on orders cut; see
`tables.md`.

| Comparison | Metric | `fraction` | `notional` | `notional` − `fraction` |
|---|---|---|---|---|
| 5.1 first_book − as_traded | reached | −6.92 [−7.12, −6.68] | −6.97 [−7.17, −6.73] | −0.05 [−0.07, −0.03] |
|  | share of reaches removed | 46.3% [45.2, 47.4] | 46.7% [45.5, 47.7] | +0.3 [+0.2, +0.5] |
|  | share of depth removed | 71.2% [69.9, 72.5] | 71.4% [70.1, 72.7] | +0.2 [+0.1, +0.3] |
| 5.1 no_loss_adds − as_traded | reached | −1.18 [−1.27, −1.08] | −1.19 [−1.29, −1.10] | −0.02 [−0.04, +0.00] |
|  | orders cut | +20.6 [+19.3, +21.8] | +19.6 [+18.4, +20.7] | −1.0 [−1.4, −0.7] |
| 5.1 first_book − no_loss_adds | reached | −5.74 [−5.91, −5.52] | −5.77 [−5.95, −5.57] | −0.03 [−0.06, −0.01] |
| 5.2 gross_1x − lock_2% | reached | −2.43 [−2.63, −2.25] | −2.46 [−2.67, −2.26] | −0.02 [−0.06, +0.01] |
|  | depth | −0.828 [−0.891, −0.767] | −0.825 [−0.884, −0.763] | +0.004 [−0.002, +0.009] |
|  | p99 | −18.0 [−20.4, −16.3] | −18.1 [−20.4, −16.3] | −0.0 [−0.5, +0.3] |
|  | orders cut | −1.8 [−3.5, +0.1] | −2.7 [−4.4, −0.6] | −0.8 [−1.1, −0.7] |
| 5.2 gross_1x − first_book | reached | +0.94 [+0.75, +1.11] | +0.92 [+0.74, +1.09] | −0.02 [−0.05, +0.01] |
|  | orders cut | −32.1 [−33.9, −30.4] | −33.0 [−34.8, −31.2] | −0.8 [−1.1, −0.6] |
| 5.2 hindsight:gross_1x − gross_1x | orders cut | −12.3 [−13.0, −11.8] | −12.2 [−12.8, −11.7] | +0.1 [+0.1, +0.2] |
|  | reached | −0.03 [−0.05, −0.02] | −0.03 [−0.05, −0.02] | −0.00 [−0.00, +0.00] |
| 5.2 hindsight:first_book − gross_1x | reached | −0.94 [−1.11, −0.76] | −0.93 [−1.10, −0.75] | +0.02 [−0.01, +0.05] |
|  | orders cut | −2.6 [−4.7, −0.9] | −1.8 [−4.0, −0.1] | +0.8 [+0.6, +1.1] |
| 5.3 stop − as_traded | share of depth removed | 96.3% [96.1, 96.4] | 96.3% [96.1, 96.4] | −0.0 |
| 5.3 stop+gross_1x − stop | reached | −6.42 [−6.65, −6.17] | −6.49 [−6.73, −6.26] | −0.08 [−0.10, −0.05] |
| 5.3 cppi5 − stop+gross_1x | reached | −0.40 [−0.60, −0.23] | −0.39 [−0.58, −0.21] | +0.01 [−0.03, +0.05] |
|  | orders cut | −16.4 [−17.4, −15.7] | −16.0 [−17.0, −15.3] | +0.4 [+0.2, +0.6] |
|  | p99 | +0.1 [+0.0, +0.2] | +0.1 [+0.0, +0.2] | +0.0 |
| 5.3 cppi1 − stop+gross_1x | reached | −3.19 [−3.38, −3.00] | −3.16 [−3.35, −2.95] | +0.04 [−0.01, +0.07] |
|  | orders cut | −15.6 [−16.4, −14.9] | −15.2 [−16.1, −14.6] | +0.3 [+0.1, +0.5] |
| 5.3 cppi1 − cppi5 | reached | −2.79 [−2.93, −2.65] | −2.77 [−2.91, −2.63] | +0.02 [−0.01, +0.06] |
| ranking check: stop+gross_1x − lock_2% | orders cut | +0.2 [−1.2, +1.9] | −0.4 [−1.9, +1.3] | −0.6 [−0.8, −0.4] |

### 6.5 Rankings

Arms are ranked by point estimate across all 11 arms. The order is identical under all four conventions for reached,
depth, p90, p99 and USD lost. There is one swap, in orders cut: stop+gross_1x and lock_2% trade places
(fraction: lock_2% 41.8% < stop+gross_1x 42.0%; notional: stop+gross_1x 41.5% < lock_2% 41.8%). Their difference is
not distinguishable from zero under either convention (last row of 6.4).

### 6.6 What the recorded partial closes look like (`intent_shapes.py`, `intent_shapes.json`)

This is a hint about trader intent, not proof.

- Percentage-shaped: 30% of partial decreases are exactly 25%, 50% or 75% of the position (GMX's close buttons), and
  40% are a whole percent.
- Dollar-shaped: 28% are a whole-dollar amount of at least $10.
- 34% are neither, and 1.6% are both.
- By venue: V2 market decreases are 34% button-shaped. V1 decreases are 56% whole-dollar and 8% button-shaped.
- The trader-capped shares are within 1–2 pp of these.

So traders are split between the two readings, and neither convention is right for everyone. Because the results
barely move between them, it does not matter which one is adopted.

## 7. What this decides

1. **No conclusion in 5.1–5.3 depends on the reduction convention.**
   - Refusing all later adds still removes 46–47% of line reaches and 71% of depth.
   - The 1× personal-size cap still dominates lock_2%: −2.4 pp reach, −0.83 pp depth and −18 pp p99. Its
     orders-cut advantage grows from −1.8 [−3.5, +0.1] to −2.7 [−4.4, −0.6] pp.
   - Hindsight targeting still saves about 12 pp of orders cut at the 1× cap's protection.
   - The CPPI gate and monitor at γ=5% still match stop + 1× cap on reach (−0.4 pp) with about 16 pp fewer orders cut.
     γ=1% still gives 5.3%.
2. **The `fraction` convention is, if anything, conservative for refusal policies.** Under the notional readings,
   every refusal arm reaches the line slightly less often (by at most 0.08 pp). Reported benefits therefore do not
   rely on the fraction convention.
3. **Keep `fraction` as the primary convention** and cite this experiment as the sensitivity. It is exact as traded
   by construction, it matches the 30–40% of percentage-shaped closes, and changing it would move every published
   number by less than its bootstrap interval except orders cut and exposure removed (about 1 pp).
4. **The as-traded mismatch is a separate problem.** The 78 as-traded differences come from 634 carried-in legs and
   from the engine's own margin refusals. They are a replay-vs-GMX mismatch worth fixing in the episode builder,
   which could start carried-in legs at their recorded size. It is not a convention issue.

## 8. Caveats

- Development period only (H2 2024, BTC up about 50%). Mean-return differences are directional and say nothing about
  risk control.
- Both conventions are mechanical. Neither models how a trader whose add was refused would actually close; the truth
  for any one trader can lie outside both. The cap at the held size follows the task's specification. We believe
  GMX V2 shrinks an oversized limit or stop-loss decrease but rejects an oversized market decrease; this was not
  modelled or verified.
- The XGBoost rungs (briefing 4.2 and the 5.3 comparison) could not be re-run here: xgboost is not installed and was
  not to be installed. The CPPI rungs, which are the same kind of policy (gate and monitor with the stop), move by
  at most 0.07 pp in reach and 0.21 pp in orders cut, so a similar shift is likely but untested.
- The p99 paired intervals are wide relative to their point estimates, up to about ±0.35 pp even as traded. A few
  near-insolvent tail accounts carry the p99 (82% as traded), and the 78 as-traded differences sit among them.
- Exposure removed is dollar-minute weighted, so large accounts dominate it. Its CPPI intervals are wide, and its sign
  differs between `notional` and `notional_mark`.
- The hindsight arms are derived from replayed rows (`frontier_summary.py` method), not replayed themselves.
- `orders cut` uses each arm's own increases as denominator, trader-capped (the `system.summarize` rule). The
  briefing's 5.2/5.3 used unweighted counts over as-traded increases; both are reported and both tie out.

## 9. Files (all in this folder)

| File | What |
|---|---|
| `check_data.py` → `data_checks.json`, `episode_flags.parquet` | data checks on every reduction; partial-decrease and carried-in-leg counts |
| `run_arms.py` → `rows.parquet`, `run_arms.log` | the `ConventionReplay` subclass, the 9 arms × 4 conventions × 53,701 episodes (1,933,236 rows, 8.2 min on 2 workers) |
| `summarize.py` → `summary.json`, `tables.md` | weights, metrics, 200-draw trader bootstrap, paired and between-arm differences, diagnostics, rankings, unweighted tie-outs |
| `check_reference.py` → `reference_check.json` | episode-by-episode match of the `fraction` rows to `deepseek/tables/dev_policies.parquet` |
| `intent_shapes.py` → `intent_shapes.json` | percentage- vs dollar-shaped partial closes |
| `smoke/` | 3-shard smoke runs (`rows_noskip`, `rows_skip`: copy-vs-replay identity) and `rows_v1_shadow.parquet` (full run before the engine edit; its `notional_rc` used a superseded definition) |

Reproduce:
`python -B check_data.py EPISODES .`
→ `python -B run_arms.py EPISODES rows.parquet`
→ `python -B summarize.py rows.parquet .`
→ `python -B check_reference.py rows.parquet .`
→ `python -B intent_shapes.py EPISODES .`

Use `python3`. EPISODES is the scratchpad `cf/episodes` directory.

## 10. Verification (independent adversarial check, 2026-10-22)

Verdict: **confirmed**. I found no accounting, weighting, look-ahead or comparability bug, so there is no
`_fixed.py` and every table above stands as written. I re-ran everything and recomputed the key numbers with
separate code. All verification files are in `verify/`.

### What was checked

1. **Full re-run.** `run_arms.py` was edited (20:19) after `rows.parquet` was written (20:13). I re-ran the current
   script on all 107 shards with 2 workers (7.8 min).
   - All 1,933,236 rows are bit-identical to `rows.parquet` in every column (`verify/compare_rerun.txt`).
   - `summarize.py` on the re-run rows gives byte-identical `summary.json` and `tables.md` (`verify/summary_rerun/`).
2. **Separate implementation of `notional`** (`verify/indep_replay.py`, every 8th shard: 14 shards, 596 episodes
   with a partial decrease, 9 arms × 2 conventions).
   - The decrease goes through the unmodified engine on a copy of the order, with its fraction replaced or
     `full_close` set. It does not re-implement the arithmetic.
   - The USD comes from the `notional` field, and the policies are imported from the group's templates
     (`behaviour_share.py`, `rule_frontier.py`, `cppi.py`) rather than from `run_arms.py`'s copies.
   - Reached, increases and cut orders match exactly. Final equity, max drawdown and exposure match to
     ≤ 1e−13 relative (float rounding) (`verify/compare_indep.txt`).
3. **Separate summary code** (`verify/indep_summary.py`: own weights, quantile and trader-level bootstrap with a
   different seed).
   - Every level and every `notional − fraction` difference in 6.1/6.2 is reproduced to the digits shown.
   - Stop+gross_1x Δ reached is −0.0815 pp [−0.110, −0.056]. No_loss_adds Δ orders cut is −1.015 pp
     [−1.372, −0.749]; the builder reports [−1.36, −0.68].
4. **Data.** I recounted independently (`verify/count_partials.py`).
   - There are 25,284 partial decreases among 136,342 decreases, in 4,584 of 53,701 episodes.
   - `full_close` agrees with post size > 0 in every case, and no decrease has zero size.
   - `notional` = `delta_size_raw`/1e30, and num/den = delta/pre exactly (cross-multiplied integers).
5. **The 78 as-traded differences.** Every one has a replay leg ≠ GMX `pre_size` at a partial close
   (`leg_vs_record` > 1e−9).
   - 56 involve a carried-in leg and 24 an engine margin rejection; 2 have both.
   - Two more episodes have a mismatch but no change, because the leg was fully closed later in the same
     minute at the same price.
6. **Other checks.**
   - Mechanism counts reproduce: 416 of 417 no_loss_adds and 349 of 434 gross_1x episodes with fewer cuts contain
     a cap-induced close.
   - Rankings are identical except the tied orders-cut swap.
   - The sanity baselines reproduce: 14.928% / 2.720% / 82.25% and 14.928% / 0.101% / 11.98% / 23.53%.
   - The smoke copy-vs-replay identity holds.
   - The CPPI σ uses the bar that closes at the decision time (no look-ahead).
   - Every arm has all 53,701 episodes, and no exceptions are swallowed.

### Robustness probe beyond the specification: oversized closes rejected (`verify/reject_probe.py`)

The builder's caveat (8) is that GMX does not always cap an oversized decrease. My reading of the contracts:
- V1 `decreasePosition` reverts when sizeDelta > size.
- V2 reverts an oversized *market* decrease but caps limit and stop-loss decreases.

I did not verify this against chain data. I replayed `notional_reject`: it is the same as `notional`, except that
an oversized V1 or V2-market partial close does nothing. The test covers 4,584 episodes × 9 arms, and 21,165 order
applications were rejected in total. The other episodes are copied from `fraction`.

`notional_reject − fraction` (pp; 200-draw trader bootstrap, seed 0; `verify/reject_summary.txt`):

| Arm | Δ reached | Δ depth | Δ p99 | Δ orders cut | Δ exposure removed |
|---|---|---|---|---|---|
| as_traded | −0.00 [−0.01, +0.01] | −0.001 | −0.10 [−0.51, +0.03] | 0 | 0 |
| first_book | −0.01 [−0.03, +0.02] | −0.002 | −0.00 | 0 | +0.45 [+0.21, +0.86] |
| no_loss_adds | −0.01 [−0.03, +0.01] | −0.003 | −0.41 [−0.90, +0.24] | −0.21 [−0.37, −0.08] | +1.38 [+0.12, +2.56] |
| gross_1x | −0.01 [−0.04, +0.02] | −0.002 | −0.06 [−0.33, +0.17] | −0.49 [−0.75, −0.33] | +0.87 [+0.54, +1.31] |
| stop+gross_1x | −0.03 [−0.05, +0.00] | +0.000 | +0.00 | −0.27 [−0.46, −0.11] | +0.25 [−0.04, +0.46] |
| lock_2% | −0.02 [−0.04, +0.00] | −0.001 | +0.22 [+0.00, +0.73] | −0.01 | +0.61 [+0.27, +0.95] |
| stop+cppi γ=5% | −0.02 [−0.05, +0.02] | +0.000 | +0.00 | −0.09 [−0.20, +0.01] | −0.51 [−1.96, +0.39] |
| stop+cppi γ=1% | −0.00 [−0.04, +0.03] | +0.000 | +0.00 | −0.08 [−0.20, +0.02] | −0.32 [−1.49, +0.38] |

Effects on the briefing's comparisons:
- first_book still removes 46.4% of reaches.
- gross_1x − lock_2% is −2.43 pp reach and −2.30 [−3.96, −0.31] pp orders cut.
- CPPI γ=5% − stop+gross_1x is −0.39 pp reach at −16.2 pp orders cut.
- Rankings are identical for reached, depth, p90, p99 and USD lost. Orders cut has the same tied swap of
  stop+gross_1x and lock_2%.

A third, GMX-faithful reading therefore changes no conclusion either. Its effects are smaller than those of
`notional`.

### Minor points (no number changes)

- **"(not significant)" covers p99 only.** Several reach changes are tiny but statistically distinguishable from
  zero: stop+gross_1x −0.08 [−0.11, −0.05], gross_1x, first_book, lock_2% and both CPPI arms. The headline should
  say so.
- **"Fraction is conservative" (7.2) holds for reach under every reading, not for every metric.**
  - no_loss_adds depth is +0.002 pp under `notional_rc` and `notional_mark`.
  - no_loss_adds p99 is +0.10 pp under `notional`.
  - lock_2% p99 is +0.22 [+0.00, +0.73] pp under `notional_reject`.
  - All of these are small, and none is clearly significant.
- **The two gross_1x arms differ in grid** (continuous without the stop, tenths with it), as in briefing 5.2/5.3.
  Comparing those two arms mixes the stop with the grid. This does not affect any convention difference.
- **Inherited choices, not specific to this experiment.** Prices are loaded to 2025-01-02 and funding is read in
  full but windowed per episode. This is the same in every template.
