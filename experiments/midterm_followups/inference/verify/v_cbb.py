"""Verifier add-on: circular 5-day block bootstrap vs the builder's non-circular MBB, for destroyed / liq differences."""
import sys, contextlib, io
import numpy as np
with contextlib.redirect_stdout(io.StringIO()):
    import v_headline as V
k, b, Bn = V.ND, 5, 2000
rng = np.random.default_rng(5150)
C = np.zeros((Bn, k))
for r in range(Bn):
    st = rng.integers(0, k, -(-k // b))
    C[r] = np.bincount(((st[:, None] + np.arange(b)) % k).ravel()[:k], minlength=k)
M = V.metrics(C @ V.QD)
for arm, fam in V.HEAD:
    for ym in ('liq', 'dest'):
        dd = V.matched(M, arm, fam, 'oc', ym)
        print(arm, ym, 'cbb5', np.round(np.nanpercentile(dd, [2.5, 97.5]) * 100, 2), 'mde80', round(float(V.Z80 * np.nanstd(dd, ddof=1) * 100), 2))
# per-day share of R0 destroyed (which days dominate)
D0 = V.QD[:, 1 * V.A + V.J['R0']]
o = np.argsort(-D0)[:5]
print('top days (index, share of R0 destroyed):', [(int(i), round(float(D0[i] / D0.sum()), 3)) for i in o], 'of', k)
