"""Policy replays for Table 8: tasks 3 (development half-year scored by the retrained models) and 4 (every policy
bracketed between refused orders that vanish and refused orders that return).

The engine, gates and controls are the midterm's (liquidation_engine/sim_engine_fixed.py with LIQ_FIXES=AB,
liquidation_policy/policy_lib.py, g4_gate/g4lib.py, data_scale/replay.py's helpers); resubmit.py adds the return
scenarios. Which episodes are replayed and which models gate them come from the environment:
  POL_SPLIT   first day of the replayed period (episodes start on or after it and end by 2025-01-01):
              2024-07-01 for task 3 (the whole development half-year), 2024-10-01 for task 4 on the midterm quarter.
  HZ_MODELS   the model bundle (task 3: assemble8.py's models_final.pkl; task 4: the midterm-style 1x bundle).
  HZ_WORK     folder holding episode_traits.parquet (task 3: shrunk with the chosen m).
  RC_WORK / RC_EPISODES / RC_START / RC_END: ledger and episode shards, as in data_scale.

Arms (every policy of Tables 6 and 7, the half-loss gate and the account stop):
  base    R0 (no intervention, with the perfect-foresight probe), 14 leverage caps, the trim alone, the 14 caps with the
          trim, the account stop at 0.25K and 0.5K with and without the trim.
  gates   G1 tree gate, G2 position-only gate, G3 barrier gate, G4 logistic gate, G5 half-loss gate (trees on the
          half-loss label), each at the eight thresholds; G1, G3 and G5 with the trim.
  match   random refusal (5 seeds) and the perfect-foresight bound (5 seeds) matched to G1 at three thresholds.
Every arm that refuses orders at the gate (caps, gates, random refusal) is also replayed with refused orders returning
('<arm>@now': at once and admitted; '<arm>@emp': as GMX's refused traders did, re-gated). The trim, the account stop's
lock and the perfect-foresight bound are replayed with vanishing refusals only.

Tasks
  thresholds --rows R --sel-from D --sel-to D [--m M] [--check F]   thresholds from the bundle's scores on the training rows
             whose episodes start in [sel-from, sel-to) (task 3: the selection half-year 2024-01-01 .. 2024-07-01; task 4:
             the fitting quarter), weighted quantile at 1 - q. --check compares G1-G4 with an earlier thresholds.json.
  base | gates | match --base B [--ret RETURN_MODEL.json]
  smoke      --base B: replays two shards' first episodes under the plain engine and under resubmit.py's 'vanish'
             scenario and asserts they agree to the dollar.
Every shard is written once; a rerun skips shards whose output exists.
"""
import argparse
import glob
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'data_scale'))
sys.path.insert(0, HERE)
import numpy as np            # noqa: E402
import pandas as pd           # noqa: E402

import replay as R            # noqa: E402  (data_scale/replay.py: paths, engine, helpers)
import resubmit as RS         # noqa: E402
import shrink                 # noqa: E402

pl, se = R.pl, R.se
LEVELS, DENSE_CAPS, MON = R.LEVELS, R.DENSE_CAPS, R.MON
PHIS = (0.25, 0.5)
COMPARE = ['destroyed', 'posted', 'liq_events', 'increase_orders', 'cut_orders', 'cut_notional', 'exposure', 'ledger_net']


class HalfLossScorer:
    """G5: trees on the half-loss label (bundle model ('y_half', 'A+S+T', 'hgb')), as collateral_gate's GH."""

    def __init__(self, hm):
        self.m = hm.bundle['models'][('y_half', 'A+S+T', 'hgb')]

    def __call__(self, X, raw):
        return self.m.predict_proba(X)[:, 1]


def gate_fn(name, fn, ei, cache, thr):
    """policy_lib.gate with any scorer: keep the largest tenth whose score <= thr; refuse if none."""
    def size(replay, r, k, t, notional):
        cs = pl.candidate_state(replay, r, k, t, notional, ei)
        if cs is None:
            return 1.0
        s = cache.scores(name, fn, *cs)
        return float(pl.GRID[np.argmax(np.append(s <= thr, True))])
    return size


