"""Part 2b: is the matched persistence a fixed trader trait or a state that follows the bad episode?

Null: within each trader, the order of the trader's development episodes is exchangeable (each trader keeps all of
their episodes and outcomes; only which episode came first is shuffled). Under this null, a trader who is
prone to liquidations still shows "persistence" between traders, and a within-trader contrast is biased
negative in short sequences (the finite-sequence bias of Miller and Sanjurjo). The part of the observed
statistic that the null does not reproduce is what depends on the order of episodes, i.e. a time-varying
state after a bad episode.

Statistics (sample and cells as in p2_matched.py, quintiles over all single-decision episodes so the cells are
fixed across permutations):
  MH   Mantel-Haenszel risk difference, exposed vs unexposed single-decision episodes that have a previous
       episode (between traders, trader-cap weights);
  WT   within-trader difference of peer-adjusted excess outcome, exposed minus unexposed, mean over traders
       with both (equal weight per trader).
Exposures: previous episode bad (reached or GMX liquidation), reached, GMX liquidation. Outcomes: reached,
GMX liquidation, USD loss > 10% of declared capital. 200 permutations.
Writes results/p2b_permutation.csv and results/p2b_permutation.md.
"""
import sys

import numpy as np
import pandas as pd

from common import cap_weights
from p2_matched import OUTCOMES, cells, mh

D = sys.argv[1] if len(sys.argv) > 1 else 'data'
R = sys.argv[2] if len(sys.argv) > 2 else 'results'
PERMS = 200
d = pd.read_parquet(f'{D}/panel.parquet').sort_values(['trader', 'episode']).reset_index(drop=True)
flags = dict(bad=(d.reached | d.liq).to_numpy(), reach_prev=d.reached.to_numpy(), liq_prev=d.liq.to_numpy())
elig = ((d.decisions == 1) & (d.first_dec_pairs == 1) & ~d.adds_existing).to_numpy()
s = d[elig].reset_index(drop=True)
s_idx = np.flatnonzero(elig)
cell = cells(s)
w_all = cap_weights(s.trader)
Y = {oc: s[col].to_numpy(float) for oc, col in OUTCOMES.items()}
# peer-adjusted excess (leave-own-trader-out cell mean); fixed under permutation
excess = {}
for oc, y in Y.items():
    k = pd.DataFrame(dict(cell=cell, trader=s.trader, wy=w_all * y, w=w_all))
    cs = k.groupby('cell')[['wy', 'w']].transform('sum')
    ts = k.groupby(['cell', 'trader'])[['wy', 'w']].transform('sum')
    pw = (cs.w - ts.w).to_numpy()
    excess[oc] = np.where(pw > 0, y - (cs.wy - ts.wy).to_numpy() / np.where(pw > 0, pw, 1), np.nan)
trader = d.trader.to_numpy()
starts = np.r_[0, np.flatnonzero(np.diff(trader)) + 1]
first_of = np.zeros(len(d), bool)
first_of[starts] = True


def prev_flags(order):
    """order: permutation of row indices that keeps traders contiguous. Returns, per original row, whether it has
    a previous episode in that order and each exposure flag of that previous episode."""
    pos = np.empty(len(order), int)
    pos[order] = np.arange(len(order))
    tr = trader[order]
    has = np.r_[False, tr[1:] == tr[:-1]]
    out = {}
    for name, f in flags.items():
        fo = f[order]
        prev = np.r_[False, fo[:-1]] & has
        out[name] = prev[pos]
    return has[pos], out


def statistics(order):
    has, pf = prev_flags(order)
    has_s = has[s_idx]
    res = {}
    sub = np.flatnonzero(has_s)
    tr_sub = s.trader.to_numpy()[sub]
    w = cap_weights(tr_sub)
    cl = pd.factorize(cell[sub])[0]
    for ex in flags:
        t = pf[ex][s_idx][sub].astype(float)
        for oc in OUTCOMES:
            y = Y[oc][sub]
            res[('MH', ex, oc)] = mh(y, t, cl, w)[0][0]
            e = excess[oc][sub]
            ok = np.isfinite(e)
            f = pd.DataFrame(dict(tr=tr_sub[ok], t=t[ok] > 0, e=e[ok])).groupby(['tr', 't']).e.mean().unstack()
            if True in f.columns and False in f.columns:
                f = f.dropna()
                res[('WT', ex, oc)] = float((f[True] - f[False]).mean()) if len(f) else np.nan
            else:
                res[('WT', ex, oc)] = np.nan
    return res


observed = statistics(np.arange(len(d)))
rng = np.random.default_rng(29)
null = []
for i in range(PERMS):
    key = rng.random(len(d))
    order = np.lexsort((key, trader))      # traders stay contiguous, episodes shuffled within each trader
    null.append(statistics(order))
rows = []
for k, v in observed.items():
    z = np.array([n[k] for n in null], float)
    z = z[np.isfinite(z)]
    p = (1 + np.sum(np.abs(z - z.mean()) >= abs(v - z.mean()))) / (1 + len(z))
    rows.append(dict(statistic=k[0], exposure=k[1], outcome=k[2], observed=v, null_mean=z.mean(),
                     null_lo=np.percentile(z, 2.5), null_hi=np.percentile(z, 97.5), order_dependent=v - z.mean(), p_value=p))
res = pd.DataFrame(rows)
res.to_csv(f'{R}/p2b_permutation.csv', index=False)
pp = lambda x: f'{100 * x:+.2f}'
lines = [f'Single-decision sample with fixed cells: {len(s):,} episodes; {PERMS} within-trader permutations of episode order.', '',
         '| Statistic | Exposure | Outcome | Observed pp | Null mean pp (trait only) | Null 95% range pp | Observed - null pp (order-dependent part) | Permutation p |',
         '|---|---|---|---|---|---|---|---|']
for _, r in res.iterrows():
    lines.append(f'| {r.statistic} | {r.exposure} | {r.outcome} | {pp(r.observed)} | {pp(r.null_mean)} | [{pp(r.null_lo)}, {pp(r.null_hi)}] | '
                 f'{pp(r.order_dependent)} | {r.p_value:.3f} |')
open(f'{R}/p2b_permutation.md', 'w').write('\n'.join(lines) + '\n')
print('\n'.join(lines))
