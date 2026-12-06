"""Fit and score the liquidation-hazard models WITH THE ORDER (O) BLOCK on the decision rows (work/rows.parquet).

Copied from ../liquidation_hazard/fit_models.py; the code paths and settings are unchanged (same split, validation
traders, weights, hyperparameters, bootstrap draws, scorer, calibration, importance, trait placebo and capture code).
Changes, all additive: the feature sets add A+S+T+O and A+O (stops_model.SETS); the scorer also returns the
base-rate entropy H0 of the scored subset and the share of it a model explains, (H0 - log loss) / H0; extra test
subsets (V2 rows, rows with / without a live stop-loss); extra paired comparisons; permutation importance also for
the A+S+T+O model with the O group; a second placebo with the O columns shuffled across decisions within the same
leverage-decile x day cell (A+S+T+O refit on the shuffled rows and compared with the true A+S+T); the A+S+T+O, A+O
and arithmetic-only logistic rankings added to the static decision value. The A, A+S and A+S+T results reproduce
../liquidation_hazard bit for bit (checked in sanity.py).

Original description:

Split by episode start: train 2024-07-01 .. 2024-09-30 (20% of training traders held out for model selection),
test 2024-10-01 .. 2024-12-31. Weights: each trader counts at most 10 decisions per period (a decision touching two
legs splits its weight). Models: L2 logistic (standardized, clipped, missing indicators, one-hot hour/weekday/order
kind; C chosen on the validation traders) and HistGradientBoosting (iterations chosen on the validation traders,
then refit on all training rows). Nested feature sets A (arithmetic), A+S (state), A+S+T (trader trait); arithmetic
baselines: the raw 24 h first-passage probability and the same probability recalibrated by a one-variable logistic
fit on the training rows. Metrics on the test rows: weighted AUROC, log loss, Brier, Brier skill; 200 whole-trader
bootstrap draws of the test set, paired across models. Also: in-band skill (arithmetic probability in [1%, 30%]),
calibration, grouped and per-feature permutation importance, a placebo with trait columns shuffled across traders,
and the static decision value of each score at clipping budgets.

Usage: python -B fit_models.py [embargo] [smoke]
  embargo: drop training episodes that end after 2024-09-30; smoke: a 10% trader subsample, fewer draws.
Writes results/*.csv, results/tables{TAG}.md, work/models{TAG}.pkl, work/preds_test{TAG}.parquet, feature_spec.json.
"""
import json
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stops_model import A_COLS, CATEGORICAL, GROUPS, O_COLS, S_COLS, SETS, T_COLS, fit_prep, lr_design, transform  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
W, R = os.environ.get('STOPS_WORK', f'{HERE}/work'), os.environ.get('STOPS_RESULTS', f'{HERE}/results')
EMBARGO = 'embargo' in sys.argv[1:]
SMOKE = 'smoke' in sys.argv[1:]
SCALE = next((float(a.split('=', 1)[1]) for a in sys.argv[1:] if a.startswith('scale=')), None)   # as ../liquidation_hazard/fit_models.py
TAG = ('_embargo' if EMBARGO else '') + ('_smoke' if SMOKE else '') + (f'_scale{SCALE:g}' if SCALE is not None else '')
JULY1, DAY_MS = 1719792000000, 86_400_000     # 2024-07-01 00:00 UTC
DRAWS = 40 if SMOKE else 200
TARGETS = ['y24', 'y_ep', 'y_half']
MODELS = ['logistic', 'hgb']
BAND = (0.01, 0.30)
BUDGETS = (0.05, 0.10, 0.20)
t0 = time.time()
os.makedirs(R, exist_ok=True)

rows = pd.read_parquet(f'{W}/rows.parquet')
if SMOKE:
    keep = np.random.default_rng(1).random(rows.trader.max() + 1) < 0.1
    rows = rows[keep[rows.trader.to_numpy()]].reset_index(drop=True)
F = transform(rows)
train = (rows.period == 'train').to_numpy()
test = (rows.period == 'test').to_numpy()
TRAIN_START = int(rows.start_ms[train].min())
if SCALE is not None:   # the same walk as ../liquidation_hazard/fit_models.py, so both start on the same day
    start = rows.start_ms.to_numpy()
    base = int((train & (start >= JULY1)).sum())
    need, d = SCALE * base, JULY1
    while (train & (start >= d)).sum() < need:
        d -= DAY_MS
        if d < start[train].min():
            raise SystemExit(f'scale={SCALE:g} needs {need:,.0f} training rows; the row file holds {train.sum():,}')
    TRAIN_START = d
    train = train & (start >= d)
    print(f'scale {SCALE:g}: training episodes start {pd.Timestamp(d, unit="ms", tz="UTC").date()} .. 2024-09-30, '
          f'{train.sum():,} rows = {train.sum() / base:.3f} x July-September ({base:,})', flush=True)
if EMBARGO:
    train = train & rows.embargo_ok.to_numpy()
tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
w_all = rows.w.to_numpy()
w_tr, w_te = w_all[tr_idx], w_all[te_idx]
trader = rows.trader.to_numpy()
rng = np.random.default_rng(5)
tr_traders = np.unique(trader[tr_idx])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in trader[tr_idx]])
Y = {t: rows[t].to_numpy(float) for t in TARGETS + ['y_sim24']}
print(f'train rows {len(tr_idx):,} ({len(tr_traders):,} traders), test rows {len(te_idx):,} '
      f'({len(np.unique(trader[te_idx])):,} traders){" embargo" if EMBARGO else ""}', flush=True)


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


