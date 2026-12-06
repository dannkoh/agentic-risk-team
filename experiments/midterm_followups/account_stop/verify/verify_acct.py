"""Independent verifier for account_stop. Reads raw per-episode arm rows only; does not import or exec builder code.
Conventions follow liquidation_policy/analyze.py: w = min(1, 10 / trader's test-quarter episodes); 200 whole-trader
draws (default_rng(0)) and 200 calendar-day draws (default_rng(1)); interpolation along a frontier inside each draw;
the wider of the two 95% intervals. Implementation here aggregates per trader / per day and multiplies by draw counts.
python -B verify_acct.py -> verify/verify_out.json"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob, json, os
import numpy as np, pandas as pd

E = REPO_ROOT + '/experiments'
HERE = os.path.dirname(os.path.abspath(__file__))
SPLIT = int(pd.Timestamp('2024-10-01', tz='UTC').timestamp() * 1000)
END = int(pd.Timestamp('2025-01-01', tz='UTC').timestamp() * 1000)
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'end_ms', 'stopped_ms', 'destroyed', 'posted', 'ledger_net', 'liq_events',
        'liq_coll', 'cut_orders', 'cut_notional', 'increase_orders', 'increase_notional', 'exposure', 'policy_closes', 'policy_trims']


def rd(pat, keep=None):
    fs = sorted(glob.glob(pat)); assert len(fs) == 107, (pat, len(fs))
    t = pd.concat([pd.read_parquet(f, columns=COLS) for f in fs], ignore_index=True)
    return t if keep is None else t[t.arm.isin(keep)]

CAPS = [5, 7, 10, 15, 20, 30, 50, 75, 100]; XC = [60, 40, 25, 17, 12]
LV = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
acct = rd(f'{E}/midterm_followups/account_stop/work/arms_acct-*.parquet')
main = rd(f'{E}/liquidation_policy/work/arms_main-*.parquet', ['R0'] + [f'cap_N{n}' for n in CAPS] + [f'g1_q{q}' for q in LV])
team = rd(f'{E}/liquidation_policy/work/arms_team-*.parquet', ['mon_m5_15'] + [f'capmon_N{n}' for n in CAPS] + [f'g1mon_q{q}' for q in LV])
ext = rd(f'{E}/liquidation_policy/verify/work/arms_extra-*.parquet', [f'cap_N{n}' for n in XC])
cmx = rd(f'{E}/liquidation_policy/verify/work/arms_capmonx-*.parquet')
A = pd.concat([acct, main, team, ext, cmx], ignore_index=True)

chk = {}
# coverage / date window
for arm, g in acct.groupby('arm'):
    chk[f'coverage_{arm}'] = dict(rows=len(g), unique=int(g[['account', 'episode']].drop_duplicates().shape[0]),
                                  start_ok=bool((g.start_ms >= SPLIT).all()), end_ok=bool((g.end_ms <= END).all()),
                                  max_end=str(pd.Timestamp(g.end_ms.max(), unit='ms')))
r0 = A[A.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
assert len(r0) == 19421
key = pd.MultiIndex.from_frame(r0[['account', 'episode']])
for arm in A.arm.unique():
    g = A[A.arm == arm]
    assert len(g) == 19421 and g.set_index(['account', 'episode']).index.equals(g.set_index(['account', 'episode']).index.unique()), arm
    assert g.set_index(['account', 'episode']).reindex(key).destroyed.notna().all(), arm
    assert (g.start_ms >= SPLIT).all() and (g.end_ms <= END).all(), arm
chk['all_arms_19421_same_episodes'] = int(A.arm.nunique())

acc_u, tc = np.unique(r0.account.to_numpy(), return_inverse=True)
n_per = np.bincount(tc)
w = np.minimum(1.0, 10.0 / n_per[tc])
day_u, dc = np.unique(r0.start_ms.to_numpy() // 86_400_000, return_inverse=True)
rt, rdg = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.array([np.bincount(rt.integers(0, len(acc_u), len(acc_u)), minlength=len(acc_u)) for _ in range(200)], float)
Cd = np.array([np.bincount(rdg.integers(0, len(day_u), len(day_u)), minlength=len(day_u)) for _ in range(200)], float)


def tot(v):
    """weighted total: [point, 200 trader draws, 200 day draws] via per-group sums."""
    wv = w * np.asarray(v, float)
    st, sd = np.bincount(tc, wv, len(acc_u)), np.bincount(dc, wv, len(day_u))
    return np.concatenate([[wv.sum()], Ct @ st, Cd @ sd])

ONE = tot(np.ones(len(w)))
cache = {}


def col(arm, c):
    if arm not in cache:
        cache[arm] = A[A.arm == arm].set_index(['account', 'episode']).reindex(key)
    return cache[arm][c].to_numpy(float)

base = {c: col('R0', c) for c in ['destroyed', 'liq_events', 'exposure', 'increase_orders', 'increase_notional', 'ledger_net', 'liq_coll']}
TB = {c: tot(v) for c, v in base.items()}
M = {}


def m(arm):
    if arm in M:
        return M[arm]
    D, P, L = col(arm, 'destroyed'), col(arm, 'posted'), col(arm, 'liq_events')
    Pp = np.where(P > 0, P, 1.0)
    r = dict(liq_avoided=1 - tot(L) / TB['liq_events'], destroyed_pct=tot(D) / TB['destroyed'],
             half_lost=tot((P > 0) & (D >= 0.5 * P)) / ONE, mean_share=tot(np.where(P > 0, D / Pp, 0)) / ONE,
             orders_cut=tot(col(arm, 'cut_orders')) / TB['increase_orders'], notional_clipped=tot(col(arm, 'cut_notional')) / TB['increase_notional'],
             exposure_removed=1 - tot(col(arm, 'exposure')) / TB['exposure'], net_vs_R0_musd=(tot(col(arm, 'ledger_net')) - TB['ledger_net']) / 1e6,
             liq_coll_avoided=1 - tot(col(arm, 'liq_coll')) / TB['liq_coll'], episodes_stopped=tot(np.isfinite(col(arm, 'stopped_ms'))) / ONE,
             liq_per_episode=tot(L) / ONE)
    M[arm] = r
    return r


def ci(v, which):
    s = v[1:201] if which == 't' else v[201:]
    return [float(np.nanpercentile(s, 2.5)), float(np.nanpercentile(s, 97.5))]


def wide(v):
    a, b = ci(v, 't'), ci(v, 'd')
    return b if b[1] - b[0] > a[1] - a[0] else a

FAM = {'g1': ['R0'] + [f'g1_q{q}' for q in LV], 'cap_dense': ['R0'] + [f'cap_N{n}' for n in sorted(CAPS + XC)],
       'g1mon': ['mon_m5_15'] + [f'g1mon_q{q}' for q in LV], 'capmon_dense': ['mon_m5_15'] + [f'capmon_N{n}' for n in sorted(CAPS + XC)]}


def frontier_at(fam, xm, ym, xt):
    out = np.full(401, np.nan)
    xs = np.array([m(a)[xm] for a in FAM[fam]]); ys = np.array([m(a)[ym] for a in FAM[fam]])
    for r in range(401):
        o = np.argsort(xs[:, r], kind='stable'); x, y = xs[o, r], ys[o, r]
        if x[0] - 1e-9 <= xt[r] <= x[-1] + 1e-9:
            j = np.searchsorted(x, xt[r]); j = min(max(j, 1), len(x) - 1)
            x0, x1, y0, y1 = x[j - 1], x[j], y[j - 1], y[j]
            out[r] = y0 if x1 == x0 else y0 + (y1 - y0) * (xt[r] - x0) / (x1 - x0)
    return out


def matched(arm, fam, xm, ym, scale=100):
    iv = frontier_at(fam, xm, ym, m(arm)[xm]); d = m(arm)[ym] - iv
    return dict(arm=round(scale * m(arm)[ym][0], 2), frontier=round(scale * iv[0], 2), diff=round(scale * d[0], 2),
                ci=[round(scale * x, 2) for x in wide(d)], draws_nan=int(np.isnan(iv[1:]).sum()))


def pair(a, b, ym, scale=100):
    d = m(a)[ym] - m(b)[ym]
    return dict(a=round(scale * m(a)[ym][0], 2), b=round(scale * m(b)[ym][0], 2), diff=round(scale * d[0], 2), ci=[round(scale * x, 2) for x in wide(d)])

out = dict(checks=chk)
out['arm_points'] = {a: {k: dict(point=round(100 * v[0], 2) if not k.endswith('musd') else round(v[0], 3),
                                 ci=[round(100 * x, 2) for x in wide(v)] if not k.endswith('musd') else [round(x, 2) for x in wide(v)])
                         for k, v in m(a).items()} for a in ['acct_phi25', 'acct_phi50', 'acctmon_phi25', 'acctmon_phi50', 'R0', 'g1_q0.6', 'g1mon_q0.6']}
out['stopped_counts'] = {a: int(np.isfinite(col(a, 'stopped_ms')).sum()) for a in ['acct_phi25', 'acct_phi50', 'acctmon_phi25', 'acctmon_phi50']}
K = {}
for a in ['acct_phi25', 'acct_phi50']:
    for fam in ['g1', 'cap_dense']:
        K[f'{a}|{fam}|orders_cut'] = {ym: matched(a, fam, 'orders_cut', ym) for ym in ['liq_avoided', 'destroyed_pct', 'half_lost', 'exposure_removed', 'mean_share']}
for a in ['acctmon_phi25', 'acctmon_phi50']:
    for fam in ['g1mon', 'capmon_dense', 'g1']:
        K[f'{a}|{fam}|orders_cut'] = {ym: matched(a, fam, 'orders_cut', ym) for ym in ['liq_avoided', 'destroyed_pct', 'half_lost', 'exposure_removed']}
K['acct_phi25|g1|liq_avoided(harm)'] = {ym: matched('acct_phi25', 'g1', 'liq_avoided', ym) for ym in ['orders_cut', 'exposure_removed']}
K['g1_q0.1|cap_dense|orders_cut'] = {ym: matched('g1_q0.1', 'cap_dense', 'orders_cut', ym) for ym in ['liq_avoided']}
K['g1_q0.1|cap9|orders_cut'] = {}
FAM['cap9'] = ['R0'] + [f'cap_N{n}' for n in CAPS]
K['g1_q0.1|cap9|orders_cut'] = {ym: matched('g1_q0.1', 'cap9', 'orders_cut', ym) for ym in ['liq_avoided']}
out['matched'] = K
out['pairs'] = {'acct_phi50-g1_q0.6': {ym: pair('acct_phi50', 'g1_q0.6', ym) for ym in ['exposure_removed', 'liq_avoided', 'destroyed_pct']},
                'acct_phi50-R0': {ym: pair('acct_phi50', 'R0', ym) for ym in ['half_lost']},
                'net_vs_R0': {a: dict(point=round(m(a)['net_vs_R0_musd'][0], 2), ci=[round(x, 2) for x in wide(m(a)['net_vs_R0_musd'])])
                              for a in ['acct_phi25', 'acct_phi50', 'acctmon_phi25', 'acctmon_phi50']}}
# paper reference sanity: R0 liquidations per episode and destroyed, cap 60x, capmon 75x/60x, g1mon 0.1
out['paper_refs'] = dict(R0_liq_per_ep=round(m('R0')['liq_per_episode'][0], 4), R0_destroyed_musd=round(tot(col('R0', 'destroyed'))[0] / 1e6, 2),
                         mon_liq_avoided=round(100 * m('mon_m5_15')['liq_avoided'][0], 2),
                         cap60=[round(100 * m('cap_N60')['orders_cut'][0], 2), round(100 * m('cap_N60')['liq_avoided'][0], 2)],
                         capmon75=[round(100 * m('capmon_N75')['orders_cut'][0], 2), round(100 * m('capmon_N75')['liq_avoided'][0], 2)],
                         capmon60=[round(100 * m('capmon_N60')['orders_cut'][0], 2), round(100 * m('capmon_N60')['liq_avoided'][0], 2)],
                         g1mon_q0_1=[round(100 * m('g1mon_q0.1')['orders_cut'][0], 2), round(100 * m('g1mon_q0.1')['liq_avoided'][0], 2)],
                         g1_q0_1=[round(100 * m('g1_q0.1')['orders_cut'][0], 2), round(100 * m('g1_q0.1')['liq_avoided'][0], 2)])
json.dump(out, open(f'{HERE}/verify_out.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
