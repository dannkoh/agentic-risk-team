"""Per-shard replays of the test quarter (episodes starting and ending 2024-10-01 .. 2025-01-01) in the FIXED
simulated-liquidation engine (liquidation_engine/sim_engine_fixed.py, LIQ_FIXES='AB'), at most 3 worker processes.

python -B run_policy.py main  [n_shards|all] [first_shard]     phase 1: R0 (probe), leg caps, leg stop, gates G1 G2 G3
python -B run_policy.py match [n_shards|all] [first_shard]     phase 2: chance and oracle at three G1 thresholds
                                                               (needs work/match.json, written by match_setup.py)
python -B run_policy.py team  [n_shards|all] [first_shard]     phase 3: distance monitor alone, cap + monitor, gate + monitor

Outputs (work/): arms_main-SHARD.parquet / arms_match-SHARD.parquet (one row per episode x arm x seed: the engine's
summary fields + account, episode, arm, seed, start_ms, end_ms), probe-SHARD.parquet (every gated order of R0: f = 1
features, G1 / G2 / G3 scores, the leg lifetime it joined and whether R0's venue rule liquidates that lifetime within
24 h), kept-SHARD.pkl (kept fractions of every gate arm, per episode), run_*.log.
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
import numpy as np        # noqa: E402
import pandas as pd       # noqa: E402

import policy_lib as pl   # noqa: E402

se = pl.se
WORKERS = 3
CAPS = [5, 7, 10, 15, 20, 30, 50, 75, 100]
MON = dict(m=0.05, cadence=15)
TH = json.load(open(f'{pl.WORK}/thresholds.json'))
LEVELS = [str(q) for q in TH['cut_levels']]


def _row(e, arm, s, seed=-1):
    return dict(account=e['account'], episode=e['episode'], arm=arm, seed=seed, start_ms=e['start_ms'], end_ms=e['end_ms'],
                **{k: v for k, v in s.items() if k != 'legs'})


def monitor():
    return se.distance_monitor(MON['m'])


def main_arms(ei, cache):
    """(name, policy) of phase 1 (no monitor), after the probe: caps, the leg stop, the three gates."""
    P = se.LiqPolicy
    for N in CAPS:
        yield f'cap_N{N}', P(size=se.leg_cap(N))
    yield 'legstop_f50', P(leg_stop=0.5)
    for g in ('g1', 'g2', 'g3'):
        for q in LEVELS:
            yield f'{g}_q{q}', P(size=pl.gate(g, ei, cache, TH['thresholds'][g][q]))


def team_arms(ei, cache):
    """(name, policy) of phase 3: the distance monitor (remaining / S >= 5%, every 15 min) alone and with each sizing rule."""
    P = se.LiqPolicy
    yield 'mon_m5_15', P(leg_review=monitor(), review_minutes=MON['cadence'])
    for N in CAPS:
        yield f'capmon_N{N}', P(size=se.leg_cap(N), leg_review=monitor(), review_minutes=MON['cadence'])
    for g in ('g1', 'g3', 'g2'):
        for q in LEVELS:
            yield f'{g}mon_q{q}', P(size=pl.gate(g, ei, cache, TH['thresholds'][g][q]), leg_review=monitor(), review_minutes=MON['cadence'])


def shard(args):
    path, stage = args
    started = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    pc = pl.pctx()
    c = pc.c
    episodes = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    assert all(e['end_ms'] <= se.rc.END_MS for e in episodes)
    match = json.load(open(f'{pl.WORK}/match.json')) if stage == 'match' else None
    rows, probe_rows, kept = [], [], {}
    hits = misses = 0
    for e in episodes:
        recs_rows = c.rows_for(e, name)
        recs = se.prepare_records(e, rows=recs_rows, c=c)
        ei = pl.EpisodeInfo(e, recs_rows, pc)
        cache = pl.ScoreCache()
        if stage == 'main':
            probe = pl.Probe(ei, cache, pc)
            s, rp = se.replay_episode(e, se.LiqPolicy(size=probe), recs=recs, c=c, return_replay=True)
            rows.append(_row(e, 'R0', s))
            t_liq = {(L['leg_id'], L['life']): (L['t_liq'] if L['closed_by'] == 'venue' else np.nan) for L in rp.done}
            for pr in probe.rows:
                tl = t_liq.get((pr['leg_id'], pr['life']), np.nan)
                probe_rows.append(dict(account=e['account'], episode=e['episode'], t_liq_sim=tl,
                                       liq24_sim=bool(np.isfinite(tl) and pr['t'] <= tl <= pr['t'] + pl.DAY), **pr))
            for arm, policy in main_arms(ei, cache):
                s, rp = se.replay_episode(e, policy, recs=recs, c=c, return_replay=True)
                rows.append(_row(e, arm, s))
                if arm[0] == 'g':
                    kept.setdefault(arm, []).append((e['account'], e['episode'], list(rp.kept)))
        elif stage == 'team':
            for arm, policy in team_arms(ei, cache):
                rows.append(_row(e, arm, se.replay_episode(e, policy, recs=recs, c=c)))
        else:
            key = f"{e['account']}|{e['episode']}"
            pos = set(match['positives'].get(key, []))
            pos_ep = set(match['positives_ep'].get(key, []))
            for j, m in enumerate(match['levels']):
                for seed in range(match['seeds']):
                    rng = pl.rng_for(seed, e, salt=100 + j)
                    policy = se.LiqPolicy(size=se.chance(m['rate'], np.array(m['values']), np.array(m['probabilities']), rng))
                    rows.append(_row(e, f"chance_{m['arm']}", se.replay_episode(e, policy, recs=recs, c=c), seed))
                for seed in range(m['oracle_seeds']):
                    rng = pl.rng_for(seed, e, salt=200 + j)
                    policy = se.LiqPolicy(size=pl.oracle(pos, m['oracle_q'], rng))
                    rows.append(_row(e, f"oracle_{m['arm']}", se.replay_episode(e, policy, recs=recs, c=c), seed))
                for seed in range(m['oracle_ep_seeds']):
                    rng = pl.rng_for(seed, e, salt=300 + j)
                    policy = se.LiqPolicy(size=pl.oracle(pos_ep, m['oracle_ep_q'], rng))
                    rows.append(_row(e, f"oracleep_{m['arm']}", se.replay_episode(e, policy, recs=recs, c=c), seed))
        hits += cache.hits
        misses += cache.misses
    pd.DataFrame(rows).to_parquet(f'{pl.WORK}/arms_{stage}-{name}.parquet')
    if stage == 'main':
        pd.DataFrame(probe_rows).to_parquet(f'{pl.WORK}/probe-{name}.parquet')
        with open(f'{pl.WORK}/kept-{name}.pkl', 'wb') as f:
            pickle.dump(kept, f)
    return name, len(episodes), len(rows), round(time.time() - started, 1), hits, misses


if __name__ == '__main__':
    stage = sys.argv[1]
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107, len(paths)
    first = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    if len(sys.argv) > 2 and sys.argv[2] != 'all':
        paths = paths[first:first + int(sys.argv[2])]
    print(f'stage {stage}, {len(paths)} shards, {WORKERS} workers, engine fixes {se.FIXES}', flush=True)
    t0 = time.time()
    total = 0
    with ProcessPoolExecutor(WORKERS) as pool:
        for i, (name, n, nrows, sec, hits, misses) in enumerate(pool.map(shard, [(p, stage) for p in paths])):
            total += n
            print(f'{name} episodes {n} rows {nrows} {sec}s cache hits {hits} misses {misses} | done {i + 1}/{len(paths)} '
                  f'episodes {total} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', total, 'episodes', round(time.time() - t0), 's', flush=True)
