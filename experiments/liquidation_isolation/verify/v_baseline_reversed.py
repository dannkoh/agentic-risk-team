"""Verifier: the volatility-corrected formula (FP+vol logistic) in the reversed split (train Oct-Dec, evaluate Jul-Sep
episodes ending by 30 September), evaluated with the builder's Evaluator (same bins, same 200 trader draws as t6) so the
numbers sit next to t6_reversed.csv. Writes verify/results/v_baseline_reversed.json."""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from iso_common import Evaluator, Fitter, ci, load_rows, transform  # noqa: E402

rows = load_rows()
F = transform(rows)
tr_idx = np.flatnonzero((rows.period == 'test').to_numpy())
ev_idx = np.flatnonzero(((rows.period == 'train') & rows.embargo_ok).to_numpy())
ev = Evaluator(rows.iloc[ev_idx].reset_index(drop=True))
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
Y = rows.y24.to_numpy(float)
cal, _, _ = fitter.lr(F, ['logit_p_arith'], Y, ev_idx)
fpv, fitted, inf = fitter.lr(F, ['logit_p_arith', 'log_sigma_day'], Y, ev_idx)
r_f = ev(ev.fp, cal)
r_v = ev(fpv)
out = dict(fit=inf, coef_std=fitted['model'].coef_[0].tolist())
for q in ('auroc_band', 'within_band10'):
    out[q] = dict(formula=[float(r_f[q][0])] + list(ci(r_f[q][1:])), fp_vol=[float(r_v[q][0])] + list(ci(r_v[q][1:])),
                  fp_vol_minus_formula=[float((r_v[q] - r_f[q])[0])] + list(ci((r_v[q] - r_f[q])[1:])))
sk = 1 - r_v['brier_band'] / r_f['brier_band']
out['brier_skill_band_vs_formula'] = [float(sk[0])] + list(ci(sk[1:]))
print(json.dumps(out, indent=1))
json.dump(out, open(f'{HERE}/results/v_baseline_reversed.json', 'w'), indent=1, default=float)
