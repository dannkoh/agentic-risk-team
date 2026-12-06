"""Collect the fits of fit8.py, fix the shrinkage pseudo-count m on the selection blocks and write the final model bundle.

m is chosen once, for the model the risk team uses (the tree gate: trees on A+S+T for y24), by its pooled log loss on the
three 2024 blocks, and is then used for every A+S+T model, so that all gates read the same trader history. Nothing from
the development half-year is used here.

Writes, in $T8_WORK/hz_final/:
  models_final.pkl        HazardModel bundle: models[(target, inputs, model)] for A, A+S, A+S+T (chosen m), arith_cal
  episode_traits.parquet  the trader history table with the rates shrunk at the chosen m (read by the replays)
and in $T8_WORK: preds_dev<TAG>.parquet (every model's development-half-year predictions with labels and weights),
selection<TAG>.csv, blocks<TAG>.csv.
Usage: python -B assemble8.py [smoke]
"""
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, f'{EXP}/liquidation_hazard')
sys.path.insert(0, HERE)
from hazard_model import SETS  # noqa: E402
import shrink  # noqa: E402

SMOKE = 'smoke' in sys.argv[1:]
TAG = '_smoke' if SMOKE else ''
HZ_WORK, FROZEN_ALL, W = os.environ['HZ_WORK'], os.environ['FROZEN_ALL'], os.environ['T8_WORK']
TARGETS, MODELS = ['y24', 'y_frozen24', 'y_half'], ['hgb', 'logistic']
OUT = f'{W}/hz_final{TAG}'
os.makedirs(OUT, exist_ok=True)

fits = {(t, m): pickle.load(open(f'{W}/fit_{t}_{m}{TAG}.pkl', 'rb')) for t in TARGETS for m in MODELS}
choices = pd.DataFrame([c for f in fits.values() for c in f['choices']])
blocks = pd.DataFrame([r for f in fits.values() for r in f['block_table']])
choices.to_csv(f'{W}/selection{TAG}.csv', index=False)
blocks.to_csv(f'{W}/blocks{TAG}.csv', index=False)
g = choices[(choices.target == 'y24') & (choices.model == 'hgb') & (choices.inputs == 'A+S+T')]
M = int(g.loc[g.pooled_val_loss.idxmin(), 'm'])
print('pooled block log loss of the tree gate by m:', dict(zip(g.m, g.pooled_val_loss.round(6))), '-> m =', M, flush=True)

models = {}
for (t, mname), f in fits.items():
    for (tt, sname, mm, m), obj in f['models'].items():
        if sname == 'arith_cal' or (sname in ('A', 'A+S') and m == 0) or (sname == 'A+S+T' and m == M):
            models[(tt, sname, mm)] = obj
need = [(t, s, m) for t in TARGETS for s in SETS for m in MODELS] + [(t, 'arith_cal', 'logistic') for t in TARGETS]
assert set(need) <= set(models), sorted(set(need) - set(models))
f0 = fits[('y24', 'hgb')]
pickle.dump(dict(models=models, sets=SETS, targets=TARGETS, shrink_m=M, smoke=SMOKE,
                 train_start_ms=int(pd.Timestamp('2021-01-01', tz='UTC').timestamp() * 1000), train_rows=f0['final_rows'],
                 test_rows=f0['test_rows'], train_weight=f0['final_weight'], split_ms=f0['split'], blocks=f0['blocks'],
                 choices=choices.to_dict('records')), open(f'{OUT}/models_final.pkl', 'wb'))
tr = pd.read_parquet(f'{HZ_WORK}/episode_traits.parquet')
shrink.apply(tr, M).to_parquet(f'{OUT}/episode_traits.parquet')

cols = ['decision_id', 'leg_id', 'account', 'trader', 'episode', 'start_ms', 't_dec', 'w', 'y24', 'y_half', 'p_arith', 't_n_prev',
        'lev', 'period']
rows = pd.read_parquet(f'{HZ_WORK}/rows.parquet', columns=cols)
rows = rows[rows.period == 'test'].drop(columns='period')
fr = pd.read_parquet(f'{FROZEN_ALL}/frozen_labels.parquet', columns=['decision_id', 'leg_id', 'y_frozen24'])
rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
if SMOKE:
    rows = rows[rows.trader % 10 == 0]
rows = rows.reset_index(drop=True)
for (t, mname), f in fits.items():
    p = f['preds']
    assert (p.decision_id.to_numpy() == rows.decision_id.to_numpy()).all() and (p.leg_id.to_numpy() == rows.leg_id.to_numpy()).all()
    for c in p.columns[2:]:
        rows[f'p|{t}|{c}|{mname}' if c != 'arith_cal' else f'p|{t}|arith_cal|m0|logistic'] = p[c].to_numpy()
rows.attrs['shrink_m'] = M
rows.to_parquet(f'{W}/preds_dev{TAG}.parquet')
print(f'bundle {OUT}/models_final.pkl: {len(models)} models; development-half-year predictions: {len(rows):,} rows, '
      f'{sum(c.startswith("p|") for c in rows.columns)} prediction columns', flush=True)
