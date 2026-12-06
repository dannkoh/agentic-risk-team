# Cryptocurrency Agentic Risk Team

Retail traders on GMX, a decentralised perpetual futures exchange, post little collateral behind large positions. In the second half of 2024, 18.6% of their trading episodes contain a liquidation and $85M of posted collateral is lost. This repository holds the code and the experiment records behind our study of a risk team that sits between the trader and the exchange. It acts before an order is admitted, while a position is held and after an episode ends, and each learned or agentic member is paired with a simpler numerical counterpart that it must beat. The testbed replays the orders of 232,338 traders on Binance one-minute prices, with a collateral ledger and a simulator validated against GMX's own liquidations.

The final report will be added to [`docs/`](docs/) once it is submitted, next to the project proposal and the midterm report. Its main findings are these.

- Simple rules do most of the work. A trim every 15 minutes avoids 78% of liquidations without refusing an order, yet saves only 12% of the collateral lost.
- A closed-form barrier probability ranks liquidations almost as well as learned models, and neither five times the training data, 128 market features tested against a shuffled placebo nor trader histories from 2021 changes this much.
- A tree gate avoids more liquidations than a leverage cap refusing as many orders but saves no more collateral.
- Within matched cells, 68% of orders that GMX refuses are followed by another within five minutes. With immediate returns every refusal policy loses its effect on collateral, whereas the trim and an account stop do not rely on refusals.
- A language-model monitor with an episodic memory of 2025, scored on January to August 2026, shows no benefit over the deterministic monitor it can override, and it read the reflected notes too rarely to test reflection.

## Layout

| Path | What it holds |
|---|---|
| `scripts/gmx/` | Readers for GMX V1 vault events (2021 to 2023) and V2 position changes (2023 on), same-block ordering and the account engine |
| `scripts/pretrade/` | Real-account rows, the fast replay, the baseline models, evaluation and the risk team replayed rung by rung (`run.sbatch`, design in [`docs/design.md`](docs/design.md)) |
| `experiments/` | One folder per study, each with its code, job scripts and a `README.md` or `results.md` that records how it ran and what it found |
| `analysis/` | Cross-study tables and summaries |
| `tests/` | Unit and end-to-end tests for the readers, the engine, the replay and the monitor |
| `docs/` | The project proposal, the midterm report (source and PDF) and the design of the pre-trade pipeline |

## Where each result comes from

| Result in the report | Study folders |
|---|---|
| Rules over the development half-year | `experiments/liquidation_engine`, `experiments/real_leverage_cap`, `experiments/lock_and_cadence`, `experiments/midterm_followups/account_stop`, `experiments/midterm_followups/dense_caps` |
| The liquidation model on the scoring quarter | `experiments/liquidation_hazard`, `experiments/midterm_followups/split_scores`, `experiments/midterm_followups/frozen_label` |
| Gates against rules at equal cost | `experiments/liquidation_policy`, `experiments/midterm_followups/table8`, `experiments/midterm_followups/collateral_gate`, `experiments/midterm_followups/g4_gate`, `experiments/money_gate` |
| Protection when refused traders return | `experiments/midterm_followups/table8` (`resubmit.py`, `refusal/`), `experiments/reduction_convention`, `experiments/census` |
| More training data, market features and retraining | `experiments/midterm_followups/data_scale`, `experiments/midterm_followups/market128`, `experiments/midterm_followups/table8` |
| The language-model monitor with memory | `experiments/llm_monitor` (`final_results/`, `smoke_results/`) |
| The check on the memory year | `experiments/llm_monitor` (`veto_check.py`, `veto_check_results/`) |
| The collateral ledger and the simulator | `experiments/real_collateral`, `experiments/liquidation_engine` |

The other folders hold the supporting checks. `liquidation_isolation` asks whether the learned model's gain on the barrier probability's middle cases is real, `liquidation_stops` whether a trader's resting orders add to the model, `liquidation_market` and `feature_families` whether market features do, `trader_persistence` whether there is a trader-level state worth learning, `wallet_chain` what happens across a wallet's episodes, `monitor_placebos` whether the deterministic monitor adds anything a trim does not, and `midterm_followups/inference`, `learning_curve`, `model_capacity`, `trial_register` and `liquidation_timing` cover the resampling, learning curves, model size, the register of every trial run and when liquidations happen.

## Setup

