"""Single-family evaluation of the "path" features: HGB on A vs A + path, composite-interaction search on held-out
training traders, test scores with 200-draw paired trader bootstrap, permutation importance.

Model, split, weights, validation traders and bootstrap are those of liquidation_hazard/fit_models.py:
HistGradientBoosting (lr 0.05, 15 leaves, min leaf 100, L2 1.0), iterations (<= 600) chosen by weighted log loss on 20%
of training traders (seed 5) and refit on all training rows; test = episodes starting Oct-Dec 2024; weights w; 200 draws
resampling whole test traders (seed 0), paired across models; in band = p_arith in [1%, 30%].

Usage: OMP_NUM_THREADS=2 python -B evaluate.py   -> work/eval_*.csv, work/eval_results.json, work/evaluate.log
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = os.path.dirname(os.path.abspath(__file__))
LH = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, LH)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, transform  # noqa: E402

W = f'{HERE}/work'
DRAWS = 200
BAND = (0.01, 0.30)
N_TOP_PAIR = 16                    # base features (by validation permutation importance) that enter pairs
ANCHORS = ['log_dist_sigma', 'log_lev', 'logit_p_arith']   # A columns allowed as the second member of a pair
N_CONFIRM = 20                     # screened candidates confirmed with a full HGB fit
GREEDY_TOL = 1e-4                  # a composite is kept only if it lowers validation log loss by more than this
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:7.1f}s]', *a, flush=True)


rows = pd.read_parquet(f'{LH}/work/rows.parquet')
FA = transform(rows)
P = pd.read_parquet(f'{HERE}/features.parquet')
assert P[['account', 'episode', 'leg_id', 't_src']].equals(rows[['account', 'episode', 'leg_id', 't_src']])
BASE = [c for c in P.columns if c.startswith('path_')]
D = pd.concat([FA[A_COLS + S_COLS + T_COLS].reset_index(drop=True), P[BASE].reset_index(drop=True)], axis=1)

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
a_idx, b_idx = tr_idx[~is_val], tr_idx[is_val]
Y = {t: rows[t].to_numpy(float) for t in ['y24', 'y_ep']}
log(f'train {len(tr_idx):,} (fit {len(a_idx):,} / validation {len(b_idx):,}), test {len(te_idx):,}; base path features {len(BASE)}')


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


PARAMS = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, early_stopping=False,
              random_state=0)


def hgb_val(X, y, cols):
    """fit on the non-validation training traders, staged validation log loss -> (best loss, iterations, model)"""
    cat = np.array([c in CATEGORICAL for c in cols])
    m = HistGradientBoostingClassifier(max_iter=600, categorical_features=cat if cat.any() else None, **PARAMS)
    m.fit(X[a_idx], y[a_idx], sample_weight=w_all[a_idx])
    losses = [wlogloss(y[b_idx], p[:, 1], w_all[b_idx]) for p in m.staged_predict_proba(X[b_idx])]
    it = max(int(np.argmin(losses)) + 1, 10)
    return float(min(losses)), it, m


def hgb_final(X, y, cols):
    best, it, _ = hgb_val(X, y, cols)
    cat = np.array([c in CATEGORICAL for c in cols])
    m = HistGradientBoostingClassifier(max_iter=it, categorical_features=cat if cat.any() else None, **PARAMS)
    m.fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], m, dict(iterations=it, val_logloss=best)


# ============================================================ 1. composite-interaction search (y24, training rows only)
y = Y['y24']
XB = D[A_COLS + BASE].to_numpy(float)
base_loss, base_it, base_m = hgb_val(XB, y, A_COLS + BASE)
log(f'A+path base: validation log loss {base_loss:.5f} at {base_it} iterations')
pv = base_m.predict_proba(XB[b_idx])[:, 1]
# validation permutation importance of the base path features (train-part model, validation rows)
r2 = np.random.default_rng(3)
vimp = {}
for j, c in enumerate(A_COLS + BASE):
    if c not in BASE:
        continue
    inc = []
    for _ in range(2):
        Xp = XB[b_idx].copy()
        Xp[:, j] = Xp[r2.permutation(len(Xp)), j]
        inc.append(wlogloss(y[b_idx], base_m.predict_proba(Xp)[:, 1], w_all[b_idx]) - wlogloss(y[b_idx], pv, w_all[b_idx]))
    vimp[c] = float(np.mean(inc))
vimp = pd.Series(vimp).sort_values(ascending=False)
vimp.to_csv(f'{W}/eval_val_importance_base.csv')
top = list(vimp.index[:N_TOP_PAIR])
log('top base features for pairs:', top)

# training-row normalisation (clip at the training 0.5 / 99.5 percentiles; robust z with training median / IQR)
NORM = {}
for c in top + ANCHORS:
    x = D[c].to_numpy(float)[tr_idx]
    lo, hi = np.nanpercentile(x, [0.5, 99.5])
    xc = np.clip(x, lo, hi)
    q1, q2, q3 = np.nanpercentile(xc, [25, 50, 75])
    NORM[c] = dict(lo=float(lo), hi=float(hi), med=float(q2), iqr=float(max(q3 - q1, 1e-9)),
                   eps=float(0.1 * np.nanmean(np.abs(xc)) + 1e-9))


def comp(a, b, op, idx=None):
    xa = D[a].to_numpy(float) if idx is None else D[a].to_numpy(float)[idx]
    xb = D[b].to_numpy(float) if idx is None else D[b].to_numpy(float)[idx]
    na, nb = NORM[a], NORM[b]
    xa, xb = np.clip(xa, na['lo'], na['hi']), np.clip(xb, nb['lo'], nb['hi'])
    if op == 'mul':
        return xa * xb
    if op == 'div':
        return xa / (np.abs(xb) + nb['eps'])
    return (xa - na['med']) / na['iqr'] - (xb - nb['med']) / nb['iqr']      # 'zdiff'


pairs = [(top[i], top[j]) for i in range(len(top)) for j in range(i + 1, len(top))] + [(c, an) for c in top for an in ANCHORS]
cands = [(a, b, op) for a, b in pairs for op in ('mul', 'div', 'zdiff')]
# screen: binned candidate as an offset-logistic correction of the out-of-sample base prediction on validation rows,
# cross-fitted over two halves of the validation traders (fit on one half, score on the other)
off = logit(np.clip(pv, 1e-6, 1 - 1e-6))
yv, wv = y[b_idx], w_all[b_idx]
vt = trader[b_idx]
half = np.isin(vt, np.random.default_rng(6).choice(np.unique(vt), len(np.unique(vt)) // 2, replace=False))


def offset_fit(bins, nb, o, yy, ww, l2=1.0, iters=30):
    beta = np.zeros(nb)
    for _ in range(iters):
        p = expit(o + beta[bins])
        g = np.bincount(bins, ww * (p - yy), nb) + l2 * beta
        h = np.bincount(bins, ww * p * (1 - p), nb) + l2
        beta -= g / h
    return beta


def screen_gain(xv, edges):
    bins = np.where(np.isnan(xv), len(edges) + 1, np.searchsorted(edges, xv))
    nb = len(edges) + 2
    gain, wsum = 0.0, 0.0
    for fit_m, sc_m in ((half, ~half), (~half, half)):
        beta = offset_fit(bins[fit_m], nb, off[fit_m], yv[fit_m], wv[fit_m])
        b0 = offset_fit(np.zeros(fit_m.sum(), int), 1, off[fit_m], yv[fit_m], wv[fit_m])
        ll_c = wlogloss(yv[sc_m], expit(off[sc_m] + beta[bins[sc_m]]), wv[sc_m])
        ll_0 = wlogloss(yv[sc_m], expit(off[sc_m] + b0[0]), wv[sc_m])
        gain += (ll_0 - ll_c) * wv[sc_m].sum()
        wsum += wv[sc_m].sum()
    return gain / wsum


scr = []
for a, b, op in cands:
    xa_fit = comp(a, b, op, a_idx)
    xa_fit = xa_fit[np.isfinite(xa_fit)]
    edges = np.unique(np.quantile(xa_fit, np.linspace(0, 1, 11)[1:-1])) if len(xa_fit) else np.array([])
    xv = comp(a, b, op, b_idx)
    xv[~np.isfinite(xv)] = np.nan
    scr.append(dict(a=a, b=b, op=op, screen_gain=screen_gain(xv, edges)))
# the base features themselves through the same screen, as a reference for what "already known" looks like
for c in top:
    x_fit = D[c].to_numpy(float)[a_idx]
    x_fit = x_fit[np.isfinite(x_fit)]
    edges = np.unique(np.quantile(x_fit, np.linspace(0, 1, 11)[1:-1]))
    scr.append(dict(a=c, b='', op='base (reference)', screen_gain=screen_gain(D[c].to_numpy(float)[b_idx], edges)))
scr = pd.DataFrame(scr).sort_values('screen_gain', ascending=False).reset_index(drop=True)
scr.to_csv(f'{W}/eval_interaction_screen.csv', index=False)
n_screened = int((scr.op != 'base (reference)').sum())
log(f'screened {n_screened} composites; top 5:\n{scr.head(5).to_string()}')

# confirm the best screened composites with a full HGB fit each (A + base + composite)
conf = []
cand_rows = scr[(scr.op != 'base (reference)') & (scr.screen_gain > 0)].head(N_CONFIRM)
CX = {}
for _, r in cand_rows.iterrows():
    name = f"pathx_{r.op}__{r.a.removeprefix('path_')}__{r.b.removeprefix('path_')}"
    CX[name] = comp(r.a, r.b, r.op)
    CX[name][~np.isfinite(CX[name])] = np.nan
    X = np.column_stack([XB, CX[name]])
    loss, it, _ = hgb_val(X, y, A_COLS + BASE + [name])
    conf.append(dict(name=name, a=r.a, b=r.b, op=r.op, screen_gain=r.screen_gain, val_logloss=loss, iterations=it,
                     improvement=base_loss - loss))
    log(f'confirm {name}: {loss:.5f} (improvement {base_loss - loss:+.5f})')
conf = pd.DataFrame(conf).sort_values('improvement', ascending=False).reset_index(drop=True) if conf else pd.DataFrame(
    columns=['name', 'improvement'])
conf.to_csv(f'{W}/eval_interaction_confirm.csv', index=False)

# greedy forward selection over the confirmed composites that individually improved validation log loss
kept, cur_loss, greedy = [], base_loss, []
for _, r in conf[conf.improvement > GREEDY_TOL].iterrows():
    X = np.column_stack([XB] + [CX[k] for k in kept + [r['name']]])
    loss, it, _ = hgb_val(X, y, A_COLS + BASE + kept + [r['name']])
    accept = loss < cur_loss - GREEDY_TOL
    greedy.append(dict(name=r['name'], val_logloss=loss, previous=cur_loss, accepted=bool(accept)))
    log(f'greedy {r["name"]}: {loss:.5f} vs {cur_loss:.5f} -> {"keep" if accept else "drop"}')
    if accept:
        kept.append(r['name'])
        cur_loss = loss
pd.DataFrame(greedy).to_csv(f'{W}/eval_interaction_greedy.csv', index=False)
n_hgb_search = len(conf) + len(greedy) + 1
log(f'kept composites: {kept}; HGB fits in the search: {n_hgb_search}')
for k in kept:
    D[k] = CX[k]
FAMILY = BASE + kept
# write the kept composites into features.parquet as well (they are part of the family)
if kept:
    P2 = pd.read_parquet(f'{HERE}/features.parquet')
    for k in kept:
        P2[k] = CX[k]
    P2.to_parquet(f'{HERE}/features.parquet', index=False)

# ============================================================ 2. final fits and test predictions
SETS = {'A': A_COLS, 'A+path(base)': A_COLS + BASE, 'A+path': A_COLS + FAMILY,
        'A+S+T': A_COLS + S_COLS + T_COLS, 'A+S+T+path': A_COLS + S_COLS + T_COLS + FAMILY}
if not kept:
    del SETS['A+path(base)']
preds, fits, models = {}, [], {}
for tname, sets in (('y24', list(SETS)), ('y_ep', ['A', 'A+path'])):
    for s in sets:
        cols = SETS[s]
        p, m, info = hgb_final(D[cols].to_numpy(float), Y[tname], cols)
        preds[(tname, s)], models[(tname, s)] = p, m
        fits.append(dict(target=tname, features=s, n_features=len(cols), **info))
        log(f'final {tname} {s}: {info}')
pd.DataFrame(fits).to_csv(f'{W}/eval_fits.csv', index=False)
pd.DataFrame({f'{t}|{s}': p for (t, s), p in preds.items()}).assign(row=te_idx).to_parquet(f'{W}/eval_preds_test.parquet')

# ============================================================ 3. bootstrap scoring (as fit_models.py)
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
    def __init__(self, yy, mask):
        self.y, self.mask = yy[mask], mask
        self.W = counts[:, code[mask]] * w_te[mask]

    def __call__(self, p):
        p = np.clip(p[self.mask], 1e-6, 1 - 1e-6)
        yy = self.y
        u, inv = np.unique(p, return_inverse=True)
        ll_i = -(yy * np.log(p) + (1 - yy) * np.log(1 - p))
        br_i = (p - yy) ** 2
        out = []
        for w in self.W:
            pos = np.bincount(inv, w * yy, len(u))
            neg = np.bincount(inv, w * (1 - yy), len(u))
            below = np.cumsum(neg) - neg
            auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()) if pos.sum() > 0 and neg.sum() > 0 else np.nan
            out.append((auc, (w * ll_i).sum() / w.sum(), (w * br_i).sum() / w.sum()))
        return np.array(out)


p_ar = rows.p_arith.to_numpy()[te_idx]
has_path = np.isfinite(P['path_mae_C'].to_numpy()[te_idx])
subsets = dict(all=np.ones(len(te_idx), bool), in_band=(p_ar >= BAND[0]) & (p_ar <= BAND[1]),
               add_with_path=has_path, fresh_or_no_path=~has_path)
scores, score_rows = {}, []
for tname in ('y24', 'y_ep'):
    yy = Y[tname][te_idx]
    for sub, mask in subsets.items():
        sc = Scorer(Y[tname][te_idx], mask)
        for (t, s), p in preds.items():
            if t != tname:
                continue
            a = sc(p)
            scores[(t, s, sub)] = a
            r = dict(target=t, features=s, subset=sub, test_rows=int(mask.sum()),
                     prevalence=float(np.average(yy[mask], weights=w_te[mask])))
            for k, mname in enumerate(('auroc', 'logloss', 'brier')):
                r[mname] = float(a[0, k])
                r[f'{mname}_lo'], r[f'{mname}_hi'] = ci(a[1:, k])
            score_rows.append(r)
pd.DataFrame(score_rows).to_csv(f'{W}/eval_scores.csv', index=False)
COMPARE = [('A+path', 'A'), ('A+path(base)', 'A'), ('A+path', 'A+path(base)'), ('A+S+T', 'A'), ('A+S+T+path', 'A+S+T'),
           ('A+path', 'A+S+T')]
gain_rows = []
for tname in ('y24', 'y_ep'):
    for sub in subsets:
        for sa, sb in COMPARE:
            if (tname, sa, sub) not in scores or (tname, sb, sub) not in scores:
                continue
            A_, B_ = scores[(tname, sa, sub)], scores[(tname, sb, sub)]
            d = A_ - B_
            g = dict(target=tname, subset=sub, comparison=f'{sa} - {sb}')
            for k, mname in enumerate(('auroc', 'logloss', 'brier')):
                g[f'd_{mname}'] = float(d[0, k])
                g[f'd_{mname}_lo'], g[f'd_{mname}_hi'] = ci(d[1:, k])
            g['brier_skill'] = float(1 - A_[0, 2] / B_[0, 2])
            g['brier_skill_lo'], g['brier_skill_hi'] = ci(1 - A_[1:, 2] / B_[1:, 2])
            gain_rows.append(g)
pd.DataFrame(gain_rows).to_csv(f'{W}/eval_gains.csv', index=False)
log('scores and gains done')

# ============================================================ 4. permutation importance on the test rows (y24, A+path)
m = models[('y24', 'A+path')]
cols = SETS['A+path']
X = D[cols].to_numpy(float)[te_idx]
yy = Y['y24'][te_idx]
base = wlogloss(yy, m.predict_proba(X)[:, 1], w_te)
r3 = np.random.default_rng(3)
imp = []
for gname, gcols in (('A (group)', A_COLS), ('path (group)', FAMILY)):
    j = [cols.index(c) for c in gcols]
    inc = []
    for _ in range(5):
        Xp = X.copy()
        Xp[:, j] = Xp[r3.permutation(len(Xp))][:, j]
        inc.append(wlogloss(yy, m.predict_proba(Xp)[:, 1], w_te) - base)
    imp.append(dict(level='group', name=gname, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
for c in FAMILY:
    j = cols.index(c)
    inc = []
    for _ in range(3):
        Xp = X.copy()
        Xp[:, j] = Xp[r3.permutation(len(Xp)), j]
        inc.append(wlogloss(yy, m.predict_proba(Xp)[:, 1], w_te) - base)
    imp.append(dict(level='feature', name=c, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
imp = pd.DataFrame(imp)
imp.to_csv(f'{W}/eval_importance.csv', index=False)
log('importance done')

json.dump(dict(base_val_logloss=base_loss, base_iterations=base_it, top_pair_features=top, anchors=ANCHORS,
               n_pairs=len(pairs), n_screened=n_screened, n_confirmed=len(conf), n_greedy=len(greedy), kept=kept,
               hgb_fits_in_search=n_hgb_search, family=FAMILY, runtime_s=time.time() - t0),
          open(f'{W}/eval_results.json', 'w'), indent=1)
pd.set_option('display.width', 250)
print(pd.DataFrame(score_rows).round(4).to_string())
print(pd.DataFrame(gain_rows).round(4).to_string())
print(imp.sort_values('logloss_increase', ascending=False).head(25).to_string())
log('done')
