"""Verifier: where does the market block's test gain sit? Test rows grouped by how many training-quarter rows were
decided on the same UTC calendar day (training episodes that run into Q4). Weighted log loss and AUROC differences per
group, for the builder's fits (all training rows) and the verifier's label-window fits (training rows whose 24 h label
window reaches Q4 dropped). Point estimates. Writes verify/v_overlap.csv.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import os

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

HZ = REPO_ROOT + '/experiments/liquidation_hazard'
FROZEN = REPO_ROOT + '/experiments/midterm_followups/frozen_label/work/frozen_labels.parquet'
V = os.path.dirname(os.path.abspath(__file__))
M128 = os.path.dirname(V)
rows = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['decision_id', 'leg_id', 'period', 't_src', 'w', 'y24'])
rows = rows.merge(pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24']), on=['decision_id', 'leg_id'], validate='1:1')
day = rows.t_src // 86_400_000
tr_days = day[rows.period == 'train'].value_counts()
te = rows[rows.period == 'test'].reset_index(drop=True)
n_same = day[rows.period == 'test'].map(tr_days).fillna(0).to_numpy()
grp = pd.cut(n_same, [-1, 0, 20, 100, 1e9], labels=['0', '1-20', '21-100', '>100']).astype(str)
w = te.w.to_numpy()


def ll(y, p, ww):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(ww * (y * np.log(p) + (1 - y) * np.log(1 - p))).sum() / ww.sum())


out = []
for t in ['y24', 'y_frozen24']:
    y = te[t].to_numpy(float)
    B = pd.read_parquet(f'{M128}/work/preds_{t}_hgb.parquet')
    Wd = pd.read_parquet(f'{V}/work/vpreds_window_{t}.parquet')
    srcs = {'builder (all training rows)': (B['A+M'], B['A'], B['A+M placebo']),
            'label-window embargo': (Wd['hgb A+M'], Wd['hgb A'], Wd['hgb A+M placebo s11'])}
    for g in ['0', '1-20', '21-100', '>100', 'all']:
        m = np.ones(len(te), bool) if g == 'all' else (grp == g)
        for s, (am, a, pl) in srcs.items():
            am, a, pl = am.to_numpy()[m], a.to_numpy()[m], pl.to_numpy()[m]
            out.append(dict(target=t, same_day_training_rows=g, fit=s, test_rows=int(m.sum()),
                            first_day=str(pd.to_datetime(te.t_src[m].min(), unit='ms').date()),
                            last_day=str(pd.to_datetime(te.t_src[m].max(), unit='ms').date()),
                            prevalence=float(np.average(y[m], weights=w[m])),
                            dll_AM_minus_A=ll(y[m], am, w[m]) - ll(y[m], a, w[m]),
                            dll_AM_minus_placebo=ll(y[m], am, w[m]) - ll(y[m], pl, w[m]),
                            dauc_AM_minus_A=roc_auc_score(y[m], am, sample_weight=w[m]) - roc_auc_score(y[m], a, sample_weight=w[m]),
                            dauc_AM_minus_placebo=roc_auc_score(y[m], am, sample_weight=w[m]) - roc_auc_score(y[m], pl, sample_weight=w[m])))
d = pd.DataFrame(out)
d.to_csv(f'{V}/v_overlap.csv', index=False)
pd.set_option('display.width', 250)
print(d.round(4).to_string())
print('training rows by Q4 month:', rows[(rows.period == 'train') & (rows.t_src >= 1727740800000)].t_src.pipe(
    lambda s: pd.to_datetime(s, unit='ms').dt.to_period('M').value_counts().sort_index()).to_dict())
