"""Verifier: two sensitivity runs on ALL 107 shards (test-quarter episodes only), same engine and code path as run_policy.py.

1. Embargo models: the builder's G1 / G2 use liquidation_hazard/work/models.pkl, whose training rows include 7,463 decisions
   (2.7% of training weight) made inside the test quarter by training episodes that started before 2024-10-01 and ran
   into Q4 (latest decision 2024-12-28), and 802 of the 12,069 positive y24 labels are Q4 liquidations. Here the gates use
   models_embargo.pkl (training episodes ending after 2024-09-30 dropped), with thresholds re-fixed from the embargoed
   training rows only (same q grid, same weighted-quantile rule). Arms g1e_q*, g2e_q*.
2. A denser leverage-cap frontier: N in {60, 40, 25, 17, 12} added to the builder's {100, 75, 50, 30, 20, 15, 10, 7, 5},
   to test the piecewise-linear interpolation of the cap frontier at G1's orders cut. Arms cap_N*.

python -B verify/run_extra.py thresholds      -> verify/work/thresholds_embargo.json (+ recomputed builder thresholds)
python -B verify/run_extra.py run [n|all]      -> verify/work/arms_extra-SHARD.parquet (2 workers)
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = REPO_ROOT + '/experiments/liquidation_policy'
os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
sys.path.insert(0, HERE)
import numpy as np            # noqa: E402
import pandas as pd           # noqa: E402
import pickle                 # noqa: E402
import policy_lib as pl       # noqa: E402
from hazard_model import HazardModel, ARITH_RAW, STATE_RAW, TRAIT_RAW   # noqa: E402

se = pl.se
VW = f'{HERE}/verify/work'
LEVELS = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
XCAPS = [60, 40, 25, 17, 12]
EMB = f'{pl.HAZ_DIR}/work/models_embargo.pkl'


def wquantile(x, w, q):
    o = np.argsort(x, kind='stable')
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])


def thresholds():
    rows = pd.read_parquet(f'{pl.HAZ_DIR}/work/rows_train.parquet')
    raw_cols = ARITH_RAW + STATE_RAW + TRAIT_RAW
    out = {}
    for tag, path, mask in (('builder_recomputed', None, np.ones(len(rows), bool)), ('embargo', EMB, rows.embargo_ok.to_numpy())):
        hm = HazardModel(path) if path else HazardModel()
        sc = pl.Scorers(hm)
        r = rows[mask]
        d = {c: r[c].to_numpy(float) for c in raw_cols}
        X = pl.fast_transform(d)
        w = r.w.to_numpy()
        out[tag] = {n: {q: wquantile(s, w, 1 - float(q)) for q in LEVELS} for n, s in (('g1', sc.g1(X, d)), ('g2', sc.g2(X, d)), ('g3', sc.g3(X, d)))}
        out[tag + '_rows'] = int(mask.sum())
    b = json.load(open(f'{pl.WORK}/thresholds.json'))['thresholds']
    out['builder_vs_recomputed_maxabs'] = max(abs(b[g][q] - out['builder_recomputed'][g][q]) for g in b for q in LEVELS)
    json.dump(out, open(f'{VW}/thresholds_embargo.json', 'w'), indent=1)
    print(json.dumps(out, indent=1))


_EMB_SC = None


def emb_scorers():
    global _EMB_SC
    if _EMB_SC is None:
        _EMB_SC = pl.Scorers(HazardModel(EMB))
    return _EMB_SC


def gate_emb(name, ei, cache, thr):
    sc = emb_scorers()
    fn = {'g1e': sc.g1, 'g2e': sc.g2}[name]

    def size(replay, r, k, t, notional):
        cs = pl.candidate_state(replay, r, k, t, notional, ei)
        if cs is None:
            return 1.0
        s = cache.scores(name, fn, *cs)
        ok = np.append(s <= thr, True)
        return float(pl.GRID[np.argmax(ok)])
    return size


def shard(path):
    started = time.time()
    TH = json.load(open(f'{VW}/thresholds_embargo.json'))['embargo']
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    pc = pl.pctx()
    c = pc.c
    episodes = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    rows = []
    for e in episodes:
        recs_rows = c.rows_for(e, name)
        recs = se.prepare_records(e, rows=recs_rows, c=c)
        ei = pl.EpisodeInfo(e, recs_rows, pc)
        cache = pl.ScoreCache()
        arms = [(f'cap_N{N}', se.LiqPolicy(size=se.leg_cap(N))) for N in XCAPS]
        for g in ('g1', 'g2'):
            for q in LEVELS:
                arms.append((f'{g}e_q{q}', se.LiqPolicy(size=gate_emb(g + 'e', ei, cache, TH[g][q]))))
        for arm, policy in arms:
            s = se.replay_episode(e, policy, recs=recs, c=c)
            rows.append(dict(account=e['account'], episode=e['episode'], arm=arm, seed=-1, start_ms=e['start_ms'], end_ms=e['end_ms'],
                             **{k: v for k, v in s.items() if k != 'legs'}))
    pd.DataFrame(rows).to_parquet(f'{VW}/arms_extra-{name}.parquet')
    return name, len(episodes), len(rows), round(time.time() - started, 1)


if __name__ == '__main__':
    if sys.argv[1] == 'thresholds':
        thresholds()
        sys.exit()
    paths = sorted(glob.glob(f'{se.CF}/episodes/episodes-*.pkl'))
    assert len(paths) == 107
    if len(sys.argv) > 2 and sys.argv[2] != 'all':
        paths = paths[:int(sys.argv[2])]
    t0 = time.time()
    tot = 0
    with ProcessPoolExecutor(2) as pool:
        for i, (name, n, nr, sec) in enumerate(pool.map(shard, paths)):
            tot += n
            print(name, n, nr, sec, f'{i + 1}/{len(paths)} episodes {tot} elapsed {time.time() - t0:.0f}s', flush=True)
    print('finished', tot, 'episodes', round(time.time() - t0), 's', flush=True)
