#!/bin/bash
# Pre-trade gate pipeline on the DANA CPU partition. Python runs only through Slurm, never on the login node.
# Submit from the repository root; each stage is sized to what it uses:
#   STAGES=rows sbatch --cpus-per-task=8 --mem=40G scripts/pretrade/run.sbatch              # sampled books
#   plan=$(STAGES=plan sbatch --parsable --cpus-per-task=8 --mem=16G scripts/pretrade/run.sbatch)
#   real=$(STAGES=accounts sbatch --parsable --array=0-2 --cpus-per-task=16 --mem=96G --time=12:00:00 \
#          -d afterok:$plan scripts/pretrade/run.sbatch)                                      # real-account rows
#   STAGES=merge sbatch --cpus-per-task=4 --mem=48G -d afterok:$real scripts/pretrade/run.sbatch
#   STAGES="baselines mlp" REAL=1 TRAIN_REAL=1 sbatch --cpus-per-task=16 --mem=64G scripts/pretrade/run.sbatch
#   STAGES="evaluate evaluate_real" sbatch --cpus-per-task=4 --mem=24G scripts/pretrade/run.sbatch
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

BASE=${BASE:-/nfs-stor/daniel.koh/risk-baselines}
MARKET=${MARKET:-/nfs-stor/daniel.koh/ML815/MarketData}       # Binance klines and the 128 features
DATASET=${DATASET:-/nfs-stor/daniel.koh/Datasets/gmx-arbitrum}  # GMX orders and Binance funding
RUN=${RUN:-$BASE/runs/peak}                                     # sampled-book rows and model outputs
ACCOUNTS=${ACCOUNTS:-$BASE/runs/accounts}                       # real-account rows
PY=${PY:-$BASE/.venv/bin/python}
THREADS=${SLURM_CPUS_PER_TASK:-8}
export PYTHONPATH=$PWD/scripts

# REAL=1 also scores the real-account rows; TRAIN_REAL=1 adds their train/validation rows to training,
# weighted equally with the sampled books.
EXTRA=()
[ "${REAL:-0}" = 1 ] && EXTRA=(--extra "real=$ACCOUNTS/rows_real.parquet")
[ "${TRAIN_REAL:-0}" = 1 ] && EXTRA+=(--train-extra "$ACCOUNTS/rows_real.parquet")

for stage in ${STAGES:-rows baselines mlp evaluate}; do
  echo "== $stage $(date -u +%FT%TZ) on $(hostname) with $THREADS cores"
  case $stage in
    rows) $PY -m pretrade.rows --market-root "$MARKET" --out "$RUN/rows" --horizons 15 60 120 240 --stride 5 ;;
    plan) $PY -m pretrade.accounts plan --dataset-root "$DATASET" --out "$ACCOUNTS" ${LIMIT_SHARDS:+--limit-shards $LIMIT_SHARDS} ;;
    accounts) $PY -m pretrade.accounts shard --dataset-root "$DATASET" --market-root "$MARKET" --out "$ACCOUNTS" \
                --task "${SLURM_ARRAY_TASK_ID:-0}" --tasks "${SLURM_ARRAY_TASK_COUNT:-1}" --workers "${WORKERS:-4}" ;;
    merge) $PY -m pretrade.accounts merge --out "$ACCOUNTS" ;;
    baselines) $PY -m pretrade.baselines --rows "$RUN/rows" --out "$RUN/baselines" --threads "$THREADS" "${EXTRA[@]}" ;;
    mlp) $PY -m pretrade.mlp --rows "$RUN/rows" --out "$RUN/mlp" --threads "$THREADS" "${EXTRA[@]}" ;;
    evaluate) $PY -m pretrade.evaluate --scores "$RUN/baselines/scores.parquet" "$RUN/mlp/scores.parquet" --out "$RUN/evaluation" ;;
    evaluate_real) $PY -m pretrade.evaluate --scores "$RUN/baselines/scores_real.parquet" "$RUN/mlp/scores_real.parquet" \
                     --out "$RUN/evaluation-real" --split development_test --group-column account ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
echo "== done $(date -u +%FT%TZ)"
