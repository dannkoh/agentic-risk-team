# Table 8 of the midterm report: tasks 1-4

The first four items of the midterm's plan for the final report (Table 8), run on CIAI. Results and the full write-up go
in `results/` and `summary_of_table8.md` once the jobs finish.

| Task | What | Code |
|---|---|---|
| 1 | Ledger from 2021; liquidation model retrained on 2021-2023 with full trader histories and history rates shrunk towards the pooled rate; settings chosen on January-June 2024 by forward-chained blocks with overlapping outcomes purged | `fit8.py`, `shrink.py`, `assemble8.py` |
| 2 | Fixed-position label as a second target; the half-loss gate kept as a baseline; one primary cost measure fixed in advance | `fit8.py` (targets y24, y_frozen24, y_half), `replay8.py` (gate G5), this file |
| 3 | Development half-year (July-December 2024) scored once by the retrained models; the sealed period stays sealed | `score8.py`, `replay8.py`, `report8.py` |
| 4 | Reaction to refusal estimated from GMX's cancellations; every policy bracketed between refused orders that vanish and refused orders that return | `refusal/estimate.py`, `resubmit.py`, `replay8.py`, `report8.py` |

## Fixed in advance (before any retrained model was replayed)

- **Primary cost measure: exposure removed** (notional × minutes held that the account no longer holds). It is the only
  one of the three measures that covers gates, the trim and the account stop alike, and it is the measure on which the
  midterm's tree gate failed the test against the account stop. Orders refused and notional refused are reported as
  secondary measures. Decided on 2026-11-30.
- **The sealed period (January 2025 to August 2026) is not scored here.** It stays sealed until every modelling choice,
  including the agents of tasks 5-7, is fixed. Nothing in this folder reads data from 2025 or later.
- **The test** is the midterm's (Section 4.4): at equal intervention cost the gate must cause fewer liquidations or lose
  less collateral than the best rule and than random refusal, with a 95% interval on the paired difference that excludes
  zero.
- **Selection** uses only January-June 2024 (three blocks of two months, each fitted on everything that ended, outcome
  window included, before the block starts). The development half-year is used once, after every choice is made.

## Design

- **Data.** Episodes from 2021-01-01 to 2024-12-31 that end by 2025-01-01, rebuilt with the data-scale pipeline
  (`data_scale/export_episodes.py`, the real-collateral ledger, `liquidation_hazard/build_rows.py` with
  `HZ_SPLIT=2024-07-01`), so 'train' is every episode before the development half-year and trader histories start in 2021.
- **Shrinkage.** Each of the three history rates becomes (k + m × pooled) / (n + m), with the pooled rate taken over every
  trader's episodes that ended by the episode's start. m ∈ {0, 2, 5, 20} is chosen once, on the tree gate's pooled block
  log loss, and used for every model, so all gates read the same history. m = 0 is the midterm's raw rates.
- **Models.** Trees (leaf settings and iterations chosen on the blocks) and logistic regression (C chosen on the blocks) on
  A, A+S and A+S+T, plus the recalibrated barrier probability, for three targets: y24, y_frozen24, y_half.
- **Replays.** The midterm's engine and policies: 14 leverage caps, the trim, caps with the trim, the account stop at
  0.25K and 0.5K with and without the trim, five gates (tree, position-only, barrier, logistic, half-loss) at eight
  thresholds each, three gates with the trim, random refusal and perfect foresight matched to the tree gate. Thresholds
  come from the selection half-year. Task 3 replays the whole development half-year with the retrained gates; task 4
  replays the midterm's scoring quarter with the midterm-style 1x gates of the data-scale run.
- **Refusals that return** (`resubmit.py`). Each gate-level refusal is also replayed (a) returning at once and admitted
  (upper bracket), and (b) returning as GMX's refused traders did: with the estimated probability, after a delay drawn from
  the observed delays, and passing through the same policy again. The return model is fitted on V2 market increase
  orders that GMX's keepers cancelled before 2025, against executed ones, also within cells of account, asset and hour
  volatility.

## Running

```bash
OUT=/nfs-stor/<you>/table8 SCALE_OUT=/nfs-stor/<you>/scale_tables bash experiments/midterm_followups/table8/submit8.sh
```

Stages and dependencies are listed at the top of `job8.sbatch` and `submit8.sh`.
