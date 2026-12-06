"""Independent verifier: test-quarter policy arm headlines, coverage, and effective number of trials.
Own code (not build_register.py / analyze.py functions). Conventions as analyze.py: w = min(1, 10/trader episodes),
trader bootstrap rng 0, day bootstrap rng 1, 200 draws each, wider 95% interval.
python3 -B v_arms.py
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob, json, os, time
import numpy as np, pandas as pd
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import squareform

t0 = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))
EXP = REPO_ROOT + '/experiments'
POL, MF = f'{EXP}/liquidation_policy', f'{EXP}/midterm_followups'
STAGES = [('main', f'{POL}/work/arms_main'), ('team', f'{POL}/work/arms_team'), ('match', f'{POL}/work/arms_match'),
          ('extra', f'{POL}/verify/work/arms_extra'), ('capmonx', f'{POL}/verify/work/arms_capmonx'),
          ('g4main', f'{MF}/g4_gate/work/arms_g4main'), ('g4team', f'{MF}/g4_gate/work/arms_g4team'),
          ('dense', f'{MF}/dense_caps/work/arms_dense'), ('acct', f'{MF}/account_stop/work/arms_acct'),
          ('cgate_gc', f'{MF}/collateral_gate/work/arms_cgate_gc'), ('cgate_ghge', f'{MF}/collateral_gate/work/arms_cgate_ghge')]
BUILDER = {'main', 'team', 'match', 'extra', 'capmonx'}
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'end_ms', 'liq_events', 'cut_orders', 'increase_orders', 'destroyed']
Q0, Q1 = 1727740800000, 1735689600000   # 2024-10-01, 2025-01-01 UTC
out = {}

per_arm = {}      # arm -> (stage, per-episode frame indexed by (account, episode))
cover = {}
first_stage = {}
reps = {}
for st, pre in STAGES:
    fs = sorted(glob.glob(pre + '-*.parquet'))
    d = pd.concat([pd.read_parquet(f, columns=COLS) for f in fs], ignore_index=True)
    cover[st] = dict(shards=len(fs), min_start=int(d.start_ms.min()), max_end=int(d.end_ms.max()),
                     starts_in_q=bool((d.start_ms >= Q0).all()), ends_in_q=bool((d.end_ms <= Q1).all()))
    for a, g in d.groupby('arm', sort=False):
        ep = g.groupby(['account', 'episode'])[['liq_events', 'cut_orders', 'increase_orders', 'destroyed', 'start_ms']].mean()
        nseed = g.seed.nunique()
        info = dict(stage=st, n_episodes=len(ep), n_rows=len(g), n_seeds=int(nseed))
        if a in first_stage:
            reps.setdefault(a, []).append((st, ep))
        else:
            first_stage[a] = st
            per_arm[a] = ep
        cover.setdefault('arms', {})[f'{st}:{a}'] = info
print('loaded', f'{time.time()-t0:.0f}s', flush=True)
# account_stop's R0chk is the as-traded replay again: a rescore of R0, not a new arm
reps.setdefault('R0', []).append(('acct:R0chk', per_arm.pop('R0chk')))
first_stage.pop('R0chk')

R0 = per_arm['R0']
idx = R0.index
n = len(idx)
acc = idx.get_level_values(0).to_numpy()
# trader cap weights, my own way via pandas value_counts
cnt = pd.Series(acc).map(pd.Series(acc).value_counts()).to_numpy()
w = np.minimum(1.0, 10.0 / cnt)
uacc, tcode = np.unique(acc, return_inverse=True)
day = (R0.start_ms.to_numpy() // 86_400_000).astype(np.int64)
uday, dcode = np.unique(day, return_inverse=True)
r_t, r_d = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.array([np.bincount(r_t.integers(0, len(uacc), len(uacc)), minlength=len(uacc)) for _ in range(200)])
Cd = np.array([np.bincount(r_d.integers(0, len(uday), len(uday)), minlength=len(uday)) for _ in range(200)])
Wt = Ct[:, tcode] * w     # 200 x n
Wd = Cd[:, dcode] * w

def ci(vt, vd):
    a = np.percentile(vt, [2.5, 97.5]); b = np.percentile(vd, [2.5, 97.5])
    return (b, 'day') if b[1] - b[0] > a[1] - a[0] else (a, 'trader')

L0 = R0.liq_events.to_numpy(float); I0 = R0.increase_orders.to_numpy(float)
heads = []
coverage_ok = {}
for a, ep in per_arm.items():
    ep = ep.reindex(idx)
    coverage_ok[a] = bool(ep.liq_events.notna().all()) and len(per_arm[a]) == n
    L = ep.liq_events.to_numpy(float); C = ep.cut_orders.to_numpy(float)
    la = 1 - (w @ L) / (w @ L0)
    oc = (w @ C) / (w @ I0)
    lat = 1 - (Wt @ L) / (Wt @ L0); lad = 1 - (Wd @ L) / (Wd @ L0)
    oct_ = (Wt @ C) / (Wt @ I0); ocd = (Wd @ C) / (Wd @ I0)
    (lo, hi), k = ci(lat, lad); (olo, ohi), ok = ci(oct_, ocd)
    heads.append(dict(arm=a, stage=first_stage[a], liq_avoided=la, lo=lo, hi=hi, wider=k, orders_cut=oc, oc_lo=olo, oc_hi=ohi,
                      liq_per_ep=(w @ L) / w.sum(), destroyed_musd=float(w @ ep.destroyed.to_numpy(float)) / 1e6))
H = pd.DataFrame(heads)
H.to_csv(f'{HERE}/v_headlines.csv', index=False)
out['n_episodes_R0'] = int(n)
out['coverage_all_arms_19421'] = all(coverage_ok.values())
out['coverage_failures'] = [a for a, v in coverage_ok.items() if not v]
out['coverage_by_stage'] = {k: v for k, v in cover.items() if k != 'arms'}
out['arm_episode_counts'] = sorted(set(v['n_episodes'] for v in cover['arms'].values()))
out['distinct_arms'] = len(per_arm)
out['distinct_builder'] = sum(first_stage[a] in BUILDER for a in per_arm)
out['distinct_followup'] = sum(first_stage[a] not in BUILDER for a in per_arm)
out['followup_by_stage'] = pd.Series([first_stage[a] for a in per_arm if first_stage[a] not in BUILDER]).value_counts().to_dict()
out['repeat_arms'] = {a: [s for s, _ in v] for a, v in reps.items()}
# rescores reproduce?
rr = {}
for a, v in reps.items():
    for st, ep in v:
        e = ep.reindex(idx)
        rr[f'{a}@{st}'] = float(np.nanmax(np.abs(e.liq_events.to_numpy(float) - per_arm[a].reindex(idx).liq_events.to_numpy(float)))) if e.liq_events.notna().all() else 'missing episodes'
out['rescore_max_abs_liq_diff'] = rr
out['R0_liq_per_episode'] = float(H.set_index('arm').loc['R0', 'liq_per_ep'])
out['R0_destroyed_musd_weighted'] = float(H.set_index('arm').loc['R0', 'destroyed_musd'])

# compare to published frontiers and to builder's headlines
cmp = {}
fr = pd.concat([pd.read_csv(f'{POL}/frontier.csv'), pd.read_csv(f'{POL}/verify/frontier_extra.csv')]).drop_duplicates('arm')
m = H.merge(fr[['arm', 'liq_avoided', 'orders_cut', 'liq_avoided_lo', 'liq_avoided_hi', 'liq_avoided_day_lo', 'liq_avoided_day_hi']], on='arm', suffixes=('', '_fr'))
cmp['frontier_builder'] = dict(n=len(m), max_liq=float((m.liq_avoided - m.liq_avoided_fr).abs().max()), max_oc=float((m.orders_cut - m.orders_cut_fr).abs().max()))
for nm, p in (('dense', f'{MF}/dense_caps/frontier_dense.csv'), ('cgate', f'{MF}/collateral_gate/frontier_cgate.csv')):
    f = pd.read_csv(p).drop_duplicates('arm')
    mm = H.merge(f[['arm', 'liq_avoided', 'orders_cut']], on='arm', suffixes=('', '_fr'))
    cmp[nm] = dict(n=len(mm), max_liq=float((mm.liq_avoided - mm.liq_avoided_fr).abs().max()), max_oc=float((mm.orders_cut - mm.orders_cut_fr).abs().max()))
B = pd.read_csv(f'{os.path.dirname(HERE)}/work/policy_arm_headlines.csv')
mb = H.merge(B, on='arm', suffixes=('', '_b'))
cmp['builder_headlines'] = dict(n=len(mb), n_builder_file=len(B), max_liq=float((mb.liq_avoided - mb.liq_avoided_b).abs().max()),
                                max_oc=float((mb.orders_cut - mb.orders_cut_b).abs().max()),
                                max_lo=float((mb.lo - mb.liq_avoided_lo).abs().max()), max_hi=float((mb.hi - mb.liq_avoided_hi).abs().max()),
                                max_oclo=float((mb.oc_lo - mb.orders_cut_lo).abs().max()), max_ochi=float((mb.oc_hi - mb.orders_cut_hi).abs().max()),
                                stage_mismatch=[r.arm for r in mb.itertuples() if r.stage != r.stage_b])
out['comparisons'] = cmp
print(json.dumps(cmp, indent=1, default=str), flush=True)

# ------------------------------------------------ effective number of trials (own implementation)
def corr_w(Y, wt):
    C = np.cov(Y, rowvar=False, aweights=wt)
    sd = np.sqrt(np.diag(C))
    return C / np.outer(sd, sd)

def estimators(R):
    ev = np.linalg.eigvalsh(R)
    ev = np.where(ev < 0, 0, ev)
    M = R.shape[0]
    nyh = 1 + (M - 1) * (1 - ev.var(ddof=1) / M)
    liji = float(sum((1.0 if e >= 1 else 0.0) + (e - np.floor(e)) for e in ev))
    gal = ev.sum() and (np.sqrt(ev).sum() ** 2) / ev.sum()
    s = np.sort(ev)[::-1]
    simplem = int(np.argmax(np.cumsum(s) / s.sum() >= 0.995) + 1)
    D = 1 - R
    D = (D + D.T) / 2
    np.fill_diagonal(D, 0)
    Z = linkage(squareform(np.maximum(D, 0), checks=False), 'average')
    cl = {c: int(len(set(fcluster(Z, 1 - c, 'distance')))) for c in (0.99, 0.95, 0.9, 0.8, 0.5)}
    return dict(nyholt=nyh, li_ji=liji, galwey=gal, simpleM_995=simplem, **{f'cl{c}': v for c, v in cl.items()})

def eff(names, boot=True):
    Y = np.column_stack([L0 - per_arm[a].reindex(idx).liq_events.to_numpy(float) for a in names])
    var = np.cov(Y, rowvar=False, aweights=w).diagonal()
    keep = [a for a, v in zip(names, var) if v > 0]
    drop = [a for a, v in zip(names, var) if not v > 0]
    Y = Y[:, var > 0]
    res = dict(M=len(keep), dropped=drop, point=estimators(corr_w(Y, w)))
    if boot:
        bt = [estimators(corr_w(Y, Wt[i])) for i in range(200)]
        bd = [estimators(corr_w(Y, Wd[i])) for i in range(200)]
        iv = {}
        for k in res['point']:
            a = np.quantile([b[k] for b in bt], [0.025, 0.975]); b = np.quantile([b[k] for b in bd], [0.025, 0.975])
            iv[k] = ((b, 'day') if b[1] - b[0] > a[1] - a[0] else (a, 'trader'))
            iv[k] = [round(float(iv[k][0][0]), 2), round(float(iv[k][0][1]), 2), iv[k][1]]
        res['ci'] = iv
    return res

pol = [a for a in per_arm if a != 'R0']
out['n_policy_arms'] = len(pol)
E = {}
E['all'] = eff(pol)
print('all', E['all'], f'{time.time()-t0:.0f}s', flush=True)
E['no_chance_oracle'] = eff([a for a in pol if not a.startswith(('chance', 'oracle'))])
E['gates'] = eff([a for a in pol if a.split('_')[0] in ('g1', 'g2', 'g3', 'g4', 'g1e', 'g2e', 'gc', 'gh', 'ge')])
builder_pol = [a for a in pol if first_stage[a] in BUILDER]
out['n_builder_policy_arms'] = len(builder_pol)
E['builder'] = eff(builder_pol)
# alternative: drop seed averaging? no. Sensitivity: unweighted correlation for the full set (point only)
Y = np.column_stack([L0 - per_arm[a].reindex(idx).liq_events.to_numpy(float) for a in pol])
v = Y.var(0); Yk = Y[:, v > 0]
E['all_unweighted_point'] = estimators(np.corrcoef(Yk, rowvar=False))
out['effective'] = E
# mean off-diagonal correlation for builder arms
Yb = np.column_stack([L0 - per_arm[a].reindex(idx).liq_events.to_numpy(float) for a in builder_pol])
Yb = Yb[:, np.cov(Yb, rowvar=False, aweights=w).diagonal() > 0]
Rb = corr_w(Yb, w)
out['mean_offdiag_builder'] = float((Rb.sum() - np.trace(Rb)) / (Rb.size - len(Rb)))
json.dump(out, open(f'{HERE}/v_arms.json', 'w'), indent=1, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o))
print(json.dumps({k: v for k, v in out.items() if k not in ('comparisons',)}, indent=1, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o))[:12000])
print('done', f'{time.time()-t0:.0f}s')
