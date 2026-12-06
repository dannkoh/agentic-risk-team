"""Verifier add-on: RC / SPA on threshold subsets (q >= 0.22 'G1 beats'; q <= 0.45 'cap beats'), half-lost, notional."""
import sys, os
sys.argv = ['x']
import numpy as np
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()):
    import v_headline as V


def rcspa(dd, DD, nunits):
    om = DD.std(0, ddof=1)
    p_rc = float(((DD - dd).max(1) >= dd.max()).mean())
    t = dd / om
    T = max(t.max(), 0.0)
    thr = np.sqrt(2 * np.log(np.log(nunits)))
    ps = {}
    for nm, mu in (('l', np.minimum(dd, 0)), ('c', dd * (t <= -thr)), ('u', np.zeros_like(dd))):
        Tb = np.maximum(((DD - dd + mu) / om).max(1), 0.0)
        ps[nm] = float((Tb >= T).mean()) if T > 0 else 1.0
    return round(float(dd.max()) * 100, 2), p_rc, ps, round(float(t.max()), 2)


for scheme in ('trader', 'day', 'mbb5', 'product'):
    M = V.metrics(V.sums(scheme))
    nu = {'trader': V.NT}.get(scheme, V.ND)
    for xm, ym, sg in (('oc', 'liq', 1), ('oc', 'half', -1), ('nc', 'liq', 1)):
        dbar = np.array([sg * V.matched(V.point, f'g1_q{q}', 'cap', xm, ym, True)[0] for q in V.LV])
        Db = np.stack([sg * V.matched(M, f'g1_q{q}', 'cap', xm, ym, True) for q in V.LV], 1)
        Db = Db[np.isfinite(Db).all(1)]
        print(scheme, xm, ym, 'G1 beats, 8:', rcspa(dbar, Db, nu))
        if xm == 'oc' and ym == 'liq':
            hi = [4, 5, 6, 7]
            print(scheme, 'G1 beats, q>=0.22:', rcspa(dbar[hi], Db[:, hi], nu))
            print(scheme, 'cap beats, q<=0.45:', rcspa(-dbar[:7], -Db[:, :7], nu), 't at q=0.6', round(dbar[7] / Db[:, 7].std(ddof=1), 2))
