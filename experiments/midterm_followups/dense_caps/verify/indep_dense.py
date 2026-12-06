"""Independent verifier for dense_caps: recompute every key number from the raw per-episode arm rows with own code.

Conventions of liquidation_policy/analyze.py (re-implemented, not imported): episodes = R0 rows of the test quarter;
w = min(1, 10 / trader's test-quarter episodes); 200 trader draws (default_rng(0) over sorted unique accounts) and
200 day draws (default_rng(1) over sorted unique start days); ratios of weighted sums per draw; 95% percentile CIs;
wider of trader/day; matched comparison = piecewise-linear interpolation of the family at the gate's own cost in each draw.
Own pieces: pivot-based alignment, own segment-search interpolation, brute-force pairwise-mixture envelope, exact
integral for the chord gap.
python -B verify/indep_dense.py -> verify/indep_dense.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LP = REPO_ROOT + '/experiments/liquidation_policy'
DENSE = os.path.dirname(HERE)
T0 = int(pd.Timestamp('2024-10-01', tz='UTC').value // 10**6)
T1 = int(pd.Timestamp('2025-01-01', tz='UTC').value // 10**6)
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'end_ms', 'liq_events', 'cut_orders', 'cut_notional', 'destroyed', 'posted',
        'increase_orders', 'increase_notional']
B9 = [100, 75, 50, 30, 20, 15, 10, 7, 5]
V5 = [60, 40, 25, 17, 12]
D6 = [72, 70, 68, 66, 64, 62]


def load(pat, keep):
    fs = sorted(glob.glob(pat))
    assert len(fs) == 107, (pat, len(fs))
    out = []
    for f in fs:
        d = pd.read_parquet(f, columns=COLS)
        out.append(d[d.arm.isin(keep)])
    return pd.concat(out, ignore_index=True)


need_main = ['R0', 'g1_q0.1'] + [f'cap_N{n}' for n in B9]
need_team = ['mon_m5_15', 'g1mon_q0.1'] + [f'capmon_N{n}' for n in B9]
df = pd.concat([load(f'{LP}/work/arms_main-*.parquet', need_main), load(f'{LP}/work/arms_team-*.parquet', need_team),
                load(f'{LP}/verify/work/arms_extra-*.parquet', [f'cap_N{n}' for n in V5]),
                load(f'{LP}/verify/work/arms_capmonx-*.parquet', [f'capmon_N{n}' for n in V5]),
                load(f'{DENSE}/work/arms_dense-*.parquet', [f'cap_N{n}' for n in D6] + [f'capmon_N{n}' for n in D6])], ignore_index=True)

chk = {}
chk['rows_per_arm'] = {a: int(n) for a, n in df.groupby('arm').size().items()}
chk['unique_eps_per_arm'] = {a: int(g[['account', 'episode']].drop_duplicates().shape[0]) for a, g in df.groupby('arm')}
chk['seed_values'] = sorted(map(int, df.seed.unique()))
chk['start_min_ok'] = bool(df.start_ms.min() >= T0)
chk['end_max_ok'] = bool(df.end_ms.max() <= T1)
chk['start_min'] = str(pd.to_datetime(df.start_ms.min(), unit='ms')); chk['end_max'] = str(pd.to_datetime(df.end_ms.max(), unit='ms'))

r0 = df[df.arm == 'R0'].sort_values(['account', 'episode'])
idx = pd.MultiIndex.from_frame(r0[['account', 'episode']])
same_set = {a: bool(pd.MultiIndex.from_frame(g[['account', 'episode']]).sort_values().equals(idx.sort_values())) for a, g in df.groupby('arm')}
chk['same_episode_set_as_R0'] = all(same_set.values())

wide = {c: df.pivot(index=['account', 'episode'], columns='arm', values=c).reindex(idx) for c in
        ['liq_events', 'cut_orders', 'cut_notional', 'destroyed', 'posted']}
assert all(v.notna().all().all() for v in wide.values())
n = len(idx)
acct = r0.account.to_numpy()
cnt = pd.Series(acct).map(pd.Series(acct).value_counts()).to_numpy()
w = np.minimum(1.0, 10.0 / cnt)
ua, ti = np.unique(acct, return_inverse=True)
ud, di = np.unique(r0.start_ms.to_numpy() // 86_400_000, return_inverse=True)
g_t, g_d = np.random.default_rng(0), np.random.default_rng(1)
CT = np.array([np.bincount(g_t.integers(0, len(ua), len(ua)), minlength=len(ua)) for _ in range(200)])
CD = np.array([np.bincount(g_d.integers(0, len(ud), len(ud)), minlength=len(ud)) for _ in range(200)])
W = np.concatenate([w[None], CT[:, ti] * w, CD[:, di] * w])            # 401 x n
chk.update(episodes=n, traders=len(ua), days=len(ud))

R0inc = r0.increase_orders.to_numpy(); R0not = r0.increase_notional.to_numpy()
L0 = W @ wide['liq_events']['R0'].to_numpy()
D0 = W @ wide['destroyed']['R0'].to_numpy()
INC = W @ R0inc
NOT = W @ R0not
arms = list(wide['liq_events'].columns)
M = {}
for a in arms:
    L = wide['liq_events'][a].to_numpy()
    D = wide['destroyed'][a].to_numpy(); P = wide['posted'][a].to_numpy()
    M[a] = dict(liq=1 - (W @ L) / L0, oc=(W @ wide['cut_orders'][a].to_numpy()) / INC, nc=(W @ wide['cut_notional'][a].to_numpy()) / NOT,
                dest=(W @ D) / D0, half=(W @ (((D >= 0.5 * P) & (P > 0)).astype(float))) / W.sum(1),
                epliq=(W @ (L > 0).astype(float)) / W.sum(1))
# R0 per-episode stats for sanity
chk['R0_liq_per_episode'] = float(w @ wide['liq_events']['R0'].to_numpy() / w.sum())
chk['R0_destroyed_musd'] = float(w @ wide['destroyed']['R0'].to_numpy() / 1e6)

TR, DR = slice(1, 201), slice(201, 401)


def ci(v):
    t = [float(np.nanpercentile(v[TR], 2.5)), float(np.nanpercentile(v[TR], 97.5))]
    d = [float(np.nanpercentile(v[DR], 2.5)), float(np.nanpercentile(v[DR], 97.5))]
    wd = ('day', d) if d[1] - d[0] > t[1] - t[0] else ('trader', t)
    return dict(point=round(float(v[0]) * 100, 3), trader=[round(x * 100, 3) for x in t], day=[round(x * 100, 3) for x in d],
                wider=wd[0], ci=[round(x * 100, 3) for x in wd[1]], finite=int(np.isfinite(v[1:]).sum()))


def ci_raw(v):   # for slopes (unitless): no *100
    t = [float(np.nanpercentile(v[TR], 2.5)), float(np.nanpercentile(v[TR], 97.5))]
    d = [float(np.nanpercentile(v[DR], 2.5)), float(np.nanpercentile(v[DR], 97.5))]
    wd = ('day', d) if d[1] - d[0] > t[1] - t[0] else ('trader', t)
    return dict(point=round(float(v[0]), 3), trader=[round(x, 3) for x in t], day=[round(x, 3) for x in d], wider=wd[0],
                ci=[round(x, 3) for x in wd[1]])


def lin(fam, x, y, xt):
    """Own piecewise-linear interpolation: find the bracketing pair after sorting by cost; NaN outside the range."""
    X = np.stack([M[a][x] for a in fam], 1); Y = np.stack([M[a][y] for a in fam], 1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        o = np.argsort(X[r], kind='mergesort'); xr, yr = X[r][o], Y[r][o]
        t = xt[r]
        if t < xr[0] - 1e-9 or t > xr[-1] + 1e-9:
            continue
        k = np.searchsorted(xr, t, side='right') - 1
        k = min(max(k, 0), len(xr) - 2)
        x0, x1, y0, y1 = xr[k], xr[k + 1], yr[k], yr[k + 1]
        out[r] = y0 if x1 == x0 else y0 + (y1 - y0) * (t - x0) / (x1 - x0)
    return out


def env(fam, x, y, xt):
    """Upper concave envelope at xt by brute force: max over all pairwise mixtures that straddle xt."""
    X = np.stack([M[a][x] for a in fam], 1); Y = np.stack([M[a][y] for a in fam], 1)
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        t = xt[r]; xs, ys = X[r], Y[r]
        if t < xs.min() - 1e-9 or t > xs.max() + 1e-9:
            continue
        lo = np.where(xs <= t)[0]; hi = np.where(xs >= t)[0]
        best = -np.inf
        for i in lo:
            for j in hi:
                v = ys[i] if xs[j] == xs[i] else ys[i] + (ys[j] - ys[i]) * (t - xs[i]) / (xs[j] - xs[i])
                best = max(best, v)
        out[r] = best
    return out


CAP_ALL = sorted(B9 + V5 + D6, reverse=True)
CAP14 = sorted(B9 + V5, reverse=True)
F = {'cap_real': ['R0'] + [f'cap_N{c}' for c in CAP_ALL], 'cap_14': ['R0'] + [f'cap_N{c}' for c in CAP14],
     'cap_9': ['R0'] + [f'cap_N{c}' for c in B9], 'cap_loc': [f'cap_N{c}' for c in [75] + D6 + [60]],
     'capmon_real': ['mon_m5_15'] + [f'capmon_N{c}' for c in CAP_ALL], 'capmon_14': ['mon_m5_15'] + [f'capmon_N{c}' for c in CAP14],
     'capmon_loc': [f'capmon_N{c}' for c in [75] + D6 + [60]]}
O = dict(checks=chk)

for gate, p in (('g1_q0.1', 'cap'), ('g1mon_q0.1', 'capmon')):
    g = M[gate]; res = {}
    res['gate_oc'] = ci(g['oc']); res['gate_liq'] = ci(g['liq'])
    fr = lin(F[f'{p}_real'], 'oc', 'liq', g['oc']); f14 = lin(F[f'{p}_14'], 'oc', 'liq', g['oc'])
    res['frontier_real'] = ci(fr); res['frontier_14'] = ci(f14)
    res['margin_real'] = ci(g['liq'] - fr); res['margin_14'] = ci(g['liq'] - f14); res['real_minus_14'] = ci(fr - f14)
    if p == 'cap':
        f9 = lin(F['cap_9'], 'oc', 'liq', g['oc']); res['margin_9'] = ci(g['liq'] - f9)
    res['margin_global_env'] = ci(g['liq'] - env(F[f'{p}_real'], 'oc', 'liq', g['oc']))
    res['margin_local_env_75_60'] = ci(g['liq'] - env(F[f'{p}_loc'], 'oc', 'liq', g['oc']))
    for m in ('dest', 'half', 'epliq'):
        res[f'{m}_margin_real'] = ci(g[m] - lin(F[f'{p}_real'], 'oc', m, g['oc']))
    # notional matched
    fn = lin(F[f'{p}_real'], 'nc', 'liq', g['nc']); fn14 = lin(F[f'{p}_14'], 'nc', 'liq', g['nc'])
    res['notional'] = dict(gate_nc=ci(g['nc']), margin_real=ci(g['liq'] - fn), margin_14=ci(g['liq'] - fn14))
    caps = {}
    for c in [75] + D6 + [60]:
        a = f'{p}_N{c}'
        dl = g['liq'] - M[a]['liq']; do = g['oc'] - M[a]['oc']
        caps[a] = dict(oc_diff=ci(do), liq_diff=ci(dl), dest_diff=ci(g['dest'] - M[a]['dest']), half_diff=ci(g['half'] - M[a]['half']),
                       epliq_diff=ci(g['epliq'] - M[a]['epliq']),
                       cap_cuts_ge_gate=int((M[a]['oc'][1:] >= g['oc'][1:]).sum()), gate_liq_gt=int((dl[1:] > 0).sum()),
                       dominates=int(((M[a]['oc'][1:] >= g['oc'][1:]) & (dl[1:] > 0)).sum()), min_liq_diff=round(float(dl[1:].min()) * 100, 3))
    res['vs_caps'] = caps
    lo, hi = M[f'{p}_N66']['oc'], M[f'{p}_N64']['oc']
    ins = (lo <= g['oc']) & (g['oc'] <= hi)
    res['inside_66_64'] = dict(trader=int(ins[TR].sum()), day=int(ins[DR].sum()))
    O[gate] = res

# shape: slopes and slope changes along the chain 100x..50x (sorted by point-estimate orders cut), anchors included
for p, anc in (('cap', 'R0'), ('capmon', 'mon_m5_15')):
    chain = [f'{p}_N{c}' for c in [75] + D6 + [60, 50]]
    sl = {}
    S = []
    for a, b in zip(chain[:-1], chain[1:]):
        s = (M[b]['liq'] - M[a]['liq']) / (M[b]['oc'] - M[a]['oc'])
        S.append(s); sl[f'{a}->{b}'] = ci_raw(s)
    chg = {chain[i + 1]: ci_raw(S[i + 1] - S[i]) for i in range(len(S) - 1)}
    # slope change at 75x needs the 100x -> 75x segment
    s0 = (M[f'{p}_N75']['liq'] - M[f'{p}_N100']['liq']) / (M[f'{p}_N75']['oc'] - M[f'{p}_N100']['oc'])
    chg[f'{p}_N75'] = ci_raw(S[0] - s0)
    # deviation of each new cap from the 75->60 chord
    a75, a60 = f'{p}_N75', f'{p}_N60'
    dev = {}
    for c in D6:
        a = f'{p}_N{c}'
        ch = M[a75]['liq'] + (M[a60]['liq'] - M[a75]['liq']) * (M[a]['oc'] - M[a75]['oc']) / (M[a60]['oc'] - M[a75]['oc'])
        dev[a] = ci(M[a]['liq'] - ch)
    # exact mean gap: integral over [x75, x60] of (real piecewise - chord) / width, real = whole family
    fam = F[f'{p}_real']
    X = np.stack([M[a]['oc'] for a in fam], 1); Y = np.stack([M[a]['liq'] for a in fam], 1)
    gap = np.full(401, np.nan)
    for r in range(401):
        o = np.argsort(X[r], kind='mergesort'); xr, yr = X[r][o], Y[r][o]
        x0, x1 = M[a75]['oc'][r], M[a60]['oc'][r]
        y0, y1 = M[a75]['liq'][r], M[a60]['liq'][r]
        knots = np.unique(np.concatenate([[x0, x1], xr[(xr > x0) & (xr < x1)]]))
        fv = np.interp(knots, xr, yr) - (y0 + (y1 - y0) * (knots - x0) / (x1 - x0))
        gap[r] = np.sum((fv[1:] + fv[:-1]) / 2 * np.diff(knots)) / (x1 - x0)
    O[f'shape_{p}'] = dict(slopes=sl, slope_changes=chg, deviation_from_chord=dev, mean_gap_real_minus_chord=ci(gap),
                           chain_oc_points=[round(float(M[a]['oc'][0]) * 100, 3) for a in chain])
    # point-estimate global envelope vertices
    pts = sorted((float(M[a]['oc'][0]), float(M[a]['liq'][0]), a) for a in fam)
    hull = []
    for q in pts:
        while len(hull) >= 2 and (hull[-1][0] - hull[-2][0]) * (q[1] - hull[-2][1]) - (hull[-1][1] - hull[-2][1]) * (q[0] - hull[-2][0]) >= 0:
            hull.pop()
        hull.append(q)
    O[f'shape_{p}']['envelope_vertices'] = [h[2] for h in hull]

# step 66 -> 64
L0pt = float(w @ wide['liq_events']['R0'].to_numpy())
for p in ('cap', 'capmon'):
    d = w * (wide['liq_events'][f'{p}_N66'].to_numpy() - wide['liq_events'][f'{p}_N64'].to_numpy())
    dc = w * (wide['cut_orders'][f'{p}_N64'].to_numpy() - wide['cut_orders'][f'{p}_N66'].to_numpy())
    by = pd.Series(d, index=acct).groupby(level=0).sum().sort_values(ascending=False)
    tot = by.sum()
    O[f'step_66_64_{p}'] = dict(pct_of_R0_liq=round(tot / L0pt * 100, 3), weighted_removed=round(float(tot), 2),
                                traders_fewer=int((by > 0).sum()), traders_more=int((by < 0).sum()), episodes_changed=int((d != 0).sum()),
                                top1=round(by.iloc[:1].sum() / tot, 4), top5=round(by.iloc[:5].sum() / tot, 4), top20=round(by.iloc[:20].sum() / tot, 4),
                                extra_orders_pct_of_R0=round(float(dc.sum() / (w @ R0inc)) * 100, 3))

json.dump(O, open(f'{HERE}/indep_dense.json', 'w'), indent=1)
print(json.dumps(O['checks'], indent=0)[:1500])
