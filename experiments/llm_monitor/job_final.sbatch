#!/bin/bash
# FINAL TEST: the monitoring agent on January-August 2026 (sealed period opened, UNSEAL_FINAL_TEST=1, decided
# 2026-12-03), memory = episodes starting in 2025. Data from job_final_data.sbatch. Scored episodes: every 2026
# episode of a trader sample (pick_traders.py). Queue all steps with dependencies:
#   OUT=/nfs-stor/<you>/final_test bash experiments/llm_monitor/submit_final.sh
# STEP=prep     pick the traders, build the 2025 memory, offline smoke on the new data (no LLM)
# STEP=reflect  reflection notes on 2025 episodes (Qwen)
# STEP=run ARM=none|raw|reflected  the monitor arm on the sampled traders (Qwen)
#SBATCH --job-name=llmfinal
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=2-00:00:00
set -euo pipefail
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}

REPO=$PWD
EXP=$REPO/experiments
PY=${PY:-python3}
OUT=${OUT:?set OUT}
SCALE_OUT=${SCALE_OUT:-$DATA_ROOT/scale_tables}
RES=$OUT/llm_monitor
COMMON="--gamma 0.05 --cadence 120 --exit 0.5 --db $RES/memory.sqlite"

export UNSEAL_FINAL_TEST=1 LLM_THINKING=${LLM_THINKING:-off}
export PYTHONPATH=$REPO/scripts LIQ_FIXES=AB OMP_NUM_THREADS=1
export RC_SCRIPTS=$REPO/scripts RC_CODE=$EXP/real_collateral RC_CF=${RC_CF:-$DATA_ROOT/cf}
export RC_EPISODES=$OUT/episodes RC_WORK=$OUT/real_collateral RC_START=2024-12-30 RC_END=2026-09-01
export HZ_WORK=$SCALE_OUT/hazard HZ_MODELS=$SCALE_OUT/hazard/models_scale1.pkl POL_SPLIT=2026-01-01
export LLM_ENV_FILE=${LLM_ENV_FILE:-$REPO/.env}
mkdir -p "$RES"
cd "$EXP/llm_monitor"
echo "== $STEP ${ARM:-} $(date -u +%FT%TZ) on $(hostname)"

case $STEP in
  prep)
    [ -s "$RES/traders.json" ] || $PY -B pick_traders.py --episodes "$RC_EPISODES" --mem-from 2025-01-01 --split 2026-01-01 \
        --returning "${RETURNING:-350}" --new "${NEW:-200}" --out "$RES/traders.json"
    [ -s "$RES/memory.sqlite" ] || $PY -B run_monitor.py build --out "$RES" $COMMON --mem-from 2025-01-01 --mem-to 2026-01-01 \
        --workers "$SLURM_CPUS_PER_TASK"
    $PY -B run_monitor.py smoke --out "$RES/smoke" $COMMON --traders "$RES/traders.json" --shards 20 --workers "$SLURM_CPUS_PER_TASK" ;;
  reflect)
    $PY -B run_monitor.py reflect --out "$RES" $COMMON --first "${NOTES:-1000}" --flagged-share 0.5 --request-limit 15 \
        --workers "${WORKERS:-4}" ;;
  run)
    $PY -B run_monitor.py run --out "$RES/arm_${ARM:?set ARM}" $COMMON --memory "$ARM" --screen 0.05 --request-limit 15 \
        --traders "$RES/traders.json" --workers "${WORKERS:-2}" ;;
  *) echo "unknown STEP $STEP"; exit 2 ;;
esac 2>&1 | tee -a "$RES/${STEP}${ARM:+_$ARM}.log"
echo "== done $(date -u +%FT%TZ)"
