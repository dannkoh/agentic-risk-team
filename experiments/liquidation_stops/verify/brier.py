import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score
E=REPO_ROOT + '/experiments/liquidation_stops'
p=pd.read_parquet(f'{E}/work/preds_test.parquet')
rows=pd.read_parquet(f'{E}/work/rows.parquet',columns=['decision_id','leg_id','period','y24','w','account'])
te=rows[rows.period=='test'].reset_index(drop=True)
assert (te.decision_id.values==p.decision_id.values).all() and (te.leg_id.values==p.leg_id.values).all()
assert (te.y24.values==p.y24.values).all()
y=p.y24.to_numpy(); w=p.w.to_numpy()
def br(q): return np.sum(w*(q-y)**2)/w.sum()
def ll(q): q=np.clip(q,1e-6,1-1e-6); return -np.sum(w*(y*np.log(q)+(1-y)*np.log(1-q)))/w.sum()
def auc(q): return roc_auc_score(y,q,sample_weight=w)
names=['arith_cal_logistic','A_logistic','A+S+T_hgb','A+S+T_logistic','A+S+T+O_hgb','A+S+T+O_logistic','A+O_logistic','A+O_hgb']
B={}
for n in names:
    q=p[f'p_y24_{n}'].to_numpy(); B[n]=br(q)
    print(f'{n:22s} AUROC {auc(q):.4f} Brier {br(q):.5f} LL {ll(q):.4f}')
pi=np.sum(w*y)/w.sum(); H0=-(pi*np.log(pi)+(1-pi)*np.log(1-pi)); print('prev',pi,'H0',H0)
for a,b in [('A+S+T+O_hgb','A+S+T_hgb'),('A+S+T+O_logistic','A+S+T_logistic'),('A+S+T+O_hgb','arith_cal_logistic'),('A+S+T+O_logistic','arith_cal_logistic'),('A+O_logistic','arith_cal_logistic'),('A+S+T_hgb','arith_cal_logistic')]:
    print(f'skill {a} over {b}: {1-B[a]/B[b]:+.4f}')
# subset: rows with live stop vs not
for nm,m in [('sl_live',p.o_sl_live.to_numpy()==1),('v2_no_sl',p.o_sl_live.to_numpy()==0)]:
    for a,b in [('A+S+T+O_hgb','A+S+T_hgb'),('A+S+T+O_logistic','A+S+T_logistic')]:
        qa=p[f'p_y24_{a}'].to_numpy()[m]; qb=p[f'p_y24_{b}'].to_numpy()[m]
        ba=np.sum(w[m]*(qa-y[m])**2); bb=np.sum(w[m]*(qb-y[m])**2)
        print(nm, a, 'skill', round(1-ba/bb,4), 'rows', m.sum())
# simple trader bootstrap for one skill
tr=pd.factorize(p.account)[0]; nt=tr.max()+1; rng=np.random.default_rng(123)
qa=p['p_y24_A+S+T+O_hgb'].to_numpy(); qb=p['p_y24_A+S+T_hgb'].to_numpy()
sk=[]
for _ in range(200):
    c=np.bincount(rng.integers(0,nt,nt),minlength=nt)[tr]*w
    sk.append(1-np.sum(c*(qa-y)**2)/np.sum(c*(qb-y)**2))
print('HGB skill bootstrap 2.5/97.5', np.percentile(sk,[2.5,97.5]))
