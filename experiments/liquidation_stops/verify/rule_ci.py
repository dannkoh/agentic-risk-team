"""Formula + stop-before-liquidation flag (2 inputs): AUROC, log loss, Brier, Brier skill vs the recalibrated formula
and vs the arithmetic-only logistic, 200 whole-trader draws (seed 0). Same fit as verify/rule.py."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
E = REPO_ROOT + '/experiments/liquidation_stops'
r = pd.read_parquet(f'{E}/work/rows.parquet', columns=['period', 'w', 'y24', 'p_arith', 'o_sl_before_liq', 'decision_id', 'leg_id', 'trader'])
p = pd.read_parquet(f'{E}/work/preds_test.parquet')
te = (r.period == 'test').to_numpy(); tr = (r.period == 'train').to_numpy()
assert (r.decision_id[te].to_numpy() == p.decision_id.to_numpy()).all() and (r.leg_id[te].to_numpy() == p.leg_id.to_numpy()).all()
x0 = logit(np.clip(r.p_arith.to_numpy(), 1e-6, 1 - 1e-6)); sb = r.o_sl_before_liq.fillna(0).to_numpy()
y, w = r.y24.to_numpy(), r.w.to_numpy()
X = np.column_stack([x0, sb])
m = LogisticRegression(C=1e6, max_iter=2000).fit(X[tr], y[tr], sample_weight=w[tr])
q = m.predict_proba(X[te])[:, 1]
yt, wt = y[te], w[te]
ref = p.p_y24_arith_cal_logistic.to_numpy(); la = p.p_y24_A_logistic.to_numpy()
codes = pd.factorize(r.trader[te])[0]; nT = codes.max() + 1
def stats(ww):
    b = lambda s: np.sum(ww * (s - yt) ** 2) / ww.sum()
    return 1 - b(q) / b(ref), 1 - b(q) / b(la)
ll = -np.sum(wt * (yt * np.log(q) + (1 - yt) * np.log(1 - q))) / wt.sum()
print(f'AUROC {roc_auc_score(yt, q, sample_weight=wt):.4f}  logloss {ll:.4f}  Brier {np.sum(wt*(q-yt)**2)/wt.sum():.4f}')
pt = stats(wt); rng = np.random.default_rng(0)
D = np.array([stats(wt * np.bincount(rng.integers(0, nT, nT), minlength=nT)[codes]) for _ in range(200)])
for k, nm in enumerate(['vs recalibrated formula', 'vs logistic A']):
    print(f'skill {nm}: {pt[k]:+.4f} [{np.percentile(D[:, k], 2.5):+.4f}, {np.percentile(D[:, k], 97.5):+.4f}]')
print('coef', m.coef_, 'odds ratio', np.exp(m.coef_[0][1]))
