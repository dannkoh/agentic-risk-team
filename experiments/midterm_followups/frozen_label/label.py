"""Frozen-position label for every decision row of liquidation_hazard/work/rows.parquet (train and test).

y_frozen24 = 1 when the leg, as it stands right after the decision (the post state of the row's last increase record
in the decision minute: size, average entry, collateral, collateral-token reference price, holding-cost reference),
held unchanged with no later order, top-up, withdrawal or close, is liquidated by the venue rule within 24 hours of
the decision's source time: some minute m with index(t_src) < m and open_time(m) - t_src <= 24 h where
  V2: collateral value + side * S * (adverse extreme / E - 1) - 7 bp closing fee - accrued holding cost <= max(0.5% S, $1)
  V1: collateral + min(PnL at the adverse extreme, 0) - 10 bp closing fee - accrued holding cost < $5
(adverse extreme = the minute's Binance low for a long, high for a short; non-stable V2 collateral moves with its
underlying). Nothing is re-derived: the post state is the engine's own (sim_engine_fixed.prepare_records ->
real_collateral.legs.leg_states), the label is real_collateral.legs.simulate (the 'venue' variant on 'hl' prices, the
rule that produced rows.y_sim24) run on that single state, and every label is cross-checked against the fixed engine's
own venue check LiqReplay._first_hit on the same leg (must agree minute for minute). The 'open' price variant
(minute opens instead of adverse extremes) is kept as a sensitivity. Prices are DevPrices (2024-06-29 .. 2024-12-31
23:59; no 2025 row is read), so a window that would run past 2024-12-31 23:59 is truncated there (flag censored).

Per row it also records what the trader actually did on that leg between the decision and the frozen liquidation
minute (or the 24 h horizon): later increases, decreases, full close, revealed top-ups / withdrawals, recorded
liquidation, and the next record's time (for the as-traded consistency check against rows.sim_venue_hl).

Usage: python -B label.py [--workers 3] [--shards N | --only s1,s2]   -> work/labels-<shard>.parquet
       python -B label.py --combine                                    -> work/frozen_labels.parquet
"""
import argparse
import glob
import os
import sys
import time
from multiprocessing import Pool
from types import SimpleNamespace

import numpy as np
import pandas as pd

os.environ['LIQ_FIXES'] = 'AB'
HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(os.path.dirname(HERE))
ENGINE_DIR = f'{EXP}/liquidation_engine'
HAZ_WORK = os.environ.get('HZ_WORK', f'{EXP}/liquidation_hazard/work')
RC = os.environ.get('RC_CODE', f'{EXP}/real_collateral')
WORK = os.environ.get('FROZEN_WORK', f'{HERE}/work')
for p in (ENGINE_DIR, RC):
    if p not in sys.path:
        sys.path.insert(0, p)
import sim_engine_fixed as se                     # noqa: E402  (read-only)
import legs as rclegs                             # noqa: E402  (read-only; real_collateral/legs.py)
from common import ASSETS, MINUTE, V1_POSITION_FEE, V2_POSITION_FEE  # noqa: E402

assert se.FIX_REFUSED and se.FIX_RELFRAC
DAY = 86_400_000
ROW_COLS = ['account', 'episode', 'leg_id', 'item', 't_src', 't_dec', 'post_size', 'post_coll', 'entry', 'decision_id']


def fake_engine(c):
    """The attributes LiqReplay._first_hit reads, on the global minute index (start = first minute, k0 = 0)."""
    f = SimpleNamespace(start=c.P.first_ms, k0=0, opens=c.P.opens, highs=c.P.highs, lows=c.P.lows, P=c.P, cal=c.cal,
                        price_mode='hl', recorded=False, leg_stop_f=None)
    f._feerate = lambda L: V1_POSITION_FEE if L['protocol'] == 'v1' else V2_POSITION_FEE
    return f


