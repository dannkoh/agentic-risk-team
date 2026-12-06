"""Score the money gates against the midterm's arms on the October to December episodes (DESIGN.md).

Uses liquidation_policy/analyze.py's definitions: weights w = min(1, 10 / the trader's scoring-quarter episodes),
200 draws resampling whole traders (seed 0) and 200 resampling calendar days of episode start (seed 1), seeded arms
averaged per episode. Every arm is aligned to the as-traded replay R0 episode by episode.

python -B analyze.py -> results.md, results.json, all_arms.csv
"""
import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
POLICY_WORK = os.path.join(os.path.dirname(HERE), 'liquidation_policy', 'work')
DRAWS, DAY = 200, 86_400_000
NUM = ['destroyed', 'posted', 'ledger_net', 'liq_events', 'increase_orders', 'cut_orders', 'cut_notional', 'increase_notional', 'exposure']


def read(pattern):
    files = sorted(glob.glob(pattern))
    assert len(files) == 107, (pattern, len(files))
    return pd.concat([pd.read_parquet(p, columns=['account', 'episode', 'arm', 'seed', 'start_ms'] + NUM) for p in files], ignore_index=True)


allrows = pd.concat([read(f'{POLICY_WORK}/arms_{s}-*.parquet') for s in ('main', 'team', 'match')]
                    + [read(f'{HERE}/work/arms_{s}-*.parquet') for s in ('money', 'share') if glob.glob(f'{HERE}/work/arms_{s}-*.parquet')],
                    ignore_index=True)
