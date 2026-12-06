"""Verifier: independent recomputation of the isolation experiment's headline numbers (own code; no iso_common functions).

Recomputes from ../../liquidation_hazard/work (read only):
  V1  the hazard headline (all-row and in-band AUROC, Brier skill) with sklearn's weighted roc_auc_score;
  V2  the within-bin AUROC in band (10 equal-weight bins of the formula, own binning, own pooling by per-bin sklearn AUROC
      x P_s N_s), checked against a brute-force pair sum on a subsample; own trader bootstrap (seed 2026) and calendar-day
      bootstrap; sensitivity to the number of bins (5, 10, 20, 40) and to row-count instead of weight bins;
  V3  the reverse stratification (10 bins of the full model's score in band);
  V4  the in-band encompassing coefficient (sklearn, effectively unpenalised) and an out-of-fold log-loss gain with a
      different cross-fitting design (5-fold by trader, 5 repeats) and an explicit assertion that no trader is in its own
      fit;
  V5  the mirror band;
  V6  attribution of the within-bin gain: A HGB / A+S HGB / A+S+T HGB over the formula, and single A inputs ranked inside
      the formula's in-band bins (which inputs of the formula itself carry the residual).
Writes verify/results/v_core.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

SRCW = REPO_ROOT + '/experiments/liquidation_hazard/work'
OUT = REPO_ROOT + '/experiments/liquidation_isolation/verify/results'
rows = pd.read_parquet(f'{SRCW}/rows.parquet')
te = rows[rows.period == 'test'].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
assert (pt.decision_id.to_numpy() == te.decision_id.to_numpy()).all() and (pt.leg_id.to_numpy() == te.leg_id.to_numpy()).all()
y = te.y24.to_numpy(float)
w = te.w.to_numpy(float)
pa = te.p_arith.to_numpy(float)
band = (pa >= 0.01) & (pa <= 0.30)
fp = -te.dist_sigma.to_numpy(float)
cal = pt['p_y24_arith_cal_logistic'].to_numpy()
full = pt['p_y24_A+S+T_hgb'].to_numpy()
M = {'A logistic': pt['p_y24_A_logistic'].to_numpy(), 'A HGB': pt['p_y24_A_hgb'].to_numpy(),
     'A+S HGB': pt['p_y24_A+S_hgb'].to_numpy(), 'A+S+T HGB': full}
res = {}
trader = te.trader.to_numpy()
day = te.t_dec.to_numpy() // 86_400_000

# bootstrap weight matrices (own seeds)
ut, tc = np.unique(trader, return_inverse=True)
rng = np.random.default_rng(2026)
B = 200
Wt = np.vstack([w] + [np.bincount(rng.integers(0, len(ut), len(ut)), minlength=len(ut))[tc] * w for _ in range(B)])
ud, dc = np.unique(day, return_inverse=True)
rng = np.random.default_rng(2027)
Wd = np.vstack([w] + [np.bincount(rng.integers(0, len(ud), len(ud)), minlength=len(ud))[dc] * w for _ in range(B)])


def auc(s, yy, ww):
    if ww.sum() == 0 or (ww * yy).sum() == 0 or (ww * (1 - yy)).sum() == 0:
        return np.nan
    k = ww > 0
    return roc_auc_score(yy[k], s[k], sample_weight=ww[k])


def pooled(s, yy, ww, strata):
    num = den = 0.0
    for b in np.unique(strata):
        m = strata == b
        P, N = (ww[m] * yy[m]).sum(), (ww[m] * (1 - yy[m])).sum()
        if P > 0 and N > 0:
            num += auc(s[m], yy[m], ww[m]) * P * N
            den += P * N
    return num / den


def eqw_bins(x, ww, k):
    """Own convention: bins by cumulative weight BEFORE the row (left edge), rows sorted by x."""
    o = np.argsort(x, kind='mergesort')
    c = np.cumsum(ww[o]) - ww[o]
    b = np.empty(len(x), int)
    b[o] = np.minimum(np.floor(c / ww.sum() * k).astype(int), k - 1)
    return b


def ci(v):
    v = np.asarray(v)[1:]
    v = v[np.isfinite(v)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]


# ---- V1 headline
brier = lambda p, m, ww: float(((p[m] - y[m]) ** 2 * ww[m]).sum() / ww[m].sum())
allm = np.ones(len(te), bool)
res['V1'] = dict(rows=len(te), traders=int(len(ut)), prevalence=float(np.average(y, weights=w)),
                 auroc_cal_all=auc(cal, y, w), auroc_full_all=auc(full, y, w),
                 brier_skill_full_all=1 - brier(full, allm, w) / brier(cal, allm, w),
                 band_rows=int(band.sum()), auroc_fp_band=auc(fp[band], y[band], w[band]),
                 auroc_cal_band=auc(cal[band], y[band], w[band]),
                 **{f'auroc_band {k}': auc(v[band], y[band], w[band]) for k, v in M.items()},
                 brier_skill_full_band=1 - brier(full, band, w) / brier(cal, band, w))
bs = [1 - ((full[band] - y[band]) ** 2 * Wt[d][band]).sum() / ((cal[band] - y[band]) ** 2 * Wt[d][band]).sum() for d in range(B + 1)]
res['V1']['brier_skill_full_band_ci_trader'] = ci(bs)
print('V1', json.dumps(res['V1'], indent=0), flush=True)

# ---- V2 within-bin, in band
yb, fb, wb = y[band], fp[band], w[band]
bins10 = eqw_bins(fb, wb, 10)
r2 = {}
for k_bins in (5, 10, 20, 40):
    bb = eqw_bins(fb, wb, k_bins)
    r2[f'{k_bins} weight bins'] = {name: pooled(s[band], yb, wb, bb) for name, s in [('formula', fp)] + list(M.items())}
bb = np.empty(band.sum(), int)
o = np.argsort(fb, kind='mergesort')
bb[o] = np.minimum(np.arange(band.sum()) * 10 // band.sum(), 9)
r2['10 row-count bins'] = {name: pooled(s[band], yb, wb, bb) for name, s in [('formula', fp)] + list(M.items())}
# brute force on a subsample: pairs only inside a bin
rs = np.random.default_rng(1).choice(band.sum(), 3000, replace=False)
s_, y_, w_, b_ = full[band][rs], yb[rs], wb[rs], bins10[rs]
pos, neg = y_ == 1, y_ == 0
num = den = 0.0
for i in np.flatnonzero(pos):
    j = neg & (b_ == b_[i])
    num += (w_[i] * w_[j] * ((s_[i] > s_[j]) + 0.5 * (s_[i] == s_[j]))).sum()
    den += (w_[i] * w_[j]).sum()
r2['brute_force_subsample_full'] = [float(num / den), float(pooled(s_, y_, w_, b_))]
# bootstrap (own trader draws and day draws) for the 10-bin primary
for lab, Wx in (('trader', Wt), ('day', Wd)):
    a_m = np.array([pooled(full[band], yb, Wx[d][band], bins10) for d in range(B + 1)])
    a_f = np.array([pooled(fp[band], yb, Wx[d][band], bins10) for d in range(B + 1)])
    a_a = np.array([pooled(M['A HGB'][band], yb, Wx[d][band], bins10) for d in range(B + 1)])
    a_s = np.array([pooled(M['A+S HGB'][band], yb, Wx[d][band], bins10) for d in range(B + 1)])
    r2[f'10 bins, {lab} bootstrap'] = dict(full=[float(a_m[0])] + ci(a_m), formula=[float(a_f[0])] + ci(a_f),
                                           full_minus_formula=[float(a_m[0] - a_f[0])] + ci(a_m - a_f),
                                           A_HGB_minus_formula=[float(a_a[0] - a_f[0])] + ci(a_a - a_f),
                                           AS_minus_A=[float(a_s[0] - a_a[0])] + ci(a_s - a_a),
                                           full_minus_AS=[float(a_m[0] - a_s[0])] + ci(a_m - a_s))
    print('V2', lab, r2[f'10 bins, {lab} bootstrap'], flush=True)
res['V2'] = r2
print('V2 bins', {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in r2.items() if 'bins' in k and 'bootstrap' not in k})
print('V2 brute', r2['brute_force_subsample_full'], flush=True)

# ---- V3 reverse stratification (bins of the full model's score in band)
jit = np.random.default_rng(9).random(band.sum()) * 1e-13
mb = eqw_bins(full[band] + jit, wb, 10)
a_f = np.array([pooled(fp[band], yb, Wt[d][band], mb) for d in range(B + 1)])
a_m = np.array([pooled(full[band], yb, Wt[d][band], mb) for d in range(B + 1)])
res['V3'] = dict(formula_in_model_bins=[float(a_f[0])] + ci(a_f), model_in_own_bins=[float(a_m[0])] + ci(a_m),
                 formula_minus_model=[float(a_f[0] - a_m[0])] + ci(a_f - a_m))
print('V3', res['V3'], flush=True)

# ---- V4 encompassing in band
lg = lambda p: logit(np.clip(p, 1e-6, 1 - 1e-6))
Xb = np.column_stack([lg(cal[band]), lg(full[band])])
lr = LogisticRegression(C=1e10, max_iter=5000, tol=1e-10).fit(Xb, yb, sample_weight=wb)
coef = [float(lr.coef_[0][1])]
for d in range(1, 101):
    ww = Wt[d][band]
    k = ww > 0
    coef.append(float(LogisticRegression(C=1e10, max_iter=5000, tol=1e-10).fit(Xb[k], yb[k], sample_weight=ww[k]).coef_[0][1]))
trb = trader[band]
ub = np.unique(trb)


def oof(X, reps=5, folds=5):
    ll = np.zeros(len(yb))
    br = np.zeros(len(yb))
    for r_ in range(reps):
        f = np.random.default_rng(700 + r_).integers(0, folds, len(ub))[np.searchsorted(ub, trb)]
        p = np.empty(len(yb))
        for k in range(folds):
            fit, sc = f != k, f == k
            assert not (set(trb[fit]) & set(trb[sc]))
            m = LogisticRegression(C=1e10, max_iter=5000, tol=1e-10).fit(X[fit], yb[fit], sample_weight=wb[fit])
            p[sc] = m.predict_proba(X[sc])[:, 1]
        p = np.clip(p, 1e-6, 1 - 1e-6)
        ll += -(yb * np.log(p) + (1 - yb) * np.log(1 - p)) / reps
        br += (p - yb) ** 2 / reps
    return ll, br


ll0, br0 = oof(Xb[:, :1])
ll1, br1 = oof(Xb)
llm, brm = oof(Xb[:, 1:])
Wb_ = Wt[:, band]
g = (Wb_ @ (ll0 - ll1)) / Wb_.sum(1)
rel = g / ((Wb_ @ ll0) / Wb_.sum(1))
skm = 1 - (Wb_ @ brm) / (Wb_ @ br0)
g_rev = (Wb_ @ (llm - ll1)) / Wb_.sum(1)
res['V4'] = dict(coef_model=[coef[0]] + ci(coef), oof_ll_gain=[float(g[0])] + ci(g), oof_ll_gain_rel=[float(rel[0])] + ci(rel),
                 recal_brier_skill_model_vs_formula=[float(skm[0])] + ci(skm),
                 formula_added_to_model_ll_gain=[float(g_rev[0])] + ci(g_rev))
print('V4', res['V4'], flush=True)

# ---- V5 mirror band
o = np.argsort(fp, kind='mergesort')
cq = np.empty(len(te))
cq[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
qlo, qhi = cq[band].min(), cq[band].max()
s = full + np.random.default_rng(11).random(len(te)) * 1e-13
o = np.argsort(s, kind='mergesort')
cm = np.empty(len(te))
cm[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
mir = (cm >= qlo) & (cm <= qhi)
am = np.array([auc(full[mir], y[mir], Wt[d][mir]) for d in range(B + 1)])
af = np.array([auc(fp[mir], y[mir], Wt[d][mir]) for d in range(B + 1)])
res['V5'] = dict(q_range=[float(qlo), float(qhi)], rows=int(mir.sum()), overlap_with_band=float((mir & band).sum() / band.sum()),
                 prevalence=float(np.average(y[mir], weights=w[mir])), positive_rows=int(y[mir].sum()),
                 model=[float(am[0])] + ci(am), formula=[float(af[0])] + ci(af), model_minus_formula=[float(am[0] - af[0])] + ci(am - af),
                 formula_band_prevalence=float(np.average(y[band], weights=w[band])),
                 # how wide is the selecting score inside each band: weighted IQR of the calibrated formula prob / model prob
                 cal_prob_range_in_formula_band=[float(np.percentile(cal[band], q)) for q in (5, 50, 95)],
                 model_prob_range_in_mirror_band=[float(np.percentile(full[mir], q)) for q in (5, 50, 95)],
                 model_prob_range_in_formula_band=[float(np.percentile(full[band], q)) for q in (5, 50, 95)],
                 cal_prob_range_in_mirror_band=[float(np.percentile(cal[mir], q)) for q in (5, 50, 95)])
print('V5', res['V5'], flush=True)

# ---- V6 single A inputs inside the formula's in-band bins (signed so that higher = riskier by the stated direction)
single = {'log_sigma_day (higher vol = riskier)': np.log(te.sigma_day.to_numpy(float)),
          '-log_dist (closer = riskier)': -np.log(np.clip(te.dist.to_numpy(float), 1e-6, None)),
          'log_lev': np.log(te.lev.to_numpy(float)), 'hold_rate_day': te.hold_rate_day.to_numpy(float),
          'fee_rate': te.fee_rate.to_numpy(float), '-buffer': -te.buffer.to_numpy(float),
          '-log_C (smaller account)': -np.log(np.clip(te.C.to_numpy(float), 1e-6, None)),
          'order_vs_S': te.order_vs_S.to_numpy(float), 'asset_eth': te.asset_eth.to_numpy(float),
          'is_add': te.is_add.to_numpy(float), '-unreal_ret': -te.unreal_ret.to_numpy(float)}
r6 = {}
for k, v in single.items():
    v = np.nan_to_num(v, nan=np.nanmedian(v))
    a = np.array([pooled(v[band], yb, Wt[d][band], bins10) for d in range(B + 1)])
    r6[k] = [float(a[0])] + ci(a)
res['V6'] = r6
print('V6', json.dumps(r6, indent=0), flush=True)
json.dump(res, open(f'{OUT}/v_core.json', 'w'), indent=1, default=float)
