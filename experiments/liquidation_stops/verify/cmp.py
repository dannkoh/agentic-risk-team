import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import pandas as pd, numpy as np, glob, os
A=REPO_ROOT + '/experiments/liquidation_stops'
B='refit'
for f in sorted(glob.glob(f'{B}/results/*.csv')):
    n=os.path.basename(f)
    if not os.path.exists(f'{A}/results/{n}'): print('missing in original', n); continue
    a=pd.read_csv(f'{A}/results/{n}'); b=pd.read_csv(f)
    if a.shape!=b.shape: print(n,'shape',a.shape,b.shape); continue
    num=a.select_dtypes('number').columns
    d=np.nanmax(np.abs(a[num].to_numpy(float)-b[num].to_numpy(float))) if len(num) else 0
    same_obj=all(a[c].astype(str).equals(b[c].astype(str)) for c in a.columns if c not in num)
    print(f'{n:30s} max abs diff {d:.3g}  non-numeric equal {same_obj}')
pa=pd.read_parquet(f'{A}/work/preds_test.parquet'); pb=pd.read_parquet(f'{B}/work/preds_test.parquet')
c=[x for x in pa.columns if x.startswith('p_')]
print('preds max abs diff', np.abs(pa[c].to_numpy()-pb[c].to_numpy()).max())
print('tables.md identical', open(f'{A}/results/tables.md').read()==open(f'{B}/results/tables.md').read())
