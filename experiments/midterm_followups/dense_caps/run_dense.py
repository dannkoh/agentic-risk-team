"""Dense leverage caps around the two headline points, replayed (not interpolated) on the test quarter.

Arms (same engine, same code path as liquidation_policy/run_policy.py main_arms / team_arms and verify/run_extra.py,
verify/run_capmon_dense.py; fixed engine LIQ_FIXES=AB; test-quarter episodes = start_ms >= policy_lib.SPLIT):
  cap_N{62,64,66,68,70,72}      P(size=leg_cap(N))                                       (no monitor; brackets G1 q=0.10)
  capmon_N{62,64,66,68,70,72}   P(size=leg_cap(N), leg_review=distance_monitor(0.05),
                                  review_minutes=15)                                     (brackets G1 + monitor q=0.10)

python -B run_dense.py smoke              shards 00001..00003, the 12 new arms + cap_N75, cap_N60, capmon_N75, capmon_N60,
                                          which are compared against the stored liquidation_policy / verify rows
                                          -> work/smoke/arms_dense-SHARD.parquet, work/smoke/compare.json
python -B run_dense.py run PART NPARTS    shards[PART::NPARTS] (largest first), the 12 new arms, 3 worker processes
                                          -> work/arms_dense-SHARD.parquet
Nothing outside this folder is written; liquidation_policy modules are imported read-only.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

LP = REPO_ROOT + '/experiments/liquidation_policy'
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ['LIQ_FIXES'] = 'AB'
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
sys.path.insert(0, LP)
import numpy as np        # noqa: E402
import pandas as pd       # noqa: E402
import policy_lib as pl   # noqa: E402  (read-only)
import run_policy as rp   # noqa: E402  (read-only: _row, monitor, MON)

se = pl.se
assert se.FIX_REFUSED and se.FIX_RELFRAC
WORKERS = 3
NEW = [72, 70, 68, 66, 64, 62]
CHECK = [75, 60]


def arms(caps):
    P = se.LiqPolicy
    for N in caps:
        yield f'cap_N{N}', P(size=se.leg_cap(N))
    for N in caps:
        yield f'capmon_N{N}', P(size=se.leg_cap(N), leg_review=rp.monitor(), review_minutes=rp.MON['cadence'])


def shard(args):
    path, caps, outdir = args
    t0 = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    c = pl.pctx().c
    eps = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    assert all(e['end_ms'] <= se.rc.END_MS for e in eps)
    rows = []
    for e in eps:
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        for arm, pol in arms(caps):
            rows.append(rp._row(e, arm, se.replay_episode(e, pol, recs=recs, c=c)))
    pd.DataFrame(rows).to_parquet(f'{outdir}/arms_dense-{name}.parquet')
    return name, len(eps), len(rows), round(time.time() - t0, 1)


def run(paths, caps, outdir):
    print(f'{len(paths)} shards, {WORKERS} workers, caps {caps}, engine fixes {se.FIXES}, pid {os.getpid()}', flush=True)
    t0, tot = time.time(), 0
    with ProcessPoolExecutor(WORKERS) as pool:
        for i, (name, n, nr, sec) in enumerate(pool.map(shard, [(p, caps, outdir) for p in paths])):
            tot += n
            print(name, 'episodes', n, 'rows', nr, f'{sec}s', f'{i + 1}/{len(paths)} episodes {tot} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', tot, 'episodes', round(time.time() - t0), 's', flush=True)


def compare(names, outdir):
    """New rows of cap_N75 / cap_N60 / capmon_N75 / capmon_N60 against the stored rows of the same arms."""
    src = {'cap_N75': f'{LP}/work/arms_main', 'capmon_N75': f'{LP}/work/arms_team',
           'cap_N60': f'{LP}/verify/work/arms_extra', 'capmon_N60': f'{LP}/verify/work/arms_capmonx'}
    num = ['destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional', 'increase_orders', 'increase_notional', 'exposure',
           'ledger_net', 'policy_trims', 'policy_closes']
    out = {}
    for arm, pref in src.items():
        mine = pd.concat([pd.read_parquet(f'{outdir}/arms_dense-{n}.parquet') for n in names])
        theirs = pd.concat([pd.read_parquet(f'{pref}-{n}.parquet') for n in names])
        a = mine[mine.arm == arm].set_index(['account', 'episode']).sort_index()
        b = theirs[theirs.arm == arm].set_index(['account', 'episode']).sort_index()
        assert a.index.equals(b.index), arm
        out[arm] = dict(episodes=int(len(a)), max_abs_diff={k: float(np.nanmax(np.abs(a[k].to_numpy(float) - b[k].to_numpy(float)))) for k in num})
    json.dump(out, open(f'{outdir}/compare.json', 'w'), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107, len(paths)
    if sys.argv[1] == 'smoke':
        out = f'{HERE}/work/smoke'
        os.makedirs(out, exist_ok=True)
        run(paths[:3], NEW + CHECK, out)
        compare([os.path.basename(p)[9:14] for p in paths[:3]], out)
    else:
        part, nparts = int(sys.argv[2]), int(sys.argv[3])
        sub = sorted(paths[part::nparts], key=os.path.getsize, reverse=True)
        run(sub, NEW, f'{HERE}/work')
