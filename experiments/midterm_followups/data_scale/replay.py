"""Replays behind Tables 4 and 6 at several training-data sizes, in the fixed simulated-liquidation engine.

The engine, the gates and the controls are the midterm's own code (liquidation_engine/sim_engine_fixed.py with
LIQ_FIXES=AB, liquidation_policy/policy_lib.py, midterm_followups/g4_gate/g4lib.py); this driver only chooses which
episodes and arms to replay and where to write, so that one extended ledger serves every scale. Paths come from the
environment (see job_tables.sbatch): RC_WORK / RC_EPISODES (ledger and episode shards), HZ_WORK (rows, traits),
HZ_MODELS (the scale's model bundle), POL_WORK is not used (every output goes to --out).

Tasks
  rules   --from D            Table 4 rules (the eleven arms below) on every episode starting on or after D, plus the kept
                              fractions of the 10x leverage cap (for random refusal). -> arms_rules-S.parquet, kept_rules-S.pkl
  chance  --from D --rules R  random refusal matched to the 10x cap over the episodes starting on or after D (rate and
                              tenths from R/kept_rules-*), 10 seeds averaged later. -> arms_chance-S.parquet, chance_match.json
  base                        scoring quarter, model-free arms: as traded (with the probe that labels the perfect-foresight
                              positives), 14 leverage caps, the trim alone and the 14 caps with the trim. -> arms_base-S, probe-S
  thresholds                  the scale's gate thresholds from its own training rows (G1 trees, G2 position-only logistic,
                              G3 barrier, G4 three-group logistic; weighted quantile at 1 - q). -> thresholds.json
  gates   --base B            scoring quarter, the scale's gates at eight thresholds each, and G1 / G3 with the trim.
                              -> arms_gates-S.parquet, kept_gates-S.pkl
  match   --base B            random refusal and perfect foresight matched to G1 at three thresholds (match_setup.py's rule).
                              -> match.json, then arms_match-S.parquet
Every shard is written once; a rerun skips shards whose output exists.
"""
import argparse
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
EXP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (f'{EXP}/liquidation_policy', f'{EXP}/midterm_followups/g4_gate'):
    sys.path.insert(0, p)
import numpy as np            # noqa: E402
import pandas as pd           # noqa: E402
import pyarrow.parquet as pq   # noqa: E402

import policy_lib as pl       # noqa: E402
from g4lib import G4Scorer, gate4   # noqa: E402

se = pl.se
RULES = ['R0_as_traded', 'R2_leg_N5', 'R2_leg_N10', 'R2_leg_N20', 'R2_leg_N50', 'R1_leg_f50', 'R4_m5_15', 'R4_m5_120',
         'R7b_N20_m5_15', 'R1_acct_phi25', 'R8_declared_stop']
CHANCE_SEEDS = 10
DENSE_CAPS = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]
CUT_LEVELS = [0.03, 0.06, 0.10, 0.15, 0.22, 0.30, 0.45, 0.60]
LEVELS = [str(q) for q in CUT_LEVELS]
MON = dict(m=0.05, cadence=15)
PAPER_LEVELS = ['g1_q0.1', 'g1_q0.22', 'g1_q0.3']
MATCH_SEEDS = 5


def ms(day):
    return int(pd.Timestamp(day, tz='UTC').timestamp() * 1000)


def row(e, arm, s, seed=-1):
    return dict(account=e['account'], episode=e['episode'], arm=arm, seed=seed, start_ms=e['start_ms'], end_ms=e['end_ms'],
                **{k: v for k, v in s.items() if k != 'legs'})


def monitor_policy(size=None):
    return se.LiqPolicy(size=size, leg_review=se.distance_monitor(MON['m']), review_minutes=MON['cadence'])


