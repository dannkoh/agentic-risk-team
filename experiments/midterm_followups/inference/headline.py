"""Parts (1) and (2): the paper's headline paired differences under five resampling schemes (2,000 draws each), the
minimum detectable effect at 80% power, and White's reality check / Hansen's SPA over the eight G1 thresholds.

Conventions copied from liquidation_policy/analyze.py (and verify/indep_headline.py, verify/team_dense.py):
  * weights w = min(1, 10 / the trader's test-quarter episodes); every arm on the same 19,421 episodes;
  * a bootstrap draw multiplies w by the number of times each episode's cluster is drawn; every measure of every arm is
    recomputed on the same draw (paired);
  * liq_avoided = 1 - sum(w L_arm) / sum(w L_R0); destroyed_pct = sum(w D_arm) / sum(w D_R0); half_lost = weighted share of
    episodes with destroyed >= 0.5 x posted; orders_cut = sum(w cut_orders) / sum(w increase_orders of R0);
    notional_clipped likewise;
  * matched comparison: inside each draw, the frontier family's harm is linearly interpolated (np.interp after a stable
    sort on the cost) at the arm's cost in that draw; NaN when outside the family's range; percentile intervals
    (nanpercentile 2.5 / 97.5).
Frontiers: cap_dense = R0 + caps N = 100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5 (the verifier's corrected
14-point frontier); cap_builder = R0 + the builder's 9 caps (sensitivity); capmon_dense = monitor alone + the 14 cap +
monitor arms.

Schemes (all 2,000 draws, numpy default_rng with the seed listed):
  trader  : whole traders drawn with replacement (9,176 clusters), seed 101
  day     : calendar days of episode start drawn with replacement (92 clusters), seed 102
  mbb3    : moving-block bootstrap of days (Kunsch), blocks of 3 consecutive days, 31 blocks drawn from the 90 possible
            starts, concatenated and truncated to 92 days, seed 103
  mbb5    : same with blocks of 5 days, 19 blocks from 88 starts, seed 104
  twoway  : two-way trader x day cluster bootstrap (Owen 2007 'pigeonhole' / product-weight bootstrap): independent
            trader multiplicities (seed 105) and day multiplicities (seed 106); an episode's multiplicity is the product.
            Known to be conservative: the episode-level (trader x day interaction) variance enters about three times.
  cell    : trader x day cells drawn with replacement (seed 107); used only for the Cameron-Gelbach-Miller (2011)
            two-way variance V_trader + V_day - V_cell (reported as 'twoway_cgm', normal interval point +- 1.96 SD;
            if the combination is not positive, max(V_trader, V_day) is used, and this is flagged)
  episode : episodes drawn with replacement (seed 108): the naive reference that ignores clustering
MDE at 80% power, two-sided 5%: (z_0.975 + z_0.80) x bootstrap SD = 2.8016 x SD (normal approximation).

python -B headline.py -> work/headline.json, work/draws_<scheme>.npz
"""
import json
import os
import sys
import time

import numpy as np
from scipy import stats as sst

HERE = os.path.dirname(os.path.abspath(__file__))
P = np.load(f'{HERE}/work/panel.npz')
ARMS = list(P['arms'])
J = {a: i for i, a in enumerate(ARMS)}
tcode, dcode, w = P['tcode'], P['dcode'], P['w']
n, NT, ND = len(w), int(tcode.max() + 1), int(dcode.max() + 1)
DRAWS = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
LV = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
HEAD_G1 = ['0.06', '0.1', '0.15', '0.22', '0.3']        # 9.1, 14.9, 22.4, 33.5, 47.2% of orders cut
HEAD_TEAM = ['0.1', '0.22', '0.3']                       # 12.9, 30.0, 45.0%
CAPS_D = [100, 75, 60, 50, 40, 30, 25, 20, 17, 15, 12, 10, 7, 5]
CAPS_B = [100, 75, 50, 30, 20, 15, 10, 7, 5]
FAM = {'cap_dense': ['R0'] + [f'cap_N{c}' for c in CAPS_D], 'cap_builder': ['R0'] + [f'cap_N{c}' for c in CAPS_B],
       'capmon_dense': ['mon_m5_15'] + [f'capmon_N{c}' for c in CAPS_D]}