def run_shard(args):
    shard, sub = args
    t0 = time.time()
    c = se.ctx()
    P, cal = c.P, c.cal
    fk = fake_engine(c)
    n_min = len(P.opens)
    need = {key: g for key, g in sub.groupby(['account', 'episode'], sort=False)}
    rec = pd.read_parquet(f'{se.rc.WORK}/records-{shard}.parquet').sort_values(['account', 'episode', 'item'])
    out = []
    for (acc, ep), g in rec.groupby(['account', 'episode'], sort=False):
        if (acc, ep) not in need:
            continue
        recs = g.to_dict('records')
        info = se.prepare_records(dict(account=acc, episode=ep), rows=recs, c=c)
        by_leg = {}
        for r in recs:
            by_leg.setdefault(r['leg_id'], []).append(r)
        for row in need[(acc, ep)].itertuples(index=False):
            it = info[row.item]
            st = it['st']
            assert it['leg_id'] == row.leg_id and it['kind'] == 'increase'
            same = (np.isclose(st['S'], row.post_size, rtol=1e-9, atol=1e-9) and
                    (np.isclose(st['coll'], row.post_coll, rtol=1e-9, atol=1e-9) or not np.isfinite(row.post_coll)) and
                    (np.isclose(st['E'], row.entry, rtol=1e-9) or not np.isfinite(row.entry)))
            ok = bool(st['S'] > 0 and np.isfinite(st['E']) and np.isfinite(st['coll']) and not it['carry_in'])
            k_src = P.index(row.t_src)
            k_last_wanted = P.index(row.t_src + DAY)                  # last minute with open_time - t_src <= 24 h
            censored = k_last_wanted > n_min - 1
            t_hl = t_op = np.nan
            agree = True
            if ok:
                res = rclegs.simulate(dict(carry_in=False, simulable=True, asset=st['asset']), [st], P, cal,
                                      row.t_src + DAY + MINUTE)
                t_hl, t_op = res['venue_hl'][0], res['venue_open'][0]
                # the fixed engine's own venue check on the same leg, same minutes
                L = dict(st)
                L.update(a=ASSETS[st['asset']], C=st['coll'],
                         u=ASSETS.get(st['under']) if (st['protocol'] == 'v2' and st['under'] != 'USD') else None)
                k1 = min(k_last_wanted, n_min - 1)
                h = se.LiqReplay._first_hit(fk, L, k_src + 1, k1 + 1) if k1 >= k_src + 1 else None
                t_eng = (P.first_ms + h[0] * MINUTE) if h is not None else np.nan
                agree = (np.isnan(t_eng) and np.isnan(t_hl)) or t_eng == t_hl
            # what the trader actually did on this leg after the decision, up to the frozen hit (or the 24 h horizon)
            horizon = t_hl if np.isfinite(t_hl) else row.t_src + DAY
            later = [r for r in by_leg[row.leg_id] if r['item'] > row.item]
            nxt = later[0] if later else None
            before = [r for r in later if r['t_src'] < horizon]
            inc_b = sum(r['kind'] == 'increase' for r in before)
            dec_b = sum(r['kind'] == 'decrease' for r in before)
            liq_b = sum(r['kind'] == 'source_liquidation' for r in before)
            close_b = any(r['kind'] == 'decrease' and (r['full_close'] or (np.isfinite(r['post_size']) and r['post_size'] <= 0))
                          for r in before)
            top_b = sum(info[r['item']]['topup'] for r in before)
            wd_b = sum(info[r['item']]['withdraw'] for r in before)
            out.append(dict(account=acc, episode=ep, leg_id=row.leg_id, item=row.item, decision_id=row.decision_id,
                            t_src=row.t_src, state_matches_row=bool(same), frozen_ok=ok, leg_simulable=bool(it['simulable']),
                            censored=bool(censored), t_frozen_hl=t_hl, t_frozen_open=t_op, engine_agrees=bool(agree),
                            y_frozen24=float(np.isfinite(t_hl)) if ok else np.nan,
                            y_frozen24_open=float(np.isfinite(t_op)) if ok else np.nan,
                            protocol=st['protocol'], under=st['under'],
                            t_next=float(nxt['t_src']) if nxt else np.nan, next_kind=nxt['kind'] if nxt else 'none',
                            inc_before=inc_b, dec_before=dec_b, liq_record_before=liq_b, closed_before=bool(close_b),
                            topup_before=float(top_b), withdraw_before=float(wd_b)))
    df = pd.DataFrame(out)
    df.to_parquet(f'{WORK}/labels-{shard}.parquet')
    return shard, len(df), len(sub), time.time() - t0


def shard_index():
    frames = []
    for p in sorted(glob.glob(f'{se.rc.WORK}/records-*.parquet')):
        t = pd.read_parquet(p, columns=['account', 'episode']).drop_duplicates()
        t['shard'] = os.path.basename(p)[len('records-'):-len('.parquet')]
        frames.append(t)
    return pd.concat(frames, ignore_index=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--shards', type=int, default=0)
    ap.add_argument('--only', default='')
    ap.add_argument('--combine', action='store_true')
    ap.add_argument('--test-only', action='store_true', help='label only the test-period rows')
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    if a.combine:
        files = sorted(glob.glob(f'{WORK}/labels-*.parquet'))
        df = pd.concat([pd.read_parquet(p) for p in files], ignore_index=True)
        rows = pd.read_parquet(f'{HAZ_WORK}/rows.parquet', columns=['decision_id', 'leg_id', 'period'])
        if a.test_only:
            rows = rows[rows.period == 'test']
        assert len(df) == len(rows) and not df.duplicated(['decision_id', 'leg_id']).any()
        df.to_parquet(f'{WORK}/frozen_labels.parquet')
        print('combined', len(df), 'rows from', len(files), 'shards; engine disagreements', int((~df.engine_agrees).sum()),
              '; state mismatches', int((~df.state_matches_row).sum()), '; not computable', int((~df.frozen_ok).sum()))
        return
    rows = pd.read_parquet(f'{HAZ_WORK}/rows.parquet', columns=ROW_COLS + ['period'])
    if a.test_only:
        rows = rows[rows.period == 'test']
    rows = rows.drop(columns='period')
    ix = shard_index()
    rows = rows.merge(ix, on=['account', 'episode'], how='left', validate='m:1')
    assert rows.shard.notna().all()
    shards = sorted(rows.shard.unique())
    if a.only:
        shards = [s for s in shards if s in a.only.split(',')]
    elif a.shards:
        shards = shards[:a.shards]
    tasks = [(s, rows[rows.shard == s].drop(columns='shard')) for s in shards]
    tasks.sort(key=lambda t: -len(t[1]))                        # largest first for load balance
    print(f'{len(tasks)} shards, {sum(len(t[1]) for t in tasks):,} rows, {a.workers} workers', flush=True)
    t0 = time.time()
    with Pool(a.workers) as pool:
        for i, (s, n, m, dt) in enumerate(pool.imap_unordered(run_shard, tasks), 1):
            print(f'[{i}/{len(tasks)}] shard {s}: {n}/{m} rows in {dt:.0f}s (elapsed {time.time() - t0:.0f}s)', flush=True)
    print('done', f'{time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()
