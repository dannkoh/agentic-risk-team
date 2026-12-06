# Does more training data help the liquidation model? 1x, 1.5x and 2x

The midterm's liquidation model (`liquidation_hazard/fit_models.py`) trains on episodes that start in July–September
2024 (113,818 rows) and is scored on October–December 2024. The collateral ledger stopped at July 2024, so there is no
more data of that kind. This experiment extends the ledger back to the start of 2024. It then refits every midterm model
on 1x, 1.5x and 2x the July–September rows and scores all of them on the same test quarter.

`learning_curve/` went down from 100% to 5% of the same quarter. This experiment goes up, with earlier months.

## Design

- **More data means earlier months.** For scale x, training uses episodes that start from the latest day d with
  rows in [d, 2024-10-01) ≥ x × the July–September rows (`fit_models.py scale=<x>`). On the real data 2x is expected
  near 1 April 2024 and 1.5x near mid-May, depending on Q2 volume. The job prints the dates it chose. Rows are
  built from 2024-01-01, so 2x is reachable even if Q2 is quieter than Q3.
- **Same test rows.** The test quarter is unchanged and identical across scales (`compare.py` asserts it).
- **Like-for-like baseline is `scale=1` on the new rows, not the midterm.** Because the rows now start in January,
  trader-history inputs for July–December decisions see more earlier episodes than in the midterm, where history
  started cold on 1 July. That changes test inputs for every scale equally. The midterm numbers are shown only as a
  reference column. The gap between them and `scale=1` measures the longer history, not the data size.
- **Weights.** Each trader counts at most 10 decisions per calendar quarter in training (per period in test), so
  training weight grows in proportion to rows. With July–September only, this is the midterm's weighting exactly.
- **Everything else unchanged.** Same features, models, 20% validation traders (seed 5), iteration and C selection,
  test bootstrap, placebo, permutation importance, calibration and clipping budgets.
- **No 2025 data.** GMX records, prices and funding are all read only up to 2025-01-01. Episodes still open at
  that point, or flat for less than 24 hours before it, are dropped because their end is unknown.

## Code changes outside this folder (defaults reproduce the midterm)

- `real_collateral/common.py`: paths and window from `RC_SCRIPTS`, `RC_CF`, `RC_WORK`, `RC_EPISODES`, `RC_START`,
  `RC_END`. Funding is read for every year in the window, not only 2024.
- `real_collateral/run_shards.py`, `parse_records.py`: episodes from `RC_EPISODES`. Workers come from `RC_WORKERS`.
  `RC_LEDGER_ONLY=1` skips the policy arms, which this experiment does not need.
- `liquidation_hazard/build_rows.py`: `RC_CODE` and `HZ_WORK` paths. Adds `quarter` and `wperiod` and caps weights
  per quarter.
- `liquidation_hazard/fit_models.py`: `scale=<x>`, plus `HZ_WORK` and `HZ_RESULTS`. The tag is `_scale<x>`.

## Run (DANA, from the repository root)

```bash
OUT=/nfs-stor/<you>/data_scale RC_CF=<folder holding klines/ and funding/> \
  sbatch --output=/nfs-stor/<you>/data_scale/%x-%j.out experiments/midterm_followups/data_scale/job.sbatch
```

Stages: `episodes` → `ledger` → `rows` → `fit` → `compare`. Pick some with `STAGES="fit compare"`. `LIMIT=3` exports
only three account shards as a quick test. Check `episodes/summary.json` first: `h2_episodes` should be close to
the midterm's 53,701.

Output: `$OUT/comparison/comparison.md`. For every target (y24, y_ep, y_half), test subset (all, in band) and model, it
gives the AUROC at 1x, 1.5x and 2x, with paired 1.5x−1x and 2x−1x differences in AUROC, log loss and Brier and their
trader-bootstrap intervals. It also gives clipping-budget capture, calibration, the trader-history placebo, grouped
permutation importance and model selection, side by side. The full per-scale tables are in `$OUT/hazard/results/tables_scale*.md`.

## Tested so far

On a synthetic row file only: `fit_models.py` at all three scales and `compare.py` end to end, plus the rule for
episodes at the 2025 cutoff. The exporter, ledger and row stages need the GMX and Binance data, so they have only been
compiled. Run `LIMIT=3` first.

The 1x/1.5x/2x run is done: CIAI job 387557, results in `results/comparison.md` and `results/comparison.json`.

# Tables 4, 5 and 6 of the midterm report at 1x, 2x and 5x

One-page summary with every table side by side across sizes: `summary_of_datascale.md`.

The midterm's three result tables rerun with 1x, 2x and 5x the July–September training rows. Results:
`results/tables/tables.md` (all three tables at each size) and `results/tables/tables.json`. CIAI jobs 389356–389361,
code at commit f4467a8, output on the cluster in `$DATA_ROOT/scale_tables/`.

| Size | Training episodes start | Training rows | Traders |
|---|---|---|---|
| 1x | 2024-07-01 | 112,058 | 23,308 |
| 2x | 2024-03-20 | 226,515 | 44,387 |
| 5x | 2023-07-01 | 560,662 | 118,301 |

Every size is scored on the same 83,857 October–December decisions and 19,162 scoring-quarter episodes.

- **Table 4 (rules)** replays the rules over each size's own window, from its first training day to 2024-12-31. 1x keeps
  the report's July–December half-year. Random refusal is matched to the 10x cap within each window. No model is used.
- **Table 5 (model)** refits every row at each size. Decisions before GMX V2 stop orders existed (about August 2023)
  get the no-resting-order value for Rest.
- **Table 6 (gates)** takes each size's gate thresholds from its own training rows, so the same threshold refuses a
  different share of orders at each size: 16/37/50% at 1x, 23/43/53% at 2x, 30/50/59% at 5x. Compare policies within
  a size, not across sizes column by column. Caps, the trim and the perfect-foresight probe do not depend on a model
  and are replayed once.

The 1x numbers come from rebuilt data: 53,381 development episodes against the report's 53,701, and 19,162
scoring-quarter episodes against 19,421. The difference comes from the rebuild and from dropping 30 rows on legs
already open when the data starts. Expect them to be close to the report but not identical.

Files: `job_tables.sbatch` (stages), `submit_tables.sh` (queues them as dependent sbatch jobs), `replay.py` (policy
replays), `tables.py` (writes the tables). Rerun from the repository root with:

    OUT=/nfs-stor/<you>/scale_tables RC_CF=$DATA_ROOT/cf/ \
      SHARDS=$DATA_ROOT/runs/accounts/shards.json \
      bash experiments/midterm_followups/data_scale/submit_tables.sh

`LIMIT=3` runs three account shards as a test; `SCALES="1 2 5"` sets the sizes. Rebuilding only the tables from saved
replays: `STAGES=tables` through `job_tables.sbatch`.
