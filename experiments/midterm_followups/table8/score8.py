"""Table 8, tasks 2 and 3 (model side): the retrained models scored once on the development half-year (Jul-Dec 2024).

Every model was selected on the first half of 2024 (fit8.py, assemble8.py); this is the first time any of them sees the
development half-year. Three targets: y24 (liquidated within 24 hours as traded, the primary target), y_frozen24 (the
fixed-position label, the second target that separates price risk from the trader's behaviour) and y_half (the
half-loss label behind the half-loss gate). Subsets: all decisions, the uncertain band (barrier probability 1-30%),
decisions by traders with no earlier episode and by returning traders.

Weights: each trader counts at most ten decisions in the half-year (build_rows.py w). Intervals: 95% percentile
intervals from 200 draws of whole traders (seed 0) and 200 draws of calendar days (seed 1), paired for differences.
The A+S+T models at the m values that were not chosen are scored as well, labelled as such, to show what the
shrinkage did; they played no part in any choice.

Usage: python -B score8.py [smoke]  -> $T8_RESULTS/score/{tables.md, scores.csv, diffs.csv, selection.md, results.json}
"""
import json
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'data_scale'))
from tables import wmetrics  # noqa: E402

SMOKE = 'smoke' in sys.argv[1:]
TAG = '_smoke' if SMOKE else ''
W, RES = os.environ['T8_WORK'], os.environ['T8_RESULTS']
OUT = f'{RES}/score{TAG}'
os.makedirs(OUT, exist_ok=True)
DRAWS = 50 if SMOKE else 200
TARGETS = {'y24': 'liquidated within 24 h as traded', 'y_frozen24': 'fixed-position label', 'y_half': 'half-loss label'}
DAY = 86_400_000

d = pd.read_parquet(f'{W}/preds_dev{TAG}.parquet')
bundle = pickle.load(open(f'{W}/hz_final{TAG}/models_final.pkl', 'rb'))
M = bundle['shrink_m']
w = d.w.to_numpy(float)
tc, tr_u = pd.factorize(d.trader)
dc, d_u = pd.factorize(d.t_dec // DAY)
rng_t, rng_d = np.random.default_rng(0), np.random.default_rng(1)
WT = np.vstack([np.ones(len(tr_u))] + [np.bincount(rng_t.integers(0, len(tr_u), len(tr_u)), minlength=len(tr_u)) for _ in range(DRAWS)])[:, tc]
WD = np.vstack([np.ones(len(d_u))] + [np.bincount(rng_d.integers(0, len(d_u), len(d_u)), minlength=len(d_u)) for _ in range(DRAWS)])[:, dc]
SUBSETS = {'all': np.ones(len(d), bool), 'band': ((d.p_arith >= 0.01) & (d.p_arith <= 0.30)).to_numpy(),
           'new traders': (d.t_n_prev == 0).to_numpy(), 'returning traders': (d.t_n_prev > 0).to_numpy()}


def ci(v):
    return [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))]


def models_for(t):
    """(label, column, chosen) for every scored model of target t."""
    out = [('barrier probability, raw', None, True), ('barrier probability, recalibrated', f'p|{t}|arith_cal|m0|logistic', True)]
    for mod, mlabel in (('logistic', 'logistic'), ('hgb', 'trees')):
        for s in ('A', 'A+S'):
            out.append((f'{mlabel}, {s}', f'p|{t}|{s}|m0|{mod}', True))
        for c in sorted(x for x in d.columns if x.startswith(f'p|{t}|A+S+T|') and x.endswith(f'|{mod}')):
            m = int(c.split('|')[3][1:])
            out.append((f'{mlabel}, A+S+T' + (f' (m = {m}, chosen)' if m == M else f' (m = {m}, not chosen)'), c, m == M))
    return out


