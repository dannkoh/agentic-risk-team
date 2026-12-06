"""Verifier: independent re-simulation of GMX V2 liquidations, no holding cost (the builder's 'm05_nocost', 'hl' variant).

Per V2 leg, from each record's post state (size S = post_size_raw, entry E = sizeInUsd / sizeInTokens, collateral C = post
collateral tokens x the record's collateralTokenPriceMin, moved with the Binance underlying for WETH / WBTC collateral),
the liquidation price solves C' + side * S * (P / E - 1) - 7 bp * S = 0.5% * S; the first minute after the record whose
low (long) / high (short) crosses it, before the leg's next record (or up to 60 minutes after a recorded liquidation),
is the simulated liquidation. Output verify/work/simcheck-XXXXX.parquet (one row per V2 leg).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from indep import CF, DEC, I, INDEX_DEC, MINUTE, UNDER, ms, vals

OUT = REPO_ROOT + '/experiments/real_collateral/verify/work'
H = None


def _load():
    global H
    lo, hi = pd.Timestamp('2024-06-29', tz='UTC'), pd.Timestamp('2025-01-01', tz='UTC')
    cols = {}
    for j, s in enumerate(('BTC', 'ETH')):
        t = pq.read_table(f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet', columns=['open_time', 'open', 'high', 'low'],
                          filters=[('open_time', '>=', lo), ('open_time', '<', hi)])
        t = t.set_column(0, 'open_time', t.column('open_time').cast(pa.int64())).to_pandas().sort_values('open_time')
        cols[s] = t
    H = dict(first=int(cols['BTC'].open_time.iloc[0]),
             open=np.column_stack([cols[s].open.to_numpy() for s in ('BTC', 'ETH')]),
             high=np.column_stack([cols[s].high.to_numpy() for s in ('BTC', 'ETH')]),
             low=np.column_stack([cols[s].low.to_numpy() for s in ('BTC', 'ETH')]))


def shard(path):
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    out = []
    for e in pickle.load(open(path, 'rb')):
        legs = {}
        for r in e['items']:
            if r['fill_eligible'] and r['protocol'] == 'v2':
                legs.setdefault(r['leg_id'], []).append(r)
        for lid, rs in legs.items():
            if rs[0]['kind'] != 'increase':
                continue
            a = 0 if rs[0]['asset'] == 'BTC' else 1
            side = int(rs[0]['side'])
            liq_t = next((int(r['source_time_ms']) for r in rs if r['kind'] == 'source_liquidation'), None)
            sim = None
            for j, r in enumerate(rs):
                S = I(r['post_size_raw']) / 1e30
                if not S > 0:
                    continue
                ev = json.loads(r['raw_evidence_json'])
                pv = vals(ev.get('primary'))
                tok = (r.get('collateral_token') or '').lower()
                dec = DEC[tok]
                cprice = I(pv.get('collateralTokenPriceMin')) / 10 ** (30 - dec)
                C = I(r['source_post_collateral_raw']) / 10 ** dec * cprice
                tokens, usd = I(pv.get('sizeInTokens')), I(pv.get('sizeInUsd'))
                if not (tokens and usd):
                    continue
                E = usd / 1e30 / (tokens / 10 ** INDEX_DEC[r['asset']])
                k0 = (int(r['source_time_ms']) - H['first']) // MINUTE + 1
                if j + 1 < len(rs):
                    k1 = (int(rs[j + 1]['source_time_ms']) - H['first']) // MINUTE
                    if rs[j + 1]['kind'] == 'source_liquidation':
                        k1 += 60
                else:
                    k1 = (int(e['end_ms']) - H['first']) // MINUTE - 1
                k1 = min(k1, len(H['open']) - 1)
                if k1 < k0:
                    continue
                path_ = (H['low'] if side > 0 else H['high'])[k0:k1 + 1, a]
                u = UNDER.get(tok, -1)
                if u >= 0:   # collateral value moves with its underlying (minute open), as the builder does
                    ref = H['open'][k0 - 1, u]
                    cpath = C * ((path_ if u == a else H['open'][k0:k1 + 1, u]) / ref)
                else:
                    cpath = C
                rem = cpath + side * S * (path_ / E - 1) - 0.0007 * S
                hit = np.flatnonzero(rem <= 0.005 * S)
                if hit.size:
                    sim = H['first'] + (k0 + int(hit[0])) * MINUTE
                    break
            out.append(dict(account=e['account'], episode=e['episode'], leg_id=lid, liq_t=liq_t, sim_t=sim))
    pd.DataFrame(out).to_parquet(f'{OUT}/simcheck-{name}.parquet')
    return name, len(out)


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl'))
    if len(sys.argv) > 1:
        paths = paths[:int(sys.argv[1])]
    with ProcessPoolExecutor(2, initializer=_load) as pool:
        for name, n in pool.map(shard, paths):
            print(name, n, flush=True)
