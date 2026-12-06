"""Robustness checks for the regime family (run after evaluate.py).

The regime columns describe the market, so every decision taken in the same minute shares them, and the trader-held-out
validation of fit_models.py puts the same market minutes in the fitting and the validation rows. Two consequences are
checked here:
 1. Uncertainty: paired bootstrap that resamples whole test *days* (UTC date of t_src) instead of traders, since a
    market-state feature's errors are correlated across traders on the same day.
 2. Model selection: iterations chosen on a *time* block (training rows with t_src >= 2024-09-10 as validation, fitted
    on the earlier rows, then refit on all training rows), for A, A+sa, A+R, A+sa+R, the shuffled placebo, and A+sa plus
    the 10 regime columns with the largest permutation importance in evaluate.py.
 3. Calibration in the large of every evaluate.py model (mean prediction vs base rate on the test rows, logit slope).

Usage: OMP_NUM_THREADS=2 python -B checks.py   -> results/checks_*.csv, work/checks.log
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HZ)
from hazard_model import A_COLS, transform  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
R = f'{HERE}/results'
DRAWS = 200
VAL_FROM = int(pd.Timestamp('2024-09-10', tz='UTC').timestamp() * 1000)
t0 = time.time()

rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
feat = pd.read_parquet(f'{HERE}/features.parquet')
assert (feat.t_src.to_numpy() == rows.t_src.to_numpy()).all()
RCOLS = [c for c in feat.columns if c.startswith('regime_')]
F = pd.concat([transform(rows), feat[RCOLS]], axis=1)
tr_idx = np.flatnonzero((rows.period == 'train').to_numpy())
te_idx = np.flatnonzero((rows.period == 'test').to_numpy())
w_all = rows.w.to_numpy()
w_tr, w_te = w_all[tr_idx], w_all[te_idx]
y = rows.y24.to_numpy(float)
y_te = y[te_idx]
p_arith_te = rows.p_arith.to_numpy()[te_idx]
band = (p_arith_te >= 0.01) & (p_arith_te <= 0.30)

# same placebo as evaluate.py (seed 11, within period x asset x side)
prng = np.random.default_rng(11)
F_pl = F.copy()
grp = (rows.period + '|' + rows.asset + '|' + rows.side.astype(str)).to_numpy()
src = np.arange(len(rows))
for g in np.unique(grp):
    ix = np.flatnonzero(grp == g)
    src[ix] = ix[prng.permutation(len(ix))]
F_pl[RCOLS] = F[RCOLS].to_numpy()[src]


def wlogloss(yy, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / w.sum())


# ---------- bootstrap over test days and over test traders ----------
day_te = (rows.t_src.to_numpy()[te_idx] // 86_400_000)
trader_te = rows.trader.to_numpy()[te_idx]


def make_counts(groups, seed):
    u, code = np.unique(groups, return_inverse=True)
    rng = np.random.default_rng(seed)
    c = np.vstack([np.ones(len(u)), np.stack([np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u)) for _ in range(DRAWS)])])
    return c[:, code] * w_te[None, :]


WD = {'day': make_counts(day_te, 0), 'trader': make_counts(trader_te, 0)}


def metrics(p, Wm, mask):
    p = np.clip(p[mask], 1e-6, 1 - 1e-6)
    yy = y_te[mask]
    u, inv = np.unique(p, return_inverse=True)
    ll_i = -(yy * np.log(p) + (1 - yy) * np.log(1 - p))
    br_i = (p - yy) ** 2
    out = []
    for w in Wm[:, mask]:
        pos, neg = np.bincount(inv, w * yy, len(u)), np.bincount(inv, w * (1 - yy), len(u))
        below = np.cumsum(neg) - neg
        auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())
        out.append((auc, (w * ll_i).sum() / w.sum(), (w * br_i).sum() / w.sum()))
    return np.array(out)


def ci(d):
    d = d[np.isfinite(d)]
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def compare(pa, pb, label, scheme):
    rows_out = []
    for bname, Wm in WD.items():
        for sub, mask in (('all', np.ones(len(te_idx), bool)), ('in_band', band)):
            A_, B_ = metrics(pa, Wm, mask), metrics(pb, Wm, mask)
            d = A_ - B_
            sk = 1 - A_[:, 2] / B_[:, 2]
            rows_out.append(dict(selection=scheme, comparison=label, bootstrap=bname, subset=sub,
                                 auroc_a=A_[0, 0], auroc_b=B_[0, 0], d_auroc=d[0, 0], d_auroc_lo=ci(d[1:, 0])[0], d_auroc_hi=ci(d[1:, 0])[1],
                                 d_logloss=d[0, 1], d_logloss_lo=ci(d[1:, 1])[0], d_logloss_hi=ci(d[1:, 1])[1],
                                 brier_skill=sk[0], brier_skill_lo=ci(sk[1:])[0], brier_skill_hi=ci(sk[1:])[1]))
    return rows_out


# ---------- 1 + 3: day bootstrap and calibration of the evaluate.py predictions ----------
P = pd.read_parquet(f'{HERE}/work/preds_test.parquet')
assert (P.t_src.to_numpy() == rows.t_src.to_numpy()[te_idx]).all()
out = []
for a, b, lab in [('A+R', 'A', 'regime over A'), ('A+sa+R', 'A+sa', 'regime over A+sa'), ('A+sa', 'A', 'side+asset over A'),
                  ('A+S+T+R', 'A+S+T', 'regime over A+S+T'), ('A+R placebo', 'A', 'placebo over A'),
                  ('A+R', 'A+R placebo', 'true minus placebo')]:
    out += compare(P[f'p_y24_{a}'].to_numpy(), P[f'p_y24_{b}'].to_numpy(), lab, 'trader-held-out (as evaluate.py)')
cal = []
base = np.average(y_te, weights=w_te)
for c in [c for c in P.columns if c.startswith('p_y24_')]:
    p = np.clip(P[c].to_numpy(), 1e-6, 1 - 1e-6)
    z = np.log(p / (1 - p))
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(z[:, None], y_te, sample_weight=w_te)
    cal.append(dict(model=c[6:], mean_pred=float(np.average(p, weights=w_te)), base_rate=float(base),
                    slope=float(lr.coef_[0, 0]), intercept=float(lr.intercept_[0])))
pd.DataFrame(cal).to_csv(f'{R}/checks_calibration.csv', index=False)
print(pd.DataFrame(cal).to_string(), flush=True)

# ---------- 2: time-block validation ----------
t_tr = rows.t_src.to_numpy()[tr_idx]
is_val = t_tr >= VAL_FROM
print(f'time validation rows {is_val.sum():,} of {len(tr_idx):,} training rows', flush=True)


def fit_time(cols, Fx):
    X = Fx[cols].to_numpy(float)
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, early_stopping=False,
                  random_state=0)
    a, b = tr_idx[~is_val], tr_idx[is_val]
    m = HistGradientBoostingClassifier(max_iter=600, **params).fit(X[a], y[a], sample_weight=w_tr[~is_val])
    losses = [wlogloss(y[b], p[:, 1], w_tr[is_val]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], it


imp = pd.read_csv(f'{R}/importance.csv')
top10 = imp[(imp.level == 'feature') & imp.name.str.startswith('regime_')].nlargest(10, 'logloss_increase').name.tolist()
SA = ['side_long', 'asset_eth']
SETS = {'A': (A_COLS, F), 'A+sa': (A_COLS + SA, F), 'A+R': (A_COLS + RCOLS, F), 'A+sa+R': (A_COLS + SA + RCOLS, F),
        'A+R placebo': (A_COLS + RCOLS, F_pl), 'A+sa+top10': (A_COLS + SA + top10, F)}
PT, its = {}, []
for name, (cols, Fx) in SETS.items():
    PT[name], it = fit_time(cols, Fx)
    s = metrics(PT[name], WD['trader'], np.ones(len(te_idx), bool))[0]
    its.append(dict(model=name, iterations=it, auroc=s[0], logloss=s[1], brier=s[2]))
    print(f'time-val {name}: it {it}, AUROC {s[0]:.4f} logloss {s[1]:.4f} brier {s[2]:.4f}  {time.time() - t0:.0f}s', flush=True)
pd.DataFrame(its).to_csv(f'{R}/checks_timeval_fits.csv', index=False)
for a, b, lab in [('A+R', 'A', 'regime over A'), ('A+sa+R', 'A+sa', 'regime over A+sa'), ('A+sa', 'A', 'side+asset over A'),
                  ('A+R placebo', 'A', 'placebo over A'), ('A+R', 'A+R placebo', 'true minus placebo'),
                  ('A+sa+top10', 'A+sa', 'top-10 regime columns over A+sa')]:
    out += compare(PT[a], PT[b], lab, 'time block (val = t_src >= 2024-09-10)')
pd.DataFrame(out).to_csv(f'{R}/checks_gains.csv', index=False)
print('top10:', top10)
print(f'done {time.time() - t0:.0f}s', flush=True)
