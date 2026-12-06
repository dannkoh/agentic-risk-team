"""Test 6: reversed split. Train on episodes starting 2024-10-01 .. 2024-12-31, evaluate on episodes starting
2024-07-01 .. 2024-09-30.

Embargo: the July-September episodes that end after 30 September (15% of their rows; the same episodes the forward
embargo variant dropped) overlap the training quarter in calendar time, so they are dropped from the evaluation set
(primary); kept in a sensitivity run. Trader traits: in the stored rows an October-December decision's trait is computed
from the trader's earlier episodes since 1 July, i.e. partly from the July-September outcomes that are now the
evaluation labels. The primary A+S+T run therefore recomputes the training rows' traits from October-December history
only (cold on 1 October, mirroring the forward split's cold start on 1 July; same code as build_rows.py, checked to
reproduce the stored traits exactly when started on 1 July); the stored traits are a secondary run. Evaluation rows keep
their stored traits (July-September history only). Hazard settings: 20% of training traders held out (seed 5) for C /
iterations, then refit on all training rows; trader-cap weights as stored (per period); 200 whole-trader draws over the
evaluation traders (seed 0).
Writes results/t6_reversed.csv and results/t6_reversed_fits.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import glob
import json
import time

import numpy as np
import pandas as pd
from scipy.special import logit

from iso_common import (R, SETS, SPLIT, SRCW, Evaluator, Fitter, ci, load_rows, logit_fit, transform)

t0 = time.time()
MINUTE, HOUR, WEEK = 60_000, 3_600_000, 7 * 86_400_000
RC = REPO_ROOT + '/experiments/real_collateral/work'
rows = load_rows()
TRAITS = ['t_n_prev', 't_share_liq', 't_share_half', 't_med_lev', 't_med_posted', 't_share_adds_losing', 't_adds_per_episode',
          't_dec_per_episode', 't_eps_per_week', 't_hours_since_prev']


def traits(start_from=None):
    """build_rows.py's trait computation, optionally using only episodes that start on or after `start_from`."""
    static = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{RC}/static-*.parquet'))], ignore_index=True)
    static = static.merge(rows.groupby(['account', 'episode']).agg(med_lev=('lev', 'median'), n_adds=('is_add', 'sum'),
                                                                 n_adds_losing=('add_losing', 'sum'), n_dec=('lev', 'size')).reset_index(),
                          on=['account', 'episode'], how='left')
    if start_from is not None:
        static = static[static.start_ms >= start_from]
    static['liq_ep'] = (static.liquidations > 0).astype(float)
    static['lost_half'] = (static.rec_destroyed / static.rec_in_usd >= 0.5).astype(float)
    static['posted'] = static.rec_in_usd
    static = static.sort_values(['account', 'start_ms']).reset_index(drop=True)
    gs = static.groupby('account', sort=False)
    prev_end = gs.end_ms.shift()
    assert (prev_end.isna() | (prev_end <= static.start_ms + MINUTE)).all()
    n_prev = gs.cumcount().astype(float)
    nn = n_prev.where(n_prev > 0)
    shift_cum = lambda c: gs[c].transform(lambda s: s.fillna(0.0).cumsum().shift(fill_value=0.0))
    exp_med = lambda c: gs[c].transform(lambda s: s.expanding().median().shift())
    tr = pd.DataFrame(dict(account=static.account, episode=static.episode, t_n_prev=n_prev, t_share_liq=shift_cum('liq_ep') / nn,
                           t_share_half=shift_cum('lost_half') / nn, t_med_lev=exp_med('med_lev'), t_med_posted=exp_med('posted'),
                           t_share_adds_losing=shift_cum('n_adds_losing') / shift_cum('n_adds').where(shift_cum('n_adds') > 0),
                           t_adds_per_episode=shift_cum('n_adds') / nn, t_dec_per_episode=shift_cum('n_dec') / nn))
    first_start = gs.start_ms.transform('first')
    weeks = np.maximum((static.start_ms - first_start) / WEEK, 1.0)
    tr['t_eps_per_week'] = np.where(n_prev > 0, n_prev / weeks, 0.0)
    tr['t_hours_since_prev'] = (static.start_ms - prev_end) / HOUR
    return tr


fits = {}
# check: the copied trait code reproduces the stored traits
full = rows[['account', 'episode']].merge(traits(), on=['account', 'episode'], how='left')
chk = {c: float(np.nanmax(np.abs(full[c].to_numpy(float) - rows[c].to_numpy(float)))) if np.isfinite(rows[c]).any() else 0.0 for c in TRAITS}
chk_nan = {c: bool((full[c].isna().to_numpy() == rows[c].isna().to_numpy()).all()) for c in TRAITS}
fits['trait_code_check_max_abs_diff'] = chk
fits['trait_code_check_nan_pattern_identical'] = chk_nan
print('trait check', chk, chk_nan, flush=True)
cold = traits(SPLIT)
rows_cold = rows.copy()
q4 = (rows.period == 'test').to_numpy()
m = rows.loc[q4, ['account', 'episode']].merge(cold, on=['account', 'episode'], how='left')
assert m.t_n_prev.notna().all()
for c in TRAITS:
    rows_cold.loc[q4, c] = m[c].to_numpy()
