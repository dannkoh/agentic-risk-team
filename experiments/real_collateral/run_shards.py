"""Per-shard pass: collateral ledger, liquidation re-simulation and engine replays (arms).

python -B run_shards.py STAGE [n_shards]
  STAGE a: ledger + simulation + arms as_traded and stop (the current declared-capital stop with lock)
  STAGE b: frictionless arms as_traded_nf, stop_nf and coll_25, coll_50, coll_75 (stop with lock when the episode
           has lost phi of its committed collateral)
  STAGE c: frictionless arms both_25, both_50, both_75 (an addition: stop at whichever line comes first, the declared
           10% running-peak line or the collateral line)
Outputs in work/: legs-XXXXX.parquet and static-XXXXX.parquet (stage a), arms_{stage}-XXXXX.parquet.
Two worker processes; prices and calibration are loaded once per worker.
"""
import glob
import os
import pickle
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from common import EPISODES, EXCHANGE, MINUTE, WORK, DevPrices, Policy
from legs import CollReplay, Calibration, leg_states, simulate, value

# (name, policy, phi, frictionless). Frictionless arms run the same engine with no account-level maintenance
# close-out and no initial-margin rejection: on GMX every leg is isolated, so only the recorded liquidations close
# legs; the declared-capital account's own close-out is an artifact of the declared-capital convention.
NO_FRICTION = dict(initial=-np.inf, maintenance=-np.inf)
ARMS = {'a': [('as_traded', None, None, False), ('stop', 'declared', None, False)],
        'b': [('as_traded_nf', None, None, True), ('stop_nf', 'declared', None, True)]
             + [(f'coll_{int(p * 100)}', 'collateral', p, True) for p in (0.25, 0.50, 0.75)],
        'c': [(f'both_{int(p * 100)}', 'both', p, True) for p in (0.25, 0.50, 0.75)]}
_P = _CAL = None
LEDGER_ONLY = os.environ.get('RC_LEDGER_ONLY') == '1'   # stage a writes legs and statics but replays no arms


def _load():
    global _P, _CAL
    _P = DevPrices()
    _CAL = Calibration(f'{WORK}/calibration.npz')


def ledger_of(rows):
    """Legs of one episode in first-appearance order: {leg_id: (leg, flows, states, rows)}."""
    by_leg = defaultdict(list)
    for r in rows:
        by_leg[r['leg_id']].append(r)
    return {lid: (*leg_states(rs, _P, _CAL), rs) for lid, rs in by_leg.items()}


