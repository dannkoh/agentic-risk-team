"""A transparent look at direction, without a learned model: holding the first-passage probability fixed, does the
market's recent move relative to the position's side go with more or fewer 24 h liquidations?

For the test rows (and, as a replication, the training rows): weighted y24 rate by band of p_arith and tercile of the
side-aligned past return (80 minutes from the by-symbol set; 24 hours and 7 days from the shared set), terciles taken
within each band. And a three-parameter logistic per quarter: y24 ~ logit(p_arith) + z + |z|, z the side-aligned past
return divided by its quarter's weighted standard deviation; the coefficient on z is the directional association
(antisymmetric in the side), the coefficient on |z| the magnitude association. Intervals: 200 whole-trader draws
(seed 0) and 200 whole-day draws (seed 1), refitting the logistic in each draw. Writes results/stratified*.csv.
"""
import os
import sys

import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HZ = os.path.abspath(f'{HERE}/../liquidation_hazard')
W, R = f'{HERE}/work', f'{HERE}/results'
DAY = 86_400_000
DRAWS = 200

rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['t_src', 'side', 'asset', 'period', 'w', 'trader', 'y24', 'y_ep', 'p_arith'])
raw = pd.read_parquet(f'{W}/market_raw.parquet', columns=['log_return_80', 'sh_log_return_1h', 'sh_log_return_24h', 'sh_log_return_7d'])
side = rows.side.to_numpy(float)
Z = {'80 minutes (by-symbol log_return_80)': side * raw.log_return_80.to_numpy(),
     '1 hour (shared log_return_1h)': side * raw.sh_log_return_1h.to_numpy(),
     '24 hours (shared log_return_24h)': side * raw.sh_log_return_24h.to_numpy(),
     '7 days (shared log_return_7d)': side * raw.sh_log_return_7d.to_numpy()}
BANDS = [0, 1e-3, 1e-2, 0.05, 0.15, 0.30, 0.60, 1.0001]

strat, coef = [], []
for period in ('test', 'train'):
    m = (rows.period == period).to_numpy()
    d = rows[m].reset_index(drop=True)
    w, y, pa = d.w.to_numpy(), d.y24.to_numpy(float), d.p_arith.to_numpy()
    band = np.digitize(pa, BANDS) - 1
    for zname, zall in Z.items():
        z = zall[m]
        ok = np.isfinite(z)
        # stratified table
        for b in range(len(BANDS) - 1):
            mb = (band == b) & ok
            if mb.sum() < 30:
                continue
            q = np.quantile(z[mb], [1 / 3, 2 / 3])
            terc = np.digitize(z[mb], q)
            r = dict(period=period, horizon=zname, p_arith_band=f'[{BANDS[b]:.3g}, {min(BANDS[b + 1], 1):.3g})', rows=int(mb.sum()),
                     weighted_rate=float(np.average(y[mb], weights=w[mb])))
            for t, lab in enumerate(('against the position (lowest third)', 'middle third', 'with the position (highest third)')):
                mt = terc == t
                r[f'rate {lab}'] = float(np.average(y[mb][mt], weights=w[mb][mt]))
                r[f'mean p_arith {lab}'] = float(np.average(pa[mb][mt], weights=w[mb][mt]))
                r[f'rows {lab}'] = int(mt.sum())
            strat.append(r)
        # conditional logistic with trader and day bootstrap
        sd = np.sqrt(np.average(z[ok] ** 2, weights=w[ok]))
        X = np.column_stack([logit(np.clip(pa, 1e-6, 1 - 1e-6)), z / sd, np.abs(z) / sd])[ok]
        yy, ww = y[ok], w[ok]
        fit = lambda wt: LogisticRegression(C=1e6, max_iter=2000).fit(X, yy, sample_weight=wt).coef_[0]
        point = fit(ww)
        res = dict(period=period, horizon=zname, rows=int(ok.sum()), z_sd=float(sd), coef_logit_p=float(point[0]),
                   coef_direction=float(point[1]), coef_magnitude=float(point[2]))
        for bname, groups, seed in (('trader', d.trader.to_numpy()[ok], 0), ('day', (d.t_src.to_numpy() // DAY)[ok], 1)):
            _, code = np.unique(groups, return_inverse=True)
            n = code.max() + 1
            g = np.random.default_rng(seed)
            draws = np.array([fit(ww * np.bincount(g.integers(0, n, n), minlength=n)[code]) for _ in range(DRAWS)])
            for j, cname in ((1, 'coef_direction'), (2, 'coef_magnitude')):
                res[f'{cname}_lo_{bname}'], res[f'{cname}_hi_{bname}'] = (float(np.percentile(draws[:, j], 2.5)), float(np.percentile(draws[:, j], 97.5)))
        coef.append(res)
        print(period, zname, {k: round(v, 4) if isinstance(v, float) else v for k, v in res.items()}, flush=True)
pd.DataFrame(strat).to_csv(f'{R}/stratified_rates.csv', index=False)
pd.DataFrame(coef).to_csv(f'{R}/stratified_logistic.csv', index=False)
