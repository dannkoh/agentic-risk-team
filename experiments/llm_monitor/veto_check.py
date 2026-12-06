"""Go/no-go check before any redesign of the agent's memory. No LLM.

Question: when the rule first wants to cut a position in an episode, does anything known at that moment say whether
its cuts will help or hurt? The final test found that the agent's vetoes were no better than chance, so a memory can
only help if such a signal exists. This replays every episode starting in the memory year four ways:
  R0     as traded, no monitor
  stop   the exit stop alone (what "veto every cut" gives)
  rule   the deterministic monitor with the exit stop (what "accept every cut" gives)
  close  close a position the first time the rule would cut it, with the exit stop (what "always escalate" gives)
and writes one row per episode with what was known at the first flagged review (position, account, market, the
trader's latest order) and each arm's outcome. score_veto.py turns the rows into the answer.
  python veto_check.py --out /nfs-stor/<you>/veto_check/out --workers 32          (env as job_final.sbatch)
--later asks the same at a later review: for each episode with two or more flagged reviews it takes one of the later
ones (by hash), follows the rule up to it, and from there either never cuts again or closes whatever the rule flags.
Writes later-<shard>.parquet. --check also replays the switch at the first flag, which must equal the stop and close arms.
Each shard is written once; a rerun skips shards whose output exists.
"""
import argparse
import glob
import os
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault('LIQ_FIXES', 'AB')
os.environ.setdefault('OMP_NUM_THREADS', '1')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pandas as pd                # noqa: E402

import monitor as MON              # noqa: E402
import run_monitor as RM           # noqa: E402
import state as ST                 # noqa: E402

se, pid, ms = RM.se, RM.pid, RM.ms
HOUR = 3_600_000
WINDOWS = (60, 1440, 10080)
OUTCOMES = ('ledger_net', 'destroyed', 'liq_events', 'exposure', 'posted', 'policy_trims', 'policy_closes', 'leg_stops')


def close_on_flag(gamma, exit_f):
    """Close a position at the first review where the rule would cut or close it."""
    snap = MON._Snapshot()

    def leg_review(replay, key, L, k, t):
        if snap.fresh(replay, t):
            st = ST.review_state(replay, k, t, gamma, exit_f)
            snap.keeps = {lg['key']: (0.0 if (lg['forced'] or lg['keep'] < 1) else 1.0) for lg in st['legs']}
        return snap.keeps.get(key, 1.0)
    return leg_review


def first_flag(replay, k, t, st, trade, e):
    """What an agent would know at this review: the riskiest flagged position, the account, the market, the last order."""
    cut = [lg for lg in st['legs'] if not lg['forced'] and lg['keep'] < 1]
    worst = max(cut, key=lambda lg: lg['p'])
    v = worst['values']
    f = dict(flag_ms=t, flag_hours=round((t - e['start_ms']) / HOUR, 2), flagged_legs=len(cut), open_legs=len(st['legs']),
             flagged_size_share=sum(lg['values']['size_usd'] or 0 for lg in cut) / max(st['account']['size_usd'] or 0, 1e-9),
             acct_collateral_usd=st['account']['collateral_usd'], acct_size_usd=st['account']['size_usd'],
             rule_keep=worst['keep'], **{k2: v[k2] for k2 in ('asset', 'side', 'size_usd', 'collateral_usd', 'collateral_left_share',
                                                               'leverage', 'unrealised_return', 'dist_to_liquidation', 'dist_sigma',
                                                               'p_liq_24h', 'hours_held', 'trims_so_far')})
    market = ST.MarketView(replay.P, replay.k0 + k, se.ASSETS)
    for w in WINDOWS:
        sig = market.signals(v['asset'], w)
        for name in ('return_', 'high_low_range', 'realised_vol_day', 'ewma_vol_day', 'vol_vs_7day_median'):
            f[f'mkt_{name}_{w}'] = sig.get(name)
    for name in ('notional_usd', 'collateral_usd', 'adds_to_held_position', 'minutes_ago'):
        f[f'order_{name}'] = (trade or {}).get(name)
    return f


