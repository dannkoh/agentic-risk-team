"""Join the 128 shared market features (shared_market_128/minute_aligned) to every decision row of
liquidation_hazard/work/rows.parquet, under the leakage rule of the regime study.

Leakage rule: a decision with source time t_src uses only candles that closed at or before floor(t_src to the minute),
i.e. the last candle used is the one whose open time is floor(t_src) - 1 min. In minute_aligned, timestamp_ms is the
observation time and a value is present only when its candle's (exclusive) end <= timestamp_ms (manifest: "Completed
cadence values require end_ms + delay <= observation", delay 0; "Exclusive UTC candle ends"). So the row to join is the
one with timestamp_ms = floor(t_src / 60 s) * 60 s. This is checked against the raw Binance candles below: close_1m at
observation T must equal the close of the candle with open_time T - 1 min, and log_return_1h at a mid-hour observation
must equal ln of the close at the last completed hour end over the close one hour earlier.

Each decision gets its own asset's 128 columns (BTC leg -> BTCUSDT file, ETH leg -> ETHUSDT file); the last eight
slots are the shared ETH/BTC relationship features (identical in both files, checked), so the cross-asset block is in.

Sealed period: the feature files are read with a pyarrow filter timestamp_ms in [2024-05-01, 2025-01-01) and the frame
is asserted to hold no row at or after 2025-01-01. The raw-candle check reads only 2024 daily files.

Writes work/market_features.parquet (one row per rows.parquet row, same order; columns m_<name>),
work/feature_meta.json (families, missingness at decision rows, checks).
Usage: python -B build_features.py
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import io
import json
import os
import time
import zipfile

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

HERE = os.path.dirname(os.path.abspath(__file__))
W = f'{HERE}/work'
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
FEAT = DATA_ROOT + '/MarketData/features/shared_market_128'
RAW = DATA_ROOT + '/MarketData/raw/um'
SEAL = int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
LO = int(pd.Timestamp('2024-05-01', tz='UTC').timestamp() * 1000)
MIN = 60_000
SYM = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT'}
t0 = time.time()
os.makedirs(W, exist_ok=True)

man = json.load(open(f'{FEAT}/manifest.json'))
cat = man['catalogue']['features']
cols = json.load(open(f'{FEAT}/minute_aligned/feature_columns.json'))
assert [f['name'] for f in cat] == cols and len(cols) == 128
family = {f['name']: f['family'] for f in cat}
PAIR = [c for c in cols if family[c] == 'Shared BTC/ETH relationships']
assert len(PAIR) == 8

rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['account', 'episode', 'leg_id', 't_src', 'asset', 'period'])
tk = (rows.t_src.to_numpy() // MIN) * MIN                 # observation minute = floor(t_src)
assert tk.max() < SEAL and tk.min() >= LO                # all decisions are in 2024
print(f'rows {len(rows):,}; decision minutes {pd.to_datetime(tk.min(), unit="ms")} .. {pd.to_datetime(tk.max(), unit="ms")}', flush=True)

frames = {}
for a, s in SYM.items():
    d = ds.dataset(f'{FEAT}/minute_aligned/{s}-features.parquet', format='parquet')
    t = d.to_table(filter=(ds.field('timestamp_ms') >= LO) & (ds.field('timestamp_ms') < SEAL)).to_pandas()
    assert t.timestamp_ms.max() < SEAL, 'sealed-period row read'
    t = t.set_index('timestamp_ms').sort_index()
    assert t.index.is_unique and list(t.columns) == cols
    frames[a] = t
    print(f'{s}: {len(t):,} rows {pd.to_datetime(t.index.min(), unit="ms")} .. {pd.to_datetime(t.index.max(), unit="ms")}  {time.time() - t0:.0f}s', flush=True)

# shared pair slots identical across the two files
common = frames['BTC'].index.intersection(frames['ETH'].index)
pb, pe = frames['BTC'].loc[common, PAIR].to_numpy(), frames['ETH'].loc[common, PAIR].to_numpy()
pair_same = bool(np.array_equal(np.isnan(pb), np.isnan(pe)) and np.allclose(np.nan_to_num(pb), np.nan_to_num(pe), rtol=0, atol=0))
print('pair slots identical in both files:', pair_same, flush=True)

# ---------- alignment check against the raw Binance candles (2024 only) ----------
checks = []
for a, s in SYM.items():
    for day in ['2024-07-15', '2024-09-02', '2024-10-15', '2024-12-31']:
        assert day < '2025'
        z = zipfile.ZipFile(f'{RAW}/{s}/1m/{s}-1m-{day}.zip')
        c = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
        c = c.set_index('open_time').sort_index()
        f = frames[a]
        T = c.index.to_numpy() + MIN                          # observation = candle end
        T = T[np.isin(T, f.index)]
        close_end = c.close.reindex(T - MIN).to_numpy()       # candle that closed at T
        close_open = c.close.reindex(T).to_numpy()            # candle that opens at T (would be a leak)
        v = f.loc[T, 'close_1m'].to_numpy()
        ok = np.isfinite(close_end) & np.isfinite(v)
        match_end = float(np.mean(np.isclose(v[ok], close_end[ok], rtol=0, atol=1e-9)))
        okn = np.isfinite(close_open) & np.isfinite(v)
        match_open = float(np.mean(np.isclose(v[okn], close_open[okn], rtol=0, atol=1e-9)))
        # hour cadence: at a mid-hour observation, log_return_1h = ln(C(last hour end) / C(hour end before))
        hr = []
        for h in range(2, 23):
            obs = int(pd.Timestamp(f'{day} {h:02d}:30', tz='UTC').timestamp() * 1000)
            e1 = obs - 30 * MIN                                  # last completed hour end
            e0 = e1 - 60 * MIN
            if e0 - MIN in c.index and e1 - MIN in c.index and obs in f.index:
                hr.append(abs(f.loc[obs, 'log_return_1h'] - np.log(c.close[e1 - MIN] / c.close[e0 - MIN])))
        checks.append(dict(asset=a, day=day, minutes=int(ok.sum()), close_1m_equals_close_of_candle_ending_at_T=match_end,
                           close_1m_equals_close_of_candle_opening_at_T=match_open,
                           log_return_1h_max_abs_err_vs_completed_hours=float(np.max(hr)) if hr else None))
        print(checks[-1], flush=True)
assert all(ch['close_1m_equals_close_of_candle_ending_at_T'] == 1.0 for ch in checks), 'alignment check failed'
assert all(ch['log_return_1h_max_abs_err_vs_completed_hours'] < 1e-9 for ch in checks), 'hour alignment check failed'

# ---------- join ----------
M = np.full((len(rows), 128), np.nan)
asset = rows.asset.to_numpy()
found = np.zeros(len(rows), bool)
for a in SYM:
    ix = np.flatnonzero(asset == a)
    f = frames[a]
    pos = f.index.get_indexer(tk[ix])
    found[ix] = pos >= 0
    M[ix[pos >= 0]] = f.to_numpy()[pos[pos >= 0]]
assert found.all(), f'{(~found).sum()} decisions without a feature row'
out = pd.DataFrame(M, columns=[f'm_{c}' for c in cols])
for k in ['account', 'episode', 'leg_id', 't_src']:
    out[k] = rows[k].to_numpy()
out['t_feat'] = tk
out.to_parquet(f'{W}/market_features.parquet', index=False)

miss = pd.Series(np.isnan(M).mean(0), index=cols)
miss_tr = pd.Series(np.isnan(M[(rows.period == 'train').to_numpy()]).mean(0), index=cols)
miss_te = pd.Series(np.isnan(M[(rows.period == 'test').to_numpy()]).mean(0), index=cols)
meta = dict(n_rows=int(len(rows)), n_features=128, families={f: [c for c in cols if family[c] == f] for f in dict.fromkeys(family.values())},
            pair_slots_identical=pair_same, alignment_checks=checks,
            missing_share_at_decisions={c: float(v) for c, v in miss[miss > 0].items()},
            missing_share_train={c: float(v) for c, v in miss_tr[miss_tr > 0].items()},
            missing_share_test={c: float(v) for c, v in miss_te[miss_te > 0].items()},
            distinct_decision_minutes=int(len(np.unique(tk))),
            read_window=['2024-05-01', '2025-01-01 (exclusive)'])
json.dump(meta, open(f'{W}/feature_meta.json', 'w'), indent=1)
print('columns with any missing at decisions:', int((miss > 0).sum()), '; max share', float(miss.max()))
print(f'done {time.time() - t0:.0f}s')
