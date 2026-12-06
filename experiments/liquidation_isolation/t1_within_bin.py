"""Test 1: within-bin AUROC (stratify on the first-passage score, rank within strata).

Strata: (a) 20 equal-weight bins of the first-passage score over all test rows; (b) 10 equal-weight bins inside the
band (p_arith in [1%, 30%]); (c) the brief's literal binning on the calibrated probability, whose 1e-6 floor ties 27% of
the weight into one bin; (d) in-band bins x UTC day of the decision, in-band bins x trader (stricter strata: only
pairs from the same day / the same trader); (e) the reverse: 20 equal-weight bins of each model's own score, with the
first-passage score ranked inside them (does the formula add ranking the model lacks?).

Pooled within-bin AUROC = P(a liquidated row outranks a non-liquidated row of the same stratum), ties 1/2, trader-cap
weights; 200 paired whole-trader bootstrap draws (seed 0). The bins are fixed functions of the score (no labels).
Writes results/t1_within_bin.csv, results/t1_per_bin.csv.
"""
import time

import numpy as np
import pandas as pd

from iso_common import BAND, FP, R, SCORES, SRCW, auc_strata, boot_counts, ci, first_passage_rank, load_rows, weighted_bins

t0 = time.time()
rows = load_rows()
te = rows[rows.period == 'test'].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
y, w = te.y24.to_numpy(float), te.w.to_numpy(float)
counts, code = boot_counts(te.trader.to_numpy())
Wm = counts[:, code] * w
fp = first_passage_rank(te)
pa = te.p_arith.to_numpy()
band = (pa >= BAND[0]) & (pa <= BAND[1])
sc = {'first-passage (-dist/sigma)': fp}
sc.update({k: pt[v].to_numpy() for k, v in SCORES.items() if k != FP})
FPK = 'first-passage (-dist/sigma)'

