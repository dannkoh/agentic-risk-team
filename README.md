# Cryptocurrency Agentic Risk Team

A risk team for retail perpetual-futures traders. A pre-trade gate sizes each order and a live monitor manages the exposure already held. Every GMX BTC/ETH trader from 2021 to 2026, replayed on Binance minute prices, is the test environment.

Everything about the design and the current results is in **[docs/design.md](docs/design.md)**.

## Layout

| Path | What it holds |
|---|---|
| `scripts/gmx/` | Readers for GMX V1 (2021–23) and V2 (2023–) orders, same-block ordering, and the exact account engine |
| `scripts/pretrade/` | Rows (sampled books and real accounts), the fast replay, the models, evaluation, and `run.sbatch` |
| `tests/` | Unit and end-to-end tests |

## Running on DANA

Python runs only through Slurm, never on the login node. From the repository root:

```bash
STAGES=rows sbatch --cpus-per-task=8 --mem=40G scripts/pretrade/run.sbatch                        # sampled books
STAGES=accounts sbatch --cpus-per-task=48 --mem=180G --time=24:00:00 scripts/pretrade/run.sbatch  # real accounts
STAGES="baselines mlp" REAL=1 TRAIN_REAL=1 sbatch --cpus-per-task=16 --mem=64G scripts/pretrade/run.sbatch
STAGES="evaluate evaluate_real" sbatch --cpus-per-task=4 --mem=24G scripts/pretrade/run.sbatch
```

Set `RUN` and `ACCOUNTS` to your own output folders. The data paths are in `run.sbatch` and in Section 3 of the design.

## Tests

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
PYTHONPATH=scripts .venv/bin/python -m unittest discover -s tests
```

## Working together

Changes reach `main` through pull requests, with tests passing. The sealed block (2025 onward) is not scored until the final evaluation.
