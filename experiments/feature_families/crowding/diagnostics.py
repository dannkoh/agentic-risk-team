"""Diagnostics behind the honest reading of the crowding evaluation (y24).

1. Paired test comparison of A+crowding against the noise control (crowding columns shuffled within period x asset x
   side), from work/preds_test.parquet.
2. Venue-only subset: the crowding columns that do not use the decision's own liquidation price or size (pure state of
   the book as seen from the decision's asset and side), fitted with the standard protocol.
3. Time-blocked selection: iterations chosen on episodes starting in September (all traders) after fitting on July-August,
   then refit on all training rows. Same HGB settings. For A, A+crowding, A+venue-only.
4. Iteration curves (DIAGNOSTIC ONLY, test labels used to trace, never to select): HGB fitted on all training rows with
   600 iterations; test AUROC / log loss at fixed iteration counts, for A, A+crowding, A+crowding shuffled, A+venue-only.
Writes results/diagnostics.json, results/iteration_curves.csv.
"""
import json
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = os.path.dirname(os.path.abspath(__file__))
sys.argv = [sys.argv[0]]
# reuse the evaluation's data, split, scorer and fitter without re-running it
src = open(f'{HERE}/evaluate.py').read().split("SETS = {'A'")[0]
exec(compile(src, 'evaluate_head', 'exec'))

OWN = ['same_near_0.5pct', 'opp_near_0.5pct', 'same_near_1pct', 'opp_near_1pct', 'same_near_2pct', 'opp_near_2pct',
       'same_near_5pct', 'opp_near_5pct', 'same_between', 'opp_within_own_dist', 'cluster_dist_pct', 'cluster_dist_sigma',
       'adv_cluster_ratio', 'own_share']
VENUE = [c for c in FAM if c.removeprefix('crowding_') not in OWN]
out = dict(venue_only_features=VENUE)
y = Y['y24']
sc = {s: Scorer(y[te_idx], m) for s, m in subsets.items()}
pt = pd.read_parquet(f'{HERE}/work/preds_test.parquet')


def paired(p_new, p_ref):
    res = {}
    for sub, s in sc.items():
        A_, B_ = s(p_new), s(p_ref)
        d = A_ - B_
        res[sub] = dict(d_auroc=float(d[0, 0]), d_auroc_ci=ci(d[1:, 0]), d_logloss=float(d[0, 1]), d_logloss_ci=ci(d[1:, 1]),
                        brier_skill=float(1 - A_[0, 2] / B_[0, 2]), brier_skill_ci=ci(1 - A_[1:, 2] / B_[1:, 2]),
                        auroc_new=float(A_[0, 0]), auroc_ref=float(B_[0, 0]))
    return res


out['A+crowding_vs_noise_control'] = paired(pt['p_y24_A+crowding'].to_numpy(),
                                            pt['p_y24_A+crowding shuffled (period x asset x side)'].to_numpy())
out['noise_control_vs_A'] = paired(pt['p_y24_A+crowding shuffled (period x asset x side)'].to_numpy(), pt['p_y24_A'].to_numpy())

# 2. venue-only with the standard protocol
p_v, m_v, info_v = fit_hgb(A_COLS + VENUE, y)
out['venue_only_fit'] = info_v
out['A+venue_vs_A'] = paired(p_v, pt['p_y24_A'].to_numpy())
log(f'venue-only {info_v}')

# 3. time-blocked selection
ep_start = rows.start_ms.to_numpy()
sep = int(pd.Timestamp('2024-09-01', tz='UTC').timestamp() * 1000)
blk_val = ep_start[tr_idx] >= sep


def fit_blocked(cols, Fx=None):
    Fx = F if Fx is None else Fx
    X = Fx[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    params = dict(learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, l2_regularization=1.0,
                  categorical_features=cat if cat.any() else None, early_stopping=False, random_state=0)
    a, b = tr_idx[~blk_val], tr_idx[blk_val]
    m = HistGradientBoostingClassifier(max_iter=600, **params).fit(X[a], y[a], sample_weight=w_tr[~blk_val])
    losses = [wlogloss(y[b], p[:, 1], w_tr[blk_val]) for p in m.staged_predict_proba(X[b])]
    it = max(int(np.argmin(losses)) + 1, 10)
    m = HistGradientBoostingClassifier(max_iter=it, **params).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(X[te_idx])[:, 1], dict(iterations=it, val_logloss=float(min(losses)), val_logloss_at_600=float(losses[-1]))


blk = {}
for name, cols in (('A', A_COLS), ('A+crowding', A_COLS + FAM), ('A+venue', A_COLS + VENUE)):
    p, info = fit_blocked(cols)
    blk[name] = p
    out[f'blocked_fit_{name}'] = info
    log(f'blocked {name} {info}')
out['blocked_A+crowding_vs_A'] = paired(blk['A+crowding'], blk['A'])
out['blocked_A+venue_vs_A'] = paired(blk['A+venue'], blk['A'])

# 4. iteration curves (diagnostic)
prng = np.random.default_rng(11)
g = pd.Series(np.arange(len(rows))).groupby([rows.period.to_numpy(), rows.asset.to_numpy(), rows.side.to_numpy()]).indices
srcix = np.arange(len(rows))
for idx in g.values():
    srcix[idx] = idx[prng.permutation(len(idx))]
Fp = F.copy()
Fp[FAM] = F[FAM].to_numpy()[srcix]
curves = []
CHECK = (25, 50, 100, 130, 200, 300, 400, 500, 600)
for name, cols, Fx in (('A', A_COLS, F), ('A+crowding', A_COLS + FAM, F), ('A+crowding shuffled', A_COLS + FAM, Fp),
                       ('A+venue', A_COLS + VENUE, F)):
    X = Fx[cols].to_numpy(float)
    cat = np.array([c in CATEGORICAL for c in cols])
    m = HistGradientBoostingClassifier(max_iter=600, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100,
                                       l2_regularization=1.0, categorical_features=cat if cat.any() else None,
                                       early_stopping=False, random_state=0).fit(X[tr_idx], y[tr_idx], sample_weight=w_tr)
    for it, p in enumerate(m.staged_predict_proba(X[te_idx]), start=1):
        if it in CHECK:
            a_ = sc['all'](p[:, 1])[0]
            b_ = sc['in_band'](p[:, 1])[0]
            curves.append(dict(model=name, iterations=it, auroc=a_[0], logloss=a_[1], brier=a_[2], in_band_auroc=b_[0],
                               mean_pred=float(np.average(p[:, 1], weights=w_te))))
    log(f'curve {name}')
pd.DataFrame(curves).to_csv(f'{R}/iteration_curves.csv', index=False)
json.dump(out, open(f'{R}/diagnostics.json', 'w'), indent=1, default=float)
print(json.dumps({k: v for k, v in out.items() if k != 'venue_only_features'}, indent=1, default=float))
print(pd.DataFrame(curves).round(4).to_string())
