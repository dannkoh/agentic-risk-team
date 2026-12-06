"""Train, validation and test scores for every liquidation model, beside the barrier probability on the same rows.

Each experiment reported only test scores (and validation log loss), so the models are refitted here with their own
procedure and scored on every split. The procedure is liquidation_hazard/fit_models.py unchanged:
  fit traders    80% of training traders, episodes starting 2024-07-01 .. 09-30 (seed 5)
  validation     the other 20% of training traders, same days; chooses iterations or C
  full refit     all training rows at the chosen iterations or C; this is the model the paper scores on the test quarter
  test           episodes starting 2024-10-01 .. 12-31
Splits scored:
  train          the 80% model on the rows it was fitted on
  validation     the 80% model on the held-out traders
  train_refit    the full refit on all training rows (in sample)
  test           the full refit on the test quarter (reproduces the published test scores)
  test_fit80     the 80% model on the test quarter (separates the refit from the change of quarter)
  ts_same_days   fitted on July-August fit traders, scored on July-August held-out traders
  ts_september   fitted on all July-August traders at the iterations or C chosen there, scored on every September row
Metrics are weighted by w: AUROC, log loss, Brier, accuracy at p >= 0.5. The barrier probability p_arith has no fitted
parameter and is scored on the same rows, so any change in its score between splits is a change of population.
Intervals: 200 whole-trader draws and 200 calendar-day draws of the episode start, paired across models.
Test draws reuse fit_models' seeds (trader 0) and analyze's (day 1); validation uses 2 and 3 as model_capacity does.
No row from 2025 onwards is read: Study asserts it.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

EXP = os.environ.get('EXP_ROOT', REPO_ROOT + '/experiments')
HZ = f'{EXP}/liquidation_hazard'
FROZEN = f'{EXP}/midterm_followups/frozen_label/work/frozen_labels.parquet'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('SPLIT_OUT', f'{HERE}/out')
BAND = (0.01, 0.30)
DAY = 86_400_000
SEP = int(pd.Timestamp('2024-09-01', tz='UTC').timestamp() * 1000)
END_2024 = int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
HGB = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, early_stopping=False, random_state=0)
CGRID = (0.01, 0.1, 1.0, 10.0)
METRICS = ('auroc', 'logloss', 'brier', 'accuracy', 'mean_pred')
BOOT_SPLITS = ('train', 'validation', 'test', 'ts_september')
SEEDS = dict(test=(0, 1), validation=(2, 3), train=(4, 5), train_refit=(4, 5), test_fit80=(0, 1), ts_same_days=(6, 7), ts_september=(8, 9))


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


def load_rows(path=None):
    """The decision rows with the fixed-position label merged in, row order preserved."""
    rows = pd.read_parquet(path or f'{HZ}/work/rows.parquet')
    fr = pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24'])
    ids = rows.decision_id.to_numpy()
    rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
    assert (rows.decision_id.to_numpy() == ids).all() and rows.y_frozen24.notna().all()
    return rows


def smoke_filter(rows):
    keep = np.random.default_rng(1).random(rows.trader.max() + 1) < 0.1
    return keep[rows.trader.to_numpy()]


class Study:
    """Split indices, subsets and bootstrap draws for one frame of decision rows."""

    def __init__(self, rows, embargo=False, draws=200, barrier=None):
        assert rows.t_src.max() < END_2024, 'row from the sealed period'
        self.rows, self.draws = rows, draws
        train = (rows.period == 'train').to_numpy()
        test = (rows.period == 'test').to_numpy()
        if embargo:
            train &= rows.embargo_ok.to_numpy()
        self.tr_idx, self.te_idx = np.flatnonzero(train), np.flatnonzero(test)
        self.w = rows.w.to_numpy()
        self.trader = rows.trader.to_numpy()
        self.start = rows.start_ms.to_numpy()
        rng = np.random.default_rng(5)
        tr_traders = np.unique(self.trader[self.tr_idx])
        val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
        self.is_val = np.array([t in val_traders for t in self.trader[self.tr_idx]])
        self.a_idx, self.b_idx = self.tr_idx[~self.is_val], self.tr_idx[self.is_val]
        st = self.start[self.tr_idx]
        early, late = st < SEP, st >= SEP
        self.ea_idx, self.eb_idx = self.tr_idx[early & ~self.is_val], self.tr_idx[early & self.is_val]
        self.s_idx = self.tr_idx[late]
        self.split_idx = dict(train=self.a_idx, validation=self.b_idx, train_refit=self.tr_idx, test=self.te_idx,
                              test_fit80=self.te_idx, ts_same_days=self.eb_idx, ts_september=self.s_idx)
        self.barrier = rows.p_arith.to_numpy() if barrier is None else barrier
        hist = rows.t_n_prev.to_numpy() if 't_n_prev' in rows else None
        self.subsets = dict(all=lambda ix: np.ones(len(ix), bool),
                            in_band=lambda ix: (self.barrier[ix] >= BAND[0]) & (self.barrier[ix] <= BAND[1]))
        if hist is not None:
            self.subsets.update(with_history=lambda ix: hist[ix] > 0, no_history=lambda ix: hist[ix] == 0)
        self._boot = {}

    def boot(self, split):
        """(trader code, trader counts, day code, day counts) for a split; the test trader draws are fit_models'."""
        if split not in self._boot:
            ix = self.split_idx[split]
            _, tc = np.unique(self.trader[ix], return_inverse=True)
            _, dc = np.unique(self.start[ix] // DAY, return_inverse=True)
            nt, nd = tc.max() + 1, dc.max() + 1
            st, sd = SEEDS[split]
            rt, rd = np.random.default_rng(st), np.random.default_rng(sd)
            Ct = np.stack([np.bincount(rt.integers(0, nt, nt), minlength=nt) for _ in range(self.draws)])
            Cd = np.stack([np.bincount(rd.integers(0, nd, nd), minlength=nd) for _ in range(self.draws)])
            self._boot[split] = (tc, Ct, dc, Cd)
        return self._boot[split]

    def score(self, p, y, split, subset, boot=True):
        """Array (1 + 2 draws) x len(METRICS): point, trader draws, day draws. p and y are aligned with the split."""
        ix = self.split_idx[split]
        m = self.subsets[subset](ix)
        p_, y_ = np.clip(p[m], 1e-6, 1 - 1e-6), y[m]
        w0 = self.w[ix][m]
        u, inv = np.unique(p_, return_inverse=True)
        ll = -(y_ * np.log(p_) + (1 - y_) * np.log(1 - p_))
        br = (p_ - y_) ** 2
        ok = (p_ >= 0.5).astype(float) == y_

        def one(wt):
            pos, neg = np.bincount(inv, wt * y_, len(u)), np.bincount(inv, wt * (1 - y_), len(u))
            below = np.cumsum(neg) - neg
            auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()) if pos.sum() > 0 and neg.sum() > 0 else np.nan
            s = wt.sum()
            return auc, (wt * ll).sum() / s, (wt * br).sum() / s, (wt * ok).sum() / s, (wt * p_).sum() / s

        out = [one(w0)]
        if boot:
            tc, Ct, dc, Cd = self.boot(split)
            out += [one(w0 * Ct[d, tc[m]]) for d in range(self.draws)]
            out += [one(w0 * Cd[d, dc[m]]) for d in range(self.draws)]
        return np.array(out)

    def describe(self, y, split, subset):
        ix = self.split_idx[split]
        m = self.subsets[subset](ix)
        w0 = self.w[ix][m]
        return dict(rows=int(m.sum()), weighted_rows=float(w0.sum()), traders=int(len(np.unique(self.trader[ix][m]))),
                    prevalence=float(np.average(y[m], weights=w0)) if m.any() else np.nan)


