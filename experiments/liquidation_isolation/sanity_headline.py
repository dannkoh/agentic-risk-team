"""Sanity checks first: reproduce the liquidation-hazard headline (all rows and in band) from the stored test
predictions with this folder's own metric code and the same 200-draw whole-trader bootstrap (seed 0), check that the
pooled within-stratum AUROC reduces to the ordinary one, and refit the y24 models with the copied fitting procedure to
confirm the refits used by the placebo / null / reversed tests reproduce the stored predictions.

Writes results/sanity.json and work/refit_forward.parquet (this folder's refits of the forward-split y24 models).
"""
import json
import time

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from iso_common import (BAND, FP, MINUTE, R, SCORES, SETS, SRCW, W, Fitter, auc_strata, boot_counts, brier_draws, ci,
                        first_passage_rank, load_rows, logloss_draws, transform)

t0 = time.time()
rows = load_rows()
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
te_idx = np.flatnonzero((rows.period == 'test').to_numpy())
tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
te = rows.iloc[te_idx]
out = dict(alignment=dict(decision_id=bool((te.decision_id.to_numpy() == pt.decision_id.to_numpy()).all()),
                          w=bool((te.w.to_numpy() == pt.w.to_numpy()).all()), y24=bool((te.y24.to_numpy() == pt.y24.to_numpy()).all())))
y = te.y24.to_numpy(float)
w = te.w.to_numpy(float)
counts, code = boot_counts(te.trader.to_numpy())
Wm = counts[:, code] * w
p_arith = te.p_arith.to_numpy()
band = (p_arith >= BAND[0]) & (p_arith <= BAND[1])
out['test_rows'] = int(len(te))
out['test_traders'] = int(counts.shape[1])
out['prevalence_w'] = float(np.average(y, weights=w))
out['in_band_rows'] = int(band.sum())
out['in_band_share_rows'] = float(band.mean())
out['in_band_share_w'] = float(w[band].sum() / w.sum())
out['in_band_prevalence_w'] = float(np.average(y[band], weights=w[band]))
out['in_band_positive_rows'] = int(y[band].sum())
out['in_band_positive_weight'] = float((w * y)[band].sum())
out['in_band_share_of_positive_weight'] = float((w * y)[band].sum() / (w * y).sum())
out['in_band_traders'] = int(te.trader[band].nunique())

res = {}
for sub, m in (('all', np.ones(len(te), bool)), ('in_band', band)):
    Ws = Wm[:, m]
    for name, col in SCORES.items():
        p = pt[col].to_numpy()[m]
        a = auc_strata(p, y[m], Ws)
        b = brier_draws(p, y[m], Ws)
        ll = logloss_draws(p, y[m], Ws)
        res[(sub, name)] = (a, b, ll)
    res[(sub, 'formula rank -dist/sigma')] = (auc_strata(first_passage_rank(te)[m], y[m], Ws), None, None)
tab = {}
for (sub, name), (a, b, ll) in res.items():
    r = dict(auroc=[float(a[0]), *ci(a[1:])])
    if b is not None:
        r.update(brier=[float(b[0]), *ci(b[1:])], logloss=[float(ll[0]), *ci(ll[1:])])
    tab[f'{sub}|{name}'] = r
for sub in ('all', 'in_band'):
    a_m, b_m = res[(sub, 'A+S+T HGB')][:2]
    a_f, b_f = res[(sub, FP)][:2]
    sk = 1 - b_m / b_f
    tab[f'{sub}|A+S+T HGB - first-passage'] = dict(d_auroc=[float(a_m[0] - a_f[0]), *ci(a_m[1:] - a_f[1:])],
                                                   brier_skill=[float(sk[0]), *ci(sk[1:])])
    a_a, b_a = res[(sub, 'A HGB')][:2]
    sk = 1 - b_m / b_a
    tab[f'{sub}|A+S+T HGB - A HGB'] = dict(d_auroc=[float(a_m[0] - a_a[0]), *ci(a_m[1:] - a_a[1:])], brier_skill=[float(sk[0]), *ci(sk[1:])])
