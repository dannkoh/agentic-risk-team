#!/bin/bash
# Pre-trade gate pipeline on the DANA CPU partition. Python runs only through Slurm, never on the login node.
# Submit from the repository root; each stage is sized to what it uses:
#   STAGES=accounts sbatch --cpus-per-task=48 --mem=180G --time=24:00:00 scripts/pretrade/run.sbatch  # real-account rows
#   STAGES=baselines sbatch --cpus-per-task=16 --mem=64G --time=24:00:00 scripts/pretrade/run.sbatch  # and models.pkl
#   STAGES=evaluate sbatch --cpus-per-task=4 --mem=24G scripts/pretrade/run.sbatch
#   STAGES=system sbatch --cpus-per-task=48 --mem=180G --time=24:00:00 scripts/pretrade/run.sbatch    # the risk team, rung by rung
# STAGES=mlp fits the multi-horizon network (optional); SETS=all skips the XGBoost input-group ablation.
# The models train on, and score, the row file ROWS names: the real-account rows unless you set it.
# The accounts stage resumes if stopped; LIMIT=3 replays only the first 3 of its ~108 account batches, as a quick test.
# STAGES=rows builds the sampled-book benchmark into $SAMPLED/rows.parquet; ROWS=$SAMPLED/rows.parquet GROUP= uses it.
# Inputs and outputs live under DATA_ROOT (default data/); set ACCOUNTS, ROWS and RUN to use other folders.
#SBATCH --job-name=pretrade
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=40G
#SBATCH --time=04:00:00
#SBATCH --output=logs/%x-%j.out
set -euo pipefail
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}

MARKET=${MARKET:-$DATA_ROOT/MarketData}       # Binance klines and the 128 features
DATASET=${DATASET:-$DATA_ROOT/gmx-arbitrum}  # GMX orders and Binance funding
ACCOUNTS=${ACCOUNTS:-$DATA_ROOT/runs/accounts}                       # real-account rows, episodes and manifest
ROWS=${ROWS:-$ACCOUNTS/rows_real.parquet}                       # the row file the models train on and score
RUN=${RUN:-$DATA_ROOT/runs/real}                                 # model scores and the evaluation
SAMPLED=${SAMPLED:-$DATA_ROOT/runs/sampled}                      # sampled-book rows, built only by STAGES=rows
GROUP=${GROUP-account}                                          # evaluation resamples whole traders; empty for weeks
PY=${PY:-python3}
THREADS=${SLURM_CPUS_PER_TASK:-8}
export PYTHONPATH=$PWD/scripts

for stage in ${STAGES:?set STAGES to the stages to run, as in the header}; do
  echo "== $stage $(date -u +%FT%TZ) on $(hostname) with $THREADS cores"
  case $stage in
    accounts) $PY -m pretrade.accounts --dataset-root "$DATASET" --market-root "$MARKET" --out "$ACCOUNTS" \
                --workers "${WORKERS:-$((THREADS / 4))}" ${LIMIT:+--limit $LIMIT} ;;
    rows) $PY -m pretrade.rows --market-root "$MARKET" --out "$SAMPLED" --horizons 15 60 120 240 --stride 5 ;;
    baselines) $PY -m pretrade.baselines --rows "$ROWS" --out "$RUN/baselines" --threads "$THREADS" ${SETS:+--sets $SETS} ;;
    mlp) $PY -m pretrade.mlp --rows "$ROWS" --out "$RUN/mlp" --threads "$THREADS" ;;
    evaluate) $PY -m pretrade.evaluate --scores $(ls "$RUN"/baselines/scores.parquet "$RUN"/mlp/scores.parquet 2>/dev/null) \
                --out "$RUN/evaluation" ${GROUP:+--group-column "$GROUP"} ;;
    system) OMP_NUM_THREADS=1 $PY -m pretrade.system --dataset-root "$DATASET" --market-root "$MARKET" --accounts "$ACCOUNTS" \
              --models "$RUN/baselines/models.pkl" --out "$RUN/system" --workers "${WORKERS:-$((THREADS / 4))}" \
              ${LIMIT:+--limit $LIMIT} ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
echo "== done $(date -u +%FT%TZ)"