# ---------------------------------------------------------------- per-shard work
def shard(args):
    task, path, out, opt = args
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    target = f"{out}/arms_{task}-{name}.parquet"
    if os.path.exists(target):
        return name, -1, 0, 0.0
    t0 = time.time()
    episodes = pickle.load(open(path, 'rb'))
    if task in ('rules', 'chance'):
        episodes = [e for e in episodes if e['start_ms'] >= opt['from_ms']]
    else:
        episodes = [e for e in episodes if e['start_ms'] >= pl.SPLIT]
    assert all(e['end_ms'] <= se.rc.END_MS for e in episodes)
    rows, extra, kept = [], [], {}
    if task in ('rules', 'chance'):
        c = se.ctx()
        arms = [a for a in se.arms('main') if a[0] in RULES]
        assert len(arms) == len(RULES)
        for e in episodes:
            recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
            if task == 'chance':
                rate, values, probs = opt['match']
                for seed in range(CHANCE_SEEDS):
                    policy = se.LiqPolicy(size=se.chance(rate, values, probs, se.chance_rng(seed, e)))
                    rows.append(row(e, 'R6_chance', se.replay_episode(e, policy, recs=recs, c=c), seed))
                continue
            for arm, policy, o in arms:
                if arm == 'R2_leg_N10':
                    s, rp = se.replay_episode(e, policy, recs=recs, c=c, return_replay=True, **o)
                    kept[(e['account'], e['episode'])] = (e['start_ms'], list(rp.kept))
                else:
                    s = se.replay_episode(e, policy, recs=recs, c=c, **o)
                rows.append(row(e, arm, s))
    else:
        pc = pl.pctx()
        c = pc.c
        th = opt.get('th')
        g4 = G4Scorer(pc.hm) if task == 'gates' else None
        match = opt.get('match')
        for e in episodes:
            recs_rows = c.rows_for(e, name)
            recs = se.prepare_records(e, rows=recs_rows, c=c)
            ei = pl.EpisodeInfo(e, recs_rows, pc)
            cache = pl.ScoreCache()
            if task == 'base':
                probe = pl.Probe(ei, cache, pc)
                s, rp = se.replay_episode(e, se.LiqPolicy(size=probe), recs=recs, c=c, return_replay=True)
                rows.append(row(e, 'R0', s))
                t_liq = {(L['leg_id'], L['life']): (L['t_liq'] if L['closed_by'] == 'venue' else np.nan) for L in rp.done}
                for pr in probe.rows:
                    tl = t_liq.get((pr['leg_id'], pr['life']), np.nan)
                    extra.append(dict(account=e['account'], episode=e['episode'], item=pr['item'], t=pr['t'], gated=pr['gated'],
                                      t_liq_sim=tl, liq24_sim=bool(np.isfinite(tl) and pr['t'] <= tl <= pr['t'] + pl.DAY)))
                arms = [(f'cap_N{N}', se.LiqPolicy(size=se.leg_cap(N))) for N in DENSE_CAPS]
                arms.append(('mon_m5_15', monitor_policy()))
                arms += [(f'capmon_N{N}', monitor_policy(se.leg_cap(N))) for N in DENSE_CAPS]
            elif task == 'gates':
                arms = []
                for g in ('g1', 'g2', 'g3'):
                    arms += [(f'{g}_q{q}', se.LiqPolicy(size=pl.gate(g, ei, cache, th[g][q], pc))) for q in LEVELS]
                arms += [(f'g4_q{q}', se.LiqPolicy(size=gate4_with(g4, ei, cache, th['g4'][q]))) for q in LEVELS]
                for g in ('g1', 'g3'):
                    arms += [(f'{g}mon_q{q}', monitor_policy(pl.gate(g, ei, cache, th[g][q], pc))) for q in LEVELS]
            else:   # match
                key = f"{e['account']}|{e['episode']}"
                pos = set(match['positives'].get(key, []))
                arms = []
                for j, m in enumerate(match['levels']):
                    for seed in range(MATCH_SEEDS):
                        rng = pl.rng_for(seed, e, salt=100 + j)
                        arms.append((f"chance_{m['arm']}", se.LiqPolicy(size=se.chance(m['rate'], np.array(m['values']),
                                                                                         np.array(m['probabilities']), rng)), seed))
                    if j == 0:
                        for seed in range(m['oracle_seeds']):
                            rng = pl.rng_for(seed, e, salt=200 + j)
                            arms.append((f"oracle_{m['arm']}", se.LiqPolicy(size=pl.oracle(pos, m['oracle_q'], rng)), seed))
                for arm, policy, seed in arms:
                    rows.append(row(e, arm, se.replay_episode(e, policy, recs=recs, c=c), seed))
                continue
            for arm, policy in arms:
                s, rp = se.replay_episode(e, policy, recs=recs, c=c, return_replay=True)
                rows.append(row(e, arm, s))
                if arm.startswith('g1_q'):
                    kept.setdefault(arm, []).append((e['account'], e['episode'], list(rp.kept)))
    if task == 'base':
        pd.DataFrame(extra).to_parquet(f'{out}/probe-{name}.parquet')
    if task in ('rules', 'gates'):
        with open(f'{out}/kept_{task}-{name}.pkl', 'wb') as f:
            pickle.dump(kept, f)
    pd.DataFrame(rows).to_parquet(target)
    return name, len(episodes), len(rows), round(time.time() - t0, 1)


