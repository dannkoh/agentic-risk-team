"""Per-shard replays of every arm in the simulated-liquidation engine (2 worker processes).

python -B run_arms.py main  [n_shards]            every arm of sim_engine.arms('main'); also the per-leg rows of R0 and
                                                  the kept fractions of R2_leg_N10 (for the chance arm)
python -B run_arms.py chance [n_shards] [seeds]   R6: random cuts matched to R2_leg_N10's cut rate and tenths
python -B run_arms.py open  [n_shards]            the minute-open sensitivity arms (meant for a subset of shards)
Outputs in work/: arms_{stage}-SHARD.parquet, legs_R0-SHARD.parquet, kept-SHARD.pkl, chance_match.pkl.
"""
import glob
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import sim_engine as se


def _row(e, arm, s, seed=-1):
    return dict(account=e['account'], episode=e['episode'], arm=arm, seed=seed, start_ms=e['start_ms'],
                end_ms=e['end_ms'], **{k: v for k, v in s.items() if k != 'legs'})


def shard(args):
    path, stage, matched, seeds = args
    started = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    c = se.ctx()
    episodes = pickle.load(open(path, 'rb'))
    rows, leg_rows, kept = [], [], []
    for e in episodes:
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        if stage == 'chance':
            rate, values, probabilities = matched
            for seed in range(seeds):
                policy = se.LiqPolicy(size=se.chance(rate, values, probabilities, se.chance_rng(seed, e)))
                rows.append(_row(e, 'R6_chance', se.replay_episode(e, policy, recs=recs, c=c), seed))
            continue
        for arm, policy, opts in se.arms(stage):
            if arm == 'R2_leg_N10':
                s, rp = se.replay_episode(e, policy, recs=recs, c=c, return_replay=True, **opts)
                kept.extend(rp.kept)
            else:
                s = se.replay_episode(e, policy, recs=recs, c=c, keep_legs=arm == 'R0_as_traded', **opts)
            if arm == 'R0_as_traded':
                for L in s['legs']:
                    leg_rows.append(dict(account=e['account'], episode=e['episode'], **L))
            rows.append(_row(e, arm, s))
    if stage == 'main':
        pd.DataFrame(leg_rows).to_parquet(f'{se.WORK}/legs_R0-{name}.parquet')
        with open(f'{se.WORK}/kept-{name}.pkl', 'wb') as f:
            pickle.dump(kept, f)
    pd.DataFrame(rows).to_parquet(f'{se.WORK}/arms_{stage}-{name}.parquet')
    return name, len(episodes), round(time.time() - started, 1)


if __name__ == '__main__':
    stage = sys.argv[1]
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    if len(sys.argv) > 2:
        paths = paths[:int(sys.argv[2])]
    seeds = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    matched = None
    if stage == 'chance':
        kept = []
        for p in sorted(glob.glob(f'{se.WORK}/kept-*.pkl')):
            kept += pickle.load(open(p, 'rb'))
        matched = se.match_chance(kept)
        print(f'matched to R2_leg_N10 over {len(kept)} sized orders: cut rate {matched[0]:.4f}, fractions '
              f'{dict(zip(matched[1].tolist(), np.round(matched[2], 4).tolist()))}', flush=True)
        with open(f'{se.WORK}/chance_match.pkl', 'wb') as f:
            pickle.dump(dict(rate=matched[0], values=matched[1], probabilities=matched[2], n=len(kept), seeds=seeds), f)
    with ProcessPoolExecutor(2) as pool:
        for name, n, sec in pool.map(shard, [(p, stage, matched, seeds) for p in paths]):
            print(name, n, sec, flush=True)
