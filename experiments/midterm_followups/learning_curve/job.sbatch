#!/bin/bash
#SBATCH --job-name=learning-curve
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --cpus-per-task=40
#SBATCH --mem=96G
#SBATCH --time=06:00:00
#SBATCH --output=logs/job-%j.log
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
cd $REPO_ROOT/experiments/midterm_followups/learning_curve
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
PY=${PY:-python3}
$PY -B lc.py list | awk '{print $1}' | xargs -P 10 -I{} $PY -B lc.py {}
echo ALL_DONE
