#!/bin/bash
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
# GH + GE: smoke (3 smallest shards, 3 workers) -> automated check -> full replay on 107 shards; runs inside with_slot.sh
cd $REPO_ROOT/experiments/midterm_followups/collateral_gate
PY=${PY:-python3}
$PY -B run_cgate.py gh,ge 3 smoke && $PY -B smoke_check.py ghge && $PY -B run_cgate.py gh,ge all
