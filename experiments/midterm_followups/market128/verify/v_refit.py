"""Verifier: independent refit (own code; only the paper's hazard_model.transform and column lists are imported).

Per target (argv[1] in {y24, y_frozen24}):
  - HGB A+M and A+M placebo (seed 11, permuted within period) refitted to check the builder's test predictions;
  - placebo robustness: A+M placebo and A+S+T+M placebo with four further permutation seeds (101..104);
  - fixed-iteration diagnostic: A+M placebo (seed 11) and A+M with the iteration count of A (no validation choice);
  - y24 only: logistic A+M refit (reproduction check).
Procedure as liquidation_hazard/fit_models.py: HGB lr 0.05, 15 leaves, min leaf 100, L2 1, native categoricals,
random_state 0, iterations <= 600 (>= 10) by weighted log loss on 20% held-out training traders (seed 5), refit on all
training rows. Weights w. Writes verify/work/vpreds_<target>.parquet and verify/work/vfits_<target>.csv.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
FROZEN = REPO_ROOT + '/experiments/midterm_followups/frozen_label/work/frozen_labels.parquet'
V = os.path.dirname(os.path.abspath(__file__))
M128 = os.path.dirname(V)
os.makedirs(f'{V}/work', exist_ok=True)
sys.path.insert(0, HZ)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, fit_prep, lr_design, transform  # noqa: E402

TARGET = sys.argv[1]
t0 = time.time()
rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
fr = pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24', 'frozen_ok'])
assert not fr.duplicated(['decision_id', 'leg_id']).any()
rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
assert rows.y_frozen24.notna().all() and rows.frozen_ok.all()
mf = pd.read_parquet(f'{M128}/work/market_features.parquet')
assert (mf.t_src.to_numpy() == rows.t_src.to_numpy()).all() and (mf.leg_id.to_numpy() == rows.leg_id.to_numpy()).all()
MC = [c for c in mf.columns if c.startswith('m_')]
assert len(MC) == 128
F = pd.concat([transform(rows), mf[MC]], axis=1)
period = rows.period.to_numpy()
tr_idx, te_idx = np.flatnonzero(period == 'train'), np.flatnonzero(period == 'test')
w = rows.w.to_numpy()
y = rows[TARGET].to_numpy(float)
trader = rows.trader.to_numpy()
vr = np.random.default_rng(5)
trt = np.unique(trader[tr_idx])
val = set(vr.choice(trt, int(0.2 * len(trt)), replace=False))
isv = np.isin(trader[tr_idx], list(val))
fit_a, fit_b = tr_idx[~isv], tr_idx[isv]
print(f'{TARGET}: train {len(tr_idx)} test {len(te_idx)} val rows {isv.sum()}', flush=True)


def placebo(seed):
    """Market block permuted across decisions within each period (train, test separately)."""
    g = np.random.default_rng(seed)
    src = np.arange(len(rows))
    for p in np.unique(period):
        ix = np.flatnonzero(period == p)
        src[ix] = ix[g.permutation(len(ix))]
    Fp = F.copy()
    Fp[MC] = F[MC].to_numpy()[src]
    assert (src[tr_idx] >= 0).all() and set(period[src[te_idx]]) == {'test'} and set(period[src[tr_idx]]) == {'train'}
    return Fp


def wll(yy, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(ww * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / ww.sum())


def hgb(cols, Fx, fixed_iter=None):
    X = Fx[cols].to_numpy(float)
    catm = np.array([c in CATEGORICAL for c in cols])
    prm = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
               categorical_features=catm if catm.any() else None, early_stopping=False, random_state=0)
    vl = np.nan
    if fixed_iter is None:
        m = HistGradientBoostingClassifier(max_iter=600, **prm).fit(X[fit_a], y[fit_a], sample_weight=w[fit_a])
        ls = [wll(y[fit_b], q[:, 1], w[fit_b]) for q in m.staged_predict_proba(X[fit_b])]
        it, vl = max(int(np.argmin(ls)) + 1, 10), float(np.min(ls))
    else:
        it = fixed_iter
    m = HistGradientBoostingClassifier(max_iter=it, **prm).fit(X[tr_idx], y[tr_idx], sample_weight=w[tr_idx])
    return m.predict_proba(X[te_idx])[:, 1], it, vl


def logistic(cols, Fx):
    prep = fit_prep(Fx.iloc[fit_a], cols)
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(lr_design(Fx.iloc[fit_a], cols, prep), y[fit_a], sample_weight=w[fit_a])
        ll = wll(y[fit_b], m.predict_proba(lr_design(Fx.iloc[fit_b], cols, prep))[:, 1], w[fit_b])
        best = (ll, C) if best is None or ll < best[0] else best
    prep = fit_prep(Fx.iloc[tr_idx], cols)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(lr_design(Fx.iloc[tr_idx], cols, prep), y[tr_idx], sample_weight=w[tr_idx])
    return m.predict_proba(lr_design(Fx.iloc[te_idx], cols, prep))[:, 1], best[1], best[0]


AM, ASTM = A_COLS + MC, A_COLS + S_COLS + T_COLS + MC
out = rows.iloc[te_idx][['decision_id', 'leg_id']].reset_index(drop=True)
fits = []


def run(name, fn):
    t1 = time.time()
    p, it, vl = fn()
    out[name] = p
    fits.append(dict(target=TARGET, name=name, iterations_or_C=it, val_logloss=vl, test_logloss=wll(y[te_idx], p, w[te_idx]),
                     seconds=time.time() - t1))
    print(fits[-1], flush=True)
    out.to_parquet(f'{V}/work/vpreds_{TARGET}.parquet', index=False)
    pd.DataFrame(fits).to_csv(f'{V}/work/vfits_{TARGET}.csv', index=False)


P11 = placebo(11)
run('hgb A', lambda: hgb(A_COLS, F))
it_A = fits[-1]['iterations_or_C']
run('hgb A+M', lambda: hgb(AM, F))
run('hgb A+M placebo s11', lambda: hgb(AM, P11))
run('hgb A+M placebo s11 fixed iters of A', lambda: hgb(AM, P11, it_A))
run('hgb A+M fixed iters of A', lambda: hgb(AM, F, it_A))
for s in (101, 102, 103, 104):
    Ps = placebo(s)
    run(f'hgb A+M placebo s{s}', lambda: hgb(AM, Ps))
    run(f'hgb A+S+T+M placebo s{s}', lambda: hgb(ASTM, Ps))
if TARGET == 'y24':
    run('logistic A+M', lambda: logistic(AM, F))
print(f'done {time.time() - t0:.0f}s', flush=True)