fits['q4_rows_with_history_stored'] = float(np.average(rows.t_n_prev[q4] > 0, weights=rows.w[q4]))
fits['q4_rows_with_history_cold_oct1'] = float(np.average(rows_cold.t_n_prev[q4] > 0, weights=rows_cold.w[q4]))

tr_idx = np.flatnonzero(q4)
Y = rows.y24.to_numpy(float)
fitter = Fitter(rows.trader.to_numpy(), tr_idx, rows.w.to_numpy())
F_st = transform(rows)
F_cold = transform(rows_cold)
lg = lambda p: logit(np.clip(p, 1e-6, 1 - 1e-6))
out = []
for ev_name, ev_mask in (('Jul-Sep, straddling episodes dropped (primary)', (rows.period == 'train').to_numpy() & rows.embargo_ok.to_numpy()),
                         ('Jul-Sep, all episodes', (rows.period == 'train').to_numpy())):
    ev_idx = np.flatnonzero(ev_mask)
    ev_rows = rows.iloc[ev_idx].reset_index(drop=True)
    ev = Evaluator(ev_rows)
    preds = {}
    p, _, inf = fitter.lr(F_st, ['logit_p_arith'], Y, ev_idx)
    preds['first-passage (calibrated)'] = (ev.fp, p)
    fits[f'{ev_name}|cal'] = inf
    for name, Fx, s, kind in (('A logistic', F_st, 'A', 'lr'), ('A HGB', F_st, 'A', 'hgb'), ('A+S HGB', F_st, 'A+S', 'hgb'),
                              ('A+S+T HGB (traits cold on 1 Oct)', F_cold, 'A+S+T', 'hgb'),
                              ('A+S+T logistic (traits cold on 1 Oct)', F_cold, 'A+S+T', 'lr'),
                              ('A+S+T HGB (stored traits, contain Jul-Sep outcomes)', F_st, 'A+S+T', 'hgb')):
        p, _, inf = (fitter.hgb if kind == 'hgb' else fitter.lr)(Fx, SETS[s], Y, ev_idx)
        preds[name] = (p, p)
        fits[f'{ev_name}|{name}'] = inf
        print(ev_name, name, f'{time.time() - t0:.0f}s', flush=True)
    res = {k: ev(s, p, mirror=(k != 'first-passage (calibrated)'), capture=True) for k, (s, p) in preds.items()}
    ref = res['first-passage (calibrated)']
    b = ev.band
    yb, Wb = ev.y[b], ev.Wm[:, b]
    for k, r in res.items():
        o = dict(evaluation=ev_name, score=k, rows=len(ev_rows), traders=int(ev_rows.trader.nunique()),
                 prevalence=float(np.average(ev.y, weights=ev.w)), band_rows=int(b.sum()),
                 prevalence_band=float(np.average(yb, weights=ev.w[b])), positive_rows_band=int(yb.sum()))
        for qn in ('auroc_all', 'auroc_band', 'within_band10', 'within20', 'capture10', 'capture20'):
            a = r[qn]
            d = a - ref[qn]
            o[qn], o[f'{qn}_lo'], o[f'{qn}_hi'] = float(a[0]), *ci(a[1:])
            o[f'{qn}_minus_fp'], o[f'{qn}_minus_fp_lo'], o[f'{qn}_minus_fp_hi'] = float(d[0]), *ci(d[1:])
        for qn in ('brier_band', 'brier_all'):
            sk = 1 - r[qn] / ref[qn]
            o[f'skill_{qn}'], o[f'skill_{qn}_lo'], o[f'skill_{qn}_hi'] = float(sk[0]), *ci(sk[1:])
        if 'mirror_self' in r:
            d = r['mirror_self'] - r['mirror_formula']
            o['mirror_model'], o['mirror_formula'] = float(r['mirror_self'][0]), float(r['mirror_formula'][0])
            o['mirror_model_minus_formula'], o['mirror_lo'], o['mirror_hi'] = float(d[0]), *ci(d[1:])
            X = np.column_stack([np.ones(b.sum()), lg(preds['first-passage (calibrated)'][1][b]), lg(preds[k][1][b])])
            beta = np.array([logit_fit(X, yb, Wb[d_]) for d_ in range(len(Wb))])
            o['beta_model_band'], o['beta_model_band_lo'], o['beta_model_band_hi'] = float(beta[0, 2]), *ci(beta[1:, 2])
        out.append(o)
df = pd.DataFrame(out)
df.to_csv(f'{R}/t6_reversed.csv', index=False)
json.dump(fits, open(f'{R}/t6_reversed_fits.json', 'w'), indent=1, default=float)
pd.set_option('display.width', 250)
print(df[['evaluation', 'score', 'rows', 'prevalence', 'band_rows', 'positive_rows_band', 'auroc_all', 'auroc_band', 'auroc_band_minus_fp',
          'auroc_band_minus_fp_lo', 'auroc_band_minus_fp_hi', 'within_band10', 'within_band10_minus_fp', 'within_band10_minus_fp_lo',
          'within_band10_minus_fp_hi', 'skill_brier_band', 'mirror_model_minus_formula', 'beta_model_band']].round(4).to_string())
print(f'total {time.time() - t0:.0f}s')
