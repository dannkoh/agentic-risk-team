#!/bin/bash
# End-to-end smoke test of the monitoring and reflection agents with the real model, at small size.
#   OUT=/nfs-stor/<you>/llm_monitor_smoke sbatch experiments/llm_monitor/smoke_all.sbatch
# Steps: unit tests -> one model call -> offline smoke (agent off == deterministic) -> build a small memory ->
# reflect on 6 episodes -> monitor runs with memory none / raw / reflected (first 3 episodes of shards 0-1, <= 12 agent calls per shard) ->
# count agent calls for a full quarter (no LLM) -> usage_report.md with tokens per call and costs.
#SBATCH --job-name=llmsmoke
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=06:00:00
set -euo pipefail
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}

REPO=$PWD
EXP=$REPO/experiments
PY=${PY:-python3}
OUT=${OUT:?set OUT}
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
export HZ_WORK=$SCALE_OUT/hazard HZ_MODELS=$SCALE_OUT/hazard/models_scale1.pkl POL_SPLIT=2024-10-01 RC_END=2025-01-01
export LLM_ENV_FILE=$REPO/.env
mkdir -p "$OUT"
cd "$EXP/llm_monitor"
RUN="$PY -B run_monitor.py"
DB=$OUT/memory.sqlite
step() { echo; echo "=== $(date -u +%H:%M:%S) $*"; }
FROM=${FROM:-start}   # FROM=runs skips to the monitor runs (memory already built)

if [ "$FROM" = start ]; then

step "node $(hostname)"
step "unit tests"
$PY -m pytest -q "$REPO/tests/test_llm_monitor.py" -p no:cacheprovider
step "one model call"
$PY -c "import agents as A; from pydantic_ai import Agent; r = Agent(A.make_model()).run_sync('Reply with the single word OK.', model_settings=A.model_settings()); print(A.model_name(), '->', r.output, r.usage)"
step "offline smoke: agent off must equal the deterministic monitor"
$RUN smoke --out "$OUT/smoke" --shards 2 --first 3 --cadence 120 --workers 2
step "build memory (Jul-Dec 2024, 3 shards, 20% of episodes)"
$RUN build --out "$OUT/build" --db "$DB" --mem-from 2024-07-01 --shards 3 --sample 0.2 --workers 3
sqlite3 "$DB" 'select count(*) from episodes; select count(*) from decisions;' 2>/dev/null || $PY -c "import sqlite3; c=sqlite3.connect('$DB'); print([c.execute(f'select count(*) from {t}').fetchone()[0] for t in ('episodes','decisions')])"
step "reflect on 6 episodes"
$RUN reflect --out "$OUT/reflect" --db "$DB" --first 6 --workers 2
fi
for M in none raw reflected; do
  step "monitor run, memory=$M"
  $RUN run --out "$OUT/run_$M" --db "$DB" --memory $M --shards 2 --first 3 --cadence 120 --max-asks 12 --workers 1
done
step "count agent calls for a full quarter (no LLM)"
[ -f "$OUT/count/counts.json" ] || $RUN count --out "$OUT/count" --shards 6 --workers 8
step "usage report"
$PY usage_report.py --smoke-dir "$OUT"
step "done"
