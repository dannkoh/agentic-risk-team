"""Verifier: G1 + monitor against the cap + monitor frontier with the builder's caps and with the denser grid
(adds N = 60, 40, 25, 17, 12 + monitor), matched on orders cut and on notional clipped; trader (seed 12345) and day
(seed 54321) bootstraps, 200 draws each, own code."""
import glob
import json
import numpy as np
import pandas as pd

cols = ['account', 'episode', 'arm', 'start_ms', 'destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional', 'increase_orders', 'increase_notional']
m = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob('work/arms_main-*.parquet'))], ignore_index=True)
t = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob('work/arms_team-*.parquet'))], ignore_index=True)
x = sorted(glob.glob('verify/work/arms_capmonx-*.parquet'))
assert len(x) == 107, len(x)
x = pd.concat([pd.read_parquet(p, columns=cols) for p in x], ignore_index=True)
df = pd.concat([m[m.arm == 'R0'], t, x], ignore_index=True)
ep = df[df.arm == 'R0'][['account', 'episode', 'start_ms']].sort_values(['account', 'episode']).reset_index(drop=True)
key = pd.MultiIndex.from_frame(ep[['account', 'episode']])
A = {}
for c in cols[4:]:
    p = df.pivot_table(index=['account', 'episode'], columns='arm', values=c).reindex(key)
    assert p.notna().all().all()
    A[c] = p
arms = list(A['destroyed'].columns)
j = {a: i for i, a in enumerate(arms)}
A = {c: v.to_numpy() for c, v in A.items()}
w = np.minimum(1.0, 10.0 / ep.groupby('account').episode.transform('size').to_numpy())
tr, dy = pd.factorize(ep.account)[0], pd.factorize(ep.start_ms // 86_400_000)[0]
rs, rd = np.random.default_rng(12345), np.random.default_rng(54321)
W = np.vstack([w, np.array([np.bincount(rs.integers(0, tr.max() + 1, tr.max() + 1), minlength=tr.max() + 1)[tr] for _ in range(200)]) * w,
               np.array([np.bincount(rd.integers(0, dy.max() + 1, dy.max() + 1), minlength=dy.max() + 1)[dy] for _ in range(200)]) * w])
r0 = j['R0']
half = ((A['destroyed'] >= 0.5 * A['posted']) & (A['posted'] > 0)).astype(float)
met = dict(liq=1 - (W @ A['liq_events']) / (W @ A['liq_events'][:, r0])[:, None], dest=(W @ A['destroyed']) / (W @ A['destroyed'][:, r0])[:, None],
           half=(W @ half) / W.sum(1)[:, None], oc=(W @ A['cut_orders']) / (W @ A['increase_orders'][:, r0])[:, None],
           nc=(W @ A['cut_notional']) / (W @ A['increase_notional'][:, r0])[:, None])
B = [100, 75, 50, 30, 20, 15, 10, 7, 5]
fam = {'capmon_builder': ['mon_m5_15'] + [f'capmon_N{n}' for n in B],
       'capmon_dense': ['mon_m5_15'] + [f'capmon_N{n}' for n in sorted(B + [60, 40, 25, 17, 12], reverse=True)],
       'g3mon': ['mon_m5_15'] + [f'g3mon_q{q}' for q in ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']]}


def interp(f, xm, ym, xt):
    c = [j[a] for a in fam[f]]
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        xs, ys = met[xm][r, c], met[ym][r, c]
        o = np.argsort(xs)
        if xs[o][0] - 1e-9 <= xt[r] <= xs[o][-1] + 1e-9:
            out[r] = np.interp(xt[r], xs[o], ys[o])
    return out


def wider(d):
    a = [np.nanpercentile(d[1:201], 2.5), np.nanpercentile(d[1:201], 97.5)]
    b = [np.nanpercentile(d[201:], 2.5), np.nanpercentile(d[201:], 97.5)]
    return [round(v * 100, 1) for v in (a if a[1] - a[0] >= b[1] - b[0] else b)]


res = {}
print('capmon dense points (orders cut, liq avoided, destroyed):')
for a in fam['capmon_dense']:
    print(' ', a, round(met['oc'][0, j[a]], 4), round(met['liq'][0, j[a]], 4), round(met['dest'][0, j[a]], 4))
for q in ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']:
    a = f'g1mon_q{q}'
    for xm in ('oc', 'nc'):
        for f in ('capmon_builder', 'capmon_dense', 'g3mon'):
            for ym in ('liq', 'dest'):
                d = met[ym][:, j[a]] - interp(f, xm, ym, met[xm][:, j[a]])
                res[f'{a}|{f}|{xm}|{ym}'] = dict(cost=round(met[xm][0, j[a]] * 100, 1), diff=round(d[0] * 100, 2) if np.isfinite(d[0]) else None, ci=wider(d) if np.isfinite(d[0]) else None)
json.dump(res, open('verify/work/team_dense.json', 'w'), indent=1)
for k, v in res.items():
    if any(f'g1mon_q{q}|' in k for q in ('0.1', '0.22', '0.3')):
        print(k, v)
