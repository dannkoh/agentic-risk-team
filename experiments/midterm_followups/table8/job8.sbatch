#!/bin/bash
# Table 8 of the midterm report, tasks 1-4. Submit through submit8.sh, which queues these stages as dependent jobs.
# Run one stage by hand from the repository root:  STAGES="score" OUT=... sbatch experiments/midterm_followups/table8/job8.sbatch
#
# Tasks 1-3 run on a ledger rebuilt from 2021 ($OUT): the development half-year (Jul-Dec 2024) is 'test', everything
# earlier is 'train'.
#   episodes   GMX episodes starting 2021-01-01 .. 2024-12-31 and ending by 2025-01-01 (data_scale/export_episodes.py)
#   ledger     real-collateral records, holding-cost calibration, per-leg ledger
#   rows       decision rows with HZ_SPLIT=2024-07-01 (liquidation_hazard/build_rows.py, with the history counts)
#   frozen     fixed-position label on every row (frozen_label/label.py) -> $FROZEN_ALL
#   fit        fit8.py for one (target, model); under a job array, task i runs combination i. SMOKE=1 runs all six on
#              one trader in ten with few iterations (files tagged _smoke).
#   assemble   assemble8.py: fix m on the 2024 blocks, write the final bundle and the shrunk history table
#   score      score8.py: every retrained model scored once on the development half-year
#   r3thresh   gate thresholds from the final bundle on the selection half-year (Jan-Jun 2024)
#   r3smoke    plain engine against resubmit.py's 'vanish' on a few episodes of the development half-year
#   r3base | r3gates | r3match   replays of the development half-year with the retrained gates (replay8.py)
#   r3report   report8.py on the development half-year
# Task 4 (also uses $SCALE_OUT, the 1x data-scale run, for the midterm's scoring quarter):
#   estimate   refusal/estimate.py: GMX's cancellations -> $OUT/refusal/return_model.json
#   r4thresh   the midterm-style 1x gates' thresholds (must reproduce data_scale's thresholds.json)
#   r4smoke | r4base | r4gates | r4match | r4report   the same replays on the scoring quarter (Oct-Dec 2024)
# No 2025 data is read anywhere: the GMX readers, prices, funding, orders and klines all stop at 2025-01-01.
#SBATCH --job-name=t8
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
HERE=$EXP/midterm_followups/table8
OUT=${OUT:?set OUT to a folder you own}
SCALE_OUT=${SCALE_OUT:-$DATA_ROOT/scale_tables}
DATASET=${DATASET:-$DATA_ROOT/gmx-arbitrum}
SHARDS=${SHARDS:-}
PY=${PY:-python3}
THREADS=${SLURM_CPUS_PER_TASK:-32}
STAGES=${STAGES:?set STAGES}
SMOKE=${SMOKE:-}

export PYTHONPATH=$REPO/scripts LIQ_FIXES=AB
export RC_SCRIPTS=$REPO/scripts RC_CODE=$EXP/real_collateral
export RC_CF=${RC_CF:-$DATA_ROOT/cf}
export T8_WORK=$OUT/work T8_RESULTS=$OUT/results FROZEN_ALL=$OUT/frozen_all
mkdir -p "$OUT/logs" "$T8_WORK" "$T8_RESULTS" "$FROZEN_ALL" "$OUT/refusal"

data_env() {   # the 2021 ledger, rows split at the development half-year
  export RC_EPISODES=$OUT/episodes RC_WORK=$OUT/real_collateral HZ_WORK=$OUT/hazard HZ_SPLIT=2024-07-01
  export RC_START=2020-12-30 RC_END=2025-01-01
  mkdir -p "$RC_EPISODES" "$RC_WORK" "$HZ_WORK"
}
task3_env() {  # replays of the development half-year with the retrained models
  data_env
  export HZ_WORK=$T8_WORK/hz_final${SMOKE:+_smoke} HZ_MODELS=$T8_WORK/hz_final${SMOKE:+_smoke}/models_final.pkl POL_SPLIT=2024-07-01
}
task4_env() {  # the midterm's scoring quarter with the 1x data-scale models (the midterm's design on the rebuilt data)
  export RC_EPISODES=$SCALE_OUT/episodes RC_WORK=$SCALE_OUT/real_collateral HZ_WORK=$SCALE_OUT/hazard
  export HZ_MODELS=$SCALE_OUT/hazard/models_scale1.pkl POL_SPLIT=2024-10-01 RC_START=2021-12-30 RC_END=2025-01-01
}
RET=$OUT/refusal/return_model.json
R3=$OUT/task3${SMOKE:+_smoke} R4=$OUT/task4
mkdir -p "$R3/base" "$R3/gates" "$R4/base" "$R4/gates" "$R4/smoke"

