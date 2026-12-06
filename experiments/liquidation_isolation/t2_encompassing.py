"""Test 2: forecast encompassing on the test rows.

Logistic y24 ~ 1 + logit(calibrated first-passage) + logit(model), weighted by the trader-cap weights, on all test rows
and on the in-band rows. If the first-passage score encompasses the model, the model coefficient is 0. Coefficient CIs:
the regression refitted on each of the 200 whole-trader bootstrap draws (seed 0). Out-of-sample value: 2-fold
cross-fitting by trader (half the test traders fit, the other half scored, and back), repeated for 5 random trader
splits; per-row out-of-fold losses are averaged over the splits and the paired difference is bootstrapped by trader.
Robustness: the baseline replaced by a restricted cubic spline (5 knots) in the unfloored logit of the first-passage
probability, so the model must add to any smooth function of the formula, not only to a straight line in its logit.
Also: the reverse direction (does the formula add to the recalibrated model?) and the Brier skill of the recalibrated
model over the recalibrated formula (is the in-band probability gap a calibration problem?).
Writes results/t2_encompassing.csv.
"""
import time

import numpy as np
import pandas as pd
from scipy.special import expit, logit

from iso_common import (BAND, FP, R, SCORES, SRCW, boot_counts, ci, load_rows, logit_fit, logit_p_unfloored, rcs_basis,
                        wquantile)

t0 = time.time()
rows = load_rows()
te = rows[rows.period == 'test'].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
y, w = te.y24.to_numpy(float), te.w.to_numpy(float)
trader = te.trader.to_numpy()
counts, code = boot_counts(trader)
Wm = counts[:, code] * w
pa = te.p_arith.to_numpy()
band = (pa >= BAND[0]) & (pa <= BAND[1])
lg = lambda p: logit(np.clip(p, 1e-6, 1 - 1e-6))
x_f = lg(pt[SCORES[FP]].to_numpy())
x_u = logit_p_unfloored(te)
MODELS = ['A logistic', 'A HGB', 'A+S HGB', 'A+S+T logistic', 'A+S+T HGB']
SPLITS = 5


def losses(p, yy):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(yy * np.log(p) + (1 - yy) * np.log(1 - p)), (p - yy) ** 2


