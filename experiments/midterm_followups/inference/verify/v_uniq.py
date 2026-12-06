"""Independent verifier for part (4): AFML average label uniqueness of y24 and effective sample sizes, own code and seeds.
Span of label i on a minute grid: [floor(t_src/min), ceil(end/min)) with end = t_src + 24 h, shortened to the leg's final
event when that event is a decrease or a liquidation (resolved span); clipped at 2025-01-01. Concurrency per group via a
global sorted key (group << 26 | minute) and searchsorted counts.
python -B verify/v_uniq.py -> verify/v_uniq.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
HZ = REPO_ROOT + '/experiments/liquidation_hazard'
MIN, DAYMS = 60_000, 86_400_000
SEAL = int(pd.Timestamp('2025-01-01', tz='UTC').value // 10**6)
B = 2000
d = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['period', 'account', 'episode', 'leg_id', 'asset', 't_src', 't_dec',
                                                       't_final', 'final_kind', 'y24', 'w'])
assert d.t_src.max() < SEAL and d.t_final.max() < SEAL
s_ms = d.t_src.to_numpy()
e_ms = np.where(d.final_kind.to_numpy() == 'increase', s_ms + DAYMS, np.minimum(s_ms + DAYMS, d.t_final.to_numpy()))
e_ms = np.minimum(e_ms, SEAL)
S = s_ms // MIN
E = np.maximum(S + 1, -(-e_ms // MIN))


def uniq(g, s, e):
    SH = np.int64(1) << 26
    assert s.max() < SH
    ks, ke = np.sort(g * SH + s), np.sort(g * SH + e)
    bp = np.unique(np.concatenate([ks, ke]))
    c = np.searchsorted(ks, bp, 'right') - np.searchsorted(ke, bp, 'right')      # concurrency on [bp_j, bp_{j+1})
    same = (bp[1:] // SH) == (bp[:-1] // SH)
    seg = np.where(same, np.diff(bp), 0)
    contrib = np.where(c[:-1] > 0, seg / np.maximum(c[:-1], 1), 0.0)
    F = np.concatenate([[0.0], np.cumsum(contrib)])
    a = np.searchsorted(bp, g * SH + s)
    b = np.searchsorted(bp, g * SH + e)
    return (F[b] - F[a]) / (e - s)


res = {}
for per in ('train', 'test'):
    m = (d.period == per).to_numpy()
    dp = d[m]
    w, y = dp.w.to_numpy(float), dp.y24.to_numpy(float)
    s, e = S[m], E[m]
    R = dict(rows=int(m.sum()), kish_w=float(w.sum() ** 2 / (w ** 2).sum()))
    for gn, g in (('leg', pd.factorize(dp.leg_id)[0]), ('account', pd.factorize(dp.account)[0]), ('market', pd.factorize(dp.asset)[0])):
        u = uniq(g.astype(np.int64), s, e)
        R[gn] = dict(mean_u=float(u.mean()), wmean_u=float(np.average(u, weights=w)), kish_w_u=float((u * w).sum() ** 2 / (u * w * w).sum()),
                     min_u=float(u.min()), max_u=float(u.max()))
    p = float(np.average(y, weights=w))
    for nm, code in (('trader', pd.factorize(dp.account)[0]), ('day', (dp.t_dec.to_numpy() // DAYMS - dp.t_dec.min() // DAYMS).astype(int))):
        k = code.max() + 1
        sy, sw = np.bincount(code, w * y, minlength=k), np.bincount(code, w, minlength=k)
        rng = np.random.default_rng(4242 + (nm == 'day'))
        C = np.stack([np.bincount(rng.integers(0, k, k), minlength=k) for _ in range(B)]).astype(float)
        ph = (C @ sy) / (C @ sw)
        R[f'ess_{nm}'] = float(p * (1 - p) / ph.var(ddof=1))
        R[f'clusters_{nm}'] = int(k)
    res[per] = R
    print(per, json.dumps(R))
json.dump(res, open(f'{HERE}/v_uniq.json', 'w'), indent=1)
