#!/bin/bash
# Tables 4, 5 and 6 of the midterm report at several training-data sizes (default 1x, 2x, 5x the July-September rows).
# Submit through submit_tables.sh, which queues the stages below as dependent jobs. Every stage resumes or is cheap to
# repeat. Run one by hand with, from the repository root:
#   STAGES="fit" OUT=... RC_CF=... sbatch --output=$OUT/logs/%x-%j.out experiments/midterm_followups/data_scale/job_tables.sbatch
# Stages:
#   episodes   GMX episodes starting DATA_START .. 2024-12-31 and ending by 2025-01-01 (export_episodes.py)
#   ledger     real-collateral records, holding-cost calibration, per-leg ledger
#   rows       liquidation-hazard decision rows over the whole window (build_rows.py)
#   fit        liquidation_hazard/fit_models.py scale=<s> for each scale, in parallel
#   orders     GMX V2 stop-loss / take-profit orders created from DATA_START (liquidation_stops/orders/cluster/stops.py)
#   stops      resting-order inputs on the rows, then liquidation_stops/fit_models.py scale=<s> for each scale
#   frozen     fixed-position label on the scoring-quarter rows (frozen_label/label.py --test-only)
#   thresholds each scale's gate thresholds from its own training rows (replay.py thresholds)
#   rules      Table 4 rules on every episode from the largest scale's first training day (replay.py rules)
#   chance     random refusal matched to the 10x cap, per scale window (replay.py chance)
#   base       scoring-quarter caps, trim and the perfect-foresight probe (replay.py base)
#   gates      each scale's gates, alone and with the trim (replay.py gates)
#   match      random refusal and perfect foresight matched to each scale's tree gate (replay.py match)
#   tables     tables.py -> $OUT/tables/tables.md
# Market features at each size (market/README in summary_of_datascale.md; submit with market/submit_market.sh):
#   mfeatures  the 128 shared market features at every decision from the largest scale's first training day (market/build_market.py)
#   mfrozen    fixed-position label on every row, training rows included (frozen_label/label.py) -> $OUT/frozen_all
#   mfit       market/fit.py for every (scale, target, model); under a job array, task i runs combination i only.
#              MSMOKE=1 fits on one trader in ten with 150 HGB iterations (files tagged _smoke)
#   mscore     market/score.py -> $OUT/market/results/tables.md
# No 2025 data is read: the GMX readers, prices, funding and orders all stop at 2025-01-01.
#SBATCH --job-name=scale-tables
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
HERE=$EXP/midterm_followups/data_scale
OUT=${OUT:?set OUT to a folder you own}
DATASET=${DATASET:-$DATA_ROOT/gmx-arbitrum}
SHARDS=${SHARDS:-}
DATA_START=${DATA_START:-2022-01-01}
SCALES=${SCALES:-1 2 5}
PY=${PY:-python3}
THREADS=${SLURM_CPUS_PER_TASK:-32}
STAGES=${STAGES:?set STAGES}

export PYTHONPATH=$REPO/scripts
export RC_SCRIPTS=$REPO/scripts RC_CODE=$EXP/real_collateral
export RC_CF=${RC_CF:?set RC_CF to the folder holding klines/ and funding/}
export RC_EPISODES=$OUT/episodes RC_WORK=$OUT/real_collateral HZ_WORK=$OUT/hazard HZ_RESULTS=$OUT/hazard/results
export STOPS_ORDERS=$OUT/stops/orders/stop_orders.parquet STOPS_WORK=$OUT/stops/work STOPS_RESULTS=$OUT/stops/results
export FROZEN_WORK=$OUT/frozen LIQ_FIXES=AB
export MKT_WORK=$OUT/market/work MKT_RESULTS=$OUT/market/results FROZEN_ALL=$OUT/frozen_all
export RC_START=$(date -u -d "$DATA_START - 2 days" +%F) RC_END=2025-01-01
R=$OUT/replay
mkdir -p "$RC_EPISODES" "$RC_WORK" "$HZ_RESULTS" "$STOPS_WORK" "$STOPS_RESULTS" "$FROZEN_WORK" "$R"/{rules,base} "$OUT/tables" \
  "$MKT_WORK" "$MKT_RESULTS" "$FROZEN_ALL"
for s in $SCALES; do mkdir -p "$R/scale$s"; done

# first training day of a scale (YYYY-MM-DD); 1x keeps the report's development half-year from 2024-07-01
start_of() { $PY -c "import pickle,pandas as pd; print(pd.Timestamp(pickle.load(open('$HZ_WORK/models_scale$1.pkl','rb'))['train_start_ms'],unit='ms').date())"; }
window_of() { if [ "$1" = 1 ]; then echo 2024-07-01; else start_of "$1"; fi; }
largest() { echo $SCALES | tr ' ' '\n' | sort -g | tail -1; }

