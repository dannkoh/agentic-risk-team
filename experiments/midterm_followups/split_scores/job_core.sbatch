#!/bin/bash
#SBATCH --job-name=split-scores
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --cpus-per-task=48
#SBATCH --mem=128G
#SBATCH --time=06:00:00
#SBATCH --output=logs/job-%j.log
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
cd $REPO_ROOT/experiments/midterm_followups/split_scores
PY=${PY:-python3}
export OPENBLAS_NUM_THREADS=1  # logistic fits reproduce only in their experiment's own environment, see reproduction.md; run.py skips what is in out/
# p3_predict's published trees match bit for bit at two threads, so persistence keeps them
for s in "$@"; do
  t=4; [ "$s" = persistence ] && t=2
  $PY -B run.py $s list | awk -v s=$s -v t=$t -v py=$PY '{print "OMP_NUM_THREADS=" t, py, "-B run.py", s, $1}'
done | xargs -P 12 -L 1 env
echo ALL_DONE
