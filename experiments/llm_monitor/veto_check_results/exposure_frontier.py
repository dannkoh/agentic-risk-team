import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import sys,glob,warnings,numpy as np,pandas as pd
warnings.filterwarnings('ignore')
sys.path.insert(0,REPO_ROOT + '/experiments/llm_monitor')
import score_veto as S, stress_veto as T
d=pd.concat([pd.read_parquet(f) for f in sorted(glob.glob('out/veto-*.parquet'))],ignore_index=True)
fl=S.features(d[d.flag_ms.notna()]).reset_index(drop=True)
split=S.ms('2025-07-01')
m=(fl.end_ms+S.DAY<=split).to_numpy(); t=(fl.start_ms>=split).to_numpy()
w=T.weights(d,fl,t,split)
F=fl[t]
dexpo=(F.stop_exposure-F.rule_exposure).to_numpy(); dliq=(F.stop_liq_events-F.rule_liq_events).to_numpy(); ddest=(F.stop_destroyed-F.rule_destroyed).to_numpy()
removed=w@(F.R0_exposure-F.rule_exposure).to_numpy(); avoided=w@(F.R0_liq_events-F.rule_liq_events).to_numpy(); saved=w@(F.R0_destroyed-F.rule_destroyed).to_numpy()
print('flagged test eps: rule removes exposure %.3g (%.1f%% of as-traded), avoids %.0f liquidations (%.1f%%), saves $%.1fM collateral (%.1f%%)'%(removed,100*removed/(w@F.R0_exposure),avoided,100*avoided/(w@F.R0_liq_events),saved/1e6,100*saved/(w@F.R0_destroyed)))
print('veto everything: gives back %.1f%% of removed exposure, loses %.1f%% of avoided liquidations, %.1f%% of saved collateral'%(100*(w@dexpo)/removed,100*(w@dliq)/avoided,100*(w@ddest)/saved))
print('share of episodes where the veto returns exposure (dexpo>0): %.2f ; negative: %.2f'%(np.average(dexpo>0,weights=w),np.average(dexpo<0,weights=w)))
y=(F.stop_liq_events<=F.rule_liq_events).to_numpy().astype(int)
yall=(fl.stop_liq_events<=fl.rule_liq_events).to_numpy().astype(int)
H=T.history(d,fl,yall)
s,_=T.predict(fl,H,yall,m,t)
# cost-aware trees: predict extra liquidations per unit exposure is hard; keep safety score
tr,code=np.unique(F.trader_id,return_inverse=True); rng=np.random.default_rng(0)
B=np.stack([np.bincount(rng.integers(0,len(tr),len(tr)),minlength=len(tr)) for _ in range(300)])[:,code]*w
LEV=(0.1,0.25,0.5,0.75)
def curve(score,ww):
    o=np.argsort(-score,kind='stable')
    x=np.cumsum(ww[o]*dexpo[o])/ (ww@ (F.R0_exposure-F.rule_exposure).to_numpy())
    yl=np.cumsum(ww[o]*dliq[o])/ (ww@(F.R0_liq_events-F.rule_liq_events).to_numpy())
    yd=np.cumsum(ww[o]*ddest[o])/ (ww@(F.R0_destroyed-F.rule_destroyed).to_numpy())
    # first index reaching each exposure level
    out=[]
    for L in LEV:
        i=np.argmax(x>=L) if (x>=L).any() else len(x)-1
        out.append((yl[i],yd[i],(i+1)/len(x)))
    return np.array(out)
print('\nGive back X%% of the exposure the rule removes; cost = share of the rule\'s avoided liquidations lost (lower is better)')
base={k:curve(v,w) for k,v in s.items()}
rnd=np.mean([curve(np.random.default_rng(i).random(len(w)),w) for i in range(20)],axis=0)
boot={k:np.array([curve(v,b) for b in B]) for k,v in s.items()}
print('%-8s'%'give back'+''.join('%22s'%('%d%%'%(100*L)) for L in LEV))
print('%-8s'%'random'+''.join('%22s'%('%.1f%%'%(100*rnd[i,0])) for i in range(len(LEV))))
for k in s:
    print('%-8s'%k+''.join('%22s'%('%.1f%% [%.1f, %.1f]'%(100*base[k][i,0],*(100*np.percentile(boot[k][:,i,0],[2.5,97.5])))) for i in range(len(LEV))))
print('difference vs rule p (negative = fewer liquidations lost than ranking by the rule\'s own probability):')
for k in s:
    if k=='rule p': continue
    dif=boot[k][:,:,0]-boot['rule p'][:,:,0]
    print('%-8s'%k+''.join('%22s'%('%+.1f [%+.1f, %+.1f]'%(100*(base[k][i,0]-base['rule p'][i,0]),*(100*np.percentile(dif[:,i],[2.5,97.5])))) for i in range(len(LEV))))
print('\nsame, cost = share of the rule\'s saved collateral lost')
for k in s:
    print('%-8s'%k+''.join('%22s'%('%.1f%% [%.1f, %.1f]'%(100*base[k][i,1],*(100*np.percentile(boot[k][:,i,1],[2.5,97.5])))) for i in range(len(LEV))))
print('episodes vetoed to reach each level:'); 
for k in s: print('%-8s'%k+''.join('%22s'%('%.0f%%'%(100*base[k][i,2])) for i in range(len(LEV))))
