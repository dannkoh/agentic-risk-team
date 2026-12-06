"""Score the market-feature fits at every training-data size on the same test quarter.

Metrics, weighted by the paper's w: AUROC, log loss, Brier; Brier skill = 1 - Brier(model) / Brier(arith_cal) of the
same target, scale and subset. Subsets: all test rows, and the band where the barrier probability p_arith is in
[1%, 30%]. Intervals (percentile 2.5 / 97.5), 200 draws each, paired across models and scales (every model at every
scale is scored on the same draw): whole test traders (seed 0, fit_models' draws) and calendar days of the episode
start (seed 1), as in market128/score.py.

Comparisons within a scale: A+S+T+M - A+S+T (what the market block adds), A+S+T+M placebo - A+S+T (what a shuffled
block of the same size adds) and A+S+T+M - A+S+T+M placebo (the market information itself). Across scales: the change
in each of these from 1x to 2x and to 5x, as a difference of paired differences on the same draws.
Usage: python -B score.py --scales 1 2 5 -> $MKT_RESULTS/{scores.csv, paired.csv, scale_change.csv, fits.csv,
       importance.csv, results.json, tables.md}
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mcommon import BAND, FROZEN_ALL, HZ_WORK, MKT_WORK, SETS, TARGETS  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--scales', nargs='+', type=float, required=True)
ap.add_argument('--smoke', action='store_true')
a = ap.parse_args()
SCALES = a.scales
SFX = '_smoke' if a.smoke else ''
R = os.environ['MKT_RESULTS']
os.makedirs(R, exist_ok=True)
DRAWS = 200
DAY = 86_400_000
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)
MODELS = ['hgb', 'logistic']
sc = lambda s: f'{s:g}x'

rows = pd.read_parquet(f'{HZ_WORK}/rows.parquet', columns=['decision_id', 'leg_id', 'period', 'trader', 'start_ms', 'w', 'p_arith', 'y24'])
fr = pd.read_parquet(f'{FROZEN_ALL}/frozen_labels.parquet', columns=['decision_id', 'leg_id', 'y_frozen24', 'censored'])
te = rows[rows.period == 'test'].merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1').reset_index(drop=True)

preds = {}
for s in SCALES:
    for t in TARGETS:
        for m in MODELS:
            p = pd.read_parquet(f'{MKT_WORK}/preds_{t}_{m}_scale{s:g}{SFX}.parquet')
            if a.smoke and s == SCALES[0] and t == TARGETS[0] and m == MODELS[0]:
                te = te.set_index(['decision_id', 'leg_id']).loc[pd.MultiIndex.from_frame(p[['decision_id', 'leg_id']])].reset_index()
            assert (p.decision_id.to_numpy() == te.decision_id.to_numpy()).all() and (p.leg_id.to_numpy() == te.leg_id.to_numpy()).all()
            for c in p.columns[2:]:
                preds[(s, t, 'logistic' if c == 'arith_cal' else m, c)] = p[c].to_numpy()
n = len(te)
w = te.w.to_numpy()

_, tcode = np.unique(te.trader.to_numpy(), return_inverse=True)
_, dcode = np.unique(te.start_ms.to_numpy() // DAY, return_inverse=True)
nt, nd = int(tcode.max() + 1), int(dcode.max() + 1)
brng = np.random.default_rng(0)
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
raw, results = {}, dict(scores=[], paired=[], scale_change=[])
for t in TARGETS:
    y_all = te[t].to_numpy(float)
    for sub, mask in SUBSETS.items():
        Wm = MULT[:, mask] * w[mask]
        y = y_all[mask]
        for key, p in preds.items():
            if key[1] == t:
                raw[(*key, sub)] = metrics(p[mask], y, Wm)
        for s in SCALES:
            cal = raw[(s, t, 'logistic', 'arith_cal', sub)]
            for key in [(s, t, 'logistic', 'arith_cal')] + [(s, t, m, x) for m in MODELS for x in SETS]:
                r_ = raw[(*key, sub)]
                results['scores'].append(dict(scale=s, target=t, model=key[2], features=key[3], subset=sub, test_rows=int(mask.sum()),
                                              prevalence=float(np.average(y, weights=w[mask])),
                                              mean_pred=float(np.average(preds[key][mask], weights=w[mask])),
                                              auroc=summ(r_[:, 0]), logloss=summ(r_[:, 1]), brier=summ(r_[:, 2]),
                                              brier_skill_vs_arith_cal=summ(1 - r_[:, 2] / cal[:, 2])))

COMPARE = [('A+S+T+M', 'A+S+T', 'market block over the full model'),
           ('A+S+T+M placebo', 'A+S+T', 'shuffled block over the full model'),
           ('A+S+T+M', 'A+S+T+M placebo', 'market information: true minus shuffled block')]


def diff(s, t, m, sa, sb, sub):
    A_, B_ = raw[(s, t, m, sa, sub)], raw[(s, t, m, sb, sub)]
    cal = raw[(s, t, 'logistic', 'arith_cal', sub)]
    return A_[:, 0] - B_[:, 0], A_[:, 1] - B_[:, 1], (B_[:, 2] - A_[:, 2]) / cal[:, 2]


for t in TARGETS:
    for m in MODELS:
        for sub in SUBSETS:
            for sa, sb, lab in COMPARE:
                D = {s: diff(s, t, m, sa, sb, sub) for s in SCALES}
                for s in SCALES:
                    results['paired'].append(dict(scale=s, target=t, model=m, subset=sub, comparison=f'{sa} - {sb}', meaning=lab,
                                                  d_auroc=summ(D[s][0]), d_logloss=summ(D[s][1]), d_brier_skill=summ(D[s][2])))
                for s in SCALES[1:]:
                    s0 = SCALES[0]
                    results['scale_change'].append(dict(scale=s, versus=s0, target=t, model=m, subset=sub, comparison=f'{sa} - {sb}',
                                                        meaning=f'change in "{lab}" from {sc(s0)} to {sc(s)}',
                                                        dd_auroc=summ(D[s][0] - D[s0][0]), dd_logloss=summ(D[s][1] - D[s0][1]),
                                                        dd_brier_skill=summ(D[s][2] - D[s0][2])))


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


flat(results['scores']).to_csv(f'{R}/scores.csv', index=False)
flat(results['paired']).to_csv(f'{R}/paired.csv', index=False)
flat(results['scale_change']).to_csv(f'{R}/scale_change.csv', index=False)
fits = pd.concat([pd.read_csv(f'{MKT_WORK}/fits_{t}_{m}_scale{s:g}{SFX}.csv') for s in SCALES for t in TARGETS for m in MODELS], ignore_index=True)
fits.to_csv(f'{R}/fits.csv', index=False)
imp = pd.concat([pd.read_csv(f'{MKT_WORK}/importance_{t}_scale{s:g}{SFX}.csv') for s in SCALES for t in TARGETS], ignore_index=True)
imp.to_csv(f'{R}/importance.csv', index=False)

# ---------- reproduction: our A+S+T and arith_cal y24 fits against the data-scale run's own predictions ----------
repro = {}
if not a.smoke:
    for s in SCALES:
        pt = pd.read_parquet(f'{HZ_WORK}/preds_test_scale{s:g}.parquet')
        assert (pt.decision_id.to_numpy() == te.decision_id.to_numpy()).all()
        for (m, x), col in [(('logistic', 'arith_cal'), 'p_y24_arith_cal_logistic'), (('hgb', 'A+S+T'), 'p_y24_A+S+T_hgb'),
                            (('logistic', 'A+S+T'), 'p_y24_A+S+T_logistic')]:
            repro[f'{sc(s)} y24|{m}|{x} vs {col}'] = float(np.max(np.abs(preds[(s, 'y24', m, x)] - pt[col].to_numpy())))

meta = json.load(open(f'{MKT_WORK}/feature_meta.json'))
results['meta'] = dict(scales=SCALES, test_rows=n, test_traders=nt, test_days=nd, draws_each=DRAWS, band=list(BAND),
                       in_band_rows=int(SUBSETS['in_band'].sum()), frozen_censored_test_rows=int(te.censored.sum()),
                       prevalence={t: float(np.average(te[t], weights=w)) for t in TARGETS}, reproduction_max_abs_diff=repro,
                       feature_checks={k: meta[k] for k in ['alignment_checks', 'pair_slots_identical', 'missing_share_train',
                                                            'missing_share_test', 'distinct_decision_minutes', 'read_window']})
results['fits'] = fits.to_dict('records')
results['importance'] = imp.to_dict('records')
json.dump(results, open(f'{R}/results.json', 'w'), indent=1, default=float)


# ---------- markdown ----------
def cell(d, k=4, sgn=True, day=True):
    s = '+' if sgn else ''
    out = f'{d["point"]:{s}.{k}f} [{d["ci_trader"][0]:{s}.{k}f}, {d["ci_trader"][1]:{s}.{k}f}]'
    return out + (f' d[{d["ci_day"][0]:{s}.{k}f}, {d["ci_day"][1]:{s}.{k}f}]' if day else '')


S = {(r['scale'], r['target'], r['model'], r['features'], r['subset']): r for r in results['scores']}
P = {(r['scale'], r['target'], r['model'], r['subset'], r['comparison']): r for r in results['paired']}
TN = {'y24': 'liquidated within 24 h as traded (y24)', 'y_frozen24': 'fixed-position label (y_frozen24)'}
L = ['# The 128 market features at 1x, 2x and 5x training data', '',
     f'Test: {n:,} October-December 2024 decisions, {nt:,} traders, {nd} days; in-band rows (barrier probability 1-30%): '
     f'{int(SUBSETS["in_band"].sum()):,}. Intervals: 95% percentile, 200 whole-trader draws in brackets and 200 calendar-day '
     'draws after "d". Log loss: negative = the first model is better. Brier skill difference in % of Brier(arith_cal).', '']
for t in TARGETS:
    for m in MODELS:
        for sub in SUBSETS:
            L += [f'## {TN[t]}, {"trees" if m == "hgb" else "logistic"}, {"all test rows" if sub == "all" else "in-band rows"}', '',
                  '| Size | AUROC A+S+T | +M | +M shuffled | dAUROC +M over A+S+T | dAUROC true - shuffled | dLog loss true - shuffled | dBrier skill true - shuffled (%) |',
                  '|---|---|---|---|---|---|---|---|']
            for s in SCALES:
                mt = P[(s, t, m, sub, 'A+S+T+M - A+S+T+M placebo')]
                mb = P[(s, t, m, sub, 'A+S+T+M - A+S+T')]
                bs = {k: dict(v, point=100 * v['point'], ci_trader=[100 * x for x in v['ci_trader']], ci_day=[100 * x for x in v['ci_day']])
                      for k, v in [('x', mt['d_brier_skill'])]}['x']
                L.append(f'| {sc(s)} | {S[(s, t, m, "A+S+T", sub)]["auroc"]["point"]:.4f} | {S[(s, t, m, "A+S+T+M", sub)]["auroc"]["point"]:.4f} | '
                         f'{S[(s, t, m, "A+S+T+M placebo", sub)]["auroc"]["point"]:.4f} | {cell(mb["d_auroc"], day=False)} | '
                         f'{cell(mt["d_auroc"])} | {cell(mt["d_logloss"])} | {cell(bs, 1)} |')
            L.append('')

L += ['## Does the market information grow with the data? Change in "true minus shuffled" from 1x', '',
      '| Target | Model | Subset | Size | ddAUROC | ddLog loss | ddBrier skill (%) |', '|---|---|---|---|---|---|---|']
for r in results['scale_change']:
    if r['comparison'] == 'A+S+T+M - A+S+T+M placebo':
        b = r['dd_brier_skill']
        b = dict(b, point=100 * b['point'], ci_trader=[100 * x for x in b['ci_trader']], ci_day=[100 * x for x in b['ci_day']])
        L.append(f'| {r["target"]} | {r["model"]} | {r["subset"]} | {sc(r["scale"])} vs {sc(r["versus"])} | {cell(r["dd_auroc"])} | '
                 f'{cell(r["dd_logloss"])} | {cell(b, 1)} |')

L += ['', '## All scores', '', '| Size | Target | Subset | Model | Inputs | Prevalence | Mean pred. | AUROC | Log loss | Brier skill vs arith_cal |',
      '|---|---|---|---|---|---|---|---|---|---|']
for r in results['scores']:
    L.append(f'| {sc(r["scale"])} | {r["target"]} | {r["subset"]} | {r["model"]} | {r["features"]} | {r["prevalence"]:.4f} | {r["mean_pred"]:.4f} | '
             f'{cell(r["auroc"], 4, False)} | {cell(r["logloss"], 4, False)} | {cell(r["brier_skill_vs_arith_cal"], 4)} |')
L += ['', '## Fits (choices made on the held-out training traders)', '',
      '| Size | Target | Model | Inputs | Columns | HGB iterations | Logistic C | Validation log loss | Seconds |', '|---|---|---|---|---|---|---|---|---|']
for _, r in fits.iterrows():
    L.append(f'| {sc(r.scale)} | {r.target} | {r.model} | {r.features} | {r.n_features} | {"" if pd.isna(r.iterations) else int(r.iterations)} | '
             f'{"" if pd.isna(r.C) else r.C} | {r.val_logloss:.5f} | {r.seconds:.0f} |')
L += ['', '## Group permutation importance, trees A+S+T+M, test rows (increase in weighted log loss; 5 permutations)', '',
      '| Size | Target | Group | Columns | Increase | SD |', '|---|---|---|---|---|---|']
for _, r in imp.iterrows():
    L.append(f'| {sc(r.scale)} | {r.target} | {r.group} | {r.n_columns} | {r.logloss_increase:+.5f} | {r.sd:.5f} |')
if repro:
    L += ['', '## Reproduction of the data-scale run (max abs difference of test predictions)', '']
    L += [f'- {k}: {v:.2e}' for k, v in repro.items()]
open(f'{R}/tables.md', 'w').write('\n'.join(L) + '\n')
print('\n'.join(L[:80]))
