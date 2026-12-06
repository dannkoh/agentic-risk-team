#!/bin/bash
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
# Acquire one CPU slot (three cores), run the given command from this folder, release the slot on exit (also on failure).
# usage: slot_run.sh LOGFILE command args...
SL=${TMPDIR:-/tmp}/cpu_slots
LOG=$1; shift
mkdir -p "$SL"
until mkdir $SL/slot1 2>/dev/null && S=slot1 || { mkdir $SL/slot2 2>/dev/null && S=slot2; } || { mkdir $SL/slot3 2>/dev/null && S=slot3; } || { mkdir $SL/slot4 2>/dev/null && S=slot4; }; do sleep 10; done
trap 'rmdir "$SL/$S" 2>/dev/null; echo "released $S $(date)" >> "$LOG"' EXIT
echo "acquired $S $(date)" >> "$LOG"
cd $REPO_ROOT/experiments/midterm_followups/g4_gate
LIQ_FIXES=AB OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 "$@" >> "$LOG" 2>&1
echo "exit $? $(date)" >> "$LOG"
