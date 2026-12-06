import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet',columns=['period','w','y24','p_arith','o_sl_before_liq','o_sl_live','protocol','o_sl_ratio','decision_id'])
p=pd.read_parquet(f'{E}/work/preds_test.parquet')
x0=logit(np.clip(r.p_arith.to_numpy(),1e-6,1-1e-6))
sb=r.o_sl_before_liq.fillna(0).to_numpy()
tr=(r.period=='train').to_numpy(); te=(r.period=='test').to_numpy()
y=r.y24.to_numpy(); w=r.w.to_numpy()
def fit(X):
    m=LogisticRegression(C=1e6,max_iter=2000).fit(X[tr],y[tr],sample_weight=w[tr]); return m.predict_proba(X[te])[:,1], m
yt,wt=y[te],w[te]
br=lambda q: np.sum(wt*(q-yt)**2)/wt.sum()
ref=p.p_y24_arith_cal_logistic.to_numpy()
q1,m1=fit(np.column_stack([x0]))
q2,m2=fit(np.column_stack([x0,sb]))
q3,m3=fit(np.column_stack([x0,sb,x0*sb]))
for nm,q in [('cal formula (refit here)',q1),('formula + stop flag (2 params)',q2),('formula + stop flag + interaction (3 params)',q3),('A+S+T+O logistic (48 cols)',p['p_y24_A+S+T+O_logistic'].to_numpy()),('A+S+T+O hgb',p['p_y24_A+S+T+O_hgb'].to_numpy())]:
    print(f'{nm:45s} AUROC {roc_auc_score(yt,q,sample_weight=wt):.4f}  skill vs cal formula {1-br(q)/br(ref):+.4f}')
print('stop-flag coefficient', m2.coef_, 'odds ratio', np.exp(m2.coef_[0][1]))
