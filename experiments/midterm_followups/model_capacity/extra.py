"""Small additions to score.py for the write-up (reads work/ predictions only; no refits).

1. Leaf-size contrasts in the validation-to-test change: for HGB leaf L against leaf 100 and against the logistic,
   (test difference) - (validation difference) for AUROC, log loss and Brier, on the same bootstrap draws as score.py
   (test: traders seed 0 / days seed 1; validation: traders seed 2 / days seed 3; 200 each; the wider interval).
2. Selection optimism of the validation log loss: the iteration count is the argmin of the validation curve, so the
   reported validation loss is a minimum. Report the curve's spread within +-25 / +-50 iterations of the chosen count.
3. Calendar span of the training, validation and test rows.
Usage: python -B extra.py [capN]   (writes extra{TAG}.json beside score.py's outputs)
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
W = f'{HERE}/work'
TAG = ''.join(f'_{a}' for a in sys.argv[1:] if a.startswith('cap'))
DRAWS, DAY = 200, 86_400_000
HGBS = ['hgb_leaf100', 'hgb_leaf500', 'hgb_leaf5690']
MODELS = ['logistic'] + HGBS
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)


def draws(trader, start_ms, seed_t, seed_d):   # identical to score.draws
    _, tcode = np.unique(trader, return_inverse=True)
    _, dcode = np.unique(start_ms // DAY, return_inverse=True)
    nt, nd = tcode.max() + 1, dcode.max() + 1
    rt, rd = np.random.default_rng(seed_t), np.random.default_rng(seed_d)
    Ct = np.stack([np.bincount(rt.integers(0, nt, nt), minlength=nt) for _ in range(DRAWS)])
    Cd = np.stack([np.bincount(rd.integers(0, nd, nd), minlength=nd) for _ in range(DRAWS)])
    return np.vstack([np.ones((1, len(trader))), Ct[:, tcode], Cd[:, dcode]]).astype(float)


def metrics(p, y, Wm):   # identical to score.metrics
    p = np.clip(p, 1e-6, 1 - 1e-6)
    u, inv = np.unique(p, return_inverse=True)
    ll_i = -(y * np.log(p) + (1 - y) * np.log(1 - p))
    br_i = (p - y) ** 2
    out = []
    for w in Wm:
        pos = np.bincount(inv, w * y, len(u))
        neg = np.bincount(inv, w * (1 - y), len(u))
        below = np.cumsum(neg) - neg
        auc = (pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum())
        out.append((auc, (w * ll_i).sum() / w.sum(), (w * br_i).sum() / w.sum()))
    return np.array(out)


def summ(v):
    def ci(x):
        return [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))]
    t, d = ci(v[T_ROWS]), ci(v[D_ROWS])
    wider, which = (d, 'day') if (d[1] - d[0]) > (t[1] - t[0]) else (t, 'trader')
    return dict(point=float(v[0]), ci=wider, wider=which, ci_trader=t, ci_day=d)


te = pd.read_parquet(f'{W}/preds_test{TAG}.parquet')
va = pd.read_parquet(f'{W}/preds_val{TAG}.parquet')
Wte = draws(te.trader.to_numpy(), te.start_ms.to_numpy(), 0, 1) * te.w.to_numpy()
Wva = draws(va.trader.to_numpy(), va.start_ms.to_numpy(), 2, 3) * va.w.to_numpy()
S_te = {k: metrics(te[f'p_{k}'].to_numpy(), te.y24.to_numpy(float), Wte) for k in MODELS}
S_va = {k: metrics(va[f'p_{k}'].to_numpy(), va.y24.to_numpy(float), Wva) for k in MODELS}

out = dict(tag=TAG or 'cap600', contrasts={}, selection_optimism={}, spans={})
for a, b in [(h, 'hgb_leaf100') for h in HGBS[1:]] + [(h, 'logistic') for h in HGBS]:
    r = {}
    for j, mt in enumerate(('auroc', 'logloss', 'brier')):
        dv = S_va[a][:, j] - S_va[b][:, j]
        dt = S_te[a][:, j] - S_te[b][:, j]
        r[mt] = dict(val_diff=summ(dv), test_diff=summ(dt), test_minus_val=summ(dt - dv))
    out['contrasts'][f'{a} - {b}'] = r

for h in HGBS:
    c = pd.read_csv(f'{W}/val_curve_{h}{TAG}.csv')
    it = int(c.val_logloss.idxmin()) + 1
    it = max(it, 10)
    v = c.val_logloss.to_numpy()
    rr = dict(chosen_iteration=it, val_logloss_at_choice=float(v[it - 1]))
    for k in (25, 50, 100):
        lo, hi = max(it - 1 - k, 0), min(it - 1 + k, len(v) - 1)
        rr[f'max_minus_min_within_pm{k}'] = float(v[lo:hi + 1].max() - v[it - 1])
    rr['val_logloss_at_last_iteration'] = float(v[-1])
    rr['val_logloss_at_100'] = float(v[99]) if len(v) >= 100 else None
    out['selection_optimism'][h] = rr

rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['period', 'start_ms'])
for per in ('train', 'test'):
    s = rows.start_ms[rows.period == per]
    out['spans'][per] = [str(pd.to_datetime(s.min(), unit='ms')), str(pd.to_datetime(s.max(), unit='ms'))]
out['spans']['validation'] = [str(pd.to_datetime(va.start_ms.min(), unit='ms')), str(pd.to_datetime(va.start_ms.max(), unit='ms'))]
out['spans']['test_preds'] = [str(pd.to_datetime(te.start_ms.min(), unit='ms')), str(pd.to_datetime(te.start_ms.max(), unit='ms'))]
json.dump(out, open(f'{HERE}/extra{TAG}.json', 'w'), indent=1)
for k, r in out['contrasts'].items():
    print(k, {mt: (round(x['val_diff']['point'], 5), round(x['test_diff']['point'], 5), round(x['test_minus_val']['point'], 5),
                   [round(z, 5) for z in x['test_minus_val']['ci']]) for mt, x in r.items()})
print(json.dumps(out['selection_optimism'], indent=1))
print(out['spans'])
