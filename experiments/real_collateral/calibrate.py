"""Stage 1: holding-cost curves for the liquidation re-simulation, read from the records themselves.

GMX charges a position for holding it between records; nothing between two records is observed, so the
simulator needs the accrual rate:
* V1: borrowing ("funding") fee = size x (cumulative funding rate now - entryFundingRate) / 1e6, per collateral
  token. Every V1 increase / partial decrease stores the token's cumulative rate at that moment
  (entryFundingRate), so the curve R_token(t) is the running maximum of those observations, interpolated.
* V2: borrowing + funding fees are settled at every position change; (borrowingFee + fundingFee) / (size held x
  hours since the leg's previous record) is the realised hourly cost of that interval. Per market and side the
  hourly rate is the overlap-weighted mean of the realised rates of every interval covering that hour (rates
  clipped at their 99.9th percentile); hours with no interval take the market-side median. Cumulative per-$
  curves are written to work/calibration.npz. The rate is a market-level quantity shared by every position on
  the same market and side, so using all development records to estimate it does not leak trader outcomes,
  but it is an in-sample estimate (stated in results.md).
"""
import glob
import json

import numpy as np
import pandas as pd

from common import END_MS, START_MS, WORK

HOUR = 3_600_000

r = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'item', 'leg_id', 'protocol', 'kind', 'side', 't_src',
                                            'pre_size', 'post_size', 'token', 'efr', 'borrow_fee', 'funding_fee'])
               for p in sorted(glob.glob(f'{WORK}/records-*.parquet'))], ignore_index=True)
r['market'] = r.leg_id.str.split(':').str[2]
out, notes = {}, {}

# V1 cumulative funding-rate curves per collateral token
v1 = r[(r.protocol == 'v1') & r.efr.notna() & (r.kind != 'source_liquidation')].sort_values('t_src')
for token, g in v1.groupby('token'):
    t = g.t_src.to_numpy(np.float64)
    rate = np.maximum.accumulate(g.efr.to_numpy(np.float64))
    out[f'v1|{token}|t'], out[f'v1|{token}|R'] = t, rate
    notes[f'v1 {token}'] = dict(points=len(g), per_day_bp=float((rate[-1] - rate[0]) / 1e6 / max((t[-1] - t[0]) / 86_400_000, 1e-9) * 1e4))

# V2 realised hourly holding cost per interval, then per market-side hourly curves
v2 = r[r.protocol == 'v2'].sort_values(['account', 'episode', 'leg_id', 't_src', 'item'])
prev_t = v2.groupby(['account', 'episode', 'leg_id']).t_src.shift()
dt = (v2.t_src - prev_t) / HOUR
ok = prev_t.notna() & (v2.pre_size > 0) & (dt >= 0.25) & v2.borrow_fee.notna()
iv = v2[ok].assign(t0=prev_t[ok], hours=dt[ok])
iv['rate'] = (iv.borrow_fee + iv.funding_fee) / (iv.pre_size * iv.hours)
cap = iv.rate.quantile(0.999)
iv['rate'] = iv.rate.clip(upper=cap)
grid = np.arange(START_MS, END_MS + HOUR, HOUR)
H = len(grid) - 1
for (market, side), g in iv.groupby(['market', 'side']):
    num, den = np.zeros(H), np.zeros(H)
    for t0, t1, rate in zip(g.t0.to_numpy(), g.t_src.to_numpy(), g.rate.to_numpy()):
        h0, h1 = int((t0 - START_MS) // HOUR), int((t1 - START_MS) // HOUR)
        h0, h1 = max(h0, 0), min(h1, H - 1)
        if h1 < h0:
            continue
        w = 1.0 / (h1 - h0 + 1)
        num[h0:h1 + 1] += rate * w
        den[h0:h1 + 1] += w
    fill = float(g.rate.median())
    hourly = np.where(den > 0, num / np.maximum(den, 1e-300), fill)
    cum = np.concatenate([[0.0], np.cumsum(hourly)])          # per $ of size, at grid points
    out[f'v2|{market}|{side}|cum'] = cum
    notes[f'v2 {market} {side}'] = dict(intervals=len(g), median_rate_bp_per_day=float(g.rate.median() * 24 * 1e4),
                                         hours_covered=float((den > 0).mean()))
out['v2_grid'] = grid.astype(np.float64)
np.savez(f'{WORK}/calibration.npz', **out)

# In-sample check of the V2 curve: predicted against charged holding cost per interval
def predicted(row):
    cum = out.get(f'v2|{row.market}|{row.side}|cum')
    return row.pre_size * (np.interp(row.t_src, grid, cum) - np.interp(row.t0, grid, cum))
sample = iv.sample(min(len(iv), 20000), random_state=0)
pred = np.array([predicted(x) for x in sample.itertuples()])
actual = (sample.borrow_fee + sample.funding_fee).to_numpy()
notes['v2_check'] = dict(intervals=int(len(iv)), sample=int(len(sample)),
                         spearman=float(pd.Series(pred).corr(pd.Series(actual), method='spearman')),
                         median_ratio_pred_over_actual=float(np.median(pred[actual > 0] / actual[actual > 0])),
                         total_ratio=float(pred.sum() / actual.sum()), rate_clip=float(cap))
(open(f'{WORK}/calibration.json', 'w')).write(json.dumps(notes, indent=1))
print(json.dumps(notes, indent=1))
