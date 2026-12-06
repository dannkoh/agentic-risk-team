"""Verifier: is G1's margin over the cap (and over G3) really larger for traders with history than for cold traders?
Paired trader bootstrap (200 draws, seed 7) of (G1 - interpolated frontier | history) - (G1 - interpolated frontier | cold),
each subset with its own R0 and frontier, matched on G1's orders cut within the subset (as analyze.py section G)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import json
import numpy as np
import pandas as pd

HAZ = REPO_ROOT + '/experiments/liquidation_hazard'
cols = ['account', 'episode', 'arm', 'destroyed', 'liq_events', 'cut_orders', 'increase_orders']
df = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob('work/arms_main-*.parquet'))], ignore_index=True)
ep = df[df.arm == 'R0'][['account', 'episode']].sort_values(['account', 'episode']).reset_index(drop=True)
key = pd.MultiIndex.from_frame(ep)
P = {c: df.pivot_table(index=['account', 'episode'], columns='arm', values=c).reindex(key) for c in cols[3:]}
arms = list(P['destroyed'].columns)
j = {a: i for i, a in enumerate(arms)}
A = {c: P[c].to_numpy() for c in P}
w = np.minimum(1.0, 10.0 / ep.groupby('account').episode.transform('size').to_numpy())
tr = pd.factorize(ep.account)[0]
rng = np.random.default_rng(7)
WT = np.vstack([w, np.array([np.bincount(rng.integers(0, tr.max() + 1, tr.max() + 1), minlength=tr.max() + 1)[tr] for _ in range(200)]) * w])
t = pd.read_parquet(f'{HAZ}/work/episode_traits.parquet', columns=['account', 'episode', 't_n_prev']).set_index(['account', 'episode']).t_n_prev
hist = t.reindex(key).fillna(0).to_numpy() > 0
LV = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
FAM = {'cap': ['R0'] + [f'cap_N{n}' for n in (100, 75, 50, 30, 20, 15, 10, 7, 5)], 'g3': ['R0'] + [f'g3_q{q}' for q in LV]}


def margins(mask):
    W = WT * mask
    r0 = j['R0']
    liq = 1 - (W @ A['liq_events']) / (W @ A['liq_events'][:, r0])[:, None]
    dest = (W @ A['destroyed']) / (W @ A['destroyed'][:, r0])[:, None]
    oc = (W @ A['cut_orders']) / (W @ A['increase_orders'][:, r0])[:, None]
    out = {}
    for q in ('0.1', '0.22', '0.3'):
        a = j[f'g1_q{q}']
        for fam, arms_ in FAM.items():
            cols_ = [j[x] for x in arms_]
            for nm, M in (('liq', liq), ('dest', dest)):
                iv = np.array([np.interp(oc[r, a], np.sort(oc[r, cols_]), M[r, cols_][np.argsort(oc[r, cols_])]) for r in range(len(W))])
                out[f'g1_q{q}|{fam}|{nm}'] = M[:, a] - iv
    return out


H, C = margins(hist), margins(~hist)
res = {}
for k in H:
    d = H[k] - C[k]
    res[k] = dict(history=round(H[k][0] * 100, 2), cold=round(C[k][0] * 100, 2), history_minus_cold=round(d[0] * 100, 2),
                  ci=[round(float(np.percentile(d[1:], 2.5)) * 100, 2), round(float(np.percentile(d[1:], 97.5)) * 100, 2)],
                  history_ci=[round(float(np.percentile(H[k][1:], 2.5)) * 100, 2), round(float(np.percentile(H[k][1:], 97.5)) * 100, 2)],
                  cold_ci=[round(float(np.percentile(C[k][1:], 2.5)) * 100, 2), round(float(np.percentile(C[k][1:], 97.5)) * 100, 2)])
    print(k, res[k])
json.dump(res, open('verify/work/subset_interaction.json', 'w'), indent=1)
