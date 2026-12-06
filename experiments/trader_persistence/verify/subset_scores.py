"""Verifier: re-score the builder's saved test predictions with sklearn's weighted AUROC, and on subsets the
builder did not report: test episodes with >= 3 earlier development episodes (where running rates and the
previous episode differ), and non-dust episodes (peak position > $10).
Usage: python -B verify/subset_scores.py DATA_DIR RESULTS_DIR [TAG]"""
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, brier_score_loss

D, R = sys.argv[1], sys.argv[2]
TAG = sys.argv[3] if len(sys.argv) > 3 else ''
d = pd.read_parquet(f'{D}/panel.parquet').sort_values(['trader', 'episode']).reset_index(drop=True)
P = np.load(f'{R}/p3_preds{TAG}.npy', allow_pickle=True).item()
te = P['test_rows']
x = d.iloc[te].reset_index(drop=True)


def cap(tr):
    s = pd.Series(np.asarray(tr))
    return np.minimum(1.0, 10.0 / s.map(s.value_counts()).to_numpy())


w_all = cap(x.trader)
subsets = {'all': np.ones(len(x), bool), 'with_history': x.n_prev_dev.to_numpy() > 0,
           'n_prev_dev==1': x.n_prev_dev.to_numpy() == 1, 'n_prev_dev>=3': x.n_prev_dev.to_numpy() >= 3,
           'non_dust': x.peak_book_usd.to_numpy() > 10,
           'non_dust_with_history': (x.peak_book_usd.to_numpy() > 10) & (x.n_prev_dev.to_numpy() > 0)}
y = {'reached': x.reached.astype(float).to_numpy(), 'liq': x.liq.astype(float).to_numpy(),
     'big_loss': x.big_loss.astype(float).to_numpy()}
u, code = np.unique(x.trader, return_inverse=True)
rng = np.random.default_rng(17)
K = np.stack([np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u))[code] for _ in range(200)])
rows = []
for tname in y:
    for model in ('logistic', 'hgb'):
        for sname, m in subsets.items():
            yy, ww = y[tname][m], w_all[m]
            r = dict(target=tname, model=model, subset=sname, n=int(m.sum()), prevalence=float(np.average(yy, weights=ww)))
            pr = {s: P['preds'][(tname, s, model)][m] for s in ('S0', 'S0H', 'S1', 'S1L', 'S1T', 'S1H')}
            for s, p in pr.items():
                r[f'auc_{s}'] = roc_auc_score(yy, p, sample_weight=ww)
            for a, b in (('S0H', 'S0'), ('S1H', 'S1L'), ('S1T', 'S1')):
                pt = r[f'auc_{a}'] - r[f'auc_{b}']
                bs = []
                for k in K:
                    kk = k[m] * ww
                    bs.append(roc_auc_score(yy, pr[a], sample_weight=kk) - roc_auc_score(yy, pr[b], sample_weight=kk))
                lo, hi = np.percentile(bs, [2.5, 97.5])
                r[f'd_{a}-{b}'] = f'{pt:+.4f} [{lo:+.4f}, {hi:+.4f}]'
                r[f'bss_{a}-{b}'] = 1 - brier_score_loss(yy, pr[a], sample_weight=ww) / brier_score_loss(yy, pr[b], sample_weight=ww)
            rows.append(r)
            print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}, flush=True)
pd.DataFrame(rows).to_csv(f'{R}/verify_subset_scores{TAG}.csv', index=False)
