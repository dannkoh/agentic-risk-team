"""Does market information add to the liquidation-hazard model, and is the gain directional?

Same rows, split, weights, validation traders, model classes and hyperparameters as
../liquidation_hazard/fit_models.py (fit_lr and fit_hgb are copied unchanged); the market columns come from
work/market_raw.parquet (prepare_market.py) through market_features.py.

Feature sets: A, A+S+T (the baseline; reproduces ../liquidation_hazard), A+S+T+Mmag, A+S+T+Mdir, A+S+T+Mall
(Mdir + Mmag), A+Mdir, and the supplementary A+S+T+Mdir_long (directional indicators on hour / day / week bars from
the shared feature set). Models: L2 logistic and HistGradientBoosting. Calibrated arithmetic: one-variable logistic on
logit p_arith.

Metrics on the test rows (weighted): AUROC, log loss, Brier; paired differences and Brier skill; intervals from 200
whole-trader draws (seed 0, as in fit_models.py) and, because market features are common to every trader at the same
minute, from 200 whole-day draws (UTC day of t_src, seed 1). Subsets: all, in band (p_arith in [1%, 30%]).

Placebos for direction: (a) side mirror: models with directional columns scored with them aligned to the wrong side
(no refit); (b) time shift: every row's market columns replaced by those of the same minute 7 days earlier, refit,
scored; (c) shuffle: the directional block permuted across rows within UTC day x asset x side (train and test), refit,
scored. Permutation importance of the groups.

Also a frozen-book label (y_frozen24: the Binance minute low / high touches the leg's liquidation price within 24 h of
t_dec, the position held unchanged; prepare_market.py), which isolates the market path from what traders did later.
Placebo (d): the directional block taken at the candle that opened the row's UTC day (no look-ahead; stale by up to
24 h). Placebo (c) as specified lets a row take features from a later minute of the same day, so it contains
look-ahead; it is kept and reported as such. Intervals also from 200 whole-week draws (seed 4).

Usage: python -B fit_market.py y24|y_ep|y_frozen24 [smoke]
"""
import json
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hazard_model import A_COLS, CATEGORICAL, S_COLS, T_COLS, fit_prep, lr_design, transform  # noqa: E402
from market_features import MDIR, MDIR_LONG, MMAG, align, by_symbol_x, shared_x  # noqa: E402

HZ = os.path.abspath(f'{HERE}/../liquidation_hazard')
W, R = f'{HERE}/work', f'{HERE}/results'
TNAME = sys.argv[1]
assert TNAME in ('y24', 'y_ep', 'y_frozen24')
FROZEN = TNAME == 'y_frozen24'
SMOKE = 'smoke' in sys.argv[2:]
TAG = f'_{TNAME}' + ('_smoke' if SMOKE else '')
DRAWS = 40 if SMOKE else 200
BAND = (0.01, 0.30)
DAY = 86_400_000
t0 = time.time()
os.makedirs(R, exist_ok=True)
log = lambda s: print(f'[{TNAME} {time.time() - t0:5.0f}s] {s}', flush=True)

rows = pd.read_parquet(f'{HZ}/work/rows.parquet')
mraw = pd.read_parquet(f'{W}/market_raw.parquet')
mraw7 = pd.read_parquet(f'{W}/market_raw_shift7.parquet')
mrawd = pd.read_parquet(f'{W}/market_raw_dayopen.parquet')
assert len(mraw) == len(rows) == len(mraw7) == len(mrawd)
if FROZEN:      # censored rows (24 h window past 2024-12-31T23:59Z; test only) are dropped
    fz = pd.read_parquet(f'{W}/frozen.parquet').y_frozen24.to_numpy()
    keep = np.isfinite(fz)
    rows = rows[keep].reset_index(drop=True)
    rows['y_frozen24'] = fz[keep]
    mraw, mraw7, mrawd = (d[keep].reset_index(drop=True) for d in (mraw, mraw7, mrawd))
if SMOKE:
    keep = np.random.default_rng(1).random(rows.trader.max() + 1) < 0.1
    keep = keep[rows.trader.to_numpy()]
    rows, mraw, mraw7, mrawd = (d[keep].reset_index(drop=True) for d in (rows, mraw, mraw7, mrawd))
side = rows.side.to_numpy(float)
asset_eth = rows.asset_eth.to_numpy(float)


def market_block(raw, side_used):
    xd, mm = by_symbol_x(raw)
    shr = raw[[c for c in raw.columns if c.startswith('sh_')]].rename(columns=lambda c: c[3:])
    xl = shared_x(shr, asset_eth)
    return pd.concat([align(xd, side_used), mm, align(xl, side_used)], axis=1)


