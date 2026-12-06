#!/bin/bash
# Liquidation model trained on 1x, 1.5x and 2x the July-September 2024 rows, scored on the same October-December quarter.
# Submit from the repository root. Every stage resumes or is cheap to repeat; run them all, or some, with STAGES:
#   OUT=/nfs-stor/<you>/data_scale RC_CF=<folder with klines/ and funding/> sbatch --output=$OUT/%x-%j.out \
#     experiments/midterm_followups/data_scale/job.sbatch
#   STAGES="fit compare" OUT=... RC_CF=... sbatch ...     # refit and compare only
# Stages:
#   episodes  GMX episodes starting DATA_START..2024-12-31 and ending by 2025-01-01 (export_episodes.py)
#   ledger    real-collateral records, holding-cost calibration, per-leg ledger (no policy arms)
#   rows      liquidation-hazard decision rows over the whole window (build_rows.py)
#   fit       fit_models.py with scale=1, 1.5 and 2, in parallel (each writes every midterm table)
#   compare   compare.py: paired differences and side-by-side tables
# No 2025 data is read: the GMX readers, prices and funding all stop at 2025-01-01.
#SBATCH --job-name=data-scale
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=48
#SBATCH --mem=180G
#SBATCH --time=24:00:00
set -euo pipefail
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}

REPO=$PWD
EXP=$REPO/experiments
HERE=$EXP/midterm_followups/data_scale
OUT=${OUT:?set OUT to a folder you own}
DATASET=${DATASET:-$DATA_ROOT/gmx-arbitrum}       # GMX orders (as in scripts/pretrade/run.sbatch)
SHARDS=${SHARDS:-}                                                    # an existing pretrade shards.json, optional
DATA_START=${DATA_START:-2024-01-01}                                  # first episode start; leaves room for 2x
PY=${PY:-python3}
THREADS=${SLURM_CPUS_PER_TASK:-48}
STAGES=${STAGES:-episodes ledger rows fit compare}

export PYTHONPATH=$REPO/scripts
export RC_SCRIPTS=$REPO/scripts RC_CODE=$EXP/real_collateral
export RC_CF=${RC_CF:?set RC_CF to the folder holding klines/ and funding/ that real_collateral read}
export RC_EPISODES=$OUT/episodes RC_WORK=$OUT/real_collateral HZ_WORK=$OUT/hazard HZ_RESULTS=$OUT/hazard/results
export RC_START=$(date -u -d "$DATA_START - 2 days" +%F) RC_END=2025-01-01
mkdir -p "$RC_EPISODES" "$RC_WORK" "$HZ_RESULTS"

for stage in $STAGES; do
  echo "== $stage $(date -u +%FT%TZ) on $(hostname), $THREADS cores, data $RC_START .. $RC_END"
  case $stage in
    episodes) $PY -B "$HERE/export_episodes.py" --dataset-root "$DATASET" --out "$RC_EPISODES" --start "$DATA_START" \
                --end "$RC_END" --workers "${WORKERS:-$((THREADS / 4))}" ${SHARDS:+--shards "$SHARDS"} ${LIMIT:+--limit $LIMIT} ;;
    ledger) cd "$EXP/real_collateral"
            RC_WORKERS=$((THREADS / 2)) $PY -B parse_records.py
            $PY -B calibrate.py > "$RC_WORK/calibrate.log"
            RC_WORKERS=$((THREADS / 2)) RC_LEDGER_ONLY=1 $PY -B run_shards.py a
            cd "$REPO" ;;
    rows) $PY -B "$EXP/liquidation_hazard/build_rows.py" | tee "$HZ_WORK/build_rows.log" ;;
    fit) for s in 1 1.5 2; do
           OMP_NUM_THREADS=$((THREADS / 3)) $PY -B "$EXP/liquidation_hazard/fit_models.py" scale=$s > "$HZ_WORK/fit_scale$s.log" 2>&1 &
         done
         wait
         tail -n 3 "$HZ_WORK"/fit_scale*.log ;;
    compare) $PY -B "$HERE/compare.py" --work "$HZ_WORK" --results "$HZ_RESULTS" \
               --midterm "$EXP/liquidation_hazard/results" --out "$OUT/comparison" ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
echo "== done $(date -u +%FT%TZ)"
