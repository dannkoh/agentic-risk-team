"""Verifier: independent recomputation of the headline numbers from the per-episode arm rows (own code, not analyze.py).

R0 totals; G1 - leg cap (cap frontier interpolated at G1's orders cut and at its notional clipped), G1 - G2, G1 - G3,
paired inside a 200-draw whole-trader bootstrap (own seed 12345) and a 200-draw calendar-day bootstrap (seed 54321).
python -B verify/indep_headline.py [workdir]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import sys
import json
import numpy as np
import pandas as pd

WD = sys.argv[1] if len(sys.argv) > 1 else 'work'
EXTRA = sys.argv[2] if len(sys.argv) > 2 else None
cols = ['account', 'episode', 'arm', 'seed', 'start_ms', 'destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional',
        'increase_orders', 'increase_notional']
fr = []
for st in ('main',) + ((EXTRA,) if EXTRA else ()):
    files = sorted(glob.glob(f'{WD if st == "main" else "verify/work"}/arms_{st}-*.parquet'))
    assert len(files) == 107, (st, len(files))
    fr.append(pd.concat([pd.read_parquet(p, columns=cols) for p in files], ignore_index=True))
    print(st, len(files), 'files')
df = pd.concat(fr, ignore_index=True)
ep = df[df.arm == 'R0'][['account', 'episode', 'start_ms']].sort_values(['account', 'episode']).reset_index(drop=True)
n = len(ep)
key = pd.MultiIndex.from_frame(ep[['account', 'episode']])
piv = {}
for c in ['destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional', 'increase_orders', 'increase_notional']:
    p = df.pivot_table(index=['account', 'episode'], columns='arm', values=c, aggfunc='mean').reindex(key)
    assert p.notna().all().all(), c
    piv[c] = p
arms = list(piv['destroyed'].columns)
import os
if os.environ.get('WDEV'):   # sensitivity: count the trader's episodes over the whole development period (real_collateral static)
    stc = pd.concat([pd.read_parquet(p, columns=['account']) for p in sorted(glob.glob(REPO_ROOT + '/experiments/real_collateral/work/static-*.parquet'))])
    cnt = ep.account.map(stc.account.value_counts()).to_numpy()
else:
    cnt = ep.groupby('account').episode.transform('size').to_numpy()
w = np.minimum(1.0, 10.0 / cnt)
tr = pd.factorize(ep.account)[0]
dy = pd.factorize(ep.start_ms // 86_400_000)[0]
rs = np.random.default_rng(12345)
rd = np.random.default_rng(54321)
WT = np.array([np.bincount(rs.integers(0, tr.max() + 1, tr.max() + 1), minlength=tr.max() + 1)[tr] for _ in range(200)]) * w
WD_ = np.array([np.bincount(rd.integers(0, dy.max() + 1, dy.max() + 1), minlength=dy.max() + 1)[dy] for _ in range(200)]) * w
W = np.vstack([w, WT, WD_])
A = {c: piv[c].to_numpy() for c in piv}          # n x arms
j = {a: i for i, a in enumerate(arms)}
r0 = j['R0']
inc0 = W @ A['increase_orders'][:, r0]
not0 = W @ A['increase_notional'][:, r0]
L0 = W @ A['liq_events'][:, r0]
D0 = W @ A['destroyed'][:, r0]
half = ((A['destroyed'] >= 0.5 * A['posted']) & (A['posted'] > 0)).astype(float)
met = dict(liq=1 - (W @ A['liq_events']) / L0[:, None], dest=(W @ A['destroyed']) / D0[:, None],
           half=(W @ half) / W.sum(1)[:, None], oc=(W @ A['cut_orders']) / inc0[:, None], nc=(W @ A['cut_notional']) / not0[:, None])
out = {}
out['R0'] = dict(episodes=n, traders=int(tr.max() + 1), destroyed_musd=float(w @ A['destroyed'][:, r0] / 1e6),
                 posted_musd=float(w @ A['posted'][:, r0] / 1e6), liq_per_ep=float(w @ A['liq_events'][:, r0] / w.sum()),
                 eps_with_liq=float(w @ (A['liq_events'][:, r0] > 0) / w.sum()), half=float(met['half'][0, r0]),
                 destroyed_ci_trader=[float(x) for x in np.percentile(WT @ A['destroyed'][:, r0] / 1e6, [2.5, 97.5])])
CAPS = [c for c in ['cap_N100', 'cap_N75', 'cap_N60', 'cap_N55', 'cap_N50', 'cap_N40', 'cap_N30', 'cap_N25', 'cap_N20', 'cap_N17',
                    'cap_N15', 'cap_N12', 'cap_N10', 'cap_N7', 'cap_N5'] if c in j]
LV = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
fam = {'cap': ['R0'] + CAPS, 'cap_builder': ['R0'] + [c for c in ['cap_N100', 'cap_N75', 'cap_N50', 'cap_N30', 'cap_N20', 'cap_N15', 'cap_N10', 'cap_N7', 'cap_N5'] if c in j],
       'g1': ['R0'] + [f'g1_q{q}' for q in LV], 'g2': ['R0'] + [f'g2_q{q}' for q in LV], 'g3': ['R0'] + [f'g3_q{q}' for q in LV],
       'g2e': ['R0'] + [f'g2e_q{q}' for q in LV]}
fam = {k: v for k, v in fam.items() if all(a in j for a in v)}


def interp(fname, x, y, xt):
    cols = [j[a] for a in fam[fname]]
    res = np.full(len(xt), np.nan)
    for r in range(len(xt)):
        xs, ys = met[x][r, cols], met[y][r, cols]
        o = np.argsort(xs)
        if xs[o][0] - 1e-9 <= xt[r] <= xs[o][-1] + 1e-9:
            res[r] = np.interp(xt[r], xs[o], ys[o])
    return res


def ci(v, rows):
    return [round(float(np.nanpercentile(v[rows], 2.5)) * 100, 2), round(float(np.nanpercentile(v[rows], 97.5)) * 100, 2)]


T, D = slice(1, 201), slice(201, 401)
GATES = ['g1'] + (['g1e'] if 'g1e_q0.1' in j else [])
for g, q in [(g, q) for g in GATES for q in LV]:
    a = f'{g}_q{q}'
    for x in ('oc', 'nc'):
        for fname in (['cap', 'cap_builder'] if 'cap_N60' in j else ['cap']) + ['g2', 'g3'] + (['g1', 'g2e'] if g == 'g1e' else []):
            for y in ('liq', 'dest', 'half'):
                d = met[y][:, j[a]] - interp(fname, x, y, met[x][:, j[a]])
                out[f'{a}|{fname}|{x}|{y}'] = dict(cost=round(float(met[x][0, j[a]]) * 100, 2), diff=round(float(d[0]) * 100, 2),
                                                    ci_trader=ci(d, T), ci_day=ci(d, D))
json.dump(out, open(f'verify/work/indep_headline_{WD.replace("/", "_")}{"_" + EXTRA if EXTRA else ""}{"_wdev" if os.environ.get("WDEV") else ""}.json', 'w'), indent=1)
print(json.dumps(out['R0']))
for g in GATES:
  for q in ('0.1', '0.22', '0.3'):
    for k, v in out.items():
        if k.startswith(f'{g}_q{q}|') and '|oc|' in k:
            print(k, v)
for q in ('0.1', '0.22', '0.3'):
    for k, v in out.items():
        if k.startswith(f'g1_q{q}|cap') and '|nc|' in k:
            print(k, v)