F = pd.concat([transform(rows), market_block(mraw, side)], axis=1)
M_MIRROR = market_block(mraw, -side)                       # directional columns aligned to the wrong side
M_SHIFT = market_block(mraw7, side)                        # the same minute 7 days earlier
M_DAYOPEN = market_block(mrawd, side)                      # the candle that opened the row's UTC day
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
y = rows[TNAME].to_numpy(float)
log(f'train rows {len(tr_idx):,}, test rows {len(te_idx):,}; columns A {len(A_COLS)} S {len(S_COLS)} T {len(T_COLS)} '
    f'Mdir {len(MDIR)} Mmag {len(MMAG)} Mdir_long {len(MDIR_LONG)}')

AST = A_COLS + S_COLS + T_COLS
SETS = {'A': A_COLS, 'A+S+T': AST, 'A+S+T+Mmag': AST + MMAG, 'A+S+T+Mdir': AST + MDIR, 'A+S+T+Mall': AST + MDIR + MMAG,
        'A+Mdir': A_COLS + MDIR, 'A+S+T+Mdir_long': AST + MDIR_LONG}
DIRCOLS = set(MDIR) | set(MDIR_LONG)


def wlogloss(yy, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / w.sum())


# ----- fit_lr / fit_hgb: copied from ../liquidation_hazard/fit_models.py (unchanged apart from returning X builders) -----
def fit_lr(cols, yv, Fx=None):
    Fx = F if Fx is None else Fx
    a, b = tr_idx[~is_val], tr_idx[is_val]
    prep = fit_prep(Fx.iloc[a], cols)
    Xa, Xb = lr_design(Fx.iloc[a], cols, prep), lr_design(Fx.iloc[b], cols, prep)
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(Xa, yv[a], sample_weight=w_tr[~is_val])
        ll = wlogloss(yv[b], m.predict_proba(Xb)[:, 1], w_tr[is_val])
        if best is None or ll < best[0]:
            best = (ll, C)
    prep = fit_prep(Fx.iloc[tr_idx], cols)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(lr_design(Fx.iloc[tr_idx], cols, prep), yv[tr_idx], sample_weight=w_tr)
    p = m.predict_proba(lr_design(Fx.iloc[te_idx], cols, prep))[:, 1]
    return p, dict(model=m, prep=prep, cols=cols), dict(C=best[1], val_logloss=best[0])


