"""Sanity checks for the liquidation-stops experiment.

1. The decision rows are the hazard rows unchanged (every hazard column identical) plus the O columns.
2. The refit reproduces ../liquidation_hazard: every score, gain, calibration, importance, trait-placebo, capture and
   per-leg capture number of the A, A+S and A+S+T models and of the arithmetic baselines equals the hazard results
   (maximum absolute difference over all shared numeric cells).
3. The O features: an independent recomputation (own loop, no shared code) of o_sl_live, o_sl_trig_dist,
   o_sl_before_liq, o_tp_live and o_n_live_dec for 3,000 random V2 rows (seed 1); no live order created after the
   decision's source time or executed / cancelled before it; no event dated 2025 or later.
Writes results/sanity.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
HAZ = REPO_ROOT + '/experiments/liquidation_hazard'
R, HR = f'{HERE}/results', f'{HAZ}/results'
out = {}

# ---- 1. rows ----
hz = pd.read_parquet(f'{HAZ}/work/rows.parquet')
st = pd.read_parquet(f'{HERE}/work/rows.parquet')
same = [c for c in hz.columns if not hz[c].equals(st[c])]
out['rows'] = dict(hazard_rows=len(hz), stops_rows=len(st), hazard_columns=len(hz.columns), hazard_columns_not_identical=same,
                   added_columns=[c for c in st.columns if c not in hz.columns])
assert not same and len(hz) == len(st)


def max_diff(a, b, keys, label):
    m = a.merge(b, on=keys, suffixes=('_s', '_h'))
    num = [c for c in a.columns if c not in keys and c in b.columns and pd.api.types.is_numeric_dtype(a[c])]
    d = 0.0
    for c in num:
        x, y = m[f'{c}_s'].to_numpy(float), m[f'{c}_h'].to_numpy(float)
        both = np.isfinite(x) & np.isfinite(y)
        assert (np.isfinite(x) == np.isfinite(y)).all(), (label, c)
        if both.any():
            d = max(d, float(np.abs(x[both] - y[both]).max()))
    return dict(shared_rows=int(len(m)), hazard_rows=int(len(b)), numeric_columns=len(num), max_abs_diff=d)


# ---- 2. reproduction of the hazard results ----
rep = {}
sc_s, sc_h = pd.read_csv(f'{R}/scores.csv'), pd.read_csv(f'{HR}/scores.csv')
rep['scores'] = max_diff(sc_s[[c for c in sc_h.columns]], sc_h, ['target', 'features', 'model', 'subset'], 'scores')
ga_s, ga_h = pd.read_csv(f'{R}/gains.csv'), pd.read_csv(f'{HR}/gains.csv')
rep['gains'] = max_diff(ga_s, ga_h, ['target', 'subset', 'comparison', 'meaning'], 'gains')
ca_s, ca_h = pd.read_csv(f'{R}/calibration.csv'), pd.read_csv(f'{HR}/calibration.csv')
rep['calibration'] = max_diff(ca_s, ca_h, ['target', 'features', 'model'], 'calibration')
cb_s, cb_h = pd.read_csv(f'{R}/calibration_bins.csv'), pd.read_csv(f'{HR}/calibration_bins.csv')
rep['calibration_bins'] = max_diff(cb_s, cb_h, ['target', 'features', 'model', 'bin'], 'calibration_bins')
im_s, im_h = pd.read_csv(f'{R}/importance.csv'), pd.read_csv(f'{HR}/importance.csv')
rep['importance_hgb_A+S+T'] = max_diff(im_s[im_s.model == 'hgb A+S+T'].drop(columns='model'), im_h, ['target', 'level', 'name'], 'importance')
pl_s, pl_h = pd.read_csv(f'{R}/placebo.csv'), pd.read_csv(f'{HR}/placebo.csv')
rep['trait_placebo'] = max_diff(pl_s, pl_h, ['target', 'model', 'subset'], 'placebo')
cp_s, cp_h = pd.read_csv(f'{R}/capture.csv'), pd.read_csv(f'{HR}/capture.csv')
rep['capture_rows_hazard_rankings'] = max_diff(cp_s, cp_h, ['budget_on', 'budget', 'score'], 'capture')
cl_s, cl_h = pd.read_csv(f'{R}/capture_per_leg.csv'), pd.read_csv(f'{HR}/capture_per_leg.csv')
cl_s = cl_s.replace({'score': {'first passage (distance/sigma, closest first)': 'distance/sigma (closest first)'}})
keep = [c for c in cl_h.columns]
rep['capture_per_leg_hazard_rankings'] = max_diff(cl_s[keep], cl_h, ['budget_on', 'budget', 'score'], 'capture_per_leg')
fi_s, fi_h = pd.read_csv(f'{R}/fits.csv'), pd.read_csv(f'{HR}/fits.csv')
rep['model_selection'] = max_diff(fi_s, fi_h, ['target', 'features', 'model'], 'fits')
out['reproduction_of_liquidation_hazard'] = rep
for k, v in rep.items():
    assert v['max_abs_diff'] < 1e-12 and v['shared_rows'] > 0, (k, v)


def s(target, feat, model, sub='all'):
    r = sc_s[(sc_s.target == target) & (sc_s.features == feat) & (sc_s.model == model) & (sc_s.subset == sub)].iloc[0]
    return r


g = ga_s[(ga_s.target == 'y24') & (ga_s.subset == 'all') & (ga_s.comparison == 'A+S+T/hgb - arith_cal/logistic')].iloc[0]
cl = pd.read_csv(f'{R}/capture_per_leg.csv')
c10 = cl[(cl.budget_on == 'decisions') & (cl.budget == 0.10) & (cl.score == 'hgb A+S+T')].iloc[0]
out['hazard_headline_reproduced'] = dict(
    auroc_hgb_AST=round(float(s('y24', 'A+S+T', 'hgb').auroc), 4), auroc_first_passage=round(float(s('y24', 'arith_raw', 'formula').auroc), 4),
    brier_skill_full_over_calibrated_arith=round(float(g.brier_skill), 4), y24_caught_at_10pct_decisions=round(float(c10.y24_rows_caught), 4),
    test_prevalence_y24=round(float(s('y24', 'A+S+T', 'hgb').prevalence), 4))

# ---- 3. O features: independent recomputation on a sample, leakage checks ----
orders = pd.read_parquet(f'{HERE}/orders/stop_orders.parquet')
END = 1735689600
ev = [orders.created_ts.max(), orders.executed_ts.max(), orders.cancelled_ts.max(), orders.frozen_ts.max()]
ups = [u['ts'] for us in orders.updates for u in us]
out['no_event_dated_2025'] = bool(max(ev) < END and max(ups) < END)
assert out['no_event_dated_2025']
pairs = pd.read_parquet(f'{HERE}/work/order_pairs.parquet')
out['live_pairs_created_after_decision'] = int((pairs.created_ts * 1000 > pairs.t_src).sum())
term = np.fmin(pairs.executed_ts, pairs.cancelled_ts) * 1000
out['live_pairs_terminal_before_decision'] = int((term < pairs.t_src).sum())
assert out['live_pairs_created_after_decision'] == 0 and out['live_pairs_terminal_before_decision'] == 0

by_key = {k: g_ for k, g_ in orders.groupby('position_key')}
v2 = st[st.protocol == 'v2']
samp = v2.sample(3000, random_state=1)
mism = {c: 0 for c in ['o_sl_live', 'o_tp_live', 'o_n_live_dec', 'o_sl_before_liq', 'o_sl_trig_dist']}
for _, r in samp.iterrows():
    key = r.leg_id.split(':')[3].split('|')[0]
    t = r.t_src / 1000.0
    n_sl = n_tp = 0
    best = np.inf
    for _, o in (by_key[key].iterrows() if key in by_key else []):
        if o.created_ts > t:
            continue
        ends = [x for x in (o.executed_ts, o.cancelled_ts) if x == x]
        if ends and min(ends) < t:
            continue
        trig = o.trigger_price_usd
        for u in o.updates:
            if u['ts'] <= t:
                trig = u['trigger_price_usd']
        if o.order_type == 6:
            n_sl += 1
            best = min(best, r.side * (r.P_dec - trig) / r.P_dec)
        else:
            n_tp += 1
    mine = dict(o_sl_live=float(n_sl > 0), o_tp_live=float(n_tp > 0), o_n_live_dec=float(n_sl + n_tp),
                o_sl_before_liq=float(n_sl > 0 and best < r.dist), o_sl_trig_dist=best if n_sl else np.nan)
    for c, val in mine.items():
        stored = r[c]
        if c == 'o_sl_trig_dist':
            if not ((np.isnan(val) and np.isnan(stored)) or abs(val - stored) < 1e-12):
                mism[c] += 1
        elif val != stored:
            mism[c] += 1
out['independent_o_recomputation_3000_v2_rows'] = dict(mismatches=mism, rows_with_live_stop_in_sample=int((samp.o_sl_live > 0).sum()))
assert all(v == 0 for v in mism.values())
# ---- 4. the saved models and the predict helper (StopsHazardModel, compatible with hazard_model.HazardModel) ----
import sys  # noqa: E402
sys.path.insert(0, HERE)
from stops_model import StopsHazardModel  # noqa: E402
hm = StopsHazardModel()
pt = pd.read_parquet(f'{HERE}/work/preds_test.parquet')
te = st[st.period == 'test'].reset_index(drop=True)
chk = {}
for tname in ('y24', 'y_ep', 'y_half'):
    for feats in ('A+S+T+O', 'A+O', 'A+S+T'):
        for model in ('hgb', 'logistic'):
            p = hm.predict(te, features=feats, model=model, target=tname)
            chk[f'{tname}|{feats}|{model}'] = float(np.abs(p - pt[f'p_{tname}_{feats}_{model}'].to_numpy()).max())
one = te.iloc[7].to_dict()
chk['dict_path_vs_frame_path_y24_A+S+T+O_hgb'] = abs(hm.predict(one) - float(pt['p_y24_A+S+T+O_hgb'].iloc[7]))
out['predict_helper_max_abs_diff_vs_saved_test_predictions'] = chk
assert max(chk.values()) < 1e-12
fc = json.load(open(f'{R}/features_check.json'))
out['features_check'] = {k: fc[k] for k in ['dist_recomputed_max_abs_diff', 'pairs_key_consistent_account_market_side_token', 'live_pairs',
                                            'live_pairs_terminal_at_the_decision_second', 'v2_rows', 'v2_rows_ambiguous_without_collateral_token']}
json.dump(out, open(f'{R}/sanity.json', 'w'), indent=1, default=float)
print(json.dumps(out, indent=1, default=float))
