import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
p=pd.read_parquet(f'{E}/work/preds_test.parquet')
y=p.y24.to_numpy(); w=p.w.to_numpy()
def cap(s,b):
    o=np.argsort(-s,kind='stable'); cw=np.cumsum(w[o])/w.sum()
    k=np.searchsorted(cw,b,side='right')  # rows fully within budget
    sel=o[:k]
    return (w[sel]*y[sel]).sum()/(w*y).sum()
for n in ['A+S+T+O_hgb','A+S+T+O_logistic','A+S+T_hgb','A+S+T_logistic','arith_cal_logistic']:
    s=p[f'p_y24_{n}'].to_numpy()
    print(n, [round(cap(s,b),4) for b in (0.05,0.1,0.2)])
s=-p.dist_sigma.to_numpy(); print('dist/sigma', [round(cap(s,b),4) for b in (0.05,0.1,0.2)])
print('lev', [round(cap(p.lev.to_numpy(),b),4) for b in (0.05,0.1,0.2)])
print('oracle', [round(cap(y+1e-9*np.arange(len(y))[::-1]*0,b),4) for b in (0.05,0.1,0.2)])
m=p.y24==1
print('share of weighted y24 with stop before liq', np.average(p.o_sl_before_liq[m].fillna(0),weights=p.w[m]))
