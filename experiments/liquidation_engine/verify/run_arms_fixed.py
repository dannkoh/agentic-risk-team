"""Verifier's per-shard replays (2 workers): the builder's run_arms.py pointed at a chosen engine module and output folder.

python -B verify/run_arms_fixed.py <engine: orig|fixed> <stage: main|chance> <n_shards|all> [seeds] [first_shard]
  engine 'orig'  = sim_engine (unchanged; re-run to check determinism against work/)
  engine 'fixed' = sim_engine_fixed with LIQ_FIXES from the environment (default AB)
Outputs: verify/work/<tag>/arms_<stage>-SHARD.parquet (+ legs_R0, kept for main), tag = orig | fixed_<LIQ_FIXES>.
The chance stage uses the builder's full-sample chance_match.pkl (same matched rate and tenths)."""
import glob
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
ENGINE = sys.argv[1]
if ENGINE == 'orig':
    import sim_engine as se
    TAG = 'orig'
else:
    import sim_engine_fixed as se
    TAG = f'fixed_{se.FIXES}'
OUT = f'{HERE}/verify/work/{TAG}'
os.makedirs(OUT, exist_ok=True)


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
        pd.DataFrame(leg_rows).to_parquet(f'{OUT}/legs_R0-{name}.parquet')
        with open(f'{OUT}/kept-{name}.pkl', 'wb') as f:
            pickle.dump(kept, f)
    pd.DataFrame(rows).to_parquet(f'{OUT}/arms_{stage}-{name}.parquet')
    return name, len(episodes), round(time.time() - started, 1)


if __name__ == '__main__':
    stage = sys.argv[2]
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    first = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    if len(sys.argv) > 3 and sys.argv[3] != 'all':
        paths = paths[first:first + int(sys.argv[3])]
    seeds = int(sys.argv[4]) if len(sys.argv) > 4 else 10
    matched = None
    if stage == 'chance':
        cm = pickle.load(open(f'{HERE}/work/chance_match.pkl', 'rb'))
        matched = (cm['rate'], cm['values'], cm['probabilities'])
        print(f"chance matched to the builder's R2_leg_N10 over {cm['n']} orders: rate {cm['rate']:.4f}", flush=True)
    print(f'engine {TAG}, stage {stage}, {len(paths)} shards -> {OUT}', flush=True)
    with ProcessPoolExecutor(2) as pool:
        for name, n, sec in pool.map(shard, [(p, stage, matched, seeds) for p in paths]):
            print(name, n, sec, flush=True)