out['reproduced'] = tab

# the pooled within-stratum AUROC with a single stratum equals the ordinary weighted AUROC (independent pairwise check
# on a 3,000-row subsample)
rng = np.random.default_rng(1)
sub = rng.choice(len(te), 3000, replace=False)
pp, yy, ww = pt['p_y24_A+S+T_hgb'].to_numpy()[sub], y[sub], w[sub]
P, N = yy > 0, yy == 0
diff = pp[P][:, None] - pp[N][None, :]
brute = ((ww[P][:, None] * ww[N][None, :]) * ((diff > 0) + 0.5 * (diff == 0))).sum() / (ww[P].sum() * ww[N].sum())
out['auc_check_bruteforce_vs_function'] = [float(brute), float(auc_strata(pp, yy, ww[None, :])[0])]
st = rng.integers(0, 4, len(sub))
num = den = 0.0
for s in range(4):
    q = st == s
    Pq, Nq = q & P, q & N
    dq = pp[Pq][:, None] - pp[Nq][None, :]
    num += ((ww[Pq][:, None] * ww[Nq][None, :]) * ((dq > 0) + 0.5 * (dq == 0))).sum()
    den += ww[Pq].sum() * ww[Nq].sum()
out['auc_strata_check_bruteforce_vs_function'] = [float(num / den), float(auc_strata(pp, yy, ww[None, :], st)[0])]
# the calibrated first-passage probability orders rows as -dist/sigma wherever p_arith is not floored
nf = p_arith > 1e-6
out['spearman_calibrated_vs_minus_dist_sigma_unfloored'] = float(spearmanr(pt[SCORES[FP]].to_numpy()[nf], -te.dist_sigma.to_numpy()[nf]).statistic)
out['rows_p_arith_at_floor_share_w'] = float(np.average(~nf, weights=w))
# same-minute account-state leak (verification 8.3): rows whose own liquidation falls in the decision minute
same = ((te.y24 > 0) & (((te.t_liq // MINUTE) + 1) * MINUTE == te.t_dec)).to_numpy()
out['same_minute_leak_rows_test'] = int(same.sum())
out['same_minute_leak_rows_in_band'] = int((same & band).sum())

# refits with the copied procedure (OMP_NUM_THREADS=2) against the stored predictions
F = transform(rows)
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
Y = rows.y24.to_numpy(float)
ref = pd.DataFrame(dict(decision_id=te.decision_id.to_numpy()))
fits = {}
p, _, info = fitter.lr(F, ['logit_p_arith'], Y, te_idx)
ref['first-passage (calibrated)'] = p
fits['first-passage (calibrated)'] = info
for sname in SETS:
    p, _, info = fitter.lr(F, SETS[sname], Y, te_idx)
    ref[f'{sname} logistic'] = p
    fits[f'{sname} logistic'] = info
    p, _, info = fitter.hgb(F, SETS[sname], Y, te_idx)
    ref[f'{sname} HGB'] = p
    fits[f'{sname} HGB'] = info
    print(sname, 'refit', f'{time.time() - t0:.0f}s', flush=True)
ref.to_parquet(f'{W}/refit_forward.parquet')
rc = {}
for name, col in SCORES.items():
    a_ref = auc_strata(ref[name].to_numpy()[band], y[band], w[band][None, :])[0]
    a_st = auc_strata(pt[col].to_numpy()[band], y[band], w[band][None, :])[0]
    rc[name] = dict(max_abs_diff=float(np.abs(ref[name].to_numpy() - pt[col].to_numpy()).max()),
                    auroc_all_refit=float(auc_strata(ref[name].to_numpy(), y, w[None, :])[0]),
                    auroc_in_band_refit=float(a_ref), auroc_in_band_stored=float(a_st), fit=fits[name])
out['refit_vs_stored'] = rc
json.dump(out, open(f'{R}/sanity.json', 'w'), indent=1, default=float)
print(json.dumps(out, indent=1, default=float))
print(f'total {time.time() - t0:.0f}s')