def shard(args):
    path, opt = args
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    target = f"{opt['out']}/veto-{name}.parquet"
    if os.path.exists(target):
        return name, -1, 0
    c = se.ctx()
    g, cad, ex = opt['gamma'], opt['cadence'], opt['exit']
    rows = []
    for e in RM.episodes_in(path, ms(opt['start']), dict(end_ms=ms(opt['end']), first=opt['first'])):
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        first, count, trades = {}, dict(reviews=0, flagged_reviews=0), MON.TradeRecorder()

        def seen(replay, k, t, st):
            count['reviews'] += 1
            if any(not lg['forced'] and lg['keep'] < 1 for lg in st['legs']):
                count['flagged_reviews'] += 1
                if not first:
                    first.update(first_flag(replay, k, t, st, trades.view(t), e))
        arms = dict(rule=se.replay_episode(e, MON.policy(se, MON.deterministic_monitor(g, ex, on_review=seen), trades, cad, ex),
                                           recs=recs, c=c, price=opt['price']))
        row = dict(account=e['account'], episode=e['episode'], episode_id=pid(e['account'], e['episode']),
                   trader_id=pid(e['account']), start_ms=e['start_ms'], end_ms=e['end_ms'], **count, **first)
        if first:           # the arms only differ once the rule flags something
            arms['R0'] = se.replay_episode(e, None, recs=recs, c=c, price=opt['price'])
            arms['stop'] = se.replay_episode(e, MON.policy(se, MON.recording_monitor(g, ex, lambda *a: None),
                                                           MON.TradeRecorder(), cad, ex), recs=recs, c=c, price=opt['price'])
            arms['close'] = se.replay_episode(e, MON.policy(se, close_on_flag(g, ex), MON.TradeRecorder(), cad, ex), recs=recs, c=c, price=opt['price'])
        for arm, s in arms.items():
            row.update({f'{arm}_{k}': s[k] for k in OUTCOMES})
        rows.append(row)
    pd.DataFrame(rows).to_parquet(target)
    return name, len(rows), sum(1 for r in rows if 'flag_ms' in r)


def rule_until(gamma, exit_f, t_switch, then):
    """The rule before t_switch. From then on: never cut ('veto'), or close whatever the rule flags ('close')."""
    snap = MON._Snapshot()

    def leg_review(replay, key, L, k, t):
        if snap.fresh(replay, t):
            st = ST.review_state(replay, k, t, gamma, exit_f)
            if t < t_switch:
                snap.keeps = {lg['key']: (0.0 if lg['forced'] else lg['keep']) for lg in st['legs']}
            elif then == 'veto':
                snap.keeps = {}
            else:
                snap.keeps = {lg['key']: (0.0 if (lg['forced'] or lg['keep'] < 1) else 1.0) for lg in st['legs']}
        return snap.keeps.get(key, 1.0)
    return leg_review


