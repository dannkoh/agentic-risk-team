"""Verifier robustness for part 3: refit and score with dust episodes (peak position <= $10) removed from both the
training and the test rows. History features are unchanged. Uses the builder's own fitting and scoring code.
Usage: python -B verify/p3_nodust.py DATA_DIR OUT_DIR"""
import sys

sys.path.insert(0, '.')
D, OUT = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], D, OUT]
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import p3_predict as P  # noqa: E402
from common import boot_counts, cap_weights, ci, trader_codes  # noqa: E402

keep = (P.d.peak_book_usd > 10).to_numpy()
P.tr_idx = P.tr_idx[keep[P.tr_idx]]
P.te_idx = P.te_idx[keep[P.te_idx]]
P.w_tr = cap_weights(P.d.trader.to_numpy()[P.tr_idx])
P.w_te = cap_weights(P.d.trader.to_numpy()[P.te_idx])
P.is_val = np.array([t in P.val_traders for t in P.d.trader.to_numpy()[P.tr_idx]])
code, nt = trader_codes(P.d.trader.to_numpy()[P.te_idx])
counts = boot_counts(nt, seed=17)
mask = np.ones(len(P.te_idx), bool)
lines = [f'No-dust part 3: train {len(P.tr_idx):,} rows, test {len(P.te_idx):,} rows']
for tname in ('reached', 'liq'):
    y = P.TARGETS[tname]
    lines.append(f'  {tname}: train base {np.average(y[P.tr_idx], weights=P.w_tr):.3f}, test base {np.average(y[P.te_idx], weights=P.w_te):.3f}')
    sc = P.Scorer(y[P.te_idx], mask, counts, code)
    res = {}
    for s in ('S0', 'S0H', 'S1', 'S1L', 'S1H'):
        for mname, fit in (('logistic', P.fit_lr), ('hgb', P.fit_hgb)):
            res[(s, mname)] = sc(fit(P.SETS[s], y)[0])
    for mname in ('logistic', 'hgb'):
        for a, b in (('S0H', 'S0'), ('S1H', 'S1'), ('S1H', 'S1L')):
            dd = res[(a, mname)] - res[(b, mname)]
            bss = 1 - res[(a, mname)][0, 2] / res[(b, mname)][0, 2]
            lo, hi = ci(dd[1:, 0])
            lines.append(f'    {mname:>8} {a}-{b}: AUROC {res[(b, mname)][0, 0]:.3f} -> {res[(a, mname)][0, 0]:.3f}  '
                         f'dAUROC {dd[0, 0]:+.3f} [{lo:+.3f}, {hi:+.3f}]  dLogLoss {dd[0, 1]:+.4f}  Brier skill {100 * bss:+.1f}%')
open(f'{OUT}/p3_nodust.txt', 'w').write('\n'.join(lines) + '\n')
print('\n'.join(lines))