def scenarios(opt):
    return ('vanish', 'now', 'emp') if opt.get('ret') else ('vanish', 'now')


def run_arm(e, arm, policy_factory, recs, c, ei, opt, bracket, seed=-1):
    """Replay one arm under each scenario; policy_factory() builds a fresh policy (hooks hold no state across runs)."""
    out = []
    for sc in (scenarios(opt) if bracket else ('vanish',)):
        if sc == 'vanish':
            s = se.replay_episode(e, policy_factory(), recs=recs, c=c)
        else:
            s = RS.replay_episode(e, policy_factory(), scenario=sc, ret=opt.get('ret'), ei=ei, recs=recs, c=c)
        out.append(R.row(e, arm if sc == 'vanish' else f'{arm}@{sc}', s, seed))
    return out


def shard(args):
    task, path, out, opt = args
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    target = f'{out}/arms_{task}-{name}.parquet'
    if os.path.exists(target):
        return name, -1, 0, 0.0
    t0 = time.time()
    import pickle
    episodes = [e for e in pickle.load(open(path, 'rb')) if e['start_ms'] >= pl.SPLIT]
    if opt.get('first'):
        episodes = episodes[:opt['first']]
    assert all(e['end_ms'] <= se.rc.END_MS for e in episodes)
    pc = pl.pctx()
    c = pc.c
    th = opt.get('th')
    rows, extra, kept = [], [], {}
    if task == 'gates':
        fns = dict(g1=pc.scorers.g1, g2=pc.scorers.g2, g3=pc.scorers.g3, g4=R.G4Scorer(pc.hm), g5=HalfLossScorer(pc.hm))
    for e in episodes:
        recs_rows = c.rows_for(e, name)
        recs = se.prepare_records(e, rows=recs_rows, c=c)
        ei = pl.EpisodeInfo(e, recs_rows, pc)
        cache = pl.ScoreCache()
        if task == 'smoke':
            arms = [('cap_N10', lambda: se.LiqPolicy(size=se.leg_cap(10))),
                    ('g1_q0.15', lambda: se.LiqPolicy(size=pl.gate('g1', ei, cache, th['g1']['0.15'], pc))),
                    ('capmon_N20', lambda: R.monitor_policy(se.leg_cap(20)))]
            for arm, f in arms:
                a = se.replay_episode(e, f(), recs=recs, c=c)
                b = RS.replay_episode(e, f(), scenario='vanish', recs=recs, c=c)
                for k in COMPARE:
                    assert abs(a[k] - b[k]) <= 1e-6 * max(1.0, abs(a[k])), (arm, k, a[k], b[k])
                for sc in scenarios(opt)[1:]:
                    s = RS.replay_episode(e, f(), scenario=sc, ret=opt.get('ret'), ei=ei, recs=recs, c=c)
                    assert s['increase_orders'] == a['increase_orders'], (arm, sc, 'original orders must be counted once')
                    assert s['resub_scheduled'] >= s['resub_admitted'], (arm, sc)
                    rows.append(R.row(e, f'{arm}@{sc}', s))
                rows.append(R.row(e, arm, a))
            continue
        if task == 'base':
            probe = pl.Probe(ei, cache, pc)
            s, rp = se.replay_episode(e, se.LiqPolicy(size=probe), recs=recs, c=c, return_replay=True)
            rows.append(R.row(e, 'R0', s))
            t_liq = {(L['leg_id'], L['life']): (L['t_liq'] if L['closed_by'] == 'venue' else np.nan) for L in rp.done}
            for pr in probe.rows:
                tl = t_liq.get((pr['leg_id'], pr['life']), np.nan)
                extra.append(dict(account=e['account'], episode=e['episode'], item=pr['item'], t=pr['t'], gated=pr['gated'],
                                  t_liq_sim=tl, liq24_sim=bool(np.isfinite(tl) and pr['t'] <= tl <= pr['t'] + pl.DAY)))
            for N in DENSE_CAPS:
                rows += run_arm(e, f'cap_N{N}', lambda N=N: se.LiqPolicy(size=se.leg_cap(N)), recs, c, ei, opt, True)
                rows += run_arm(e, f'capmon_N{N}', lambda N=N: R.monitor_policy(se.leg_cap(N)), recs, c, ei, opt, True)
            rows += run_arm(e, 'mon_m5_15', lambda: R.monitor_policy(), recs, c, ei, opt, False)
            for phi in PHIS:
                rows += run_arm(e, f'acct_phi{int(phi * 100)}', lambda phi=phi: se.LiqPolicy(stop=True, phi=phi), recs, c, ei, opt, False)
                rows += run_arm(e, f'acctmon_phi{int(phi * 100)}',
                                lambda phi=phi: se.LiqPolicy(stop=True, phi=phi, leg_review=se.distance_monitor(MON['m']),
                                                             review_minutes=MON['cadence']), recs, c, ei, opt, False)
        elif task == 'gates':
            for g, fn in fns.items():
                for q in LEVELS:
                    mk = lambda g=g, fn=fn, q=q: se.LiqPolicy(size=gate_fn(g, fn, ei, cache, th[g][q]))
                    if g == 'g1':
                        s, rp = se.replay_episode(e, mk(), recs=recs, c=c, return_replay=True)
                        kept.setdefault(f'g1_q{q}', []).append((e['account'], e['episode'], list(rp.kept)))
                        rows.append(R.row(e, f'g1_q{q}', s))
                        for sc in scenarios(opt)[1:]:
                            s = RS.replay_episode(e, mk(), scenario=sc, ret=opt.get('ret'), ei=ei, recs=recs, c=c)
                            rows.append(R.row(e, f'g1_q{q}@{sc}', s))
                    else:
                        rows += run_arm(e, f'{g}_q{q}', mk, recs, c, ei, opt, True)
                    if g in ('g1', 'g3', 'g5'):
                        rows += run_arm(e, f'{g}mon_q{q}', lambda g=g, fn=fn, q=q: R.monitor_policy(gate_fn(g, fn, ei, cache, th[g][q])),
                                        recs, c, ei, opt, True)
        else:   # match
            key = f"{e['account']}|{e['episode']}"
            pos = set(opt['match']['positives'].get(key, []))
            for j, m in enumerate(opt['match']['levels']):
                for seed in range(R.MATCH_SEEDS):
                    mk = lambda m=m, seed=seed, j=j: se.LiqPolicy(size=se.chance(m['rate'], np.array(m['values']), np.array(m['probabilities']),
                                                                               pl.rng_for(seed, e, salt=100 + j)))
                    rows += run_arm(e, f"chance_{m['arm']}", mk, recs, c, ei, opt, True, seed)
                if j == 0:
                    for seed in range(m['oracle_seeds']):
                        rng = pl.rng_for(seed, e, salt=200 + j)
                        rows.append(R.row(e, f"oracle_{m['arm']}", se.replay_episode(e, se.LiqPolicy(size=pl.oracle(pos, m['oracle_q'], rng)),
                                                                                    recs=recs, c=c), seed))
    if task == 'base':
        pd.DataFrame(extra).to_parquet(f'{out}/probe-{name}.parquet')
    if task == 'gates':
        with open(f'{out}/kept_gates-{name}.pkl', 'wb') as f:
            pickle.dump(kept, f)
    pd.DataFrame(rows).to_parquet(target)
    return name, len(episodes), len(rows), round(time.time() - t0, 1)