for stage in $STAGES; do
  echo "== $stage $(date -u +%FT%TZ) on $(hostname), $THREADS cores${SMOKE:+, smoke}"
  case $stage in
    episodes) data_env
              $PY -B "$EXP/midterm_followups/data_scale/export_episodes.py" --dataset-root "$DATASET" --out "$RC_EPISODES" \
                --start 2021-01-01 --end "$RC_END" --workers "${WORKERS:-6}" ${SHARDS:+--shards "$SHARDS"} ${LIMIT:+--limit $LIMIT} ;;
    ledger) data_env; cd "$EXP/real_collateral"
            RC_WORKERS=$((THREADS / 2)) $PY -B parse_records.py
            $PY -B calibrate.py > "$RC_WORK/calibrate.log"
            RC_WORKERS=$((THREADS / 2)) RC_LEDGER_ONLY=1 $PY -B run_shards.py a
            cd "$REPO" ;;
    rows) data_env; $PY -B "$EXP/liquidation_hazard/build_rows.py" | tee "$HZ_WORK/build_rows.log" ;;
    frozen) data_env; cd "$EXP/midterm_followups/frozen_label"
            FROZEN_WORK=$FROZEN_ALL $PY -B label.py --workers "$THREADS"
            FROZEN_WORK=$FROZEN_ALL $PY -B label.py --combine
            cd "$REPO" ;;
    fit) data_env
         combos=("y24 hgb" "y_frozen24 hgb" "y_half hgb" "y24 logistic" "y_frozen24 logistic" "y_half logistic")
         if [ -n "${SLURM_ARRAY_TASK_ID:-}" ]; then combos=("${combos[$SLURM_ARRAY_TASK_ID]}"); fi
         for c in "${combos[@]}"; do
           set -- $c
           echo "-- fit $c"
           OMP_NUM_THREADS=$THREADS OPENBLAS_NUM_THREADS=$THREADS MKL_NUM_THREADS=$THREADS \
             $PY -B "$HERE/fit8.py" $1 $2 ${SMOKE:+smoke} > "$T8_WORK/fit_$1_$2${SMOKE:+_smoke}.log" 2>&1
           tail -n 4 "$T8_WORK/fit_$1_$2${SMOKE:+_smoke}.log"
         done ;;
    assemble) data_env; $PY -B "$HERE/assemble8.py" ${SMOKE:+smoke} ;;
    score) data_env; $PY -B "$HERE/score8.py" ${SMOKE:+smoke} ;;
    r3thresh) task3_env
              M=$($PY -c "import pickle; print(pickle.load(open('$HZ_MODELS','rb'))['shrink_m'])")
              $PY -B "$HERE/replay8.py" thresholds --out "$R3/gates" --rows "$OUT/hazard/rows.parquet" --sel-from 2024-01-01 \
                --sel-to 2024-07-01 --m "$M" ;;
    r3smoke) task3_env; $PY -B "$HERE/replay8.py" smoke --out "$R3/gates" --ret "$RET" --limit 2 --first 25 --workers 2 ;;
    r3base) task3_env; $PY -B "$HERE/replay8.py" base --out "$R3/base" --ret "$RET" --workers "$THREADS" ${LIMIT:+--limit $LIMIT} ;;
    r3gates) task3_env; $PY -B "$HERE/replay8.py" gates --out "$R3/gates" --ret "$RET" --workers "$THREADS" ${LIMIT:+--limit $LIMIT} ;;
    r3match) task3_env; $PY -B "$HERE/replay8.py" match --out "$R3/gates" --base "$R3/base" --ret "$RET" --workers "$THREADS" ${LIMIT:+--limit $LIMIT} ;;
    r3report) $PY -B "$HERE/report8.py" --base "$R3/base" --gates "$R3/gates" --out "$T8_RESULTS/task3${SMOKE:+_smoke}" \
                --title "Development half-year (Jul-Dec 2024), retrained gates" ;;
    estimate) $PY -B "$HERE/refusal/estimate.py" --out "$OUT/refusal" --threads "$THREADS" | tee "$OUT/refusal/estimate.log" ;;
    r4thresh) task4_env
              $PY -B "$HERE/replay8.py" thresholds --out "$R4/gates" --rows "$SCALE_OUT/hazard/rows.parquet" --sel-from 2024-07-01 \
                --sel-to 2024-10-01 --check "$SCALE_OUT/replay/scale1/thresholds.json"
              cp "$R4/gates/thresholds.json" "$R4/smoke/thresholds.json" ;;
    r4smoke) task4_env; $PY -B "$HERE/replay8.py" smoke --out "$R4/smoke" --ret "$RET" --limit 3 --first 25 --workers 3 ;;
    r4base) task4_env; $PY -B "$HERE/replay8.py" base --out "$R4/base" --ret "$RET" --workers "$THREADS" ;;
    r4gates) task4_env; $PY -B "$HERE/replay8.py" gates --out "$R4/gates" --ret "$RET" --workers "$THREADS" ;;
    r4match) task4_env; $PY -B "$HERE/replay8.py" match --out "$R4/gates" --base "$R4/base" --ret "$RET" --workers "$THREADS" ;;
    r4report) $PY -B "$HERE/report8.py" --base "$R4/base" --gates "$R4/gates" --out "$T8_RESULTS/task4" \
                --title "Scoring quarter (Oct-Dec 2024), midterm-style gates, refusals bracketed" ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
echo "== done $(date -u +%FT%TZ)"
