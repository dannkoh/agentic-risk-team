#!/bin/bash
# Go/no-go check on the memory year (2025 episodes only, no LLM): veto_check.py. Run from the repository root.
#   OUT=/nfs-stor/<you>/veto_check/out sbatch experiments/llm_monitor/job_veto_check.sbatch
#   EXTRA="--shards 3 --first 40" for a smoke run. SCRIPT=veto_check_results/panel/veto_reentry.py runs a wrapper instead.
#SBATCH --job-name=vetocheck
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32
#SBATCH --mem=140G
#SBATCH --time=04:00:00
set -euo pipefail
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}

REPO=$PWD
EXP=$REPO/experiments
PY=${PY:-python3}
OUT=${OUT:?set OUT}
DATA=${DATA:-$DATA_ROOT/final_test}
SCALE_OUT=${SCALE_OUT:-$DATA_ROOT/scale_tables}

# 2025 is the agents' memory year, opened on 2026-12-03 (job_final_data.sbatch). veto_check.py refuses episodes from 2026.
export UNSEAL_FINAL_TEST=1
export PYTHONPATH=$REPO/scripts LIQ_FIXES=AB OMP_NUM_THREADS=1
export RC_SCRIPTS=$REPO/scripts RC_CODE=$EXP/real_collateral RC_CF=${RC_CF:-$DATA_ROOT/cf}
export RC_EPISODES=$DATA/episodes RC_WORK=$DATA/real_collateral RC_START=2024-12-30 RC_END=2026-09-01
export HZ_WORK=$SCALE_OUT/hazard HZ_MODELS=$SCALE_OUT/hazard/models_scale1.pkl POL_SPLIT=2026-01-01
mkdir -p "$OUT"
cd "$EXP/llm_monitor"
echo "== veto_check $(date -u +%FT%TZ) on $(hostname)"
$PY -B ${SCRIPT:-veto_check.py} --out "$OUT" --workers "$SLURM_CPUS_PER_TASK" ${EXTRA:-}
echo "== done $(date -u +%FT%TZ)"
