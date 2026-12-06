#!/bin/bash
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
# Runs the refits one srun at a time, after any earlier job named in $1 has left the queue.
cd $REPO_ROOT/experiments/midterm_followups/learning_curve/verify
PY=${PY:-python3}
while squeue -h -j "$1" 2>/dev/null | grep -q .; do sleep 20; done
SR="srun --partition=cscc-cpu-p --qos=cscc-cpu-qos --cpus-per-task=16 --mem=32G --time=03:00:00 env OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=1"
$SR $PY -B windows_hgb.py </dev/null > out/windows_hgb.txt 2>&1
$SR $PY -B curves.py D A </dev/null > out/curves_DA.txt 2>&1
$SR $PY -B curves.py B C </dev/null > out/curves_BC.txt 2>&1
echo CHAIN_DONE > out/chain.done
