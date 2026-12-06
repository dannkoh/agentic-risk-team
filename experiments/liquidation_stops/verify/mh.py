import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet',columns=['account','asset','side','t_dec','lev','dist_sigma','protocol','period','w','y24','y_ep','o_sl_before_liq','o_sl_live'])
v=r[r.protocol=='v2'].copy()
# deciles via pandas rank-based qcut equivalent but own code: rank / n
n=len(v)
v['ld']=np.floor(v.lev.rank(method='first').to_numpy()-1)*10//n
v['dd']=np.floor(v.dist_sigma.rank(method='first').to_numpy()-1)*10//n
v['day']=v.t_dec//86400000
v['x']=(v.o_sl_before_liq==1).astype(float)
def mh(df, keys, y='y24', wcol='w'):
    d=df.assign(wx=df[wcol]*df.x, w0=df[wcol]*(1-df.x), a=df[wcol]*df.x*df[y], c=df[wcol]*(1-df.x)*df[y])
    g=d.groupby(keys)[['wx','w0','a','c']].sum()
    g=g[(g.wx>0)&(g.w0>0)]
    N=g.wx+g.w0
    rd=((g.a*g.w0-g.c*g.wx)/N).sum()/((g.wx*g.w0)/N).sum()
    p1=g.a.sum()/g.wx.sum(); p0=(g.wx*g.c/g.w0).sum()/g.wx.sum()
    return rd,p1,p0,len(g)
K=['asset','side','day','ld','dd']
print('dev weighted', mh(v,K))
print('dev unweighted', mh(v.assign(one=1.0),K,wcol='one'))
print('test weighted', mh(v[v.period=='test'],K))
print('train weighted', mh(v[v.period=='train'],K))
print('dev y_ep', mh(v,K,y='y_ep'))
print('within trader', mh(v,['account','asset','side','ld','dd']))
# trader bootstrap
acc=pd.factorize(v.account)[0]; na=acc.max()+1; rng=np.random.default_rng(7)
bs=[];bt=[]
for b in range(200):
    c=np.bincount(rng.integers(0,na,na),minlength=na)[acc]
    vv=v.assign(wb=v.w*c)
    vv=vv[vv.wb>0]
    bs.append(mh(vv,K,wcol='wb')[0]); bt.append(mh(vv,['account','asset','side','ld','dd'],wcol='wb')[0])
print('boot CI', np.percentile(bs,[2.5,97.5]), 'within-trader CI', np.percentile(bt,[2.5,97.5]))
