import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet',columns=['account','asset','side','t_dec','lev','dist_sigma','protocol','period','w','y24','y_ep','y_half','destroyed','in_usd','liq_coll','C','o_sl_before_liq','o_sl_ratio','o_sl_cover_before_liq','final_kind','hours_to_final'])
v=r[r.protocol=='v2'].copy(); n=len(v)
v['ld']=np.floor(v.lev.rank(method='first').to_numpy()-1)*10//n
v['dd']=np.floor(v.dist_sigma.rank(method='first').to_numpy()-1)*10//n
v['day']=v.t_dec//86400000
v['x']=(v.o_sl_before_liq==1).astype(float)
v['frac_destroyed']=(v.destroyed/v.in_usd).clip(0,1)
def mh(df, keys, y, wcol='w'):
    d=df.assign(wx=df[wcol]*df.x, w0=df[wcol]*(1-df.x), a=df[wcol]*df.x*df[y], c=df[wcol]*(1-df.x)*df[y])
    g=d.groupby(keys)[['wx','w0','a','c']].sum(); g=g[(g.wx>0)&(g.w0>0)]
    N=g.wx+g.w0
    rd=((g.a*g.w0-g.c*g.wx)/N).sum()/((g.wx*g.w0)/N).sum()
    return round(rd,4), round(g.a.sum()/g.wx.sum(),4), round((g.wx*g.c/g.w0).sum()/g.wx.sum(),4)
K=['asset','side','day','ld','dd']
for y in ['y24','y_ep','y_half','frac_destroyed']:
    print(y, 'RD, p1, p0*:', mh(v,K,y), ' within trader:', mh(v,['account','asset','side','ld','dd'],y))
# full-size stops only (cover >= 0.999) vs none
vf=v[(v.x==0)|(v.o_sl_cover_before_liq>=0.999)]
for y in ['y24','y_half','frac_destroyed']:
    print('full-size stop', y, mh(vf,K,y))