def hybrid(legs, applied, closed, still_held, end_k):
    """Collateral destroyed over the records an arm applied, with legs closed by the arm valued at their close."""
    out = dict(in_usd=0.0, out_main=0.0, out_ub=0.0, destroyed=0.0, destroyed_ub=0.0, liq_applied=0,
               liq_coll_applied=0.0, legs_closed_by_arm=0)
    closing = {c[0]: c for c in closed}
    for lid, (leg, flows, states, rows) in legs.items():
        if leg['carry_in']:
            continue
        win = wmain = wub = 0.0
        last = None
        for f, st, r in zip(flows, states, rows):
            if r['item'] in applied:
                win += f[0]; wmain += f[1]; wub += f[2]
                last = st
                if r['kind'] == 'source_liquidation':
                    out['liq_applied'] += 1
                    out['liq_coll_applied'] += r['pre_coll'] if np.isfinite(r['pre_coll']) else 0.0
        if last is None:
            continue
        extra = 0.0
        if lid in closing:
            _, t, pb, pe, _ = closing[lid]
            extra = value(last, (t - _P.first_ms) // MINUTE, np.array([pb, pe]), _P, _CAL)
            out['legs_closed_by_arm'] += 1
        elif lid in still_held:
            extra = value(last, end_k, _P.opens[end_k], _P, _CAL)
        wmain += extra; wub += extra
        out['in_usd'] += win; out['out_main'] += wmain; out['out_ub'] += wub
        out['destroyed'] += max(win - wmain, 0.0)
        out['destroyed_ub'] += max(win - wub, 0.0)
    return out


def shard(args):
    path, stage = args
    started = time.time()
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    episodes = pickle.load(open(path, 'rb'))
    rec = pd.read_parquet(f'{WORK}/records-{name}.parquet').sort_values(['account', 'episode', 'item'])
    grouped = {key: g.to_dict('records') for key, g in rec.groupby(['account', 'episode'], sort=False)}
    leg_rows, static_rows, arm_rows = [], [], []
    for e in episodes:
        rows = grouped.get((e['account'], e['episode']), [])
        legs = ledger_of(rows)
        end_k = _P.index(e['end_ms']) - 1
        ledger_map = {}
        for lid, (leg, flows, states, rs) in legs.items():
            for f, r in zip(flows, rs):
                ledger_map[r['item']] = (f[0], f[1])
        key = dict(account=e['account'], episode=e['episode'])
        if stage == 'a':
            # as traded, from the records alone (legs still open at the end are valued at the last minute)
            tot = defaultdict(float)
            nc = K = 0.0
            for r in rows:
                if r['leg_id'] in legs and not legs[r['leg_id']][0]['carry_in']:
                    win, wout = ledger_map[r['item']]
                    nc += win - wout
                    K = max(K, nc)
            for lid, (leg, flows, states, rs) in legs.items():
                win = sum(f[0] for f in flows); wmain = sum(f[1] for f in flows); wub = sum(f[2] for f in flows)
                open_end = 0.0
                if not leg['closed'] and not leg['carry_in']:
                    open_end = value(states[-1], end_k, _P.opens[end_k], _P, _CAL)
                wmain += open_end; wub += open_end
                sim = simulate(leg, states, _P, _CAL, e['end_ms'])
                oracle = {}
                if leg['liquidated'] and len(states) >= 2 and leg['simulable'] and not leg['carry_in']:
                    before, liq = states[-2], rs[-1]
                    if leg['protocol'] == 'v2':
                        oc = liq['pre_tok'] * (before['coll'] / before['tok']) if before['tok'] > 0 else np.nan
                    else:
                        oc = liq['pre_coll']
                    if np.isfinite(oc):
                        oracle = simulate(leg, states, _P, _CAL, e['end_ms'], oracle_coll=oc)
                row = dict(key, **{k: v for k, v in leg.items()}, in_usd=win, out_main=wmain, out_ub=wub,
                           destroyed=max(win - wmain, 0.0) if not leg['carry_in'] else 0.0,
                           destroyed_ub=max(win - wub, 0.0) if not leg['carry_in'] else 0.0, open_end_value=open_end,
                           t_final=rs[-1]['t_src'], final_kind=rs[-1]['kind'], final_order=rs[-1]['order_type'])
                for v, (t, last) in sim.items():
                    row[f'sim_{v}'] = t
                    row[f'simlast_{v}'] = last
                for v, (t, last) in oracle.items():
                    row[f'oracle_{v}'] = t
                leg_rows.append(row)
                for name_, val in (('in_usd', win), ('out_main', wmain), ('out_ub', wub)):
                    tot[name_] += val if not leg['carry_in'] else 0.0
                if not leg['carry_in']:
                    tot['destroyed'] += max(win - wmain, 0.0)
                    tot['destroyed_ub'] += max(win - wub, 0.0)
                    tot['topup_usd'] += leg['topup_usd']
                    tot['withdraw_usd'] += leg['withdraw_usd']
                    tot['liq_coll'] += leg['liq_pre_coll'] if leg['liquidated'] and np.isfinite(leg['liq_pre_coll']) else 0.0
            first_inc = next((r for r in rows if r['kind'] == 'increase'), None)
            static_rows.append(dict(key, start_ms=e['start_ms'], end_ms=e['end_ms'], capital=e['capital'],
                                    protocol=rows[0]['protocol'] if rows else None, legs=len(legs),
                                    carry_in_legs=sum(l[0]['carry_in'] for l in legs.values()),
                                    liquidations=sum(r['kind'] == 'source_liquidation' for r in rows),
                                    increases=sum(r['kind'] == 'increase' for r in rows),
                                    first_coll=first_inc['post_coll'] if first_inc else np.nan,
                                    first_order=first_inc['notional'] if first_inc else np.nan,
                                    K_records=K, **{f'rec_{k}': v for k, v in tot.items()}))
        items = [dict(r, _item=i) for i, r in enumerate(e['items'])]
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        for arm, mode, phi, frictionless in ([] if LEDGER_ONLY else ARMS[stage]):
            policy = None if mode is None else Policy()
            rp = CollReplay(opens, closes, prior, e['start_ms'], e['capital'], phi=phi, ledger=ledger_map,
                            both=mode == 'both', **(NO_FRICTION if frictionless else EXCHANGE)).run(items, funding, policy=policy)
            s = rp.summary()
            held = {lid for lid, leg in rp.legs.items() if leg[2]}
            h = hybrid(legs, set(rp.applied), rp.closed, held, end_k)
            arm_rows.append(dict(key, arm=arm, capital=e['capital'], reached=s['first_breach_ms'] is not None,
                                 max_drawdown=s['max_drawdown'], final_equity=s['final_equity'],
                                 forced=s['forced_exit_ms'] is not None, stopped_ms=s['stopped_ms'],
                                 first_breach_ms=s['first_breach_ms'], increase_orders=s['increase_orders'],
                                 cut_orders=s['cut_orders'], exposure=s['exposure'], engine_liquidations=s['liquidations'],
                                 rejections=s['rejections'], K_engine=rp.K, **h))
    if stage == 'a':
        pd.DataFrame(leg_rows).to_parquet(f'{WORK}/legs-{name}.parquet')
        pd.DataFrame(static_rows).to_parquet(f'{WORK}/static-{name}.parquet')
    pd.DataFrame(arm_rows).to_parquet(f'{WORK}/arms_{stage}-{name}.parquet')
    return name, len(episodes), round(time.time() - started, 1)


if __name__ == '__main__':
    stage = sys.argv[1]
    paths = sorted(glob.glob(f'{EPISODES}/episodes-*.pkl'))
    if len(sys.argv) > 2:
        paths = paths[:int(sys.argv[2])]
    with ProcessPoolExecutor(int(os.environ.get('RC_WORKERS', 2)), initializer=_load) as pool:
        for name, n, sec in pool.map(shard, [(p, stage) for p in paths]):
            print(name, n, sec, flush=True)
