"""Validate the extracted market features and join them to the liquidation-hazard decision rows.

Inputs (read only): features/*-2024H2.parquet (cut on DANA by cluster/extract_features.py), the Binance minute klines
(for validation and the forward returns of direction.py; read only for open_time 2024-06-27T23:58Z .. 2024-12-31T23:59Z,
i.e. candles ending by 2025-01-01T00:00Z), ../liquidation_hazard/work/rows.parquet.

Join convention. For a decision row with source time t_src (ms), the market features are those of the last one-minute
candle that ended strictly before t_src: candle_end = floor((t_src - 1 ms) / 1 min) * 1 min. This always satisfies
candle_end <= floor(t_src to the minute) <= t_src, and when t_src falls exactly on a minute boundary it takes the
candle before (a candle ending exactly at t_src is not used). The by-symbol feature row at candle_end uses only candles
ending at or before candle_end (ML815 specification); the shared row at timestamp_ms = candle_end uses only bars
completed by then (catalogue). Own-asset features: BTC rows take BTCUSDT, ETH rows ETHUSDT; the two ETH/BTC correlations
are the same for both. Time-shift placebo: the same join at candle_end - 7 days (missing when that falls before
2024-06-28T00:00Z, the start of the cut).

Writes work/market_raw.parquet (one row per decision row, same order as rows.parquet: by-symbol own-asset raw features,
the two correlations, the shared long-horizon raw features), work/market_raw_shift7.parquet, work/minutes.parquet (the
minute panel for direction.py) and results/prepare.json (validation).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import json
import os
import sys
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from market_features import BY_CONSUMED, BY_DIR_SIGN, BY_MAG, SH_DIR_SIGN, SHARED_MAG  # noqa: E402

HZ = os.path.abspath(f'{HERE}/../liquidation_hazard')
FEAT, W, R = f'{HERE}/features', f'{HERE}/work', f'{HERE}/results'
KL = DATA_ROOT + '/cf/klines'
MIN = 60_000
LO_MS = int(pd.Timestamp('2024-06-28', tz='UTC').timestamp() * 1000)
HI_MS = int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
SYM = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT'}
os.makedirs(W, exist_ok=True)
os.makedirs(R, exist_ok=True)
t0 = time.time()
rep = {}

names = json.load(open(f'{FEAT}/feature_columns.json'))
sh_names = json.load(open(f'{FEAT}/shared_feature_columns.json'))
assert len(names) == 128 and len(sh_names) == 128
assert set(BY_DIR_SIGN) | set(BY_MAG) | set(BY_CONSUMED) == set(names) and len(BY_DIR_SIGN) + len(BY_MAG) + len(BY_CONSUMED) == 128
SH_USED = sorted(set(SH_DIR_SIGN) | set(SHARED_MAG) | {'downside_variation_share_24h', 'downside_variation_share_7d',
                                                       'eth_minus_btc_log_return_24h', 'eth_minus_btc_log_return_7d', 'eth_minus_btc_log_return_30d',
                                                       'close_1m', 'log_return_1h', 'log_return_24h'})
assert set(SH_USED) <= set(sh_names)

# ---------- load and validate the cut ----------
by, sh, ends = {}, {}, {}
for a, s in SYM.items():
    t = pq.read_table(f'{FEAT}/{s}-features-2024H2.parquet').to_pandas()
    ce = t['candle_end_utc'].astype('datetime64[ns, UTC]').astype('int64').to_numpy() // 1_000_000
    assert (t['symbol'] == s).all()
    by[a] = t[names].astype(float)
    ends[a] = ce
    u = pq.read_table(f'{FEAT}/shared-{s}-features-2024H2.parquet').to_pandas()
    sh[a] = u
    rep[f'{s}_by_symbol'] = dict(rows=len(t), first=str(pd.Timestamp(ce[0], unit='ms', tz='UTC')), last=str(pd.Timestamp(ce[-1], unit='ms', tz='UTC')),
                                 unique=bool(len(np.unique(ce)) == len(ce)), gaps=int((np.diff(ce) != MIN).sum()),
                                 rows_with_any_missing=int(t[names].isna().any(axis=1).sum()))
    rep[f'{s}_shared'] = dict(rows=len(u), gaps=int((np.diff(u.timestamp_ms.to_numpy()) != MIN).sum()),
                              aligned_with_by_symbol=bool(np.array_equal(u.timestamp_ms.to_numpy(), ce)))
    assert ce[0] == LO_MS and ce[-1] == HI_MS, 'cut must be 2024-06-28T00:00Z .. 2025-01-01T00:00Z'
    assert (np.diff(ce) == MIN).all() and np.array_equal(u.timestamp_ms.to_numpy(), ce)
assert np.array_equal(ends['BTC'], ends['ETH'])
CE = ends['BTC']
rep['btc_eth_aligned'] = True
rep['nothing_after_2025_01_01'] = bool(CE.max() <= HI_MS)

# ---------- cross-check against Binance klines ----------
closes = {}
for a, s in SYM.items():
    k = pq.read_table(f'{KL}/{s}-1m-2021-01-01-2026-08-31-klines.parquet', columns=['open_time', 'open', 'high', 'low', 'close', 'volume', 'taker_buy_base_volume'],
                      filters=[('open_time', '>=', pd.Timestamp(LO_MS - 2 * MIN, unit='ms', tz='UTC')),
                               ('open_time', '<', pd.Timestamp(HI_MS, unit='ms', tz='UTC'))]).to_pandas().sort_values('open_time')
    ot = k['open_time'].astype('datetime64[ms, UTC]').astype('int64').to_numpy()
    assert ot[-1] + MIN <= HI_MS and (np.diff(ot) == MIN).all()
    kend = ot + MIN
    j = np.searchsorted(kend, CE)
    assert np.array_equal(kend[j], CE)
    c, o = k['close'].to_numpy(), k['open'].to_numpy()
    lr1 = np.log(c[j] / c[j - 1])
    body = (c[j] - o[j]) / c[j - 1]
    v, b = k['volume'].to_numpy()[j], k['taker_buy_base_volume'].to_numpy()[j]
    with np.errstate(invalid='ignore', divide='ignore'):
        tbi = (2 * b - v) / v
    f = by[a]
    rep[f'{s}_vs_klines'] = dict(max_abs_log_return_1=float(np.nanmax(np.abs(lr1 - f['log_return_1'].to_numpy()))),
                                 max_abs_candle_body=float(np.nanmax(np.abs(body - f['candle_body'].to_numpy()))),
                                 max_abs_taker_imbalance_1=float(np.nanmax(np.abs(tbi - f['taker_buy_imbalance_1'].to_numpy()))),
                                 max_abs_shared_close=float(np.nanmax(np.abs(c[j] - sh[a]['close_1m'].to_numpy()))),
                                 zero_volume_minutes=int((v == 0).sum()))
    closes[a] = c[j]                         # close of the candle ending at CE
print(json.dumps(rep, indent=1), flush=True)
for a, s in SYM.items():
    q = rep[f'{s}_vs_klines']
    assert q['max_abs_log_return_1'] < 1e-9 and q['max_abs_candle_body'] < 1e-9 and q['max_abs_shared_close'] < 1e-6

# up-share identity check: return_vol^2 + mean^2 - downside^2 must be >= 0 up to rounding
for a in SYM:
    f = by[a]
    for n in (20, 80):
        up2 = f[f'return_vol_{n}'] ** 2 + (f[f'log_return_{n}'] / n) ** 2 - f[f'downside_deviation_{n}'] ** 2
        rep[f'{a}_up2_min_{n}'] = float(np.nanmin(up2))
        rep[f'{a}_up2_min_rel_{n}'] = float(np.nanmin(up2 / (f[f'return_vol_{n}'] ** 2 + (f[f'log_return_{n}'] / n) ** 2)))

# ---------- minute panel for direction.py ----------
mp = []
for a in SYM:
    d = pd.DataFrame({'candle_end_ms': CE, 'asset': a, 'close': closes[a]})
    d = pd.concat([d, by[a].add_prefix('f_').reset_index(drop=True)], axis=1)
    shf = sh[a][[c for c in sh_names if c != 'close_1m']].astype(float).add_prefix('s_').reset_index(drop=True)
    mp.append(pd.concat([d, shf], axis=1))
pd.concat(mp, ignore_index=True).to_parquet(f'{W}/minutes.parquet')

# ---------- join to decision rows ----------
rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['t_src', 't_dec', 'asset', 'side', 'period', 'decision_id'])
t_src = rows.t_src.to_numpy(np.int64)
cend = ((t_src - 1) // MIN) * MIN
assert (cend < t_src).all() and (cend <= (t_src // MIN) * MIN).all()
rep['rows'] = len(rows)
rep['rows_t_src_on_minute_boundary'] = int((t_src % MIN == 0).sum())
rep['t_dec_minus_candle_end_minutes'] = {str(k): int(v) for k, v in pd.Series((rows.t_dec.to_numpy() - cend) // MIN).value_counts().sort_index().items()}
rep['t_src_minus_candle_end_seconds_quantiles'] = [float(x) for x in np.percentile((t_src - cend) / 1000, [0, 1, 50, 99, 100])]


def join(cend_ms):
    idx = (cend_ms - CE[0]) // MIN
    ok = (idx >= 0) & (idx < len(CE))
    out_by = pd.DataFrame(np.nan, index=rows.index, columns=names)
    out_sh = pd.DataFrame(np.nan, index=rows.index, columns=SH_USED)
    used = np.full(len(rows), -1, np.int64)
    for a in SYM:
        m = ok & (rows.asset.to_numpy() == a)
        ii = idx[m]
        assert np.array_equal(CE[ii], cend_ms[m])
        out_by.loc[m, names] = by[a].to_numpy()[ii]
        out_sh.loc[m, SH_USED] = sh[a][SH_USED].to_numpy(float)[ii]
        used[m] = CE[ii]
    return out_by, out_sh, used, ok


jb, js, used, ok = join(cend)
assert ok.all(), 'every decision row must find its candle'
assert (used <= t_src - 1).all(), 'a row uses a candle ending at or after t_src'
assert (used <= (t_src // MIN) * MIN).all()
rep['max_candle_end_minus_t_src_ms'] = int((used - t_src).max())
assert ((rows.asset == 'BTC') | (rows.asset == 'ETH')).all()
out = pd.concat([jb, js.add_prefix('sh_')], axis=1)
out['candle_end_ms'] = used
out.to_parquet(f'{W}/market_raw.parquet')
jb7, js7, used7, ok7 = join(cend - 7 * 1440 * MIN)
rep['shift7_rows_missing'] = int((~ok7).sum())
rep['shift7_rows_missing_by_period'] = {k: int(v) for k, v in pd.Series(~ok7).groupby(rows.period.to_numpy()).sum().items()}
rep['shift7_last_missing_t_src'] = str(pd.Timestamp(int(t_src[~ok7].max()), unit='ms', tz='UTC')) if (~ok7).any() else None
out7 = pd.concat([jb7, js7.add_prefix('sh_')], axis=1)
out7['candle_end_ms'] = np.where(ok7, used7, -1)
out7.to_parquet(f'{W}/market_raw_shift7.parquet')
# day-open variant (placebo): the candle ending at the start of the row's UTC day (strictly before t_src)
cday = ((t_src - 1) // 86_400_000) * 86_400_000
jbd, jsd, usedd, okd = join(cday)
assert okd.all() and (usedd < t_src).all()
outd = pd.concat([jbd, jsd.add_prefix('sh_')], axis=1)
outd['candle_end_ms'] = usedd
outd.to_parquet(f'{W}/market_raw_dayopen.parquet')
rep['dayopen_age_hours_quantiles'] = [float(x) for x in np.percentile((t_src - usedd) / 3.6e6, [0, 25, 50, 75, 100])]

# frozen-book label: does the Binance minute low (long) / high (short) touch the leg's liquidation price within 24 h of
# t_dec, the position held unchanged (the event p_arith models). P = open of the minute t_dec, P_liq = P (1 - side dist).
# Rows whose 24 h window would end after 2024-12-31T23:59Z are censored (NaN): no 2025 price is read.
full = rows.copy()
fz = np.full(len(rows), np.nan)
for a, s in SYM.items():
    k = pq.read_table(f'{KL}/{s}-1m-2021-01-01-2026-08-31-klines.parquet', columns=['open_time', 'open', 'high', 'low'],
                      filters=[('open_time', '>=', pd.Timestamp(LO_MS, unit='ms', tz='UTC')),
                               ('open_time', '<', pd.Timestamp(HI_MS, unit='ms', tz='UTC'))]).to_pandas().sort_values('open_time')
    ot = k['open_time'].astype('datetime64[ms, UTC]').astype('int64').to_numpy()
    assert (np.diff(ot) == MIN).all() and ot[-1] < HI_MS
    lo_fwd = pd.Series(k['low'].to_numpy()[::-1]).rolling(1440).min().to_numpy()[::-1]
    hi_fwd = pd.Series(k['high'].to_numpy()[::-1]).rolling(1440).max().to_numpy()[::-1]
    m = (rows.asset == a).to_numpy()
    kk = (rows.t_dec.to_numpy()[m] - ot[0]) // MIN
    assert np.array_equal(ot[kk], rows.t_dec.to_numpy()[m])
    P = k['open'].to_numpy()[kk]
    hz = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['dist', 'side']).loc[m]
    sd, dist = hz.side.to_numpy(float), hz.dist.to_numpy(float)
    P_liq = P * (1 - sd * dist)
    touch = np.where(sd > 0, lo_fwd[kk] <= P_liq, hi_fwd[kk] >= P_liq).astype(float)
    touch[dist <= 0] = 1.0
    touch[~np.isfinite(lo_fwd[kk])] = np.nan
    fz[np.flatnonzero(m)] = touch
pd.DataFrame({'y_frozen24': fz}).to_parquet(f'{W}/frozen.parquet')
wts = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['w', 'p_arith', 'y24'])
for per in ('train', 'test'):
    mm = (rows.period == per).to_numpy() & np.isfinite(fz)
    rep[f'frozen24_{per}'] = dict(rows=int(mm.sum()), censored=int(((rows.period == per).to_numpy() & ~np.isfinite(fz)).sum()),
                                  rate_w=float(np.average(fz[mm], weights=wts.w.to_numpy()[mm])),
                                  mean_p_arith_w=float(np.average(wts.p_arith.to_numpy()[mm], weights=wts.w.to_numpy()[mm])),
                                  y24_rate_w=float(np.average(wts.y24.to_numpy()[mm], weights=wts.w.to_numpy()[mm])),
                                  share_y24_rows_touched=float(fz[mm & (wts.y24.to_numpy() > 0)].mean()))
rep['missing_share_by_symbol_cols_rows'] = float(jb.isna().any(axis=1).mean())
rep['missing_share_shared_used_rows'] = float(js.isna().any(axis=1).mean())
rep['elapsed_s'] = time.time() - t0
json.dump(rep, open(f'{R}/prepare.json', 'w'), indent=1)
print(json.dumps({k: v for k, v in rep.items() if not k.endswith('_by_symbol') and not k.endswith('_shared') and 'vs_klines' not in k}, indent=1))
