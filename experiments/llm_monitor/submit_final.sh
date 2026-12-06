#!/bin/bash
# Queue the final test: prep -> (none, raw) and reflect -> reflected. Run from the repository root.
set -euo pipefail
S=experiments/llm_monitor/job_final.sbatch
X=${EXCLUDE:-cn-03,cn-04,cn-10,cn-11,cn-19}
mkdir -p "${OUT:?set OUT}/llm_monitor"
L="$OUT/llm_monitor/slurm-%j.out"
prep=$(STEP=prep sbatch --parsable -x "$X" -o "$L" --cpus-per-task=32 --mem=140G $S)
refl=$(STEP=reflect sbatch --parsable -x "$X" -o "$L" -d afterok:$prep $S)
none=$(STEP=run ARM=none sbatch --parsable -x "$X" -o "$L" -d afterok:$prep $S)
raw=$(STEP=run ARM=raw sbatch --parsable -x "$X" -o "$L" -d afterok:$prep $S)
refd=$(STEP=run ARM=reflected sbatch --parsable -x "$X" -o "$L" -d afterok:$refl $S)
echo "prep $prep  reflect $refl  none $none  raw $raw  reflected $refd"
