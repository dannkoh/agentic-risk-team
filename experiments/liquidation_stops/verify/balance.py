import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet',columns=['account','asset','side','t_dec','t_src','created_dummy'] if False else ['account','asset','side','t_dec','t_src','t_leg_open','lev','dist_sigma','protocol','period','w','y24','p_arith','o_sl_before_liq','o_sl_stale','is_add','o_sl_crossed'])
v=r[r.protocol=='v2'].copy(); n=len(v)
v['ld']=np.floor(v.lev.rank(method='first').to_numpy()-1)*10//n
v['dd']=np.floor(v.dist_sigma.rank(method='first').to_numpy()-1)*10//n
v['day']=v.t_dec//86400000
v['x']=(v.o_sl_before_liq==1).astype(float)
def mh(df, keys, y, wcol='w'):
    d=df.assign(wx=df[wcol]*df.x, w0=df[wcol]*(1-df.x), a=df[wcol]*df.x*df[y], c=df[wcol]*(1-df.x)*df[y])
    g=d.groupby(keys)[['wx','w0','a','c']].sum(); g=g[(g.wx>0)&(g.w0>0)]
    N=g.wx+g.w0
    rd=((g.a*g.w0-g.c*g.wx)/N).sum()/((g.wx*g.w0)/N).sum()
    return round(rd,4), round(g.a.sum()/g.wx.sum(),4), round((g.wx*g.c/g.w0).sum()/g.wx.sum(),4)
K=['asset','side','day','ld','dd']
print('balance on p_arith (as outcome):', mh(v,K,'p_arith'))
print('balance on is_add:', mh(v,K,'is_add'))
# finer: 20x20 bins
v['ld20']=np.floor(v.lev.rank(method='first').to_numpy()-1)*20//n
v['dd20']=np.floor(v.dist_sigma.rank(method='first').to_numpy()-1)*20//n
print('20x20 cells y24:', mh(v,['asset','side','day','ld20','dd20'],'y24'), ' p_arith balance:', mh(v,['asset','side','day','ld20','dd20'],'p_arith'))
# model-based: y24 - p_arith residual comparison
# exclude stale stops and crossed stops
vv=v[~((v.x==1)&((v.o_sl_stale==1)|(v.o_sl_crossed==1)))]
print('excluding stale/crossed exposed:', mh(vv,K,'y24'))
