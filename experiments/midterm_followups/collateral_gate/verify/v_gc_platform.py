"""Verifier: where does the locally refitted GC (macOS) differ from the cluster's work/gc_model.pkl (Linux)?"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json, os, pickle, sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
HAZ = REPO_ROOT + '/experiments/liquidation_hazard'
sys.path.insert(0, HAZ)
from hazard_model import transform, SETS, CATEGORICAL
HERE = os.path.dirname(os.path.abspath(__file__)); CG = os.path.dirname(HERE)
rows = pd.read_parquet(f'{HAZ}/work/rows.parquet'); F = transform(rows); cols = SETS['A+S+T']
X = F[cols].to_numpy(float); cat = np.array([c in CATEGORICAL for c in cols])
tr = np.flatnonzero((rows.period == 'train').to_numpy()); te = np.flatnonzero((rows.period == 'test').to_numpy())
y = rows.y24.to_numpy(float); w = rows.w.to_numpy(float)[tr]; coll = rows.coll.to_numpy(float)[tr]
wc = w * coll; wc = wc * w.sum() / wc.sum()
P = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0, categorical_features=cat, early_stopping=False, random_state=0)
m = HistGradientBoostingClassifier(max_iter=432, **P).fit(X[tr], y[tr], sample_weight=wc)
gb = pickle.load(open(f'{CG}/work/gc_model.pkl', 'rb'))['model']
out = {}
for nm, idx in (('train', tr), ('test', te)):
    a, b = m.predict_proba(X[idx])[:, 1], gb.predict_proba(X[idx])[:, 1]
    d = np.abs(a - b)
    out[nm] = dict(n=len(idx), maxabs=float(d.max()), n_gt_1e9=int((d > 1e-9).sum()), n_gt_1e4=int((d > 1e-4).sum()), n_gt_1e3=int((d > 1e-3).sum()),
                   p99=float(np.percentile(d, 99)), corr=float(np.corrcoef(a, b)[0, 1]))
# bin edges and first tree differences
bm_a, bm_b = m._bin_mapper.bin_thresholds_, gb._bin_mapper.bin_thresholds_
out['bin_threshold_features_differing'] = [cols[j] for j in range(len(cols)) if (len(bm_a[j]) != len(bm_b[j])) or not np.array_equal(bm_a[j], bm_b[j])]
first = None
for i, (ta, tb) in enumerate(zip(m._predictors, gb._predictors)):
    na, nb = ta[0].nodes, tb[0].nodes
    if len(na) != len(nb) or not (np.array_equal(na['feature_idx'], nb['feature_idx']) and np.allclose(na['value'], nb['value'], atol=1e-12, rtol=0)):
        first = i; break
out['first_differing_tree'] = first
# the cut each model makes on the test rows at the GC thresholds (share of test rows above threshold, weighted)
th = json.load(open(f'{CG}/work/thresholds_gc.json'))['thresholds']['gc']
wt = rows.w.to_numpy(float)[te]
a, b = m.predict_proba(X[te])[:, 1], gb.predict_proba(X[te])[:, 1]
out['test_share_above_thr'] = {q: [round(float(wt[a > t].sum() / wt.sum()), 5), round(float(wt[b > t].sum() / wt.sum()), 5)] for q, t in th.items()}
out['test_rows_flip_at_any_thr'] = int(sum(((a > t) != (b > t)).sum() for t in th.values()))
json.dump(out, open(f'{HERE}/v_gc_platform.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
