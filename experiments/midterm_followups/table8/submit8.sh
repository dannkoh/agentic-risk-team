#!/bin/bash
# Queue Table 8 tasks 1-4 as dependent Slurm jobs; prints one job id per line. From the repository root:
#   OUT=/nfs-stor/<you>/table8 [SCALE_OUT=/nfs-stor/<you>/scale_tables] bash experiments/midterm_followups/table8/submit8.sh
# Two chains run side by side:
#   tasks 1-3: data from 2021 -> smoke test (all six fits on one trader in ten, assembly, scoring, thresholds, a few
#              replays checked against the plain engine) -> six full fits (array) -> assembly and scoring of the
#              development half-year -> replays of the development half-year (base, gates) -> matched controls and report
#   task 4:    GMX's cancellations -> thresholds (must reproduce the 1x data-scale run) and replay smoke test ->
#              the scoring quarter replayed with refusals bracketed -> report
# The task-3 replays use task 4's return model, so they also wait for the estimate. A failed job stops its chain.
set -euo pipefail
: "${OUT:?set OUT}"
JOB=experiments/midterm_followups/table8/job8.sbatch
mkdir -p "$OUT/logs"
sub() {   # sub <name> <stages> <cpus> <mem> <time> <dependency or -> [extra sbatch args...]
  local name=$1 stages=$2 cpus=$3 mem=$4 time=$5 dep=$6; shift 6
  sbatch --parsable --job-name="t8-$name" --output="$OUT/logs/%x-%A_%a.out" --cpus-per-task="$cpus" --mem="$mem" --time="$time" \
    $( [ "$dep" != - ] && echo --dependency=afterok:$dep ) --export=ALL,STAGES="$stages" "$@" "$JOB"   # a later --export wins
}
D=$(sub data "${DATA_STAGES:-episodes ledger rows frozen}" 32 120G 24:00:00 -)
E=$(sub estimate estimate 16 64G 04:00:00 -)
SM=$(sub smoke "fit assemble score r3thresh r3smoke" 16 96G 08:00:00 "$D:$E" --export=ALL,STAGES="fit assemble score r3thresh r3smoke",SMOKE=1)
F=$(sub fit fit 32 96G 24:00:00 "$SM" --array=0-5)
S=$(sub score "assemble score r3thresh" 16 96G 06:00:00 "$F")
B3=$(sub r3base r3base 32 140G 24:00:00 "$S:$E")
G3=$(sub r3gates r3gates 32 140G 24:00:00 "$S:$E")
M3=$(sub r3match "r3match r3report" 32 140G 12:00:00 "$B3:$G3")
P4=$(sub r4prep "r4thresh r4smoke" 8 64G 03:00:00 "$E")
R4=$(sub r4 "r4base r4gates r4match r4report" 32 140G 24:00:00 "$P4")
cat <<EOF
$D	task 1 data: episodes, ledger and rows from 2021, fixed-position labels
$E	task 4 estimate: how traders react to GMX's refusals (return model)
$SM	tasks 1-3 smoke test (one trader in ten; replays checked against the plain engine)
$F	tasks 1-2 fits: array of 6 (y24, y_frozen24, y_half) x (trees, logistic), selected on Jan-Jun 2024
$S	tasks 1-3 assembly (shrinkage m), development half-year scored once, gate thresholds
$B3	task 3 replays: rules, caps, trim, account stop on the development half-year (refusals bracketed)
$G3	task 3 replays: the five retrained gates on the development half-year (refusals bracketed)
$M3	task 3 matched random refusal / perfect foresight, and the policy report
$P4	task 4 thresholds check and replay smoke test on the scoring quarter
$R4	task 4 replays and report: every midterm policy bracketed on the scoring quarter
EOF