rows, diffs = [], []
for t, tlabel in TARGETS.items():
    y = d[t].to_numpy(float)
    for sub, mask in SUBSETS.items():
        if mask.sum() == 0:
            continue
        yy, ww = y[mask], w[mask]
        base = d[f'p|{t}|arith_cal|m0|logistic'].to_numpy()[mask]
        mb_t, mb_d = wmetrics(yy, base, WT[:, mask] * ww), wmetrics(yy, base, WD[:, mask] * ww)
        res = {}
        for label, col, chosen in models_for(t):
            p = (d.p_arith.to_numpy() if col is None else d[col].to_numpy())[mask]
            mt, md = wmetrics(yy, p, WT[:, mask] * ww), wmetrics(yy, p, WD[:, mask] * ww)
            res[label] = (mt, md)
            sk_t = 100 * (1 - mt[:, 2] / mb_t[:, 2])
            sk_d = 100 * (1 - md[:, 2] / mb_d[:, 2])
            rows.append(dict(target=t, subset=sub, model=label, chosen=chosen, decisions=int(mask.sum()),
                             prevalence=float(np.average(yy, weights=ww)), auroc=mt[0, 0], auroc_t=ci(mt[1:, 0]), auroc_d=ci(md[1:, 0]),
                             logloss=mt[0, 1], brier=mt[0, 2], brier_skill=sk_t[0], brier_skill_t=ci(sk_t[1:]), brier_skill_d=ci(sk_d[1:]),
                             logloss_skill=100 * (1 - mt[0, 1] / mb_t[0, 1])))
        pairs = [('trees, A+S+T (m = %d, chosen)' % M, 'logistic, A+S+T (m = %d, chosen)' % M),
                 ('trees, A+S+T (m = %d, chosen)' % M, 'logistic, A'),
                 ('logistic, A+S+T (m = %d, chosen)' % M, 'logistic, A')]
        if M != 0:
            pairs += [('trees, A+S+T (m = %d, chosen)' % M, 'trees, A+S+T (m = 0, not chosen)'),
                      ('logistic, A+S+T (m = %d, chosen)' % M, 'logistic, A+S+T (m = 0, not chosen)')]
        for a_, b_ in pairs:
            if a_ not in res or b_ not in res:
                continue
            for k, name in ((0, 'AUROC'), (1, 'log loss'), (2, 'Brier')):
                dt = res[a_][0][:, k] - res[b_][0][:, k]
                dd = res[a_][1][:, k] - res[b_][1][:, k]
                diffs.append(dict(target=t, subset=sub, first=a_, second=b_, measure=name, difference=dt[0], ci_traders=ci(dt[1:]),
                                  ci_days=ci(dd[1:])))

S, D = pd.DataFrame(rows), pd.DataFrame(diffs)
S.to_csv(f'{OUT}/scores.csv', index=False)
D.to_csv(f'{OUT}/diffs.csv', index=False)
f = lambda v: f'[{v[0]:.3f}, {v[1]:.3f}]'
f1 = lambda v: f'[{v[0]:+.1f}, {v[1]:+.1f}]'
md = [f'# Retrained liquidation models on the development half-year (Jul-Dec 2024), scored once\n',
      f'Trained on episodes from 2021 to June 2024 that ended (with their 24-hour outcome window) by 2024-07-01; settings '
      f'chosen on three forward-chained blocks of January-June 2024. History rates shrunk with m = {M}. '
      f'{len(d):,} decisions, {len(tr_u):,} traders, {len(d_u)} days. Intervals: 200 trader draws (t) and 200 day draws (d). '
      f'Brier skill: % reduction in Brier score from the recalibrated barrier probability.\n']
for t, tlabel in TARGETS.items():
    for sub in SUBSETS:
        x = S[(S.target == t) & (S.subset == sub)]
        if x.empty:
            continue
        md.append(f'\n## {tlabel} ({t}), {sub}: {x.decisions.iat[0]:,} decisions, rate {x.prevalence.iat[0]:.3f}\n')
        md.append('| Model | AUROC | t | d | Log loss | Brier | Brier skill (%) | t | d |\n|---|---|---|---|---|---|---|---|---|')
        for r in x.itertuples():
            md.append(f'| {r.model} | {r.auroc:.4f} | {f(r.auroc_t)} | {f(r.auroc_d)} | {r.logloss:.4f} | {r.brier:.4f} | '
                      f'{r.brier_skill:+.1f} | {f1(r.brier_skill_t)} | {f1(r.brier_skill_d)} |')
        y = D[(D.target == t) & (D.subset == sub)]
        if len(y):
            md.append('\n| First minus second | Measure | Difference | Traders | Days |\n|---|---|---|---|---|')
            for r in y.itertuples():
                md.append(f'| {r.first} minus {r.second} | {r.measure} | {r.difference:+.4f} | [{r.ci_traders[0]:+.4f}, {r.ci_traders[1]:+.4f}] | '
                          f'[{r.ci_days[0]:+.4f}, {r.ci_days[1]:+.4f}] |')
open(f'{OUT}/tables.md', 'w').write('\n'.join(md) + '\n')

sel = pd.read_csv(f'{W}/selection{TAG}.csv')
ms = ['# Selection on January-June 2024 (forward-chained blocks, purged)\n',
      '| Target | Model | Inputs | m | Chosen setting | Pooled block log loss |\n|---|---|---|---|---|---|']
for r in sel.itertuples():
    setting = r.config if isinstance(getattr(r, 'config', None), str) else f'C = {r.C}'
    if isinstance(getattr(r, 'config', None), str):
        setting += f', {int(r.iterations)} iterations'
    ms.append(f'| {r.target} | {r.model} | {r.inputs} | {r.m} | {setting} | {r.pooled_val_loss:.5f} |')
open(f'{OUT}/selection.md', 'w').write('\n'.join(ms) + '\n')
json.dump(dict(shrink_m=M, decisions=int(len(d)), traders=int(len(tr_u)), days=int(len(d_u)), scores=rows, diffs=diffs),
          open(f'{OUT}/results.json', 'w'), indent=1, default=float)
print('\n'.join(md[:40]))
