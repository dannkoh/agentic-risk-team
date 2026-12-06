#!/bin/zsh
REPO_ROOT=${REPO_ROOT:-$(git -C "${SLURM_SUBMIT_DIR:-$(dirname "$0")}" rev-parse --show-toplevel)}
# Every phase as run, one after another, so that at most 2 worker processes are ever busy.
# (The phases were launched in this order across several invocations; re-running this file repeats them all,
#  skipping shards whose parts/<phase>/shard-*.parquet already exist.)
cd $REPO_ROOT/experiments/monitor_placebos
PY=(${PY:-python3} -B)
R=$(python3 -c "print(','.join([f'random_g5x1_s{s}' for s in range(20)] + [f'random_g5x{x}_s{s}' for x in (2,4,8) for s in range(5)]))")
M=$(python3 -c "print(','.join([f'const_q{q}' for q in (0.99,0.97,0.95,0.9,0.8,0.7,0.5)] + [f'size_m{m:g}' for m in (0.5,1,1.5,2,3)] + [f'cppi_g5_T{t}' for t in (15,30,60,240,480,960,1440,2880)] + [f'cppi_g{g}_T{t}' for g in (1,20) for t in (480,1440,2880,5760)] + [f'cushion_M{x}' for x in (100,70,50,35,20)]))")
$PY run_arms.py --phase base --arms as_traded,stop,cppi_g1_T120,cppi_g5_T120,cppi_g20_T120 > logs/base.log 2>&1 || exit 1
$PY make_match.py > logs/make_match.log 2>&1 || exit 1                       # writes match.json from phase base
$PY run_arms.py --phase random --arms $R > logs/random.log 2>&1 || exit 1
$PY run_arms.py --phase main --arms $M > logs/main.log 2>&1 || exit 1
$PY run_arms.py --phase event --arms cppi_g1_T5,cppi_g5_T5,cppi_g20_T5 > logs/event.log 2>&1 || exit 1
$PY find_matched_T.py > logs/find_matched_T.log 2>&1 || exit 1               # writes matched_T.json: {"1": 1106, "5": 1124, "20": 1224}
$PY run_arms.py --phase matched --arms cppi_g1_T1106,cppi_g5_T1124,cppi_g20_T1224 > logs/matched.log 2>&1 || exit 1
$PY run_arms.py --phase fast_placebo --arms size_m1_T5,cushion_M50_T5 > logs/fast_placebo.log 2>&1 || exit 1
$PY run_arms.py --phase enginecheck --arms as_traded,stop,cppi_g5_T120,random_g5x1_s3 --limit 3 > logs/enginecheck.log 2>&1 || exit 1
$PY summarize.py > /dev/null 2> logs/summ.err && $PY plot_frontier.py
echo chain done > logs/chain.done
