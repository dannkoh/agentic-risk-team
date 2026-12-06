"""Verifier: (1) rule (c) minus random capping recomputed from chance_cap.parquet with own code; (2) the accumulation
share under other capital units; (3) c + d 7d under the largest-capital unit."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np
import pandas as pd

HERE = REPO_ROOT + '/experiments/wallet_chain'
raw = pd.read_parquet(f'{HERE}/episode_arms.parquet')


def arm(n):
    d = raw[raw.arm == n].sort_values(['trader', 'start_ms', 'episode']).reset_index(drop=True)
    d.loc[d.blocked, 'pnl'] = 0.0
    d['loss'] = (-d.pnl).clip(lower=0)
    return d


def cvar(x, al=0.05):
    s = np.sort(np.asarray(x, float))[::-1]; k = al * len(s); j = int(k)
    return (s[:j].sum() + (k - j) * s[j]) / k


b, c, cd = arm('stop'), arm('cap_loss'), arm('cap_loss_cool7d')
g = b.groupby('trader')
med, mx = g.recorded_capital.median(), g.recorded_capital.max()
tot = lambda d: d.groupby('trader').loss.sum()
bt = tot(b)
cc = pd.read_parquet(f'{HERE}/chance_cap.parquet')
key = pd.MultiIndex.from_frame(b[['trader', 'episode']])
for mode in ('within', 'global'):
    u, usd = [], []
    for s in sorted(cc.seed.unique()):
        x = cc[(cc['mode'] == mode) & (cc.seed == s)]
        loss = b.loss.copy()
        loss.iloc[key.get_indexer(pd.MultiIndex.from_frame(x[['trader', 'episode']]))] = (-x.pnl).clip(lower=0).to_numpy()
        t = loss.groupby(b.trader).sum()
        u.append(cvar(t / med)); usd.append(cvar(t))
    ct = tot(c)
    print(f'c minus chance ({mode}): units {cvar(ct / med) - np.mean(u):+.4f} (selected {(cvar(ct / med) - np.mean(u)) / (cvar(ct / med) - cvar(bt / med)):.0%}), '
          f'USD {cvar(ct) - np.mean(usd):+,.0f} (selected {(cvar(ct) - np.mean(usd)) / (cvar(ct) - cvar(bt)):.0%})')
w = g.loss.max()
for nm, norm in (('median capital', med), ('largest capital', mx)):
    print(f'accumulation share of CVaR95 under b, {nm}: {1 - cvar(w / norm) / cvar(bt / norm):.1%}')
print(f'winsorised at 2 (median capital): {1 - cvar(np.minimum(w / med, 2)) / cvar(np.minimum(bt / med, 2)):.1%}')
print(f'c + d 7d, largest capital: {cvar(tot(cd) / mx) / cvar(bt / mx) - 1:+.1%}')
