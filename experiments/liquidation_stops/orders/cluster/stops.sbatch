#!/bin/bash
#SBATCH --job-name=stops-orders
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=01:30:00
#SBATCH --output=logs/%x-%j.out
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}
export OMP_NUM_THREADS=8
cd $DATA_ROOT/census/stops
${PY:-python3} -u stops.py --out $DATA_ROOT/census/stops/out --threads 8
