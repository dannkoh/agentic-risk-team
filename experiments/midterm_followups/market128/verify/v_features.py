"""Verifier: independent rebuild of the market block and causality checks (no code from the builder is imported).

1. Rebuild the 128-column block for every rows.parquet decision with a plain merge on (asset, floor(t_src to minute)),
   reading the minute_aligned files with a filter timestamp_ms < 2025-01-01; compare cell by cell with
   market128/work/market_features.parquet.
2. Cadence check over every 2024 observation minute: for each column, the value may change only at observation
   minutes that are boundaries of its cadence (minute: any; hour: mm=00; four_hour: hh%4=0 & mm=00; day: 00:00;
   week: Monday 00:00; funding: settlement minutes). A change off-boundary would mean a partly formed bar enters.
3. Raw-candle check at 400 random decisions (seed 2024): close_1m == close of the 1m candle opening at
   floor(t_src)-1min, log_return_1m == ln(C[T-1m]/C[T-2m]), log_return_24h == ln(C at last hour end / C 24 h earlier),
   log_return_30d == ln(close of last completed UTC day / close 30 days earlier). Only 2024 raw files are opened.
Writes verify/v_features.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import io
import json
import os
import zipfile

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

V = os.path.dirname(os.path.abspath(__file__))
M128 = os.path.dirname(V)
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
FEAT = DATA_ROOT + '/MarketData/features/shared_market_128'
RAW = DATA_ROOT + '/MarketData/raw/um'
SEAL = int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
LO = int(pd.Timestamp('2024-01-01', tz='UTC').timestamp() * 1000)
MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000
out = {}

cols = json.load(open(f'{FEAT}/minute_aligned/feature_columns.json'))
cat = pd.read_csv(f'{FEAT}/catalogue/feature-catalogue.csv')
cad = dict(zip(cat.name, cat.cadence))
out['cadences'] = cat.cadence.value_counts().to_dict()

rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['decision_id', 'leg_id', 't_src', 'asset', 'period'])
out['t_src_max'] = str(pd.to_datetime(rows.t_src.max(), unit='ms'))
out['t_src_min'] = str(pd.to_datetime(rows.t_src.min(), unit='ms'))
assert rows.t_src.max() < SEAL

frames = []
for a, s in [('BTC', 'BTCUSDT'), ('ETH', 'ETHUSDT')]:
    t = ds.dataset(f'{FEAT}/minute_aligned/{s}-features.parquet').to_table(
        filter=(ds.field('timestamp_ms') >= LO) & (ds.field('timestamp_ms') < SEAL)).to_pandas()
    assert t.timestamp_ms.max() < SEAL
    t['asset'] = a
    frames.append(t)
    out[f'{s}_rows_read'] = int(len(t))
    out[f'{s}_max_ts'] = str(pd.to_datetime(t.timestamp_ms.max(), unit='ms'))
feat = pd.concat(frames, ignore_index=True)

# ---- 1. independent join ----
key = pd.DataFrame({'asset': rows.asset.to_numpy(), 'timestamp_ms': (rows.t_src.to_numpy() // MIN) * MIN})
mine = key.merge(feat, on=['asset', 'timestamp_ms'], how='left', validate='m:1')
built = pd.read_parquet(f'{M128}/work/market_features.parquet')
a_ = mine[cols].to_numpy(float)
b_ = built[[f'm_{c}' for c in cols]].to_numpy(float)
same = (a_ == b_) | (np.isnan(a_) & np.isnan(b_))
out['join_cells_identical_share'] = float(same.mean())
out['join_columns_with_any_difference'] = [c for c, ok in zip(cols, same.all(0)) if not ok]
out['join_rows_unmatched'] = int(mine[cols[0]].isna().sum() - np.isnan(b_[:, 0]).sum())
out['t_feat_equals_floor'] = bool((built.t_feat.to_numpy() == key.timestamp_ms.to_numpy()).all())
out['keys_aligned'] = bool((built.t_src.to_numpy() == rows.t_src.to_numpy()).all())
print('join', out['join_cells_identical_share'], out['join_columns_with_any_difference'], flush=True)

# ---- 2. cadence check ----
def boundary(ts, c):
    ts = pd.to_datetime(ts, unit='ms', utc=True)
    if c == 'minute':
        return np.ones(len(ts), bool)
    mi, hh, dw = np.asarray(ts.minute), np.asarray(ts.hour), np.asarray(ts.dayofweek)
    if c == 'hour':
        return mi == 0
    if c == 'four_hour':
        return (mi == 0) & (hh % 4 == 0)
    if c == 'day':
        return (mi == 0) & (hh == 0)
    if c == 'week':
        return (mi == 0) & (hh == 0) & (dw == 0)
    return None


cad_out = {}
for a, f in feat.groupby('asset'):
    f = f.sort_values('timestamp_ms')
    ts = f.timestamp_ms.to_numpy()
    contiguous = np.diff(ts) == MIN
    for c in cols:
        x = f[c].to_numpy(float)
        ch = ~((x[1:] == x[:-1]) | (np.isnan(x[1:]) & np.isnan(x[:-1])))
        ch &= contiguous
        b = boundary(ts[1:], cad[c])
        if b is None:   # funding: report the minutes of day on which changes happen
            mins = pd.Series(pd.to_datetime(ts[1:][ch], unit='ms', utc=True).strftime('%H:%M')).value_counts()
            cad_out[f'{a}|{c}'] = dict(cadence=cad[c], changes=int(ch.sum()), change_minutes_top=mins.head(6).to_dict())
        else:
            cad_out[f'{a}|{c}'] = dict(cadence=cad[c], changes=int(ch.sum()), off_boundary_changes=int((ch & ~b).sum()))
off = {k: v for k, v in cad_out.items() if v.get('off_boundary_changes', 0) > 0}
out['cadence_off_boundary'] = off
out['cadence_funding'] = {k: v for k, v in cad_out.items() if 'off_boundary_changes' not in v}
print('cadence off-boundary columns:', len(off), flush=True)
print(json.dumps(out['cadence_funding'], indent=0)[:3000], flush=True)

# ---- 3. raw-candle check at random decisions ----
_cache = {}


def candles(sym, day):
    assert day < '2025'
    if (sym, day) not in _cache:
        p = f'{RAW}/{sym}/1m/{sym}-1m-{day}.zip'
        z = zipfile.ZipFile(p)
        c = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
        _cache[(sym, day)] = c.set_index('open_time').close
    return _cache[(sym, day)]


def close_of_candle_opening(sym, t):
    day = str(pd.to_datetime(t, unit='ms').date())
    return float(candles(sym, day).loc[t])


rng = np.random.default_rng(2024)
pick = rng.choice(len(rows), 400, replace=False)
res = []
SYM = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT'}
for i in pick:
    a, T = rows.asset.iat[i], int(rows.t_src.iat[i] // MIN * MIN)
    s = SYM[a]
    v = mine.iloc[i]
    try:
        c1 = close_of_candle_opening(s, T - MIN)
        c2 = close_of_candle_opening(s, T - 2 * MIN)
        c_open_T = close_of_candle_opening(s, T)
        h_end = T // HOUR * HOUR
        r24 = np.log(close_of_candle_opening(s, h_end - MIN) / close_of_candle_opening(s, h_end - 24 * HOUR - MIN))
        d_end = T // DAY * DAY
        r30 = np.log(close_of_candle_opening(s, d_end - MIN) / close_of_candle_opening(s, d_end - 30 * DAY - MIN))
    except (KeyError, FileNotFoundError) as e:
        res.append(dict(i=int(i), error=repr(e)[:80]))
        continue
    res.append(dict(i=int(i), close_ok=abs(v.close_1m - c1) < 1e-9, close_eq_open_T_candle=abs(v.close_1m - c_open_T) < 1e-9,
                    r1_err=abs(v.log_return_1m - np.log(c1 / c2)), r24_err=abs(v.log_return_24h - r24),
                    r30_err=abs(v.log_return_30d - r30)))
R = pd.DataFrame(res)
ok = R[R.get('error').isna()] if 'error' in R else R
out['raw_check'] = dict(decisions=int(len(R)), errors=int(R['error'].notna().sum()) if 'error' in R else 0,
                        close_1m_matches_candle_closed_at_floor=float(ok.close_ok.mean()),
                        close_1m_equals_candle_opening_at_floor=float(ok.close_eq_open_T_candle.mean()),
                        max_err_log_return_1m=float(ok.r1_err.max()), max_err_log_return_24h=float(ok.r24_err.max()),
                        max_err_log_return_30d=float(ok.r30_err.max()))
print(out['raw_check'], flush=True)
json.dump(out, open(f'{V}/v_features.json', 'w'), indent=1, default=str)
print('done')
