#!/bin/bash
# usage: with_slot.sh LOGFILE cmd args...   acquire a CPU slot (3 cores), run the command, release the slot (also on failure)
SL=${TMPDIR:-/tmp}/cpu_slots
LOG=$1; shift
GOT=""
until [ -n "$GOT" ]; do
  for s in slot1 slot2 slot3 slot4; do
    if mkdir $SL/$s 2>/dev/null; then GOT=$s; break; fi
  done
  [ -z "$GOT" ] && sleep 10
done
trap "rmdir $SL/$GOT 2>/dev/null" EXIT
echo "slot $GOT acquired $(date)" >> $LOG
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 LIQ_FIXES=AB
"$@" >> $LOG 2>&1
rc=$?
echo "exit $rc, slot $GOT released $(date)" >> $LOG
exit $rc
