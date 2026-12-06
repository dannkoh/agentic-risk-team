#!/bin/bash
# Queue every stage of job_tables.sbatch as dependent Slurm jobs; prints one job id per line.
# From the repository root:
#   OUT=/nfs-stor/<you>/scale_tables RC_CF=<cf folder> [SHARDS=..] [LIMIT=3] [SCALES="1 2 5"] [DATA_START=2022-01-01] \
#     bash experiments/midterm_followups/data_scale/submit_tables.sh
set -euo pipefail
: "${OUT:?set OUT}" "${RC_CF:?set RC_CF}"
JOB=experiments/midterm_followups/data_scale/job_tables.sbatch
mkdir -p "$OUT/logs"
sub() {   # sub <name> <stages> <cpus> <mem> <time> [dependency]
  sbatch --parsable --job-name="st-$1" --output="$OUT/logs/%x-%j.out" --cpus-per-task="$3" --mem="$4" --time="$5" \
    ${6:+--dependency=afterok:$6} --export=ALL,STAGES="$2" "$JOB"
}
A=$(sub data "episodes ledger rows fit" 32 140G 24:00:00)
O=$(sub orders orders 8 64G 02:00:00)
B=$(sub models "stops frozen thresholds" 32 140G 12:00:00 "$A:$O")
C=$(sub rules "rules chance" 32 140G 48:00:00 "$A")
D=$(sub policy "base gates match" 32 140G 48:00:00 "$B")
E=$(sub tables tables 8 64G 02:00:00 "$B:$C:$D")
printf '%s data (episodes ledger rows fit)\n%s orders\n%s models (stops frozen thresholds)\n%s rules (rules chance)\n%s policy (base gates match)\n%s tables\n' "$A" "$O" "$B" "$C" "$D" "$E"
