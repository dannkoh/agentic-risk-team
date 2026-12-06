"""Driver: build the episodic memory, write the reflections, and replay the monitors.

Engine and data paths are the midterm's (sim_engine_fixed.py with LIQ_FIXES=AB through data_scale/replay.py; set
RC_WORK / RC_EPISODES / RC_START / RC_END / POL_SPLIT as in job_monitor.sbatch). Nothing from 2025 is read.

Tasks
  build    replay every episode starting on or after --mem-from with nothing cut, and write its facts, what the rule
           would have done and what happened when left alone to the SQLite memory --db. No LLM.
  reflect  run the reflection agent on episodes in the memory (--sample share, by hash) and store its tag and note.
  smoke    replay a few episodes with the agent monitor offline (always falls back) and assert it equals the
           deterministic monitor to the dollar. No LLM.
  run      replay episodes starting on or after POL_SPLIT: R0, the deterministic monitor and the agent monitor with
           --memory none | raw | reflected.
Each shard writes once; a rerun skips shards whose output exists.
"""
import argparse
import glob
import hashlib
import json
import os
import pickle
import sqlite3
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ.setdefault('OMP_NUM_THREADS', '1')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'midterm_followups', 'data_scale'))
sys.path.insert(0, HERE)
import pandas as pd                # noqa: E402

import memory as MEM               # noqa: E402
import monitor as MON              # noqa: E402
import replay as R                 # noqa: E402  (data_scale/replay.py)
import state as ST                 # noqa: E402

pl, se = R.pl, R.se
DAY, HOUR = 86_400_000, 3_600_000
PROMPT = 'Review the positions now and decide.'


def pid(*parts):
    """Pseudonymous id: the model never sees a wallet address."""
    return '%08x' % zlib.crc32('|'.join(map(str, parts)).encode())


def episodes_in(path, start_ms, opt):
    eps = [e for e in pickle.load(open(path, 'rb')) if start_ms <= e['start_ms'] < opt.get('end_ms', float('inf'))]
    if opt.get('traders'):
        eps = [e for e in eps if pid(e['account']) in opt['traders']]
    assert all(e['end_ms'] <= se.rc.END_MS for e in eps), 'an episode ends past the development data'
    if opt.get('sample', 1) < 1:
        eps = [e for e in eps if zlib.crc32(pid(e['account'], e['episode']).encode()) / 2 ** 32 < opt['sample']]
    return eps[:opt['first']] if opt.get('first') else eps


def ms(day):
    return int(pd.Timestamp(day, tz='UTC').timestamp() * 1000)


# ---------- build: the memory, with every position left alone ----------

def build_shard(args):
    path, opt = args
    c = se.ctx()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    out, diag = [], dict(liquidated=0, liquidated_after_a_review=0)
    for e in episodes_in(path, ms(opt['mem_from']), dict(opt, traders=None, end_ms=ms(opt['mem_to']) if opt['mem_to'] else float('inf'))):
        reviews = []
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        hook = MON.recording_monitor(opt['gamma'], opt['exit'], lambda rp, k, t, st: reviews.append((t, st)))
        s, rp = se.replay_episode(e, MON.policy(se, hook, MON.TradeRecorder(), opt['cadence'], None),
                                  recs=recs, c=c, return_replay=True)
        liq = {(L['leg_id'], L['life']): L['t_liq'] for L in rp.done if L['closed_by'] == 'venue'}
        seen = {lg['key']: t for t, st in reversed(reviews) for lg in st['legs']}          # first review of each position
        diag['liquidated'] += len(liq)
        diag['liquidated_after_a_review'] += sum(1 for k, tl in liq.items() if k in seen and seen[k] < tl)
        decisions, last, flags = [], {}, 0
        for t, st in reviews:
            for lg in st['legs']:
                v = lg['values']
                keep = 0.0 if lg['forced'] else lg['keep']
                action = 'close' if keep == 0 else ('reduce' if keep < 1 else 'continue')
                if last.get(lg['key']) == action:           # the same answer again teaches nothing new
                    continue
                last[lg['key']] = action
                flags += action != 'continue'
                decisions.append(dict(hours_into_episode=round((t - e['start_ms']) / HOUR, 2), leg=lg['tag'],
                                      asset=v['asset'], side=v['side'], leverage=v['leverage'],
                                      collateral_left_share=v['collateral_left_share'], dist_sigma=v['dist_sigma'],
                                      p_liq_24h=v['p_liq_24h'], unrealised_return=v['unrealised_return'],
                                      action=action, keep=keep, liquidated_after=int(liq.get(lg['key'], -1) > t)))
        max_lev = max((lg['values']['leverage'] or 0 for _, st in reviews for lg in st['legs']), default=None)
        posted = s['posted'] or float('nan')
        facts = dict(episode_id=pid(e['account'], e['episode']), trader_id=pid(e['account']), start_ms=e['start_ms'],
                     avail_ms=e['end_ms'] + DAY, hours=round((e['end_ms'] - e['start_ms']) / HOUR, 2),
                     legs=len(rp.done) + len(rp.book), posted_usd=round(s['posted'], 2),
                     lost_share=round(s['destroyed'] / posted, 4), net_pnl_share=round(s['ledger_net'] / posted, 4),
                     liquidations=int(s['liq_events']), rule_flags=flags,
                     max_leverage=max_lev)
        out.append((facts, decisions))
    return name, out, diag


