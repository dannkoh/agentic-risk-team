"""Shared code for the in-band isolation tests (development period H2 2024 only).

Reads, never writes, ../liquidation_hazard/work (rows.parquet, preds_test.parquet, models.pkl). Re-implements the
liquidation-hazard fitting procedure exactly (L2 logistic with C chosen on 20% held-out training traders, seed 5;
HistGradientBoosting with iterations chosen on the same traders, then refit on all training rows) so that refits under
shuffles, synthetic labels and the reversed split use the same settings, and the 200-draw paired whole-trader bootstrap
of the test rows (seed 0). Adds a pooled within-stratum weighted AUROC, a weighted logistic fitted by Newton steps for
the encompassing regressions, and a restricted cubic spline basis.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import os
import pickle
import sys

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from scipy.stats import norm
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, SETS, T_COLS, fit_prep, lr_design, transform  # noqa: E402,F401

SRC = REPO_ROOT + '/experiments/liquidation_hazard'
SRCW = f'{SRC}/work'
W, R = f'{HERE}/work', f'{HERE}/results'
os.makedirs(W, exist_ok=True)
os.makedirs(R, exist_ok=True)
BAND = (0.01, 0.30)
DRAWS = 200
MINUTE, DAY = 60_000, 86_400_000
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
# scores scored everywhere: name -> column of preds_test.parquet (y24 models)
SCORES = {'first-passage (calibrated)': 'p_y24_arith_cal_logistic', 'A logistic': 'p_y24_A_logistic', 'A HGB': 'p_y24_A_hgb',
          'A+S logistic': 'p_y24_A+S_logistic', 'A+S HGB': 'p_y24_A+S_hgb', 'A+S+T logistic': 'p_y24_A+S+T_logistic',
          'A+S+T HGB': 'p_y24_A+S+T_hgb'}
FP = 'first-passage (calibrated)'


def load_rows():
    rows = pd.read_parquet(f'{SRCW}/rows.parquet')
    return rows


def first_passage_rank(rows):
    """The formula's full-resolution ranking score: -dist/sigma_day (higher = riskier). It orders rows exactly as
    p_arith = 2 Phi(-dist_sigma) wherever p_arith is not floored at 1e-6, and keeps ordering the floored rows."""
    return -rows.dist_sigma.to_numpy(float)


def logit_p_unfloored(rows, lo=-27.6):
    """logit of 2 Phi(-dist_sigma) computed without the 1e-6 floor (log-space), clipped at logit(1e-12)."""
    ds = rows.dist_sigma.to_numpy(float)
    dist = rows.dist.to_numpy(float)
    lp = np.log(2.0) + norm.logcdf(-np.maximum(ds, 0.0))          # log p
    lp = np.minimum(lp, np.log(1 - 1e-6))
    x = lp - np.log1p(-np.exp(lp))
    x = np.where(dist <= 0, logit(1 - 1e-6), x)
    return np.clip(x, lo, logit(1 - 1e-6))


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


class Fitter:
    """The hazard experiment's model-fitting procedure on an arbitrary train / score split."""

    def __init__(self, trader, tr_idx, w_all, seed=5):
        self.tr_idx = tr_idx
        self.w_tr = w_all[tr_idx]
        rng = np.random.default_rng(seed)
        tr_traders = np.unique(trader[tr_idx])
        val = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
        self.is_val = np.array([t in val for t in trader[tr_idx]])

    def lr(self, F, cols, y, score_idx):
        tr_idx, is_val, w_tr = self.tr_idx, self.is_val, self.w_tr
        a, b = tr_idx[~is_val], tr_idx[is_val]
        prep = fit_prep(F.iloc[a], cols)
        Xa, Xb = lr_design(F.iloc[a], cols, prep), lr_design(F.iloc[b], cols, prep)
        best = None
        for C in (0.01, 0.1, 1.0, 10.0):
            m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[a], sample_weight=w_tr[~is_val])
            ll = wlogloss(y[b], m.predict_proba(Xb)[:, 1], w_tr[is_val])
            if best is None or ll < best[0]:
                best = (ll, C)
        prep = fit_prep(F.iloc[tr_idx], cols)
        m = LogisticRegression(C=best[1], max_iter=3000).fit(lr_design(F.iloc[tr_idx], cols, prep), y[tr_idx], sample_weight=w_tr)
        fitted = dict(model=m, prep=prep, cols=cols)
        p = m.predict_proba(lr_design(F.iloc[score_idx], cols, prep))[:, 1]
        return p, fitted, dict(C=best[1], val_logloss=best[0])

    def hgb(self, F, cols, y, score_idx, max_iter=600):
        tr_idx, is_val, w_tr = self.tr_idx, self.is_val, self.w_tr
        X = F[cols].to_numpy(float)
        cat = np.array([c in CATEGORICAL for c in cols])
        params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                      categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
        a, b = tr_idx[~is_val], tr_idx[is_val]
        m = HistGradientBoostingClassifier(max_iter=max_iter, **params).fit(X[a], y[a], sample_weight=w_tr[~is_val])
        losses = [wlogloss(y[b], p[:, 1], w_tr[is_val]) for p in m.staged_predict_proba(X[b])]
        it = max(int(np.argmin(losses)) + 1, 10)
        m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
        return m.predict_proba(X[score_idx])[:, 1], m, dict(iterations=it, val_logloss=float(min(losses)))


