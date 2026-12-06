#!/bin/bash
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
# sbatch --partition=cscc-cpu-p --qos=cscc-cpu-qos ... run_fit.sh <target|both> <hgb|logistic>
cd $REPO_ROOT/experiments/midterm_followups/market128
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
PY=${PY:-python3}
if [ "$1" = both ]; then T="y24 y_frozen24"; else T="$1"; fi
for t in $T; do
  $PY -B fit.py $t $2 > work/fit_${t}_$2.log 2>&1
done
