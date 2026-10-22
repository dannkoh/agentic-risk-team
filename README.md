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
STAGES=accounts sbatch --cpus-per-task=48 --mem=180G --time=24:00:00 scripts/pretrade/run.sbatch  # real-account rows
STAGES=baselines sbatch --cpus-per-task=16 --mem=64G --time=24:00:00 scripts/pretrade/run.sbatch  # these two can run
STAGES=mlp sbatch --cpus-per-task=16 --mem=64G --time=24:00:00 scripts/pretrade/run.sbatch        # at the same time
STAGES=evaluate sbatch --cpus-per-task=4 --mem=24G scripts/pretrade/run.sbatch
```

The models train on, and score, the one row file that `ROWS` names: the real-account rows unless you set it. Set `BASE` (or `ACCOUNTS`, `ROWS` and `RUN`) to folders you own and add `--output=<your folder>/%x-%j.out`. The data paths are in `run.sbatch` and in Section 3 of the design.

## Tests

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
PYTHONPATH=scripts .venv/bin/python -m unittest discover -s tests
```

## Working together

Changes reach `main` through pull requests, with tests passing. The sealed block (2025 onward) is not scored until the final evaluation.
