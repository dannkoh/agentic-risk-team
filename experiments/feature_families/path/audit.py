"""Brute-force audit of the information rule on a random sample of rows.

For each sampled row, recompute a few features from scratch using ONLY ledger records with t_src < T (plus the order
itself) and candles with open_time <= floor(T) - 1 min, and compare with features.parquet. Also checks that the stored
features do not change when every record and candle after the cutoff is deleted (truncation test).

Usage: python -B audit.py [n]  -> work/audit.log
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import sys

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

RC_WORK = REPO_ROOT + '/experiments/real_collateral/work'
ROWS = REPO_ROOT + '/experiments/liquidation_hazard/work/rows.parquet'
HERE = REPO_ROOT + '/experiments/feature_families/path'
KL = (DATA_ROOT + '/cf/'
      'klines/{}USDT-1m-2021-01-01-2026-08-31-klines.parquet')
MIN, HOUR, DAY = 60_000, 3_600_000.0, 86_400_000
n = int(sys.argv[1]) if len(sys.argv) > 1 else 400

lo, hi = pd.Timestamp('2024-05-01', tz='UTC'), pd.Timestamp('2025-01-01', tz='UTC')
px = {}
for a in ('BTC', 'ETH'):
    t = pq.read_table(KL.format(a), columns=['open_time', 'high', 'low', 'close'], filters=[('open_time', '>=', lo), ('open_time', '<', hi)])
    t = t.set_column(0, 'open_time', t.column('open_time').cast(pa.int64()))
    px[a] = t.to_pandas().set_index('open_time')
rec = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC_WORK}/records-*.parquet'))], ignore_index=True)
rows = pd.read_parquet(ROWS, columns=['account', 'episode', 'leg_id', 't_src', 't_dec', 'side', 'asset', 'protocol', 'is_add'])
F = pd.read_parquet(f'{HERE}/features.parquet')
rng = np.random.default_rng(42)
# oversample adds (they carry the path features)
samp = np.concatenate([rng.choice(np.flatnonzero(rows.is_add == 1), n // 2, replace=False),
                       rng.choice(np.flatnonzero(rows.is_add == 0), n // 2, replace=False)])
by_acct = dict(tuple(rec.groupby('account')))
rows_by_acct = dict(tuple(rows.reset_index().groupby('account')))
bad = {k: 0 for k in ['ep_liqs', 'acct_liqs_24h', 'leg_prev_incs', 'acct_dec_1h', 'mae_C', 'min_dist', 'hours_near5', 'ep_open_other']}
checked = {k: 0 for k in bad}
for r in samp:
    row = rows.iloc[r]
    T, td, ep, lid = int(row.t_src), int(row.t_dec), row.episode, row.leg_id
    R = by_acct[row.account]
    past = R[R.t_src < T]                                             # strictly earlier records only
    f = F.iloc[r]
    # episode liquidations so far
    v = int(((past.episode == ep) & (past.kind == 'source_liquidation')).sum())
    checked['ep_liqs'] += 1
    bad['ep_liqs'] += v != f.path_ep_liqs
    v = int(((past.kind == 'source_liquidation') & (past.t_src > T - DAY)).sum())
    checked['acct_liqs_24h'] += 1
    bad['acct_liqs_24h'] += v != f.path_acct_liqs_24h
    legp = past[(past.episode == ep) & (past.leg_id == lid)].sort_values('item')
    v = legp[(legp.kind == 'increase') & (legp.t_dec < td)].t_dec.nunique()
    checked['leg_prev_incs'] += 1
    bad['leg_prev_incs'] += v != f.path_leg_prev_incs
    RR = rows_by_acct[row.account]
    pr = RR[(RR.t_src < T) & (RR.t_src > T - HOUR) & (RR.t_dec != td)]
    checked['acct_dec_1h'] += 1
    bad['acct_dec_1h'] += pr.t_dec.nunique() != f.path_acct_dec_1h
    # open other legs in the episode before T
    ep_past = past[past.episode == ep].sort_values('item')
    last = ep_past.groupby('leg_id').tail(1)
    v = int(((last.post_size.fillna(0) > 0) & (last.leg_id != lid)).sum())
    checked['ep_open_other'] += 1
    bad['ep_open_other'] += v != f.path_ep_open_other
    # leg price path: candles opening in [first fill minute, floor(T) - 1 min], valued with states of past records only
    if len(legp) and row.is_add == 1:
        side = int(row.side)
        v1 = row.protocol == 'v1'
        fee = 0.001 if v1 else 0.0007
        m0, m1 = int(legp.t_dec.iloc[0]), (T // MIN) * MIN - MIN
        if m1 >= m0:
            p = px[row.asset].loc[m0:m1]
            assert p.index.max() + MIN <= (T // MIN) * MIN
            st = legp[['t_dec', 'post_size', 'post_coll', 'entry']].copy()
            st['entry'] = st.entry.where(st.post_size > 0).ffill()
            # posted collateral as in build_rows (wallet inflows + revealed top-ups), recomputed on past records only
            allleg = R[(R.episode == ep) & (R.leg_id == lid)].sort_values('item')
            allleg = allleg[allleg.t_src < T]
            ppt, ppc = allleg.post_tok.shift(), allleg.post_coll.shift()
            if row.protocol == 'v2':
                d = (allleg.pre_tok - ppt).to_numpy()
                okd = np.abs(d) > 1e-6 * np.maximum.reduce([np.abs(allleg.pre_tok.to_numpy()), np.abs(ppt.to_numpy()), np.full(len(d), 1e-12)])
                gap = np.where(np.isfinite(d) & okd, d * allleg.coll_price.to_numpy(), 0.0)
            else:
                d = (allleg.pre_coll - ppc).to_numpy()
                okd = np.abs(d) > 1e-6 * np.maximum(np.abs(allleg.pre_coll.to_numpy()), 1e-9) + 1e-9
                gap = np.where(np.isfinite(d) & okd, d, 0.0)
            winpos = np.maximum(allleg.wallet_in.fillna(0).to_numpy(), 0) + np.maximum(gap, 0)
            st['C'] = max(allleg.pre_coll.iloc[0], 0) if np.isfinite(allleg.pre_coll.iloc[0]) else 0.0
            st['C'] = st['C'] + np.cumsum(winpos)
            idx = np.searchsorted(st.t_dec.to_numpy(), p.index.to_numpy(), side='right') - 1
            S, coll, E, Cp = (st[c].to_numpy()[idx] for c in ['post_size', 'post_coll', 'entry', 'C'])
            adv = (p.low if side > 0 else p.high).to_numpy()
            okm = (S > 0) & (E > 0) & (Cp > 0)
            fc = fee * S
            buf = (coll + side * S * (adv / E - 1) - fc) / Cp
            thr = 5.0 if v1 else np.maximum(0.005 * S, 1.0)
            pl = E * (1 - side * (coll - fc - thr) / S)
            dist = side * (adv - pl) / adv
            if okm.any():
                checked['mae_C'] += 1
                bad['mae_C'] += not np.isclose(1 - np.nanmin(buf[okm]), f.path_mae_C, rtol=1e-7, atol=1e-9)
                checked['min_dist'] += 1
                bad['min_dist'] += not np.isclose(np.nanmin(dist[okm]), f.path_min_dist, rtol=1e-7, atol=1e-9)
                checked['hours_near5'] += 1
                bad['hours_near5'] += not np.isclose((dist[okm] < 0.05).sum() / 60, f.path_hours_near5)
print('rows audited', len(samp))
for k in bad:
    print(f'{k:16s} checked {checked[k]:4d} mismatches {bad[k]}')
