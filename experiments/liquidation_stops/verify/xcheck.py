"""Cross-check the order table against the position records (independent source) and count frozen-before-decision live stops."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd, glob
E=REPO_ROOT + '/experiments'
rec=pd.concat([pd.read_parquet(p,columns=['leg_id','protocol','kind','order_type','t_src','account','episode','pre_size','post_size']) for p in sorted(glob.glob(f'{E}/real_collateral/work/records-*.parquet'))],ignore_index=True)
rec=rec[rec.protocol=='v2'].copy()
rec['pkey']=rec.leg_id.str.split(':').str[3].str.split('|').str[0]
rec['ts']=rec.t_src//1000
o=pd.read_parquet(f'{E}/liquidation_stops/orders/stop_orders.parquet')
# (b) reverse: type-6 decrease records -> executed type-6 order on same key within +-2 s
r6=rec[(rec.kind=='decrease')&(rec.order_type==6)][['pkey','ts','leg_id']].copy()
ex6=o[(o.order_type==6)&o.executed_ts.notna()][['position_key','executed_ts','created_ts']].copy(); ex6['ets']=ex6.executed_ts.astype('int64')
m=r6.merge(ex6,left_on='pkey',right_on='position_key',how='left')
m['hit']=(m.ets-m.ts).abs()<=2
h=m.groupby(['pkey','ts']).hit.any().reset_index()
h['month']=pd.to_datetime(h.ts,unit='s').dt.month
print('type-6 decrease records matched to an executed stop in the table (+-2s), by month:'); print(h.groupby('month').hit.agg(['mean','size']).round(3).to_string())
# (a) executed stops in the table whose execution time falls strictly inside a tracked leg's open span: record at same second?
legspan=rec.groupby('leg_id').agg(pkey=('pkey','first'),t0=('ts','min'),t1=('ts','max')).reset_index()
x=ex6.merge(legspan,left_on='position_key',right_on='pkey')
x=x[(x.ets>x.t0)&(x.ets<x.t1)]
dec=rec[rec.kind!='increase'][['pkey','ts','order_type']]
y=x.merge(dec,left_on=['position_key','ets'],right_on=['pkey','ts'],how='left',suffixes=('','_r'))
hh=y.groupby(['position_key','ets']).order_type.apply(lambda s: s.notna().any())
print('executed stops inside a tracked leg span with a non-increase record at the same second:', round(hh.mean(),4), 'n', len(hh))
# (c) live pairs whose order was frozen before t_src
pr=pd.read_parquet(f'{E}/liquidation_stops/work/order_pairs.parquet')
pr=pr.merge(o[['order_key','frozen_ts','frozen_reason']],on='order_key',how='left')
fz=pr.frozen_ts<pr.t_s
print('live pairs', len(pr), 'frozen before t_src', int(fz.sum()), pr[fz].frozen_reason.value_counts().to_dict(), 'of which stop-loss', int((fz&(pr.order_type==6)).sum()))
# (d) leg_id format sample and whether a leg spans a full close
print(rec.leg_id.iloc[:3].tolist())
