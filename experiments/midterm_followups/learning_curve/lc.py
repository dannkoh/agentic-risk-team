"""Learning curves for the liquidation model: does more training data of the same kind raise its score or its lead over
the barrier probability?

Traders curve: fit on nested whole-trader samples of the 18,676 fit traders (5%, 10%, 25%, 50%, 75%, five permutations
each), then all fit traders, then all training traders at the iterations or C chosen for all fit traders (the paper's
model). Validation scores at that last size are in sample. Whole traders, since a trader's rows are not independent; test
rows from traders in the fit rise with size (32% of test weight at all fit traders). Iterations or C are chosen on the same
held-out validation traders at every size, so selection does not shrink with the sample. Otherwise fit_models.py's
procedure unchanged, including min_samples_leaf 100. Input values do not change with the sample: a trader's history
inputs still start cold on 2024-07-01, so this tests more traders, not longer histories.
Each traders point is scored on the test quarter and validation, and a second set fitted on July-August rows only is
scored on September, before the test quarter's change of regime. The split is by episode start, so these fits hold some
decisions dated in September or later (2.8% of weight at all fit traders), and the test-quarter fits hold some dated in October
or later (also 2.8%). liquidation_hazard's embargo fits drop those episodes.
Days curve: fit on all fit traders' rows in a window of episode-start days before 2024-10-01 (last 14, 28, 56 and 92
days, first 28 and 56 days), selection on the validation traders' rows in that window, scored on the test quarter.
Intervals: fit_models' test trader draws (seed 0) and day draws (seed 1), paired across sizes and with the barrier.
Usage: OMP_NUM_THREADS=4 python -B lc.py <config index> [smoke], or lc.py list. Writes out/<config>.json and .npz.
"""
import json
import os
import sys
import time

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(f'{HERE}/../split_scores'))
import core  # noqa: E402

sys.path.insert(0, core.HZ)
from hazard_model import CATEGORICAL, SETS, fit_prep, lr_design, transform  # noqa: E402

OUT = f'{HERE}/out'
SHARES = (0.05, 0.10, 0.25, 0.50, 0.75)
REPEATS = 5
DAY = core.DAY
Q_END = 1727740800000     # 2024-10-01 00:00 UTC
WINDOWS = (('last', 14), ('last', 28), ('last', 56), ('last', 92), ('first', 28), ('first', 56))


def configs():
    out = [dict(target=t, features='A+S+T', model=m) for t in ('y24', 'y_frozen24', 'y_half') for m in ('logistic', 'hgb')]
    out += [dict(target='y24', features='A', model=m) for m in ('logistic', 'hgb')]
    out += [dict(target='y24', features='A+S+T+O', model=m) for m in ('logistic', 'hgb')]
    for c in out:
        c['tag'] = f"{c['target']}__{c['features']}__{c['model']}"
        c['windows'] = c['target'] == 'y24' and c['features'] != 'A'
    return out


def load(c, smoke):
    if c['features'] == 'A+S+T+O':
        sys.path.insert(0, f'{core.EXP}/liquidation_stops')
        import stops_model as sm
        rows = core.load_rows(f'{core.EXP}/liquidation_stops/work/rows.parquet')
        tf, cols = sm.transform, sm.SETS[c['features']]
    else:
        rows = core.load_rows()
        tf, cols = transform, SETS[c['features']]
    if smoke:
        rows = rows[core.smoke_filter(rows)].reset_index(drop=True)
    return rows, tf(rows), cols, core.Study(rows, draws=20 if smoke else 200)


class Fitter:
    def __init__(self, st, F, cols, y, model, cap):
        self.st, self.F, self.cols, self.y, self.model, self.cap = st, F, cols, y, model, cap
        self.w = st.w
        if model == 'hgb':
            self.X = F[cols].to_numpy(float)
            cat = np.array([x in CATEGORICAL for x in cols])
            self.params = {**core.HGB, 'categorical_features': cat if cat.any() else None}

    def choose(self, fit_ix, val_ix):
        """Iterations or C chosen on val_ix for a model fitted on fit_ix."""
        y, w = self.y, self.w
        if self.model == 'hgb':
            m = HistGradientBoostingClassifier(max_iter=self.cap, **self.params).fit(self.X[fit_ix], y[fit_ix], sample_weight=w[fit_ix])
            losses = [core.wlogloss(y[val_ix], p[:, 1], w[val_ix]) for p in m.staged_predict_proba(self.X[val_ix])]
            return max(int(np.argmin(losses)) + 1, 10)
        prep = fit_prep(self.F.iloc[fit_ix], self.cols)
        Xa, Xb = lr_design(self.F.iloc[fit_ix], self.cols, prep), lr_design(self.F.iloc[val_ix], self.cols, prep)
        best = None
        for C in core.CGRID:
            m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[fit_ix], sample_weight=w[fit_ix])
            ll = core.wlogloss(y[val_ix], m.predict_proba(Xb)[:, 1], w[val_ix])
            if best is None or ll < best[0]:
                best = (ll, C)
        return best[1]

    def fit(self, fit_ix, hyper):
        """Returns predict(ix) for a model fitted on fit_ix at the chosen iterations or C."""
        y, w = self.y, self.w
        if self.model == 'hgb':
            m = HistGradientBoostingClassifier(max_iter=hyper, **self.params).fit(self.X[fit_ix], y[fit_ix], sample_weight=w[fit_ix])
            return lambda ix: m.predict_proba(self.X[ix])[:, 1]
        prep = fit_prep(self.F.iloc[fit_ix], self.cols)
        m = LogisticRegression(C=hyper, max_iter=3000).fit(lr_design(self.F.iloc[fit_ix], self.cols, prep), y[fit_ix], sample_weight=w[fit_ix])
        return lambda ix: m.predict_proba(lr_design(self.F.iloc[ix], self.cols, prep))[:, 1]


