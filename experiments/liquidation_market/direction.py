"""Raw directional predictability: can the 128 market features predict the sign of the next 60 / 1440 minutes' return?

Minutes: candle ends T in 2024-07-01 .. 2024-09-30 (train) and 2024-10-01 .. 2024-12-31 (test), BTC and ETH separately.
Label: up = log(C_{T+h} / C_T) > 0, C_T the close of the candle ending at T (Binance minute klines); minutes with a zero
forward return are dropped. A minute is used only when its whole label window stays inside its quarter
(T + h <= 2024-10-01 for train, T + h <= 2025-01-01 for test), so no training label sees the test quarter and nothing
after 2025-01-01 is read. Features: the 128 by-symbol features at T (primary) and, as a supplement, the 127 shared
features on hour / day / week bars (all but the price level close_1m).

Models: HistGradientBoosting (the hazard model's hyperparameters; iterations up to 600 chosen on a time-ordered
validation block, the last 20% of training minutes, with the fit block ending h minutes before it) and L2 logistic
(standardized, clipped at the training 0.5 / 99.5 percentiles, missing set to 0 with an indicator; C in {0.01, 0.1, 1,
10} chosen on the same block), then refit on all training minutes. References: the majority class of the training
quarter (AUROC 0.5 by construction), the hindsight best constant of the test quarter, and the momentum rule
score = past h-minute return (AUROC < 0.5 means reversal).

Test metrics: AUROC, accuracy at 0.5, log loss, Brier; 200 draws of whole test days (UTC day of T, seed 2), paired
across scores. Unweighted. Writes results/direction.csv and results/direction.json.
"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hazard_model import fit_prep, lr_design  # noqa: E402

W, R = f'{HERE}/work', f'{HERE}/results'
MIN, DAY = 60_000, 86_400_000
ms = lambda s: int(pd.Timestamp(s, tz='UTC').timestamp() * 1000)
TR0, TE0, END = ms('2024-07-01'), ms('2024-10-01'), ms('2025-01-01')
DRAWS = 200
SMOKE = 'smoke' in sys.argv[1:]
t0 = time.time()
log = lambda s: print(f'[{time.time() - t0:5.0f}s] {s}', flush=True)

mp = pd.read_parquet(f'{W}/minutes.parquet')
FCOLS = [c for c in mp.columns if c.startswith('f_')]
SCOLS = [c for c in mp.columns if c.startswith('s_')]
assert len(FCOLS) == 128 and len(SCOLS) == 127


def auc_acc(y, p, Wm):
    """AUROC and accuracy for each weight row of Wm (point + draws)."""
    u, inv = np.unique(p, return_inverse=True)
    out = []
    for w in Wm:
        pos = np.bincount(inv, w * y, len(u))
        neg = np.bincount(inv, w * (1 - y), len(u))
        below = np.cumsum(neg) - neg
        auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())
        acc = (w * ((p > 0.5) == (y > 0))).sum() / w.sum()
        pc = np.clip(p, 1e-6, 1 - 1e-6)
        ll = -(w * (y * np.log(pc) + (1 - y) * np.log(1 - pc))).sum() / w.sum()
        br = (w * (pc - y) ** 2).sum() / w.sum()
        out.append((auc, acc, ll, br))
    return np.array(out)


def ci(d):
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


rows_out, info = [], {}
for asset in ('BTC', 'ETH'):
    d = mp[mp.asset == asset].reset_index(drop=True)
    T = d.candle_end_ms.to_numpy()
    assert (np.diff(T) == MIN).all()
    C = d.close.to_numpy()
    info[f'{asset}_quarter_returns'] = dict(
        train=float(np.log(C[T == TE0][0] / C[T == TR0][0])), test=float(np.log(C[T == END][0] / C[T == TE0][0])))
    for h in (60, 1440):
        fwd = np.full(len(T), np.nan)
        fwd[:-h] = np.log(C[h:] / C[:-h])
        past = np.full(len(T), np.nan)
        past[h:] = np.log(C[h:] / C[:-h])
        tr = (T >= TR0) & (T + h * MIN <= TE0) & np.isfinite(fwd) & (fwd != 0)
        te = (T >= TE0) & (T < END) & (T + h * MIN <= END) & np.isfinite(fwd) & (fwd != 0)
        if SMOKE:
            tr &= (np.arange(len(T)) % 10 == 0)
            te &= (np.arange(len(T)) % 10 == 0)
        tr_i, te_i = np.flatnonzero(tr), np.flatnonzero(te)
        y = (fwd > 0).astype(float)
        ytr, yte = y[tr_i], y[te_i]
        n_val = int(0.2 * len(tr_i))
        val_start = T[tr_i[-n_val]]
        fit_i = tr_i[T[tr_i] + h * MIN <= val_start]
        val_i = tr_i[-n_val:]
        # day-block draws on the test minutes
        dcode = pd.factorize(T[te_i] // DAY)[0]
        nd = dcode.max() + 1
        g = np.random.default_rng(2)
        Wm = np.vstack([np.ones(nd), np.stack([np.bincount(g.integers(0, nd, nd), minlength=nd) for _ in range(DRAWS)])])[:, dcode].astype(float)
        maj = float(ytr.mean() > 0.5)
        key = f'{asset}_h{h}'
        info[key] = dict(train_minutes=int(len(tr_i)), test_minutes=int(len(te_i)), test_days=int(nd), up_share_train=float(ytr.mean()),
                         up_share_test=float(yte.mean()), majority_class_train='up' if maj else 'down', fit_minutes=int(len(fit_i)),
                         val_minutes=int(len(val_i)))
        scores = {'majority class of the training quarter': np.full(len(te_i), float(ytr.mean())),
                  'hindsight best constant (test quarter)': np.full(len(te_i), float(yte.mean())),
                  'momentum rule: past h-minute return': 0.5 + np.clip(past[te_i], -0.49, 0.49)}
        for fname, cols in (('by-symbol 128', FCOLS), ('shared 127 (hour/day/week bars)', SCOLS)):
            Xd = d[cols]
            # HGB
            params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, early_stopping=False, random_state=0)
            X = Xd.to_numpy(float)
            m = HistGradientBoostingClassifier(max_iter=150 if SMOKE else 600, **params).fit(X[fit_i], y[fit_i])
            losses = []
            for p in m.staged_predict_proba(X[val_i]):
                pc = np.clip(p[:, 1], 1e-6, 1 - 1e-6)
                losses.append(float(-(y[val_i] * np.log(pc) + (1 - y[val_i]) * np.log(1 - pc)).mean()))
            it = max(int(np.argmin(losses)) + 1, 10)
            m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_i], ytr)
            scores[f'HGB, {fname}'] = m.predict_proba(X[te_i])[:, 1]
            info[key][f'hgb_iterations_{fname}'] = it
            info[key][f'hgb_val_logloss_{fname}'] = float(min(losses))
            # logistic
            prep = fit_prep(Xd.iloc[fit_i], cols)
            Xa, Xb = lr_design(Xd.iloc[fit_i], cols, prep), lr_design(Xd.iloc[val_i], cols, prep)
            best = None
            for Cc in (0.01, 0.1, 1.0, 10.0):
                lm = LogisticRegression(C=Cc, max_iter=3000).fit(Xa, y[fit_i])
                pc = np.clip(lm.predict_proba(Xb)[:, 1], 1e-6, 1 - 1e-6)
                ll = float(-(y[val_i] * np.log(pc) + (1 - y[val_i]) * np.log(1 - pc)).mean())
                if best is None or ll < best[0]:
                    best = (ll, Cc)
            prep = fit_prep(Xd.iloc[tr_i], cols)
            lm = LogisticRegression(C=best[1], max_iter=3000).fit(lr_design(Xd.iloc[tr_i], cols, prep), ytr)
            scores[f'logistic, {fname}'] = lm.predict_proba(lr_design(Xd.iloc[te_i], cols, prep))[:, 1]
            info[key][f'logistic_C_{fname}'] = best[1]
            log(f'{key} {fname} fitted (HGB {it} iterations, logistic C {best[1]})')
        res = {k: auc_acc(yte, p, Wm) for k, p in scores.items()}
        base = res['majority class of the training quarter']
        for k, a in res.items():
            r = dict(asset=asset, horizon_min=h, score=k, test_minutes=int(len(te_i)), test_days=int(nd), up_share_test=float(yte.mean()))
            for j, mname in enumerate(('auroc', 'accuracy', 'logloss', 'brier')):
                r[mname] = float(a[0, j])
                r[f'{mname}_lo'], r[f'{mname}_hi'] = ci(a[1:, j])
            dd = a[:, 1] - base[:, 1]
            r['d_accuracy_vs_majority'] = float(dd[0])
            r['d_accuracy_vs_majority_lo'], r['d_accuracy_vs_majority_hi'] = ci(dd[1:])
            rows_out.append(r)
        log(f'{key} scored')
pd.DataFrame(rows_out).to_csv(f'{R}/direction{"_smoke" if SMOKE else ""}.csv', index=False)
json.dump(info, open(f'{R}/direction{"_smoke" if SMOKE else ""}.json', 'w'), indent=1)
log('done')