HARM = ['liq_avoided', 'destroyed_pct', 'half_lost']
Z80 = float(sst.norm.ppf(0.975) + sst.norm.ppf(0.80))


def counts_iid(rng, k):
    return np.stack([np.bincount(rng.integers(0, k, k), minlength=k) for _ in range(DRAWS)]).astype(float)


def counts_mbb(rng, k, b):
    starts = k - b + 1
    nb = int(np.ceil(k / b))
    out = np.empty((DRAWS, k))
    for r in range(DRAWS):
        s = rng.integers(0, starts, nb)
        days = (s[:, None] + np.arange(b)[None, :]).ravel()[:k]
        out[r] = np.bincount(days, minlength=k)
    return out


def multipliers(scheme):
    if scheme == 'trader':
        return counts_iid(np.random.default_rng(101), NT)[:, tcode]
    if scheme == 'day':
        return counts_iid(np.random.default_rng(102), ND)[:, dcode]
    if scheme == 'mbb3':
        return counts_mbb(np.random.default_rng(103), ND, 3)[:, dcode]
    if scheme == 'mbb5':
        return counts_mbb(np.random.default_rng(104), ND, 5)[:, dcode]
    if scheme == 'twoway':
        return counts_iid(np.random.default_rng(105), NT)[:, tcode] * counts_iid(np.random.default_rng(106), ND)[:, dcode]
    if scheme == 'cell':
        return counts_iid(np.random.default_rng(107), NC)[:, ccode]
    if scheme == 'episode':
        return counts_iid(np.random.default_rng(108), n)
    raise ValueError(scheme)


_cells, ccode = np.unique(tcode.astype(np.int64) * 1000 + dcode, return_inverse=True)
NC = len(_cells)
UNITS = {'trader': NT, 'day': ND, 'mbb3': ND, 'mbb5': ND, 'twoway': ND, 'cell': NC, 'episode': n}
SCHEMES = ['trader', 'day', 'mbb3', 'mbb5', 'twoway', 'cell', 'episode']


def metrics(X):
    """X: rows x episodes weights. Returns dict measure -> rows x arms."""
    L, D, H = X @ P['liq'], X @ P['dest'], X @ P['half']
    CO, CN = X @ P['cut_o'], X @ P['cut_n']
    I0, N0, SW = X @ P['inc_o'], X @ P['inc_n'], X.sum(1)
    r0 = J['R0']
    return dict(liq_avoided=1 - L / L[:, [r0]], destroyed_pct=D / D[:, [r0]], half_lost=H / SW[:, None],
                orders_cut=CO / I0[:, None], notional_clipped=CN / N0[:, None])


EXTRAP = {}


def interp(M, fam, xm, ym, xt, extrap=False, tag=None):
    """analyze.py's interpolation; with extrap=True a target beyond the family's highest cost is linearly extrapolated
    along the family's last segment (used only for the SPA / reality check, where every draw must be defined)."""
    cols = [J[a] for a in FAM[fam]]
    xs, ys = M[xm][:, cols], M[ym][:, cols]
    out = np.full(len(xt), np.nan)
    nx, dmax = 0, 0.0
    for r in range(len(xt)):
        o = np.argsort(xs[r], kind='stable')
        xr, yr = xs[r][o], ys[r][o]
        if xr[0] - 1e-9 <= xt[r] <= xr[-1] + 1e-9:
            out[r] = np.interp(xt[r], xr, yr)
        elif extrap and xt[r] > xr[-1]:
            out[r] = yr[-1] + (xt[r] - xr[-1]) * (yr[-1] - yr[-2]) / (xr[-1] - xr[-2])
            nx, dmax = nx + 1, max(dmax, float(xt[r] - xr[-1]))
    if extrap and tag is not None:
        EXTRAP[tag] = dict(draws_extrapolated=nx, max_cost_beyond_last_point=dmax)
    return out