def later_shard(args):
    path, opt = args
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    target = f"{opt['out']}/later-{name}.parquet"
    if os.path.exists(target):
        return name, -1, 0
    c = se.ctx()
    g, cad, ex = opt['gamma'], opt['cadence'], opt['exit']
    play = lambda e, recs, hook: se.replay_episode(e, MON.policy(se, hook, MON.TradeRecorder(), cad, ex), recs=recs, c=c, price=opt['price'])
    rows, checked = [], 0
    for e in RM.episodes_in(path, ms(opt['start']), dict(end_ms=ms(opt['end']), first=opt['first'])):
        recs = se.prepare_records(e, rows=c.rows_for(e, name), c=c)
        flags, trades = [], MON.TradeRecorder()

        def seen(replay, k, t, st):
            if any(not lg['forced'] and lg['keep'] < 1 for lg in st['legs']):
                flags.append(first_flag(replay, k, t, st, trades.view(t), e))
        rule = se.replay_episode(e, MON.policy(se, MON.deterministic_monitor(g, ex, on_review=seen), trades, cad, ex), recs=recs, c=c, price=opt['price'])
        if opt['check'] and flags:          # switching at the first flag is the stop arm and the close arm; never switching is the rule
            t0 = flags[0]['flag_ms']
            pairs = [(play(e, recs, rule_until(g, ex, t0, 'veto')), play(e, recs, MON.recording_monitor(g, ex, lambda *a: None))),
                     (play(e, recs, rule_until(g, ex, t0, 'close')), play(e, recs, close_on_flag(g, ex))),
                     (play(e, recs, rule_until(g, ex, float('inf'), 'veto')), rule)]
            for a, b in pairs:
                for key in OUTCOMES:
                    assert abs(a[key] - b[key]) <= 1e-9 * max(1.0, abs(b[key])), (e['account'], e['episode'], key, a[key], b[key])
            checked += 1
        if len(flags) < 2:
            continue
        eid = pid(e['account'], e['episode'])
        j = 1 + zlib.crc32(f'later|{eid}'.encode()) % (len(flags) - 1)
        f, f0 = flags[j], flags[0]
        row = dict(account=e['account'], episode=e['episode'], episode_id=eid, trader_id=pid(e['account']),
                   start_ms=e['start_ms'], end_ms=e['end_ms'], flagged_reviews=len(flags), flag_index=j, **f,
                   hours_since_first_flag=round((f['flag_ms'] - f0['flag_ms']) / HOUR, 2), p_first=f0['p_liq_24h'],
                   size_vs_first=(f['acct_size_usd'] or 0) / max(f0['acct_size_usd'] or 0, 1e-9),
                   coll_vs_first=(f['acct_collateral_usd'] or 0) / max(f0['acct_collateral_usd'] or 0, 1e-9))
        arms = dict(rule=rule, stop=play(e, recs, rule_until(g, ex, f['flag_ms'], 'veto')),
                    close=play(e, recs, rule_until(g, ex, f['flag_ms'], 'close')))
        for arm, s in arms.items():
            row.update({f'{arm}_{k}': s[k] for k in OUTCOMES})
        rows.append(row)
    pd.DataFrame(rows).to_parquet(target)
    if opt['check']:
        print(f'  {name}: switch identities hold on {checked} flagged episodes', flush=True)
    return name, len(rows), len(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--start', default='2025-01-01', help='first episode start')
    ap.add_argument('--end', default='2026-01-01', help='episodes starting before this day only (the scored year stays unread)')
    ap.add_argument('--gamma', type=float, default=0.05)
    ap.add_argument('--cadence', type=int, default=120)
    ap.add_argument('--exit', type=float, default=0.5)
    ap.add_argument('--first', type=int, default=None, help='episodes per shard (smoke)')
    ap.add_argument('--shards', type=int, default=None)
    ap.add_argument('--workers', type=int, default=1)
    ap.add_argument('--price', default='hl', choices=('hl', 'open'),
                    help="venue check at the minute's adverse extreme (primary) or at the minute open, where the exit stop is checked")
    ap.add_argument('--later', action='store_true', help='the same question at a later flagged review')
    ap.add_argument('--check', action='store_true', help='with --later: assert the switch at the first flag equals the stop and close arms')
    a = ap.parse_args()
    assert ms(a.end) <= ms('2026-01-01'), 'this check must not read the scored period'
    os.makedirs(a.out, exist_ok=True)
    opt = dict(out=a.out, start=a.start, end=a.end, gamma=a.gamma, cadence=a.cadence, exit=a.exit, first=a.first, check=a.check, price=a.price)
    paths = sorted(glob.glob(f'{se.rc.EPISODES}/episodes-*.pkl'))[:a.shards]
    assert paths, f'no episode shards in {se.rc.EPISODES}'
    t0, n, nf = time.time(), 0, 0
    with ProcessPoolExecutor(a.workers) as pool:
        for name, rows, flagged in pool.map(later_shard if a.later else shard, [(p, opt) for p in paths]):
            print(f'  {name}: {"skipped (exists)" if rows < 0 else f"{rows} episodes, {flagged} flagged"}', flush=True)
            n, nf = n + max(rows, 0), nf + flagged
    print(f'veto_check: {n} episodes, {nf} flagged, {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()
