"""Effective number of independent trials among the test-quarter policy arms (liquidation_policy, every arm replayed
on all 19,421 test-quarter episodes: work/arms_{main,team,match}-*.parquet and verify/work/arms_{extra,capmonx}-*.parquet).

Per arm and episode: liq_events (venue liquidation events), and destroyed (USD of posted collateral destroyed).
Chance / oracle arms with several seeds are averaged per episode first (as in analyze.py).
Weights w = min(1, 10 / trader's test-quarter episodes) and the trader and calendar-day bootstraps (200 draws each,
rng seeds 0 and 1, multiplicity weights) are those of liquidation_policy/analyze.py.

Outcomes whose arm-by-arm weighted Pearson correlation is used:
  L   = per-episode liquidation count (levels, as the task suggests)
  dL  = R0 count minus arm count (the per-episode liquidations avoided: the quantity every arm is tested on)
  dD  = R0 destroyed minus arm destroyed (USD), a robustness outcome
Estimators of the effective number M_eff of M correlated tests, from the eigenvalues of the correlation matrix:
  Nyholt (2004): 1 + (M - 1) (1 - Var(lambda) / M)
  Li and Ji (2005): sum_i [ 1{lambda_i >= 1} + (lambda_i - floor(lambda_i)) ]
  Galwey (2009): (sum sqrt(lambda+))^2 / sum lambda+
  Gao et al. (2008) simpleM: number of eigenvalues needed to explain 99.5% of the variance
and clusters: average-linkage hierarchical clustering on 1 - rho, cut at rho = 0.99, 0.95, 0.9, 0.8, 0.7, 0.5
(number of clusters whose members correlate at least rho on average).
Run: python3 -B effective_trials.py
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import os
import sys
import time

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

HERE = os.path.dirname(os.path.abspath(__file__))
POL = REPO_ROOT + '/experiments/liquidation_policy'
SOURCES = {'main': f'{POL}/work/arms_main-*.parquet', 'team': f'{POL}/work/arms_team-*.parquet',
           'match': f'{POL}/work/arms_match-*.parquet', 'extra': f'{POL}/verify/work/arms_extra-*.parquet',
           'capmonx': f'{POL}/verify/work/arms_capmonx-*.parquet'}
DAY = 86_400_000
DRAWS = 200
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'liq_events', 'destroyed']
t0 = time.time()

frames, stage_of = [], {}
for stage, pat in SOURCES.items():
    files = sorted(glob.glob(pat))
    assert len(files) == 107, (stage, len(files))
    d = pd.concat([pd.read_parquet(f, columns=COLS) for f in files], ignore_index=True)
    for a in d.arm.unique():
        stage_of[a] = stage
    frames.append(d)
allrows = pd.concat(frames, ignore_index=True)
print(f'read {len(allrows):,} rows, {allrows.arm.nunique()} arms, {time.time() - t0:.0f}s', flush=True)

R0 = allrows[allrows.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
EPI = pd.MultiIndex.from_frame(R0[['account', 'episode']])
n_ep = len(R0)
assert n_ep == 19421, n_ep
accounts, tcode = np.unique(R0.account, return_inverse=True)
w = np.minimum(1.0, 10.0 / np.bincount(tcode)[tcode])
days, dcode = np.unique(R0.start_ms // DAY, return_inverse=True)
rng_t, rng_d = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.stack([np.bincount(rng_t.integers(0, len(accounts), len(accounts)), minlength=len(accounts)) for _ in range(DRAWS)])
Cd = np.stack([np.bincount(rng_d.integers(0, len(days), len(days)), minlength=len(days)) for _ in range(DRAWS)])
W = np.vstack([w[None, :], Ct[:, tcode] * w, Cd[:, dcode] * w])   # row 0 point, 1..200 trader, 201..400 day

arms = [a for a in allrows.arm.unique()]
L, D = {}, {}
for a, g in allrows.groupby('arm', sort=False):
    if g.seed.nunique() > 1 or len(g) > n_ep:
        g = g.groupby(['account', 'episode'], sort=False)[['liq_events', 'destroyed']].mean().reset_index()
    g = g.set_index(['account', 'episode']).reindex(EPI)
    assert g.liq_events.notna().all(), a
    L[a], D[a] = g.liq_events.to_numpy(float), g.destroyed.to_numpy(float)
policy_arms = [a for a in arms if a != 'R0']
print('arms', len(arms), 'policy arms (excluding R0)', len(policy_arms), flush=True)


def wcorr(Y, wt):
    """Weighted Pearson correlation of the columns of Y (episodes x arms)."""
    s = wt.sum()
    mu = wt @ Y / s
    Z = Y - mu
    C = (Z * wt[:, None]).T @ Z / s
    sd = np.sqrt(np.diag(C))
    ok = sd > 0
    R = np.full_like(C, np.nan)
    R[np.ix_(ok, ok)] = C[np.ix_(ok, ok)] / np.outer(sd[ok], sd[ok])
    return R, ok


def meff(R):
    lam = np.clip(np.linalg.eigvalsh(R), 0, None)
    M = len(lam)
    ny = 1 + (M - 1) * (1 - np.var(lam, ddof=1) / M)
    liji = float(np.sum((lam >= 1) + (lam - np.floor(lam))))
    gal = float(np.sum(np.sqrt(lam)) ** 2 / np.sum(lam))
    cs = np.cumsum(np.sort(lam)[::-1]) / np.sum(lam)
    simple = int(np.searchsorted(cs, 0.995) + 1)
    return dict(nyholt=float(ny), li_ji=liji, galwey=gal, simpleM_995=simple)


CUTS = (0.99, 0.95, 0.9, 0.8, 0.7, 0.5)


def clusters(R, names):
    Dm = 1 - R
    np.fill_diagonal(Dm, 0)
    Dm = (Dm + Dm.T) / 2
    Z = linkage(squareform(np.clip(Dm, 0, None), checks=False), method='average')
    out, members = {}, {}
    for c in CUTS:
        lab = fcluster(Z, t=1 - c, criterion='distance')
        out[str(c)] = int(lab.max())
        members[str(c)] = {int(k): [names[i] for i in np.where(lab == k)[0]] for k in np.unique(lab)}
    return out, members


def analyse(name, Ymat, names):
    pts = {}
    R, ok = wcorr(Ymat, W[0])
    keep = [n for n, k in zip(names, ok) if k]
    dropped = [n for n, k in zip(names, ok) if not k]
    Rk = R[np.ix_(ok, ok)]
    pts['M'] = int(ok.sum())
    pts['dropped_zero_variance'] = dropped
    pts.update(meff(Rk))
    cl, mem = clusters(Rk, keep)
    pts['clusters'] = cl
    off = Rk[np.triu_indices_from(Rk, 1)]
    pts['offdiag_corr'] = dict(mean=float(off.mean()), median=float(np.median(off)), p05=float(np.quantile(off, 0.05)),
                               p95=float(np.quantile(off, 0.95)), min=float(off.min()))
    draws = {k: [] for k in ('nyholt', 'li_ji', 'galwey', 'simpleM_995')}
    cdraws = {str(c): [] for c in CUTS}
    for r in range(1, 1 + 2 * DRAWS):
        Rb, okb = wcorr(Ymat[:, ok], W[r])
        Rb = Rb[np.ix_(okb, okb)]
        m = meff(Rb)
        for k in draws:
            draws[k].append(m[k])
        cc, _ = clusters(Rb, [n for n, k2 in zip(keep, okb) if k2])
        for c in CUTS:
            cdraws[str(c)].append(cc[str(c)])
    ci = {}
    for k, v in list(draws.items()) + [('clusters_' + c, v) for c, v in cdraws.items()]:
        v = np.asarray(v, float)
        t = np.quantile(v[:DRAWS], [0.025, 0.975]).tolist()
        d = np.quantile(v[DRAWS:], [0.025, 0.975]).tolist()
        ci[k] = dict(trader=t, day=d, wider='day' if (d[1] - d[0]) > (t[1] - t[0]) else 'trader',
                     reported=d if (d[1] - d[0]) > (t[1] - t[0]) else t)
    pts['intervals'] = ci
    print(name, {k: pts[k] for k in ('M', 'nyholt', 'li_ji', 'galwey', 'simpleM_995')}, pts['clusters'],
          f'{time.time() - t0:.0f}s', flush=True)
    return pts, mem, Rk, keep


out, members = {}, {}
Lmat = np.column_stack([L[a] for a in arms])
out['L_levels_all_104'], members['L_levels_all_104'], RL, kL = analyse('L levels (104 incl. R0)', Lmat, arms)
dL = np.column_stack([L['R0'] - L[a] for a in policy_arms])
out['dL_avoided_103'], members['dL_avoided_103'], RdL, kdL = analyse('dL = R0 - arm (103)', dL, policy_arms)
dD = np.column_stack([D['R0'] - D[a] for a in policy_arms])
out['dD_destroyed_avoided_103'], members['dD_destroyed_avoided_103'], _, _ = analyse('dD = R0 - arm destroyed (103)', dD, policy_arms)

# subsets that a reader may want separately: gate arms only (g1, g2, g3, embargo gates: 40) and gate+monitor (24)
gates = [a for a in policy_arms if a.split('_')[0] in ('g1', 'g2', 'g3', 'g1e', 'g2e')]
dLg = np.column_stack([L['R0'] - L[a] for a in gates])
out['dL_gates_only'], members['dL_gates_only'], _, _ = analyse(f'dL gates only ({len(gates)})', dLg, gates)
nocontrol = [a for a in policy_arms if not a.startswith(('chance', 'oracle'))]
dLn = np.column_stack([L['R0'] - L[a] for a in nocontrol])
out['dL_policies_no_chance_oracle'], members['dL_policies_no_chance_oracle'], _, _ = analyse(
    f'dL policies without chance/oracle ({len(nocontrol)})', dLn, nocontrol)

out['meta'] = dict(episodes=int(n_ep), traders=int(len(accounts)), days=int(len(days)), draws_each=DRAWS,
                   weights='w = min(1, 10 / trader test-quarter episodes)', arms=arms, stage_of=stage_of,
                   sources=SOURCES, seconds=round(time.time() - t0, 1))
json.dump(out, open(f'{HERE}/work/effective_trials.json', 'w'), indent=1)
json.dump(members, open(f'{HERE}/work/effective_trials_clusters.json', 'w'), indent=1)
pd.DataFrame(RdL, index=kdL, columns=kdL).to_csv(f'{HERE}/work/corr_dL_avoided.csv')
pd.DataFrame(RL, index=kL, columns=kL).to_csv(f'{HERE}/work/corr_L_levels.csv')
print('done', f'{time.time() - t0:.0f}s')
