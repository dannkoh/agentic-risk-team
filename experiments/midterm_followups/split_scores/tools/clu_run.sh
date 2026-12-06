#!/bin/bash
# Run one configuration on DANA through srun, at most two at a time from this machine, so the QoS limit of three jobs holds.
# Usage: tools/clu_run.sh <cpus> <mem_gb> <study> <index|list> [smoke]
HERE="$(cd "$(dirname "$0")/.." && pwd)"
R=${CLUSTER_REPO:?set CLUSTER_REPO to the repository path on the cluster}/experiments/midterm_followups/split_scores
PY=${PY:-python3}
C=$1; M=$2; shift 2
LOCK=${TMPDIR:-/tmp}/split_scores_slots; mkdir -p "$LOCK"
while :; do
  for i in 1 2; do if mkdir "$LOCK/$i" 2>/dev/null; then SLOT=$i; break 2; fi; done
  sleep 5
done
trap 'rmdir "$LOCK/$SLOT"' EXIT
rsync -a --exclude=out --exclude=__pycache__ "$HERE/" ${CLUSTER:?set CLUSTER=user@host}:$R/
ssh -o BatchMode=yes ${CLUSTER:?set CLUSTER=user@host} "cd $R && srun --partition=cscc-cpu-p --qos=cscc-cpu-qos --cpus-per-task=$C --mem=${M}G --time=01:00:00 --job-name=split-adapter env OMP_NUM_THREADS=$C OPENBLAS_NUM_THREADS=1 $PY -B run.py $* </dev/null"