def fit_hgb(cols, yv, Fx=None):
    Fx = F if Fx is None else Fx
    X = Fx[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                  categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
    a, b = tr_idx[~is_val], tr_idx[is_val]
    m = HistGradientBoostingClassifier(max_iter=150 if SMOKE else 600, **params).fit(X[a], yv[a], sample_weight=w_tr[~is_val])
    losses = [wlogloss(yv[b], p[:, 1], w_tr[is_val]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], yv[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], m, dict(iterations=it, val_logloss=float(min(losses)))


def predict(model, kind, cols, Fx):
    """Score a fitted model on the test rows of another feature frame (same columns)."""
    if kind == 'hgb':
        return model.predict_proba(Fx[cols].to_numpy(float)[te_idx])[:, 1]
    return model['model'].predict_proba(lr_design(Fx.iloc[te_idx], cols, model['prep']))[:, 1]


# ---------- bootstrap machinery: whole traders (as fit_models.py) and whole UTC days ----------
def draws_for(groups, seed):
    uniq, code = np.unique(groups, return_inverse=True)
    n = len(uniq)
    g = np.random.default_rng(seed)
    counts = np.vstack([np.ones(n), np.stack([np.bincount(g.integers(0, n, n), minlength=n) for _ in range(DRAWS)])]).astype(float)
    return counts, code, n


counts_tr, code_tr, n_tr = draws_for(trader[te_idx], 0)
day_te = rows.t_src.to_numpy()[te_idx] // DAY
counts_day, code_day, n_day = draws_for(day_te, 1)
week_te = (rows.t_src.to_numpy()[te_idx] // DAY + 3) // 7          # Monday-based UTC weeks
counts_wk, code_wk, n_wk = draws_for(week_te, 4)
BOOT = {'trader': (counts_tr, code_tr), 'day': (counts_day, code_day), 'week': (counts_wk, code_wk)}


def ci(d):
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    return (float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))) if len(d) else (np.nan, np.nan)


class Scorer:
    """AUROC, log loss, Brier (weighted) on a subset of the test rows, point estimate + bootstrap draws (as fit_models.py)."""

    def __init__(self, yv, mask, counts, code):
        self.y, self.mask = yv[mask], mask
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


METRICS = ('auroc', 'logloss', 'brier')
p_arith_te = rows.p_arith.to_numpy()[te_idx]
SUBSETS = dict(all=np.ones(len(te_idx), bool), in_band=(p_arith_te >= BAND[0]) & (p_arith_te <= BAND[1]))
y_te = y[te_idx]
SC = {(b, s): Scorer(y_te, m, *BOOT[b]) for b in BOOT for s, m in SUBSETS.items()}

preds, fits, bundle = {}, [], {}
# arithmetic baselines
preds[('arith_raw', 'formula')] = p_arith_te
p0, m0, i0 = fit_lr(['logit_p_arith'], y)
preds[('arith_cal', 'logistic')] = p0
fits.append(dict(features='arith_cal', model='logistic', n_features=1, **i0))
for sname, cols in SETS.items():
    for mname, fitter in (('logistic', fit_lr), ('hgb', fit_hgb)):
        p, mdl, info = fitter(cols, y)
        preds[(sname, mname)], bundle[(sname, mname)] = p, mdl
        fits.append(dict(features=sname, model=mname, n_features=len(cols), **info))
    log(f'{sname} fitted')

# ---------- sanity: the baseline reproduces ../liquidation_hazard exactly ----------
ref = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
assert np.array_equal(ref.decision_id.to_numpy(), rows.decision_id.to_numpy()[te_idx]) or SMOKE or FROZEN
sanity = {}
if not SMOKE and not FROZEN:
    for key in [('arith_cal', 'logistic'), ('A', 'logistic'), ('A', 'hgb'), ('A+S+T', 'logistic'), ('A+S+T', 'hgb')]:
        sanity[f'max_abs_diff_{key[0]}_{key[1]}'] = float(np.abs(preds[key] - ref[f'p_{TNAME}_{key[0]}_{key[1]}'].to_numpy()).max())
    preds[('A+S (ref)', 'hgb')] = ref[f'p_{TNAME}_A+S_hgb'].to_numpy()
    preds[('A+S (ref)', 'logistic')] = ref[f'p_{TNAME}_A+S_logistic'].to_numpy()
log(f'sanity {sanity}')

# ---------- placebos ----------
mir = {}
for sname in ('A+S+T+Mdir', 'A+S+T+Mall', 'A+Mdir', 'A+S+T+Mdir_long'):
    cols = SETS[sname]
    Fm = F.copy()
    dc = [c for c in cols if c in DIRCOLS]
    Fm[dc] = M_MIRROR[dc].to_numpy()
    for mname in ('logistic', 'hgb'):
        preds[(sname + ' | mirrored', mname)] = predict(bundle[(sname, mname)], mname, cols, Fm)
    del Fm
log('mirror scored')
F_shift = F.copy()
mcols = MDIR + MMAG + MDIR_LONG
F_shift[mcols] = M_SHIFT[mcols].to_numpy()
for sname in ('A+S+T+Mdir', 'A+S+T+Mall', 'A+S+T+Mdir_long'):
    for mname, fitter in (('logistic', fit_lr), ('hgb', fit_hgb)):
        p, _, info = fitter(SETS[sname], y, F_shift)
        preds[(sname + ' | shift 7d', mname)] = p
        fits.append(dict(features=sname + ' | shift 7d', model=mname, n_features=len(SETS[sname]), **info))
    log(f'time shift {sname} done')
del F_shift
F_day = F.copy()
F_day[MDIR] = M_DAYOPEN[MDIR].to_numpy()
for mname, fitter in (('logistic', fit_lr), ('hgb', fit_hgb)):
    p, _, info = fitter(SETS['A+S+T+Mdir'], y, F_day)
    preds[('A+S+T+Mdir | day-open', mname)] = p
    fits.append(dict(features='A+S+T+Mdir | day-open', model=mname, n_features=len(SETS['A+S+T+Mdir']), **info))
del F_day
log('day-open done')
F_shuf = F.copy()
cell = pd.Series(list(zip(rows.t_src.to_numpy() // DAY, rows.asset.to_numpy(), rows.side.to_numpy())))
cell_code = pd.factorize(cell)[0]
srng = np.random.default_rng(13)
src = np.arange(len(rows))
order = np.argsort(cell_code, kind='stable')
bounds = np.flatnonzero(np.diff(cell_code[order])) + 1
for g in np.split(order, bounds):
    src[g] = g[srng.permutation(len(g))]
F_shuf[MDIR] = F[MDIR].to_numpy()[src]
shuffle_info = dict(cells=int(cell_code.max() + 1), rows_moved=float((src != np.arange(len(rows))).mean()))
for mname, fitter in (('logistic', fit_lr), ('hgb', fit_hgb)):
    p, _, info = fitter(SETS['A+S+T+Mdir'], y, F_shuf)
    preds[('A+S+T+Mdir | shuffled in day x asset x side', mname)] = p
    fits.append(dict(features='A+S+T+Mdir | shuffled', model=mname, n_features=len(SETS['A+S+T+Mdir']), **info))
del F_shuf
log('shuffle done')

# ---------- scores ----------
scores = {}
for key, p in preds.items():
    for (b, s), sc in SC.items():
        scores[(*key, b, s)] = sc(p)
score_rows = []
for (sname, mname, b, s), a in scores.items():
    if b != 'trader':
        continue
    r = dict(target=TNAME, features=sname, model=mname, subset=s, test_rows=int(SUBSETS[s].sum()),
             prevalence=float(np.average(y_te[SUBSETS[s]], weights=w_te[SUBSETS[s]])))
    for k, m in enumerate(METRICS):
        r[m] = float(a[0, k])
        r[f'{m}_lo'], r[f'{m}_hi'] = ci(a[1:, k])
        r[f'{m}_lo_day'], r[f'{m}_hi_day'] = ci(scores[(sname, mname, 'day', s)][1:, k])
        r[f'{m}_lo_week'], r[f'{m}_hi_week'] = ci(scores[(sname, mname, 'week', s)][1:, k])
    score_rows.append(r)
pd.DataFrame(score_rows).to_csv(f'{R}/scores{TAG}.csv', index=False)

COMPARE = []
for mname in ('logistic', 'hgb'):
    for sname in ('A+S+T+Mmag', 'A+S+T+Mdir', 'A+S+T+Mall', 'A+S+T+Mdir_long',
                  'A+S+T+Mdir | mirrored', 'A+S+T+Mall | mirrored', 'A+S+T+Mdir_long | mirrored',
                  'A+S+T+Mdir | shift 7d', 'A+S+T+Mall | shift 7d', 'A+S+T+Mdir_long | shift 7d',
                  'A+S+T+Mdir | shuffled in day x asset x side', 'A+S+T+Mdir | day-open'):
        COMPARE.append(((sname, mname), ('A+S+T', mname), 'over A+S+T'))
    COMPARE += [(('A+S+T+Mdir', mname), ('A+S+T+Mdir | mirrored', mname), 'true side over mirrored side (directional part)'),
                (('A+S+T+Mall', mname), ('A+S+T+Mall | mirrored', mname), 'true side over mirrored side (directional part)'),
                (('A+S+T+Mdir_long', mname), ('A+S+T+Mdir_long | mirrored', mname), 'true side over mirrored side (directional part)'),
                (('A+S+T+Mdir', mname), ('A+S+T+Mdir | shift 7d', mname), 'true over time-shifted'),
                (('A+S+T+Mall', mname), ('A+S+T+Mall | shift 7d', mname), 'true over time-shifted'),
                (('A+S+T+Mdir_long', mname), ('A+S+T+Mdir_long | shift 7d', mname), 'true over time-shifted'),
                (('A+S+T+Mdir', mname), ('A+S+T+Mdir | shuffled in day x asset x side', mname), 'true over shuffled'),
                (('A+S+T+Mdir', mname), ('A+S+T+Mdir | day-open', mname), 'true over day-open'),
                (('A+S+T+Mall', mname), ('A+S+T+Mmag', mname), 'Mdir over Mmag (given Mmag)'),
                (('A+Mdir', mname), ('A', mname), 'over A'),
                (('A+Mdir | mirrored', mname), ('A', mname), 'over A'),
                (('A+Mdir', mname), ('A+Mdir | mirrored', mname), 'true side over mirrored side (directional part)')]
    for sname in ('A', 'A+S+T', 'A+S+T+Mmag', 'A+S+T+Mdir', 'A+S+T+Mall', 'A+Mdir', 'A+S+T+Mdir_long'):
        COMPARE.append(((sname, mname), ('arith_cal', 'logistic'), 'over the calibrated first-passage score'))
COMPARE.append((('A+S+T+Mall', 'hgb'), ('A+S+T+Mall', 'logistic'), 'HGB over logistic'))
gain_rows = []
for (ka, kb, lab) in COMPARE:
    for s in SUBSETS:
        g = dict(target=TNAME, subset=s, a=f'{ka[0]} / {ka[1]}', b=f'{kb[0]} / {kb[1]}', meaning=lab)
        for b in BOOT:
            A_, B_ = scores[(*ka, b, s)], scores[(*kb, b, s)]
            d = A_ - B_
            sfx = '' if b == 'trader' else f'_{b}'
            for k, m in enumerate(METRICS):
                g[f'd_{m}'] = float(d[0, k])
                g[f'd_{m}_lo{sfx}'], g[f'd_{m}_hi{sfx}'] = ci(d[1:, k])
            g['brier_skill'] = float(1 - A_[0, 2] / B_[0, 2])
            g[f'brier_skill_lo{sfx}'], g[f'brier_skill_hi{sfx}'] = ci(1 - A_[1:, 2] / B_[1:, 2])
        gain_rows.append(g)
pd.DataFrame(gain_rows).to_csv(f'{R}/gains{TAG}.csv', index=False)
log('scores and gains written')

# ---------- permutation importance (test rows, increase in weighted log loss) ----------
imp_rows = []
GROUPS = {'A': A_COLS, 'S': S_COLS, 'T': T_COLS, 'Mdir': MDIR, 'Mmag': MMAG, 'Mdir_long': MDIR_LONG}
r2 = np.random.default_rng(3)
for sname in ('A+S+T+Mall', 'A+S+T+Mdir', 'A+S+T+Mdir_long'):
    cols = SETS[sname]
    for mname in ('hgb', 'logistic'):
        mdl = bundle[(sname, mname)]
        Fte = F.iloc[te_idx][cols].reset_index(drop=True)
        X = Fte.to_numpy(float)                       # permuted in place and restored
        base = wlogloss(y_te, predict(mdl, mname, cols, F), w_te)

        def score_now():
            if mname == 'hgb':
                return mdl.predict_proba(X)[:, 1]
            return mdl['model'].predict_proba(lr_design(pd.DataFrame(X, columns=cols), cols, mdl['prep']))[:, 1]

        def perm_increase(j, repeats):
            inc = []
            orig = X[:, j].copy()
            for _ in range(repeats):
                X[:, j] = orig[r2.permutation(len(X))]
                inc.append(wlogloss(y_te, score_now(), w_te) - base)
            X[:, j] = orig
            return inc

        for gname, gcols in GROUPS.items():
            if not set(gcols) <= set(cols):
                continue
            inc = perm_increase([cols.index(c) for c in gcols], 5)
            imp_rows.append(dict(target=TNAME, features=sname, model=mname, level='group', name=gname,
                                 logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
        if sname in ('A+S+T+Mall', 'A+S+T+Mdir_long') and mname == 'hgb' and not SMOKE:
            for c in (MDIR + MMAG if sname == 'A+S+T+Mall' else MDIR_LONG):
                inc = perm_increase([cols.index(c)], 3)
                imp_rows.append(dict(target=TNAME, features=sname, model=mname, level='feature', name=c,
                                     logloss_increase=float(np.mean(inc)), sd=float(np.std(inc))))
    log(f'importance {sname} done')
pd.DataFrame(imp_rows).to_csv(f'{R}/importance{TAG}.csv', index=False)

# ---------- save ----------
pd.DataFrame(fits).to_csv(f'{R}/fits{TAG}.csv', index=False)
pt = rows.iloc[te_idx][['decision_id', 'trader', 't_src', 'asset', 'side', 'w', 'y24', 'y_ep', 'p_arith'] + (['y_frozen24'] if FROZEN else [])].copy()
for (sname, mname), p in preds.items():
    pt[f'p_{sname}_{mname}'] = p
pt.to_parquet(f'{W}/preds_market{TAG}.parquet')
with open(f'{W}/models_market{TAG}.pkl', 'wb') as f:
    pickle.dump(dict(models=bundle, sets=SETS, target=TNAME), f)
sanity.update(dict(shuffle=shuffle_info, test_days=int(n_day), test_traders=int(n_tr), train_rows=int(len(tr_idx)), test_rows=int(len(te_idx)),
                   test_weeks=int(n_wk), in_band_rows=int(SUBSETS['in_band'].sum()), shift7_missing_train_rows=int(M_SHIFT[MDIR].isna().all(axis=1).to_numpy()[tr_idx].sum()),
                   elapsed_s=time.time() - t0))
json.dump(sanity, open(f'{R}/sanity{TAG}.json', 'w'), indent=1)
log('done')