def fit_hgb(st, F, cols, y, categorical, w_fit=None, cap=600, leaf=100, time_split=True):
    """fit_models.fit_hgb, keeping the predictions of the 80% model and the time split. Returns (preds, info)."""
    X = F[cols].to_numpy(float)
    cat = np.array([c in categorical for c in cols])
    params = {**HGB, 'min_samples_leaf': leaf, 'categorical_features': cat if cat.any() else None}
    wf = st.w if w_fit is None else w_fit
    a, b, tr, te = st.a_idx, st.b_idx, st.tr_idx, st.te_idx
    m = HistGradientBoostingClassifier(max_iter=cap, **params).fit(X[a], y[a], sample_weight=wf[a])
    losses = [wlogloss(y[b], p[:, 1], wf[b]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m80 = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[a], y[a], sample_weight=wf[a])
    full = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr], y[tr], sample_weight=wf[tr])
    preds = dict(train=m80.predict_proba(X[a])[:, 1], validation=m80.predict_proba(X[b])[:, 1],
                 test_fit80=m80.predict_proba(X[te])[:, 1], train_refit=full.predict_proba(X[tr])[:, 1],
                 test=full.predict_proba(X[te])[:, 1])
    info = dict(iterations=it, val_logloss=float(min(losses)), train_logloss_full=wlogloss(y[tr], preds['train_refit'], wf[tr]),
                fit80_logloss=wlogloss(y[a], preds['train'], wf[a]), cap_binds=bool(it == cap))
    if time_split:
        ea, eb, s = st.ea_idx, st.eb_idx, st.s_idx
        m = HistGradientBoostingClassifier(max_iter=cap, **params).fit(X[ea], y[ea], sample_weight=wf[ea])
        losses = [wlogloss(y[eb], p[:, 1], wf[eb]) for p in m.staged_predict_proba(X[eb])]
        it2 = max(int(np.argmin(losses)) + 1, 10)
        mf = HistGradientBoostingClassifier(max_iter=it2, **params).fit(X[ea], y[ea], sample_weight=wf[ea])
        both = np.r_[ea, eb]
        mb = HistGradientBoostingClassifier(max_iter=it2, **params).fit(X[both], y[both], sample_weight=wf[both])
        preds['ts_same_days'], preds['ts_september'] = mf.predict_proba(X[eb])[:, 1], mb.predict_proba(X[s])[:, 1]
        info['ts_iterations'] = it2
    return preds, info


