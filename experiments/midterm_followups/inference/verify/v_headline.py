"""Independent verifier for parts (1) and (2) of the inference follow-up.

Reads the raw per-episode arm shards directly (not the builder's panel.npz) and recomputes, with own code and own seeds:
  * coverage (every arm on all 19,421 test-quarter episodes; starts and ends inside 2024-10-01 .. 2025-01-01);
  * point values (R0 rate, destroyed $M, G1 orders cut / liq avoided, matched differences on the dense 14-cap frontier);
  * 2,000-draw intervals under trader, day, moving 3- and 5-day blocks, Owen product two-way, CGM two-way (via a cell
    bootstrap), and MDE80 = (z.975 + z.80) * SD;
  * White RC and Hansen SPA (l/c/u) over the eight G1 thresholds.
Cluster sums are pre-aggregated (trader x arm, day x arm, cell x arm) so the draws are matrix products.
python -B verify/v_headline.py -> verify/v_headline.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob
import json
import os

import numpy as np
import pandas as pd
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))
POL = REPO_ROOT + '/experiments/liquidation_policy'
DAYMS = 86_400_000
LO = int(pd.Timestamp('2024-10-01', tz='UTC').value // 10**6)
HI = int(pd.Timestamp('2025-01-01', tz='UTC').value // 10**6)
B = 2000
LV = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
CAPS = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]
CAPS9 = [100, 75, 50, 30, 20, 15, 10, 7, 5]
ARMS = (['R0', 'mon_m5_15'] + [f'cap_N{c}' for c in CAPS] + [f'capmon_N{c}' for c in CAPS] + [f'g1_q{q}' for q in LV]
        + [f'g1mon_q{q}' for q in LV])
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'end_ms', 'liq_events', 'destroyed', 'posted', 'cut_orders',
        'cut_notional', 'increase_orders', 'increase_notional']
Z80 = norm.ppf(0.975) + norm.ppf(0.8)

parts = []
for pat in ('work/arms_main', 'work/arms_team', 'verify/work/arms_extra', 'verify/work/arms_capmonx'):
    fs = sorted(glob.glob(f'{POL}/{pat}-*.parquet'))
    assert len(fs) == 107, pat
    for f in fs:
        d = pd.read_parquet(f, columns=COLS)
        parts.append(d[d.arm.isin(ARMS)])
df = pd.concat(parts, ignore_index=True)
cov = df.groupby('arm').size().to_dict()
dups = int(df.duplicated(['account', 'episode', 'arm']).sum())
assert dups == 0
r0 = df[df.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
window_ok = bool(((r0.start_ms >= LO) & (r0.end_ms <= HI)).all())
idx = pd.MultiIndex.from_frame(r0[['account', 'episode']])
n = len(r0)
V = {}
for c in ['liq_events', 'destroyed', 'posted', 'cut_orders', 'cut_notional']:
    p = df.pivot(index=['account', 'episode'], columns='arm', values=c).reindex(idx)[ARMS]
    assert not p.isna().any().any()
    V[c] = p.to_numpy(float)
inc0 = r0.increase_orders.to_numpy(float)
incn0 = r0.increase_notional.to_numpy(float)
half = ((V['destroyed'] >= 0.5 * V['posted']) & (V['posted'] > 0)).astype(float)
acct = r0.account.to_numpy()
tc = pd.factorize(acct)[0]
ntr = np.bincount(tc)
w = np.minimum(1.0, 10.0 / ntr[tc])
dc_abs = r0.start_ms.to_numpy() // DAYMS
dc = (dc_abs - dc_abs.min()).astype(int)
NT, ND = tc.max() + 1, dc.max() + 1
cell, cc = np.unique(tc.astype(np.int64) * 1000 + dc, return_inverse=True)
NC = len(cell)
ct_of_cell, cd_of_cell = cell // 1000, cell % 1000
J = {a: i for i, a in enumerate(ARMS)}

# per-episode quantity matrix: columns = [liq (A), dest (A), half (A), cut_o (A), cut_n (A), inc0, incn0, 1]
A = len(ARMS)
Q = np.hstack([V['liq_events'], V['destroyed'], half, V['cut_orders'], V['cut_notional'], inc0[:, None], incn0[:, None],
               np.ones((n, 1))]) * w[:, None]


def metrics(S):
    """S: draws x columns of weighted sums. -> dict measure -> draws x arms."""
    L, D, H, CO, CN = (S[:, k * A:(k + 1) * A] for k in range(5))
    I0, N0, SW = S[:, 5 * A], S[:, 5 * A + 1], S[:, 5 * A + 2]
    return dict(liq=1 - L / L[:, [J['R0']]], dest=D / D[:, [J['R0']]], half=H / SW[:, None], oc=CO / I0[:, None],
                nc=CN / N0[:, None])


def agg(codes, k):
    return np.stack([np.bincount(codes, Q[:, j], minlength=k) for j in range(Q.shape[1])], 1)


QT, QD, QC = agg(tc, NT), agg(dc, ND), agg(cc, NC)
point = metrics(Q.sum(0)[None, :])


def iid(rng, k):
    return np.stack([np.bincount(rng.integers(0, k, k), minlength=k) for _ in range(B)]).astype(float)


def mbb(rng, k, b):
    nb = -(-k // b)
    out = np.zeros((B, k))
    for r in range(B):
        st = rng.integers(0, k - b + 1, nb)
        out[r] = np.bincount((st[:, None] + np.arange(b)).ravel()[:k], minlength=k)
    return out


def sums(scheme):
    if scheme == 'trader':
        return iid(np.random.default_rng(9001), NT) @ QT
    if scheme == 'day':
        return iid(np.random.default_rng(9002), ND) @ QD
    if scheme == 'mbb3':
        return mbb(np.random.default_rng(9003), ND, 3) @ QD
    if scheme == 'mbb5':
        return mbb(np.random.default_rng(9004), ND, 5) @ QD
    if scheme == 'product':
        Mt, Md = iid(np.random.default_rng(9005), NT), iid(np.random.default_rng(9006), ND)
        return (Mt[:, ct_of_cell] * Md[:, cd_of_cell]) @ QC
    if scheme == 'cell':
        return iid(np.random.default_rng(9007), NC) @ QC
    raise ValueError


FAMS = {'cap': ['R0'] + [f'cap_N{c}' for c in CAPS], 'cap9': ['R0'] + [f'cap_N{c}' for c in CAPS9],
        'capmon': ['mon_m5_15'] + [f'capmon_N{c}' for c in CAPS]}


def matched(M, arm, fam, xm='oc', ym='liq', extrap=False):
    cols = [J[a] for a in FAMS[fam]]
    X, Y = M[xm][:, cols], M[ym][:, cols]
    xt, ya = M[xm][:, J[arm]], M[ym][:, J[arm]]
    out = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        o = np.argsort(X[r], kind='stable')
        xs, ys = X[r][o], Y[r][o]
        if xs[0] - 1e-9 <= xt[r] <= xs[-1] + 1e-9:
            out[r] = ya[r] - np.interp(xt[r], xs, ys)
        elif extrap and xt[r] > xs[-1]:
            out[r] = ya[r] - (ys[-1] + (xt[r] - xs[-1]) * (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]))
    return out


HEAD = [('g1_q0.06', 'cap'), ('g1_q0.1', 'cap'), ('g1_q0.15', 'cap'), ('g1_q0.22', 'cap'), ('g1_q0.3', 'cap'),
        ('g1mon_q0.1', 'capmon'), ('g1mon_q0.22', 'capmon'), ('g1mon_q0.3', 'capmon')]
res = dict(coverage_per_arm=cov, episodes=int(n), traders=int(NT), days=int(ND), cells=int(NC), window_ok=window_ok,
           seeds_all_minus1=bool((df.seed == -1).all()),
           R0=dict(liq_per_episode=float(w @ V['liq_events'][:, J['R0']] / w.sum()),
                   destroyed_musd=float(w @ V['destroyed'][:, J['R0']] / 1e6)),
           points={a: dict(orders_cut=float(point['oc'][0, J[a]]), liq_avoided=float(point['liq'][0, J[a]]),
                           destroyed_pct=float(point['dest'][0, J[a]])) for a in ARMS},
           head={}, spa={})
pt_diff = {}
for arm, fam in HEAD:
    for ym in ('liq', 'dest', 'half'):
        pt_diff[(arm, fam, ym)] = float(matched(point, arm, fam, 'oc', ym)[0])
pt_diff[('g1_q0.1', 'cap9', 'liq')] = float(matched(point, 'g1_q0.1', 'cap9', 'oc', 'liq')[0])

SD = {}
for scheme in ('trader', 'day', 'mbb3', 'mbb5', 'product', 'cell'):
    M = metrics(sums(scheme))
    for arm, fam in HEAD + [('g1_q0.1', 'cap9')]:
        for ym in (('liq', 'dest', 'half') if fam != 'cap9' else ('liq',)):
            d = matched(M, arm, fam, 'oc', ym)
            sd = float(np.nanstd(d, ddof=1))
            SD[(scheme, arm, fam, ym)] = sd
            res['head'].setdefault(f'{arm}|{fam}|{ym}', {})[scheme] = dict(
                point=pt_diff[(arm, fam, ym)], ci=[float(np.nanpercentile(d, 2.5)), float(np.nanpercentile(d, 97.5))], sd=sd,
                mde80=float(Z80 * sd), nan=int(np.isnan(d).sum()))
    # RC / SPA over 8 thresholds, G1 vs dense cap, liq avoided and destroyed (sign: positive = G1 better)
    nunits = {'trader': NT, 'day': ND, 'mbb3': ND, 'mbb5': ND, 'product': ND, 'cell': NC}[scheme]
    for fam, pre in (('cap', 'g1'), ('capmon', 'g1mon')):
        for ym, sg in (('liq', 1.0), ('dest', -1.0)):
            dbar = np.array([sg * matched(point, f'{pre}_q{q}', fam, 'oc', ym, True)[0] for q in LV])
            Db = np.stack([sg * matched(M, f'{pre}_q{q}', fam, 'oc', ym, True) for q in LV], 1)
            keep = np.isfinite(Db).all(1)
            Db = Db[keep]
            for direction, dd, DD in (('g1_beats', dbar, Db), ('other_beats', -dbar, -Db)):
                om = DD.std(0, ddof=1)
                # White RC: centred bootstrap of the unstudentised max
                p_rc = float(((DD - dd).max(1) >= dd.max()).mean())
                # Hansen SPA
                tstat = dd / om
                Tobs = max(tstat.max(), 0.0)
                thr = np.sqrt(2 * np.log(np.log(nunits)))
                ps = {}
                for nm, mu in (('l', np.minimum(dd, 0)), ('c', dd * (tstat <= -thr)), ('u', np.zeros_like(dd))):
                    # Z* = d* - dbar + mu_hat (Hansen 2005 eq. for the recentred bootstrap), mu_hat<=0
                    Tb = np.maximum(((DD - dd + mu) / om).max(1), 0.0)
                    ps[nm] = float((Tb >= Tobs).mean()) if Tobs > 0 else 1.0
                res['spa'][f'{scheme}|{pre}|{fam}|{ym}|{direction}'] = dict(
                    draws=int(keep.sum()), T_rc=float(dd.max()), p_rc=p_rc, t=[float(x) for x in tstat], p_spa=ps)
    print(scheme, 'done', flush=True)

# CGM two-way: V_t + V_d - V_cell
for k, v in res['head'].items():
    vt, vd, vc = v['trader']['sd'] ** 2, v['day']['sd'] ** 2, v['cell']['sd'] ** 2
    var = vt + vd - vc
    fb = var <= 0
    sd = float(np.sqrt(max(vt, vd) if fb else var))
    p = v['trader']['point']
    v['cgm'] = dict(point=p, ci=[p - 1.959964 * sd, p + 1.959964 * sd], sd=sd, mde80=float(Z80 * sd), fallback=bool(fb))
json.dump(res, open(f'{HERE}/v_headline.json', 'w'), indent=1)
print('coverage', set(cov.values()), 'episodes', n, 'traders', NT, 'days', ND, 'window_ok', window_ok)
print('R0', res['R0'])
for a in ['g1_q0.06', 'g1_q0.1', 'g1_q0.15', 'g1_q0.22', 'g1_q0.3', 'g1_q0.6', 'cap_N60', 'cap_N5', 'g1mon_q0.1', 'g1mon_q0.22',
          'g1mon_q0.3', 'capmon_N75', 'capmon_N60']:
    print(a, {k: round(x * 100, 2) for k, x in res['points'][a].items()})
for k, v in res['head'].items():
    print(k, ' '.join(f"{s}:{x['point'] * 100:+.2f}[{x['ci'][0] * 100:+.2f},{x['ci'][1] * 100:+.2f}]m{x['mde80'] * 100:.2f}"
                      for s, x in v.items()))
for k, v in res['spa'].items():
    if '|liq|' in k or 'g1|cap|dest' in k:
        print(k, 'RC', v['p_rc'], 'SPA', v['p_spa'], 'Trc', round(v['T_rc'] * 100, 2), 'maxt', round(max(v['t']), 2))