def comparisons(M):
    """Every paired difference needed, per row. Keys arm|family|cost|harm; suffix |x = with end extrapolation."""
    C = {}
    for q in LV:
        a = f'g1_q{q}'
        for fam in ('cap_dense', 'cap_builder'):
            for xm in ('orders_cut', 'notional_clipped'):
                xt = M[xm][:, J[a]]
                for ym in HARM:
                    k = f'{a}|{fam}|{xm}|{ym}'
                    C[k] = M[ym][:, J[a]] - interp(M, fam, xm, ym, xt)
                    C[k + '|x'] = M[ym][:, J[a]] - interp(M, fam, xm, ym, xt, True, k)
        am = f'g1mon_q{q}'
        for xm in ('orders_cut', 'notional_clipped'):
            xt = M[xm][:, J[am]]
            for ym in HARM:
                k = f'{am}|capmon_dense|{xm}|{ym}'
                C[k] = M[ym][:, J[am]] - interp(M, 'capmon_dense', xm, ym, xt)
                C[k + '|x'] = M[ym][:, J[am]] - interp(M, 'capmon_dense', xm, ym, xt, True, k)
    return C


def summarize(d):
    b = d[1:]
    ok = np.isfinite(b)
    sd = float(np.nanstd(b, ddof=1))
    lo, hi = (float(np.nanpercentile(b, 2.5)), float(np.nanpercentile(b, 97.5))) if ok.any() else (np.nan, np.nan)
    return dict(point=float(d[0]), ci=[lo, hi], sd=sd, mde80=Z80 * sd, nan_draws=int((~ok).sum()),
                p_two_sided_normal=float(2 * sst.norm.sf(abs(d[0]) / sd)) if sd > 0 else None)


def spa(dbar, Db, n_units, names):
    """White (2000) reality check and Hansen (2005) SPA (lower / consistent / upper) for H0: max_k mu_k <= 0.
    dbar: K point differences (positive = G1 better). Db: draws x K bootstrap replicates of the same statistics.
    The bootstrap replicate d*_k - g(dbar_k) plays the role of Hansen's recentred bootstrap mean; omega_k = bootstrap SD."""
    keep = np.isfinite(Db).all(1)
    Db = Db[keep]
    om = Db.std(0, ddof=1)
    t = dbar / om
    T_rc = float(dbar.max())
    Trc_b = (Db - dbar).max(1)
    p_rc = float((Trc_b >= T_rc).mean())
    T_spa = float(max(t.max(), 0.0))
    thr = np.sqrt(2 * np.log(np.log(n_units)))
    g = dict(l=np.maximum(dbar, 0.0), c=dbar * (t >= -thr), u=dbar)
    ps = {}
    for k, gk in g.items():
        Tb = np.maximum(((Db - gk) / om).max(1), 0.0)
        ps[k] = float((Tb >= T_spa).mean()) if T_spa > 0 else 1.0
    return dict(draws_used=int(keep.sum()), T_rc=T_rc, p_rc=p_rc, T_spa=T_spa, t_stats=[float(x) for x in t],
                omega=[float(x) for x in om], p_spa_l=ps['l'], p_spa_c=ps['c'], p_spa_u=ps['u'], recentre_threshold_t=float(thr),
                n_units=int(n_units), thresholds=list(names), best_threshold=names[int(np.argmax(t))])


