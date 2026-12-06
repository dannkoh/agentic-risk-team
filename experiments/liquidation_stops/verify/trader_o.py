import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd, glob
E=REPO_ROOT + '/experiments'
RC=f'{E}/real_collateral'
load=lambda pre,cols: pd.concat([pd.read_parquet(p,columns=cols) for p in sorted(glob.glob(f'{RC}/work/{pre}-*.parquet'))],ignore_index=True)
legs=load('legs',['account','episode','leg_id','protocol','t_open','t_last','topups'])
st=load('static',['account','episode','start_ms','end_ms'])
o=pd.read_parquet(f'{E}/liquidation_stops/orders/stop_orders.parquet')
sl=o[o.order_type==6]
slk={}
for k,c,e,x in zip(sl.position_key,sl.created_ts,sl.executed_ts,sl.cancelled_ts):
    slk.setdefault(k,[]).append((c*1000, np.nanmin([e,x])*1000 if not (np.isnan(e) and np.isnan(x)) else np.inf))
rows=pd.read_parquet(f'{E}/liquidation_stops/work/rows.parquet',columns=['account','episode','start_ms','o_t_share_sl','o_t_n_topup','o_t_share_topup','o_t_prev_legs'])
rng=np.random.default_rng(3); samp=rows.iloc[rng.choice(len(rows),3000,replace=False)]
lg=legs.merge(st,on=['account','episode'])
lgb={a:g for a,g in lg.groupby('account')}
bad=0
for _,r in samp.iterrows():
    g=lgb.get(r.account)
    g=g[g.end_ms<=r.start_ms] if g is not None else None
    if g is None or len(g)==0:
        ok=(r.o_t_prev_legs==0) and r.o_t_n_topup==0; bad+= not ok; continue
    nl=len(g); v2=g[g.protocol=='v2']; nsl=0
    for lid,to,tl in zip(v2.leg_id,v2.t_open,v2.t_last):
        k=lid.split(':')[3].split('|')[0]
        if any(c<=tl and not (t<to) for c,t in slk.get(k,[])): nsl+=1
    ntop=int((g.topups>0).sum())
    sh=nsl/len(v2) if len(v2) else np.nan
    ok=(nl==r.o_t_prev_legs) and (ntop==r.o_t_n_topup) and ((np.isnan(sh) and np.isnan(r.o_t_share_sl)) or abs(sh-r.o_t_share_sl)<1e-12)
    if not ok:
        bad+=1
        if bad<5: print('mismatch', r.account[:10], r.episode, nl, r.o_t_prev_legs, ntop, r.o_t_n_topup, sh, r.o_t_share_sl)
print('trader-level O mismatches in 3000 rows:', bad)
