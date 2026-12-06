"""Normalised view: each episode's change in net profit and loss divided by the collateral it posted as traded, averaged
with the same weights (each trader at most ten episodes), so a whale and a $200 account count alike. Same bootstraps.
python -B per_trader.py -> per_trader.md"""
import numpy as np, pandas as pd
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()):
    import analyze as A   # reuses the aligned replays, weights and bootstrap draws

P0 = A.B.posted.to_numpy()
ok = P0 >= 10.0          # episodes that posted at least $10 as traded (drops 1,753 of 19,421, mostly carried-in legs with almost nothing posted)
def rel(arm):
    a = A.aligned(arm)
    r = np.where(ok, (a.ledger_net.to_numpy() - A.NET0) / np.where(ok, P0, 1), 0.0)
    return A.X @ (r * ok) / (A.X @ ok.astype(float))
arms = ['cap_N10', 'cap_N15', 'cap_N20', 'cap_N30', 'g1_q0.1', 'g1_q0.3', 'g2_q0.3', 'g3_q0.3', 'pep_q0.15', 'pep_q0.3', 'phalf_q0.15', 'phalf_q0.45',
        'el24_q0.03', 'el24_q0.15', 'elep_q0.15', 'elhalf_q0.15', 'share_q0.1', 'share_q0.15', 'share_q0.3', 'shareacct_q0.15', 'mon_m5_15', 'chance_g1_q0.1', 'chance_g1_q0.3', 'oracle_g1_q0.22', 'oracleep_g1_q0.3']
md = ['| Arm | Mean change in net per $ posted | Traders | Days | Orders refused |', '|---|---|---|---|---|']
for a in arms:
    v = rel(a)
    oc = float(A.vectors(a)['orders_cut'][0])
    md.append(f'| {a} | {v[0]:+.2%} | [{np.percentile(v[A.T_ROWS],2.5):+.2%}, {np.percentile(v[A.T_ROWS],97.5):+.2%}] | '
              f'[{np.percentile(v[A.D_ROWS],2.5):+.2%}, {np.percentile(v[A.D_ROWS],97.5):+.2%}] | {oc:.1%} |')
open('per_trader.md', 'w').write('\n'.join(md) + '\n'); print('\n'.join(md))

# every gate threshold against the leverage-cap curve interpolated to the same share of orders refused (point estimates)
caps = [f'cap_N{n}' for n in (100, 75, 50, 30, 20, 15, 10, 7, 5)]
cx = np.array([float(A.vectors(a)['orders_cut'][0]) for a in caps]); cy = np.array([rel(a)[0] for a in caps])
o = np.argsort(cx); cx, cy = cx[o], cy[o]
md2 = ['', '| Gate arm | Orders refused | Per $ posted | Cap at the same refusal rate | Gate minus cap |', '|---|---|---|---|---|']
for g in ('g1', 'g2', 'g3', 'pep', 'phalf', 'share', 'shareacct', 'el24', 'elep', 'elhalf'):
    for q in ('0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6'):
        a = f'{g}_q{q}'; x = float(A.vectors(a)['orders_cut'][0]); y = rel(a)[0]
        if cx[0] <= x <= cx[-1]:
            c = float(np.interp(x, cx, cy)); md2.append(f'| {a} | {x:.1%} | {y:+.2%} | {c:+.2%} | {y - c:+.2%} |')
open('per_trader.md', 'a').write('\n'.join(md2) + '\n'); print('\n'.join(md2))
