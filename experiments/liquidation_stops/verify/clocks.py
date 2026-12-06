import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd, glob
E=REPO_ROOT + '/experiments'
rec=pd.concat([pd.read_parquet(p,columns=['leg_id','protocol','kind','order_type','t_src','account','episode','full_close','pre_size','post_size']) for p in sorted(glob.glob(f'{E}/real_collateral/work/records-*.parquet'))],ignore_index=True)
rec=rec[rec.protocol=='v2'].copy()
rec['pkey']=rec.leg_id.str.split(':').str[3].str.split('|').str[0]
print(rec.kind.value_counts().to_dict()); print(rec.groupby('kind').order_type.value_counts().to_dict())
o=pd.read_parquet(f'{E}/liquidation_stops/orders/stop_orders.parquet')
ex=o[o.executed_ts.notna()][['position_key','order_type','executed_ts','created_ts','executed_size_delta_usd']].copy()
ex['ts']=ex.executed_ts.astype('int64')
dec=rec[rec.kind!='increase'][['pkey','t_src','order_type','kind']].copy(); dec['ts']=dec.t_src//1000
m=ex.merge(dec,left_on=['position_key','ts'],right_on=['pkey','ts'],how='left')
hit=m.groupby(['position_key','executed_ts','order_type_x']).order_type_y.apply(lambda s: s.notna().any())
print('executed orders with a non-increase record on the key at the same second:', hit.mean(), len(hit))
mm=m[m.order_type_y.notna()]
print('record order types at stop execution (order_type_x=6):', mm[mm.order_type_x==6].order_type_y.value_counts().to_dict())
print('record order types at TP execution (5):', mm[mm.order_type_x==5].order_type_y.value_counts().to_dict())
# among tracked keys only (keys with any v2 record in Jul-Dec)
tracked=set(rec.pkey)
ex2=ex[ex.position_key.isin(tracked)&(ex.executed_ts>=1719792000)]
m2=ex2.merge(dec,left_on=['position_key','ts'],right_on=['pkey','ts'],how='left')
h2=m2.groupby(['position_key','executed_ts']).order_type_y.apply(lambda s: s.notna().any())
print('tracked keys, executed from July:', h2.mean(), len(h2))
# offsets: nearest decrease record time minus executed_ts, for those not exactly matched
# liquidation records vs AUTO_CANCEL
liq=rec[rec.kind.str.contains('liq')][['pkey','t_src']].copy(); liq['ts']=liq.t_src//1000
ac=o[(o.cancel_reason=='AUTO_CANCEL')][['position_key','cancelled_ts']].copy(); ac['ts']=ac.cancelled_ts.astype('int64')
m3=liq.merge(ac,left_on=['pkey'],right_on=['position_key'])
m3['d']=m3.ts_y-m3.ts_x
print('auto-cancel minus liquidation time on same key, share |d|<=0:', (m3.d==0).mean(), 'n', len(m3), 'quantiles', m3.d.quantile([.01,.1,.5,.9]).to_dict())
