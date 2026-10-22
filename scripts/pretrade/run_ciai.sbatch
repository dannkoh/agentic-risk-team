#!/bin/bash
# Build multi-horizon frozen-book rows, fit baselines and the MLP, then evaluate, on the DANA CPU partition.
# Data and outputs live on /nfs-stor: Lustre /l/users is being rebuilt (migration deadline 26 Oct 2026).
# Submit from the code folder that holds scripts/, sizing each stage to what it uses:
#   rows=$(STAGES=rows sbatch --parsable --export=ALL --cpus-per-task=8 --mem=40G scripts/pretrade/run_ciai.sbatch)
#   base=$(STAGES=baselines sbatch --parsable --export=ALL --cpus-per-task=16 --mem=24G -d afterok:$rows scripts/pretrade/run_ciai.sbatch)
#   mlp=$(STAGES=mlp sbatch --parsable --export=ALL --cpus-per-task=16 --mem=24G -d afterok:$rows scripts/pretrade/run_ciai.sbatch)
#   STAGES=evaluate sbatch --export=ALL --cpus-per-task=4 --mem=16G -d afterok:$base:$mlp scripts/pretrade/run_ciai.sbatch
#SBATCH --job-name=pretrade
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=40G
#SBATCH --time=04:00:00
#SBATCH --output=/nfs-stor/daniel.koh/risk-baselines/logs/%x-%j.out
set -euo pipefail

BASE=/nfs-stor/daniel.koh/risk-baselines
MARKET=/nfs-stor/daniel.koh/ML815/MarketData
RUN=${RUN:-$BASE/runs/peak}
PY=$BASE/.venv/bin/python
THREADS=${SLURM_CPUS_PER_TASK:-8}
export PYTHONPATH=$PWD/scripts

# Real GMX books: REPLAYS lists replay output folders (run_replay.sbatch); the 'real' stage builds their rows,
# and with REAL=1 the baselines and MLP also score them, written next to the sampled-book scores.
REPLAYS=${REPLAYS:-}
EXTRA=()
[ "${REAL:-0}" = 1 ] && EXTRA=(--extra "real=$RUN/real/rows_real.parquet")
# TRAIN_REAL=1 also adds the real train/validation books to training, weighted equally with the sampled books.
[ "${TRAIN_REAL:-0}" = 1 ] && EXTRA+=(--train-extra "$RUN/real/rows_real.parquet")

for stage in ${STAGES:-rows baselines mlp evaluate}; do
  echo "== $stage $(date -u +%FT%TZ) on $(hostname) with $THREADS cores"
  case $stage in
    rows) $PY -m pretrade.rows --market-root "$MARKET" --out "$RUN/rows" --horizons 15 60 120 240 --stride 5 ;;
    real) $PY -m pretrade.real_books --market-root "$MARKET" --replay $REPLAYS --out "$RUN/real" ;;
    baselines) $PY -m pretrade.baselines --rows "$RUN/rows" --out "$RUN/baselines" --threads "$THREADS" "${EXTRA[@]}" ;;
    mlp) $PY -m pretrade.mlp --rows "$RUN/rows" --out "$RUN/mlp" --threads "$THREADS" "${EXTRA[@]}" ;;
    evaluate) $PY -m pretrade.evaluate --scores "$RUN/baselines/scores.parquet" "$RUN/mlp/scores.parquet" --out "$RUN/evaluation" ;;
    evaluate_real) $PY -m pretrade.evaluate --scores "$RUN/baselines/scores_real.parquet" "$RUN/mlp/scores_real.parquet" \
                     --out "$RUN/evaluation-real" --split development_test --group-column window_id ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
echo "== done $(date -u +%FT%TZ)"