def subset(idx, trader, keep):
    return idx[np.isin(trader[idx], keep)]


def main(c, smoke):
    rows, F, cols, st = load(c, smoke)
    y = rows[c['target']].to_numpy(float)
    ft = Fitter(st, F, cols, y, c['model'], 150 if smoke else 600)
    trader = st.trader
    fit_traders = np.unique(trader[st.a_idx])
    n = len(fit_traders)
    recs, arrays = [], {}

    def add(curve, x, repeat, pred, hyper, fit_ix, splits):
        r = dict(curve=curve, x=x, repeat=repeat, fit_rows=int(len(fit_ix)), fit_traders=int(len(np.unique(trader[fit_ix]))), hyper=float(hyper))
        st.split_idx['train'] = fit_ix
        r['train_auroc'] = float(st.score(pred(fit_ix), y[fit_ix], 'train', 'all', boot=False)[0, 0])
        for split, sub in splits:
            ix = st.split_idx[split]
            a = st.score(pred(ix), y[ix], split, sub, boot=split != 'validation')
            r[f'{split}_{sub}_auroc'] = float(a[0, 0])
            r[f'{split}_{sub}_accuracy'] = float(a[0, 3])
            if split != 'validation':
                arrays[f'{curve}|{x}|{repeat}|{split}|{sub}'] = a[:, 0].astype('float64')
        recs.append(r)
        print(c['tag'], curve, x, repeat, r['fit_rows'], hyper, {k: round(v, 4) for k, v in r.items() if k.endswith('all_auroc')}, flush=True)

    TEST = [('validation', 'all'), ('test_fit80', 'all'), ('test_fit80', 'in_band')]
    SEPT = [('ts_september', 'all'), ('ts_september', 'in_band')]
    for split, sub in TEST[1:] + SEPT:
        ix = st.split_idx[split]
        arrays[f'barrier|{split}|{sub}'] = st.score(st.barrier[ix], y[ix], split, sub)[:, 0].astype('float64')
    ix = st.split_idx['validation']
    bar_val = float(st.score(st.barrier[ix], y[ix], 'validation', 'all', boot=False)[0, 0])

    def point(curve, share, repeat, keep):
        fit_q = subset(st.a_idx, trader, keep)
        hy = ft.choose(fit_q, st.b_idx)
        add(curve, share, repeat, ft.fit(fit_q, hy), hy, fit_q, TEST)
        fit_e = subset(st.ea_idx, trader, keep)
        hy2 = ft.choose(fit_e, st.eb_idx)
        add(f'{curve}_sept', share, repeat, ft.fit(fit_e, hy2), hy2, fit_e, SEPT)
        return hy, hy2

    for r in range(REPEATS):
        perm = np.random.default_rng(1000 + r).permutation(fit_traders)
        for s in SHARES:
            point('traders', s, r, perm[:int(np.ceil(s * n))])
    hy, hy2 = point('traders', 1.0, 0, fit_traders)
    # all training traders at the chosen iterations or C: the paper's model and the core table's ts_september model
    add('traders', 1.25, 0, ft.fit(st.tr_idx, hy), hy, st.tr_idx, TEST)
    both = np.r_[st.ea_idx, st.eb_idx]
    add('traders_sept', 1.25, 0, ft.fit(both, hy2), hy2, both, SEPT)

    if c['windows']:
        st_day = st.start // DAY
        q_end_day, q_start_day = Q_END // DAY, st_day[st.tr_idx].min()
        for side, days in WINDOWS:
            lo, hi = (q_end_day - days, q_end_day) if side == 'last' else (q_start_day, q_start_day + days)
            inw = (st_day >= lo) & (st_day < hi)
            fit_w, val_w = st.a_idx[inw[st.a_idx]], st.b_idx[inw[st.b_idx]]
            hy_w = ft.choose(fit_w, val_w)
            add('days', f'{side}{days}', 0, ft.fit(fit_w, hy_w), hy_w, fit_w, TEST)

    os.makedirs(OUT, exist_ok=True)
    tag = c['tag'] + ('__smoke' if smoke else '')
    json.dump(dict(config=c, n_fit_traders=int(n), barrier_validation=bar_val, records=recs), open(f'{OUT}/{tag}.json', 'w'))
    np.savez_compressed(f'{OUT}/{tag}.npz', **arrays)


if __name__ == '__main__':
    if sys.argv[1] == 'list':
        for i, c in enumerate(configs()):
            print(i, c['tag'])
    else:
        t0 = time.time()
        c = configs()[int(sys.argv[1])]
        main(c, 'smoke' in sys.argv[2:])
        print(f"{c['tag']} done in {time.time() - t0:.0f}s", flush=True)
