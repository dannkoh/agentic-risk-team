#!/bin/bash
# Acquire one 3-core CPU slot, run the given command, release the slot on exit (success or failure).
SL=${TMPDIR:-/tmp}/cpu_slots
mkdir -p "$SL"
GOT=""
until [ -n "$GOT" ]; do
  for s in slot1 slot2 slot3 slot4; do
    if mkdir "$SL/$s" 2>/dev/null; then GOT="$s"; break; fi
  done
  [ -z "$GOT" ] && sleep 10
done
trap 'rmdir "$SL/$GOT" 2>/dev/null; echo "released $GOT $(date +%T)"' EXIT
echo "acquired $GOT $(date +%T)"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 LIQ_FIXES=AB
"$@"
