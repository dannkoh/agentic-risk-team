"""Fix G4's eight thresholds BEFORE any replay, from the training quarter only, and check the G4 scorer.

Thresholds: weighted quantile (liquidation_policy/thresholds.wquantile rule, weights w) of the G4 score on
liquidation_hazard/work/rows_train.parquet (decisions of episodes starting 2024-07-01 .. 2024-09-30) at 1 - q, for
q in liquidation_policy CUT_LEVELS [0.03, 0.06, 0.10, 0.15, 0.22, 0.30, 0.45, 0.60]. No test-quarter number is used.

Checks (as liquidation_policy/thresholds.py does for G1 / G2): on every test-quarter decision row (rows_test.parquet)
fast_transform + G4Scorer against HazardModel.predict(features='A+S+T', model='logistic') and against the stored
preds_test.parquet column p_y24_A+S+T_logistic (aligned on decision_id, and sorted); and the same recomputation for
G1 / G2 / G3 thresholds against liquidation_policy/work/thresholds.json (the shared rule reproduces the stored values).

python -B thresholds_g4.py -> work/thresholds_g4.json
"""
import json
import sys

import numpy as np
import pandas as pd

from g4lib import LP, WORK, G4Scorer, pl
sys.path.insert(0, LP)
from thresholds import wquantile, CUT_LEVELS                             # noqa: E402  (read-only)
from hazard_model import HazardModel, ARITH_RAW, STATE_RAW, TRAIT_RAW    # noqa: E402

RAW = ARITH_RAW + STATE_RAW + TRAIT_RAW


def main():
    hm = HazardModel()
    g4 = G4Scorer(hm)
    sc = pl.Scorers(hm)
    out = dict(cut_levels=CUT_LEVELS, model="liquidation_hazard/work/models.pkl ('y24', 'A+S+T', 'logistic')",
               model_repr=repr(hm.bundle['models'][('y24', 'A+S+T', 'logistic')]['model']),
               n_design_columns=int(hm.bundle['models'][('y24', 'A+S+T', 'logistic')]['model'].coef_.shape[1]),
               source='liquidation_hazard/work/rows_train.parquet (episodes starting 2024-07-01..2024-09-30), weighted by w')
    # ---- training rows: thresholds ----
    tr = pd.read_parquet(f'{pl.HAZ_DIR}/work/rows_train.parquet')
    assert (tr.start_ms < pl.SPLIT).all()
    d = {c: tr[c].to_numpy(float) for c in RAW}
    X = pl.fast_transform(d)
    s4 = g4(X, d)
    p4 = hm.predict(tr[RAW], features='A+S+T', model='logistic')
    w = tr.w.to_numpy()
    out['train_rows'] = int(len(tr))
    out['train_weight'] = float(w.sum())
    out['train_start_max'] = str(pd.Timestamp(tr.start_ms.max(), unit='ms', tz='UTC'))
    out['train_check_g4_vs_predict_maxabs'] = float(np.abs(s4 - p4).max())
    out['thresholds'] = {'g4': {str(q): wquantile(s4, w, 1 - q) for q in CUT_LEVELS}}
    # the shared rule reproduces the builder's G1 / G2 / G3 thresholds
    b = json.load(open(f'{pl.WORK}/thresholds.json'))['thresholds']
    rec = {n: {str(q): wquantile(s, w, 1 - q) for q in CUT_LEVELS} for n, s in (('g1', sc.g1(X, d)), ('g2', sc.g2(X, d)), ('g3', sc.g3(X, d)))}
    out['builder_thresholds_recomputed_maxabs'] = float(max(abs(b[g][q] - rec[g][q]) for g in b for q in rec[g]))
    out['train_weighted_share_cut_at_threshold'] = {q: float(w[s4 > t].sum() / w.sum()) for q, t in out['thresholds']['g4'].items()}
    out['train_score_quantiles'] = {str(p): float(np.quantile(s4, p)) for p in (0.01, 0.1, 0.5, 0.9, 0.99)}
    # ---- test rows: scorer checks only (no number from here enters a threshold) ----
    te = pd.read_parquet(f'{pl.HAZ_DIR}/work/rows_test.parquet')
    d = {c: te[c].to_numpy(float) for c in RAW}
    X = pl.fast_transform(d)
    s4 = g4(X, d)
    p4 = hm.predict(te[RAW], features='A+S+T', model='logistic')
    pt = pd.read_parquet(f'{pl.HAZ_DIR}/work/preds_test.parquet')
    al = pt.set_index('decision_id')['p_y24_A+S+T_logistic'].reindex(te.decision_id).to_numpy()
    s1 = sc.g1(X, d)
    out['checks'] = dict(
        test_rows=int(len(te)), preds_test_rows=int(len(pt)), preds_test_aligned_found=int(np.isfinite(al).sum()),
        g4_vs_predict_maxabs=float(np.abs(s4 - p4).max()),
        g4_vs_preds_test_maxabs_aligned_on_decision_id=float(np.abs(s4 - al).max()),
        g4_vs_preds_test_maxabs_sorted=float(np.abs(np.sort(s4) - np.sort(pt['p_y24_A+S+T_logistic'].to_numpy())).max()),
        g4_manual_expit_vs_predict_proba_maxabs=float(np.abs(1 / (1 + np.exp(-(g4.design(X) @ g4.model.coef_[0] + g4.model.intercept_[0]))) - s4).max()),
        g4_vs_g1_spearman_test=float(pd.Series(s4).rank().corr(pd.Series(s1).rank())),
        test_share_above_each_threshold_info_only={q: float((s4 > t).mean()) for q, t in out['thresholds']['g4'].items()})
    json.dump(out, open(f'{WORK}/thresholds_g4.json', 'w'), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
