"""Paired capture differences against the distance/sigma ranking (the arithmetic score's ranking), from the saved
test predictions; same whole-trader bootstrap draws as fit_models.py (test traders coded by np.unique, seed 0).
Writes results/capture_vs_distance.csv."""
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
pt = pd.read_parquet(f'{HERE}/work/preds_test.parquet')
rows = pd.read_parquet(f'{HERE}/work/rows.parquet', columns=['period', 'trader', 'order_notional', 'y24', 'y_ep', 'liq_coll'])
rows = rows[rows.period == 'test']
assert len(rows) == len(pt)
trader = rows.trader.to_numpy()
uniq, code = np.unique(trader, return_inverse=True)
nt = len(uniq)
brng = np.random.default_rng(0)
counts = np.vstack([np.ones(nt), np.stack([np.bincount(brng.integers(0, nt, nt), minlength=nt) for _ in range(200)])]).astype(float)
w = pt.w.to_numpy()
y24, yep, liq = pt.y24.to_numpy(), pt.y_ep.to_numpy(), rows.liq_coll.to_numpy() * (pt.y_ep.to_numpy() > 0)
notional = rows.order_notional.to_numpy()
BUDGETS = (0.05, 0.10, 0.20)
jit = np.random.default_rng(7).random(len(pt)) * 1e-9
SC = {'hgb A+S+T': pt['p_y24_A+S+T_hgb'].to_numpy(), 'hgb A': pt['p_y24_A_hgb'].to_numpy(), 'logistic A+S+T': pt['p_y24_A+S+T_logistic'].to_numpy(),
      'leverage S/C (highest first)': pt.lev.to_numpy(), 'distance/sigma (closest first)': -pt.dist_sigma.to_numpy()}


def capture(score, by_notional, chunk=40):
    o = np.argsort(-(score + jit), kind='stable')
    unit = (notional if by_notional else np.ones(len(o)))[o]
    vals = np.vstack([y24[o], yep[o], liq[o]])
    out = np.zeros((len(counts), len(BUDGETS), 3))
    for s in range(0, len(counts), chunk):
        Wd = counts[s:s + chunk][:, code[o]] * w[o]
        cum = np.cumsum(Wd * unit, axis=1)
        tot = cum[:, -1:]
        for bi, b in enumerate(BUDGETS):
            cut = np.argmax(cum >= b * tot, axis=1)
            for vi in range(3):
                cv = np.cumsum(Wd * vals[vi], axis=1)
                out[s:s + chunk, bi, vi] = cv[np.arange(len(cut)), cut] / cv[:, -1]
    return out


ci = lambda d: (float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5)))
res = []
for by_notional in (False, True):
    arr = {k: capture(v, by_notional) for k, v in SC.items()}
    ref = arr['distance/sigma (closest first)']
    for name in ['hgb A+S+T', 'hgb A', 'logistic A+S+T', 'leverage S/C (highest first)']:
        d = arr[name] - ref
        for bi, b in enumerate(BUDGETS):
            r = dict(budget_on='notional' if by_notional else 'decisions', budget=b, score=name, reference='distance/sigma (closest first)')
            for vi, vn in enumerate(['y24_captured', 'y_ep_captured', 'liq_coll_captured']):
                r[f'd_{vn}'] = float(d[0, bi, vi])
                r[f'd_{vn}_lo'], r[f'd_{vn}_hi'] = ci(d[1:, bi, vi])
            res.append(r)
df = pd.DataFrame(res)
df.to_csv(f'{HERE}/results/capture_vs_distance.csv', index=False)
for _, r in df.iterrows():
    print(f"{r.budget_on:9s} {r.budget:.0%} {r.score:30s} d y24 {r.d_y24_captured:+.3f} [{r.d_y24_captured_lo:+.3f}, {r.d_y24_captured_hi:+.3f}]  "
          f"d y_ep {r.d_y_ep_captured:+.3f} [{r.d_y_ep_captured_lo:+.3f}, {r.d_y_ep_captured_hi:+.3f}]  d liq coll {r.d_liq_coll_captured:+.3f} [{r.d_liq_coll_captured_lo:+.3f}, {r.d_liq_coll_captured_hi:+.3f}]")
