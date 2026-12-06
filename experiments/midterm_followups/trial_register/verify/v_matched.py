"""Own matched comparison: G1 minus the dense 14-cap frontier interpolated linearly at G1's orders cut, per bootstrap row.
Checks the paper's +4.3 [3.1, 5.6] at ~15% and 1.2 [-0.7, 3.4] at ~33% that the trial register's hurdle conclusion uses."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob
import numpy as np, pandas as pd
EXP = REPO_ROOT + '/experiments'
POL = f'{EXP}/liquidation_policy'
C = ['account', 'episode', 'arm', 'start_ms', 'liq_events', 'cut_orders', 'increase_orders']
d = pd.concat([pd.read_parquet(f, columns=C) for p in ('work/arms_main', 'verify/work/arms_extra')
               for f in sorted(glob.glob(f'{POL}/{p}-*.parquet'))], ignore_index=True)
R0 = d[d.arm == 'R0'].sort_values(['account', 'episode']).set_index(['account', 'episode'])
idx = R0.index
acc = idx.get_level_values(0).to_numpy()
ua, tc = np.unique(acc, return_inverse=True)
w = np.minimum(1.0, 10.0 / np.bincount(tc)[tc])
ud, dc = np.unique(R0.start_ms.to_numpy() // 86_400_000, return_inverse=True)
rt, rd = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.array([np.bincount(rt.integers(0, len(ua), len(ua)), minlength=len(ua)) for _ in range(200)])
Cd = np.array([np.bincount(rd.integers(0, len(ud), len(ud)), minlength=len(ud)) for _ in range(200)])
X = np.vstack([w, Ct[:, tc] * w, Cd[:, dc] * w])
L0, I0 = R0.liq_events.to_numpy(float), R0.increase_orders.to_numpy(float)


def arm(a):
    g = d[d.arm == a].set_index(['account', 'episode']).reindex(idx)
    assert g.liq_events.notna().all()
    return 1 - X @ g.liq_events.to_numpy(float) / (X @ L0), X @ g.cut_orders.to_numpy(float) / (X @ I0)


caps = ['R0'] + [f'cap_N{n}' for n in (100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5)]
CL, CO = zip(*[arm(a) for a in caps])
CL, CO = np.array(CL), np.array(CO)       # (15, 401)
for g in ('g1_q0.06', 'g1_q0.1', 'g1_q0.15', 'g1_q0.22', 'g1_q0.3'):
    gl, go = arm(g)
    diff = np.empty(401)
    capv = np.empty(401)
    for r in range(401):
        o = np.argsort(CO[:, r])
        capv[r] = np.interp(go[r], CO[o, r], CL[o, r], left=np.nan, right=np.nan)
        diff[r] = gl[r] - capv[r]
    t = np.nanpercentile(diff[1:201], [2.5, 97.5]); dd = np.nanpercentile(diff[201:], [2.5, 97.5])
    ci = dd if dd[1] - dd[0] > t[1] - t[0] else t
    print(f'{g}: orders cut {go[0]:.4f}  G1 {gl[0]:.4f}  cap interp {capv[0]:.4f}  diff {100*diff[0]:.2f} [{100*ci[0]:.2f}, {100*ci[1]:.2f}]  '
          f'se_trader {100*np.nanstd(diff[1:201]):.3f} se_day {100*np.nanstd(diff[201:]):.3f}')
