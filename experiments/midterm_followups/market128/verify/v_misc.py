"""Verifier: small checks on labels, splits and the secondary diagnostics.
- label join: frozen_labels keys unique, 1:1 with rows, censored test rows, prevalences (weighted by w);
- time split: do the July-August fit rows contain decisions on September days (the 'unseen days' claim)?
- range shift: recompute the share outside the training 0.5/99.5 range for the five worst columns.
Writes verify/v_misc.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import os

import numpy as np
import pandas as pd

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
FROZEN = REPO_ROOT + '/experiments/midterm_followups/frozen_label/work/frozen_labels.parquet'
V = os.path.dirname(os.path.abspath(__file__))
M128 = os.path.dirname(V)
o = {}
rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['decision_id', 'leg_id', 'period', 'trader', 'start_ms', 't_src', 'w', 'y24', 'asset'])
fr = pd.read_parquet(FROZEN)
o['frozen_columns'] = list(fr.columns)
o['frozen_rows'], o['rows_rows'] = len(fr), len(rows)
o['frozen_key_unique'] = bool(not fr.duplicated(['decision_id', 'leg_id']).any())
r = rows.merge(fr[['decision_id', 'leg_id', 'y_frozen24', 'censored', 'frozen_ok', 't_src']].rename(columns={'t_src': 't_src_fr'}),
               on=['decision_id', 'leg_id'], how='left', validate='1:1')
o['frozen_t_src_matches'] = bool((r.t_src == r.t_src_fr).all())
o['frozen_missing'] = int(r.y_frozen24.isna().sum())
o['frozen_ok_all'] = bool(r.frozen_ok.all())
for p in ['train', 'test']:
    m = r.period == p
    o[f'prev_{p}'] = {t: float(np.average(r.loc[m, t], weights=r.loc[m, 'w'])) for t in ['y24', 'y_frozen24']}
    o[f'censored_{p}'] = int(r.loc[m, 'censored'].sum())
o['period_t_src_range'] = {p: [str(pd.to_datetime(g.t_src.min(), unit='ms')), str(pd.to_datetime(g.t_src.max(), unit='ms'))] for p, g in r.groupby('period')}
o['period_start_range'] = {p: [str(pd.to_datetime(g.start_ms.min(), unit='ms')), str(pd.to_datetime(g.start_ms.max(), unit='ms'))] for p, g in r.groupby('period')}
# train/test trader overlap (the paper's split is by period, not by trader)
o['traders_in_both_periods'] = int(len(set(r.trader[r.period == 'train']) & set(r.trader[r.period == 'test'])))
# decisions of training-quarter episodes that fall in the test quarter (market rows shared across periods)
tr = r[r.period == 'train']
o['train_rows_with_t_src_in_Q4'] = int((tr.t_src >= pd.Timestamp('2024-10-01').value // 10**6).sum())
te = r[r.period == 'test']
o['test_rows_with_t_src_before_Q4'] = int((te.t_src < pd.Timestamp('2024-10-01').value // 10**6).sum())

# time split overlap
SEP = pd.Timestamp('2024-09-01').value // 10**6
early, late = tr[tr.start_ms < SEP], tr[tr.start_ms >= SEP]
dday = lambda s: (s // 86_400_000)
fit_days = set(dday(early.t_src))
o['timesplit_fit_rows_with_decision_in_September'] = int((early.t_src >= SEP).sum())
o['timesplit_sept_rows_on_a_day_also_in_fit_rows'] = float(np.isin(dday(late.t_src), list(fit_days)).mean())
o['timesplit_sept_rows'] = int(len(late))

# range shift spot check
mf = pd.read_parquet(f'{M128}/work/market_features.parquet')
rs = {}
for c in ['settled_funding_std_30d', 'log_slope_90d', 'close_1m', 'eth_btc_correlation_30d', 'parkinson_vol_24h']:
    if f'm_{c}' not in mf:
        continue
    x = mf[f'm_{c}'].to_numpy(float)
    lo, hi = np.nanpercentile(x[(rows.period == 'train').to_numpy()], [0.5, 99.5])
    v = x[(rows.period == 'test').to_numpy()]
    rs[c] = float(np.mean((v < lo) | (v > hi)))
o['range_shift_spot'] = rs
json.dump(o, open(f'{V}/v_misc.json', 'w'), indent=1, default=str)
print(json.dumps(o, indent=1, default=str))
