"""Score the market-128 fits on the test quarter and form paired differences with two bootstraps.

Metrics, weighted by the paper's w (as liquidation_hazard/fit_models.Scorer): AUROC, log loss, Brier; Brier skill
= 1 - Brier(model) / Brier(arith_cal), arith_cal = the one-input logistic recalibration of the 24 h first-passage
probability fitted on the training rows (same target). Subsets: all test rows, and the band where the first-passage
probability p_arith is in [1%, 30%].
Intervals (percentile 2.5 / 97.5), 200 draws each, paired across models (every model scored on the same draw):
  trader: whole test traders resampled, seed 0 -- exactly fit_models' draws, so y24 intervals for A / A+S+T / arith_cal
          match liquidation_hazard/results/scores.csv;
  day:    calendar days (UTC) of the episode start resampled, seed 1 (92 days, 2024-10-01 .. 2024-12-31) -- the
          convention of liquidation_policy/analyze.py, frozen_label and model_capacity.
Usage: python -B score.py -> results.json, scores.csv, paired.csv, fits.csv, importance.csv, tables.md
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from m128_common import BAND, FROZEN, HZ, TARGETS, W  # noqa: E402

DRAWS = 200
DAY = 86_400_000
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)
SETS = ['A', 'A+M', 'A+M placebo', 'A+M placebo (period x asset)', 'A+Mv', 'A+S+T', 'A+S+T+M', 'A+S+T+M placebo']
MODELS = ['hgb', 'logistic']

rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['decision_id', 'leg_id', 'period', 'trader', 'start_ms', 'w', 'p_arith', 'y24'])
fr = pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24', 'censored'])
rows = rows.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
te = rows[rows.period == 'test'].reset_index(drop=True)
n = len(te)
w = te.w.to_numpy()

preds = {}
for t in TARGETS:
    for m in MODELS:
        p = pd.read_parquet(f'{W}/preds_{t}_{m}.parquet')
        assert (p.decision_id.to_numpy() == te.decision_id.to_numpy()).all() and (p.leg_id.to_numpy() == te.leg_id.to_numpy()).all()
        for c in p.columns[2:]:
            preds[(t, 'logistic' if c == 'arith_cal' else m, c)] = p[c].to_numpy()

# ---------- multiplicities ----------
_, tcode = np.unique(te.trader.to_numpy(), return_inverse=True)
days = te.start_ms.to_numpy() // DAY
_, dcode = np.unique(days, return_inverse=True)
nt, nd = int(tcode.max() + 1), int(dcode.max() + 1)
brng = np.random.default_rng(0)                       # fit_models' generator and draw order
Ct = np.stack([np.bincount(brng.integers(0, nt, nt), minlength=nt) for _ in range(DRAWS)])
drng = np.random.default_rng(1)
Cd = np.stack([np.bincount(drng.integers(0, nd, nd), minlength=nd) for _ in range(DRAWS)])
MULT = np.vstack([np.ones((1, n)), Ct[:, tcode], Cd[:, dcode]]).astype(float)


def metrics(p, y, Wm):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    u, inv = np.unique(p, return_inverse=True)
    ll_i = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    br_i = (p - y) ** 2
    out = []
    for wr in Wm:
        pos = np.bincount(inv, wr * y, len(u))
        neg = np.bincount(inv, wr * (1 - y), len(u))
        below = np.cumsum(neg) - neg
        auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()) if pos.sum() > 0 and neg.sum() > 0 else np.nan
        out.append((auc, (wr * ll_i).sum() / wr.sum(), (wr * br_i).sum() / wr.sum()))
    return np.array(out)


def ci(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if len(v) else [np.nan, np.nan]


def summ(v):
    return dict(point=float(v[0]), ci_trader=ci(v[T_ROWS]), ci_day=ci(v[D_ROWS]))


p_arith = te.p_arith.to_numpy()
SUBSETS = dict(all=np.ones(n, bool), in_band=(p_arith >= BAND[0]) & (p_arith <= BAND[1]))
raw, score_rows, results = {}, [], dict(scores=[], paired=[])
for t in TARGETS:
    y_all = te[t].to_numpy(float)
    for sub, mask in SUBSETS.items():
        Wm = MULT[:, mask] * w[mask]
        y = y_all[mask]
        for key, p in preds.items():
            if key[0] == t:
                raw[(*key, sub)] = metrics(p[mask], y, Wm)
        cal = raw[(t, 'logistic', 'arith_cal', sub)]
        for key in [(t, 'logistic', 'arith_cal')] + [(t, m, s) for m in MODELS for s in SETS]:
            a = raw[(*key, sub)]
            sk = 1 - a[:, 2] / cal[:, 2]
            r = dict(target=t, model=key[1], features=key[2], subset=sub, test_rows=int(mask.sum()),
                     prevalence=float(np.average(y, weights=w[mask])), mean_pred=float(np.average(preds[key][mask], weights=w[mask])),
                     auroc=summ(a[:, 0]), logloss=summ(a[:, 1]), brier=summ(a[:, 2]), brier_skill_vs_arith_cal=summ(sk))
            results['scores'].append(r)

COMPARE = [('A+M', 'A', 'market block over position'),
           ('A+M', 'A+M placebo', 'true minus placebo market block (permuted within period)'),
           ('A+M placebo', 'A', 'placebo block over position (what a shuffled block of the same size does)'),
           ('A+M', 'A+M placebo (period x asset)', 'true minus placebo permuted within period x asset (secondary)'),
           ('A+Mv', 'A', 'volatility + activity families over position'),
           ('A+S+T+M', 'A+S+T', 'market block over the full A+S+T model'),
           ('A+S+T+M', 'A+S+T+M placebo', 'true minus placebo, full model'),
           ('A+S+T', 'A', 'state + trait over position (reference)')]
for t in TARGETS:
    for m in MODELS:
        for sub in SUBSETS:
            cal = raw[(t, 'logistic', 'arith_cal', sub)]
            for sa, sb, lab in COMPARE:
                A_, B_ = raw[(t, m, sa, sub)], raw[(t, m, sb, sub)]
                results['paired'].append(dict(target=t, model=m, subset=sub, comparison=f'{sa} - {sb}', meaning=lab,
                                              d_auroc=summ(A_[:, 0] - B_[:, 0]), d_logloss=summ(A_[:, 1] - B_[:, 1]),
                                              d_brier_skill=summ((B_[:, 2] - A_[:, 2]) / cal[:, 2])))


def flat(recs):
    out = []
    for r in recs:
        f = {}
        for k, v in r.items():
            if isinstance(v, dict):
                f[k] = v['point']
                f[f'{k}_trader_lo'], f[f'{k}_trader_hi'] = v['ci_trader']
                f[f'{k}_day_lo'], f[f'{k}_day_hi'] = v['ci_day']
            else:
                f[k] = v
        out.append(f)
    return pd.DataFrame(out)


scores_df, paired_df = flat(results['scores']), flat(results['paired'])
scores_df.to_csv(f'{HERE}/scores.csv', index=False)
paired_df.to_csv(f'{HERE}/paired.csv', index=False)
fits = pd.concat([pd.read_csv(f'{W}/fits_{t}_{m}.csv') for t in TARGETS for m in MODELS], ignore_index=True)
fits.to_csv(f'{HERE}/fits.csv', index=False)
imp = pd.concat([pd.read_csv(f'{W}/importance_{t}.csv') for t in TARGETS], ignore_index=True)
imp.to_csv(f'{HERE}/importance.csv', index=False)

# ---------- reproduction check against the paper's predictions ----------
pt = pd.read_parquet(f'{HZ}/work/preds_test.parquet')
assert (pt.decision_id.to_numpy() == te.decision_id.to_numpy()).all() and (pt.leg_id.to_numpy() == te.leg_id.to_numpy()).all()
repro = {}
for (t, m, s), col in [(('y24', 'logistic', 'arith_cal'), 'p_y24_arith_cal_logistic'), (('y24', 'hgb', 'A'), 'p_y24_A_hgb'),
                       (('y24', 'logistic', 'A'), 'p_y24_A_logistic'), (('y24', 'hgb', 'A+S+T'), 'p_y24_A+S+T_hgb'),
                       (('y24', 'logistic', 'A+S+T'), 'p_y24_A+S+T_logistic')]:
    repro[f'{t}|{m}|{s} vs {col}'] = float(np.max(np.abs(preds[(t, m, s)] - pt[col].to_numpy())))

meta = json.load(open(f'{W}/feature_meta.json'))
results['meta'] = dict(test_rows=n, test_traders=nt, test_days=nd, draws_each=DRAWS, band=list(BAND),
                       in_band_rows=int(SUBSETS['in_band'].sum()), frozen_censored_test_rows=int(te.censored.sum()),
                       prevalence={t: float(np.average(te[t], weights=w)) for t in TARGETS},
                       reproduction_max_abs_diff=repro, feature_checks={k: meta[k] for k in ['alignment_checks', 'pair_slots_identical',
                       'missing_share_at_decisions', 'missing_share_train', 'missing_share_test', 'distinct_decision_minutes', 'read_window']},
                       mv_columns=[c for f in ('Volatility and range', 'Activity and flow') for c in meta['families'][f]])
results['fits'] = fits.to_dict('records')
results['importance'] = imp.to_dict('records')
json.dump(results, open(f'{HERE}/results.json', 'w'), indent=1, default=float)

# ---------- markdown tables ----------
def cell(d, k=4, sgn=True):
    s = '+' if sgn else ''
    return (f'{d["point"]:{s}.{k}f} (trader {d["ci_trader"][0]:{s}.{k}f}, {d["ci_trader"][1]:{s}.{k}f}; '
            f'day {d["ci_day"][0]:{s}.{k}f}, {d["ci_day"][1]:{s}.{k}f})')


L = ['## Test scores', '', 'Brier skill is against arith_cal of the same target and subset. Intervals: 95% percentile, 200 trader draws and 200 calendar-day draws.', '',
     '| Target | Subset | Model | Inputs | Rows | Prevalence | Mean pred. | AUROC | Log loss | Brier skill vs arith_cal |', '|---|---|---|---|---|---|---|---|---|---|']
for r in results['scores']:
    L.append(f'| {r["target"]} | {r["subset"]} | {r["model"]} | {r["features"]} | {r["test_rows"]:,} | {r["prevalence"]:.4f} | {r["mean_pred"]:.4f} | '
             f'{cell(r["auroc"], 4, False)} | {cell(r["logloss"], 4, False)} | {cell(r["brier_skill_vs_arith_cal"], 4)} |')
L += ['', '## Paired differences (first minus second; log loss: negative = first is better; Brier skill difference in units of Brier(arith_cal))', '',
      '| Target | Model | Subset | Comparison | dAUROC | dLog loss | dBrier skill |', '|---|---|---|---|---|---|---|']
for r in results['paired']:
    L.append(f'| {r["target"]} | {r["model"]} | {r["subset"]} | {r["comparison"]} | {cell(r["d_auroc"])} | {cell(r["d_logloss"])} | {cell(r["d_brier_skill"])} |')
L += ['', '## Fits (choices made on the held-out training traders)', '', '| Target | Model | Inputs | Columns | HGB iterations | Logistic C | Validation log loss |', '|---|---|---|---|---|---|---|']
for _, r in fits.iterrows():
    L.append(f'| {r.target} | {r.model} | {r.features} | {r.n_features} | {"" if pd.isna(r.iterations) else int(r.iterations)} | '
             f'{"" if pd.isna(r.C) else r.C} | {r.val_logloss:.5f} |')
L += ['', '## Family permutation importance, HGB A+M, test rows (increase in weighted log loss; 5 permutations)', '',
      '| Target | Group | Columns | Increase | SD |', '|---|---|---|---|---|']
for _, r in imp.iterrows():
    L.append(f'| {r.target} | {r.group} | {r.n_columns} | {r.logloss_increase:+.5f} | {r.sd:.5f} |')
L += ['', '## Reproduction of the paper models (max abs difference of test predictions)', '']
L += [f'- {k}: {v:.2e}' for k, v in repro.items()]
open(f'{HERE}/tables.md', 'w').write('\n'.join(L) + '\n')
print('\n'.join(L))