bins20 = weighted_bins(fp, w, 20)
bins_band = np.full(len(te), -1)
bins_band[band] = weighted_bins(fp[band], w[band], 10)
pcal = pt[SCORES[FP]].to_numpy()
# literal: 20 equal-weight bins of the calibrated probability, ties kept together (edges at weighted quantiles)
o = np.argsort(pcal, kind='stable')
cw = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
edges = np.unique(np.interp(np.arange(1, 20) / 20, cw, pcal[o]))
bins_lit = np.searchsorted(edges, pcal, side='left')
day = (te.t_dec.to_numpy() // 86_400_000)
trader = te.trader.to_numpy()

designs = {
    '(a) 20 equal-weight bins, all rows': (np.ones(len(te), bool), bins20),
    '(b) 10 equal-weight bins, in band': (band, bins_band),
    '(c) 20 bins of the calibrated probability, floor ties kept (all rows)': (np.ones(len(te), bool), bins_lit),
    '(d1) in band, bin x UTC day': (band, bins_band * 100_000 + (day - day.min())),
    '(d2) in band, bin x trader': (band, bins_band.astype(np.int64) * 10_000_000 + trader),
    'in band, unstratified (reference)': (band, np.zeros(len(te), np.int64)),
    'all rows, unstratified (reference)': (np.ones(len(te), bool), np.zeros(len(te), np.int64)),
}
rows_out, draws = [], {}
for dname, (mask, strata) in designs.items():
    Ws = Wm[:, mask]
    # share of all positive-negative pairs of the subset that are inside a stratum (point estimate)
    _, tab = auc_strata(sc[FPK][mask], y[mask], Ws[:1], strata[mask], per_stratum=True)
    pairs_in = float((tab.pos_w * tab.neg_w).sum())
    pairs_all = float((w[mask] * y[mask]).sum() * (w[mask] * (1 - y[mask])).sum())
    n_strata_used = int(((tab.pos_w > 0) & (tab.neg_w > 0)).sum())
    for name, s in sc.items():
        a = auc_strata(s[mask], y[mask], Ws, strata[mask])
        draws[(dname, name)] = a
    for name in sc:
        a = draws[(dname, name)]
        d = a - draws[(dname, FPK)]
        rows_out.append(dict(design=dname, score=name, rows=int(mask.sum()), strata_with_pairs=n_strata_used,
                             share_of_pairs_within_strata=pairs_in / pairs_all,
                             auroc=float(a[0]), auroc_lo=ci(a[1:])[0], auroc_hi=ci(a[1:])[1],
                             d_vs_first_passage=float(d[0]), d_lo=ci(d[1:])[0], d_hi=ci(d[1:])[1],
                             above_half_share_of_draws=float(np.mean(a[1:] > 0.5))))
    print(dname, f'{time.time() - t0:.0f}s', flush=True)

# extra paired contrasts within the in-band bins: state (A+S HGB - A HGB), trait (A+S+T HGB - A+S HGB), HGB vs logistic
dname = '(b) 10 equal-weight bins, in band'
for a_, b_ in (('A+S HGB', 'A HGB'), ('A+S+T HGB', 'A+S HGB'), ('A+S+T HGB', 'A HGB'), ('A HGB', 'A logistic'),
               ('A+S+T HGB', 'A+S+T logistic')):
    d = draws[(dname, a_)] - draws[(dname, b_)]
    rows_out.append(dict(design=dname + ' [contrast]', score=f'{a_} - {b_}', rows=int(band.sum()), d_vs_first_passage=float(d[0]),
                         d_lo=ci(d[1:])[0], d_hi=ci(d[1:])[1]))
dname = '(a) 20 equal-weight bins, all rows'
for a_, b_ in (('A+S HGB', 'A HGB'), ('A+S+T HGB', 'A+S HGB'), ('A+S+T HGB', 'A HGB')):
    d = draws[(dname, a_)] - draws[(dname, b_)]
    rows_out.append(dict(design=dname + ' [contrast]', score=f'{a_} - {b_}', rows=len(te), d_vs_first_passage=float(d[0]),
                         d_lo=ci(d[1:])[0], d_hi=ci(d[1:])[1]))

# (e) reverse stratification: bins of each model's own score; the formula ranked inside them
for name in [k for k in sc if k != FPK]:
    b_m = weighted_bins(sc[name] + np.random.default_rng(3).random(len(te)) * 1e-12, w, 20)
    a_f = auc_strata(fp, y, Wm, b_m)
    a_m = auc_strata(sc[name], y, Wm, b_m)
    for lab, a in ((f'first-passage inside bins of {name}', a_f), (f'{name} inside its own bins', a_m)):
        rows_out.append(dict(design='(e) 20 equal-weight bins of the model score, all rows', score=lab, rows=len(te),
                             auroc=float(a[0]), auroc_lo=ci(a[1:])[0], auroc_hi=ci(a[1:])[1]))
    # the same inside the band (bins of the model score among in-band rows)
    b_mb = weighted_bins(sc[name][band] + np.random.default_rng(3).random(band.sum()) * 1e-12, w[band], 10)
    a_fb = auc_strata(fp[band], y[band], Wm[:, band], b_mb)
    a_mb = auc_strata(sc[name][band], y[band], Wm[:, band], b_mb)
    for lab, a in ((f'first-passage inside bins of {name}', a_fb), (f'{name} inside its own bins', a_mb)):
        rows_out.append(dict(design='(e) 10 equal-weight bins of the model score, in band', score=lab,
                             rows=int(band.sum()), auroc=float(a[0]), auroc_lo=ci(a[1:])[0], auroc_hi=ci(a[1:])[1]))
    d = a_fb - a_mb
    rows_out.append(dict(design='(e) 10 equal-weight bins of the model score, in band [contrast]',
                         score=f'first-passage - {name}, inside bins of {name}', rows=int(band.sum()),
                         d_vs_first_passage=float(d[0]), d_lo=ci(d[1:])[0], d_hi=ci(d[1:])[1]))
    # mirror contrast in the formula's in-band bins: model - formula (as in design b) is the counterpart
print('reverse done', f'{time.time() - t0:.0f}s', flush=True)

out = pd.DataFrame(rows_out)
out.to_csv(f'{R}/t1_within_bin.csv', index=False)

# per-bin table (point estimates) for the in-band bins and the 20 all-row bins
per = []
for dname, mask, strata in (('in band, 10 bins', band, bins_band), ('all rows, 20 bins', np.ones(len(te), bool), bins20)):
    for b in np.unique(strata[mask]):
        m = mask & (strata == b)
        r = dict(design=dname, bin=int(b), rows=int(m.sum()), weight=float(w[m].sum()), positives_w=float((w * y)[m].sum()),
                 positive_rows=int(y[m].sum()), prevalence=float(np.average(y[m], weights=w[m])),
                 p_arith_lo=float(pa[m].min()), p_arith_hi=float(pa[m].max()), dist_sigma_lo=float(te.dist_sigma.to_numpy()[m].min()),
                 dist_sigma_hi=float(te.dist_sigma.to_numpy()[m].max()))
        for name in (FPK, 'A logistic', 'A HGB', 'A+S HGB', 'A+S+T HGB'):
            r[f'auroc {name}'] = float(auc_strata(sc[name][m], y[m], w[m][None, :])[0]) if 0 < y[m].sum() < m.sum() else np.nan
        per.append(r)
pd.DataFrame(per).to_csv(f'{R}/t1_per_bin.csv', index=False)
pd.set_option('display.width', 250)
print(out.to_string())
print(pd.DataFrame(per).round(4).to_string())
print(f'total {time.time() - t0:.0f}s')
