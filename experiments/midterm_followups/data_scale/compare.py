"""Compare the liquidation model fitted on 1x, 1.5x and 2x the July-September training rows (same test quarter).

Inputs: liquidation_hazard/fit_models.py run three times on the extended row file with scale=1, scale=1.5 and
scale=2, writing <results>/scores_scale*.csv, capture_scale*.csv, calibration_scale*.csv, placebo_scale*.csv,
importance_scale*.csv, fits_scale*.csv and <work>/preds_test_scale*.parquet, <work>/models_scale*.pkl.
Optionally the midterm's own results folder, shown as a reference column (its rows have trader histories that start
cold on 1 July 2024, so it is not the like-for-like baseline; scale=1 is).

Paired differences (1.5x - 1x and 2x - 1x) resample whole test traders, 200 draws, seed 0, the same draws for every
model and scale, so they include no fit noise: a refit with another seed or validation split moves the scores too
(the learning curve put that spread at about 0.001-0.003 AUROC).

Usage: python -B compare.py --work <hz work> --results <hz results> [--midterm <liquidation_hazard/results>] --out <dir>
Writes <out>/comparison.md and <out>/comparison.json.
"""
import argparse
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

SCALES = ('1', '1.5', '2')
TARGETS = ('y24', 'y_ep', 'y_half')
MODELS = [('arith_cal', 'logistic'), ('A', 'logistic'), ('A', 'hgb'), ('A+S', 'logistic'), ('A+S', 'hgb'),
          ('A+S+T', 'logistic'), ('A+S+T', 'hgb')]
BAND = (0.01, 0.30)
DRAWS = 200


def metrics(y, p, W):
    """Weighted AUROC, log loss, Brier for each weight row of W (point estimate first)."""
    p = np.clip(p, 1e-6, 1 - 1e-6)
    u, inv = np.unique(p, return_inverse=True)
    ll = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    br = (p - y) ** 2
    out = []
    for w in W:
        pos, neg = np.bincount(inv, w * y, len(u)), np.bincount(inv, w * (1 - y), len(u))
        below = np.cumsum(neg) - neg
        auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())
        out.append((auc, (w * ll).sum() / w.sum(), (w * br).sum() / w.sum()))
    return np.array(out)


