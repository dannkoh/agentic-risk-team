"""Part 3b: how much of the history gain does a three-number trader profile carry?
Profile = earlier development episodes (log1p), share of them with a recorded GMX liquidation, share that reached the line.
Same split, weights, models and bootstrap as p3_predict.py. Writes results/p3b_minimal_trait.csv."""
import sys
import numpy as np
import pandas as pd
import p3_predict as P
from common import boot_counts, trader_codes, ci

R = sys.argv[2] if len(sys.argv) > 2 else 'results'  # argv: DATA_DIR RESULTS_DIR (read by p3_predict on import)
PROFILE = ['log1p_prev_dev', 'share_liq_eps', 'share_reached']
sets = dict(S1=P.S1, S1P=P.S1 + PROFILE, S1T=P.S1 + P.TRAIT, S1H=P.S1 + P.LONG + P.RECENT)
code, nt = trader_codes(P.d.trader.to_numpy()[P.te_idx])
counts = boot_counts(nt, seed=17)
mask = np.ones(len(P.te_idx), bool)
rows = []
for tname, y in P.TARGETS.items():
    sc = P.Scorer(y[P.te_idx], mask, counts, code)
    res = {}
    for sname, cols in sets.items():
        for mname, fit in (('logistic', P.fit_lr), ('hgb', P.fit_hgb)):
            p = fit(cols, y)[0]
            res[(sname, mname)] = sc(p)
    for mname in ('logistic', 'hgb'):
        for a, b in (('S1P', 'S1'), ('S1T', 'S1P'), ('S1H', 'S1P')):
            dd = res[(a, mname)] - res[(b, mname)]
            rows.append(dict(target=tname, model=mname, comparison=f'{a} - {b}', auroc_a=res[(a, mname)][0, 0],
                             d_auroc=dd[0, 0], d_auroc_ci=ci(dd[1:, 0]), d_logloss=dd[0, 1], d_logloss_ci=ci(dd[1:, 1]),
                             brier_skill=1 - res[(a, mname)][0, 2] / res[(b, mname)][0, 2],
                             brier_skill_ci=ci(1 - res[(a, mname)][1:, 2] / res[(b, mname)][1:, 2])))
out = pd.DataFrame(rows)
out.to_csv(f'{R}/p3b_minimal_trait.csv', index=False)
for _, r in out.iterrows():
    print(f"| {r.target} | {r.model} | {r.comparison} | AUROC(A) {r.auroc_a:.3f} | dAUROC {r.d_auroc:+.3f} [{r.d_auroc_ci[0]:+.3f}, {r.d_auroc_ci[1]:+.3f}] | "
          f"dLogLoss {r.d_logloss:+.4f} [{r.d_logloss_ci[0]:+.4f}, {r.d_logloss_ci[1]:+.4f}] | Brier skill {100*r.brier_skill:+.1f}% "
          f"[{100*r.brier_skill_ci[0]:+.1f}, {100*r.brier_skill_ci[1]:+.1f}] |")
