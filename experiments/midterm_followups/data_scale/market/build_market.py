"""The 128 shared market features at every decision of the data-scale rows (market128/build_features.py, widened).

Same features, alignment and leakage rule as market128/build_features.py, but for the rows of the 1x / 2x / 5x run
($HZ_WORK/rows.parquet) instead of the midterm's 2024 rows. Only rows whose episode starts on or after the earliest
training day of any scale (--from, the 5x start) or that are test rows get features; the 128-column block is joined
on the decision minute floor(t_src) and the asset, exactly as before.

Sealed period: the feature files are read with a pyarrow filter timestamp_ms in [first decision minute, 2025-01-01)
and the frame is asserted to hold no row at or after 2025-01-01. The raw-candle alignment check reads 2023 and 2024
daily files only.

Writes $MKT_WORK/market_features.parquet (one row per kept rows.parquet row; columns row = position in rows.parquet,
account, episode, leg_id, t_src, t_feat, m_<name> x 128) and $MKT_WORK/feature_meta.json.
Usage: python -B build_market.py --from YYYY-MM-DD
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse
import io
import json
import os
import time
import zipfile

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

ap = argparse.ArgumentParser()
ap.add_argument('--from', dest='start', required=True, help='earliest training day of any scale (YYYY-MM-DD)')
a = ap.parse_args()

HZ_WORK, W = os.environ['HZ_WORK'], os.environ['MKT_WORK']
FEAT = os.environ.get('MKT_FEAT', DATA_ROOT + '/MarketData/features/shared_market_128')
RAW = os.environ.get('MKT_RAW', DATA_ROOT + '/MarketData/raw/um')
SEAL = int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
START = int(pd.Timestamp(a.start, tz='UTC').timestamp() * 1000)
MIN = 60_000
SYM = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT'}
CHECK_DAYS = ['2023-08-15', '2023-11-15', '2024-02-15', '2024-05-15', '2024-07-15', '2024-09-02', '2024-10-15', '2024-12-31']
t0 = time.time()
os.makedirs(W, exist_ok=True)

man = json.load(open(f'{FEAT}/manifest.json'))
cat = man['catalogue']['features']
cols = json.load(open(f'{FEAT}/minute_aligned/feature_columns.json'))
assert [f['name'] for f in cat] == cols and len(cols) == 128
family = {f['name']: f['family'] for f in cat}
PAIR = [c for c in cols if family[c] == 'Shared BTC/ETH relationships']
assert len(PAIR) == 8

rows = pd.read_parquet(f'{HZ_WORK}/rows.parquet', columns=['account', 'episode', 'leg_id', 't_src', 'start_ms', 'asset', 'period'])
keep = ((rows.start_ms >= START) | (rows.period == 'test')).to_numpy()
pos_all = np.flatnonzero(keep)
rows = rows.iloc[pos_all].reset_index(drop=True)
tk = (rows.t_src.to_numpy() // MIN) * MIN                 # observation minute = floor(t_src)
assert tk.max() < SEAL, 'a decision at or after 2025-01-01'
LO = int(tk.min())
print(f'rows kept {len(rows):,} of {len(keep):,} (episodes from {a.start} and all test rows); decision minutes '
      f'{pd.to_datetime(tk.min(), unit="ms")} .. {pd.to_datetime(tk.max(), unit="ms")}', flush=True)

frames = {}
for asset, s in SYM.items():
    d = ds.dataset(f'{FEAT}/minute_aligned/{s}-features.parquet', format='parquet')
    t = d.to_table(filter=(ds.field('timestamp_ms') >= LO) & (ds.field('timestamp_ms') < SEAL)).to_pandas()
    assert t.timestamp_ms.max() < SEAL, 'sealed-period row read'
    t = t.set_index('timestamp_ms').sort_index()
    assert t.index.is_unique and list(t.columns) == cols
    frames[asset] = t
    print(f'{s}: {len(t):,} rows {pd.to_datetime(t.index.min(), unit="ms")} .. {pd.to_datetime(t.index.max(), unit="ms")}  '
          f'{time.time() - t0:.0f}s', flush=True)

common = frames['BTC'].index.intersection(frames['ETH'].index)
pb, pe = frames['BTC'].loc[common, PAIR].to_numpy(), frames['ETH'].loc[common, PAIR].to_numpy()
pair_same = bool(np.array_equal(np.isnan(pb), np.isnan(pe)) and np.allclose(np.nan_to_num(pb), np.nan_to_num(pe), rtol=0, atol=0))
print('pair slots identical in both files:', pair_same, flush=True)

# ---------- alignment check against the raw Binance candles (2023-2024 days only) ----------
checks = []
for asset, s in SYM.items():
    for day in CHECK_DAYS:
        assert day < '2025'
        if pd.Timestamp(day, tz='UTC').value // 1_000_000 < LO:
            continue
        z = zipfile.ZipFile(f'{RAW}/{s}/1m/{s}-1m-{day}.zip')
        c = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
        c = c.set_index('open_time').sort_index()
        f = frames[asset]
        T = c.index.to_numpy() + MIN                          # observation = candle end
        T = T[np.isin(T, f.index)]
        close_end = c.close.reindex(T - MIN).to_numpy()
        close_open = c.close.reindex(T).to_numpy()
        v = f.loc[T, 'close_1m'].to_numpy()
        ok = np.isfinite(close_end) & np.isfinite(v)
        okn = np.isfinite(close_open) & np.isfinite(v)
        hr = []
        for h in range(2, 23):
            obs = int(pd.Timestamp(f'{day} {h:02d}:30', tz='UTC').timestamp() * 1000)
            e1 = obs - 30 * MIN
            e0 = e1 - 60 * MIN
            if e0 - MIN in c.index and e1 - MIN in c.index and obs in f.index:
                hr.append(abs(f.loc[obs, 'log_return_1h'] - np.log(c.close[e1 - MIN] / c.close[e0 - MIN])))
        checks.append(dict(asset=asset, day=day, minutes=int(ok.sum()),
                           close_1m_equals_close_of_candle_ending_at_T=float(np.mean(np.isclose(v[ok], close_end[ok], rtol=0, atol=1e-9))),
                           close_1m_equals_close_of_candle_opening_at_T=float(np.mean(np.isclose(v[okn], close_open[okn], rtol=0, atol=1e-9))),
                           log_return_1h_max_abs_err_vs_completed_hours=float(np.max(hr)) if hr else None))
        print(checks[-1], flush=True)
assert checks and all(ch['close_1m_equals_close_of_candle_ending_at_T'] == 1.0 for ch in checks), 'alignment check failed'
assert all(ch['log_return_1h_max_abs_err_vs_completed_hours'] < 1e-9 for ch in checks), 'hour alignment check failed'

# ---------- join ----------
M = np.full((len(rows), 128), np.nan, dtype=np.float32)
asset = rows.asset.to_numpy()
found = np.zeros(len(rows), bool)
for a_ in SYM:
    ix = np.flatnonzero(asset == a_)
    f = frames[a_]
    p = f.index.get_indexer(tk[ix])
    found[ix] = p >= 0
    M[ix[p >= 0]] = f.to_numpy(np.float32)[p[p >= 0]]
assert found.all(), f'{(~found).sum()} decisions without a feature row'
out = pd.DataFrame(M, columns=[f'm_{c}' for c in cols])
out.insert(0, 'row', pos_all)
for k in ['account', 'episode', 'leg_id', 't_src']:
    out[k] = rows[k].to_numpy()
out['t_feat'] = tk
out.to_parquet(f'{W}/market_features.parquet', index=False)

tr, te = (rows.period == 'train').to_numpy(), (rows.period == 'test').to_numpy()
miss = pd.Series(np.isnan(M).mean(0), index=cols)
miss_tr = pd.Series(np.isnan(M[tr]).mean(0), index=cols)
miss_te = pd.Series(np.isnan(M[te]).mean(0), index=cols)
meta = dict(n_rows=int(len(rows)), n_features=128, from_day=a.start,
            families={f: [c for c in cols if family[c] == f] for f in dict.fromkeys(family.values())},
            pair_slots_identical=pair_same, alignment_checks=checks,
            missing_share_at_decisions={c: float(v) for c, v in miss[miss > 0].items()},
            missing_share_train={c: float(v) for c, v in miss_tr[miss_tr > 0].items()},
            missing_share_test={c: float(v) for c, v in miss_te[miss_te > 0].items()},
            distinct_decision_minutes=int(len(np.unique(tk))),
            read_window=[str(pd.to_datetime(LO, unit='ms')), '2025-01-01 (exclusive)'])
json.dump(meta, open(f'{W}/feature_meta.json', 'w'), indent=1)
print('columns with any missing at decisions:', int((miss > 0).sum()), '; max share', float(miss.max()))
print(f'done {time.time() - t0:.0f}s')
