"""Placebo-2 donors: replicate fit_models.py's within-cell permutation and count donors from the same row, leg, trader or the other period."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
rows=pd.read_parquet(f'{E}/work/rows.parquet',columns=['lev','t_dec','period','leg_id','account','o_sl_live','w'])
lev_dec = pd.qcut(rows.lev.rank(method='first'), 10, labels=False).to_numpy()
day = (rows.t_dec.to_numpy() // 86_400_000)
cell = pd.factorize(pd.Series(lev_dec).astype(str) + '|' + pd.Series(day).astype(str))[0]
orng = np.random.default_rng(17)
order_cell = np.lexsort((np.arange(len(rows)), cell))
order_perm = np.lexsort((orng.random(len(rows)), cell))
donor=np.empty(len(rows),int); donor[order_cell]=order_perm
leg=rows.leg_id.to_numpy(); acc=rows.account.to_numpy(); per=rows.period.to_numpy()
self_=donor==np.arange(len(rows)); same_leg=leg[donor]==leg; same_acc=acc[donor]==acc
mix=pd.Series(per).groupby(cell).nunique(); inmix=np.isin(cell,mix.index[mix>1])
print('rows in cells holding both periods', round(inmix.mean(),4), 'donor from the other period', round((per[donor]!=per).mean(),4))
print('donor is the row itself', round(self_.mean(),4), 'same leg (not self)', round((same_leg&~self_).mean(),4), 'same trader (not self)', round((same_acc&~self_).mean(),4))
sl=rows.o_sl_live.to_numpy()==1
print('rows with a live stop: donor has a live stop', round((rows.o_sl_live.to_numpy()[donor][sl]==1).mean(),4))
oct1=1727740800000
print('train rows with t_dec in Q4', int(((per=='train')&(rows.t_dec.to_numpy()>=oct1)).sum()), 'of', int((per=='train').sum()))
