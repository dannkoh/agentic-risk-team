import csv, sys
from collections import defaultdict
rows=list(csv.DictReader(open(sys.argv[1])))
f=lambda s: float(s) if s not in ('',None) else None
by=defaultdict(dict)
for r in rows:
    by[(r['window_id'],r['regime'])][float(r['capital'])]=r
viol_set=viol_time=0; groups=0; viol_time_clean=0
for key,d in by.items():
    caps=sorted(d); groups+=1
    br=[d[c]['breached']=='True' for c in caps]
    # breach should be a lower set in capital: once a capital doesn't breach, larger ones shouldn't
    seen_nonbreach=False
    for b in br:
        if not b: seen_nonbreach=True
        elif seen_nonbreach: viol_set+=1; break
    times=[f(d[c]['first_breach']) for c in caps]
    rej=[d[c]['rejection_before_breach']=='True' for c in caps]
    prev=None
    for t,c,rj in zip(times,caps,rej):
        if t is None: continue
        if prev is not None and t<prev:
            viol_time+=1
            if not rj: viol_time_clean+=1
            break
        prev=t
print('window-regime groups',groups,'breach-set not monotone in capital',viol_set,'first-breach time decreasing in capital',viol_time,'(of which no rejection-before-breach at that capital',viol_time_clean,')')
# breach share by capital pooled over regimes, and by regime
cap_tot=defaultdict(lambda:[0,0])
for r in rows:
    c=float(r['capital']); cap_tot[c][0]+=r['breached']=='True'; cap_tot[c][1]+=1
print({int(c):f'{a/b:.0%}' for c,(a,b) in sorted(cap_tot.items())})
# windows breaching at every capital incl $1M
allc=sum(1 for k,d in by.items() if all(d[c]['breached']=='True' for c in d))
print('window-regimes breaching at every capital:',allc,'of',groups)
# peak leverage among $1M runs that breach
lev=[f(r['peak_leverage']) for r in rows if float(r['capital'])==1e6 and r['breached']=='True']
print('peak leverage of breaching $1M runs (sorted):',[round(x,2) for x in sorted(lev)])
