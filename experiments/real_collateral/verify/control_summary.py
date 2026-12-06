"""Verifier: declared rho frontier (control) against the builder's collateral and declared-or-collateral arms, same engine and
accounting; trader-capped weights; trader bootstrap (200 draws, seed 0) for paired differences at matched orders cut."""
import glob
import numpy as np
import pandas as pd

W = 'work'
st = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{W}/static-*.parquet'))], ignore_index=True).sort_values(['account', 'episode']).reset_index(drop=True)
acc, code = np.unique(st.account, return_inverse=True)
st['w'] = np.minimum(1.0, 10 / np.bincount(code)[code]); st['code'] = code
rng = np.random.default_rng(0)
B = np.stack([np.bincount(rng.integers(0, len(acc), len(acc)), minlength=len(acc)) for _ in range(200)])[:, code] * st.w.to_numpy()
w = st.w.to_numpy()
key = pd.MultiIndex.from_frame(st[['account', 'episode']])
arms = pd.concat([pd.read_parquet(p) for s in 'bc' for p in sorted(glob.glob(f'{W}/arms_{s}-*.parquet'))], ignore_index=True)
ctl = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob('verify/work/control-*.parquet')) + sorted(glob.glob('verify/work/control2-*.parquet'))], ignore_index=True)
legs = pd.concat([pd.read_parquet(p, columns=['account', 'episode', 't_liq', 'liquidated', 'carry_in', 'liq_pre_coll']) for p in sorted(glob.glob(f'{W}/legs-*.parquet'))])
L3 = legs[legs.liquidated & ~legs.carry_in]
D0 = st.rec_destroyed.to_numpy()
nl = st.liquidations.to_numpy().astype(float)


def per_arm(g):
    g = g.set_index(['account', 'episode']).loc[key].reset_index()
    av = L3.merge(g[['account', 'episode', 'stopped_ms']], on=['account', 'episode'])
    av['a'] = av.stopped_ms.notna() & (av.stopped_ms <= (av.t_liq // 60000) * 60000)
    A = av.groupby(['account', 'episode']).a.sum().reindex(key).fillna(0).to_numpy()
    av['ac'] = av.liq_pre_coll.where(av.a, 0.0)
    AC = av.groupby(['account', 'episode']).ac.sum().reindex(key).fillna(0).to_numpy()
    return g.destroyed.to_numpy(), A, g.cut_orders.to_numpy().astype(float), g.increase_orders.to_numpy().astype(float), g.stopped_ms.notna().to_numpy(), AC


res = {}
for name, g in list(ctl.groupby('arm')) + [(a, arms[arms.arm == a]) for a in ('stop_nf', 'coll_25', 'coll_50', 'coll_75', 'both_25', 'both_50', 'both_75')]:
    res[name] = per_arm(g)
rows = []
IN = st.rec_in_usd.to_numpy()
LC = st.rec_liq_coll.to_numpy()
share = lambda D: np.where(IN > 0, D / np.where(IN > 0, IN, 1), 0.0)
for name, (D, A, c, i, s, AC) in res.items():
    rows.append(dict(arm=name, destroyed_pct=w @ D / (w @ D0), liq_avoided=w @ A / (w @ nl), liq_coll_avoided=w @ AC / (w @ LC),
                     mean_share_destroyed=np.average(share(D), weights=w), half_lost=np.average((D >= 0.5 * IN) & (IN > 0), weights=w),
                     orders_cut=w @ c / (w @ i), stopped=np.average(s, weights=w)))
T = pd.DataFrame(rows).sort_values('orders_cut')
print(T.to_string(index=False, float_format=lambda v: f'{v:.3f}'))
T.to_csv('verify/control_frontier.csv', index=False)


def interp(target, x):
    """Linear interpolation of the declared rho frontier at orders cut = target, per bootstrap weight vector x."""
    pts = []
    for name in [n for n in res if n.startswith('rho_')]:
        D, A, c, i, s, AC = res[name]
        pts.append(((x @ c) / (x @ i), (x @ D) / (x @ D0), (x @ A) / (x @ nl), np.average(share(D), weights=x)))
    pts.sort()
    oc, dp, la, sh = map(np.array, zip(*pts))
    return np.interp(target, oc, dp), np.interp(target, oc, la), np.interp(target, oc, sh)


print('\nPaired: arm minus the declared rho frontier interpolated at the arm\'s own orders cut (points), 95% trader-bootstrap CI')
for name in ('coll_25', 'coll_50', 'coll_75', 'both_25', 'both_50', 'both_75'):
    D, A, c, i, s, AC = res[name]
    out = []
    for x in [w] + list(B):
        oc = (x @ c) / (x @ i)
        fd, fa, fs = interp(oc, x)
        out.append(((x @ D) / (x @ D0) - fd, (x @ A) / (x @ nl) - fa, np.average(share(D), weights=x) - fs))
    out = np.array(out) * 100
    lo, hi = np.percentile(out[1:], [2.5, 97.5], axis=0)
    print(f'{name}: destroyed USD {out[0,0]:+.1f} [{lo[0]:+.1f}, {hi[0]:+.1f}]   liquidations avoided {out[0,1]:+.1f} [{lo[1]:+.1f}, {hi[1]:+.1f}]'
          f'   mean share destroyed {out[0,2]:+.1f} [{lo[2]:+.1f}, {hi[2]:+.1f}]')
