"""Independent verifier for frozen_label (does not import analyze_frozen.py).

Reads (read-only): liquidation_hazard/work/{rows,preds_test}.parquet, work/models.pkl (model objects only),
frozen_label/work/frozen_labels.parquet. Writes verify/verify_results.json.
Conventions: test = period 'test'; weights rows.w (rechecked from scratch); trader bootstrap = fit_models.py draws
(seed 0 over sorted unique test traders); calendar-day bootstrap = analyze.py draws (seed 1 over sorted unique
episode-start days); 95% percentile; report the wider.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import pickle
import sys
import time

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

EXP = REPO_ROOT + '/experiments'
HAZ = f'{EXP}/liquidation_hazard'
FL = f'{EXP}/midterm_followups/frozen_label'
DAY = 86_400_000
END = 1735689600000  # 2025-01-01 00:00 UTC
t0 = time.time()
out = {}

rows = pd.read_parquet(f'{HAZ}/work/rows.parquet')
fl = pd.read_parquet(f'{FL}/work/frozen_labels.parquet')
out['n_rows'] = len(rows)
out['n_fl'] = len(fl)
assert not fl.duplicated(['decision_id', 'leg_id']).any()
df = rows.merge(fl.drop(columns=['account', 'episode', 'item', 'protocol', 'under']), on=['decision_id', 'leg_id'],
                how='left', validate='1:1', suffixes=('', '_fl'))
out['merge_missing'] = int(df.y_frozen24.isna().sum())
out['t_src_mismatch'] = int((df.t_src != df.t_src_fl).sum())
out['label_checks'] = dict(engine_disagree=int((~fl.engine_agrees).sum()), state_mismatch=int((~fl.state_matches_row).sum()),
                           not_ok=int((~fl.frozen_ok).sum()))
# label internal consistency
hit = np.isfinite(df.t_frozen_hl.to_numpy())
out['y_equals_isfinite_t'] = bool((df.y_frozen24.to_numpy() == hit.astype(float)).all())
dt_hit = (df.t_frozen_hl - df.t_src).to_numpy()[hit]
out['hit_window_ms_min_max'] = [float(dt_hit.min()), float(dt_hit.max())]
out['max_t_frozen'] = str(pd.to_datetime(np.nanmax(df.t_frozen_hl), unit='ms'))
out['max_t_src'] = str(pd.to_datetime(df.t_src.max(), unit='ms'))
out['max_end'] = str(pd.to_datetime(df.end_ms.max(), unit='ms'))

# ---- test definition and episodes ----
te = df[df.period == 'test'].reset_index(drop=True)
tr = df[df.period == 'train'].reset_index(drop=True)
out['test_rows'] = len(te)
out['train_rows'] = len(tr)
ep = te[['account', 'episode', 'start_ms', 'end_ms']].drop_duplicates(['account', 'episode'])
out['test_episodes_with_rows'] = len(ep)
out['test_start_range'] = [str(pd.to_datetime(ep.start_ms.min(), unit='ms')), str(pd.to_datetime(ep.start_ms.max(), unit='ms'))]
out['test_end_max'] = str(pd.to_datetime(ep.end_ms.max(), unit='ms'))
trp = df[df.period == 'train'][['start_ms']]
out['train_start_range'] = [str(pd.to_datetime(trp.start_ms.min(), unit='ms')), str(pd.to_datetime(trp.start_ms.max(), unit='ms'))]

# ---- weights recomputed: min(1, 10 / decisions of trader in period) / legs in decision ----
nd = df.groupby(['trader', 'period']).decision_id.transform('nunique')
nleg = df.groupby('decision_id').leg_id.transform('count')
w_mine = np.minimum(1.0, 10.0 / nd) / nleg
out['weight_max_abs_diff'] = float(np.max(np.abs(w_mine - df.w)))
out['weight_max_abs_diff_legs_in_decision'] = float(np.max(np.abs(np.minimum(1.0, 10.0 / nd) / df.legs_in_decision - df.w)))

w = te.w.to_numpy()
out['weighted_test_decisions'] = float(w.sum())

# ---- bootstrap weight matrices ----
ut, tcode = np.unique(te.trader.to_numpy(), return_inverse=True)
r0 = np.random.default_rng(0)
Ct = np.stack([np.bincount(r0.integers(0, len(ut), len(ut)), minlength=len(ut)) for _ in range(200)]).astype(float)
ud, dcode = np.unique(te.start_ms.to_numpy() // DAY, return_inverse=True)
r1 = np.random.default_rng(1)
Cd = np.stack([np.bincount(r1.integers(0, len(ud), len(ud)), minlength=len(ud)) for _ in range(200)]).astype(float)
out['n_traders'], out['n_days'] = len(ut), len(ud)
WT = Ct[:, tcode] * w
WD = Cd[:, dcode] * w


def iv(point, tdraws, ddraws):
    a = np.percentile(tdraws, [2.5, 97.5])
    b = np.percentile(ddraws, [2.5, 97.5])
    wide = 'day' if b[1] - b[0] > a[1] - a[0] else 'trader'
    return dict(point=float(point), ci_t=[float(x) for x in a], ci_d=[float(x) for x in b], wider=wide,
                ci=[float(x) for x in (b if wide == 'day' else a)])


def wshare(num, den=None):
    num = num.astype(float)
    den = np.ones(len(num)) if den is None else den.astype(float)
    return iv((w * num).sum() / (w * den).sum(), (WT @ num) / (WT @ den), (WD @ num) / (WD @ den))


y24 = te.y24.to_numpy(float)
yf = te.y_frozen24.to_numpy(float)
ysim = te.y_sim24.to_numpy(float)

# ---- 1. cells ----
out['cells'] = {f'y24={a},yf={b}': dict(rows=int(((y24 == a) & (yf == b)).sum()), **wshare((y24 == a) & (yf == b)))
                for a in (0, 1) for b in (0, 1)}
out['prev'] = dict(y24=wshare(y24 == 1), yf=wshare(yf == 1))
out['prev_train'] = dict(y24=float(np.average(tr.y24, weights=tr.w)), yf=float(np.average(tr.y_frozen24, weights=tr.w)))
out['frozen_given_y24'] = wshare((yf == 1) & (y24 == 1), y24 == 1)

# ---- 2. y24 = 0 & closed within 24 h (recomputed from t_final, not hours_to_final) ----
closed_final = ((te.final_kind == 'decrease') & te.closed.astype(bool)).to_numpy()
h_final = (te.t_final.to_numpy(float) - te.t_src.to_numpy(float)) / 3_600_000
out['hours_to_final_check_maxdiff'] = float(np.nanmax(np.abs(h_final - te.hours_to_final.to_numpy(float))))
c24 = closed_final & (h_final <= 24)
neg = y24 == 0
out['closed24'] = dict(rows=int((neg & c24).sum()), share_of_neg=wshare(neg & c24, neg),
                       frozen_liq=wshare(neg & c24 & (yf == 1), neg & c24))
# alternative definition: strict < 24 h and leg closed by any decrease within 24 h
out['closed24_alt_strict'] = wshare(neg & closed_final & (h_final < 24) & (yf == 1), neg & closed_final & (h_final < 24))

# ---- frozen-only: trader closed fully before frozen hit (from rows' t_final, independent of closed_before) ----
off = neg & (yf == 1)
tfz = te.t_frozen_hl.to_numpy(float)
cb_mine = closed_final & (te.t_final.to_numpy(float) < tfz)
out['frozen_only_closed_before'] = dict(mine=wshare(off & cb_mine, off),
                                        builder_flag=wshare(off & te.closed_before.to_numpy(bool), off),
                                        disagree_rows=int((off & (cb_mine != te.closed_before.to_numpy(bool))).sum()))

# ---- consistency of the label with the pre-existing as-traded simulated label ----
# rows where the trader did nothing on the leg within 24 h: frozen leg == as-traded leg, so y_frozen24 should equal y_sim24
tn = te.t_next.to_numpy(float)
noact = ~np.isfinite(tn) | (tn > te.t_src.to_numpy(float) + DAY)
noact &= ~te.censored.to_numpy(bool)
out['noaction_rows'] = int(noact.sum())
out['noaction_agree_frozen_vs_ysim24'] = float(np.mean(yf[noact] == ysim[noact]))
out['noaction_disagree_rows'] = int((yf[noact] != ysim[noact]).sum())
sv = te.sim_venue_hl.to_numpy(float)
both = noact & (yf == 1) & np.isfinite(sv)
out['noaction_same_minute_share'] = float(np.mean(sv[both] == tfz[both])) if both.any() else None

# ---- censoring ----
cens_mine = (te.t_src.to_numpy() + DAY) >= END
out['censor'] = dict(mine_test=int(cens_mine.sum()), flag_test=int(te.censored.sum()),
                     agree=bool((cens_mine == te.censored.to_numpy(bool)).all()),
                     mine_train=int(((tr.t_src.to_numpy() + DAY) >= END).sum()), flag_train=int(tr.censored.sum()),
                     weighted_share=float(w[cens_mine].sum() / w.sum()),
                     not_hit=int((cens_mine & (yf == 0)).sum()))
nc = ~cens_mine
print('cells done', round(time.time() - t0), flush=True)

# ---- predictions ----
pr = pd.read_parquet(f'{HAZ}/work/preds_test.parquet')
pt = te[['decision_id', 'leg_id', 'p_arith', 'y24']].merge(pr.drop(columns=['y24', 'p_arith']), on=['decision_id', 'leg_id'],
                                                         how='left', validate='1:1')
out['preds_missing'] = int(pt['p_y24_A_logistic'].isna().sum())
out['p_arith_equals_formula'] = float(np.max(np.abs(pt.p_arith - pt.p_y24_arith_raw_formula)))
SC = {'p_arith': pt.p_arith.to_numpy(float), 'A_lr': pt['p_y24_A_logistic'].to_numpy(float),
      'AST_hgb': pt['p_y24_A+S+T_hgb'].to_numpy(float), 'AST_lr': pt['p_y24_A+S+T_logistic'].to_numpy(float),
      'cal24': pt['p_y24_arith_cal_logistic'].to_numpy(float)}


def lgt(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


# ---- one-input recalibration, my own implementation of fit_lr's procedure ----
trader_tr = tr.trader.to_numpy()
tr_traders = np.unique(trader_tr)
val = set(np.random.default_rng(5).choice(tr_traders, int(0.2 * len(tr_traders)), replace=False))
is_val = np.array([t in val for t in trader_tr])
w_tr = tr.w.to_numpy()


def std_fit(x):
    lo, hi = np.percentile(x, [0.5, 99.5])
    xc = np.clip(x, lo, hi)
    return lo, hi, xc.mean(), xc.std()


def recal(x_tr, y_tr, x_te):
    def design(x, s):
        return ((np.clip(x, s[0], s[1]) - s[2]) / s[3])[:, None]
    s = std_fit(x_tr[~is_val])
    best = None
    for C in (0.01, 0.1, 1.0, 10.0):
        m = LogisticRegression(C=C, max_iter=3000).fit(design(x_tr[~is_val], s), y_tr[~is_val], sample_weight=w_tr[~is_val])
        p = np.clip(m.predict_proba(design(x_tr[is_val], s))[:, 1], 1e-6, 1 - 1e-6)
        yv, wv = y_tr[is_val], w_tr[is_val]
        ll = -(wv * (yv * np.log(p) + (1 - yv) * np.log(1 - p))).sum() / wv.sum()
        if best is None or ll < best[0]:
            best = (ll, C)
    s = std_fit(x_tr)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(design(x_tr, s), y_tr, sample_weight=w_tr)
    # unregularized variant on raw logit as a sanity check
    m2 = LogisticRegression(C=1e8, max_iter=3000).fit(x_tr[:, None], y_tr, sample_weight=w_tr)
    return m.predict_proba(design(x_te, s))[:, 1], dict(C=best[1], slope_sd=float(m.coef_[0, 0]), icpt=float(m.intercept_[0])), \
        m2.predict_proba(x_te[:, None])[:, 1]


ztr = lgt(tr.p_arith.to_numpy(float))
zte = lgt(SC['p_arith'])
p24_re, info24, _ = recal(ztr, tr.y24.to_numpy(float), zte)
out['repro_cal24_maxdiff'] = float(np.max(np.abs(p24_re - SC['cal24'])))
pF, infoF, pF_unreg = recal(ztr, tr.y_frozen24.to_numpy(float), zte)
out['recal_frozen_info'] = infoF
SC['calF'] = pF
SC['calF_unreg'] = pF_unreg

# recalibrate each y24 model on training y_frozen24 (needs training predictions from models.pkl)
sys.path.insert(0, HAZ)
from hazard_model import SETS, lr_design, transform  # noqa: E402  (model pipeline only)
with open(f'{HAZ}/work/models.pkl', 'rb') as f:
    bundle = pickle.load(f)['models']
Ftr, Fte = transform(tr), transform(te)


def mpred(key, Fx):
    m = bundle[('y24', *key)]
    cols = SETS[key[0]]
    if key[1] == 'hgb':
        return m.predict_proba(Fx[cols].to_numpy(float))[:, 1]
    return m['model'].predict_proba(lr_design(Fx, cols, m['prep']))[:, 1]


KEYS = {'A_lr': ('A', 'logistic'), 'AST_hgb': ('A+S+T', 'hgb'), 'AST_lr': ('A+S+T', 'logistic')}
out['model_repro_maxdiff'] = {}
for nm, key in KEYS.items():
    pte = mpred(key, Fte)
    out['model_repro_maxdiff'][nm] = float(np.max(np.abs(pte - SC[nm])))
    ptr = mpred(key, Ftr)
    SC[nm + '_recalF'], _, _ = recal(lgt(ptr), tr.y_frozen24.to_numpy(float), lgt(pte))
print('recal done', round(time.time() - t0), flush=True)


# ---- weighted AUROC / Brier for point + all draws (own implementation: sort, group ties, trapezoid) ----
def auc_all(y, p, mask=None):
    m = np.ones(len(y), bool) if mask is None else mask
    yy, pp = y[m], p[m]
    order = np.argsort(pp, kind='mergesort')
    ps = pp[order]
    starts = np.r_[0, np.flatnonzero(np.diff(ps)) + 1]
    res = []
    for wv in [w[m]] + list(WT[:, m]) + list(WD[:, m]):
        ws = wv[order]
        ys = yy[order]
        pos = np.add.reduceat(ws * ys, starts)
        ng = np.add.reduceat(ws * (1 - ys), starts)
        cneg = np.cumsum(ng) - ng
        res.append((pos * (cneg + 0.5 * ng)).sum() / (pos.sum() * ng.sum()))
    return np.array(res)


def brier_all(y, p, mask=None):
    m = np.ones(len(y), bool) if mask is None else mask
    e = (np.clip(p[m], 1e-6, 1 - 1e-6) - y[m]) ** 2
    ws = np.vstack([w[m][None, :], WT[:, m], WD[:, m]])
    return (ws @ e) / ws.sum(1)


def pack(v):
    return iv(v[0], v[1:201], v[201:401])


LAB = {'y24': y24, 'yf': yf}
A, B = {}, {}
for lab, y in LAB.items():
    for nm, p in SC.items():
        A[(lab, nm)] = auc_all(y, p)
        B[(lab, nm)] = brier_all(y, p)
# sklearn cross-check of point AUROC
out['sklearn_auc_check'] = {f'{lab}|{nm}': float(roc_auc_score(LAB[lab], SC[nm], sample_weight=w))
                            for lab in LAB for nm in ('p_arith', 'A_lr', 'AST_hgb', 'AST_lr')}
REF = {'y24': 'cal24', 'yf': 'calF'}
res = {}
for lab in LAB:
    for nm in SC:
        res[f'{lab}|{nm}'] = dict(auroc=pack(A[(lab, nm)]), brier=float(B[(lab, nm)][0]),
                                  bss=pack(1 - B[(lab, nm)] / B[(lab, REF[lab])]),
                                  bss_vs_unreg_ref=float(1 - B[(lab, nm)][0] / B[(lab, 'calF_unreg')][0]) if lab == 'yf' else None,
                                  mean_pred=float(np.average(SC[nm], weights=w)))
out['scores'] = res
out['ranking'] = {lab: sorted(['p_arith', 'A_lr', 'AST_hgb', 'AST_lr'], key=lambda n: -A[(lab, n)][0]) for lab in LAB}
out['gain_change'] = {nm: pack((A[('yf', nm)] - A[('yf', 'p_arith')]) - (A[('y24', nm)] - A[('y24', 'p_arith')]))
                      for nm in ('A_lr', 'AST_hgb', 'AST_lr')}
out['hgb_minus_parith'] = {lab: pack(A[(lab, 'AST_hgb')] - A[(lab, 'p_arith')]) for lab in LAB}
# top model share across draws
for lab in LAB:
    M = np.array([A[(lab, n)] for n in ('p_arith', 'A_lr', 'AST_hgb', 'AST_lr')])
    top = M[:, 1:].argmax(0)
    out[f'top_share_{lab}'] = {n: float(np.mean(top == i)) for i, n in enumerate(('p_arith', 'A_lr', 'AST_hgb', 'AST_lr'))}
# censored rows dropped
out['uncensored'] = {nm: dict(auc=float(auc_all(yf, SC[nm], nc)[0]),
                              bss=float(1 - brier_all(yf, SC[nm], nc)[0] / brier_all(yf, SC['calF'], nc)[0]))
                     for nm in ('p_arith', 'A_lr', 'AST_hgb', 'AST_lr')}
out['uncensored_cells'] = {f'{a}{b}': float((w * (nc & (y24 == a) & (yf == b))).sum() / (w * nc).sum()) for a in (0, 1) for b in (0, 1)}
out['elapsed_s'] = round(time.time() - t0)
with open(f'{FL}/verify/verify_results.json', 'w') as f:
    json.dump(out, f, indent=1, default=str)
print('done', out['elapsed_s'], flush=True)