def fit_lr(st, F, cols, y, fit_prep, lr_design, time_split=True):
    """fit_models.fit_lr, keeping the predictions of the 80% model and the time split. Returns (preds, info)."""
    w = st.w
    a, b, tr, te = st.a_idx, st.b_idx, st.tr_idx, st.te_idx

    def choose(fit_ix, val_ix):
        prep = fit_prep(F.iloc[fit_ix], cols)
        Xa, Xb = lr_design(F.iloc[fit_ix], cols, prep), lr_design(F.iloc[val_ix], cols, prep)
        best = None
        for C in CGRID:
            m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[fit_ix], sample_weight=w[fit_ix])
            ll = wlogloss(y[val_ix], m.predict_proba(Xb)[:, 1], w[val_ix])
            if best is None or ll < best[0]:
                best = (ll, C, m, prep)
        return best

    ll, C, m80, prep80 = choose(a, b)
    prep = fit_prep(F.iloc[tr], cols)
    full = LogisticRegression(C=C, max_iter=3000).fit(lr_design(F.iloc[tr], cols, prep), y[tr], sample_weight=w[tr])
    prob = lambda m, pr, ix: m.predict_proba(lr_design(F.iloc[ix], cols, pr))[:, 1]
    preds = dict(train=prob(m80, prep80, a), validation=prob(m80, prep80, b), test_fit80=prob(m80, prep80, te),
                 train_refit=prob(full, prep, tr), test=prob(full, prep, te))
    info = dict(C=C, val_logloss=ll, train_logloss_full=wlogloss(y[tr], preds['train_refit'], w[tr]),
                fit80_logloss=wlogloss(y[a], preds['train'], w[a]))
    if time_split:
        ea, eb, s = st.ea_idx, st.eb_idx, st.s_idx
        _, C2, mf, prepf = choose(ea, eb)
        both = np.r_[ea, eb]
        prepb = fit_prep(F.iloc[both], cols)
        mb = LogisticRegression(C=C2, max_iter=3000).fit(lr_design(F.iloc[both], cols, prepb), y[both], sample_weight=w[both])
        preds['ts_same_days'], preds['ts_september'] = prob(mf, prepf, eb), prob(mb, prepb, s)
        info['ts_C'] = C2
    return preds, info


def score_config(st, tag, meta, preds, targets, info, score_test=True):
    """Score the predictions against each label on every split and subset, write out/<tag>.json and out/<tag>.npz."""
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    recs, arrays = [], {}
    for tname, y_all in targets.items():
        for split, p in preds.items():
            if split in ('test', 'test_fit80') and not score_test:
                continue
            ix = st.split_idx[split]
            y = y_all[ix]
            for sub in st.subsets:
                boot = split in BOOT_SPLITS and sub in ('all', 'in_band')
                a = st.score(p, y, split, sub, boot=boot)
                b = st.score(st.barrier[ix], y, split, sub, boot=boot)
                r = dict(**meta, scored_on=tname, split=split, subset=sub, **st.describe(y, split, sub))
                for k, mt in enumerate(METRICS):
                    r[mt] = float(a[0, k])
                    r[f'barrier_{mt}'] = float(b[0, k])
                r['d_auroc_vs_barrier'] = r['auroc'] - r['barrier_auroc']
                r['majority_accuracy'] = max(r['prevalence'], 1 - r['prevalence'])
                if boot:
                    D = st.draws
                    for name, v in (('auroc', a[:, 0]), ('barrier_auroc', b[:, 0]), ('d_auroc_vs_barrier', a[:, 0] - b[:, 0]),
                                    ('accuracy', a[:, 3]), ('barrier_accuracy', b[:, 3])):
                        vt, vd = v[1:1 + D], v[1 + D:]
                        vt, vd = vt[np.isfinite(vt)], vd[np.isfinite(vd)]
                        r[f'{name}_trader_lo'], r[f'{name}_trader_hi'] = [float(x) for x in np.percentile(vt, [2.5, 97.5])]
                        r[f'{name}_day_lo'], r[f'{name}_day_hi'] = [float(x) for x in np.percentile(vd, [2.5, 97.5])]
                    arrays[f'{tname}|{split}|{sub}|model'] = a[:, 0]
                    arrays[f'{tname}|{split}|{sub}|barrier'] = b[:, 0]
                recs.append(r)
    with open(f'{OUT}/{tag}.json', 'w') as f:
        json.dump(dict(meta=meta, info=info, scores=recs, seconds_scoring=time.time() - t0), f)
    np.savez_compressed(f'{OUT}/{tag}.npz', **{f'pred|{k}': v.astype('float32') for k, v in preds.items()}, **arrays)
    return recs
