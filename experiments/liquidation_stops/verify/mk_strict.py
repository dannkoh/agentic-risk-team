import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet')
P0=pd.read_parquet('P_src.parquet').P_src.to_numpy()
s=r.o_sl_live.to_numpy()==1
side=r.side.to_numpy(float)
trig=r.P_dec.to_numpy()*(1-r.o_sl_trig_dist.to_numpy()/side)
td=side*(P0-trig)/P0
dist0=side*(P0-r.P_liq.to_numpy())/P0
new_td=np.where(s,td,np.nan); new_ratio=np.where(s&(dist0>0),td/dist0,np.nan)
print('changed trig_dist rows', int(np.sum(s & (np.abs(new_td-r.o_sl_trig_dist.to_numpy())>1e-12))), 'max abs change', np.nanmax(np.abs(new_td-r.o_sl_trig_dist.to_numpy())))
r['o_sl_trig_dist']=new_td; r['o_sl_ratio']=new_ratio
r.to_parquet('strict/work/rows.parquet')
