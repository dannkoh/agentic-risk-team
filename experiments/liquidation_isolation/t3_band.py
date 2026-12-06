"""Test 3: band sensitivity, and the mirror band.

In-band AUROC and Brier skill (as shipped, and after a cross-fitted one-variable recalibration of each score on the
band's own test rows) for the bands p_arith in [0.5%, 50%], [1%, 30%] (pre-registered), [2%, 20%], [5%, 15%], and for
each equal-weight decile of the first-passage score over all test rows (deciles on -dist/sigma, which orders rows as
p_arith and also orders the 27% of weight floored at p_arith = 1e-6).
Mirror band (a contradiction test for restriction of range): for each model, the rows whose weighted quantile of the
MODEL's score lies in the same quantile range that the [1%, 30%] band occupies in the formula's distribution. If the
in-band gain were a symmetric artefact of selecting on one score, the formula would beat the model by a similar margin
in the band selected on the model.
Writes results/t3_band.csv.
"""
import time

import numpy as np
import pandas as pd
from scipy.special import expit, logit

from iso_common import (FP, R, SCORES, SRCW, auc_strata, boot_counts, brier_draws, ci, first_passage_rank, load_rows,
                        logit_fit, weighted_bins)

t0 = time.time()
rows = load_rows()
te = rows[rows.period == 'test'].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
y, w = te.y24.to_numpy(float), te.w.to_numpy(float)
trader = te.trader.to_numpy()
counts, code = boot_counts(trader)
Wm = counts[:, code] * w
pa = te.p_arith.to_numpy()
fp = first_passage_rank(te)
lg = lambda p: logit(np.clip(p, 1e-6, 1 - 1e-6))
MODELS = ['A logistic', 'A HGB', 'A+S HGB', 'A+S+T logistic', 'A+S+T HGB']
P = {k: pt[v].to_numpy() for k, v in SCORES.items()}


def recal_oof_brier(p, mask, splits=5):
    """Per-row Brier of the score after a one-variable logistic recalibration, 2-fold cross-fitted by trader."""
    yy, ww, tr = y[mask], w[mask], trader[mask]
    X = np.column_stack([np.ones(mask.sum()), lg(p[mask])])
    uniq = np.unique(tr)
    br = np.zeros(len(yy))
    for s in range(splits):
        f = np.random.default_rng(100 + s).integers(0, 2, len(uniq))[np.searchsorted(uniq, tr)]
        q = np.empty(len(yy))
        for k in (0, 1):
            beta = logit_fit(X[f != k], yy[f != k], ww[f != k])
            q[f == k] = expit(X[f == k] @ beta)
        br += (q - yy) ** 2 / splits
    return br


def score_band(label, mask, kind):
    Ws = Wm[:, mask]
    yy = y[mask]
    r = dict(band=label, kind=kind, rows=int(mask.sum()), weight_share=float(w[mask].sum() / w.sum()),
             prevalence=float(np.average(yy, weights=w[mask])), positive_rows=int(yy.sum()),
             share_of_positive_weight=float((w * y)[mask].sum() / (w * y).sum()),
             p_arith_lo=float(pa[mask].min()), p_arith_hi=float(pa[mask].max()))
    if yy.sum() == 0:
        return r
    a_f = auc_strata(fp[mask], yy, Ws)
    b_f = brier_draws(P[FP][mask], yy, Ws)
    rb_f = Ws @ recal_oof_brier(P[FP], mask) / Ws.sum(1)
    r.update(auroc_first_passage=float(a_f[0]), auroc_first_passage_lo=ci(a_f[1:])[0], auroc_first_passage_hi=ci(a_f[1:])[1])
    for name in MODELS:
        a = auc_strata(P[name][mask], yy, Ws)
        d = a - a_f
        sk = 1 - brier_draws(P[name][mask], yy, Ws) / b_f
        rsk = 1 - (Ws @ recal_oof_brier(P[name], mask) / Ws.sum(1)) / rb_f
        r.update({f'auroc {name}': float(a[0]), f'auroc {name} lo': ci(a[1:])[0], f'auroc {name} hi': ci(a[1:])[1],
                  f'dauroc {name}': float(d[0]), f'dauroc {name} lo': ci(d[1:])[0], f'dauroc {name} hi': ci(d[1:])[1],
                  f'brier_skill {name}': float(sk[0]), f'brier_skill {name} lo': ci(sk[1:])[0], f'brier_skill {name} hi': ci(sk[1:])[1],
                  f'recal_brier_skill {name}': float(rsk[0]), f'recal_brier_skill {name} lo': ci(rsk[1:])[0],
                  f'recal_brier_skill {name} hi': ci(rsk[1:])[1]})
    return r


out = []
for lo, hi in ((0.005, 0.50), (0.01, 0.30), (0.02, 0.20), (0.05, 0.15)):
    out.append(score_band(f'[{lo:.1%}, {hi:.0%}]', (pa >= lo) & (pa <= hi), 'band' if (lo, hi) != (0.01, 0.30) else 'band (pre-registered)'))
    print(out[-1]['band'], f'{time.time() - t0:.0f}s', flush=True)
dec = weighted_bins(fp, w, 10)
for d in range(10):
    m = dec == d
    out.append(score_band(f'decile {d + 1} of the first-passage score (p_arith {pa[m].min():.2g} - {pa[m].max():.2g})', m, 'decile'))
    print(out[-1]['band'], f'{time.time() - t0:.0f}s', flush=True)

# mirror band: the same weighted quantile range of each model's own score
band = (pa >= 0.01) & (pa <= 0.30)
o = np.argsort(fp, kind='stable')
cq = np.empty(len(te))
cq[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
q_lo, q_hi = float(cq[band].min()), float(cq[band].max())
for name in MODELS:
    s = P[name] + np.random.default_rng(3).random(len(te)) * 1e-12
    o = np.argsort(s, kind='stable')
    cm = np.empty(len(te))
    cm[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
    m = (cm >= q_lo) & (cm <= q_hi)
    r = score_band(f'mirror band selected on {name} (weighted quantiles {q_lo:.3f} - {q_hi:.3f})', m, 'mirror')
    r['overlap_with_formula_band_rows'] = float((m & band).sum() / band.sum())
    out.append(r)
    print(r['band'], f'auroc model {r["auroc " + name]:.3f}, formula {r["auroc_first_passage"]:.3f}', f'{time.time() - t0:.0f}s', flush=True)
df = pd.DataFrame(out)
df.to_csv(f'{R}/t3_band.csv', index=False)
pd.set_option('display.width', 250)
print(df[['band', 'rows', 'prevalence', 'positive_rows', 'auroc_first_passage', 'auroc A HGB', 'auroc A+S HGB', 'auroc A+S+T HGB',
          'dauroc A+S+T HGB', 'dauroc A+S+T HGB lo', 'dauroc A+S+T HGB hi', 'brier_skill A+S+T HGB', 'recal_brier_skill A+S+T HGB',
          'recal_brier_skill A+S+T HGB lo', 'recal_brier_skill A+S+T HGB hi']].round(4).to_string())
print(f'total {time.time() - t0:.0f}s')
