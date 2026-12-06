#!/bin/bash
# Queue the market-feature experiment at every training-data size as dependent Slurm jobs; prints one job id per line.
# Needs a finished data-scale run in $OUT (hazard rows and models_scale<s>.pkl). From the repository root:
#   OUT=/nfs-stor/<you>/scale_tables RC_CF=<cf folder> [SCALES="1 2 5"] \
#     bash experiments/midterm_followups/data_scale/market/submit_market.sh
# Chain: prep (features + fixed-position labels) -> smoke fits and scoring on one trader in ten -> the full fits as a
# 12-task array (scale x target x model) -> scoring. If the smoke test fails, the full fits never start.
set -euo pipefail
: "${OUT:?set OUT}" "${RC_CF:?set RC_CF}"
JOB=experiments/midterm_followups/data_scale/job_tables.sbatch
mkdir -p "$OUT/logs"
n=$(( $(echo ${SCALES:-1 2 5} | wc -w) * 4 ))
sub() {   # sub <name> <stages> <cpus> <mem> <time> <dependency or -> [extra sbatch args...]
  local name=$1 stages=$2 cpus=$3 mem=$4 time=$5 dep=$6; shift 6
  sbatch --parsable --job-name="mk-$name" --output="$OUT/logs/%x-%A_%a.out" --cpus-per-task="$cpus" --mem="$mem" --time="$time" \
    $( [ "$dep" != - ] && echo --dependency=afterok:$dep ) --export=ALL,STAGES="$stages" "$@" "$JOB"   # a later --export wins
}
P=$(sub prep "mfeatures mfrozen" 32 140G 06:00:00 -)
SF=$(sub smoke "mfit mscore" 16 64G 04:00:00 "$P" --export=ALL,STAGES="mfit mscore",MSMOKE=1)
F=$(sub fit mfit 8 48G 24:00:00 "$SF" --array=0-$((n - 1)))
S=$(sub score mscore 8 64G 03:00:00 "$F")
printf '%s prep (market features, fixed-position labels)\n%s smoke test (fits and scoring on one trader in ten)\n%s fits (array of %d: size x target x model)\n%s scoring\n' "$P" "$SF" "$F" "$n" "$S"
