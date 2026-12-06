#!/bin/bash
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
# market128's logistic fits at the published thread setting (run_fit.sh with 4 CPUs): OPENBLAS_NUM_THREADS=4, written apart from out/
R=$REPO_ROOT/experiments/midterm_followups/split_scores
PY=${PY:-python3}
mkdir -p $R/diag/market128_blas4
cd $R
for i in 0 2 4 6 8 10 12 14 16 18 20 22; do
  srun --partition=cscc-cpu-p --qos=cscc-cpu-qos --cpus-per-task=4 --mem=32G --time=00:30:00 --job-name=split-adapter \
    env SPLIT_OUT=$R/diag/market128_blas4 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4 $PY -B run.py market128 $i </dev/null >> diag/market128_blas4/run.log 2>&1
done
echo ALL_DONE >> diag/market128_blas4/run.log
