import numpy as np
rng=np.random.default_rng(0)
N=100_000; H=240
x=np.cumsum(rng.standard_normal((N,H),dtype=np.float32),axis=1)
R=np.maximum.accumulate(-x,axis=1)                      # max fall from entry (unit sigma)
M=np.maximum.accumulate(np.maximum(x,0),axis=1)
Q=np.maximum.accumulate(0.9*M-x,axis=1)                  # max 90%-giveback from running max
mins=525600
for sa in (0.5,0.8):
  s=sa/np.sqrt(mins)
  print(f'annual vol {sa:.0%}: 1-min sigma {s*100:.3f}%, 60-min sigma {s*np.sqrt(60)*100:.2f}%, 240-min {s*np.sqrt(240)*100:.2f}%')
  for b in (0.10,0.05,0.02):
    row=[]
    for L in (1,2,3,5,10,20):
      out=[]
      for h in (15,60,240):
        p=np.mean((R[:,h-1]>=b/L/s)|(Q[:,h-1]>=0.1/L/s))
        out.append(p)
      row.append(f'L={L}: '+'/'.join(f'{v*100:.2g}' for v in out))
    print(f'  b={b:.0%}  P% at h=15/60/240 ->', ' | '.join(row))
