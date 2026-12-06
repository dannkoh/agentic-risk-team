"""Part 1b: is the change in size after a bad episode a reaction to the outcome, or a size trend that was
already under way? Triplets of consecutive development episodes prev2 -> prev -> next.

For each metric m (first-order collateral, first-order notional, median order leverage, decisions):
  y = log(m_next / m_prev)
  WLS of y on dummies of the previous episode's outcome group (reference group left out) and on ten
  decile dummies of the step into the previous episode, log(m_prev / m_prev2).
The coefficient of a group is the log ratio of next to previous in that group against the reference,
for the same step into the previous episode. Without the step dummies it is the raw contrast (as in part 1).
Weights: trader cap 10 triplets. Intervals: 200 whole-trader bootstrap draws.
Writes results/p1b_reaction.csv and results/p1b_reaction.md.
"""
import sys

import numpy as np
import pandas as pd

from common import boot_counts, cap_weights, ci, trader_codes
from p1_escalation import BUCKETS, LABELS, REF

D = sys.argv[1] if len(sys.argv) > 1 else 'data'
R = sys.argv[2] if len(sys.argv) > 2 else 'results'
d = pd.read_parquet(f'{D}/panel.parquet')
g = d.groupby('trader')
METRICS = dict(collateral='first_collateral', notional='first_notional', leverage='median_leverage', decisions='decisions')
for m, c in METRICS.items():
    d[f'p1_{m}'] = g[c].shift(1)
    d[f'p2_{m}'] = g[c].shift(2)
tri = d[d.consecutive & g.episode.shift(2).notna()].copy()
tri['prev_bucket'] = pd.cut(tri.prev_ret, BUCKETS, labels=LABELS, right=False).astype(str)
tri['prev_reached_'] = np.where(tri.prev_reached.astype(bool), 'reached', 'did not reach')
tri['prev_liq_'] = np.where(tri.prev_liq.astype(bool), 'GMX liquidation', 'no liquidation')


def wls(X, y, w):
    sw = np.sqrt(w)
    beta, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
    return beta


rows = []
for m, c in METRICS.items():
    with np.errstate(divide='ignore', invalid='ignore'):
        y = np.log(tri[c] / tri[f'p1_{m}']).to_numpy(float)
        step = np.log(tri[f'p1_{m}'] / tri[f'p2_{m}']).to_numpy(float)
    ok = np.isfinite(y) & np.isfinite(step)
    t = tri[ok]
    y, step = y[ok], step[ok]
    w = cap_weights(t.trader)
    code, nt = trader_codes(t.trader)
    counts = boot_counts(nt, seed=7)
    # decile bins of the step; ties (many exact 1.0 ratios) are kept in one bin
    edges = np.unique(np.quantile(step, np.linspace(0, 1, 11)))
    sb = np.clip(np.searchsorted(edges, step, side='right') - 1, 0, len(edges) - 2)
    S = np.eye(len(edges) - 1)[sb][:, 1:]
    for by, ref in (('prev_bucket', REF), ('prev_reached_', 'did not reach'), ('prev_liq_', 'no liquidation')):
        groups = [x for x in (LABELS if by == 'prev_bucket' else sorted(t[by].unique())) if x != ref]
        G = np.column_stack([(t[by] == x).to_numpy(float) for x in groups])
        one = np.ones((len(t), 1))
        for adj, X in (('raw', np.hstack([one, G])), ('step-adjusted', np.hstack([one, G, S]))):
            b = wls(X, y, w)[1:1 + len(groups)]
            bd = np.array([wls(X, y, w * counts[i, code])[1:1 + len(groups)] for i in range(len(counts))])
            for j, x in enumerate(groups):
                lo, hi = ci(bd[:, j])
                rows.append(dict(metric=m, grouping=by, group=x, reference=ref, adjustment=adj, n=int((t[by] == x).sum()),
                                 ratio_vs_ref=float(np.exp(b[j])), lo=float(np.exp(lo)), hi=float(np.exp(hi))))
res = pd.DataFrame(rows)
res.to_csv(f'{R}/p1b_reaction.csv', index=False)
lines = [f'Triplets: {len(tri):,}, traders {tri.trader.nunique():,}. Ratio of next/prev in the group to next/prev in the reference, '
         'raw and adjusted for decile of the step prev/prev2 (95% whole-trader bootstrap CI).', '']
for by in ('prev_bucket', 'prev_reached_', 'prev_liq_'):
    s = res[res.grouping == by]
    lines += [f'| Group ({by}) | n | ' + ' | '.join(f'{m} raw | {m} step-adjusted' for m in METRICS) + ' |',
              '|' + '---|' * (2 + 2 * len(METRICS))]
    for x in s.group.unique():
        cells = []
        for m in METRICS:
            for adj in ('raw', 'step-adjusted'):
                r = s[(s.group == x) & (s.metric == m) & (s.adjustment == adj)].iloc[0]
                cells.append(f'{r.ratio_vs_ref:.2f} [{r.lo:.2f}, {r.hi:.2f}]')
        n = s[(s.group == x) & (s.metric == 'collateral')].n.iloc[0]
        lines.append(f'| {x} | {n:,} | ' + ' | '.join(cells) + ' |')
    lines.append('')
open(f'{R}/p1b_reaction.md', 'w').write('\n'.join(lines))
print('\n'.join(lines))
