"""Verifier: independent re-fit of GC (w x coll) and of the plain-w control, compared with the builder's work/gc_model.pkl
and the stored models.pkl ('y24','A+S+T','hgb'). Also recomputes the GH / GE / GC thresholds from rows_train.parquet with
hazard_model.transform (not policy_lib.fast_transform). Writes verify/v_refit_gc.json."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json, os, pickle, sys, time
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
HAZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HAZ)
from hazard_model import transform, SETS, CATEGORICAL
HERE = os.path.dirname(os.path.abspath(__file__))
CG = os.path.dirname(HERE)
t0 = time.time()
rows = pd.read_parquet(f'{HAZ}/work/rows.parquet')
F = transform(rows)
cols = SETS['A+S+T']
X = F[cols].to_numpy(float)
cat = np.array([c in CATEGORICAL for c in cols])
tr = np.flatnonzero((rows.period == 'train').to_numpy()); te = np.flatnonzero((rows.period == 'test').to_numpy())
y = rows.y24.to_numpy(float); w = rows.w.to_numpy(float); coll = rows.coll.to_numpy(float); trader = rows.trader.to_numpy()
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
out = dict(train_rows=int(len(tr)), train_rows_tsrc_in_q4=int((rows.t_src.to_numpy()[tr] >= SPLIT).sum()),
           train_start_max=str(pd.to_datetime(rows.start_ms.to_numpy()[tr].max(), unit='ms')))
# held-out traders: same rule as fit_models.py (rng 5, 20% of unique training traders)
utr = np.unique(trader[tr])
val = set(np.random.default_rng(5).choice(utr, int(0.2 * len(utr)), replace=False))
isv = np.isin(trader[tr], list(val))
def ll(yy, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6); return float(-(ww * (yy * np.log(p) + (1 - yy) * np.log(1 - p))).sum() / ww.sum())
P = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, categorical_features=cat,
         early_stopping=False, random_state=0)
def fit(wt):
    a, b = tr[~isv], tr[isv]
    m = HistGradientBoostingClassifier(max_iter=600, **P).fit(X[a], y[a], sample_weight=wt[~isv])
    L = [ll(y[b], p[:, 1], wt[isv]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(L)) + 1, 10)
    m2 = HistGradientBoostingClassifier(max_iter=it, **P).fit(X[tr], y[tr], sample_weight=wt)
    return m2, it, float(min(L))
wtr = w[tr]; wc = wtr * coll[tr]; wc = wc * wtr.sum() / wc.sum()
kish = lambda v: float(v.sum() ** 2 / (v ** 2).sum())
out['kish_w'] = kish(wtr); out['kish_wc'] = kish(wc); out['kish_wc_val'] = kish(wc[isv]); out['val_rows'] = int(isv.sum())
out['top1pct_share_wc'] = float(np.sort(wc)[::-1][:len(wc) // 100].sum() / wc.sum())
out['n_val_traders'] = len(val)
mgc, itgc, llgc = fit(wc)
out['gc_iterations'] = itgc; out['gc_val_logloss'] = llgc
gb = pickle.load(open(f'{CG}/work/gc_model.pkl', 'rb'))['model']
out['builder_gc_n_iter'] = int(gb.n_iter_)
pv = mgc.predict_proba(X[te])[:, 1]; pb = gb.predict_proba(X[te])[:, 1]
out['gc_test_pred_maxabs_vs_builder'] = float(np.abs(pv - pb).max())
print('gc', itgc, llgc, out['gc_test_pred_maxabs_vs_builder'], f'{time.time()-t0:.0f}s', flush=True)
mw, itw, llw = fit(wtr)
st = pickle.load(open(f'{HAZ}/work/models.pkl', 'rb'))['models'][('y24', 'A+S+T', 'hgb')]
out['plainw_iterations'] = itw; out['plainw_val_logloss'] = llw; out['stored_g1_n_iter'] = int(st.n_iter_)
out['plainw_test_pred_maxabs_vs_stored'] = float(np.abs(mw.predict_proba(X[te])[:, 1] - st.predict_proba(X[te])[:, 1]).max())
print('plain w', itw, llw, out['plainw_test_pred_maxabs_vs_stored'], f'{time.time()-t0:.0f}s', flush=True)
# thresholds from rows_train.parquet (training rows only), weighted quantile at 1 - q, weights w
rt = pd.read_parquet(f'{HAZ}/work/rows_train.parquet')
Xt = transform(rt)[cols].to_numpy(float); wt = rt.w.to_numpy(float)
half = pickle.load(open(f'{HAZ}/work/models.pkl', 'rb'))['models'][('y_half', 'A+S+T', 'hgb')]
sc = {'gh': half.predict_proba(Xt)[:, 1], 'ge': st.predict_proba(Xt)[:, 1] * np.maximum(rt.coll.to_numpy(float), 0),
      'gc': gb.predict_proba(Xt)[:, 1], 'gc_mine': mgc.predict_proba(Xt)[:, 1]}
def wq(x, ww, q):
    o = np.argsort(x, kind='stable'); c = np.cumsum(ww[o]) / ww.sum(); return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])
Q = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
th = {k: {q: wq(v, wt, 1 - float(q)) for q in Q} for k, v in sc.items()}
B = {}
for f in ('thresholds_he.json', 'thresholds_gc.json'):
    B.update(json.load(open(f'{CG}/work/{f}'))['thresholds'])
out['thresholds_mine'] = th
out['thresholds_rel_diff_vs_builder'] = {k: max(abs(th[k][q] / B[k][q] - 1) for q in Q) for k in ('gh', 'ge', 'gc')}
out['gc_mine_thresholds_rel_diff_vs_builder'] = max(abs(th['gc_mine'][q] / B['gc'][q] - 1) for q in Q)
out['rows_train_start_max'] = str(pd.to_datetime(rt.start_ms.max(), unit='ms'))
json.dump(out, open(f'{HERE}/v_refit_gc.json', 'w'), indent=1)
print(json.dumps(out, indent=1)); print('done', f'{time.time()-t0:.0f}s')
