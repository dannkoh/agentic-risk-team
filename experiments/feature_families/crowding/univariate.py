"""Univariate diagnostics on the TRAINING rows only: weighted AUROC of each crowding feature for y24 (orientation-free,
reported as max(AUC, 1 - AUC) with the sign), and Spearman correlation with the leg's own distance / volatility."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['period', 'y24', 'w', 'dist_sigma', 'sigma_day', 'lev'])
fam = pd.read_parquet('features.parquet')
tr = rows.period.eq('train').to_numpy()
y, w = rows.y24.to_numpy()[tr], rows.w.to_numpy()[tr]


def wauc(x, y, w):
    m = np.isfinite(x)
    x, y, w = x[m], y[m], w[m]
    u, inv = np.unique(x, return_inverse=True)
    pos, neg = np.bincount(inv, w * y, len(u)), np.bincount(inv, w * (1 - y), len(u))
    below = np.cumsum(neg) - neg
    return (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()), m.mean()


out = []
for c in [c for c in fam.columns if c.startswith('crowding_')]:
    x = fam[c].to_numpy(float)[tr]
    auc, cov = wauc(x, y, w)
    m = np.isfinite(x)
    out.append(dict(feature=c, train_auroc=auc, coverage=cov,
                    rho_log_dist_sigma=spearmanr(x[m], np.log(np.clip(rows.dist_sigma.to_numpy()[tr][m], 1e-3, None)))[0],
                    rho_sigma_day=spearmanr(x[m], rows.sigma_day.to_numpy()[tr][m])[0],
                    rho_lev=spearmanr(x[m], rows.lev.to_numpy()[tr][m])[0]))
d = pd.DataFrame(out)
d['strength'] = (d.train_auroc - 0.5).abs()
d = d.sort_values('strength', ascending=False)
d.to_csv('results/univariate_train.csv', index=False)
print(d.round(3).to_string())
