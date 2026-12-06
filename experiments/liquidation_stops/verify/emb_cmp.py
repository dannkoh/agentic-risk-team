import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import pandas as pd, numpy as np
pd.set_option('display.width',250)
A=REPO_ROOT + '/experiments/liquidation_stops/results'
B=REPO_ROOT + '/experiments/liquidation_stops/verify/embargo_results'
s=pd.read_csv(f'{A}/scores.csv'); se=pd.read_csv(f'{B}/scores_embargo.csv')
k=['target','subset','features','model']
m=s.merge(se,on=k,suffixes=('','_e')); m=m[(m.target=='y24')&(m.subset=='all')]
print(m[k+['auroc','auroc_e','brier','brier_e']].round(4).to_string())
g=pd.read_csv(f'{A}/gains.csv'); ge=pd.read_csv(f'{B}/gains_embargo.csv')
k=['target','subset','comparison']
m=g.merge(ge,on=k,suffixes=('','_e'))
m=m[(m.subset=='all')&m.comparison.str.contains('A\\+S\\+T\\+O|A\\+O')]
print(m[k+['brier_skill','brier_skill_e','brier_skill_lo_e','brier_skill_hi_e','d_auroc','d_auroc_e']].round(4).to_string())
p=pd.read_csv(f'{B}/placebo_orders_embargo.csv'); print(p[p.subset=='all'][['target','model','brier_skill_true','brier_skill_shuffled','brier_skill_shuffled_lo','brier_skill_shuffled_hi']].round(4).to_string())
c=pd.read_csv(f'{A}/capture.csv'); ce=pd.read_csv(f'{B}/capture_embargo.csv')
k=['budget_on','budget','score']
m=c.merge(ce,on=k,suffixes=('','_e')); m=m[(m.budget_on==m.budget_on.iloc[0])&(m.budget==0.1)]
print(m[k+['y24_captured','y24_captured_e']].round(4).to_string())
