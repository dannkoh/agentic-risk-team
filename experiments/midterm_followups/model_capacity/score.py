"""Score the capacity refits (work/preds_test.parquet, work/preds_val.parquet from fit.py) on validation and test.

Metrics (weighted by w, as liquidation_hazard/fit_models.py): AUROC, log loss, Brier; Brier skill against the
recalibrated first-passage probability (arith_cal); calibration (ECE over 10 equal-weight bins, logit slope and
intercept from a weighted logistic fit of y on logit p); the validation-to-test log-loss gap; paired differences.

Intervals: 200 draws resampling whole traders (test: exactly fit_models' draws, seed 0, so test intervals match
results/scores.csv) and 200 draws resampling calendar days of the episode start (seed 1, as analyze.py), the wider of
the two reported; validation draws use seeds 2 (traders) and 3 (days) over the held-out training traders. Gap intervals
combine draw b of the test bootstrap with draw b of the validation bootstrap (independent resamples).
Usage: python -B score.py [smoke] [capN]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
W = f'{HERE}/work'
SMOKE = 'smoke' in sys.argv[1:]
TAG = ('_smoke' if SMOKE else '') + ''.join(f'_{a}' for a in sys.argv[1:] if a.startswith('cap'))
DRAWS = 200
DAY = 86_400_000
BAND = (0.01, 0.30)
MODELS = ['arith_cal', 'logistic', 'hgb_leaf100', 'hgb_leaf500', 'hgb_leaf5690']
HGBS = ['hgb_leaf100', 'hgb_leaf500', 'hgb_leaf5690']
LABEL = {'arith_cal': 'recalibrated first-passage probability (arith_cal, logistic on logit p_arith)',
         'logistic': 'logistic A+S+T', 'hgb_leaf100': 'HGB A+S+T, min_samples_leaf 100 (refit of the paper model)',
         'hgb_leaf500': 'HGB A+S+T, min_samples_leaf 500', 'hgb_leaf5690': 'HGB A+S+T, min_samples_leaf 5,690',
         'const_train': 'constant at the training weighted prevalence'}

te = pd.read_parquet(f'{W}/preds_test{TAG}.parquet')
va = pd.read_parquet(f'{W}/preds_val{TAG}.parquet')
fits = pd.read_csv(f'{W}/fits{TAG}.csv')
rows_tr = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['period', 'w', 'y24'])
rows_tr = rows_tr[rows_tr.period == 'train']
prev_train = float(np.average(rows_tr.y24, weights=rows_tr.w))
for d in (te, va):
    d['p_const_train'] = prev_train
ALL = MODELS + ['const_train']


def draws(trader, start_ms, seed_t, seed_d):
    """(1 + 2 DRAWS) x n multiplicity matrix: row 0 point, then trader draws, then calendar-day draws."""
    _, tcode = np.unique(trader, return_inverse=True)
    _, dcode = np.unique(start_ms // DAY, return_inverse=True)
    nt, nd = tcode.max() + 1, dcode.max() + 1
    rt, rd = np.random.default_rng(seed_t), np.random.default_rng(seed_d)
    Ct = np.stack([np.bincount(rt.integers(0, nt, nt), minlength=nt) for _ in range(DRAWS)])
    Cd = np.stack([np.bincount(rd.integers(0, nd, nd), minlength=nd) for _ in range(DRAWS)])
    return np.vstack([np.ones((1, len(trader))), Ct[:, tcode], Cd[:, dcode]]).astype(float), int(nt), int(nd)


T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)


def ci(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if len(v) else [np.nan, np.nan]


def summ(v):
    """point, trader CI, day CI, the wider of the two."""
    t, d = ci(v[T_ROWS]), ci(v[D_ROWS])
    wider, which = (d, 'day') if (d[1] - d[0]) > (t[1] - t[0]) else (t, 'trader')
    return dict(point=float(v[0]), ci_trader=t, ci_day=d, ci=wider, wider=which)


def metrics(p, y, Wm):
    """AUROC, log loss, Brier per multiplicity row (fit_models.Scorer arithmetic). Returns (rows, 3)."""
    p = np.clip(p, 1e-6, 1 - 1e-6)
    u, inv = np.unique(p, return_inverse=True)
    ll_i = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    br_i = (p - y) ** 2
    out = []
    for w in Wm:
        pos = np.bincount(inv, w * y, len(u))
        neg = np.bincount(inv, w * (1 - y), len(u))
        below = np.cumsum(neg) - neg
        auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()) if pos.sum() > 0 and neg.sum() > 0 else np.nan
        out.append((auc, (w * ll_i).sum() / w.sum(), (w * br_i).sum() / w.sum()))
    return np.array(out)


def calib_slope(p, y, Wm, chunk=50):
    """Weighted logistic fit of y on logit p per multiplicity row (Newton, unpenalised). Returns (rows, 2): intercept, slope."""
    p = np.clip(p, 1e-6, 1 - 1e-6)
    z = np.log(p / (1 - p))
    if np.ptp(z) < 1e-12:
        return np.full((len(Wm), 2), np.nan)
    out = np.zeros((len(Wm), 2))
    for s in range(0, len(Wm), chunk):
        Wc = Wm[s:s + chunk]
        b = np.tile([0.0, 1.0], (len(Wc), 1))
        for _ in range(100):
            mu = expit(b[:, :1] + b[:, 1:] * z[None, :])
            r = Wc * (y[None, :] - mu)
            v = Wc * mu * (1 - mu)
            g = np.stack([r.sum(1), (r * z).sum(1)], 1)
            h00, h01, h11 = v.sum(1), (v * z).sum(1), (v * z * z).sum(1)
            det = h00 * h11 - h01 ** 2
            step = np.stack([(h11 * g[:, 0] - h01 * g[:, 1]) / det, (h00 * g[:, 1] - h01 * g[:, 0]) / det], 1)
            b += step
            if np.abs(step).max() < 1e-10:
                break
        out[s:s + chunk] = b
    return out


def ece10(p, y, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    o = np.argsort(p)
    cw = np.cumsum(w[o]) / w.sum()
    b = np.minimum((cw * 10).astype(int), 9)
    e = 0.0
    for j in range(10):
        m = o[b == j]
        e += w[m].sum() / w.sum() * abs(np.average(p[m], weights=w[m]) - np.average(y[m], weights=w[m]))
    return float(e)


def entropy(q):
    return float(-(q * np.log(q) + (1 - q) * np.log(1 - q)))


# ---------- bootstrap multiplicities ----------
Wte_full, nt_te, nd_te = draws(te.trader.to_numpy(), te.start_ms.to_numpy(), 0, 1)
Wva_full, nt_va, nd_va = draws(va.trader.to_numpy(), va.start_ms.to_numpy(), 2, 3)
# check: the test trader draws are fit_models' draws (same generator, same trader coding)
_u, _code = np.unique(te.trader.to_numpy(), return_inverse=True)
_brng = np.random.default_rng(0)
_counts = np.vstack([np.ones(len(_u)), np.stack([np.bincount(_brng.integers(0, len(_u), len(_u)), minlength=len(_u)) for _ in range(DRAWS)])])
assert np.array_equal(_counts[:, _code], Wte_full[:1 + DRAWS])

y_te, w_te = te.y24.to_numpy(float), te.w.to_numpy()
y_va, w_va = va.y24.to_numpy(float), va.w.to_numpy()
p_arith_te = te.p_arith.to_numpy()
SUB_TE = dict(all=np.ones(len(te), bool), in_band=(p_arith_te >= BAND[0]) & (p_arith_te <= BAND[1]),
              with_history=te.t_n_prev.to_numpy() > 0, no_history=te.t_n_prev.to_numpy() == 0)
SUB_VA = dict(all=np.ones(len(va), bool), with_history=va.t_n_prev.to_numpy() > 0, no_history=va.t_n_prev.to_numpy() == 0)
MET = ('auroc', 'logloss', 'brier')

S_te, S_va = {}, {}
for sub, m in SUB_TE.items():
    Wm = Wte_full[:, m] * w_te[m]
    for k in ALL:
        S_te[(k, sub)] = metrics(te[f'p_{k}'].to_numpy()[m], y_te[m], Wm)
for sub, m in SUB_VA.items():
    Wm = Wva_full[:, m] * w_va[m]
    for k in ALL:
        S_va[(k, sub)] = metrics(va[f'p_{k}'].to_numpy()[m], y_va[m], Wm)
print('metrics done', flush=True)

# ---------- score tables ----------
rows_out = []
for split, S, SUB, yy, ww in (('test', S_te, SUB_TE, y_te, w_te), ('validation', S_va, SUB_VA, y_va, w_va)):
    for (k, sub), a in S.items():
        m = SUB[sub]
        prev = float(np.average(yy[m], weights=ww[m]))
        r = dict(split=split, model=k, subset=sub, rows=int(m.sum()), weighted_rows=float(ww[m].sum()), prevalence=prev,
                 const_own_prevalence_logloss=entropy(prev), const_own_prevalence_brier=prev * (1 - prev))
        for j, mt in enumerate(MET):
            s = summ(a[:, j])
            r[mt] = s['point']
            r[f'{mt}_lo'], r[f'{mt}_hi'] = s['ci']
            r[f'{mt}_wider'] = s['wider']
            r[f'{mt}_trader_lo'], r[f'{mt}_trader_hi'] = s['ci_trader']
            r[f'{mt}_day_lo'], r[f'{mt}_day_hi'] = s['ci_day']
        if k != 'arith_cal':
            ref = S[('arith_cal', sub)]
            s = summ(1 - a[:, 2] / ref[:, 2])
            r['brier_skill_vs_arith_cal'] = s['point']
            r['brier_skill_vs_arith_cal_lo'], r['brier_skill_vs_arith_cal_hi'] = s['ci']
            r['brier_skill_vs_arith_cal_wider'] = s['wider']
            r['brier_skill_vs_arith_cal_trader_lo'], r['brier_skill_vs_arith_cal_trader_hi'] = s['ci_trader']
            r['brier_skill_vs_arith_cal_day_lo'], r['brier_skill_vs_arith_cal_day_hi'] = s['ci_day']
        # log-loss skill over a constant at the subset's own (per-draw) prevalence: base-rate-free accuracy
        Wm = (Wte_full if split == 'test' else Wva_full)[:, m] * ww[m]
        q = np.clip((Wm * yy[m]).sum(1) / Wm.sum(1), 1e-9, 1 - 1e-9)
        s = summ(1 - a[:, 1] / (-(q * np.log(q) + (1 - q) * np.log(1 - q))))
        r['logloss_skill_vs_own_prevalence'] = s['point']
        r['logloss_skill_vs_own_prevalence_lo'], r['logloss_skill_vs_own_prevalence_hi'] = s['ci']
        r['logloss_skill_vs_own_prevalence_wider'] = s['wider']
        rows_out.append(r)
scores = pd.DataFrame(rows_out)
scores.to_csv(f'{HERE}/scores{TAG}.csv', index=False)

# ---------- paired differences (A - B, same draws) ----------
PAIRS = [(h, 'logistic') for h in HGBS] + [(h, 'hgb_leaf100') for h in HGBS[1:]] + \
        [(k, 'arith_cal') for k in ['logistic'] + HGBS]
pair_rows = []
for split, S, SUB in (('test', S_te, SUB_TE), ('validation', S_va, SUB_VA)):
    for sub in SUB:
        for A_, B_ in PAIRS:
            a, b = S[(A_, sub)], S[(B_, sub)]
            r = dict(split=split, subset=sub, a=A_, b=B_)
            for j, mt in enumerate(MET):
                s = summ(a[:, j] - b[:, j])
                r[f'd_{mt}'] = s['point']
                r[f'd_{mt}_lo'], r[f'd_{mt}_hi'] = s['ci']
                r[f'd_{mt}_wider'] = s['wider']
                r[f'd_{mt}_trader_lo'], r[f'd_{mt}_trader_hi'] = s['ci_trader']
                r[f'd_{mt}_day_lo'], r[f'd_{mt}_day_hi'] = s['ci_day']
            s = summ(1 - a[:, 2] / b[:, 2])
            r['brier_skill'] = s['point']
            r['brier_skill_lo'], r['brier_skill_hi'] = s['ci']
            r['brier_skill_wider'] = s['wider']
            pair_rows.append(r)
paired = pd.DataFrame(pair_rows)
paired.to_csv(f'{HERE}/paired{TAG}.csv', index=False)

# ---------- validation-to-test gaps (subset all) ----------
gap_rows = []
for k in ALL:
    a_te, a_va = S_te[(k, 'all')], S_va[(k, 'all')]
    r = dict(model=k)
    for j, mt in enumerate(MET):
        s = summ(a_te[:, j] - a_va[:, j])
        r[f'val_{mt}'], r[f'test_{mt}'] = float(a_va[0, j]), float(a_te[0, j])
        r[f'gap_{mt}'] = s['point']
        r[f'gap_{mt}_lo'], r[f'gap_{mt}_hi'] = s['ci']
        r[f'gap_{mt}_wider'] = s['wider']
        r[f'gap_{mt}_trader_lo'], r[f'gap_{mt}_trader_hi'] = s['ci_trader']
        r[f'gap_{mt}_day_lo'], r[f'gap_{mt}_day_hi'] = s['ci_day']
    if k != 'logistic':
        # difference in gaps vs the logistic = (test advantage) - (validation advantage), log loss
        b_te, b_va = S_te[('logistic', 'all')], S_va[('logistic', 'all')]
        dd = (a_te[:, 1] - b_te[:, 1]) - (a_va[:, 1] - b_va[:, 1])
        s = summ(dd)
        r['gap_logloss_minus_logistic'] = s['point']
        r['gap_logloss_minus_logistic_lo'], r['gap_logloss_minus_logistic_hi'] = s['ci']
        r['gap_logloss_minus_logistic_wider'] = s['wider']
    gap_rows.append(r)
gaps = pd.DataFrame(gap_rows)
f = fits.set_index('name')
for c in ['val_logloss', 'fit80_logloss', 'train_logloss', 'iterations', 'C', 'cap_binds', 'mean_leaves_per_tree', 'total_leaves']:
    if c in f:
        gaps[f'fit_{c}'] = gaps.model.map(f[c])
gaps.to_csv(f'{HERE}/gaps{TAG}.csv', index=False)
print('paired and gaps done', flush=True)

# ---------- calibration (test and validation, subset all) ----------
cal_rows = []
for split, d, Wf, yy, ww in (('test', te, Wte_full, y_te, w_te), ('validation', va, Wva_full, y_va, w_va)):
    for k in MODELS:
        p = d[f'p_{k}'].to_numpy()
        pc = np.clip(p, 1e-6, 1 - 1e-6)
        z = np.log(pc / (1 - pc))
        sk = LogisticRegression(C=1e6, max_iter=1000).fit(z[:, None], yy, sample_weight=ww)   # fit_models' point estimate
        b = calib_slope(p, yy, Wf * ww)
        s_sl, s_ic = summ(b[:, 1]), summ(b[:, 0])
        cal_rows.append(dict(split=split, model=k, ece=ece10(p, yy, ww), slope_sklearn=float(sk.coef_[0, 0]),
                             intercept_sklearn=float(sk.intercept_[0]), slope=s_sl['point'], slope_lo=s_sl['ci'][0],
                             slope_hi=s_sl['ci'][1], slope_wider=s_sl['wider'], slope_trader_lo=s_sl['ci_trader'][0],
                             slope_trader_hi=s_sl['ci_trader'][1], slope_day_lo=s_sl['ci_day'][0], slope_day_hi=s_sl['ci_day'][1],
                             intercept=s_ic['point'], intercept_lo=s_ic['ci'][0], intercept_hi=s_ic['ci'][1],
                             mean_pred=float(np.average(p, weights=ww)), base_rate=float(np.average(yy, weights=ww))))
calib = pd.DataFrame(cal_rows)
calib.to_csv(f'{HERE}/calibration{TAG}.csv', index=False)
print('calibration done', flush=True)

# ---------- reproduction checks against the paper's files ----------
checks = {}
if not SMOKE and TAG == '':
    old_fits = pd.read_csv(f'{HZ}/results/fits.csv')
    of = old_fits[old_fits.target == 'y24'].set_index(['features', 'model'])
    checks['fits'] = dict(
        hgb_leaf100=dict(paper_iterations=int(of.loc[('A+S+T', 'hgb'), 'iterations']), refit_iterations=int(f.loc['hgb_leaf100', 'iterations']),
                         paper_val_logloss=float(of.loc[('A+S+T', 'hgb'), 'val_logloss']), refit_val_logloss=float(f.loc['hgb_leaf100', 'val_logloss'])),
        logistic=dict(paper_C=float(of.loc[('A+S+T', 'logistic'), 'C']), refit_C=float(f.loc['logistic', 'C']),
                      paper_val_logloss=float(of.loc[('A+S+T', 'logistic'), 'val_logloss']), refit_val_logloss=float(f.loc['logistic', 'val_logloss'])),
        arith_cal=dict(paper_C=float(of.loc[('arith_cal', 'logistic'), 'C']), refit_C=float(f.loc['arith_cal', 'C']),
                       paper_val_logloss=float(of.loc[('arith_cal', 'logistic'), 'val_logloss']), refit_val_logloss=float(f.loc['arith_cal', 'val_logloss'])))
    old_pt = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
    assert (old_pt.decision_id.to_numpy() == te.decision_id.to_numpy()).all()
    checks['test_pred_max_abs_diff'] = {k: float(np.abs(old_pt[c].to_numpy() - te[f'p_{k}'].to_numpy()).max()) for k, c in
                                        [('hgb_leaf100', 'p_y24_A+S+T_hgb'), ('logistic', 'p_y24_A+S+T_logistic'), ('arith_cal', 'p_y24_arith_cal_logistic')]}
    old_sc = pd.read_csv(f'{HZ}/results/scores.csv')
    old_sc = old_sc[(old_sc.target == 'y24') & (old_sc.subset == 'all')].set_index(['features', 'model'])
    sc_all = scores[(scores.split == 'test') & (scores.subset == 'all')].set_index('model')
    checks['test_scores'] = {}
    for k, key in [('hgb_leaf100', ('A+S+T', 'hgb')), ('logistic', ('A+S+T', 'logistic')), ('arith_cal', ('arith_cal', 'logistic'))]:
        checks['test_scores'][k] = {f'{mt}{sfx}': dict(paper=float(old_sc.loc[key, f'{mt}{sfx}']), here=float(sc_all.loc[k, f'{mt}_trader{sfx}' if sfx else mt]))
                                    for mt in MET for sfx in ('', '_lo', '_hi')}
    old_cal = pd.read_csv(f'{HZ}/results/calibration.csv')
    old_cal = old_cal[old_cal.target == 'y24'].set_index(['features', 'model'])
    cte = calib[calib.split == 'test'].set_index('model')
    checks['calibration_slope'] = {k: dict(paper=float(old_cal.loc[key, 'slope']), here_sklearn=float(cte.loc[k, 'slope_sklearn']),
                                           here_newton=float(cte.loc[k, 'slope']), paper_ece=float(old_cal.loc[key, 'ece']), here_ece=float(cte.loc[k, 'ece']))
                                   for k, key in [('hgb_leaf100', ('A+S+T', 'hgb')), ('logistic', ('A+S+T', 'logistic')), ('arith_cal', ('arith_cal', 'logistic'))]}
    old_g = pd.read_csv(f'{HZ}/results/gains.csv')
    old_g = old_g[(old_g.target == 'y24') & (old_g.subset == 'all')].set_index('comparison')
    pr = paired[(paired.split == 'test') & (paired.subset == 'all')].set_index(['a', 'b'])
    checks['paired'] = {'hgb_leaf100 - logistic d_logloss': dict(paper=float(old_g.loc['A+S+T/hgb - A+S+T/logistic', 'd_logloss']),
                                                                 here=float(pr.loc[('hgb_leaf100', 'logistic'), 'd_logloss'])),
                        'hgb_leaf100 vs arith_cal brier_skill': dict(paper=float(old_g.loc['A+S+T/hgb - arith_cal/logistic', 'brier_skill']),
                                                                     here=float(pr.loc[('hgb_leaf100', 'arith_cal'), 'brier_skill']))}
    json.dump(checks, open(f'{W}/reproduction_checks.json', 'w'), indent=1)
    print(json.dumps(checks, indent=1))

meta = dict(test_rows=int(len(te)), test_traders=nt_te, test_days=nd_te, val_rows=int(len(va)), val_traders=nt_va, val_days=nd_va,
            test_weighted_rows=float(w_te.sum()), val_weighted_rows=float(w_va.sum()), prevalence_train=prev_train,
            prevalence_val=float(np.average(y_va, weights=w_va)), prevalence_test=float(np.average(y_te, weights=w_te)), draws=DRAWS)
json.dump(meta, open(f'{W}/score_meta{TAG}.json', 'w'), indent=1)
print(json.dumps(meta, indent=1))
pd.set_option('display.width', 250)
print(scores[scores.subset == 'all'][['split', 'model', 'auroc', 'auroc_lo', 'auroc_hi', 'logloss', 'logloss_lo', 'logloss_hi', 'brier', 'brier_skill_vs_arith_cal']].to_string())
print(paired[paired.subset == 'all'][['split', 'a', 'b', 'd_auroc', 'd_auroc_lo', 'd_auroc_hi', 'd_logloss', 'd_logloss_lo', 'd_logloss_hi', 'brier_skill', 'brier_skill_lo', 'brier_skill_hi']].to_string())
print(gaps[['model', 'val_logloss', 'test_logloss', 'gap_logloss', 'gap_logloss_lo', 'gap_logloss_hi', 'gap_logloss_minus_logistic', 'gap_logloss_minus_logistic_lo', 'gap_logloss_minus_logistic_hi']].to_string())
print(calib[['split', 'model', 'ece', 'slope_sklearn', 'slope', 'slope_lo', 'slope_hi', 'intercept']].to_string())
