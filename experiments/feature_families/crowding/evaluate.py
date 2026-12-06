"""Single-family evaluation of the crowding features, with the hazard experiment's protocol (fit_models.py).

HGB (lr 0.05, 15 leaves, min leaf 100, l2 1.0, iterations chosen on 20% held-out training traders, then refit on all
training rows), train = episodes starting Jul-Sep 2024, test = Oct-Dec 2024, weights w, test metrics weighted, 200
whole-trader bootstrap draws of the test set (seed 0), paired across models.

Models: y24: A, A+crowding, A+S+T, A+S+T+crowding; y_ep: A, A+crowding.
Placebos (y24): A + crowding columns shuffled across rows (i) within period x asset x side, (ii) within UTC day x asset x
side (keeps the day-level venue state, breaks the alignment with the position and the hour).
Permutation importance (y24, A+crowding, test rows): log-loss increase, 3 permutations per feature.
Writes results/scores.csv, results/gains.csv, results/importance.csv, results/eval.json, work/preds_test.parquet.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HZ)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, transform  # noqa: E402

R = f'{HERE}/results'
os.makedirs(R, exist_ok=True)
DRAWS = 200
BAND = (0.01, 0.30)
t0 = time.time()


def log(m):
    print(f'[{time.time() - t0:6.0f}s] {m}', flush=True)


rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
fam = pd.read_parquet(f'{HERE}/features.parquet')
assert len(fam) == len(rows) and (fam[['account', 'episode', 'leg_id', 't_src']].to_numpy() ==
                                  rows[['account', 'episode', 'leg_id', 't_src']].to_numpy()).all()
FAM = [c for c in fam.columns if c.startswith('crowding_')]
F = transform(rows)
for c in FAM:
    F[c] = fam[c].to_numpy(float)
F = F.replace([np.inf, -np.inf], np.nan)
train, test = (rows.period == 'train').to_numpy(), (rows.period == 'test').to_numpy()
tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
w_all = rows.w.to_numpy()
w_tr, w_te = w_all[tr_idx], w_all[te_idx]
trader = rows.trader.to_numpy()
rng = np.random.default_rng(5)
tr_traders = np.unique(trader[tr_idx])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in trader[tr_idx]])
Y = {t: rows[t].to_numpy(float) for t in ('y24', 'y_ep')}
log(f'train {len(tr_idx):,} test {len(te_idx):,} rows; {len(FAM)} crowding features')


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
t_te = rows.t_src.to_numpy()[te_idx]
subsets = dict(all=np.ones(len(te_idx), bool),
               in_band=(p_arith_te >= BAND[0]) & (p_arith_te <= BAND[1]),
               before_dec19=t_te < int(pd.Timestamp('2024-12-19', tz='UTC').timestamp() * 1000))

SETS = {'A': A_COLS, 'A+crowding': A_COLS + FAM, 'A+S+T': A_COLS + S_COLS + T_COLS, 'A+S+T+crowding': A_COLS + S_COLS + T_COLS + FAM}
preds, fits, models = {}, [], {}
for tname in ('y24', 'y_ep'):
    for sname, cols in SETS.items():
        if tname == 'y_ep' and 'S+T' in sname:
            continue                      # secondary target: A vs A+crowding only (runtime)
        p, m, info = fit_hgb(cols, Y[tname])
        preds[(tname, sname)], models[(tname, sname)] = p, m
        fits.append(dict(target=tname, features=sname, n_features=len(cols), **info))
        log(f'{tname} {sname}: {info}')

# placebos (y24)
day = (rows.t_src.to_numpy() // 86_400_000)
prng = np.random.default_rng(11)
for pname, keys in (('A+crowding shuffled (period x asset x side)', [rows.period.to_numpy(), rows.asset.to_numpy(), rows.side.to_numpy()]),
                    ('A+crowding shuffled (day x asset x side)', [day, rows.asset.to_numpy(), rows.side.to_numpy()])):
    g = pd.Series(np.arange(len(rows))).groupby(keys).indices
    src = np.arange(len(rows))
    for idx in g.values():
        src[idx] = idx[prng.permutation(len(idx))]
    Fp = F.copy()
    Fp[FAM] = F[FAM].to_numpy()[src]
    p, m, info = fit_hgb(A_COLS + FAM, Y['y24'], Fp)
    preds[('y24', pname)] = p
    fits.append(dict(target='y24', features=pname, n_features=len(A_COLS + FAM), **info))
    log(f'placebo {pname}: {info}')
pd.DataFrame(fits).to_csv(f'{R}/fits.csv', index=False)

# scores and paired gains
scores, score_rows, gain_rows = {}, [], []
for tname in ('y24', 'y_ep'):
    sc = {s: Scorer(Y[tname][te_idx], m) for s, m in subsets.items()}
    for (tt, sname), p in preds.items():
        if tt != tname:
            continue
        for sub, s in sc.items():
            a = s(p)
            scores[(tname, sname, sub)] = a
            r = dict(target=tname, features=sname, subset=sub, test_rows=int(subsets[sub].sum()))
            for k, mname in enumerate(('auroc', 'logloss', 'brier')):
                r[mname] = float(a[0, k])
                r[f'{mname}_lo'], r[f'{mname}_hi'] = ci(a[1:, k])
            score_rows.append(r)
    COMPARE = [('A+crowding', 'A')]
    if tname == 'y24':
        COMPARE += [('A+S+T+crowding', 'A+S+T'), ('A+S+T', 'A')]
        COMPARE += [('A+crowding shuffled (period x asset x side)', 'A'), ('A+crowding shuffled (day x asset x side)', 'A'),
                    ('A+crowding', 'A+crowding shuffled (day x asset x side)')]
    for new, ref in COMPARE:
        for sub in subsets:
            A_, B_ = scores[(tname, new, sub)], scores[(tname, ref, sub)]
            d = A_ - B_
            g = dict(target=tname, model=new, reference=ref, subset=sub)
            for k, mname in enumerate(('auroc', 'logloss', 'brier')):
                g[f'd_{mname}'] = float(d[0, k])
                g[f'd_{mname}_lo'], g[f'd_{mname}_hi'] = ci(d[1:, k])
            g['brier_skill'] = float(1 - A_[0, 2] / B_[0, 2])
            g['brier_skill_lo'], g['brier_skill_hi'] = ci(1 - A_[1:, 2] / B_[1:, 2])
            gain_rows.append(g)
pd.DataFrame(score_rows).to_csv(f'{R}/scores.csv', index=False)
pd.DataFrame(gain_rows).to_csv(f'{R}/gains.csv', index=False)
log('scores done')

# permutation importance (y24, A+crowding, test rows)
cols = SETS['A+crowding']
model = models[('y24', 'A+crowding')]
X = F[cols].to_numpy(float)[te_idx]
y = Y['y24'][te_idx]
base = wlogloss(y, model.predict_proba(X)[:, 1], w_te)
r2 = np.random.default_rng(3)
imp = []
for gname, gcols in (('group:A', A_COLS), ('group:crowding', FAM)):
    j = [cols.index(c) for c in gcols]
    inc = []
    for _ in range(3):
        Xp = X.copy()
        Xp[:, j] = Xp[r2.permutation(len(Xp))][:, j]
        inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
    imp.append(dict(name=gname, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
for c in cols:
    j = cols.index(c)
    inc = []
    for _ in range(3):
        Xp = X.copy()
        Xp[:, j] = Xp[r2.permutation(len(Xp)), j]
        inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
    imp.append(dict(name=c, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
imp_df = pd.DataFrame(imp).sort_values('logloss_increase', ascending=False)
imp_df.to_csv(f'{R}/importance.csv', index=False)
log('importance done')

pt = rows.loc[te_idx, ['account', 'episode', 'leg_id', 't_src', 'trader', 'w', 'y24', 'y_ep', 'p_arith']].copy()
for (tname, sname), p in preds.items():
    pt[f'p_{tname}_{sname}'] = p
pt.to_parquet(f'{HERE}/work/preds_test.parquet', index=False)
json.dump(dict(fits=fits, runtime_s=time.time() - t0), open(f'{R}/eval.json', 'w'), indent=1)
G = pd.DataFrame(gain_rows)
pd.set_option('display.width', 250)
print(pd.DataFrame(score_rows).round(4).to_string())
print(G.round(4).to_string())
print(imp_df.head(25).round(5).to_string())
