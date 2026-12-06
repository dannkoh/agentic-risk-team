#!/bin/bash
# Usage: verify/run.sh <cpus> <mem_gb> <omp> <openblas> <part> [args]. Sends only verify/ and runs one part through srun. At most two at a time.
HERE="$(cd "$(dirname "$0")" && pwd)"
R=${CLUSTER_REPO:?set CLUSTER_REPO to the repository path on the cluster}/experiments/midterm_followups/split_scores
PY=${PY:-python3}
C=$1; M=$2; O=$3; B=$4; shift 4
rsync -a --exclude=__pycache__ --exclude='*.csv' --exclude='*.log' "$HERE/" ${CLUSTER:?set CLUSTER=user@host}:$R/verify/
ssh -o BatchMode=yes ${CLUSTER:?set CLUSTER=user@host} "cd $R && srun --partition=cscc-cpu-p --qos=cscc-cpu-qos --cpus-per-task=$C --mem=${M}G --time=01:30:00 --job-name=split-verify env OMP_NUM_THREADS=$O OPENBLAS_NUM_THREADS=$B $PY -B verify/verify.py $* </dev/null 2>&1"
