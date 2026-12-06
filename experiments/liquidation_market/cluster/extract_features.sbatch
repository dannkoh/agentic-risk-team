#!/bin/bash
#SBATCH --job-name=lm-extract
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=00:45:00
#SBATCH --output=logs/%x-%j.out
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
DATA_ROOT=${DATA_ROOT:-$REPO_ROOT/data}
export OMP_NUM_THREADS=4
cd $DATA_ROOT/census/features
${PY:-python3} -B $DATA_ROOT/census/features/extract_features.py
