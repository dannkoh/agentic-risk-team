"""Test 5: synthetic null where the formula is true by construction.

For every row (train and test) draw y_null ~ Bernoulli(q), q = the calibrated first-passage probability (the one-variable
logistic on logit p_arith fitted on the real training labels, exactly the hazard experiment's calibrated score). Under
this null no feature carries information about y_null beyond p_arith, and q is the best possible score. Refit the
calibrated score, A (logistic and HGB), A+S HGB and A+S+T HGB on the training rows' y_null with the hazard settings and
evaluate on the test rows' y_null exactly as the real labels are evaluated: in-band AUROC and Brier skill against q,
within-bin AUROC (10 in-band bins, 20 all-row bins), the mirror band, the encompassing coefficient in band, in-band
capture at 10% / 20%. Any gain over q here is an artefact of the procedure. Five seeds.
Writes results/t5_null.csv.
"""
import time

import numpy as np
import pandas as pd
from scipy.special import logit

from iso_common import R, SETS, Evaluator, Fitter, ci, load_rows, logit_fit, transform

t0 = time.time()
rows = load_rows()
F = transform(rows)
tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
te_idx = np.flatnonzero((rows.period == 'test').to_numpy())
all_idx = np.arange(len(rows))
te = rows.iloc[te_idx].reset_index(drop=True)
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
q_all, _, _ = fitter.lr(F, ['logit_p_arith'], rows.y24.to_numpy(float), all_idx)     # the calibrated score, every row
q_te = q_all[te_idx]
lg = lambda p: logit(np.clip(p, 1e-6, 1 - 1e-6))
out = []
for seed in range(5):
    y_null = (np.random.default_rng(500 + seed).random(len(rows)) < q_all).astype(float)
    ev = Evaluator(te, y=y_null[te_idx])
    scores = {'true probability q (first-passage)': (ev.fp, q_te)}
    p, _, _ = fitter.lr(F, ['logit_p_arith'], y_null, te_idx)
    scores['first-passage recalibrated on y_null'] = (ev.fp, p)
    p, _, _ = fitter.lr(F, SETS['A'], y_null, te_idx)
    scores['A logistic'] = (p, p)
    for s in ('A', 'A+S', 'A+S+T'):
        p, _, inf = fitter.hgb(F, SETS[s], y_null, te_idx)
        scores[f'{s} HGB'] = (p, p)
    res = {k: ev(s, p, mirror=k.endswith('HGB') or k == 'A logistic', capture=True) for k, (s, p) in scores.items()}
    ref = res['true probability q (first-passage)']
    b = ev.band
    yb, Wb = ev.y[b], ev.Wm[:, b]
    for k, r in res.items():
        o = dict(seed=seed, score=k, prevalence_test=float(np.average(ev.y, weights=ev.w)),
                 prevalence_band=float(np.average(yb, weights=ev.w[b])), positive_rows_band=int(yb.sum()))
        for qn in ('auroc_all', 'auroc_band', 'within_band10', 'within20', 'capture10', 'capture20'):
            a = r[qn]
            d = a - ref[qn]
            o[qn], o[f'{qn}_lo'], o[f'{qn}_hi'] = float(a[0]), *ci(a[1:])
            o[f'{qn}_minus_q'], o[f'{qn}_minus_q_lo'], o[f'{qn}_minus_q_hi'] = float(d[0]), *ci(d[1:])
        sk = 1 - r['brier_band'] / ref['brier_band']
        o['brier_skill_band'], o['brier_skill_band_lo'], o['brier_skill_band_hi'] = float(sk[0]), *ci(sk[1:])
        if 'mirror_self' in r:
            d = r['mirror_self'] - r['mirror_formula']
            o['mirror_model_minus_formula'], o['mirror_lo'], o['mirror_hi'] = float(d[0]), *ci(d[1:])
        if k not in ('true probability q (first-passage)', 'first-passage recalibrated on y_null'):
            X = np.column_stack([np.ones(b.sum()), lg(q_te[b]), lg(scores[k][1][b])])
            beta = np.array([logit_fit(X, yb, Wb[d_]) for d_ in range(len(Wb))])
            o['beta_model_band'], o['beta_model_band_lo'], o['beta_model_band_hi'] = float(beta[0, 2]), *ci(beta[1:, 2])
        out.append(o)
    print('seed', seed, {k: round(float(r['within_band10'][0] - ref['within_band10'][0]), 4) for k, r in res.items()},
          f'{time.time() - t0:.0f}s', flush=True)
df = pd.DataFrame(out)
df.to_csv(f'{R}/t5_null.csv', index=False)
pd.set_option('display.width', 250)
print(df[['seed', 'score', 'positive_rows_band', 'auroc_band', 'auroc_band_minus_q', 'auroc_band_minus_q_lo', 'auroc_band_minus_q_hi',
          'within_band10', 'within_band10_minus_q', 'within_band10_minus_q_lo', 'within_band10_minus_q_hi', 'brier_skill_band',
          'mirror_model_minus_formula', 'beta_model_band', 'beta_model_band_lo', 'beta_model_band_hi', 'capture10_minus_q']].round(4).to_string())
print(f'total {time.time() - t0:.0f}s')