def gate4_with(scorer, ei, cache, thr):
    """g4lib.gate4 with an explicit scorer (the scale's three-group logistic)."""
    def size(replay, r, k, t, notional):
        cs = pl.candidate_state(replay, r, k, t, notional, ei)
        if cs is None:
            return 1.0
        s = cache.scores('g4', scorer, *cs)
        return float(pl.GRID[np.argmax(np.append(s <= thr, True))])
    return size


def run(task, out, opt, workers, limit=None):
    paths = sorted(glob.glob(f'{se.rc.EPISODES}/episodes-*.pkl'))[:limit]
    assert paths, f'no episode shards in {se.rc.EPISODES}'
    t0, n = time.time(), 0
    print(f'{task}: {len(paths)} shards, {workers} workers -> {out}', flush=True)
    with ProcessPoolExecutor(workers) as pool:
        for i, (name, k, nr, sec) in enumerate(pool.map(shard, [(task, p, out, opt) for p in paths])):
            n += max(k, 0)
            if k >= 0:
                print(f'{name} episodes {k} rows {nr} {sec}s | {i + 1}/{len(paths)} elapsed {time.time() - t0:.0f}s', flush=True)
    print(f'{task} finished: {n} episodes replayed in {time.time() - t0:.0f}s', flush=True)


# ---------------------------------------------------------------- set-up steps
def wquantile(x, w, q):
    o = np.argsort(x, kind='stable')
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])


def thresholds(out):
    """liquidation_policy/thresholds.py and g4_gate/thresholds_g4.py on the scale's own training rows."""
    from hazard_model import ARITH_RAW, STATE_RAW, TRAIT_RAW, HazardModel, MODELS
    hm = HazardModel()
    sc, g4 = pl.Scorers(hm), G4Scorer(hm)
    raw_cols = ARITH_RAW + STATE_RAW + TRAIT_RAW
    rows = pd.read_parquet(f'{pl.HAZ_WORK}/rows.parquet')
    start = hm.bundle['train_start_ms']
    tr = rows[(rows.period == 'train') & (rows.start_ms >= start)]
    assert len(tr) == hm.bundle['train_rows'], (len(tr), hm.bundle['train_rows'])
    d = {c: tr[c].to_numpy(float) for c in raw_cols}
    X = pl.fast_transform(d)
    w = tr.w.to_numpy()
    scores = dict(g1=sc.g1(X, d), g2=sc.g2(X, d), g3=sc.g3(X, d), g4=g4(X, d))
    th = {n: {q: wquantile(s, w, 1 - float(q)) for q in LEVELS} for n, s in scores.items()}
    te = rows[rows.period == 'test']
    d = {c: te[c].to_numpy(float) for c in raw_cols}
    X = pl.fast_transform(d)
    tag = os.path.basename(MODELS)[len('models'):-len('.pkl')]
    pt = pd.read_parquet(f'{pl.HAZ_WORK}/preds_test{tag}.parquet')
    checks = {f'{n}_vs_preds_test_maxabs': float(np.abs(np.sort(f(X, d)) - np.sort(pt[col].to_numpy())).max())
              for n, f, col in (('g1', sc.g1, 'p_y24_A+S+T_hgb'), ('g2', sc.g2, 'p_y24_A_logistic'), ('g4', g4, 'p_y24_A+S+T_logistic'))}
    print(checks, flush=True)
    assert max(checks.values()) < 1e-6, checks
    res = dict(cut_levels=CUT_LEVELS, thresholds=th, models=MODELS, train_start=str(pd.Timestamp(start, unit='ms', tz='UTC').date()),
               train_rows=int(len(tr)), train_weight=float(w.sum()), checks=checks)
    json.dump(res, open(f'{out}/thresholds.json', 'w'), indent=1)
    print(json.dumps(res['thresholds'], indent=1))


