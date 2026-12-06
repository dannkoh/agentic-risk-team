"""Matched-cell RD with extra strata (is_add, protocol market, hour), and rows whose live stop was frozen before t_src."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet',columns=['account','asset','side','t_dec','t_src','lev','dist_sigma','protocol','period','w','y24','y_half','is_add','leg_id','o_sl_before_liq','o_sl_live','order_type','destroyed','in_usd'])
v=r[r.protocol=='v2'].copy(); n=len(v)
v['ld']=np.floor(v.lev.rank(method='first').to_numpy()-1)*10//n
v['dd']=np.floor(v.dist_sigma.rank(method='first').to_numpy()-1)*10//n
v['day']=v.t_dec//86400000
v['hr']=v.t_dec//3600000
v['mkt']=v.leg_id.str.split(':').str[2]
v['x']=(v.o_sl_before_liq==1).astype(float)
def mh(df, keys, y='y24', wcol='w'):
    d=df.assign(wx=df[wcol]*df.x, w0=df[wcol]*(1-df.x), a=df[wcol]*df.x*df[y], c=df[wcol]*(1-df.x)*df[y])
    g=d.groupby(keys)[['wx','w0','a','c']].sum(); g=g[(g.wx>0)&(g.w0>0)]
    N=g.wx+g.w0
    rd=((g.a*g.w0-g.c*g.wx)/N).sum()/((g.wx*g.w0)/N).sum()
    return round(rd,4), round(g.a.sum()/g.wx.sum(),4), round((g.wx*g.c/g.w0).sum()/g.wx.sum(),4), round(g.wx.sum()/df[wcol][df.x==1].sum(),3)
K=['asset','side','day','ld','dd']
print('base', mh(v,K))
print('+is_add', mh(v,K+['is_add']))
print('+market', mh(v,K+['mkt']))
print('+is_add+market+order_type', mh(v,K+['is_add','mkt','order_type']))
print('hour instead of day +is_add', mh(v,['asset','side','hr','ld','dd','is_add']))
print('opens only', mh(v[v.is_add==0],K), ' adds only', mh(v[v.is_add==1],K))
# rows whose nearest/any live stop was frozen before t_src
o=pd.read_parquet(f'{E}/orders/stop_orders.parquet',columns=['order_key','frozen_ts'])
pr=pd.read_parquet(f'{E}/work/order_pairs.parquet',columns=['row','order_key','order_type','t_s']).merge(o,on='order_key')
fz_rows=set(pr.row[(pr.frozen_ts<pr.t_s)&(pr.order_type==6)])
print('V2 rows with a stop frozen before t_src', len(fz_rows))
