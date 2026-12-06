"""Account stop and lock on the test quarter (episodes starting and ending 2024-10-01 .. 2025-01-01), in the FIXED
simulated-liquidation engine (liquidation_engine/sim_engine_fixed.py, LIQ_FIXES='AB'), same per-shard code path as
liquidation_policy/run_policy.py (prepare_records once per episode, every arm on the same records, replay_episode with
its defaults). Nothing in liquidation_policy/ or liquidation_engine/ is edited; both are imported read-only.

Arms (the development-period study's R1_acct_phi arms, sim_engine_fixed.arms('main'), and the same with the distance
monitor of run_policy.team_arms):
  R0chk          policy None (as traded): a check row, must equal the stored R0 of liquidation_policy/work/arms_main-*
  acct_phi25     LiqPolicy(stop=True, phi=0.25)
  acct_phi50     LiqPolicy(stop=True, phi=0.5)
  acctmon_phi25  LiqPolicy(stop=True, phi=0.25, leg_review=distance_monitor(0.05), review_minutes=15)
  acctmon_phi50  LiqPolicy(stop=True, phi=0.5,  leg_review=distance_monitor(0.05), review_minutes=15)

python -B run_acct.py [n_shards|all] [first_shard] -> work/arms_acct-SHARD.parquet (3 worker processes)
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

os.environ['LIQ_FIXES'] = 'AB'
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
HERE = os.path.dirname(os.path.abspath(__file__))
POL = REPO_ROOT + '/experiments/liquidation_policy'
sys.path.insert(0, POL)
import pandas as pd       # noqa: E402
import policy_lib as pl   # noqa: E402  (read-only; asserts the fixed engine with fixes A and B)

se = pl.se
WORK = f'{HERE}/work'
WORKERS = 3
MON = dict(m=0.05, cadence=15)    # run_policy.MON


def arms():
    P = se.LiqPolicy
    yield 'R0chk', None
    for phi in (0.25, 0.5):
        yield f'acct_phi{int(phi * 100)}', P(stop=True, phi=phi)
    for phi in (0.25, 0.5):
        yield f'acctmon_phi{int(phi * 100)}', P(stop=True, phi=phi, leg_review=se.distance_monitor(MON['m']), review_minutes=MON['cadence'])


def _row(e, arm, s):
    return dict(account=e['account'], episode=e['episode'], arm=arm, seed=-1, start_ms=e['start_ms'], end_ms=e['end_ms'],
                **{k: v for k, v in s.items() if k != 'legs'})


def shard(path):
    started = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    c = se.ctx()
    episodes = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    assert all(e['end_ms'] <= se.rc.END_MS for e in episodes)
    rows = []
    for e in episodes:
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        for arm, policy in arms():
            rows.append(_row(e, arm, se.replay_episode(e, policy, recs=recs, c=c)))
    pd.DataFrame(rows).to_parquet(f'{WORK}/arms_acct-{name}.parquet')
    return name, len(episodes), len(rows), round(time.time() - started, 1)


if __name__ == '__main__':
    assert se.FIXES == 'AB' and se.FIX_REFUSED and se.FIX_RELFRAC
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107, len(paths)
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    if len(sys.argv) > 1 and sys.argv[1] != 'all':
        paths = paths[first:first + int(sys.argv[1])]
    print(f'{len(paths)} shards from {first}, {WORKERS} workers, engine fixes {se.FIXES}', flush=True)
    t0, total = time.time(), 0
    with ProcessPoolExecutor(WORKERS) as pool:
        for i, (name, n, nr, sec) in enumerate(pool.map(shard, paths)):
            total += n
            print(f'{name} episodes {n} rows {nr} {sec}s | done {i + 1}/{len(paths)} episodes {total} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', total, 'episodes', round(time.time() - t0), 's', flush=True)
