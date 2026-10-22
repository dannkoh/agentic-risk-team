#!/bin/bash
# Replay real GMX BTC/ETH instructions at several starting capitals on the DANA CPU partition.
# Submit from the code folder that holds scripts/, one job per window batch:
#   CONFIG=/nfs-stor/daniel.koh/risk-baselines/replay/configs/train.json OUT=/nfs-stor/daniel.koh/risk-baselines/replay/train \
#     sbatch --export=ALL scripts/pretrade/run_replay.sbatch
# Then build real-book rows from every batch with pretrade.real_books --replay <batch folders>.
#SBATCH --job-name=replay
#SBATCH --partition=cscc-cpu-p
#SBATCH --qos=cscc-cpu-qos
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=60G
#SBATCH --time=04:00:00
#SBATCH --output=/nfs-stor/daniel.koh/risk-baselines/logs/%x-%j.out
set -euo pipefail

: "${CONFIG:?set CONFIG to a replay config}" "${OUT:?set OUT to a new output folder}"
PY=/nfs-stor/daniel.koh/risk-baselines/.venv/bin/python
export PYTHONPATH=$PWD/scripts
echo "== replay $(date -u +%FT%TZ) on $(hostname): $CONFIG -> $OUT"
$PY scripts/gmx_accounting_validation.py --config "$CONFIG" --output "$OUT" \
  --workers $(( ${SLURM_CPUS_PER_TASK:-16} - 2 )) --memory-gib 56
echo "== done $(date -u +%FT%TZ)"