def boot_counts(trader_eval, draws=DRAWS, seed=0):
    """Row 0 = point estimate (all ones); rows 1.. = whole-trader resampling counts, exactly as fit_models.py."""
    uniq, code = np.unique(trader_eval, return_inverse=True)
    nt = len(uniq)
    brng = np.random.default_rng(seed)
    counts = np.vstack([np.ones(nt), np.stack([np.bincount(brng.integers(0, nt, nt), minlength=nt) for _ in range(draws)])]).astype(float)
    return counts, code


def ci(d):
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    return (float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))) if len(d) else (np.nan, np.nan)


def auc_strata(score, y, Wm, strata=None, per_stratum=False):
    """Weighted AUROC pooled within strata: P(a positive outranks a negative of the same stratum), ties = 1/2.
    Wm: (D, n) weights (row 0 = point estimate). Returns (D,) pooled values; with per_stratum also the point
    estimate's per-stratum (stratum, pos weight, neg weight, auroc) table."""
    n = len(score)
    st = np.zeros(n, np.int64) if strata is None else np.asarray(strata)
    order = np.lexsort((score, st))
    s, yy, stt = score[order], y[order], st[order]
    new = np.r_[True, (stt[1:] != stt[:-1]) | (s[1:] != s[:-1])]
    gid = np.cumsum(new) - 1
    G = int(gid[-1]) + 1
    gst = stt[new]
    snew = np.r_[True, gst[1:] != gst[:-1]]
    sid = np.cumsum(snew) - 1
    S_ = int(sid[-1]) + 1
    Wo = Wm[:, order]
    out = np.empty(len(Wm))
    tab = None
    for d in range(len(Wm)):
        w = Wo[d]
        pos = np.bincount(gid, w * yy, G)
        neg = np.bincount(gid, w * (1 - yy), G)
        cneg = np.cumsum(neg) - neg
        below = cneg - cneg[snew][sid]
        U = np.bincount(sid, pos * (below + 0.5 * neg), S_)
        P, N = np.bincount(sid, pos, S_), np.bincount(sid, neg, S_)
        den = (P * N).sum()
        out[d] = U.sum() / den if den > 0 else np.nan
        if per_stratum and d == 0:
            with np.errstate(invalid='ignore', divide='ignore'):
                tab = pd.DataFrame(dict(stratum=gst[snew], pos_w=P, neg_w=N, auroc=U / (P * N)))
    return (out, tab) if per_stratum else out


def wmean_draws(v, Wm):
    return (Wm * v).sum(1) / Wm.sum(1)


def brier_draws(p, y, Wm):
    return wmean_draws((p - y) ** 2, Wm)


def logloss_draws(p, y, Wm):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return wmean_draws(-(y * np.log(p) + (1 - y) * np.log(1 - p)), Wm)


def weighted_bins(x, w, k):
    """k equal-weight bins of x (ties broken by x itself; x should have few ties). Returns bin ids 0..k-1."""
    o = np.argsort(x, kind='stable')
    cw = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
    b = np.empty(len(x), np.int64)
    b[o] = np.minimum((cw * k).astype(int), k - 1)
    return b


def logit_fit(X, y, w, ridge=1e-8, iters=100):
    """Weighted maximum-likelihood logistic regression by Newton steps (tiny ridge for stability)."""
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        p = expit(X @ beta)
        g = X.T @ (w * (y - p)) - ridge * beta
        H = (X * (w * p * (1 - p))[:, None]).T @ X + ridge * np.eye(X.shape[1])
        step = np.linalg.solve(H, g)
        beta += step
        if np.max(np.abs(step)) < 1e-10:
            break
    return beta


def rcs_basis(x, knots):
    """Restricted cubic spline basis (Harrell): linear term plus len(knots)-2 nonlinear terms."""
    k = np.asarray(knots, float)
    t = lambda u: np.maximum(u, 0) ** 3
    K = len(k)
    scale = (k[-1] - k[0]) ** 2
    cols = [x]
    for j in range(K - 2):
        cols.append((t(x - k[j]) - t(x - k[K - 2]) * (k[K - 1] - k[j]) / (k[K - 1] - k[K - 2])
                     + t(x - k[K - 1]) * (k[K - 2] - k[j]) / (k[K - 1] - k[K - 2])) / scale)
    return np.column_stack(cols)