out = []
for sub, mask in (('all', np.ones(len(te), bool)), ('in_band', band)):
    yy, ww, tr = y[mask], w[mask], trader[mask]
    Ws = Wm[:, mask]
    knots = wquantile(x_u[mask], ww, [0.05, 0.275, 0.5, 0.725, 0.95])
    one = np.ones(mask.sum())
    designs_base = {'linear': np.column_stack([one, x_f[mask]]), 'spline': np.column_stack([one, rcs_basis(x_u[mask], knots)])}
    # out-of-fold predictions of the baselines (shared by all models)
    uniq = np.unique(tr)
    fold_sets = []
    for s in range(SPLITS):
        f = np.random.default_rng(100 + s).integers(0, 2, len(uniq))
        fold_sets.append(f[np.searchsorted(uniq, tr)])

    def oof(X):
        ll, br = np.zeros(len(yy)), np.zeros(len(yy))
        for fold in fold_sets:
            p = np.empty(len(yy))
            for k in (0, 1):
                fit, sc = fold != k, fold == k
                beta = logit_fit(X[fit], yy[fit], ww[fit])
                p[sc] = expit(X[sc] @ beta)
            l_, b_ = losses(p, yy)
            ll += l_ / len(fold_sets)
            br += b_ / len(fold_sets)
        return ll, br

    base_oof = {k: oof(X) for k, X in designs_base.items()}
    raw_formula = losses(pt[SCORES[FP]].to_numpy()[mask], yy)
    for name in MODELS:
        xm = lg(pt[SCORES[name]].to_numpy()[mask])
        X1 = np.column_stack([one, x_f[mask], xm])
        beta = np.array([logit_fit(X1, yy, Ws[d]) for d in range(len(Ws))])
        r = dict(subset=sub, model=name, rows=int(mask.sum()),
                 beta_model=float(beta[0, 2]), beta_model_lo=ci(beta[1:, 2])[0], beta_model_hi=ci(beta[1:, 2])[1],
                 beta_formula=float(beta[0, 1]), beta_formula_lo=ci(beta[1:, 1])[0], beta_formula_hi=ci(beta[1:, 1])[1],
                 share_draws_beta_model_le_0=float(np.mean(beta[1:, 2] <= 0)))
        # spline baseline + model coefficient
        X2 = np.column_stack([designs_base['spline'], xm])
        b2 = np.array([logit_fit(X2, yy, Ws[d]) for d in range(len(Ws))])
        r.update(beta_model_spline=float(b2[0, -1]), beta_model_spline_lo=ci(b2[1:, -1])[0], beta_model_spline_hi=ci(b2[1:, -1])[1])
        # out-of-fold gains
        aug = {'linear': oof(X1), 'spline': oof(X2)}
        model_only = oof(np.column_stack([one, xm]))
        raw_model = losses(pt[SCORES[name]].to_numpy()[mask], yy)
        for k in ('linear', 'spline'):
            dll = (Ws @ (base_oof[k][0] - aug[k][0])) / Ws.sum(1)           # positive: the model lowers log loss
            ll_base = (Ws @ base_oof[k][0]) / Ws.sum(1)
            sk = 1 - (Ws @ aug[k][1]) / (Ws @ base_oof[k][1])
            r.update({f'oof_ll_gain_{k}': float(dll[0]), f'oof_ll_gain_{k}_lo': ci(dll[1:])[0], f'oof_ll_gain_{k}_hi': ci(dll[1:])[1],
                      f'oof_ll_gain_rel_{k}': float(dll[0] / ll_base[0]), f'oof_ll_gain_rel_{k}_lo': ci(dll[1:] / ll_base[1:])[0],
                      f'oof_ll_gain_rel_{k}_hi': ci(dll[1:] / ll_base[1:])[1],
                      f'oof_brier_skill_{k}': float(sk[0]), f'oof_brier_skill_{k}_lo': ci(sk[1:])[0], f'oof_brier_skill_{k}_hi': ci(sk[1:])[1],
                      f'oof_ll_base_{k}': float(ll_base[0])})
        # reverse: does the formula add to the recalibrated model?
        dll = (Ws @ (model_only[0] - aug['linear'][0])) / Ws.sum(1)
        r.update(oof_ll_gain_formula_over_model=float(dll[0]), oof_ll_gain_formula_over_model_lo=ci(dll[1:])[0],
                 oof_ll_gain_formula_over_model_hi=ci(dll[1:])[1])
        # recalibrated model vs recalibrated formula (both cross-fitted on the test traders)
        sk = 1 - (Ws @ model_only[1]) / (Ws @ base_oof['linear'][1])
        dll = (Ws @ (base_oof['linear'][0] - model_only[0])) / Ws.sum(1)
        r.update(recal_model_brier_skill=float(sk[0]), recal_model_brier_skill_lo=ci(sk[1:])[0], recal_model_brier_skill_hi=ci(sk[1:])[1],
                 recal_model_ll_gain=float(dll[0]), recal_model_ll_gain_lo=ci(dll[1:])[0], recal_model_ll_gain_hi=ci(dll[1:])[1])
        # as-shipped (no recalibration) for reference
        sk = 1 - (Ws @ raw_model[1]) / (Ws @ raw_formula[1])
        dll = (Ws @ (raw_formula[0] - raw_model[0])) / Ws.sum(1)
        r.update(asis_brier_skill=float(sk[0]), asis_brier_skill_lo=ci(sk[1:])[0], asis_brier_skill_hi=ci(sk[1:])[1],
                 asis_ll_gain=float(dll[0]), asis_ll_gain_lo=ci(dll[1:])[0], asis_ll_gain_hi=ci(dll[1:])[1])
        # calibration of the model on these rows: slope and intercept of y on logit(model)
        bc = logit_fit(np.column_stack([one, xm]), yy, ww)
        r.update(model_logit_intercept=float(bc[0]), model_logit_slope=float(bc[1]),
                 mean_pred_model=float(np.average(pt[SCORES[name]].to_numpy()[mask], weights=ww)),
                 mean_pred_formula=float(np.average(pt[SCORES[FP]].to_numpy()[mask], weights=ww)),
                 base_rate=float(np.average(yy, weights=ww)))
        out.append(r)
        print(sub, name, f'beta_m {r["beta_model"]:.3f} [{r["beta_model_lo"]:.3f}, {r["beta_model_hi"]:.3f}]',
              f'oof ll gain {r["oof_ll_gain_linear"]:.5f} [{r["oof_ll_gain_linear_lo"]:.5f}, {r["oof_ll_gain_linear_hi"]:.5f}]',
              f'recal skill {r["recal_model_brier_skill"]:.4f} [{r["recal_model_brier_skill_lo"]:.4f}, {r["recal_model_brier_skill_hi"]:.4f}]',
              f'{time.time() - t0:.0f}s', flush=True)
    # calibration of the formula on these rows
    bc = logit_fit(designs_base['linear'], yy, ww)
    out.append(dict(subset=sub, model='first-passage (calibrated), reference', rows=int(mask.sum()), model_logit_intercept=float(bc[0]),
                    model_logit_slope=float(bc[1]), mean_pred_formula=float(np.average(pt[SCORES[FP]].to_numpy()[mask], weights=ww)),
                    base_rate=float(np.average(yy, weights=ww)), oof_ll_base_linear=float((ww @ base_oof['linear'][0]) / ww.sum()),
                    oof_ll_base_spline=float((ww @ base_oof['spline'][0]) / ww.sum())))
df = pd.DataFrame(out)
df.to_csv(f'{R}/t2_encompassing.csv', index=False)
pd.set_option('display.width', 250)
print(df.T.to_string())
print(f'total {time.time() - t0:.0f}s')