def fit_lr(cols, y, Fx=None):
    Fx = F if Fx is None else Fx
    a, b = tr_idx[~is_val], tr_idx[is_val]
    prep = fit_prep(Fx.iloc[a], cols)
    Xa, Xb = lr_design(Fx.iloc[a], cols, prep), lr_design(Fx.iloc[b], cols, prep)
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[a], sample_weight=w_tr[~is_val])
        ll = wlogloss(y[b], m.predict_proba(Xb)[:, 1], w_tr[is_val])
        if best is None or ll < best[0]:
            best = (ll, C)
    prep = fit_prep(Fx.iloc[tr_idx], cols)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(lr_design(Fx.iloc[tr_idx], cols, prep), y[tr_idx], sample_weight=w_tr)
    p = m.predict_proba(lr_design(Fx.iloc[te_idx], cols, prep))[:, 1]
    return p, dict(model=m, prep=prep, cols=cols), dict(C=best[1], val_logloss=best[0])


def fit_hgb(cols, y, Fx=None):
    Fx = F if Fx is None else Fx
    X = Fx[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                  categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
    a, b = tr_idx[~is_val], tr_idx[is_val]
    m = HistGradientBoostingClassifier(max_iter=150 if SMOKE else 600, **params).fit(X[a], y[a], sample_weight=w_tr[~is_val])
    losses = [wlogloss(y[b], p[:, 1], w_tr[is_val]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], m, dict(iterations=it, val_logloss=float(min(losses)))


# ---------- bootstrap machinery (test rows) ----------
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
    """AUROC, log loss, Brier (weighted) on a subset of the test rows, point estimate + bootstrap draws."""

    def __init__(self, y, mask):
        self.y, self.mask = y[mask], mask
        self.W = counts[:, code[mask]] * w_te[mask]           # (1 + draws) x n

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
            ll = (w * ll_i).sum() / w.sum()
            pi = np.clip((w * y).sum() / w.sum(), 1e-9, 1 - 1e-9)
            h0 = -(pi * np.log(pi) + (1 - pi) * np.log(1 - pi))       # base-rate entropy of the scored rows (nats)
            out.append((auc, ll, (w * br_i).sum() / w.sum(), h0, (h0 - ll) / h0))
        return np.array(out)


METRICS = ('auroc', 'logloss', 'brier')
p_arith_te = rows.p_arith.to_numpy()[te_idx]
subsets = dict(all=np.ones(len(te_idx), bool),
               in_band=(p_arith_te >= BAND[0]) & (p_arith_te <= BAND[1]),
               with_history=rows.t_n_prev.to_numpy()[te_idx] > 0,
               no_history=rows.t_n_prev.to_numpy()[te_idx] == 0,
               v2=rows.protocol.eq('v2').to_numpy()[te_idx],
               sl_live=rows.o_sl_live.to_numpy()[te_idx] == 1,
               v2_no_sl=rows.o_sl_live.to_numpy()[te_idx] == 0)

preds, fits, scores, bundle = {}, [], {}, {}
for tname in TARGETS:
    y = Y[tname]
    sc = {s: Scorer(y[te_idx], m) for s, m in subsets.items()}
    # arithmetic baselines
    preds[(tname, 'arith_raw', 'formula')] = p_arith_te
    p0, m0, i0 = fit_lr(['logit_p_arith'], y)
    preds[(tname, 'arith_cal', 'logistic')] = p0
    bundle[(tname, 'arith_cal', 'logistic')] = m0
    fits.append(dict(target=tname, features='arith_cal', model='logistic', n_features=1, **i0))
    for sname, cols in SETS.items():
        p_lr, m_lr, i_lr = fit_lr(cols, y)
        p_h, m_h, i_h = fit_hgb(cols, y)
        preds[(tname, sname, 'logistic')], preds[(tname, sname, 'hgb')] = p_lr, p_h
        bundle[(tname, sname, 'logistic')], bundle[(tname, sname, 'hgb')] = m_lr, m_h
        fits.append(dict(target=tname, features=sname, model='logistic', n_features=len(cols), **i_lr))
        fits.append(dict(target=tname, features=sname, model='hgb', n_features=len(cols), **i_h))
        print(f'{tname} {sname} fitted {time.time() - t0:.0f}s', flush=True)
    for key, p in preds.items():
        if key[0] != tname:
            continue
        for sub, s in sc.items():
            scores[(*key, sub)] = s(p)

# the simulated-liquidation check: the primary model scored against the as-traded simulated 24 h label
sim_scores = {}
sc_sim = Scorer(Y['y_sim24'][te_idx], subsets['all'])
for key in [('y24', 'arith_cal', 'logistic'), ('y24', 'A', 'hgb'), ('y24', 'A+S+T', 'hgb'), ('y24', 'A+S+T', 'logistic')]:
    sim_scores[key] = sc_sim(preds[key])

# ---------- tables: scores and paired gains ----------
score_rows = []
for (tname, sname, mname, sub), a in scores.items():
    r = dict(target=tname, features=sname, model=mname, subset=sub, test_rows=int(subsets[sub].sum()),
             prevalence=float(np.average(Y[tname][te_idx][subsets[sub]], weights=w_te[subsets[sub]])))
    for k, m in enumerate(METRICS):
        r[m] = float(a[0, k])
        r[f'{m}_lo'], r[f'{m}_hi'] = ci(a[1:, k])
    r['h0'] = float(a[0, 3])
    r['info_explained'] = float(a[0, 4])
    r['info_explained_lo'], r['info_explained_hi'] = ci(a[1:, 4])
    score_rows.append(r)
for key, a in sim_scores.items():
    r = dict(target='y_sim24 (check)', features=key[1], model=key[2], subset='all', test_rows=len(te_idx),
             prevalence=float(np.average(Y['y_sim24'][te_idx], weights=w_te)))
    for k, m in enumerate(METRICS):
        r[m] = float(a[0, k])
        r[f'{m}_lo'], r[f'{m}_hi'] = ci(a[1:, k])
    score_rows.append(r)
scores_df = pd.DataFrame(score_rows)
scores_df.to_csv(f'{R}/scores{TAG}.csv', index=False)

COMPARE = [(('A', 'logistic'), ('arith_cal', 'logistic'), 'A over the calibrated arithmetic score'),
           (('A', 'hgb'), ('arith_cal', 'logistic'), 'A (HGB) over the calibrated arithmetic score'),
           (('A+S', 'logistic'), ('A', 'logistic'), 'state over arithmetic'),
           (('A+S', 'hgb'), ('A', 'hgb'), 'state over arithmetic'),
           (('A+S+T', 'logistic'), ('A+S', 'logistic'), 'trader trait over arithmetic + state'),
           (('A+S+T', 'hgb'), ('A+S', 'hgb'), 'trader trait over arithmetic + state'),
           (('A+S+T', 'logistic'), ('A', 'logistic'), 'state + trait over arithmetic'),
           (('A+S+T', 'hgb'), ('A', 'hgb'), 'state + trait over arithmetic'),
           (('A+S+T', 'hgb'), ('arith_cal', 'logistic'), 'full model over the calibrated arithmetic score'),
           (('A+S+T', 'hgb'), ('arith_raw', 'formula'), 'full model over the raw arithmetic score'),
           (('A+S+T', 'hgb'), ('A+S+T', 'logistic'), 'HGB over logistic, full set'),
           (('A+S+T+O', 'hgb'), ('A+S+T', 'hgb'), 'orders over arithmetic + state + trait'),
           (('A+S+T+O', 'logistic'), ('A+S+T', 'logistic'), 'orders over arithmetic + state + trait'),
           (('A+O', 'hgb'), ('A', 'hgb'), 'orders over arithmetic'),
           (('A+O', 'logistic'), ('A', 'logistic'), 'orders over arithmetic'),
           (('A+S+T+O', 'hgb'), ('arith_cal', 'logistic'), 'full model with orders over the calibrated arithmetic score'),
           (('A+S+T+O', 'logistic'), ('arith_cal', 'logistic'), 'full model with orders over the calibrated arithmetic score'),
           (('A+O', 'hgb'), ('arith_cal', 'logistic'), 'arithmetic + orders over the calibrated arithmetic score'),
           (('A+O', 'logistic'), ('arith_cal', 'logistic'), 'arithmetic + orders over the calibrated arithmetic score'),
           (('A+S+T+O', 'hgb'), ('A', 'logistic'), 'full model with orders over the arithmetic-only logistic'),
           (('A+S+T+O', 'logistic'), ('A', 'logistic'), 'full model with orders over the arithmetic-only logistic'),
           (('A+S+T', 'hgb'), ('A', 'logistic'), 'full model over the arithmetic-only logistic'),
           (('A+S+T+O', 'hgb'), ('A+S+T+O', 'logistic'), 'HGB over logistic, full set with orders'),
           (('A+S+T+O', 'hgb'), ('A+O', 'hgb'), 'state + trait over arithmetic + orders'),
           (('A+S+T+O', 'logistic'), ('A+O', 'logistic'), 'state + trait over arithmetic + orders')]
gain_rows = []
for tname in TARGETS:
    for sub in subsets:
        for (sa, ma), (sb, mb), lab in COMPARE:
            A_, B_ = scores[(tname, sa, ma, sub)], scores[(tname, sb, mb, sub)]
            d = A_ - B_
            g = dict(target=tname, subset=sub, comparison=f'{sa}/{ma} - {sb}/{mb}', meaning=lab)
            for k, m in enumerate(METRICS):
                g[f'd_{m}'] = float(d[0, k])
                g[f'd_{m}_lo'], g[f'd_{m}_hi'] = ci(d[1:, k])
            g['brier_skill'] = float(1 - A_[0, 2] / B_[0, 2])
            g['brier_skill_lo'], g['brier_skill_hi'] = ci(1 - A_[1:, 2] / B_[1:, 2])
            gain_rows.append(g)
gains_df = pd.DataFrame(gain_rows)
gains_df.to_csv(f'{R}/gains{TAG}.csv', index=False)
print(f'scores and gains done {time.time() - t0:.0f}s', flush=True)

# ---------- calibration (test rows, all) ----------
cal_rows, cal_bins = [], []
for key in [('y24', 'arith_raw', 'formula'), ('y24', 'arith_cal', 'logistic'), ('y24', 'A', 'hgb'), ('y24', 'A+S+T', 'logistic'), ('y24', 'A+S+T', 'hgb'),
            ('y_ep', 'A+S+T', 'hgb'), ('y_half', 'A+S+T', 'hgb'),
            ('y24', 'A', 'logistic'), ('y24', 'A+S+T+O', 'logistic'), ('y24', 'A+S+T+O', 'hgb'), ('y24', 'A+O', 'logistic'), ('y24', 'A+O', 'hgb'),
            ('y_ep', 'A+S+T+O', 'hgb'), ('y_half', 'A+S+T+O', 'hgb')]:
    p, y = np.clip(preds[key], 1e-6, 1 - 1e-6), Y[key[0]][te_idx]
    o = np.argsort(p)
    cw = np.cumsum(w_te[o]) / w_te.sum()
    b = np.minimum((cw * 10).astype(int), 9)
    ece = 0.0
    for j in range(10):
        m = o[b == j]
        pm, ym, wm = np.average(p[m], weights=w_te[m]), np.average(y[m], weights=w_te[m]), w_te[m].sum()
        ece += wm / w_te.sum() * abs(pm - ym)
        cal_bins.append(dict(target=key[0], features=key[1], model=key[2], bin=j, weight=float(wm), pred=float(pm), obs=float(ym),
                             n=int(len(m)), p_lo=float(p[m].min()), p_hi=float(p[m].max())))
    z = np.log(p / (1 - p))
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(z[:, None], y, sample_weight=w_te)
    cal_rows.append(dict(target=key[0], features=key[1], model=key[2], ece=float(ece), slope=float(lr.coef_[0, 0]),
                         intercept=float(lr.intercept_[0]), mean_pred=float(np.average(p, weights=w_te)),
                         base_rate=float(np.average(y, weights=w_te))))
pd.DataFrame(cal_rows).to_csv(f'{R}/calibration{TAG}.csv', index=False)
pd.DataFrame(cal_bins).to_csv(f'{R}/calibration_bins{TAG}.csv', index=False)

# ---------- permutation importance (HGB A+S+T, y24, test rows) ----------
imp_rows = []
for tname in TARGETS:
    model = bundle[(tname, 'A+S+T', 'hgb')]
    cols = SETS['A+S+T']
    HGROUPS = {g: c for g, c in GROUPS.items() if g != 'O'}
    X = F[cols].to_numpy(float)[te_idx]
    y = Y[tname][te_idx]
    base = wlogloss(y, model.predict_proba(X)[:, 1], w_te)
    r2 = np.random.default_rng(3)
    for gname, gcols in HGROUPS.items():
        j = [cols.index(c) for c in gcols]
        inc = []
        for _ in range(5):
            Xp = X.copy()
            Xp[:, j] = Xp[r2.permutation(len(Xp))][:, j]
            inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
        imp_rows.append(dict(target=tname, level='group', name=gname, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
    if tname == 'y24':
        for c in cols:
            j = cols.index(c)
            inc = []
            for _ in range(3):
                Xp = X.copy()
                Xp[:, j] = Xp[r2.permutation(len(Xp)), j]
                inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
            imp_rows.append(dict(target=tname, level='feature', name=c, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
for r_ in imp_rows:
    r_['model'] = 'hgb A+S+T'
r2o = np.random.default_rng(13)
GROUPS_O = dict(GROUPS, O_position=O_COLS[:6], O_trader=O_COLS[6:])
for tname in TARGETS:
    model = bundle[(tname, 'A+S+T+O', 'hgb')]
    cols = SETS['A+S+T+O']
    X = F[cols].to_numpy(float)[te_idx]
    y = Y[tname][te_idx]
    base = wlogloss(y, model.predict_proba(X)[:, 1], w_te)
    for gname, gcols in GROUPS_O.items():
        j = [cols.index(c) for c in gcols]
        inc = []
        for _ in range(5):
            Xp = X.copy()
            Xp[:, j] = Xp[r2o.permutation(len(Xp))][:, j]
            inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
        imp_rows.append(dict(target=tname, level='group', name=gname, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc)), model='hgb A+S+T+O'))
    if tname == 'y24':
        for c in cols:
            j = cols.index(c)
            inc = []
            for _ in range(3):
                Xp = X.copy()
                Xp[:, j] = Xp[r2o.permutation(len(Xp)), j]
                inc.append(wlogloss(y, model.predict_proba(Xp)[:, 1], w_te) - base)
            imp_rows.append(dict(target=tname, level='feature', name=c, logloss_increase=float(np.mean(inc)), sd=float(np.std(inc)), model='hgb A+S+T+O'))
imp_df = pd.DataFrame(imp_rows)
imp_df.to_csv(f'{R}/importance{TAG}.csv', index=False)
print(f'calibration and importance done {time.time() - t0:.0f}s', flush=True)

# ---------- placebo: trait columns shuffled across traders (within each period) ----------
F_sh = F.copy()
prng = np.random.default_rng(11)
for idx in (tr_idx, te_idx):
    tr_u, inv = np.unique(trader[idx], return_inverse=True)
    partner = prng.permutation(len(tr_u))                      # trader i takes its traits from trader partner[i]
    by_trader = [idx[inv == i] for i in range(len(tr_u))]
    rank = np.zeros(len(idx), int)
    for i in range(len(tr_u)):
        rank[inv == i] = np.arange(len(by_trader[i]))
    src = np.array([by_trader[partner[inv[r]]][rank[r] % len(by_trader[partner[inv[r]]])] for r in range(len(idx))])
    F_sh.loc[F_sh.index[idx], T_COLS] = F[T_COLS].to_numpy()[src]
placebo_rows = []
for tname in TARGETS:
    y = Y[tname]
    sc_all = Scorer(y[te_idx], subsets['all'])
    sc_hist = Scorer(y[te_idx], subsets['with_history'])
    for mname, fitter in (('logistic', fit_lr), ('hgb', fit_hgb)):
        p_sh = fitter(SETS['A+S+T'], y, F_sh)[0]
        for sub, s in (('all', sc_all), ('with_history', sc_hist)):
            a_sh, a_true, a_as = s(p_sh), scores[(tname, 'A+S+T', mname, sub)], scores[(tname, 'A+S', mname, sub)]
            d_sh, d_true = a_sh - a_as, a_true - a_as
            placebo_rows.append(dict(target=tname, model=mname, subset=sub,
                                     brier_skill_true=float(1 - a_true[0, 2] / a_as[0, 2]), brier_skill_true_lo=ci(1 - a_true[1:, 2] / a_as[1:, 2])[0],
                                     brier_skill_true_hi=ci(1 - a_true[1:, 2] / a_as[1:, 2])[1],
                                     brier_skill_shuffled=float(1 - a_sh[0, 2] / a_as[0, 2]), brier_skill_shuffled_lo=ci(1 - a_sh[1:, 2] / a_as[1:, 2])[0],
                                     brier_skill_shuffled_hi=ci(1 - a_sh[1:, 2] / a_as[1:, 2])[1],
                                     d_auroc_true=float(d_true[0, 0]), d_auroc_shuffled=float(d_sh[0, 0]),
                                     d_logloss_true=float(d_true[0, 1]), d_logloss_shuffled=float(d_sh[0, 1]),
                                     auroc_shuffled=float(a_sh[0, 0]), auroc_true=float(a_true[0, 0]), auroc_AS=float(a_as[0, 0])))
    print(f'placebo {tname} done {time.time() - t0:.0f}s', flush=True)
pd.DataFrame(placebo_rows).to_csv(f'{R}/placebo{TAG}.csv', index=False)

# ---------- placebo 2: O columns shuffled across decisions within the same leverage-decile x day cell ----------
# Every row takes the whole O block (all O columns jointly) of a random row in its cell (a permutation within the cell),
# so the O block keeps its distribution given leverage and day but is unrelated to the row's own orders. A+S+T+O is
# refit on the shuffled training rows and scored on the shuffled test rows against the true A+S+T.
lev_dec = pd.qcut(rows.lev.rank(method='first'), 10, labels=False).to_numpy()
day = (rows.t_dec.to_numpy() // 86_400_000)
cell = pd.factorize(pd.Series(lev_dec).astype(str) + '|' + pd.Series(day).astype(str))[0]
orng = np.random.default_rng(17)
order_cell = np.lexsort((np.arange(len(rows)), cell))
order_perm = np.lexsort((orng.random(len(rows)), cell))
F_osh = F.copy()
Ovals = F[O_COLS].to_numpy()
newO = np.empty_like(Ovals)
newO[order_cell] = Ovals[order_perm]
F_osh[O_COLS] = newO
assert (cell[order_cell] == cell[order_perm]).all()
oplacebo_rows = []
for tname in TARGETS:
    y = Y[tname]
    for mname, fitter in (('logistic', fit_lr), ('hgb', fit_hgb)):
        p_sh = fitter(SETS['A+S+T+O'], y, F_osh)[0]
        for sub in ('all', 'v2'):
            s = Scorer(y[te_idx], subsets[sub])
            a_sh, a_true, a_ast = s(p_sh), scores[(tname, 'A+S+T+O', mname, sub)], scores[(tname, 'A+S+T', mname, sub)]
            oplacebo_rows.append(dict(target=tname, model=mname, subset=sub,
                                      brier_skill_true=float(1 - a_true[0, 2] / a_ast[0, 2]), brier_skill_true_lo=ci(1 - a_true[1:, 2] / a_ast[1:, 2])[0],
                                      brier_skill_true_hi=ci(1 - a_true[1:, 2] / a_ast[1:, 2])[1],
                                      brier_skill_shuffled=float(1 - a_sh[0, 2] / a_ast[0, 2]), brier_skill_shuffled_lo=ci(1 - a_sh[1:, 2] / a_ast[1:, 2])[0],
                                      brier_skill_shuffled_hi=ci(1 - a_sh[1:, 2] / a_ast[1:, 2])[1],
                                      d_auroc_true=float(a_true[0, 0] - a_ast[0, 0]), d_auroc_true_lo=ci(a_true[1:, 0] - a_ast[1:, 0])[0],
                                      d_auroc_true_hi=ci(a_true[1:, 0] - a_ast[1:, 0])[1],
                                      d_auroc_shuffled=float(a_sh[0, 0] - a_ast[0, 0]), d_auroc_shuffled_lo=ci(a_sh[1:, 0] - a_ast[1:, 0])[0],
                                      d_auroc_shuffled_hi=ci(a_sh[1:, 0] - a_ast[1:, 0])[1],
                                      auroc_AST=float(a_ast[0, 0]), auroc_true=float(a_true[0, 0]), auroc_shuffled=float(a_sh[0, 0])))
    print(f'O placebo {tname} done {time.time() - t0:.0f}s', flush=True)
pd.DataFrame(oplacebo_rows).to_csv(f'{R}/placebo_orders{TAG}.csv', index=False)

# ---------- static decision value at clipping budgets (test rows) ----------
notional_te = rows.order_notional.to_numpy()[te_idx]
y24_te, yep_te = Y['y24'][te_idx], Y['y_ep'][te_idx]
liq_coll_te = rows.liq_coll.to_numpy()[te_idx] * (yep_te > 0)
liq_coll24_te = rows.liq_coll.to_numpy()[te_idx] * (yep_te > 0) * (y24_te > 0)
destroyed_liq_te = rows.leg_destroyed.to_numpy()[te_idx] * (yep_te > 0)
leg_key = (rows.account + '|' + rows.episode.astype(str) + '|' + rows.leg_id).to_numpy()[te_idx]
crng = np.random.default_rng(7)
jitter = crng.random(len(te_idx)) * 1e-9
SCORES = {'hgb A+S+T': preds[('y24', 'A+S+T', 'hgb')], 'hgb A+S': preds[('y24', 'A+S', 'hgb')], 'hgb A': preds[('y24', 'A', 'hgb')],
          'logistic A+S+T': preds[('y24', 'A+S+T', 'logistic')],
          'hgb A+S+T+O': preds[('y24', 'A+S+T+O', 'hgb')], 'logistic A+S+T+O': preds[('y24', 'A+S+T+O', 'logistic')],
          'hgb A+O': preds[('y24', 'A+O', 'hgb')], 'logistic A': preds[('y24', 'A', 'logistic')],
          'distance/sigma (closest first)': -rows.dist_sigma.to_numpy()[te_idx],   # same ranking as the first-passage probability
          'leverage S/C (highest first)': rows.lev.to_numpy()[te_idx],
          'random': crng.random(len(te_idx)),
          'oracle (y24)': y24_te + 1e-3 * (liq_coll24_te / max(liq_coll24_te.max(), 1e-9))}


def capture(score, by_notional, chunk=40):
    """Share of weighted y24 / y_ep decisions, liquidated-leg collateral and destroyed liquidated collateral captured
    by clipping the top `budget` share of weighted decisions (or of weighted notional). Rows: point + draws."""
    o = np.argsort(-(score + jitter), kind='stable')
    unit = (notional_te if by_notional else np.ones(len(o)))[o]
    vals = np.vstack([y24_te[o], yep_te[o], liq_coll_te[o], liq_coll24_te[o], destroyed_liq_te[o], notional_te[o], np.ones(len(o))])
    out = np.zeros((len(counts), len(BUDGETS), vals.shape[0]))
    for s in range(0, len(counts), chunk):
        Wd = counts[s:s + chunk][:, code[o]] * w_te[o]
        cum = np.cumsum(Wd * unit, axis=1)
        tot = cum[:, -1:]
        for bi, b in enumerate(BUDGETS):
            cut = np.argmax(cum >= b * tot, axis=1)
            for vi in range(vals.shape[0]):
                cv = np.cumsum(Wd * vals[vi], axis=1)
                out[s:s + chunk, bi, vi] = cv[np.arange(len(cut)), cut] / cv[:, -1]
    return out, o


cap_rows, cap_arrays = [], {}
for by_notional in (False, True):
    for name, score in SCORES.items():
        arr, o = capture(score, by_notional)
        cap_arrays[(name, by_notional)] = arr
        for bi, b in enumerate(BUDGETS):
            r = dict(budget_on='notional' if by_notional else 'decisions', budget=b, score=name)
            for vi, vname in enumerate(['y24_captured', 'y_ep_captured', 'liq_coll_captured', 'liq_coll24_captured',
                                        'destroyed_liq_captured', 'notional_clipped', 'decisions_clipped']):
                r[vname] = float(arr[0, bi, vi])
                r[f'{vname}_lo'], r[f'{vname}_hi'] = ci(arr[1:, bi, vi])
            # leg-level: a liquidated leg counts as captured when any of its decisions is clipped (point estimate)
            Wp = w_te[o]
            cum = np.cumsum(Wp * (notional_te[o] if by_notional else 1.0))
            cut = int(np.argmax(cum >= b * cum[-1]))
            clipped = set(leg_key[o[:cut + 1]])
            legs = pd.DataFrame(dict(leg=leg_key, w=w_te, y=yep_te)).groupby('leg').agg(w=('w', 'first'), y=('y', 'max'))
            legs = legs[legs.y > 0]
            r['liq_legs_captured'] = float(legs.w[legs.index.isin(clipped)].sum() / legs.w.sum())
            cap_rows.append(r)
cap_df = pd.DataFrame(cap_rows)
cap_df.to_csv(f'{R}/capture{TAG}.csv', index=False)
# paired differences against leverage-only and against hgb A at the same budget
diff_rows = []
for by_notional in (False, True):
    for name in ['hgb A+S+T', 'hgb A+S', 'hgb A', 'logistic A+S+T', 'distance/sigma (closest first)', 'hgb A+S+T+O', 'logistic A+S+T+O', 'hgb A+O']:
        for ref in ['leverage S/C (highest first)', 'hgb A', 'random', 'hgb A+S+T', 'distance/sigma (closest first)', 'logistic A']:
            if ref == name:
                continue
            d = cap_arrays[(name, by_notional)] - cap_arrays[(ref, by_notional)]
            for bi, b in enumerate(BUDGETS):
                r = dict(budget_on='notional' if by_notional else 'decisions', budget=b, score=name, reference=ref)
                for vi, vname in enumerate(['y24_captured', 'y_ep_captured', 'liq_coll_captured']):
                    r[f'd_{vname}'] = float(d[0, bi, vi])
                    r[f'd_{vname}_lo'], r[f'd_{vname}_hi'] = ci(d[1:, bi, vi])
                diff_rows.append(r)
pd.DataFrame(diff_rows).to_csv(f'{R}/capture_diffs{TAG}.csv', index=False)
print(f'capture done {time.time() - t0:.0f}s', flush=True)

# ---------- save models, predictions, feature spec ----------
fits_df = pd.DataFrame(fits)
fits_df.to_csv(f'{R}/fits{TAG}.csv', index=False)
with open(f'{W}/models{TAG}.pkl', 'wb') as f:
    pickle.dump(dict(models=bundle, sets=SETS, targets=TARGETS, embargo=EMBARGO, smoke=SMOKE, scale=SCALE, train_start_ms=TRAIN_START,
                     train_rows=int(len(tr_idx)), test_rows=int(len(te_idx)), fits=fits), f)
pt = rows.iloc[te_idx][['decision_id', 'account', 'episode', 'leg_id', 't_dec', 'w', 'y24', 'y_ep', 'y_half', 'p_arith', 'lev', 'dist_sigma',
                        'protocol', 'o_sl_live', 'o_sl_before_liq']].copy()
for (tname, sname, mname), p in preds.items():
    pt[f'p_{tname}_{sname}_{mname}'] = p
pt.to_parquet(f'{W}/preds_test{TAG}.parquet')

if not EMBARGO and not SMOKE and SCALE is None:
    DESC = {
        'log_C': ('A', 'log posted collateral of the leg so far, USD (inflows incl. revealed top-ups; seeded with the pre-existing collateral of a carry-in leg)'),
        'log_S': ('A', 'log size of the leg after the order, USD'), 'log_lev': ('A', 'log S/C'),
        'buffer': ('A', 'remaining / C, remaining = collateral + unrealised PnL - closing fee at the decision minute open'),
        'log_rem_S': ('A', 'log remaining / S'), 'log_dist': ('A', 'log adverse price move (fraction) that puts remaining at the venue minimum'),
        'log_sigma_day': ('A', 'log EWMA sigma of minute log returns (60-minute half-life, closes up to the previous minute) x sqrt(1440)'),
        'log_dist_sigma': ('A', 'log distance / daily sigma'), 'logit_p_arith': ('A', 'logit of 2 Phi(-distance/sigma_day): zero-drift first passage within 24 h'),
        'fee_rate': ('A', "this order's charges / notional (clipped at 2%)"), 'fee_close_rate': ('A', 'closing fee rate: 7 bp V2, 10 bp V1'),
        'hold_rate_day': ('A', 'holding cost per day as a fraction of size, from the calibration curve over the previous 24 h'),
        'log_notional': ('A', 'log notional of this order'), 'order_vs_S': ('A', 'this order / S'),
        'asset_eth': ('S', 'ETH (1) or BTC (0)'), 'side_long': ('S', 'long (1) or short (0)'), 'protocol_v1': ('S', 'GMX V1 (1) or V2 (0)'),
        'order_kind': ('S', '0 market, 1 limit, 2 V1 (no order type)'), 'volatile_collateral': ('S', 'collateral token not a stablecoin'),
        'hour': ('S', 'UTC hour of the decision minute'), 'weekday': ('S', 'UTC weekday'), 'open_legs': ('S', 'legs open in the account after the decision'),
        'log_acct_coll': ('S', 'log collateral in all open legs of the account after the decision'), 'leg_share_acct': ('S', "this leg's collateral / account collateral"),
        'is_add': ('S', 'the order adds to an open leg'), 'unreal_ret': ('S', "side x (P / previous entry - 1) of the leg before the order (0 for a fresh leg)"),
        'log1p_adds_so_far': ('S', 'log1p earlier increases on this leg in the episode'), 'log1p_hours_in_episode': ('S', 'log1p hours since the episode started'),
        'log1p_hours_leg_open': ('S', 'log1p hours since the leg opened (0 for a fresh leg)'), 'legs_in_decision': ('S', 'legs touched by this decision minute'),
        'log1p_t_n_prev': ('T', 'log1p development episodes of the trader that ended before this episode started (cold on 1 July)'),
        't_share_liq': ('T', 'share of those episodes with a recorded GMX liquidation (NaN with no history)'),
        't_share_half': ('T', 'share that destroyed >= 50% of posted collateral'), 'log_t_med_lev': ('T', 'log median of the earlier episodes\' median decision leverage S/C'),
        'log_t_med_posted': ('T', 'log median posted collateral of the earlier episodes'), 't_share_adds_losing': ('T', 'share of earlier adds that went into a losing leg'),
        't_adds_per_episode': ('T', 'adds per earlier episode'), 't_eps_per_week': ('T', 'earlier episodes per week since the first development episode (min 1 week)'),
        'log1p_t_hours_since_prev': ('T', 'log1p hours since the previous episode ended'),
        'o_sl_live': ('O', 'a GMX V2 stop-loss decrease order (type 6) is resting on the position at the decision: created at or before t_src, not executed or cancelled before t_src (NaN for V1)'),
        'o_sl_trig_dist': ('O', "nearest live stop's trigger distance, side x (P - trigger in force at t_src) / P, clipped to [-0.05, 1] (NaN without a live stop)"),
        'o_sl_before_liq': ('O', 'the nearest live stop fires before the liquidation level: o_sl_trig_dist < dist (0 without a live stop; NaN for V1)'),
        'o_sl_ratio': ('O', 'o_sl_trig_dist / dist, clipped to [-1, 5] (NaN without a live stop or when dist <= 0)'),
        'o_tp_live': ('O', 'a limit decrease / take-profit order (type 5) is resting on the position (NaN for V1)'),
        'log1p_o_n_live_dec': ('O', 'log1p live decrease orders (types 5 and 6) on the position (NaN for V1)'),
        'o_t_share_sl': ('O', "share of the trader's earlier V2 legs (episodes ended before this one started) that had a stop-loss live at some point (NaN without earlier V2 legs)"),
        'log1p_o_t_n_topup': ('O', 'log1p earlier legs with a revealed collateral top-up (0 without history)'),
        'o_t_share_topup': ('O', 'share of earlier legs with a revealed collateral top-up (NaN without history)')}
    spec = dict(note='A, S and T as in ../liquidation_hazard; O added by build_features.py (see stops_model.py)', target='y24: the leg is liquidated by GMX (recorded) within 24 h of the decision; also y_ep (within the episode) and y_half (>= 50% of the leg\'s posted collateral destroyed by episode end)',
                row='one risk-increasing decision on one leg (one trader\'s increase orders on one GMX position in one decision minute), state after the order',
                sets={k: v for k, v in SETS.items()}, categorical=sorted(CATEGORICAL),
                features=[dict(name=c, group=DESC[c][0], description=DESC[c][1]) for c in SETS['A+S+T+O']],
                raw_inputs='see hazard_model.ARITH_RAW / STATE_RAW / TRAIT_RAW and hazard_model.transform()',
                models=[f'{t}|{s}|{m}' for (t, s, m) in bundle], weights='min(1, 10 / decisions of the trader in the period) / legs in the decision',
                split='train: episodes starting 2024-07-01..2024-09-30; test: 2024-10-01..2024-12-31; development period only')
    json.dump(spec, open(f'{HERE}/feature_spec.json', 'w'), indent=1)

# ---------- markdown tables ----------
f3 = lambda v, lo, hi, k=3: f'{v:.{k}f} [{lo:.{k}f}, {hi:.{k}f}]'
pct = lambda v, lo, hi: f'{v:+.1%} [{lo:+.1%}, {hi:+.1%}]'
L = [f'# Liquidation-hazard model: tables{TAG}', '',
     f'Train rows {len(tr_idx):,} ({len(tr_traders):,} traders; 20% of traders held out for selection), test rows {len(te_idx):,} ({nt:,} traders); {DRAWS} trader-bootstrap draws.',
     '', '## Test scores', '', '| Target | Subset | Features | Model | Rows | Prevalence (w) | AUROC [CI] | Log loss [CI] | Brier [CI] | H0 | (H0 - log loss)/H0 [CI] |', '|---|---|---|---|---|---|---|---|---|---|---|']
for _, r in scores_df.iterrows():
    L.append(f'| {r.target} | {r.subset} | {r.features} | {r.model} | {r.test_rows:,} | {r.prevalence:.3f} | {f3(r.auroc, r.auroc_lo, r.auroc_hi)} | '
             f'{f3(r.logloss, r.logloss_lo, r.logloss_hi, 4)} | {f3(r.brier, r.brier_lo, r.brier_hi, 4)} | {r.h0:.4f} | {pct(r.info_explained, r.info_explained_lo, r.info_explained_hi)} |')
L += ['', '## Paired gains (A - B; log loss and Brier: negative is better; Brier skill = 1 - Brier(A)/Brier(B))', '',
      '| Target | Subset | Comparison | Meaning | dAUROC [CI] | dLog loss [CI] | dBrier [CI] | Brier skill [CI] |', '|---|---|---|---|---|---|---|---|']
for _, g in gains_df.iterrows():
    L.append(f'| {g.target} | {g.subset} | {g.comparison} | {g.meaning} | {f3(g.d_auroc, g.d_auroc_lo, g.d_auroc_hi)} | {f3(g.d_logloss, g.d_logloss_lo, g.d_logloss_hi, 4)} | '
             f'{f3(g.d_brier, g.d_brier_lo, g.d_brier_hi, 4)} | {pct(g.brier_skill, g.brier_skill_lo, g.brier_skill_hi)} |')
L += ['', '## Calibration (test rows)', '', '| Target | Features | Model | ECE (10 equal-weight bins) | Logit slope | Logit intercept | Mean predicted | Base rate |', '|---|---|---|---|---|---|---|---|']
for _, r in pd.DataFrame(cal_rows).iterrows():
    L.append(f'| {r.target} | {r.features} | {r.model} | {r.ece:.4f} | {r.slope:.3f} | {r.intercept:+.3f} | {r.mean_pred:.4f} | {r.base_rate:.4f} |')
L += ['', '## Permutation importance (HGB A+S+T and HGB A+S+T+O, test rows, increase in weighted log loss)', '', '| Model | Target | Level | Name | Increase | SD |', '|---|---|---|---|---|---|']
for _, r in imp_df.sort_values(['model', 'target', 'level', 'logloss_increase'], ascending=[True, True, True, False]).iterrows():
    L.append(f'| {r.model} | {r.target} | {r.level} | {r["name"]} | {r.logloss_increase:.5f} | {r.sd:.5f} |')
L += ['', '## Placebo: trait columns shuffled across traders (Brier skill of A+S+T over A+S)', '',
      '| Target | Model | Subset | True trait skill [CI] | Shuffled trait skill [CI] | dAUROC true | dAUROC shuffled | AUROC A+S / true / shuffled |', '|---|---|---|---|---|---|---|---|']
for _, r in pd.DataFrame(placebo_rows).iterrows():
    L.append(f'| {r.target} | {r.model} | {r.subset} | {pct(r.brier_skill_true, r.brier_skill_true_lo, r.brier_skill_true_hi)} | '
             f'{pct(r.brier_skill_shuffled, r.brier_skill_shuffled_lo, r.brier_skill_shuffled_hi)} | {r.d_auroc_true:+.4f} | {r.d_auroc_shuffled:+.4f} | '
             f'{r.auroc_AS:.3f} / {r.auroc_true:.3f} / {r.auroc_shuffled:.3f} |')
L += ['', '## Placebo 2: O columns shuffled within leverage-decile x day cells (Brier skill of A+S+T+O over A+S+T)', '',
      '| Target | Model | Subset | True O skill [CI] | Shuffled O skill [CI] | dAUROC true [CI] | dAUROC shuffled [CI] | AUROC A+S+T / true / shuffled |', '|---|---|---|---|---|---|---|---|']
for _, r in pd.DataFrame(oplacebo_rows).iterrows():
    L.append(f'| {r.target} | {r.model} | {r.subset} | {pct(r.brier_skill_true, r.brier_skill_true_lo, r.brier_skill_true_hi)} | '
             f'{pct(r.brier_skill_shuffled, r.brier_skill_shuffled_lo, r.brier_skill_shuffled_hi)} | {f3(r.d_auroc_true, r.d_auroc_true_lo, r.d_auroc_true_hi, 4)} | '
             f'{f3(r.d_auroc_shuffled, r.d_auroc_shuffled_lo, r.d_auroc_shuffled_hi, 4)} | {r.auroc_AST:.3f} / {r.auroc_true:.3f} / {r.auroc_shuffled:.3f} |')
L += ['', '## Static decision value (test rows): share captured by clipping the top-ranked decisions', '',
      '| Budget on | Budget | Score | y24 decisions captured [CI] | y_ep decisions captured | Liquidated legs captured (any decision) | Liquidated-leg collateral captured [CI] | Destroyed collateral on liquidated legs captured | Notional clipped | Decisions clipped |',
      '|---|---|---|---|---|---|---|---|---|---|']
for _, r in cap_df.iterrows():
    L.append(f'| {r.budget_on} | {r.budget:.0%} | {r.score} | {pct(r.y24_captured, r.y24_captured_lo, r.y24_captured_hi)} | {r.y_ep_captured:.1%} | {r.liq_legs_captured:.1%} | '
             f'{pct(r.liq_coll_captured, r.liq_coll_captured_lo, r.liq_coll_captured_hi)} | {r.destroyed_liq_captured:.1%} | {r.notional_clipped:.1%} | {r.decisions_clipped:.1%} |')
L += ['', '## Paired differences in capture (score - reference, same budget)', '',
      '| Budget on | Budget | Score | Reference | d y24 captured [CI] | d y_ep captured [CI] | d liquidated collateral captured [CI] |', '|---|---|---|---|---|---|---|']
for _, r in pd.DataFrame(diff_rows).iterrows():
    L.append(f'| {r.budget_on} | {r.budget:.0%} | {r.score} | {r.reference} | {pct(r.d_y24_captured, r.d_y24_captured_lo, r.d_y24_captured_hi)} | '
             f'{pct(r.d_y_ep_captured, r.d_y_ep_captured_lo, r.d_y_ep_captured_hi)} | {pct(r.d_liq_coll_captured, r.d_liq_coll_captured_lo, r.d_liq_coll_captured_hi)} |')
L += ['', '## Model selection', '', '```', fits_df.to_string(index=False), '```']
open(f'{R}/tables{TAG}.md', 'w').write('\n'.join(L) + '\n')
print('\n'.join(L[:40]))
print(f'total {time.time() - t0:.0f}s')