if __name__ == '__main__':
    t0 = time.time()
    res = dict(draws=DRAWS, z80=Z80, episodes=int(n), traders=NT, days=ND, cells=NC, schemes={}, spa={})
    points = None
    for scheme in SCHEMES:
        Mul = multipliers(scheme)
        X = np.vstack([w[None, :], Mul * w[None, :]])
        del Mul
        M = metrics(X)
        del X
        C = comparisons(M)
        np.savez_compressed(f'{HERE}/work/draws_{scheme}.npz', **{k.replace('|', '__'): v for k, v in C.items()},
                            **{f'M__{m}': v for m, v in M.items()})
        res['schemes'][scheme] = {k: summarize(v) for k, v in C.items() if not k.endswith('|x')}
        if points is None:
            points = {m: {a: float(M[m][0, J[a]]) for a in ARMS} for m in M}
        # SPA / reality check over the 8 G1 thresholds (end-extrapolated where needed, so every draw is defined);
        # also over the 7 thresholds q <= 0.45 with analyze.py's interpolation only. Positive = G1 better.
        S = {}
        EXTRAP.clear()
        hi8 = [LV.index(q) for q in ('0.22', '0.3', '0.45', '0.6')]
        for fam_g, fam, arm in (('g1', 'cap_dense', 'g1'), ('g1', 'cap_builder', 'g1'), ('g1mon', 'capmon_dense', 'g1mon')):
            for xm in ('orders_cut', 'notional_clipped'):
                for ym in HARM:
                    sign = 1.0 if ym == 'liq_avoided' else -1.0           # fewer destroyed / fewer half-lost is better
                    D8 = np.stack([sign * C[f'{arm}_q{q}|{fam}|{xm}|{ym}|x'] for q in LV], 1)
                    D7 = np.stack([sign * C[f'{arm}_q{q}|{fam}|{xm}|{ym}'] for q in LV[:7]], 1)
                    S[f'{arm}_beats|{fam}|{xm}|{ym}|8'] = spa(D8[0], D8[1:], UNITS[scheme], LV)
                    S[f'other_beats|{fam}|{xm}|{ym}|8'] = spa(-D8[0], -D8[1:], UNITS[scheme], LV)
                    S[f'{arm}_beats|{fam}|{xm}|{ym}|7'] = spa(D7[0], D7[1:], UNITS[scheme], LV[:7])
                    S[f'other_beats|{fam}|{xm}|{ym}|7'] = spa(-D7[0], -D7[1:], UNITS[scheme], LV[:7])
                    S[f'{arm}_beats_q>=0.22|{fam}|{xm}|{ym}|4'] = spa(D8[0, hi8], D8[1:, hi8], UNITS[scheme], [LV[i] for i in hi8])
        res.setdefault('extrapolation', {})[scheme] = {k: v for k, v in EXTRAP.items() if v['draws_extrapolated'] > 0}
        res['spa'][scheme] = S
        print(scheme, f'{time.time() - t0:.0f}s', flush=True)
    res['points'] = points
    # Cameron-Gelbach-Miller two-way variance from the one-way bootstrap variances
    cg = {}
    for k in res['schemes']['trader']:
        vt, vd, vc = (res['schemes'][s_][k]['sd'] ** 2 for s_ in ('trader', 'day', 'cell'))
        v = vt + vd - vc
        fixed = not (v > 0)
        v = max(vt, vd) if fixed else v
        sd = float(np.sqrt(v))
        pt = res['schemes']['trader'][k]['point']
        cg[k] = dict(point=pt, ci=[pt - 1.959964 * sd, pt + 1.959964 * sd], sd=sd, mde80=Z80 * sd, nan_draws=None,
                     p_two_sided_normal=float(2 * sst.norm.sf(abs(pt) / sd)) if sd > 0 else None, nonpositive_fixed=bool(fixed))
    res['schemes']['twoway_cgm'] = cg
    json.dump(res, open(f'{HERE}/work/headline.json', 'w'), indent=1)
    # quick print of the headline rows
    for q in HEAD_G1:
        k = f'g1_q{q}|cap_dense|orders_cut|liq_avoided'
        print(k, f"oc={points['orders_cut'][f'g1_q{q}']:.4f}", ' '.join(
            f"{s}:{res['schemes'][s][k]['point'] * 100:+.2f}[{res['schemes'][s][k]['ci'][0] * 100:+.2f},{res['schemes'][s][k]['ci'][1] * 100:+.2f}]"
            for s in res['schemes']))
    for q in HEAD_TEAM:
        k = f'g1mon_q{q}|capmon_dense|orders_cut|liq_avoided'
        print(k, f"oc={points['orders_cut'][f'g1mon_q{q}']:.4f}", ' '.join(
            f"{s}:{res['schemes'][s][k]['point'] * 100:+.2f}[{res['schemes'][s][k]['ci'][0] * 100:+.2f},{res['schemes'][s][k]['ci'][1] * 100:+.2f}]"
            for s in res['schemes']))
    for s in res['spa']:
        for kk in ('g1_beats|cap_dense|orders_cut|liq_avoided|8', 'g1_beats|cap_dense|orders_cut|liq_avoided|7', 'g1_beats_q>=0.22|cap_dense|orders_cut|liq_avoided|4', 'other_beats|cap_dense|orders_cut|liq_avoided|8'):
            r = res['spa'][s][kk]
            print(s, kk, r['draws_used'], 'RC p', r['p_rc'], 'SPA l/c/u', r['p_spa_l'], r['p_spa_c'], r['p_spa_u'])
    print(json.dumps(res['extrapolation']['trader']))
    print('total', f'{time.time() - t0:.0f}s')
