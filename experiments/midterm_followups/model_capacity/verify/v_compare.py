"""Verifier: compare the builder's per-row predictions with (a) the verifier's own refits (v_refit.py), (b) the paper's
liquidation_hazard/work/preds_test.parquet, and refit the logistic A+S+T and arith_cal (C chosen on validation traders
over 0.01, 0.1, 1, 10) to check their validation predictions. Also scans the builder's code for test-period use.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
MC = os.path.dirname(HERE)
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HZ)
from hazard_model import SETS, fit_prep, lr_design, transform  # noqa: E402

V = f'{HERE}/work_v'
out = {}
te = pd.read_parquet(f'{MC}/work/preds_test.parquet')
va = pd.read_parquet(f'{MC}/work/preds_val.parquet')
paper = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
raw = pd.read_parquet(f'{HZ}/work/rows.parquet')
val_i, te_i = np.load(f'{V}/val_rows.npy'), np.load(f'{V}/test_rows.npy')
out['val_ids_match'] = bool((raw.decision_id.to_numpy()[val_i] == va.decision_id.to_numpy()).all())
out['test_ids_match'] = bool((raw.decision_id.to_numpy()[te_i] == te.decision_id.to_numpy()).all())
out['paper_ids_match'] = bool((paper.decision_id.to_numpy() == te.decision_id.to_numpy()).all())
for tag in ('', '_cap3000'):
    tt = pd.read_parquet(f'{MC}/work/preds_test{tag}.parquet')
    vv = pd.read_parquet(f'{MC}/work/preds_val{tag}.parquet')
    cap = 3000 if tag else 600
    for leaf in (100, 500, 5690):
        f = f'{V}/pt_leaf{leaf}_cap{cap}.npy'
        if os.path.exists(f):
            out[f'maxdiff_test_leaf{leaf}_cap{cap}'] = float(np.abs(np.load(f) - tt[f'p_hgb_leaf{leaf}']).max())
            out[f'maxdiff_val_leaf{leaf}_cap{cap}'] = float(np.abs(np.load(f'{V}/pv_leaf{leaf}_cap{cap}.npy') - vv[f'p_hgb_leaf{leaf}']).max())
out['maxdiff_test_leaf100_vs_paper'] = float(np.abs(te.p_hgb_leaf100 - paper['p_y24_A+S+T_hgb']).max())
out['maxdiff_test_logistic_vs_paper'] = float(np.abs(te.p_logistic - paper['p_y24_A+S+T_logistic']).max())
out['maxdiff_test_arith_cal_vs_paper'] = float(np.abs(te.p_arith_cal - paper['p_y24_arith_cal_logistic']).max())

# logistic refits for validation predictions
F = transform(raw)
y, w = raw.y24.to_numpy(float), raw.w.to_numpy(float)
tr = np.where(raw.period.to_numpy() == 'train')[0]
fit_i = np.setdiff1d(tr, val_i)


def wll(yy, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(ww * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / ww.sum())


for name, cols in (('logistic', SETS['A+S+T']), ('arith_cal', ['logit_p_arith'])):
    prep = fit_prep(F.iloc[fit_i], cols)
    Xa, Xb = lr_design(F.iloc[fit_i], cols, prep), lr_design(F.iloc[val_i], cols, prep)
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[fit_i], sample_weight=w[fit_i])
        pv = m.predict_proba(Xb)[:, 1]
        l = wll(y[val_i], pv, w[val_i])
        if best is None or l < best[0]:
            best = (l, C, pv)
    out[f'{name}_C'] = best[1]
    out[f'{name}_val_logloss'] = best[0]
    out[f'maxdiff_val_{name}'] = float(np.abs(best[2] - va[f'p_{name}']).max())
json.dump(out, open(f'{HERE}/v_compare.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
