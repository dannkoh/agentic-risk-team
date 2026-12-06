"""Verifier: spot checks of secondary numbers quoted in results.md section 4 and 5.4 (net PnL vs R0, mean share destroyed,
weighted y24 rate under w and w x coll). Own code, same weights and trader draws as analyze.py."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob, numpy as np, pandas as pd
CG = REPO_ROOT + '/experiments/midterm_followups/collateral_gate'
POL = REPO_ROOT + '/experiments/liquidation_policy'
C = ['account', 'episode', 'arm', 'start_ms', 'destroyed', 'posted', 'ledger_net']
rd = lambda pat, keep: pd.concat([pd.read_parquet(f, columns=C).query('arm in @keep') for f in sorted(glob.glob(pat))])
A = pd.concat([rd(f'{POL}/work/arms_main-*.parquet', ['R0']), rd(f'{POL}/verify/work/arms_extra-*.parquet', ['cap_N60']),
               rd(f'{CG}/work/arms_cgate_ghge-*.parquet', ['ge_q0.03', 'ge_q0.1', 'ge_q0.22'])])
R0 = A[A.arm == 'R0'].sort_values(['account', 'episode']); key = pd.MultiIndex.from_frame(R0[['account', 'episode']])
ua, tc = np.unique(R0.account, return_inverse=True); w = np.minimum(1, 10 / np.bincount(tc)[tc])
rng = np.random.default_rng(0); CT = np.stack([np.bincount(rng.integers(0, len(ua), len(ua)), minlength=len(ua)) for _ in range(200)])
W = np.vstack([w, CT[:, tc] * w])
g = lambda arm, c: A[A.arm == arm].set_index(['account', 'episode']).reindex(key)[c].to_numpy(float)
net0 = g('R0', 'ledger_net')
for arm in ('R0', 'cap_N60', 'ge_q0.03', 'ge_q0.1', 'ge_q0.22'):
    D, P = g(arm, 'destroyed'), g(arm, 'posted')
    share = np.where(P > 0, D / np.where(P > 0, P, 1), 0.0)
    nv = W @ (g(arm, 'ledger_net') - net0) / 1e6
    print(arm, 'mean_share', round(float(w @ share / w.sum()), 3), 'net_vs_R0 $M', round(nv[0], 1), [round(np.percentile(nv[1:], 2.5), 1), round(np.percentile(nv[1:], 97.5), 1)])
r = pd.read_parquet(REPO_ROOT + '/experiments/liquidation_hazard/work/rows.parquet', columns=['period', 'w', 'coll', 'y24'])
r = r[r.period == 'train']
print('y24 rate w', round(np.average(r.y24, weights=r.w), 4), 'w x coll', round(np.average(r.y24, weights=r.w * r.coll), 4))
