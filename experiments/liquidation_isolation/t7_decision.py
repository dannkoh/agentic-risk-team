"""Test 7: decision relevance inside the band.

Among the in-band test decisions (p_arith in [1%, 30%]), rank by each score and clip the top 10% / 20% of in-band
weighted decisions; report the share of in-band weighted y24-positive decisions caught (and of y_ep-positive ones),
with paired whole-trader bootstrap CIs against the first-passage ranking and against random (expected share = the
budget; a seeded random ranking is also scored). Ties in a score are broken by a fixed random jitter (seed 7).
Writes results/t7_decision.csv.
"""
import time

import numpy as np
import pandas as pd

from iso_common import BAND, FP, R, SCORES, SRCW, boot_counts, capture_draws, ci, first_passage_rank, load_rows

t0 = time.time()
rows = load_rows()
te = rows[rows.period == 'test'].reset_index(drop=True)
pt = pd.read_parquet(f'{SRCW}/preds_test.parquet')
counts, code = boot_counts(te.trader.to_numpy())
w = te.w.to_numpy(float)
Wm = counts[:, code] * w
pa = te.p_arith.to_numpy()
band = (pa >= BAND[0]) & (pa <= BAND[1])
BUD = (0.10, 0.20)
sc = {'first-passage (-dist/sigma)': first_passage_rank(te)}
sc.update({k: pt[v].to_numpy() for k, v in SCORES.items() if k != FP})
sc['random'] = np.random.default_rng(7).random(len(te))
out = []
for lab in ('y24', 'y_ep'):
    y = te[lab].to_numpy(float)
    caps = {k: capture_draws(s[band], y[band], Wm[:, band], BUD) for k, s in sc.items()}
    for k, c in caps.items():
        for bi, b in enumerate(BUD):
            d_f = c[:, bi] - caps['first-passage (-dist/sigma)'][:, bi]
            d_r = c[:, bi] - b
            prec = c[:, bi] * (Wm[:, band] @ y[band]) / (b * Wm[:, band].sum(1))
            out.append(dict(label=lab, budget=b, score=k, caught=float(c[0, bi]), caught_lo=ci(c[1:, bi])[0], caught_hi=ci(c[1:, bi])[1],
                            d_vs_first_passage=float(d_f[0]), d_vs_first_passage_lo=ci(d_f[1:])[0], d_vs_first_passage_hi=ci(d_f[1:])[1],
                            d_vs_random_expected=float(d_r[0]), d_vs_random_expected_lo=ci(d_r[1:])[0], d_vs_random_expected_hi=ci(d_r[1:])[1],
                            lift=float(c[0, bi] / b), precision_in_clipped=float(prec[0]),
                            in_band_prevalence=float(np.average(y[band], weights=w[band]))))
# mirror: the same exercise inside the band selected on the A+S+T HGB score (same weighted quantile range as the formula band)
fp = sc['first-passage (-dist/sigma)']
o = np.argsort(fp, kind='stable')
cq = np.empty(len(te))
cq[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
q_lo, q_hi = float(cq[band].min()), float(cq[band].max())
s = sc['A+S+T HGB'] + np.random.default_rng(3).random(len(te)) * 1e-12
o = np.argsort(s, kind='stable')
cm = np.empty(len(te))
cm[o] = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
mb = (cm >= q_lo) & (cm <= q_hi)
y = te.y24.to_numpy(float)
caps = {k: capture_draws(sc[k][mb], y[mb], Wm[:, mb], BUD) for k in ('first-passage (-dist/sigma)', 'A+S+T HGB', 'random')}
for k, c in caps.items():
    for bi, b in enumerate(BUD):
        d_f = c[:, bi] - caps['first-passage (-dist/sigma)'][:, bi]
        out.append(dict(label='y24, mirror band selected on A+S+T HGB', budget=b, score=k, caught=float(c[0, bi]), caught_lo=ci(c[1:, bi])[0],
                        caught_hi=ci(c[1:, bi])[1], d_vs_first_passage=float(d_f[0]), d_vs_first_passage_lo=ci(d_f[1:])[0],
                        d_vs_first_passage_hi=ci(d_f[1:])[1],
                        d_vs_random_expected=float(c[0, bi] - b), d_vs_random_expected_lo=ci(c[1:, bi] - b)[0], d_vs_random_expected_hi=ci(c[1:, bi] - b)[1],
                        lift=float(c[0, bi] / b), precision_in_clipped=float(c[0, bi] * (w[mb] @ y[mb]) / (b * w[mb].sum())),
                        in_band_prevalence=float(np.average(y[mb], weights=w[mb]))))
df = pd.DataFrame(out)
df.to_csv(f'{R}/t7_decision.csv', index=False)
pd.set_option('display.width', 250)
print(df.round(4).to_string())
print(f'total {time.time() - t0:.0f}s')