def ci(d):
    return [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    ap.add_argument('--results', required=True)
    ap.add_argument('--midterm')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    W, R, out = Path(a.work), Path(a.results), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    preds = {s: pd.read_parquet(W / f'preds_test_scale{s}.parquet') for s in SCALES}
    ref = preds['1']
    for s in SCALES[1:]:
        assert (preds[s].decision_id.to_numpy() == ref.decision_id.to_numpy()).all() and \
               (preds[s].leg_id.to_numpy() == ref.leg_id.to_numpy()).all(), 'test rows differ between scales'
    info = {}
    for s in SCALES:
        m = pickle.load(open(W / f'models_scale{s}.pkl', 'rb'))
        info[s] = dict(train_rows=m['train_rows'], train_weight=m.get('train_weight'),
                       train_start=str(pd.Timestamp(m['train_start_ms'], unit='ms', tz='UTC').date()))

    w = ref.w.to_numpy()
    uniq, code = np.unique(ref.account.to_numpy(), return_inverse=True)
    rng = np.random.default_rng(0)
    counts = np.vstack([np.ones(len(uniq))] + [np.bincount(rng.integers(0, len(uniq), len(uniq)), minlength=len(uniq))
                                               for _ in range(DRAWS)]).astype(float)
    subsets = dict(all=np.ones(len(ref), bool), in_band=(ref.p_arith >= BAND[0]).to_numpy() & (ref.p_arith <= BAND[1]).to_numpy())

    score_rows, diff_rows = [], []
    for t in TARGETS:
        y = ref[t].to_numpy(float)
        for sub, mask in subsets.items():
            Wm = counts[:, code[mask]] * w[mask]
            for fs, mo in MODELS:
                col = f'p_{t}_{fs}_{mo}'
                arr = {s: metrics(y[mask], preds[s][col].to_numpy()[mask], Wm) for s in SCALES}
                for s in SCALES:
                    score_rows.append(dict(target=t, subset=sub, features=fs, model=mo, scale=s,
                                           auroc=float(arr[s][0, 0]), logloss=float(arr[s][0, 1]), brier=float(arr[s][0, 2]),
                                           auroc_ci=ci(arr[s][1:, 0])))
                for s in SCALES[1:]:
                    d = arr[s] - arr['1']
                    diff_rows.append(dict(target=t, subset=sub, features=fs, model=mo, comparison=f'{s}x - 1x',
                                          d_auroc=float(d[0, 0]), d_auroc_ci=ci(d[1:, 0]),
                                          d_logloss=float(d[0, 1]), d_logloss_ci=ci(d[1:, 1]),
                                          d_brier=float(d[0, 2]), d_brier_ci=ci(d[1:, 2])))
    scores, diffs = pd.DataFrame(score_rows), pd.DataFrame(diff_rows)

    def table(name):
        frames = []
        for s in SCALES:
            f = R / f'{name}_scale{s}.csv'
            if f.exists():
                frames.append(pd.read_csv(f).assign(scale=s))
        if a.midterm and (Path(a.midterm) / f'{name}.csv').exists():
            frames.append(pd.read_csv(Path(a.midterm) / f'{name}.csv').assign(scale='midterm'))
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    cap, cal, plc, imp, fits = (table(n) for n in ('capture', 'calibration', 'placebo', 'importance', 'fits'))
    mid = table('scores')
    mid = mid[mid.scale == 'midterm'] if len(mid) else mid

    f3 = lambda v: f'{v:.4f}'
    sg = lambda v, c: f'{v:+.4f} [{c[0]:+.4f}, {c[1]:+.4f}]'
    L = ['# Training data 1x, 1.5x and 2x: every midterm metric on the same test quarter', '',
         '| Scale | Training episodes start | Training rows | Training weight |', '|---|---|---:|---:|']
    for s in SCALES:
        L.append(f"| {s}x | {info[s]['train_start']} .. 2024-09-30 | {info[s]['train_rows']:,} | {info[s]['train_weight']:,.0f} |")
    L += ['', 'Test: episodes starting 2024-10-01 .. 2024-12-31, identical rows for every scale. Paired differences resample '
          'whole test traders (200 draws); they leave out refit noise of about 0.001-0.003 AUROC.', '']
    for t in TARGETS:
        for sub in subsets:
            L += [f'## {t}, {sub} test rows', '',
                  '| Features | Model | AUROC 1x | 1.5x | 2x | dAUROC 1.5x [CI] | dAUROC 2x [CI] | dLog loss 2x [CI] | dBrier 2x [CI] |' +
                  (' AUROC midterm |' if len(mid) else ''), '|---|---|---|---|---|---|---|---|---|' + ('---|' if len(mid) else '')]
            for fs, mo in MODELS:
                sc = scores[(scores.target == t) & (scores.subset == sub) & (scores.features == fs) & (scores.model == mo)].set_index('scale')
                d = diffs[(diffs.target == t) & (diffs.subset == sub) & (diffs.features == fs) & (diffs.model == mo)].set_index('comparison')
                d15, d2 = d.loc['1.5x - 1x'], d.loc['2x - 1x']
                row = (f'| {fs} | {mo} | {f3(sc.auroc["1"])} | {f3(sc.auroc["1.5"])} | {f3(sc.auroc["2"])} | {sg(d15.d_auroc, d15.d_auroc_ci)} | '
                       f'{sg(d2.d_auroc, d2.d_auroc_ci)} | {sg(d2.d_logloss, d2.d_logloss_ci)} | {sg(d2.d_brier, d2.d_brier_ci)} |')
                if len(mid):
                    m = mid[(mid.target == t) & (mid.subset == sub) & (mid.features == fs) & (mid.model == mo)]
                    row += f' {f3(m.auroc.iloc[0]) if len(m) else "-"} |'
                L.append(row)
            L.append('')
    if len(cap):
        L += ['## Static decision value: y24 decisions and liquidated collateral captured at each clipping budget', '',
              '| Budget on | Budget | Score | ' + ' | '.join(f'y24 {s}' for s in cap.scale.unique()) + ' | ' +
              ' | '.join(f'coll {s}' for s in cap.scale.unique()) + ' |', '|---|---|---|' + '---|' * (2 * cap.scale.nunique())]
        for (bo, b, sname), g in cap.groupby(['budget_on', 'budget', 'score'], sort=False):
            g = g.set_index('scale')
            L.append(f'| {bo} | {b:.0%} | {sname} | ' + ' | '.join(f'{g.y24_captured.get(s, np.nan):.1%}' for s in cap.scale.unique()) + ' | ' +
                     ' | '.join(f'{g.liq_coll_captured.get(s, np.nan):.1%}' for s in cap.scale.unique()) + ' |')
        L.append('')
    if len(cal):
        L += ['## Calibration (test rows)', '', '| Target | Features | Model | Scale | ECE | Slope | Intercept | Mean predicted | Base rate |',
              '|---|---|---|---|---|---|---|---|---|']
        for _, r in cal.sort_values(['target', 'features', 'model', 'scale']).iterrows():
            L.append(f'| {r.target} | {r.features} | {r.model} | {r.scale} | {r.ece:.4f} | {r.slope:.3f} | {r.intercept:+.3f} | {r.mean_pred:.4f} | {r.base_rate:.4f} |')
        L.append('')
    if len(plc):
        L += ['## Trader-history placebo (Brier skill of A+S+T over A+S)', '', '| Target | Model | Subset | Scale | True | Shuffled |', '|---|---|---|---|---|---|']
        for _, r in plc.sort_values(['target', 'model', 'subset', 'scale']).iterrows():
            L.append(f'| {r.target} | {r.model} | {r.subset} | {r.scale} | {r.brier_skill_true:+.2%} | {r.brier_skill_shuffled:+.2%} |')
        L.append('')
    if len(imp):
        g = imp[imp.level == 'group'].pivot_table(index=['target', 'name'], columns='scale', values='logloss_increase')
        L += ['## Grouped permutation importance (HGB A+S+T, increase in test log loss)', '', '```', g.to_string(float_format='%.5f'), '```', '']
    if len(fits):
        L += ['## Model selection', '', '```', fits.to_string(index=False), '```', '']
    (out / 'comparison.md').write_text('\n'.join(L))
    json.dump(dict(info=info, scores=score_rows, diffs=diff_rows), open(out / 'comparison.json', 'w'), indent=1)
    print('\n'.join(L[:60]))


if __name__ == '__main__':
    main()