def run(task, out, opt, workers, limit=None):
    paths = sorted(glob.glob(f'{se.rc.EPISODES}/episodes-*.pkl'))[:limit]
    assert paths, f'no episode shards in {se.rc.EPISODES}'
    t0, n = time.time(), 0
    print(f'{task}: {len(paths)} shards, {workers} workers, episodes from {pd.Timestamp(pl.SPLIT, unit="ms", tz="UTC").date()}, '
          f'scenarios {scenarios(opt)} -> {out}', flush=True)
    with ProcessPoolExecutor(workers) as pool:
        for i, (name, k, nr, sec) in enumerate(pool.map(shard, [(task, p, out, opt) for p in paths])):
            n += max(k, 0)
            if k >= 0:
                print(f'{name} episodes {k} rows {nr} {sec}s | {i + 1}/{len(paths)} elapsed {time.time() - t0:.0f}s', flush=True)
    print(f'{task} finished: {n} episodes replayed in {time.time() - t0:.0f}s', flush=True)


def thresholds(out, rows_path, sel_from, sel_to, m, check):
    from hazard_model import ARITH_RAW, STATE_RAW, TRAIT_RAW, HazardModel, MODELS
    hm = HazardModel()
    sc, g4, g5 = pl.Scorers(hm), R.G4Scorer(hm), HalfLossScorer(hm)
    rows = pd.read_parquet(rows_path, columns=sorted(set(ARITH_RAW + STATE_RAW + TRAIT_RAW + (shrink.NEEDED if m else []) +
                                                         ['period', 'start_ms', 'w'])))
    a, b = R.ms(sel_from), R.ms(sel_to)
    sel = rows[(rows.period == 'train') & (rows.start_ms >= a) & (rows.start_ms < b)]
    sel = shrink.apply(sel, m)
    d = {k: sel[k].to_numpy(float) for k in ARITH_RAW + STATE_RAW + TRAIT_RAW}
    X = pl.fast_transform(d)
    w = sel.w.to_numpy()
    scores = dict(g1=sc.g1(X, d), g2=sc.g2(X, d), g3=sc.g3(X, d), g4=g4(X, d), g5=g5(X, d))
    th = {n: {q: R.wquantile(s, w, 1 - float(q)) for q in LEVELS} for n, s in scores.items()}
    res = dict(cut_levels=R.CUT_LEVELS, thresholds=th, models=MODELS, selection_rows=int(len(sel)), selection_weight=float(w.sum()),
               sel_from=sel_from, sel_to=sel_to, shrink_m=m)
    if check:
        old = json.load(open(check))['thresholds']
        res['check_vs'] = check
        res['check_max_abs'] = {g: max(abs(th[g][q] - old[g][q]) for q in LEVELS) for g in ('g1', 'g2', 'g3', 'g4')}
        print('thresholds against', check, res['check_max_abs'], flush=True)
        assert max(res['check_max_abs'].values()) < 1e-9, 'thresholds do not reproduce'
    json.dump(res, open(f'{out}/thresholds.json', 'w'), indent=1)
    print(json.dumps(th, indent=1), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('task', choices=['thresholds', 'base', 'gates', 'match', 'smoke'])
    ap.add_argument('--out', required=True)
    ap.add_argument('--base', help='folder of the base task (gates, match)')
    ap.add_argument('--ret', help='return_model.json from refusal/estimate.py (adds the emp scenario)')
    ap.add_argument('--rows'), ap.add_argument('--sel-from'), ap.add_argument('--sel-to')
    ap.add_argument('--m', type=int, default=0), ap.add_argument('--check')
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--limit', type=int, help='first N shards only')
    ap.add_argument('--first', type=int, help='first N episodes of each shard only')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.task == 'thresholds':
        return thresholds(a.out, a.rows, a.sel_from, a.sel_to, a.m, a.check)
    opt = dict(first=a.first)
    if a.ret:
        opt['ret'] = json.load(open(a.ret))
        opt['ret']['delays_min'] = np.asarray(opt['ret']['delays_min'], int)
    if a.task in ('gates', 'smoke'):
        opt['th'] = json.load(open(f'{a.out}/thresholds.json'))['thresholds']
    if a.task == 'match':
        opt['match'] = R.match_setup(a.base, a.out)
    run(a.task, a.out, opt, a.workers, a.limit)


if __name__ == '__main__':
    main()
