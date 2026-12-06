"""Score the hazard models against the frozen-position label y_frozen24 (work/frozen_labels.parquet, from label.py).

Reads (read-only): liquidation_hazard/work/rows.parquet, work/preds_test.parquet, work/models.pkl, hazard_model.py.
Conventions as liquidation_hazard/fit_models.py (and liquidation_policy/analyze.py for the interval choice):
test rows = period 'test' (episodes starting 2024-10-01 .. 2024-12-31), weights w (each trader counts at most 10
decisions per period, split across the legs of a multi-leg decision), 200 whole-trader bootstrap draws (seed 0, the
exact draws of fit_models.py, so the y24 scores reproduce results/scores.csv) and 200 calendar-day draws (episode start
day, seed 1, as analyze.py); every interval is the 2.5 / 97.5 percentile; the reported interval is the wider of the two.
Paired comparisons are differences inside each draw.

Brier-skill reference for y_frozen24: a one-input logistic on logit p_arith fitted on the training rows' y_frozen24 with
fit_models.fit_lr's procedure (clip at the training 0.5 / 99.5 percentiles, standardize, C in {0.01, 0.1, 1, 10} chosen
on the 20% validation traders drawn with seed 5, then refit on all training rows). The same routine fitted on y24 must
reproduce preds_test.p_y24_arith_cal_logistic (asserted).

Usage: python3 -B analyze_frozen.py   -> results.json, results_tables.md (numbers for results.md)
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression

EXP = REPO_ROOT + '/experiments'
HAZ = f'{EXP}/liquidation_hazard'
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = f'{HERE}/work'
sys.path.insert(0, HAZ)
from hazard_model import SETS, fit_prep, lr_design, transform  # noqa: E402  (read-only)

DAY_MS, HOUR_MS = 86_400_000, 3_600_000
END_2024 = 1735689600000                     # 2025-01-01 00:00 UTC
DRAWS = 200
t0 = time.time()

# ---------------- data ----------------
rows = pd.read_parquet(f'{HAZ}/work/rows.parquet')
fl = pd.read_parquet(f'{WORK}/frozen_labels.parquet')
assert len(fl) == len(rows) == 199_850
assert fl.frozen_ok.all() and fl.engine_agrees.all() and fl.state_matches_row.all() and fl.leg_simulable.all()
keep = ['decision_id', 'leg_id', 'y_frozen24', 'y_frozen24_open', 'censored', 't_frozen_hl', 't_frozen_open', 'inc_before',
        'dec_before', 'liq_record_before', 'closed_before', 'topup_before', 'withdraw_before', 'next_kind', 't_next']
rows = rows.merge(fl[keep], on=['decision_id', 'leg_id'], how='left', validate='1:1')
assert rows.y_frozen24.notna().all()
assert rows.t_src.max() < END_2024 and np.nanmax(rows.t_frozen_hl) < END_2024 and rows.end_ms.max() <= END_2024 + 60_000

train = (rows.period == 'train').to_numpy()
test = (rows.period == 'test').to_numpy()
tr_idx, te_idx = np.flatnonzero(train), np.flatnonzero(test)
assert len(tr_idx) == 113_818 and len(te_idx) == 86_032
w_all = rows.w.to_numpy()
w_tr, w_te = w_all[tr_idx], w_all[te_idx]
trader = rows.trader.to_numpy()
F = transform(rows)

# ---------------- fit_lr exactly as fit_models.py ----------------
rng = np.random.default_rng(5)
tr_traders = np.unique(trader[tr_idx])
val_traders = set(rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val_traders for t in trader[tr_idx]])


def wlogloss(y, p, w):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(w * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / w.sum())


def fit_lr(cols, y, Fx):
    a, b = tr_idx[~is_val], tr_idx[is_val]
    prep = fit_prep(Fx.iloc[a], cols)
    Xa, Xb = lr_design(Fx.iloc[a], cols, prep), lr_design(Fx.iloc[b], cols, prep)
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(Xa, y[a], sample_weight=w_tr[~is_val])
        ll = wlogloss(y[b], m.predict_proba(Xb)[:, 1], w_tr[is_val])
        if best is None or ll < best[0]:
            best = (ll, C)
    prep = fit_prep(Fx.iloc[tr_idx], cols)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(lr_design(Fx.iloc[tr_idx], cols, prep), y[tr_idx], sample_weight=w_tr)
    return m.predict_proba(lr_design(Fx.iloc[te_idx], cols, prep))[:, 1], dict(C=best[1], val_logloss=best[0],
                                                                              coef=float(m.coef_[0, 0]), intercept=float(m.intercept_[0]))


y24_all = rows.y24.to_numpy(float)
yf_all = rows.y_frozen24.to_numpy(float)
yfo_all = rows.y_frozen24_open.to_numpy(float)

preds = pd.read_parquet(f'{HAZ}/work/preds_test.parquet')
pt = rows.iloc[te_idx][['decision_id', 'leg_id', 'y24', 'w']].merge(preds, on=['decision_id', 'leg_id'], how='left',
                                                                   validate='1:1', suffixes=('', '_p'))
assert pt.p_arith.notna().all() and (pt.y24 == pt.y24_p).all() and np.allclose(pt.w, pt.w_p)

# reproduction check of the calibrated arithmetic score on y24, then the frozen-label recalibration
p_cal24, info24 = fit_lr(['logit_p_arith'], y24_all, F)
repro_err = float(np.max(np.abs(p_cal24 - pt['p_y24_arith_cal_logistic'].to_numpy())))
assert repro_err < 1e-8, repro_err
p_calF, infoF = fit_lr(['logit_p_arith'], yf_all, F)
p_calFo, infoFo = fit_lr(['logit_p_arith'], yfo_all, F)
print(f'recalibrations fitted {time.time() - t0:.0f}s; y24 reproduction max |dp| {repro_err:.1e}', flush=True)

# ---------------- each y24 model recalibrated on training y_frozen24 (secondary) ----------------
with open(f'{HAZ}/work/models.pkl', 'rb') as f:
    bundle = pickle.load(f)['models']
MODELS = {'first-passage p_arith': None, 'A logistic': ('A', 'logistic'), 'A+S+T hgb': ('A+S+T', 'hgb'),
          'A+S+T logistic': ('A+S+T', 'logistic')}
EXTRA = {'A hgb': ('A', 'hgb'), 'A+S logistic': ('A+S', 'logistic'), 'A+S hgb': ('A+S', 'hgb')}


def model_pred(key, idx):
    m = bundle[('y24', *key)]
    cols = SETS[key[0]]
    if key[1] == 'hgb':
        return m.predict_proba(F[cols].to_numpy(float)[idx])[:, 1]
    return m['model'].predict_proba(lr_design(F.iloc[idx], cols, m['prep']))[:, 1]


recal = {}
model_check = {}
for name, key in {**MODELS, **EXTRA}.items():
    if key is None:
        continue
    p_te = model_pred(key, te_idx)
    col = f'p_y24_{key[0]}_{key[1]}'
    model_check[name] = float(np.max(np.abs(p_te - pt[col].to_numpy())))
    assert model_check[name] < 1e-9, (name, model_check[name])
    if name in MODELS:
        p_tr = model_pred(key, tr_idx)
        Fz = pd.DataFrame({'z': np.zeros(len(rows))})
        full = np.full(len(rows), np.nan)
        full[tr_idx], full[te_idx] = p_tr, p_te
        Fz['z'] = logit(np.clip(full, 1e-6, 1 - 1e-6))
        recal[name] = fit_lr(['z'], yf_all, Fz)
print(f'model reproduction max |dp| {max(model_check.values()):.1e}; recalibrated models fitted {time.time() - t0:.0f}s', flush=True)

# ---------------- bootstrap weights: trader (fit_models draws) and calendar day (analyze.py convention) ----------------
uniq, tcode = np.unique(trader[te_idx], return_inverse=True)
nt = len(uniq)
brng = np.random.default_rng(0)
Ct = np.stack([np.bincount(brng.integers(0, nt, nt), minlength=nt) for _ in range(DRAWS)]).astype(float)
days, dcode = np.unique(rows.start_ms.to_numpy()[te_idx] // DAY_MS, return_inverse=True)
drng = np.random.default_rng(1)
Cd = np.stack([np.bincount(drng.integers(0, len(days), len(days)), minlength=len(days)) for _ in range(DRAWS)]).astype(float)
W = np.vstack([w_te[None, :], Ct[:, tcode] * w_te, Cd[:, dcode] * w_te])      # row 0 point, 1..200 trader, 201..400 day
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)


def summ(v, scale=1.0):
    v = np.asarray(v, float) * scale
    ct = [float(np.nanpercentile(v[T_ROWS], 2.5)), float(np.nanpercentile(v[T_ROWS], 97.5))]
    cd = [float(np.nanpercentile(v[D_ROWS], 2.5)), float(np.nanpercentile(v[D_ROWS], 97.5))]
    wide = 'day' if (cd[1] - cd[0]) > (ct[1] - ct[0]) else 'trader'
    return dict(point=float(v[0]), ci_trader=ct, ci_day=cd, wider=wide, ci=cd if wide == 'day' else ct)


def share(num_mask, den_mask=None):
    num = W @ num_mask.astype(float)
    den = W @ (np.ones(len(te_idx)) if den_mask is None else den_mask.astype(float))
    return num / den


def metrics(y, p, mask=None):
    """(401, 3): weighted AUROC, log loss, Brier per weight row (fit_models.Scorer)."""
    Wm = W if mask is None else W[:, mask]
    mask = np.ones(len(y), bool) if mask is None else mask
    y, p = y[mask], np.clip(p[mask], 1e-6, 1 - 1e-6)
    u, inv = np.unique(p, return_inverse=True)
    ll_i = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    br_i = (p - y) ** 2
    out = np.empty((W.shape[0], 3))
    for k, w in enumerate(Wm):
        pos = np.bincount(inv, w * y, len(u))
        neg = np.bincount(inv, w * (1 - y), len(u))
        below = np.cumsum(neg) - neg
        out[k, 0] = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())
        out[k, 1] = (w * ll_i).sum() / w.sum()
        out[k, 2] = (w * br_i).sum() / w.sum()
    return out


te = rows.iloc[te_idx].reset_index(drop=True)
y24, yf, yfo, ysim = (te[c].to_numpy(float) for c in ('y24', 'y_frozen24', 'y_frozen24_open', 'y_sim24'))
cens = te.censored.to_numpy(bool)
R = dict(meta=dict(test_rows=int(len(te)), test_traders=int(nt), test_days=int(len(days)), train_rows=int(len(tr_idx)),
                   weighted_test_decisions=float(w_te.sum()), draws=DRAWS,
                   intervals='95% percentile; trader bootstrap (fit_models.py draws, seed 0) and calendar-day bootstrap '
                             '(episode start day, seed 1); "ci" is the wider of the two',
                   label_checks=dict(engine_disagreements=int((~fl.engine_agrees).sum()), state_mismatches=int((~fl.state_matches_row).sum()),
                                     not_computable=int((~fl.frozen_ok).sum())),
                   reproduction=dict(arith_cal_y24_max_abs_dp=repro_err, models_max_abs_dp=model_check),
                   recal_frozen=infoF, recal_frozen_open=infoFo, recal_y24=info24))

# ---------------- 1. cells ----------------
cells = {}
for a in (0, 1):
    for b in (0, 1):
        m = (y24 == a) & (yf == b)
        cells[f'y24={a},y_frozen24={b}'] = dict(share=summ(share(m)), rows=int(m.sum()))
R['cells_y24_vs_frozen'] = cells
R['prevalence'] = {c: summ(share(v == 1)) for c, v in (('y24', y24), ('y_frozen24', yf), ('y_frozen24_open', yfo), ('y_sim24', ysim))}
R['prevalence_train'] = {c: float(np.average(rows[c].to_numpy(float)[tr_idx], weights=w_tr)) for c in ('y24', 'y_frozen24', 'y_sim24')}
cells_sim = {}
for a in (0, 1):
    for b in (0, 1):
        m = (ysim == a) & (yf == b)
        cells_sim[f'y_sim24={a},y_frozen24={b}'] = dict(share=summ(share(m)), rows=int(m.sum()))
R['cells_ysim_vs_frozen'] = cells_sim
R['conditional'] = dict(frozen_given_y24_1=summ(share((yf == 1) & (y24 == 1), y24 == 1)),
                        y24_given_frozen_1=summ(share((yf == 1) & (y24 == 1), yf == 1)),
                        frozen_given_y24_0=summ(share((yf == 1) & (y24 == 0), y24 == 0)))

# ---------------- 2. y24 = 0 decisions the trader closed within 24 h ----------------
closed24 = ((te.final_kind == 'decrease') & te.closed & (te.hours_to_final <= 24)).to_numpy()
neg = y24 == 0
R['closed_within_24h'] = dict(
    definition="leg's final record is the trader's full close (final_kind 'decrease', closed) within 24 h of t_src",
    rows=int((neg & closed24).sum()), share_of_y24_0=summ(share(neg & closed24, neg)),
    frozen_liquidated=summ(share(neg & closed24 & (yf == 1), neg & closed24)),
    frozen_liquidated_open_variant=summ(share(neg & closed24 & (yfo == 1), neg & closed24)),
    frozen_liquidated_not_closed24=summ(share(neg & ~closed24 & (yf == 1), neg & ~closed24)),
    closed_before_frozen_hit=summ(share(neg & closed24 & (yf == 1) & te.closed_before.to_numpy(bool), neg & closed24 & (yf == 1))))
# what the trader did on the leg before the frozen liquidation minute, for y24 = 0 & y_frozen24 = 1 (hierarchical)
off = (y24 == 0) & (yf == 1)
cb, db, tb, ib = (te.closed_before.to_numpy(bool), te.dec_before.to_numpy() > 0, te.topup_before.to_numpy() > 1e-9,
                  te.inc_before.to_numpy() > 0)
dec_cat = {'closed fully before the frozen hit': cb, 'partial decrease before (not closed)': ~cb & db,
           'top-up before (no decrease)': ~cb & ~db & tb, 'increase only before': ~cb & ~db & ~tb & ib,
           'no recorded action before the hit': ~cb & ~db & ~tb & ~ib}
R['frozen_only_by_action'] = {k: dict(share=summ(share(off & v, off)), rows=int((off & v).sum()),
                                      y_sim24_rate=float(np.average(ysim[off & v], weights=w_te[off & v])) if (off & v).any() else None)
                              for k, v in dec_cat.items()}
na = off & dec_cat['no recorded action before the hit']
yep = te.y_ep.to_numpy(float)
R['frozen_only_no_action_detail'] = dict(
    rows=int(na.sum()), recorded_liquidation_later_in_episode=float(np.average(yep[na], weights=w_te[na])),
    median_hours_to_recorded_liquidation_if_any=float(np.nanmedian(te.hours_to_liq.to_numpy()[na & (yep == 1)])) if (na & (yep == 1)).any() else None,
    trader_closed_after_frozen_hit=float(np.average(((te.final_kind == 'decrease') & te.closed).to_numpy()[na], weights=w_te[na])))
# y24 = 1 & y_frozen24 = 0: what happened within 24 h (horizon = t_src + 24 h)
off2 = (y24 == 1) & (yf == 0)
wb = te.withdraw_before.to_numpy() > 1e-9
cat2 = {'increase before the liquidation': ib, 'collateral withdrawal (no increase)': ~ib & wb,
        'partial decrease only (no increase or withdrawal)': ~ib & ~wb & db, 'no recorded action (rule / price difference)': ~ib & ~wb & ~db}
R['actual_only_by_action'] = {k: dict(share=summ(share(off2 & v, off2)), rows=int((off2 & v).sum()),
                                      y_sim24_rate=float(np.average(ysim[off2 & v], weights=w_te[off2 & v])) if (off2 & v).any() else None)
                              for k, v in cat2.items()}
both = (y24 == 1) & (yf == 1)
dt = (te.t_frozen_hl.to_numpy() - te.t_liq.to_numpy()) / HOUR_MS
R['timing_both_positive_hours_frozen_minus_actual'] = dict(
    median=float(np.median(dt[both])), p25=float(np.percentile(dt[both], 25)), p75=float(np.percentile(dt[both], 75)),
    share_frozen_earlier=float(np.average(dt[both] < 0, weights=w_te[both])))
print(f'cells done {time.time() - t0:.0f}s', flush=True)

# ---------------- 3. scores ----------------
P = {'first-passage p_arith': pt.p_arith.to_numpy(), 'A logistic': pt['p_y24_A_logistic'].to_numpy(),
     'A+S+T hgb': pt['p_y24_A+S+T_hgb'].to_numpy(), 'A+S+T logistic': pt['p_y24_A+S+T_logistic'].to_numpy(),
     'A hgb': pt['p_y24_A_hgb'].to_numpy(), 'A+S logistic': pt['p_y24_A+S_logistic'].to_numpy(),
     'A+S hgb': pt['p_y24_A+S_hgb'].to_numpy(),
     'calibrated arithmetic (y24 fit)': pt['p_y24_arith_cal_logistic'].to_numpy(),
     'calibrated arithmetic (y_frozen24 fit)': p_calF}
for name, (p, _) in recal.items():
    P[f'{name}, recalibrated on train y_frozen24'] = p
LABELS = {'y24': y24, 'y_frozen24': yf}
S = {(lab, name): metrics(y, p) for lab, y in LABELS.items() for name, p in P.items()}
REF = {'y24': 'calibrated arithmetic (y24 fit)', 'y_frozen24': 'calibrated arithmetic (y_frozen24 fit)'}
MAIN = list(MODELS) + list(EXTRA)
sc = {}
for lab in LABELS:
    sc[lab] = {}
    for name in P:
        a = S[(lab, name)]
        ref = S[(lab, REF[lab])]
        sc[lab][name] = dict(auroc=summ(a[:, 0]), logloss=summ(a[:, 1]), brier=summ(a[:, 2]),
                             brier_skill_vs_label_recal=summ(1 - a[:, 2] / ref[:, 2]),
                             d_auroc_vs_p_arith=summ(a[:, 0] - S[(lab, 'first-passage p_arith')][:, 0]),
                             mean_pred=float(np.average(P[name], weights=w_te)))
R['scores'] = sc
R['brier_reference'] = REF
# AUROC change between labels (paired in each draw) and ranking
R['auroc_change_frozen_minus_y24'] = {n: summ(S[('y_frozen24', n)][:, 0] - S[('y24', n)][:, 0]) for n in MAIN}
R['gain_over_p_arith_frozen_minus_y24'] = {n: summ((S[('y_frozen24', n)][:, 0] - S[('y_frozen24', 'first-passage p_arith')][:, 0])
                                                   - (S[('y24', n)][:, 0] - S[('y24', 'first-passage p_arith')][:, 0]))
                                           for n in MAIN if n != 'first-passage p_arith'}
PAIRS = [('A+S+T hgb', 'A logistic'), ('A+S+T logistic', 'A logistic'), ('A+S+T hgb', 'A+S+T logistic'), ('A logistic', 'first-passage p_arith'),
         ('A+S+T hgb', 'first-passage p_arith'), ('A+S+T logistic', 'first-passage p_arith')]
R['pairs'] = {lab: {f'{a} - {b}': dict(d_auroc=summ(S[(lab, a)][:, 0] - S[(lab, b)][:, 0]),
                                       brier_skill=summ(1 - S[(lab, a)][:, 2] / S[(lab, b)][:, 2]))
                    for a, b in PAIRS} for lab in LABELS}
R['ranking'] = {lab: dict(by_auroc=sorted(MODELS, key=lambda n: -S[(lab, n)][0, 0]),
                          by_brier=sorted(MODELS, key=lambda n: S[(lab, n)][0, 2]),
                          by_auroc_all=sorted(MAIN, key=lambda n: -S[(lab, n)][0, 0])) for lab in LABELS}
# rank stability across draws (share of trader draws in which the top model by AUROC is the same)
for lab in LABELS:
    top = np.array([[S[(lab, n)][k, 0] for n in MODELS] for k in range(W.shape[0])]).argmax(1)
    R['ranking'][lab]['top_by_auroc_share_of_draws'] = {n: float(np.mean(top[1:] == i)) for i, n in enumerate(MODELS)}
# calibration of the raw first-passage probability against each label
cal = {}
for lab, y in {**LABELS, 'y_frozen24_open': yfo}.items():
    p = np.clip(pt.p_arith.to_numpy(), 1e-6, 1 - 1e-6)
    z = np.log(p / (1 - p))
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(z[:, None], y, sample_weight=w_te)
    cal[lab] = dict(mean_p_arith=float(np.average(p, weights=w_te)), base_rate=float(np.average(y, weights=w_te)),
                    logit_slope=float(lr.coef_[0, 0]), logit_intercept=float(lr.intercept_[0]))
R['p_arith_calibration_test'] = cal
print(f'scores done {time.time() - t0:.0f}s', flush=True)

# ---------------- 4. sensitivities: censored rows dropped; open-price frozen label ----------------
nc = ~cens
sens = {}
for name in MODELS:
    a = metrics(yf, P[name], nc)
    r_ = metrics(yf, P['calibrated arithmetic (y_frozen24 fit)'], nc)
    o = metrics(yfo, P[name])
    ro = metrics(yfo, p_calFo)
    sens[name] = dict(auroc_frozen_uncensored=summ(a[:, 0]), brier_skill_frozen_uncensored=summ(1 - a[:, 2] / r_[:, 2]),
                      auroc_frozen_open=summ(o[:, 0]), brier_skill_frozen_open=summ(1 - o[:, 2] / ro[:, 2]))
R['sensitivity'] = sens
R['censoring'] = dict(
    rule='frozen window truncated at 2024-12-31 23:59 (DevPrices end); flag censored = the 24 h window runs past it',
    test_rows=int(cens.sum()), train_rows=int(rows.censored.to_numpy()[tr_idx].sum()),
    test_weighted_share=float(w_te[cens].sum() / w_te.sum()),
    frozen_rate_censored=float(np.average(yf[cens], weights=w_te[cens])),
    y24_rate_censored=float(np.average(y24[cens], weights=w_te[cens])),
    censored_not_hit_rows=int((cens & (yf == 0)).sum()),
    first_censored_t_src=str(pd.to_datetime(te.t_src[cens].min(), unit='ms')),
    cells_uncensored={f'y24={a},y_frozen24={b}': summ(share(nc & (y24 == a) & (yf == b), nc)) for a in (0, 1) for b in (0, 1)})

with open(f'{HERE}/results.json', 'w') as f:
    json.dump(R, f, indent=1)
print(f'wrote results.json {time.time() - t0:.0f}s', flush=True)
