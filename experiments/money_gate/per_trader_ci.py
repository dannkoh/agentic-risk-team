"""Intervals for gate minus the leverage-cap curve, per $ posted (per_trader.py's measure), at the gate's own share of
orders refused, interpolated draw by draw. python -B per_trader_ci.py -> appended to per_trader.md"""
import contextlib, io
import numpy as np
with contextlib.redirect_stdout(io.StringIO()):
    import per_trader as T
A = T.A
caps = [f'cap_N{n}' for n in (100, 75, 50, 30, 20, 15, 10, 7, 5)]
CX = np.stack([A.vectors(a)['orders_cut'] for a in caps]); CY = np.stack([T.rel(a) for a in caps])
def minus_cap(arm):
    x, y = A.vectors(arm)['orders_cut'], T.rel(arm)
    d = np.empty_like(y)
    for i in range(len(y)):
        o = np.argsort(CX[:, i]); d[i] = y[i] - np.interp(x[i], CX[o, i], CY[o, i])
    return d
md = ['', 'Gate minus the cap curve per $ posted, with 95% intervals (traders, days). The arms were picked after seeing the point table above.', '',
      '| Gate arm | Orders refused | Minus cap | Traders | Days |', '|---|---|---|---|---|']
for a in ['g1_q0.06', 'g1_q0.1', 'pep_q0.06', 'pep_q0.1', 'pep_q0.15', 'phalf_q0.06', 'phalf_q0.1', 'phalf_q0.15', 'share_q0.03', 'share_q0.06', 'share_q0.1', 'share_q0.15', 'share_q0.22', 'shareacct_q0.1']:
    d = minus_cap(a); x = A.vectors(a)['orders_cut'][0]
    md.append(f'| {a} | {x:.1%} | {d[0]:+.2%} | [{np.percentile(d[A.T_ROWS],2.5):+.2%}, {np.percentile(d[A.T_ROWS],97.5):+.2%}] | '
              f'[{np.percentile(d[A.D_ROWS],2.5):+.2%}, {np.percentile(d[A.D_ROWS],97.5):+.2%}] |')
open('per_trader.md', 'a').write('\n'.join(md) + '\n'); print('\n'.join(md))
