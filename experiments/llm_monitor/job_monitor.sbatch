#!/bin/bash
# The monitoring agent with episodic memory, on the 1x data-scale ledger. Queue from the repository root:
#   TASK=build   OUT=/nfs-stor/<you>/llm_monitor sbatch experiments/llm_monitor/job_monitor.sbatch
#   TASK=smoke   OUT=... sbatch ...                                  (no model calls)
#   TASK=reflect OUT=... ARGS="--sample 0.02" sbatch ...
#   TASK=run     OUT=... ARGS="--memory reflected --first 10 --shards 2" sbatch ...
# reflect and run call the model: copy the repository .env to CIAI by hand (chmod 600) and check that the node can
# reach the provider's API.
#SBATCH --job-name=llmmon
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=12:00:00
set -euo pipefail
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}

REPO=$PWD
EXP=$REPO/experiments
PY=${PY:-python3}   # Pydantic AI + sqlglot on top of the shared packages
OUT=${OUT:?set OUT to a folder you own}
TASK=${TASK:-smoke}
SCALE_OUT=${SCALE_OUT:-$DATA_ROOT/scale_tables}

export PYTHONPATH=$REPO/scripts LIQ_FIXES=AB OMP_NUM_THREADS=1
export RC_SCRIPTS=$REPO/scripts RC_CODE=$EXP/real_collateral RC_CF=${RC_CF:-$DATA_ROOT/cf}
# DATA=midterm (default): the midterm's own ledger and episodes, so the scoring quarter is the same 19,421 episodes as
# the money-gate results (data from 2024-06-29). DATA=scale: the data-scale 1x rebuild (19,162 episodes; from 2021-12-30).
if [ "${DATA:-midterm}" = scale ]; then
  export RC_EPISODES=$SCALE_OUT/episodes RC_WORK=$SCALE_OUT/real_collateral RC_START=2021-12-30
else
  export RC_EPISODES=$RC_CF/episodes RC_WORK=$REPO_ROOT/experiments/real_collateral/work RC_START=2024-06-29
fi
export HZ_WORK=$SCALE_OUT/hazard HZ_MODELS=$SCALE_OUT/hazard/models_scale1.pkl POL_SPLIT=${POL_SPLIT:-2024-10-01} RC_END=2025-01-01
export LLM_ENV_FILE=${LLM_ENV_FILE:-$REPO/.env}

mkdir -p "$OUT"
cd "$EXP/llm_monitor"
$PY -B run_monitor.py "$TASK" --out "$OUT" --workers "${WORKERS:-${SLURM_CPUS_PER_TASK:-1}}" ${ARGS:-} 2>&1 | tee -a "$OUT/$TASK.log"
