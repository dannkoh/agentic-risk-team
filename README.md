# Cryptocurrency Agentic Risk Team

A risk team for retail perpetual-futures traders. A pre-trade gate decides how much of each proposed order an account can take, and a live monitor manages the exposure already held. The test environment is every GMX BTC/ETH trader from 2021 to 2026, replayed on Binance minute prices.

The design is in [docs/pretrade-real-book-design-review-2026-10-22.md](docs/pretrade-real-book-design-review-2026-10-22.md). The target, label and current results are in [docs/pretrade-target-and-data-spec-2026-10-21.md](docs/pretrade-target-and-data-spec-2026-10-21.md).

## Layout

| Path | What it holds |
|---|---|
| `scripts/gmx/` | Reading GMX orders. `v1_vault_events.py` reads GMX V1 (2021–23) and `v2_position_changes.py` reads GMX V2 (2023–); these are two GMX exchanges with different event formats, and both are needed. `ordering.py` fixes same-block order. `engine.py` and `replay.py` are the exact Decimal account engine, kept as the reference. |
| `scripts/pretrade/rows.py` | Sampled books on real price paths, labels, and the 128 market features. |
| `scripts/pretrade/accounts.py` | Real-account rows: every trader's history in episodes, declared capital, replayed as traded. |
| `scripts/pretrade/fast_replay.py` | The float64 replay used at scale, tested against the exact engine. |
| `scripts/pretrade/baselines.py`, `mlp.py`, `evaluate.py` | Formula baselines, logistic regression, XGBoost, our multi-horizon MLP, and the evaluation. |
| `scripts/pretrade/run.sbatch` | Every stage on the cluster, with submission commands in its header. |
| `tests/` | Unit and end-to-end tests. |
| `output/` | Result summaries and the design-review evidence. |

The data-collection tooling, the S3 pilot and the September monitor draft are not used here. They are preserved on the `codex/gmx-mac-studio-handoff` branch.

## Data (DANA, readable by the cscc-users group)

| Path | Contents |
|---|---|
| `/nfs-stor/daniel.koh/Datasets/gmx-arbitrum` | GMX V1/V2 orders and Binance funding, with checksummed manifests in `_control/manifests` |
| `/nfs-stor/daniel.koh/ML815/MarketData` | Binance USD-M BTC/ETH 1-minute klines for 2021-01-01 to 2026-08-31, plus the 128 features per symbol |
| `/nfs-stor/daniel.koh/risk-baselines/runs/peak/rows` | Sampled-book rows (train, validation, development_test, sealed_test) |
| `/nfs-stor/daniel.koh/risk-baselines/runs/accounts` | Real-account rows (`rows_real.parquet`), episodes and manifest |

## Running

Python runs only through Slurm (partition `cscc-cpu-p`, QoS `cscc-cpu-qos`, at most three jobs at once), never on the login node. Submit from the repository root:

```bash
STAGES=rows sbatch --cpus-per-task=8 --mem=40G scripts/pretrade/run.sbatch
```

The header of `scripts/pretrade/run.sbatch` lists every stage:
- sampled rows;
- the real-account plan, array and merge;
- baselines and the MLP, with or without real rows in training;
- evaluation.

Each person or agent should write to their own run folder by setting `RUN`, and `ACCOUNTS` for real-account rows.

## Tests

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
PYTHONPATH=scripts .venv/bin/python -m unittest discover -s tests
```

## Working together

- Changes reach `main` through pull requests, with tests passing and a command that runs on the cluster.
- The sealed block (2025-01-01 onward) is not scored until the final evaluation.
- Label statistics are never computed on it.