def chance_match(rules_dir, from_ms, out):
    kept = []
    for p in sorted(glob.glob(f'{rules_dir}/kept_rules-*.pkl')):
        for (_, _), (start, ks) in pickle.load(open(p, 'rb')).items():
            if start >= from_ms:
                kept.extend(ks)
    rate, values, probs = se.match_chance(kept)
    json.dump(dict(rate=rate, values=[float(v) for v in values], probabilities=[float(x) for x in probs], n=len(kept),
                   from_ms=from_ms, seeds=CHANCE_SEEDS), open(f'{out}/chance_match.json', 'w'), indent=1)
    print(f'chance matched to the 10x cap over {len(kept)} sized orders: rate {rate:.4f}', flush=True)
    return rate, np.asarray(values), np.asarray(probs)


def read_shards(paths, cols):
    """Concatenate shard outputs; a shard with no episodes in the window is written with no columns and is skipped."""
    frames = [pd.read_parquet(p, columns=cols) for p in paths if pq.read_metadata(p).num_rows]
    assert frames, paths
    return pd.concat(frames, ignore_index=True)


def match_setup(base, out):
    """liquidation_policy/match_setup.py for G1's three paper thresholds, on this scale's gate arms."""
    arms = read_shards(sorted(glob.glob(f'{base}/arms_base-*.parquet')) + sorted(glob.glob(f'{out}/arms_gates-*.parquet')),
                       ['account', 'episode', 'arm', 'cut_orders', 'increase_orders'])
    r0 = arms[arms.arm == 'R0'].set_index(['account', 'episode'])
    n = r0.reset_index().groupby('account').episode.transform('size').to_numpy()
    w = pd.Series(np.minimum(1.0, 10.0 / n), index=r0.index)
    inc = float((w * r0.increase_orders).sum())
    kept = {}
    for p in sorted(glob.glob(f'{out}/kept_gates-*.pkl')):
        for arm, lst in pickle.load(open(p, 'rb')).items():
            kept.setdefault(arm, []).extend(lst)
    probe = read_shards(sorted(glob.glob(f'{base}/probe-*.parquet')),
                        ['account', 'episode', 'item', 't', 't_liq_sim', 'liq24_sim'])
    pw = w.reindex(pd.MultiIndex.from_frame(probe[['account', 'episode']])).to_numpy()
    pi = float((pw * probe.liq24_sim.to_numpy()).sum() / inc)
    pos = probe[probe.liq24_sim]
    positives = {f'{a}|{e}': [int(i) for i in g.item] for (a, e), g in pos.groupby(['account', 'episode'])}
    levels = []
    for arm in PAPER_LEVELS:
        g = arms[arms.arm == arm].set_index(['account', 'episode']).reindex(r0.index)
        rate = float((w * g.cut_orders).sum() / inc)
        vals, wts = [], []
        for a, e, ks in kept[arm]:
            ww = float(w.loc[(a, e)])
            for k in ks:
                if k < 1:
                    vals.append(k)
                    wts.append(ww)
        vals, wts = np.array(vals), np.array(wts)
        values = pl.GRID[1:]
        probs = np.array([wts[np.isclose(vals, v)].sum() for v in values])
        q = min(1.0, rate / pi)
        levels.append(dict(arm=arm, rate=rate, values=[float(v) for v in values], probabilities=[float(x) for x in probs / probs.sum()],
                           oracle_q=q, oracle_seeds=MATCH_SEEDS if q < 1 else 1))
        print(arm, 'orders cut', round(rate, 4), 'oracle q', round(q, 3), flush=True)
    m = dict(levels=levels, seeds=MATCH_SEEDS, pi=pi, positives=positives)
    json.dump(m, open(f'{out}/match.json', 'w'))
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('task', choices=['rules', 'chance', 'base', 'thresholds', 'gates', 'match'])
    ap.add_argument('--out', required=True)
    ap.add_argument('--from', dest='from_day')
    ap.add_argument('--rules', help='folder of the rules task (for chance)')
    ap.add_argument('--base', help='folder of the base task (for gates and match)')
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--limit', type=int, help='first N shards only (a test)')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    opt = {}
    if a.task == 'thresholds':
        return thresholds(a.out)
    if a.task in ('rules', 'chance'):
        opt['from_ms'] = ms(a.from_day)
    if a.task == 'chance':
        opt['match'] = chance_match(a.rules, opt['from_ms'], a.out)
    if a.task == 'gates':
        opt['th'] = json.load(open(f'{a.out}/thresholds.json'))['thresholds']
    if a.task == 'match':
        opt['match'] = match_setup(a.base, a.out)
    run(a.task, a.out, opt, a.workers, a.limit)


if __name__ == '__main__':
    main()
