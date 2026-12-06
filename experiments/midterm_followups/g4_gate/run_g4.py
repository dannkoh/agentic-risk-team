"""Replay the G4 gate on the test quarter (episodes starting and ending 2024-10-01 .. 2025-01-01, all 107 shards) in the
FIXED engine (liquidation_engine/sim_engine_fixed.py, LIQ_FIXES='AB'), same code path as liquidation_policy/run_policy.py
(same episode filter, prepare_records, EpisodeInfo, ScoreCache, candidate states, distance monitor 5% / 15 min).

python -B run_g4.py main [n|all] [first] [smoke]   g4_q* (8 thresholds, no monitor); the 14 dense leg caps
                                                   (N in 100 75 60 50 40 30 25 20 17 15 12 10 7 5) re-run only to count
                                                   the orders each refuses outright (their harm / cost rows must equal the
                                                   stored arms_main / arms_extra rows); g1_q0.1 as a reproduction check
python -B run_g4.py team [n|all] [first] [smoke]   g4mon_q* (G4 gate + distance monitor)
With 'smoke', also g1_q0.22 (main) / g1mon_q0.1 (team) as checks, written to work/smoke/.

Outputs: work/arms_g4main-SHARD.parquet, work/arms_g4team-SHARD.parquet (one row per episode x arm: the engine summary
fields + account, episode, arm, seed, start_ms, end_ms + sized_orders, kept_lt1_orders, refused_orders counted from the
size hook's kept fractions), work/kept_g4main-SHARD.pkl / kept_g4team-SHARD.pkl (kept fractions of every gate arm).
Exactly 3 worker processes.
"""
import glob
import json
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
import numpy as np                       # noqa: E402
import pandas as pd                      # noqa: E402

from g4lib import WORK, gate4, pl        # noqa: E402
import run_policy as rp                  # noqa: E402  (read-only: _row, monitor, MON, TH)

se = pl.se
WORKERS = 3
TH4 = json.load(open(f'{WORK}/thresholds_g4.json'))['thresholds']['g4']
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
DENSE_CAPS = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]


def main_arms(ei, cache, smoke):
    P = se.LiqPolicy
    for N in DENSE_CAPS:
        yield f'cap_N{N}', P(size=se.leg_cap(N))
    for q in LEVELS:
        yield f'g4_q{q}', P(size=gate4(ei, cache, TH4[q]))
    yield 'g1_q0.1', P(size=pl.gate('g1', ei, cache, rp.TH['thresholds']['g1']['0.1']))
    if smoke:
        yield 'g1_q0.22', P(size=pl.gate('g1', ei, cache, rp.TH['thresholds']['g1']['0.22']))


def team_arms(ei, cache, smoke):
    P = se.LiqPolicy
    for q in LEVELS:
        yield f'g4mon_q{q}', P(size=gate4(ei, cache, TH4[q]), leg_review=rp.monitor(), review_minutes=rp.MON['cadence'])
    if smoke:
        yield 'g1mon_q0.1', P(size=pl.gate('g1', ei, cache, rp.TH['thresholds']['g1']['0.1']), leg_review=rp.monitor(),
                              review_minutes=rp.MON['cadence'])


def shard(args):
    path, stage, smoke, out = args
    started = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    pc = pl.pctx()
    c = pc.c
    episodes = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    assert all(e['end_ms'] <= se.rc.END_MS for e in episodes)
    rows, kept = [], {}
    hits = misses = 0
    arms_fn = main_arms if stage == 'main' else team_arms
    for e in episodes:
        recs_rows = c.rows_for(e, name)
        recs = se.prepare_records(e, rows=recs_rows, c=c)
        ei = pl.EpisodeInfo(e, recs_rows, pc)
        cache = pl.ScoreCache()
        for arm, policy in arms_fn(ei, cache, smoke):
            s, rpl = se.replay_episode(e, policy, recs=recs, c=c, return_replay=True)
            k = np.asarray(rpl.kept, float)
            row = rp._row(e, arm, s)
            row.update(sized_orders=int(len(k)), kept_lt1_orders=int((k < 1).sum()), refused_orders=int((k <= 0).sum()))
            rows.append(row)
            if arm.startswith('g'):
                kept.setdefault(arm, []).append((e['account'], e['episode'], list(rpl.kept)))
        hits += cache.hits
        misses += cache.misses
    pd.DataFrame(rows).to_parquet(f'{out}/arms_g4{stage}-{name}.parquet')
    with open(f'{out}/kept_g4{stage}-{name}.pkl', 'wb') as f:
        pickle.dump(kept, f)
    return name, len(episodes), len(rows), round(time.time() - started, 1), hits, misses


if __name__ == '__main__':
    stage = sys.argv[1]
    assert stage in ('main', 'team')
    smoke = 'smoke' in sys.argv
    out = f'{WORK}/smoke' if smoke else WORK
    os.makedirs(out, exist_ok=True)
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107, len(paths)
    first = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] != 'smoke' else 0
    if len(sys.argv) > 2 and sys.argv[2] != 'all':
        paths = paths[first:first + int(sys.argv[2])]
    print(f'stage {stage}, {len(paths)} shards (first {first}), {WORKERS} workers, engine fixes {se.FIXES}, smoke {smoke}, out {out}', flush=True)
    t0 = time.time()
    total = 0
    with ProcessPoolExecutor(WORKERS) as pool:
        for i, (name, n, nrows, sec, hits, misses) in enumerate(pool.map(shard, [(p, stage, smoke, out) for p in paths])):
            total += n
            print(f'{name} episodes {n} rows {nrows} {sec}s cache hits {hits} misses {misses} | done {i + 1}/{len(paths)} '
                  f'episodes {total} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', total, 'episodes', round(time.time() - t0), 's', flush=True)
