"""Why do logistic fits with market columns move between runs? Refits one configuration under the thread settings of the
environment and prints, for each C: L-BFGS iterations, status, the penalised objective, the largest gradient entry, validation
log loss and AUROC, and the same with a tight tolerance. The full refit at the C chosen is scored on the test quarter only with the
default tolerance, which is the configuration the experiment published. Tight fits are compared with the default on test rows by their
predictions alone, with no label, so no new configuration meets the test labels.
Usage: python -B tools/diag_lbfgs.py <market128|liq_market|hazard> <target> <features>"""
import json
import os
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_info

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import core  # noqa: E402

TIGHT = dict(tol=1e-9, max_iter=200000)
DO_TIGHT = os.environ.get('OPENBLAS_NUM_THREADS') == '1'  # the optimum does not depend on threads, so one setting is enough


def objective(m, X, y, w, C):
    b = np.r_[m.coef_[0], m.intercept_[0]]
    Xb = np.c_[X, np.ones(len(X))]
    z = Xb @ b
    p = 1 / (1 + np.exp(-z))
    sw = w.sum()
    pen = 0.5 * (m.coef_[0] ** 2).sum() / (C * sw)
    loss = (w * (np.logaddexp(0, z) - y * z)).sum() / sw
    g = Xb.T @ (w * (p - y)) / sw
    g[:-1] += m.coef_[0] / (C * sw)
    return float(loss + pen), float(np.abs(g).max())


def auc(p, y, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    u, inv = np.unique(p, return_inverse=True)
    pos, neg = np.bincount(inv, w * y, len(u)), np.bincount(inv, w * (1 - y), len(u))
    return float((pos * (np.cumsum(neg) - neg + 0.5 * neg)).sum() / (pos.sum() * neg.sum()))


study, target, name = sys.argv[1:4]
if study == 'market128':
    from adapters import market128 as ad
    c = [x for x in ad.configs() if x['meta']['target'] == target and x['meta']['features'] == name and x['meta']['model'] == 'logistic'][0]
    env = ad.load(False, c)
    d, st = env['d'], env['st']
    cols, fr = ad.sets(d)[name]
    F = {'F': d['F'], 'F_pl': d['F_pl'], 'F_pa': d['F_pa']}[fr]
    y = d['rows'][target].to_numpy(float)
    fit_prep, lr_design = ad.fit_prep, ad.lr_design
elif study == 'hazard':
    from adapters import hazard as ad
    c = [x for x in ad.configs() if x['meta']['target'] == target and x['meta']['features'] == name and x['meta']['model'] == 'logistic'][0]
    env = ad.load(False, c)
    st, F, cols = env['st'], env['F'], c['cols']
    y = env['rows'][target].to_numpy(float)
    fit_prep, lr_design = ad.fit_prep, ad.lr_design
else:
    from adapters import liq_market as ad
    c = [x for x in ad.configs() if x['meta']['target'] == target and x['meta']['features'] == name and x['meta']['model'] == 'logistic'][0]
    env = ad.load(False, c)
    st, F, cols = env['st'], env['F'], c['cols']
    y = env['rows'][target].to_numpy(float)
    fit_prep, lr_design = ad.fit_prep, ad.lr_design

a, b, tr, te = st.a_idx, st.b_idx, st.tr_idx, st.te_idx
w = st.w
prep = fit_prep(F.iloc[a], cols)
Xa, Xb = lr_design(F.iloc[a], cols, prep), lr_design(F.iloc[b], cols, prep)
out = dict(study=study, target=target, features=name, design_columns=Xa.shape[1],
           threads={k: os.environ.get(k) for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS')},
           blas=[{k: i.get(k) for k in ('internal_api', 'num_threads', 'architecture')} for i in threadpool_info()], fit80=[])
s = np.linalg.svd((Xa - np.average(Xa, axis=0, weights=w[a])) * np.sqrt(w[a] / w[a].sum())[:, None], compute_uv=False)
out['design_condition_number'] = float(s[0] / s[-1])
best = None
for C in core.CGRID:
    m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[a], sample_weight=w[a])
    pb = m.predict_proba(Xb)[:, 1]
    ll = core.wlogloss(y[b], pb, w[b])
    oa, ga = objective(m, Xa, y[a], w[a], C)
    out['fit80'].append(dict(C=C, n_iter=int(m.n_iter_[0]), objective=oa, grad_max=ga, val_logloss=ll, val_auroc=auc(pb, y[b], w[b])))
    if DO_TIGHT:
        mt = LogisticRegression(C=C, **TIGHT).fit(Xa, y[a], sample_weight=w[a])
        pt = mt.predict_proba(Xb)[:, 1]
        ot, gt = objective(mt, Xa, y[a], w[a], C)
        out['fit80'][-1].update(tight_n_iter=int(mt.n_iter_[0]), tight_objective=ot, tight_grad_max=gt, tight_val_logloss=core.wlogloss(y[b], pt, w[b]),
                                tight_val_auroc=auc(pt, y[b], w[b]), coef_diff_max=float(np.abs(m.coef_ - mt.coef_).max()))
    if best is None or ll < best[0]:
        best = (ll, C)
    print(out['fit80'][-1], flush=True)
ll, C = best
prep = fit_prep(F.iloc[tr], cols)
X, Xt = lr_design(F.iloc[tr], cols, prep), lr_design(F.iloc[te], cols, prep)
m = LogisticRegression(C=C, max_iter=3000).fit(X, y[tr], sample_weight=w[tr])
pt = m.predict_proba(Xt)[:, 1]
out['full'] = dict(C=C, val_logloss=ll, n_iter=int(m.n_iter_[0]), test_auroc=auc(pt, y[te], w[te]), test_logloss=core.wlogloss(y[te], pt, w[te]))
ot, gt = objective(m, X, y[tr], w[tr], C)
out['full'].update(objective=ot, grad_max=gt)
out['full'].update(test_design_abs_z_max=float(np.abs(Xt).max()), train_design_abs_z_max=float(np.abs(X).max()),
                   test_share_rows_outside_train_range=float(np.mean((Xt > X.max(axis=0)) | (Xt < X.min(axis=0)))))
if DO_TIGHT:
    mt = LogisticRegression(C=C, **TIGHT).fit(X, y[tr], sample_weight=w[tr])
    oT, gT = objective(mt, X, y[tr], w[tr], C)
    zt, zT = m.decision_function(Xt), mt.decision_function(Xt)
    out['full'].update(tight_n_iter=int(mt.n_iter_[0]), tight_objective=oT, tight_grad_max=gT, test_logit_diff_max=float(np.abs(zt - zT).max()),
                       test_logit_diff_p99=float(np.percentile(np.abs(zt - zT), 99)),
                       test_logit_rank_corr=float(np.corrcoef(np.argsort(np.argsort(zt)), np.argsort(np.argsort(zT)))[0, 1]))
print(json.dumps(out), flush=True)
