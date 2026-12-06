import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import sys, numpy as np, pandas as pd
RC=REPO_ROOT + '/experiments/real_collateral'
sys.path.insert(0,RC)
from common import ASSETS, MINUTE, DevPrices
E=REPO_ROOT + '/experiments/liquidation_stops'
r=pd.read_parquet(f'{E}/work/rows.parquet',columns=['protocol','asset','side','t_src','t_dec','P_dec','dist','w','y24','period','o_sl_live','o_sl_trig_dist','o_sl_before_liq','o_sl_ratio','o_n_sl','P_liq','entry','is_add'])
print('t_dec - t_src (s) quantiles', ((r.t_dec-r.t_src)/1000).quantile([0,.01,.5,.99,1]).to_dict())
pr=DevPrices()
a=r.asset.map(ASSETS).to_numpy()
k_src=((r.t_src.to_numpy()//MINUTE)*MINUTE - pr.first_ms)//MINUTE   # minute containing t_src: its open is <= t_src
P0=pr.opens[k_src.astype(int),a]
r['P_src']=P0
s=r[r.o_sl_live==1].copy()
# trigger implied by the stored trig dist at P_dec
s['trig']=s.P_dec*(1-s.o_sl_trig_dist/s.side)
s['td_src']=s.side*(s.P_src-s.trig)/s.P_src
cr_dec=s.o_sl_trig_dist<0; cr_src=s.td_src<0
print('nearest live stops', len(s), 'crossed at P_dec', int(cr_dec.sum()), 'crossed at P(t_src minute open)', int(cr_src.sum()), 'crossed at dec but not src', int((cr_dec&~cr_src).sum()), 'crossed at src not dec', int((~cr_dec&cr_src).sum()))
for nm,m in [('crossed dec only',cr_dec&~cr_src),('crossed both',cr_dec&cr_src),('not crossed',~cr_dec)]:
    print(nm, int(m.sum()), 'y24 weighted', np.average(s.y24[m],weights=s.w[m]) if m.sum() else None, 'weight share of all rows', s.w[m].sum()/r.w.sum())
# opening increases: entry is the fill price; compare with P_dec and P_src
op=r[(r.is_add==0)&(r.protocol=='v2')]
print('opening fills: |entry/P_dec-1| median', np.median(np.abs(op.entry/op.P_dec-1)), '|entry/P_src-1| median', np.median(np.abs(op.entry/op.P_src-1)))
r.loc[r.o_sl_live==1,'td_src']=s.td_src
r[['P_src']].to_parquet('P_src.parquet')
s[['td_src']].to_parquet('td_src.parquet')
