"""Verifier: cap N + distance monitor for N in {60, 40, 25, 17, 12} on all 107 shards (test quarter), to test the
interpolation of the cap + monitor frontier. Same engine and monitor as run_policy.team_arms. 2 workers.
python -B verify/run_capmon_dense.py [n|all] -> verify/work/arms_capmonx-SHARD.parquet"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = REPO_ROOT + '/experiments/liquidation_policy'
os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ.setdefault('OMP_NUM_THREADS', '1')
sys.path.insert(0, HERE)
import pandas as pd       # noqa: E402
import policy_lib as pl   # noqa: E402
import run_policy as rp   # noqa: E402
se = pl.se
VW = f'{HERE}/verify/work'
XCAPS = [60, 40, 25, 17, 12]


def shard(path):
    t0 = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    c = pl.pctx().c
    eps = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    rows = []
    for e in eps:
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        for N in XCAPS:
            pol = se.LiqPolicy(size=se.leg_cap(N), leg_review=rp.monitor(), review_minutes=rp.MON['cadence'])
            rows.append(rp._row(e, f'capmon_N{N}', se.replay_episode(e, pol, recs=recs, c=c)))
    pd.DataFrame(rows).to_parquet(f'{VW}/arms_capmonx-{name}.parquet')
    return name, len(eps), len(rows), round(time.time() - t0, 1)


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107
    if len(sys.argv) > 1 and sys.argv[1] != 'all':
        paths = paths[:int(sys.argv[1])]
    t0, tot = time.time(), 0
    with ProcessPoolExecutor(2) as pool:
        for i, (name, n, nr, sec) in enumerate(pool.map(shard, paths)):
            tot += n
            print(name, n, nr, sec, f'{i + 1}/{len(paths)} episodes {tot} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', tot, 'episodes', round(time.time() - t0), 's', flush=True)