# ---------- reflect: the reflection agent on matured episodes ----------

def reflect_hash(eid):
    """Uniform in [0, 1) and unrelated to build's --sample. (crc32 with a prefix is not: it only flips the same bits.)"""
    return int.from_bytes(hashlib.blake2b(f'reflect|{eid}'.encode(), digest_size=4).digest(), 'big') / 2 ** 32


_REFLECT = {}


def reflect_one(args):
    """Reflect on one episode in a worker; the main process writes the note (one writer only)."""
    eid, opt = args
    import agents as AG
    if not _REFLECT:
        _REFLECT.update(c=se.ctx(), agent=AG.reflection_agent(), reader=MEM.MemoryReader(opt['db'], 'reflected'),
                        con=sqlite3.connect(opt['db'], timeout=60, isolation_level=None))
    c, con, reader = _REFLECT['c'], _REFLECT['con'], _REFLECT['reader']
    cur = con.execute('SELECT * FROM episodes WHERE episode_id = ?', (eid,))
    facts = dict(zip([d[0] for d in cur.description], cur.fetchall()[0]))
    cur = con.execute('SELECT * FROM decisions WHERE episode_id = ?', (eid,))
    cols = [d[0] for d in cur.description]
    decisions = [{k: v for k, v in zip(cols, r) if k not in ('episode_id', 'avail_ms')} for r in cur.fetchall()]
    reader.set_clock(facts['avail_ms'])
    g = c.P.index(min(facts['avail_ms'] - DAY, se.rc.END_MS - 60_000))       # market as at the episode's end
    deps = AG.ReflectDeps(episode=facts, decisions=decisions, market=ST.MarketView(c.P, g, se.ASSETS), memory=reader)
    out, info = AG.run(_REFLECT['agent'], 'Review this finished episode.', deps, opt['request_limit'])
    return eid, facts['avail_ms'], (out.tag, out.note) if out is not None else None, info, AG.model_name()


# ---------- count: how many agent calls a full run would make (no LLM) ----------

def count_shard(args):
    path, opt = args
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    eps = episodes_in(path, pl.SPLIT, dict(opt, first=None, sample=1))
    out = dict(shard=name, episodes=len(eps), replayed=0)
    if not opt['replay']:
        return out
    c = se.ctx()
    screens = [None, 0.01, 0.05]
    for cad in (15, 120):
        for sc in screens:
            out[f'calls_c{cad}_s{sc}'] = 0
        for e in eps:
            recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)

            def seen(rp, k, t, st, cad=cad):
                ps = [lg['p'] for lg in st['legs'] if not lg['forced']]
                for sc in screens:
                    if ps and (sc is None or max(ps) >= sc):
                        out[f'calls_c{cad}_s{sc}'] += 1
            hook = MON.deterministic_monitor(opt['gamma'], opt['exit'], on_review=seen)
            se.replay_episode(e, MON.policy(se, hook, MON.TradeRecorder(), cad, opt['exit']), recs=recs, c=c)
    out['replayed'] = len(eps)
    return out