Python 3.12. On Linux the CPU build of torch comes from the PyTorch index.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
source .venv/bin/activate
```

The code finds the repository itself and reads its data from `DATA_ROOT`, which defaults to `data/` in the repository. Other settings are environment variables.

| Variable | Meaning |
|---|---|
| `DATA_ROOT` | Folder with the input data and the shared intermediate files (default `data/`) |
| `OUT` | Output folder of a job script, required by most of them |
| `PY` | Python interpreter for job scripts (default `python3`) |
| `LIQ_FIXES` | The two corrections A and B of the simulated-liquidation engine, on by default (`AB`) |
| `UNSEAL_FINAL_TEST=1` | Opens the sealed period, set only by the monitor's jobs on 2025 and 2026 |
| `CLUSTER`, `CLUSTER_REPO` | `user@host` and the repository's path there, for the two split-scores helpers that run jobs over ssh |

The language-model monitor reads its model settings from `.env` in the repository. Copy [`.env.example`](.env.example) and fill it in. It works with any OpenAI-compatible server or with a hosted provider through [Pydantic AI](https://ai.pydantic.dev).

## Data

The data are not in the repository. The code expects them under `DATA_ROOT` as follows.

| Folder | Contents |
|---|---|
| `gmx-arbitrum/` | The public GMX V1 vault events and V2 position changes on Arbitrum, with Binance funding settlements, as a collection with `_control/manifests` |
| `MarketData/` | Binance one-minute candles of the BTC and ETH USDT-margined perpetuals in `pre_processed/` and the 128 market features in `features/` |
| `cf/` | The candles and funding the collateral replay reads (`klines/`, `funding/`) |

The candles are Binance's public data from January 2021 to August 2026. Each study writes its large intermediate files to its own `work/` folder, which is not tracked, so a study downstream of another needs that study's `work/` folder first. The `README.md` or `results.md` of each folder names its inputs.

## Running

The job scripts are Slurm scripts. Submit them from the repository root, where their logs go to `logs/`. Their `#SBATCH --partition` and `--qos` lines name the cluster the experiments ran on, so change them for yours. The core pipeline runs in stages.

```bash
STAGES=accounts sbatch --cpus-per-task=48 --mem=180G --time=24:00:00 scripts/pretrade/run.sbatch
STAGES="baselines evaluate system" SETS=all sbatch --cpus-per-task=48 --mem=180G --time=24:00:00 scripts/pretrade/run.sbatch
```

`accounts` replays every account as traded and writes the rows, `baselines` fits the formula, the logistic regression and XGBoost, `evaluate` scores them and `system` replays the risk team rung by rung on the development period. Each study folder says how its own jobs were run.

## Periods and the sealed test

Episodes are assigned to periods by their start. Training is 2021 to 2023 and validation January to June 2024. Models and policies are developed on the half-year from July to December 2024, fitted on its first quarter and scored on its second. January 2025 to August 2026 is sealed. The agents alone are scored on it, with 2025 as their memory and January to August 2026 as their test, which was run once. The replay code refuses to read the sealed period unless `UNSEAL_FINAL_TEST=1` is set (`experiments/real_collateral/common.py`).

## Tests

```bash
PYTHONPATH=scripts python -m pytest -q
```

## Known issues

These are recorded here rather than changed, because the reported numbers came from this code.

- The liquidation engine's own builder tables (`experiments/liquidation_engine/tables.md`, `results.json` and `paper.json`) come from the engine before corrections A and B. The corrected tables are `verify/tables_fixed.md` and `verify/results_fixed.json`, and every other study uses the corrected engine.
- In the split-scores table, `y_frozen24` is the engine's fixed-position label in every adapter except `liq_market`, which uses that study's own label from Binance price touches on fewer rows, so its scores are not directly comparable with the others (`experiments/midterm_followups/split_scores/results.md`).
- `experiments/midterm_followups/table8/refusal/estimate.py` counts every cancellation whose reason `classify_reason` does not recognise as a refusal by GMX, and it leaves out V1 rows without a usable timestamp.
- The check on the memory year selects episodes by their start in 2025. 641 of them run into 2026 and read 2026 prices, and dropping them moves the AUROCs by at most 0.004 (`experiments/llm_monitor/veto_check_results/README.md`).
- In `experiments/llm_monitor/score_veto.py` the cut-off for the boosted-trees predictor is set from a model fitted on the first 70% of the memory and applied to scores from a model fitted on all of it. The other predictors use one model for both.
- Studies read intermediate files from other studies' `work/` folders, for example `liquidation_hazard/work/rows.parquet` and `midterm_followups/frozen_label/work/frozen_labels.parquet`, and `split_scores/collect.py` needs the `.npz` score draws that its `run.py` writes. None of these are tracked, so a study reruns only after its upstream steps.

## Authors and licence

Daniel Koh Ji Yang and Arham Riaz, Mohamed bin Zayed University of Artificial Intelligence. The code is released under the [MIT licence](LICENSE).
