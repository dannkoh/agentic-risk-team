#!/bin/bash
# FINAL TEST DATA: opens the sealed period (UNSEAL_FINAL_TEST=1, decided 2026-12-03). Builds the episodes and the
# real-collateral ledger for episodes starting 2025-01-01 and ending by 2026-09-01: 2025 is the monitor's memory year,
# January-August 2026 its scored period. No model, no LLM. Same stages as table8/job8.sbatch (episodes, ledger).
#   OUT=/nfs-stor/<you>/final_test sbatch experiments/llm_monitor/job_final_data.sbatch
#   STAGES="ledger" ... reruns one stage; the episode export skips shards already written.
#SBATCH --job-name=finaldata
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32
#SBATCH --mem=140G
#SBATCH --time=24:00:00
set -euo pipefail
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}

REPO=$PWD
EXP=$REPO/experiments
PY=${PY:-python3}
OUT=${OUT:?set OUT}
DATASET=${DATASET:-$DATA_ROOT/gmx-arbitrum}
SHARDS=${SHARDS:-$DATA_ROOT/runs/accounts/shards.json}
STAGES=${STAGES:-episodes ledger}
THREADS=${SLURM_CPUS_PER_TASK:-32}

export UNSEAL_FINAL_TEST=1
export PYTHONPATH=$REPO/scripts LIQ_FIXES=AB OMP_NUM_THREADS=1
export RC_SCRIPTS=$REPO/scripts RC_CODE=$EXP/real_collateral RC_CF=${RC_CF:-$DATA_ROOT/cf}
export RC_EPISODES=$OUT/episodes RC_WORK=$OUT/real_collateral RC_START=2024-12-30 RC_END=2026-09-01
mkdir -p "$RC_EPISODES" "$RC_WORK" "$OUT/logs"
echo "FINAL TEST DATA (sealed period opened): episodes 2025-01-01 .. 2026-09-01 -> $OUT"

for stage in $STAGES; do
  echo "== $stage $(date -u +%FT%TZ) on $(hostname), $THREADS cores"
  case $stage in
    episodes) $PY -B "$EXP/midterm_followups/data_scale/export_episodes.py" --dataset-root "$DATASET" --out "$RC_EPISODES" \
                --start 2025-01-01 --end "$RC_END" --workers "${WORKERS:-6}" --shards "$SHARDS" ${LIMIT:+--limit $LIMIT} ;;
    ledger)   cd "$EXP/real_collateral"
              RC_WORKERS=$((THREADS / 2)) $PY -B parse_records.py
              $PY -B calibrate.py > "$RC_WORK/calibrate.log"
              RC_WORKERS=$((THREADS / 2)) RC_LEDGER_ONLY=1 $PY -B run_shards.py a
              cd "$REPO" ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
echo "== done $(date -u +%FT%TZ)"