for stage in $STAGES; do
  echo "== $stage $(date -u +%FT%TZ) on $(hostname), $THREADS cores, data $RC_START .. $RC_END, scales $SCALES"
  case $stage in
    episodes) $PY -B "$HERE/export_episodes.py" --dataset-root "$DATASET" --out "$RC_EPISODES" --start "$DATA_START" \
                --end "$RC_END" --workers "${WORKERS:-6}" ${SHARDS:+--shards "$SHARDS"} ${LIMIT:+--limit $LIMIT} ;;
    ledger) cd "$EXP/real_collateral"
            RC_WORKERS=$((THREADS / 2)) $PY -B parse_records.py
            $PY -B calibrate.py > "$RC_WORK/calibrate.log"
            RC_WORKERS=$((THREADS / 2)) RC_LEDGER_ONLY=1 $PY -B run_shards.py a
            cd "$REPO" ;;
    rows) $PY -B "$EXP/liquidation_hazard/build_rows.py" | tee "$HZ_WORK/build_rows.log" ;;
    fit) n=$(echo $SCALES | wc -w)
         for s in $SCALES; do
           OMP_NUM_THREADS=$((THREADS / n)) $PY -B "$EXP/liquidation_hazard/fit_models.py" scale=$s > "$HZ_WORK/fit_scale$s.log" 2>&1 &
         done
         wait
         for s in $SCALES; do head -2 "$HZ_WORK/fit_scale$s.log"; tail -n 1 "$HZ_WORK/fit_scale$s.log"; done ;;
    orders) cd "$EXP/liquidation_stops/orders/cluster"
            OMP_NUM_THREADS=$THREADS STOPS_START=$(date -u -d "$DATA_START" +%s) $PY -u stops.py --out "$OUT/stops/orders" --threads "$THREADS"
            cd "$REPO" ;;
    stops) $PY -B "$EXP/liquidation_stops/build_features.py" | tee "$STOPS_WORK/build_features.log"
           n=$(echo $SCALES | wc -w)
           for s in $SCALES; do
             OMP_NUM_THREADS=$((THREADS / n)) $PY -B "$EXP/liquidation_stops/fit_models.py" scale=$s > "$STOPS_WORK/fit_scale$s.log" 2>&1 &
           done
           wait
           for s in $SCALES; do head -2 "$STOPS_WORK/fit_scale$s.log"; tail -n 1 "$STOPS_WORK/fit_scale$s.log"; done ;;
    frozen) cd "$EXP/midterm_followups/frozen_label"
            $PY -B label.py --test-only --workers "$THREADS"
            $PY -B label.py --test-only --combine
            cd "$REPO" ;;
    thresholds) for s in $SCALES; do HZ_MODELS=$HZ_WORK/models_scale$s.pkl $PY -B "$HERE/replay.py" thresholds --out "$R/scale$s"; done ;;
    rules) $PY -B "$HERE/replay.py" rules --from "$(start_of "$(largest)")" --out "$R/rules" --workers "$THREADS" ;;
    chance) for s in $SCALES; do $PY -B "$HERE/replay.py" chance --from "$(window_of $s)" --rules "$R/rules" --out "$R/scale$s" --workers "$THREADS"; done ;;
    base) HZ_MODELS=$HZ_WORK/models_scale1.pkl $PY -B "$HERE/replay.py" base --out "$R/base" --workers "$THREADS" ;;
    gates) for s in $SCALES; do HZ_MODELS=$HZ_WORK/models_scale$s.pkl $PY -B "$HERE/replay.py" gates --base "$R/base" --out "$R/scale$s" --workers "$THREADS"; done ;;
    match) for s in $SCALES; do HZ_MODELS=$HZ_WORK/models_scale$s.pkl $PY -B "$HERE/replay.py" match --base "$R/base" --out "$R/scale$s" --workers "$THREADS"; done ;;
    tables) $PY -B "$HERE/tables.py" --root "$OUT" --scales $SCALES ;;
    mfeatures) $PY -B "$HERE/market/build_market.py" --from "$(start_of "$(largest)")" | tee "$MKT_WORK/build_market.log" ;;
    mfrozen) cd "$EXP/midterm_followups/frozen_label"
             FROZEN_WORK=$FROZEN_ALL $PY -B label.py --workers "$THREADS"
             FROZEN_WORK=$FROZEN_ALL $PY -B label.py --combine
             cd "$REPO" ;;
    mfit) combos=()
          for s in $SCALES; do for t in y24 y_frozen24; do for m in hgb logistic; do combos+=("$t $m $s"); done; done; done
          if [ -n "${SLURM_ARRAY_TASK_ID:-}" ]; then combos=("${combos[$SLURM_ARRAY_TASK_ID]}"); fi
          for c in "${combos[@]}"; do
            set -- $c
            echo "-- fit $c"
            OMP_NUM_THREADS=$THREADS OPENBLAS_NUM_THREADS=$THREADS MKL_NUM_THREADS=$THREADS \
              $PY -B "$HERE/market/fit.py" $1 $2 $3 ${MSMOKE:+smoke} > "$MKT_WORK/fit_$1_$2_scale$3${MSMOKE:+_smoke}.log" 2>&1
            tail -n 3 "$MKT_WORK/fit_$1_$2_scale$3${MSMOKE:+_smoke}.log"
          done ;;
    mscore) $PY -B "$HERE/market/score.py" --scales $SCALES ${MSMOKE:+--smoke} ;;
    *) echo "unknown stage $stage"; exit 2 ;;
  esac
done
echo "== done $(date -u +%FT%TZ)"
