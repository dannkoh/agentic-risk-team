import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet',columns=['leg_id','protocol','t_src','w','y24','o_sl_live','period'])
v=r[r.protocol=='v2'].copy(); v['pkey']=v.leg_id.str.split(':').str[3].str.split('|').str[0]; v['row']=np.arange(len(v))
o=pd.read_parquet(f'{E}/orders/stop_orders.parquet',columns=['position_key','order_type','created_ts'])
o=o[o.order_type==6]
m=v[v.o_sl_live==0][['row','pkey','t_src','w','y24']].merge(o,left_on='pkey',right_on='position_key')
d=m.created_ts-m.t_src/1000
hit=m[(d>0)&(d<=300)].row.unique()
nos=v[v.o_sl_live==0]
h=nos.row.isin(hit)
print('no-stop V2 rows', len(nos), 'with a stop created within 5 min after t_src', int(h.sum()), 'weighted share', np.average(h,weights=nos.w))
print('y24 rate: later-stop rows', np.average(nos.y24[h],weights=nos.w[h]), 'others', np.average(nos.y24[~h],weights=nos.w[~h]))
