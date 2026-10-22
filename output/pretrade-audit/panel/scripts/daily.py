import numpy as np
rng=np.random.default_rng(1)
N=100_000; H=240
x=np.cumsum(rng.standard_normal((N,H),dtype=np.float32),axis=1)
R=np.maximum.accumulate(-x,axis=1)
M=np.maximum.accumulate(np.maximum(x,0),axis=1)
Q=np.maximum.accumulate(0.9*M-x,axis=1)
s=0.5/np.sqrt(525600)
print('50% annual vol. Daily static budget d (room = d at start of day): P% within 15/60/240 min')
for d in (0.02,0.03,0.05):
    print(f' d={d:.0%}:', ' | '.join(f'L={L}: '+'/'.join(f'{np.mean(R[:,h-1]>=d/L/s)*100:.2g}' for h in (15,60,240)) for L in (1,2,3,5)))
print('10% running peak at peak (b=10%) for comparison:')
print('  ', ' | '.join(f'L={L}: '+'/'.join(f'{np.mean((R[:,h-1]>=0.1/L/s)|(Q[:,h-1]>=0.1/L/s))*100:.2g}' for h in (15,60,240)) for L in (1,2,3,5)))
