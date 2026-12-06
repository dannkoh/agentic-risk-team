#!/bin/bash
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
# one diagnostic at a time through srun, run from the login node with nohup; no Python on the login node itself
R=$REPO_ROOT/experiments/midterm_followups/split_scores
PY=${PY:-python3}
mkdir -p $R/diag
cd $R
run() { # blas_threads study target features tag
  srun --partition=cscc-cpu-p --qos=cscc-cpu-qos --cpus-per-task=4 --mem=32G --time=01:30:00 --job-name=split-adapter \
    env OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=$1 MKL_NUM_THREADS=4 $PY -B tools/diag_lbfgs.py $2 $3 "$4" </dev/null > "diag/$5.log" 2>&1
}
run 1 market128 y24 'A+S+T+M' m128_y24_AST_M_blas1
run 4 market128 y24 'A+S+T+M' m128_y24_AST_M_blas4
run 1 market128 y24 'A+M' m128_y24_A_M_blas1
run 4 market128 y24 'A+M' m128_y24_A_M_blas4
run 1 liq_market y24 'A+S+T+Mdir_long' lm_y24_Mdir_long_blas1
run 4 liq_market y24 'A+S+T+Mdir_long' lm_y24_Mdir_long_blas4
echo ALL_DONE > diag/finished.log
