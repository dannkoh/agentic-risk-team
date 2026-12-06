"""Verifier: re-run the builder's run_policy.shard on 10 shards (same code, same seeds) into verify/work, 2 workers.
python -B verify/rerun10.py STAGE   (main | match | team)"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = REPO_ROOT + '/experiments/liquidation_policy'
os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
sys.path.insert(0, HERE)
import policy_lib as pl          # noqa: E402
import run_policy as rp          # noqa: E402  (TH read from the builder's work/thresholds.json, read-only)
VW = f'{HERE}/verify/work'
pl.WORK = VW                     # outputs (and match.json) in verify/work; re-executed in every spawned worker
SHARDS = ['00001', '00011', '00021', '00031', '00041', '00051', '00061', '00071', '00081', '00091']


def job(args):
    pl.WORK = VW
    return rp.shard(args)


if __name__ == '__main__':
    stage = sys.argv[1]
    paths = [f'{pl.se.CF}/episodes/episodes-{s}.pkl' for s in SHARDS]
    print('stage', stage, 'engine fixes', pl.se.FIXES, flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(2) as pool:
        for i, res in enumerate(pool.map(job, [(p, stage) for p in paths])):
            print(res, f'{i + 1}/10 elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', round(time.time() - t0), 's', flush=True)
