"""Replay the collateral-aware gates on the test quarter (episodes starting and ending 2024-10-01 .. 2025-01-01) in the
fixed engine (LIQ_FIXES=AB), same code path as liquidation_policy/run_policy.py main_arms (no monitor), 3 workers.

python -B run_cgate.py FAMS N|all [smoke]
  FAMS: comma list of gh, ge, gc (e.g. gh,ge). N: first N shards (largest first) or all 107.
  smoke: write to work/smoke/ and add the check arm g1chk_q0.15 (policy_lib.gate('g1') at the builder's threshold) to
         compare with liquidation_policy/work/arms_main g1_q0.15 row for row.
Outputs: work/arms_cgate_{TAG}-SHARD.parquet (one row per episode x arm; engine summary fields + account, episode, arm,
seed, start_ms, end_ms), work/kept_cgate_{TAG}-SHARD.pkl (kept fractions of every gated order, per arm and episode).
TAG = FAMS joined by '' (e.g. ghge).
"""
import glob
import json
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd        # noqa: E402
import cg_lib as cg        # noqa: E402

pl, se = cg.pl, cg.se
WORKERS = 3
_CS = None


def shard(args):
    path, fams, out_dir, tag, check = args
    global _CS
    started = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    pc = pl.pctx()
    if _CS is None:
        _CS = cg.CScorers(pc, need_gc='gc' in fams)
    cs, c = _CS, pc.c
    TH = cg.thresholds()
    THB = json.load(open(f'{pl.WORK}/thresholds.json'))['thresholds']
    episodes = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    assert all(e['end_ms'] <= se.rc.END_MS for e in episodes)
    rows, kept = [], {}
    hits = misses = 0
    for e in episodes:
        recs_rows = c.rows_for(e, name)
        recs = se.prepare_records(e, rows=recs_rows, c=c)
        ei = pl.EpisodeInfo(e, recs_rows, pc)
        cache = pl.ScoreCache()
        arms = [(f'{f}_q{q}', se.LiqPolicy(size=cg.gate(f, ei, cache, TH[f][q], cs))) for f in fams for q in cg.LEVELS]
        if check:
            arms.append(('g1chk_q0.15', se.LiqPolicy(size=pl.gate('g1', ei, cache, THB['g1']['0.15'], pc))))
        for arm, policy in arms:
            s, rp = se.replay_episode(e, policy, recs=recs, c=c, return_replay=True)
            rows.append(dict(account=e['account'], episode=e['episode'], arm=arm, seed=-1, start_ms=e['start_ms'], end_ms=e['end_ms'],
                             **{k: v for k, v in s.items() if k != 'legs'}))
            kept.setdefault(arm, []).append((e['account'], e['episode'], list(rp.kept)))
        hits += cache.hits
        misses += cache.misses
    pd.DataFrame(rows).to_parquet(f'{out_dir}/arms_cgate_{tag}-{name}.parquet')
    with open(f'{out_dir}/kept_cgate_{tag}-{name}.pkl', 'wb') as f:
        pickle.dump(kept, f)
    return name, len(episodes), len(rows), round(time.time() - started, 1), hits, misses


if __name__ == '__main__':
    fams = sys.argv[1].split(',')
    assert all(f in cg.FAMS for f in fams), fams
    smoke = 'smoke' in sys.argv[3:]
    tag = ''.join(fams)
    out_dir = f'{cg.WORK}/smoke' if smoke else cg.WORK
    os.makedirs(out_dir, exist_ok=True)
    TH = cg.thresholds()
    assert all(f in TH and set(TH[f]) == set(cg.LEVELS) for f in fams), 'thresholds missing'
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107, len(paths)
    paths = sorted(paths, key=os.path.getsize, reverse=True)          # largest first, for load balance
    if sys.argv[2] != 'all':
        n = int(sys.argv[2])
        paths = paths[-n:] if smoke else paths[:n]                      # smoke: the n smallest shards
    print(f'fams {fams}, {len(paths)} shards, {WORKERS} workers, engine fixes {se.FIXES}, out {out_dir}', flush=True)
    t0 = time.time()
    total = 0
    with ProcessPoolExecutor(WORKERS) as pool:
        futs = [pool.submit(shard, (p, fams, out_dir, tag, smoke)) for p in paths]
        for i, fu in enumerate(as_completed(futs)):
            name, n, nrows, sec, hits, misses = fu.result()
            total += n
            print(f'{name} episodes {n} rows {nrows} {sec}s cache hits {hits} misses {misses} | done {i + 1}/{len(paths)} '
                  f'episodes {total} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', total, 'episodes', round(time.time() - t0), 's', flush=True)
