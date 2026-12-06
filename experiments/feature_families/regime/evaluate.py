"""Single-family evaluation of the "regime" features against the arithmetic of the leg.

Same split, weights, validation traders, HGB settings and bootstrap as ../../liquidation_hazard/fit_models.py:
train = episodes starting 2024-07..09, test = 2024-10..12; 20% of training traders (seed 5) choose the number of
iterations (up to 600), then the model is refit on all training rows; HGB learning rate 0.05, 15 leaves, min leaf 100,
L2 1.0; weights w (each trader at most 10 decisions per period); 200 paired whole-trader bootstrap draws of the test set
(seed 0). Feature sets: A (hazard_model.A_COLS), A + regime; controls: A + {side_long, asset_eth} with and without the
regime block (the regime block carries side and asset through its side-aware and own-asset columns), the full A+S+T
model with and without the regime block, and a placebo in which the regime block is shuffled across test and training
rows within (period, asset, side), which keeps its distribution but breaks its link to the decision's time.

Usage: OMP_NUM_THREADS=2 python -B evaluate.py   -> results/*.csv, work/preds_test.parquet, work/evaluate.log
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HZ)
from hazard_model import A_COLS, S_COLS, T_COLS, CATEGORICAL, transform  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
R = f'{HERE}/results'
os.makedirs(R, exist_ok=True)
DRAWS = 200
BAND = (0.01, 0.30)
t0 = time.time()

rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
feat = pd.read_parquet(f'{HERE}/features.parquet')
for c in ['account', 'episode', 'leg_id', 't_src']:
    assert (feat[c].to_numpy() == rows[c].to_numpy()).all(), f'key {c} differs'
RCOLS = [c for c in feat.columns if c.startswith('regime_')]
F = pd.concat([transform(rows), feat[RCOLS]], axis=1)
train = (rows.period == 'train').to_numpy()
test = (rows.period == 'test').to_numpy()
tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
w_all = rows.w.to_numpy()
w_tr, w_te = w_all[tr_idx], w_all[te_idx]
trader = rows.trader.to_numpy()
rng = np.random.default_rng(5)
tr_traders = np.unique(trader[tr_idx])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in trader[tr_idx]])
Y = {t: rows[t].to_numpy(float) for t in ('y24', 'y_ep')}
print(f'train {len(tr_idx):,} test {len(te_idx):,}; regime features {len(RCOLS)}', flush=True)

# placebo: regime block permuted across rows within (period, asset, side)
prng = np.random.default_rng(11)
F_pl = F.copy()
grp = (rows.period + '|' + rows.asset + '|' + rows.side.astype(str)).to_numpy()
src = np.arange(len(rows))
for g in np.unique(grp):
    ix = np.flatnonzero(grp == g)
    src[ix] = ix[prng.permutation(len(ix))]
F_pl[RCOLS] = F[RCOLS].to_numpy()[src]


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


def fit_hgb(cols, y, Fx=None):
    Fx = F if Fx is None else Fx
    X = Fx[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                  categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
    a, b = tr_idx[~is_val], tr_idx[is_val]
    m = HistGradientBoostingClassifier(max_iter=600, **params).fit(X[a], y[a], sample_weight=w_tr[~is_val])
    losses = [wlogloss(y[b], p[:, 1], w_tr[is_val]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], m, dict(iterations=it, val_logloss=float(min(losses)))


# ---------- bootstrap machinery (identical to fit_models.py) ----------
trader_te = trader[te_idx]
uniq, code = np.unique(trader_te, return_inverse=True)
nt = len(uniq)
brng = np.random.default_rng(0)
counts = np.vstack([np.ones(nt), np.stack([np.bincount(brng.integers(0, nt, nt), minlength=nt) for _ in range(DRAWS)])]).astype(float)


def ci(d):
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    return (float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))) if len(d) else (np.nan, np.nan)


class Scorer:
    def __init__(self, y, mask):
        self.y, self.mask = y[mask], mask
        self.W = counts[:, code[mask]] * w_te[mask]

    def __call__(self, p):
        p = np.clip(p[self.mask], 1e-6, 1 - 1e-6)
        y = self.y
        u, inv = np.unique(p, return_inverse=True)
        ll_i = -(y * np.log(p) + (1 - y) * np.log(1 - p))
        br_i = (p - y) ** 2
        out = []
        for w in self.W:
            pos = np.bincount(inv, w * y, len(u))
            neg = np.bincount(inv, w * (1 - y), len(u))
            below = np.cumsum(neg) - neg
            auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()) if pos.sum() > 0 and neg.sum() > 0 else np.nan
            out.append((auc, (w * ll_i).sum() / w.sum(), (w * br_i).sum() / w.sum()))
        return np.array(out)


p_arith_te = rows.p_arith.to_numpy()[te_idx]
subsets = dict(all=np.ones(len(te_idx), bool), in_band=(p_arith_te >= BAND[0]) & (p_arith_te <= BAND[1]))
SA = ['side_long', 'asset_eth']
SETS = {'A': A_COLS, 'A+R': A_COLS + RCOLS, 'A+sa': A_COLS + SA, 'A+sa+R': A_COLS + SA + RCOLS,
        'A+S+T': A_COLS + S_COLS + T_COLS, 'A+S+T+R': A_COLS + S_COLS + T_COLS + RCOLS}
RUNS = [('y24', s, None) for s in SETS] + [('y24', 'A+R placebo', 'placebo'), ('y_ep', 'A', None), ('y_ep', 'A+R', None)]
preds, fits, scores, models = {}, [], {}, {}
for tname, sname, kind in RUNS:
    cols = SETS[sname.replace(' placebo', '')]
    p, m, info = fit_hgb(cols, Y[tname], F_pl if kind == 'placebo' else None)
    preds[(tname, sname)], models[(tname, sname)] = p, m
    fits.append(dict(target=tname, features=sname, n_features=len(cols), **info))
    for sub, mask in subsets.items():
        scores[(tname, sname, sub)] = Scorer(Y[tname][te_idx], mask)(p)
    a = scores[(tname, sname, 'all')][0]
    print(f'{tname} {sname}: it {info["iterations"]}, AUROC {a[0]:.4f} logloss {a[1]:.4f} brier {a[2]:.4f}  {time.time() - t0:.0f}s', flush=True)
pd.DataFrame(fits).to_csv(f'{R}/fits.csv', index=False)

METRICS = ('auroc', 'logloss', 'brier')
score_rows = []
for (tname, sname, sub), a in scores.items():
    mask = subsets[sub]
    r = dict(target=tname, features=sname, subset=sub, test_rows=int(mask.sum()),
             prevalence=float(np.average(Y[tname][te_idx][mask], weights=w_te[mask])))
    for k, mtr in enumerate(METRICS):
        r[mtr], (r[f'{mtr}_lo'], r[f'{mtr}_hi']) = float(a[0, k]), ci(a[1:, k])
    score_rows.append(r)
pd.DataFrame(score_rows).to_csv(f'{R}/scores.csv', index=False)

COMPARE = [('y24', 'A+R', 'A', 'regime over arithmetic'),
           ('y24', 'A+sa+R', 'A+sa', 'regime over arithmetic + side + asset'),
           ('y24', 'A+sa', 'A', 'side + asset over arithmetic (control)'),
           ('y24', 'A+S+T+R', 'A+S+T', 'regime over the full A+S+T model'),
           ('y24', 'A+R placebo', 'A', 'placebo: shuffled regime block over arithmetic'),
           ('y24', 'A+R', 'A+R placebo', 'true minus shuffled regime block'),
           ('y_ep', 'A+R', 'A', 'regime over arithmetic, label within the episode')]
gain_rows = []
for tname, sa, sb, lab in COMPARE:
    for sub in subsets:
        A_, B_ = scores[(tname, sa, sub)], scores[(tname, sb, sub)]
        d = A_ - B_
        g = dict(target=tname, subset=sub, comparison=f'{sa} - {sb}', meaning=lab)
        for k, mtr in enumerate(METRICS):
            g[f'd_{mtr}'], (g[f'd_{mtr}_lo'], g[f'd_{mtr}_hi']) = float(d[0, k]), ci(d[1:, k])
        g['brier_skill'] = float(1 - A_[0, 2] / B_[0, 2])
        g['brier_skill_lo'], g['brier_skill_hi'] = ci(1 - A_[1:, 2] / B_[1:, 2])
        gain_rows.append(g)
pd.DataFrame(gain_rows).to_csv(f'{R}/gains.csv', index=False)
print(f'scores and gains done {time.time() - t0:.0f}s', flush=True)

# ---------- permutation importance (A+R, y24, test rows): groups and single regime columns ----------
model = models[('y24', 'A+R')]
cols = SETS['A+R']
X = F[cols].to_numpy(float)[te_idx]
y = Y['y24'][te_idx]
base = wlogloss(y, model.predict_proba(X)[:, 1], w_te)
r2 = np.random.default_rng(3)
GROUPS = {'A (arithmetic)': A_COLS, 'regime: all': RCOLS,
          'regime: own asset': [c for c in RCOLS if c.startswith('regime_own_')],
          'regime: side-aware (adv)': [c for c in RCOLS if c.startswith('regime_adv_')],
          'regime: other asset': [c for c in RCOLS if c.startswith('regime_oth_')],
          'regime: cross-asset': [c for c in RCOLS if c.startswith('regime_x_')]}
imp = []
for gname, gcols in GROUPS.items():
    j = [cols.index(c) for c in gcols]
    inc = []
    for _ in range(5):
        Xp = X.copy()
        Xp[:, j] = Xp[r2.permutation(len(Xp))][:, j]
        inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
    imp.append(dict(level='group', name=gname, n=len(gcols), logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
for c in cols:
    j = cols.index(c)
    inc = []
    for _ in range(3):
        Xp = X.copy()
        Xp[:, j] = Xp[r2.permutation(len(Xp)), j]
        inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
    imp.append(dict(level='feature', name=c, n=1, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
pd.DataFrame(imp).to_csv(f'{R}/importance.csv', index=False)
print(f'importance done {time.time() - t0:.0f}s', flush=True)

out = rows[['account', 'episode', 'leg_id', 't_src', 'trader', 'w', 'y24', 'y_ep', 'p_arith']].iloc[te_idx].reset_index(drop=True)
for (tname, sname), p in preds.items():
    out[f'p_{tname}_{sname}'] = p
out.to_parquet(f'{HERE}/work/preds_test.parquet', index=False)
print(f'done {time.time() - t0:.0f}s', flush=True)