R0 = allrows[allrows.arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
EPI = pd.MultiIndex.from_frame(R0[['account', 'episode']])
accounts, tcode = np.unique(R0.account, return_inverse=True)
w = np.minimum(1.0, 10.0 / np.bincount(tcode)[tcode])
days, dcode = np.unique(R0.start_ms // DAY, return_inverse=True)
rng_t, rng_d = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.stack([np.bincount(rng_t.integers(0, len(accounts), len(accounts)), minlength=len(accounts)) for _ in range(DRAWS)])
Cd = np.stack([np.bincount(rng_d.integers(0, len(days), len(days)), minlength=len(days)) for _ in range(DRAWS)])
X = np.vstack([w[None, :], Ct[:, tcode] * w, Cd[:, dcode] * w])
T_ROWS, D_ROWS = slice(1, 1 + DRAWS), slice(1 + DRAWS, 1 + 2 * DRAWS)
SUMX = X.sum(1)


def aligned(arm):
    g = allrows[allrows.arm == arm]
    if g.seed.max() >= 0:
        g = g.groupby(['account', 'episode'], sort=False)[NUM].mean().reset_index()
    g = g.set_index(['account', 'episode']).reindex(EPI)
    assert g.destroyed.notna().all(), f'{arm}: episodes missing'
    return g


B = aligned('R0')
D0, L0, NET0 = B.destroyed.to_numpy(), B.liq_events.to_numpy(), B.ledger_net.to_numpy()
INC0, N0, E0 = B.increase_orders.to_numpy(), B.increase_notional.to_numpy(), B.exposure.to_numpy()


def vectors(arm):
    a = aligned(arm)
    D, P = a.destroyed.to_numpy(), a.posted.to_numpy()
    half = ((D >= 0.5 * P) & (P > 0)).astype(float)
    return dict(net_vs_R0_musd=X @ (a.ledger_net.to_numpy() - NET0) / 1e6,
                orders_cut=X @ a.cut_orders.to_numpy() / (X @ INC0),
                notional_cut=X @ a.cut_notional.to_numpy() / (X @ N0),
                exposure_removed=1 - X @ a.exposure.to_numpy() / (X @ E0),
                liq_avoided=1 - X @ a.liq_events.to_numpy() / (X @ L0),
                collateral_saved=1 - X @ D / (X @ D0),
                half_lost=X @ half / SUMX)


def ci(v, rows):
    return [float(np.nanpercentile(v[rows], 2.5)), float(np.nanpercentile(v[rows], 97.5))]


def family(arm):
    if arm == 'R0':
        return 'as traded'
    for pre, fam in (('oracleep_', 'perfect foresight, episode'), ('oracle_', 'perfect foresight, 24 h'), ('chance_', 'random refusal'),
                     ('capmon_', 'cap + trim'), ('cap_', 'leverage cap'), ('mon_', 'trim'), ('legstop', 'exit threshold'),
                     ('g1mon', 'tree gate + trim'), ('g2mon', 'position-only gate + trim'), ('g3mon', 'barrier gate + trim'),
                     ('g1_', 'tree gate (midterm)'), ('g2_', 'position-only gate (midterm)'), ('g3_', 'barrier gate (midterm)'),
                     ('el24_', 'expected loss, 24 h'), ('elep_', 'expected loss, episode'), ('elhalf_', 'expected loss, half-loss'),
                     ('pep_', 'probability, episode'), ('phalf_', 'probability, half-loss'),
                     ('shareacct_', 'loss share x account share'), ('share_', 'loss share')):
        if arm.startswith(pre):
            return fam
    return arm


arms = list(dict.fromkeys(allrows.arm))
V = {a: vectors(a) for a in arms}
rows = []
for a in arms:
    v = V[a]
    rows.append(dict(arm=a, family=family(a), **{k: float(x[0]) for k, x in v.items()},
                     net_ci_trader=ci(v['net_vs_R0_musd'], T_ROWS), net_ci_day=ci(v['net_vs_R0_musd'], D_ROWS)))
tab = pd.DataFrame(rows).sort_values('net_vs_R0_musd', ascending=False)
tab.to_csv(f'{HERE}/all_arms.csv', index=False)

# best threshold of each family, chosen on this quarter (flagged), and its difference from the best leverage cap
best = tab[~tab.family.isin(['as traded'])].sort_values('net_vs_R0_musd', ascending=False).groupby('family', sort=False).head(1)
cap_best = tab[tab.family == 'leverage cap'].iloc[0].arm
diffs = {}
for a in best.arm:
    d = V[a]['net_vs_R0_musd'] - V[cap_best]['net_vs_R0_musd']
    diffs[a] = dict(point=float(d[0]), ci_trader=ci(d, T_ROWS), ci_day=ci(d, D_ROWS))

f2 = lambda x: f'{x:+.2f}'
pc = lambda x: f'{x:.1%}'
md = ['# Money-aware gates on the October to December 2024 episodes', '',
      'Traders\' net profit and loss against the as-traded replay, in $M, with no limit on orders refused. Each trader counts as at most '
      'ten episodes. Intervals: 95%, 200 draws resampling traders and 200 resampling days. Design and thresholds: DESIGN.md '
      '(thresholds fixed on July to September only).', '',
      '## Best threshold of each family', '',
      'Chosen on this quarter, so every family is flattered in the same way; families with more thresholds gain more from the choice. '
      f'The last column is the difference from the best leverage cap ({cap_best}) on the same episodes.', '',
      '| Family | Arm | Net vs as traded | Traders | Days | Orders refused | Liquidations avoided | Collateral saved | Episodes losing half | Minus best cap [traders] [days] |',
      '|---|---|---|---|---|---|---|---|---|---|']
for _, r in best.iterrows():
    d = diffs[r.arm]
    md.append(f'| {r.family} | {r.arm} | {f2(r.net_vs_R0_musd)} | [{r.net_ci_trader[0]:.2f}, {r.net_ci_trader[1]:.2f}] | '
              f'[{r.net_ci_day[0]:.2f}, {r.net_ci_day[1]:.2f}] | {pc(r.orders_cut)} | {pc(r.liq_avoided)} | {pc(r.collateral_saved)} | '
              f'{pc(r.half_lost)} | {f2(d["point"])} [{d["ci_trader"][0]:.2f}, {d["ci_trader"][1]:.2f}] [{d["ci_day"][0]:.2f}, {d["ci_day"][1]:.2f}] |')
md += ['', f'As traded: {pc(float(V["R0"]["half_lost"][0]))} of episodes lose half their collateral.', '',
       '## Every threshold of the new gates and the midterm gates', '',
       '| Arm | Family | Net vs as traded | Traders | Orders refused | Notional refused | Liquidations avoided | Collateral saved |',
       '|---|---|---|---|---|---|---|---|']
for _, r in tab[tab.family.str.contains('gate|expected|probability|share')].sort_values(['family', 'orders_cut']).iterrows():
    md.append(f'| {r.arm} | {r.family} | {f2(r.net_vs_R0_musd)} | [{r.net_ci_trader[0]:.2f}, {r.net_ci_trader[1]:.2f}] | {pc(r.orders_cut)} | '
              f'{pc(r.notional_cut)} | {pc(r.liq_avoided)} | {pc(r.collateral_saved)} |')
open(f'{HERE}/results.md', 'w').write('\n'.join(md) + '\n')
json.dump(dict(best=best.to_dict('records'), minus_best_cap=diffs, cap_best=cap_best), open(f'{HERE}/results.json', 'w'), indent=1, default=float)
print('\n'.join(md[:14 + len(best)]))