def wquantile(x, w, qs):
    o = np.argsort(x)
    cw = (np.cumsum(w[o]) - 0.5 * w[o]) / w.sum()
    return np.interp(qs, cw, x[o])


def capture_draws(score, y, Wm, budgets, jitter_seed=7):
    """Share of weighted positives among the top `budget` share of weighted rows ranked by score (ties broken by a
    fixed random jitter). Wm: (D, n). Returns (D, len(budgets))."""
    jit = np.random.default_rng(jitter_seed).random(len(score)) * 1e-12
    o = np.argsort(-(score + jit * (np.abs(score).max() + 1)), kind='stable')
    Wo, yo = Wm[:, o], y[o]
    cw = np.cumsum(Wo, axis=1)
    cp = np.cumsum(Wo * yo, axis=1)
    out = np.empty((len(Wm), len(budgets)))
    for bi, b in enumerate(budgets):
        cut = np.argmax(cw >= b * cw[:, -1:], axis=1)
        out[:, bi] = cp[np.arange(len(Wm)), cut] / cp[:, -1]
    return out


def fmt(v, lo, hi, k=3, signed=False):
    s = '+' if signed else ''
    return f'{v:{s}.{k}f} [{lo:{s}.{k}f}, {hi:{s}.{k}f}]'


def pct(v, lo, hi, k=1):
    return f'{v:+.{k}%} [{lo:+.{k}%}, {hi:+.{k}%}]'


def save_pickle(obj, path):
    with open(path, 'wb') as f:
        pickle.dump(obj, f)


class Evaluator:
    """Scores on one evaluation set: AUROC on all rows and in band, pooled within-bin AUROC (20 equal-weight bins of the
    first-passage score over all rows; 10 inside the band), in-band Brier and log loss, mirror band, in-band capture.
    Every quantity is returned as (1 + draws) values: row 0 the point estimate, then the whole-trader bootstrap draws."""

    def __init__(self, ev, y=None, seed=0):
        self.ev = ev
        self.y = ev.y24.to_numpy(float) if y is None else np.asarray(y, float)
        self.w = ev.w.to_numpy(float)
        counts, code = boot_counts(ev.trader.to_numpy(), seed=seed)
        self.Wm = counts[:, code] * self.w
        self.fp = first_passage_rank(ev)
        pa = ev.p_arith.to_numpy()
        self.band = (pa >= BAND[0]) & (pa <= BAND[1])
        self.bins20 = weighted_bins(self.fp, self.w, 20)
        self.bins_band = weighted_bins(self.fp[self.band], self.w[self.band], 10)
        o = np.argsort(self.fp, kind='stable')
        cq = np.empty(len(ev))
        cq[o] = (np.cumsum(self.w[o]) - 0.5 * self.w[o]) / self.w.sum()
        self.q_lo, self.q_hi = float(cq[self.band].min()), float(cq[self.band].max())

    def mirror_mask(self, s):
        s = s + np.random.default_rng(3).random(len(s)) * 1e-12
        o = np.argsort(s, kind='stable')
        cm = np.empty(len(s))
        cm[o] = (np.cumsum(self.w[o]) - 0.5 * self.w[o]) / self.w.sum()
        return (cm >= self.q_lo) & (cm <= self.q_hi)

    def __call__(self, s, p=None, mirror=False, capture=False):
        """s: ranking score (higher = riskier); p: probability for Brier / log loss (defaults to s)."""
        b, y, Wm = self.band, self.y, self.Wm
        p = s if p is None else p
        out = dict(auroc_all=auc_strata(s, y, Wm), auroc_band=auc_strata(s[b], y[b], Wm[:, b]),
                   within20=auc_strata(s, y, Wm, self.bins20), within_band10=auc_strata(s[b], y[b], Wm[:, b], self.bins_band),
                   brier_band=brier_draws(np.clip(p[b], 0, 1), y[b], Wm[:, b]), logloss_band=logloss_draws(p[b], y[b], Wm[:, b]),
                   brier_all=brier_draws(np.clip(p, 0, 1), y, Wm))
        if mirror:
            m = self.mirror_mask(s)
            out['mirror_self'] = auc_strata(s[m], y[m], Wm[:, m])
            out['mirror_formula'] = auc_strata(self.fp[m], y[m], Wm[:, m])
        if capture:
            c = capture_draws(s[b], y[b], Wm[:, b], (0.10, 0.20))
            out['capture10'], out['capture20'] = c[:, 0], c[:, 1]
        return out
