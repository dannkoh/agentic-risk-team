"""Does the decision-time overlap matter? The lc.py split is by episode start, so fits hold decisions dated after the fit
window. Refits the two checked points and x=1.0 with those rows dropped from fit and validation (every row whose 24 h label
window reaches the boundary), and with weights recomputed on the July-August fit's own period, everything else as in
verify_lc.py. Also reads the stored cap hits and whether the barrier draws agree across configs. Writes sensitivity.json."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob, json, os, sys
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
E = REPO_ROOT + '/experiments'
HZ, LC = f'{E}/liquidation_hazard', f'{E}/midterm_followups/learning_curve'
sys.path.insert(0, HZ)
from hazard_model import ARITH_RAW, CATEGORICAL, SETS, STATE_RAW, TRAIT_RAW, fit_prep, lr_design, transform
DAY = 86_400_000
ms = lambda s: int(pd.Timestamp(s, tz='UTC').timestamp() * 1000)
SEP, OCT = ms('2024-09-01'), ms('2024-10-01')
rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=sorted(set(ARITH_RAW + STATE_RAW + TRAIT_RAW + ['period', 'trader', 'w', 'start_ms', 't_src', 'y24', 'decision_id', 'account', 'legs_in_decision'])))
assert rows.t_src.max() < ms('2025-01-01')
trader, w, start, t_src = (rows[c].to_numpy() for c in ('trader', 'w', 'start_ms', 't_src'))
y, pb = rows.y24.to_numpy(float), rows.p_arith.to_numpy(float)
train, test = (rows.period == 'train').to_numpy(), (rows.period == 'test').to_numpy()
band = (pb >= 0.01) & (pb <= 0.30)
trs = np.unique(trader[train])
val = np.random.default_rng(5).choice(trs, int(0.2 * len(trs)), replace=False)
fit_t = np.setdiff1d(trs, val)
is_v = np.isin(trader, val)
a, b = train & ~is_v, train & is_v
ea, eb, sept = a & (start < SEP), b & (start < SEP), train & (start >= SEP)
n = len(fit_t)
keep = lambda r, s: np.random.default_rng(1000 + r).permutation(fit_t)[:int(np.ceil(s * n))]
F = transform(rows)
cols = SETS['A+S+T']
X = F[cols].to_numpy(float)
HGB = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, early_stopping=False, random_state=0,
           categorical_features=np.array([c in CATEGORICAL for c in cols]))

def wll(yy, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(ww * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / ww.sum())

def run(model, fit, vl, W):
    fit, vl = np.flatnonzero(fit), np.flatnonzero(vl)
    if model == 'hgb':
        m = HistGradientBoostingClassifier(max_iter=600, **HGB).fit(X[fit], y[fit], sample_weight=W[fit])
        ls = [wll(y[vl], p[:, 1], W[vl]) for p in m.staged_predict_proba(X[vl])]
        hy = max(int(np.argmin(ls)) + 1, 10)
        m = HistGradientBoostingClassifier(max_iter=hy, **HGB).fit(X[fit], y[fit], sample_weight=W[fit])
        return hy, lambda ix: m.predict_proba(X[ix])[:, 1]
    prep = fit_prep(F.iloc[fit], cols)
    Xf, Xv = lr_design(F.iloc[fit], cols, prep), lr_design(F.iloc[vl], cols, prep)
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(Xf, y[fit], sample_weight=W[fit])
        ll = wll(y[vl], m.predict_proba(Xv)[:, 1], W[vl])
        if best is None or ll < best[0]:
            best = (ll, C, m)
    m = best[2]
    return best[1], lambda ix: m.predict_proba(lr_design(F.iloc[ix], cols, prep))[:, 1]

def score(pred, mask):
    ix = np.flatnonzero(mask)
    p = pred(ix)
    ib = band[ix]
    return dict(all=float(roc_auc_score(y[ix], p, sample_weight=w[ix])), in_band=float(roc_auc_score(y[ix][ib], p[ib], sample_weight=w[ix][ib])))

# weights recomputed from July-August decisions only: the same formula as build_rows, min(1, 10 / n decisions) / legs in decision
early = train & (start < SEP)
d = rows.loc[early, ['trader', 'decision_id']]
n_dec = d.groupby('trader').decision_id.nunique()
w_early = w.copy()
ndv = rows.trader.map(n_dec).to_numpy(float)
w_early[early] = np.minimum(1.0, 10.0 / ndv[early]) / rows.legs_in_decision.to_numpy(float)[early]
all_dec = rows.loc[train].groupby('trader').decision_id.nunique()
ndall = rows.trader.map(all_dec).to_numpy(float)
res = dict(weight_formula_reproduces_train=float(np.abs(np.minimum(1.0, 10.0 / ndall[train]) / rows.legs_in_decision.to_numpy(float)[train] - w[train]).max()),
           early_rows_weight_changed=float((np.abs(w_early[early] - w[early]) > 1e-12).mean()),
           early_weight_share_changed=float(w[early][np.abs(w_early[early] - w[early]) > 1e-12].sum() / w[early].sum()))
print(res, flush=True)

points = [('logistic', 0, 0.25), ('hgb', 2, 0.5), ('logistic', 0, 1.0), ('hgb', 0, 1.0)]
res['points'] = {}
for model, r, s in points:
    m = np.isin(trader, keep(r, s)) if s < 1 else np.ones(len(y), bool)
    out = {}
    hy, pr = run(model, a & m, b, w)
    out['q_base'] = dict(hyper=hy, rows=int((a & m).sum()), **score(pr, test))
    okq = t_src + DAY <= OCT
    hy, pr = run(model, a & m & okq, b & okq, w)
    out['q_drop_decisions_reaching_q4'] = dict(hyper=hy, rows=int((a & m & okq).sum()), **score(pr, test))
    hy, pr = run(model, ea & m, eb, w)
    out['s_base'] = dict(hyper=hy, rows=int((ea & m).sum()), **score(pr, sept))
    oks = t_src + DAY <= SEP
    hy, pr = run(model, ea & m & oks, eb & oks, w)
    out['s_drop_decisions_reaching_sept'] = dict(hyper=hy, rows=int((ea & m & oks).sum()), **score(pr, sept))
    hy, pr = run(model, ea & m & oks, eb & oks, w_early)
    out['s_drop_and_weights_from_july_august'] = dict(hyper=hy, rows=int((ea & m & oks).sum()), **score(pr, sept))
    res['points'][f'{model}|perm{r}|{s}'] = out
    print(model, r, s, json.dumps(out), flush=True)

# barrier AUROC under the same drops: the scored rows do not change, so it must not move
res['barrier'] = dict(q=float(roc_auc_score(y[test], pb[test], sample_weight=w[test])), s=float(roc_auc_score(y[sept], pb[sept], sample_weight=w[sept])))

# stored cap hits, and the barrier draws across configs
cap = {}
Zs = {}
for f in sorted(glob.glob(f'{LC}/out/*.json')):
    if 'smoke' in f:
        continue
    d = json.load(open(f))
    t = os.path.basename(f)[:-5]
    Zs[t] = (d['config']['target'], np.load(f.replace('.json', '.npz')))
    if d['config']['model'] == 'hgb':
        cap[t] = [[r['curve'], r['x'], r['repeat']] for r in d['records'] if r['hyper'] == 600]
res['at_iteration_cap'] = cap
print('cap', cap, flush=True)
dr = {}
for t, (tg, z) in Zs.items():
    for k in z.files:
        if k.startswith('barrier|'):
            dr.setdefault((tg, k), []).append(z[k])
res['barrier_draws_equal_across_configs'] = all(all(np.array_equal(v[0], x) for x in v) for v in dr.values())
res['barrier_draws_shape'] = list(next(iter(dr.values()))[0].shape)
print('draws equal', res['barrier_draws_equal_across_configs'], res['barrier_draws_shape'], flush=True)
json.dump(res, open(f'{LC}/verify/sensitivity.json', 'w'), indent=1)
print('ALL_DONE', flush=True)