# ---------- smoke / run: the monitors ----------

def run_shard(args):
    path, opt = args
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    target = f"{opt['out']}/arms_{opt['task']}-{name}.parquet"
    if os.path.exists(target):
        return name, -1
    c = se.ctx()
    ask = None
    if opt['task'] == 'run':
        import agents as AG
        agent = AG.monitor_agent(with_memory=opt['memory'] != 'none')
        reader = MEM.MemoryReader(opt['db'], opt['memory']) if opt['memory'] != 'none' else None

        budget = dict(left=opt['max_asks'] if opt['max_asks'] is not None else float('inf'))

        def ask(replay, k, t, st, trade):
            if budget['left'] <= 0:
                return None, dict(status='cap')
            budget['left'] -= 1
            if reader is not None:
                reader.set_clock(t)
            deps = AG.MonitorDeps(state=st, trade=trade, market=ST.MarketView(replay.P, replay.k0 + k, se.ASSETS), memory=reader)
            return AG.run(agent, PROMPT, deps, opt['request_limit'])
    g, cad, ex = opt['gamma'], opt['cadence'], opt['exit']
    arm = f"agent_{opt['memory']}_g{g:g}_{cad}"
    rows, totals = [], MON.Stats()
    for e in episodes_in(path, pl.SPLIT, opt):
        eid = pid(e['account'], e['episode'])
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        dm = se.replay_episode(e, MON.policy(se, MON.deterministic_monitor(g, ex), MON.TradeRecorder(), cad, ex), recs=recs, c=c)
        st, trades = MON.Stats(), MON.TradeRecorder()
        hook = MON.agent_monitor(g, ask, trades, ex, opt['screen'], st, f"{opt['out']}/decisions-{name}.jsonl", eid, pid(e['account']))
        ag = se.replay_episode(e, MON.policy(se, hook, trades, cad, ex), recs=recs, c=c)
        if opt['task'] == 'smoke':
            for key in ('destroyed', 'posted', 'liq_events', 'exposure', 'ledger_net', 'policy_trims', 'policy_closes'):
                assert abs(dm[key] - ag[key]) <= 1e-9 * max(1.0, abs(dm[key])), (eid, key, dm[key], ag[key])
        else:
            rows.append(R.row(e, 'R0', se.replay_episode(e, None, recs=recs, c=c)))
        rows.append(R.row(e, f'dm_g{g:g}_{cad}', dm))
        rows.append(dict(R.row(e, arm, ag), **{f'mon_{k}': v for k, v in st.as_dict().items()}))
        totals.add(st)
    pd.DataFrame(rows).to_parquet(target)
    with open(f"{opt['out']}/stats_{opt['task']}-{name}.json", 'w') as f:
        json.dump(totals.as_dict(), f, indent=1)
    return name, len(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('task', choices=['build', 'reflect', 'smoke', 'run', 'count'])
    ap.add_argument('--out', required=True)
    ap.add_argument('--db', default=None, help='SQLite memory (default <out>/memory.sqlite)')
    ap.add_argument('--memory', choices=['none', 'raw', 'reflected'], default='none')
    ap.add_argument('--mem-from', default='2022-01-01', help='build: first episode start in the memory')
    ap.add_argument('--mem-to', default=None, help='build: episodes starting before this day only')
    ap.add_argument('--traders', default=None, help='smoke/run: JSON file with a "traders" list of trader ids (pick_traders.py)')
    ap.add_argument('--flagged-share', type=float, default=None, help='reflect: share of --first taken from episodes with a liquidation or rule flag')
    ap.add_argument('--gamma', type=float, default=0.05)
    ap.add_argument('--cadence', type=int, default=15, help='review every N minutes')
    ap.add_argument('--exit', default='0.5', help="exit threshold, or 'none'")
    ap.add_argument('--screen', type=float, default=None, help='ask the agent only when some p_liq_24h >= this')
    ap.add_argument('--max-asks', type=int, default=None, help='run: agent calls per worker; past it, fall back')
    ap.add_argument('--request-limit', type=int, default=10, help='model requests per agent run')
    ap.add_argument('--first', type=int, default=None, help='episodes per shard')
    ap.add_argument('--sample', type=float, default=1.0, help='share of episodes, by hash')
    ap.add_argument('--shards', type=int, default=None)
    ap.add_argument('--workers', type=int, default=1)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    opt = dict(task=a.task, out=a.out, db=a.db or f'{a.out}/memory.sqlite', memory=a.memory, mem_from=a.mem_from, mem_to=a.mem_to,
               gamma=a.gamma, cadence=a.cadence, exit=None if a.exit == 'none' else float(a.exit), screen=a.screen,
               request_limit=a.request_limit, max_asks=a.max_asks, first=a.first or (5 if a.task == 'smoke' else None), sample=a.sample)
    if a.traders:
        opt['traders'] = set(json.load(open(a.traders))['traders'])
    if a.task in ('run', 'reflect'):
        import agents as AG
        opt['model'] = AG.model_name()
    with open(f'{a.out}/config_{a.task}.json', 'w') as f:
        json.dump(dict(opt, traders=a.traders), f, indent=1)
    paths = sorted(glob.glob(f'{se.rc.EPISODES}/episodes-*.pkl'))
    if a.task == 'count':          # episodes in every shard; replays (no LLM) only in the first --shards
        n = a.shards or len(paths)
        with ProcessPoolExecutor(a.workers) as pool:
            res = list(pool.map(count_shard, [(p, dict(opt, replay=i < n)) for i, p in enumerate(paths)]))
        with open(f'{a.out}/counts.json', 'w') as f:
            json.dump(res, f, indent=1)
        print(f'count: {sum(r["episodes"] for r in res)} episodes in {len(res)} shards, replayed {sum(r["replayed"] for r in res)}')
        return
    paths = paths[:a.shards]
    assert paths, f'no episode shards in {se.rc.EPISODES}'
    t0 = time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        if a.task == 'build':
            con = MEM.connect(opt['db'])
            for name, out, diag in pool.map(build_shard, [(p, opt) for p in paths]):
                for facts, decisions in out:
                    MEM.write_episode(con, facts, decisions)
                con.commit()
                print(f'  {name}: {len(out)} episodes, {diag}', flush=True)
        elif a.task == 'reflect':
            con = MEM.connect(opt['db'])
            ids = [r[0] for r in con.execute('SELECT episode_id FROM episodes WHERE episode_id NOT IN (SELECT episode_id FROM notes)')]
            if a.flagged_share is None:
                ids = [i for i in ids if reflect_hash(i) < a.sample][:a.first or None]
            else:          # --first notes, this share of them from episodes with a liquidation or a rule flag
                flagged = {r[0] for r in con.execute('SELECT episode_id FROM episodes WHERE liquidations > 0 OR rule_flags > 0')}
                ids.sort(key=reflect_hash)
                nf = round(a.first * a.flagged_share)
                ids = [i for i in ids if i in flagged][:nf] + [i for i in ids if i not in flagged][:a.first - nf]
            done = 0
            with open(f"{a.out}/reflect.jsonl", 'a') as log:
                for eid, avail, note, info, model in pool.map(reflect_one, [(i, opt) for i in ids]):
                    log.write(json.dumps(dict(episode=eid, **info), default=str) + '\n')
                    log.flush()
                    if note is not None:
                        MEM.write_note(con, eid, avail, note[0], note[1], model)
                        con.commit()
                        done += 1
            print(f'  {done} of {len(ids)} episodes reflected', flush=True)
        else:
            for name, n in pool.map(run_shard, [(p, opt) for p in paths]):
                print(f'  {name}: {"skipped (exists)" if n < 0 else f"{n} rows"}', flush=True)
    print(f'{a.task} done in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()
