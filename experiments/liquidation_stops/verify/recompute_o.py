"""Independent recomputation of the position-level O features for every V2 row (own loop)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np, pandas as pd, time, json
E=REPO_ROOT + '/experiments'
t0=time.time()
rows=pd.read_parquet(f'{E}/liquidation_stops/work/rows.parquet', columns=['leg_id','protocol','account','side','token','t_src','t_dec','t_leg_open','P_dec','dist','S','period','w','y24','y_ep',
   'o_sl_live','o_sl_trig_dist','o_sl_before_liq','o_sl_ratio','o_tp_live','o_n_live_dec','o_n_sl','o_n_tp','asset','lev','dist_sigma','trader'])
o=pd.read_parquet(f'{E}/liquidation_stops/orders/stop_orders.parquet')
v2=rows.protocol.eq('v2').to_numpy()
idx=np.flatnonzero(v2)
pk=rows.leg_id.str.split(':').str[3].str.split('|').str[0].to_numpy()
mk=rows.leg_id.str.split(':').str[2].to_numpy()
# orders per key
o=o.reset_index(drop=True)
byk={}
for i,k in enumerate(o.position_key.to_numpy()):
    byk.setdefault(k,[]).append(i)
cr=o.created_ts.to_numpy(float); ex=o.executed_ts.to_numpy(float); ca=o.cancelled_ts.to_numpy(float)
fr=o.frozen_ts.to_numpy(float)
ot=o.order_type.to_numpy(); trig0=o.trigger_price_usd.to_numpy(float)
upd=o.updates.to_numpy()
acct=o.account.to_numpy(); mkt=o.market.to_numpy(); il=o.is_long.to_numpy(); ctok=o.collateral_token.to_numpy()
def trig_at(i,ts):
    t=trig0[i]
    u=upd[i]
    if u is not None and len(u):
        for d in u:
            if d['ts']<=ts: t=d['trigger_price_usd']
            else: break
    return t
res=np.full((len(rows),6),np.nan)
stats=dict(same_second_live=0,same_second_live_sl=0,live_pairs=0,mismatch_identity=0, live_created_after_tsrc=0, live_sl_created_in_last_60s=0)
same_sec_rows=set()
acc_r=rows.account.to_numpy(); side_r=rows.side.to_numpy(); tok_r=rows.token.to_numpy()
tsrc=rows.t_src.to_numpy(); P=rows.P_dec.to_numpy(); dist=rows.dist.to_numpy()
for r in idx:
    ts=tsrc[r]/1000.0
    L=byk.get(pk[r],[])
    nsl=ntp=0; best=np.inf
    for i in L:
        if acct[i]!=acc_r[r] or mkt[i]!=mk[r] or bool(il[i])!=(side_r[r]>0) or ctok[i]!=tok_r[r]:
            stats['mismatch_identity']+=1
        if not (cr[i]<=ts): continue
        term=np.nanmin([ex[i],ca[i]]) if not (np.isnan(ex[i]) and np.isnan(ca[i])) else np.nan
        if not np.isnan(term) and term<ts: continue
        stats['live_pairs']+=1
        if cr[i]==np.floor(ts):
            stats['same_second_live']+=1
            if ot[i]==6: stats['same_second_live_sl']+=1; same_sec_rows.add(r)
        if ot[i]==6:
            nsl+=1
            if ts-cr[i]<60: stats['live_sl_created_in_last_60s']+=1
            t=trig_at(i,ts)
            td=side_r[r]*(P[r]-t)/P[r]
            best=min(best,td)
        else:
            ntp+=1
    res[r,0]=float(nsl>0); res[r,1]=float(ntp>0); res[r,2]=nsl+ntp
    if nsl>0:
        res[r,3]=best; res[r,4]=float(best<dist[r]); res[r,5]=best/dist[r] if dist[r]>0 else np.nan
    else:
        res[r,4]=0.0
print('loop done', time.time()-t0)
cmp={}
for j,c in enumerate(['o_sl_live','o_tp_live','o_n_live_dec','o_sl_trig_dist','o_sl_before_liq','o_sl_ratio']):
    a=res[idx,j]; b=rows[c].to_numpy()[idx]
    both_nan=np.isnan(a)&np.isnan(b)
    diff=np.where(both_nan,0,np.abs(a-b))
    cmp[c]=dict(n_mismatch=int(np.sum(~both_nan & ~(diff<1e-9))), max_abs=float(np.nanmax(diff)))
print(json.dumps(cmp,indent=1)); print(stats)
print('rows with a same-second live stop', len(same_sec_rows), 'of which before_liq', int(np.nansum(res[list(same_sec_rows),4])) if same_sec_rows else 0)
np.save('same_sec_rows.npy', np.array(sorted(same_sec_rows)))
# V1 rows: all NaN?
print('V1 O non-null', int(rows.loc[~v2,['o_sl_live','o_tp_live']].notna().sum().sum()))
