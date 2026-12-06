"""Replay the money gates (DESIGN.md) on the episodes that start and end in October to December 2024, shard by shard,
in the same fixed engine as liquidation_policy (LIQ_FIXES=AB). Writes work/arms_money-SHARD.parquet, one row per
episode x arm in the same format as liquidation_policy/work/arms_main-SHARD.parquet, so the two join episode by episode.

python -B run.py [n_shards|all] [first_shard]          (GATES=a,b STAGE=name to replay other gates into arms_name-*)
"""
import glob
import json
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
import pandas as pd   # noqa: E402

import money_lib as ml   # noqa: E402

pl = ml.pl
se = pl.se
WORKERS = int(os.environ.get('WORKERS', '6'))
TH = json.load(open(f'{ml.WORK}/thresholds.json'))
LEVELS = [str(q) for q in TH['cut_levels']]
RUN_GATES = os.environ.get('GATES', ','.join(g for g in ml.GATES if g not in ml.SHARE_GATES)).split(',')
STAGE = os.environ.get('STAGE', 'money')   # output prefix: arms_<STAGE>-SHARD.parquet


def arms(ei, cache):
    for g in RUN_GATES:
        for q in LEVELS:
            yield f'{g}_q{q}', se.LiqPolicy(size=ml.gate(g, ei, cache, TH['thresholds'][g][q]))


def shard(path):
    started = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    pc = pl.pctx()
    c = pc.c
    episodes = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    assert all(e['end_ms'] <= se.rc.END_MS for e in episodes)
    rows, hits, misses = [], 0, 0
    for e in episodes:
        recs_rows = c.rows_for(e, name)
        recs = se.prepare_records(e, rows=recs_rows, c=c)
        ei = pl.EpisodeInfo(e, recs_rows, pc)
        cache = pl.ScoreCache()
        for arm, policy in arms(ei, cache):
            s = se.replay_episode(e, policy, recs=recs, c=c)
            rows.append(dict(account=e['account'], episode=e['episode'], arm=arm, seed=-1, start_ms=e['start_ms'], end_ms=e['end_ms'],
                             **{k: v for k, v in s.items() if k != 'legs'}))
        hits += cache.hits
        misses += cache.misses
    pd.DataFrame(rows).to_parquet(f'{ml.WORK}/arms_{STAGE}-{name}.parquet')
    return name, len(episodes), len(rows), round(time.time() - started, 1), hits, misses


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107, len(paths)
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    if len(sys.argv) > 1 and sys.argv[1] != 'all':
        paths = paths[first:first + int(sys.argv[1])]
    print(f'{len(paths)} shards, {WORKERS} workers, engine fixes {se.FIXES}', flush=True)
    t0, total = time.time(), 0
    with ProcessPoolExecutor(WORKERS) as pool:
        for i, (name, n, nrows, sec, hits, misses) in enumerate(pool.map(shard, paths)):
            total += n
            print(f'{name} episodes {n} rows {nrows} {sec}s cache hits {hits} misses {misses} | done {i + 1}/{len(paths)} '
                  f'episodes {total} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', total, 'episodes', round(time.time() - t0), 's', flush=True)
