"""Part 1: within-trader escalation in real money after a bad episode.

Unit: a pair of consecutive development episodes of one account (previous -> next). For each pair the
ratio next / previous of
  collateral  the first order's posted collateral in USD (GMX post-order collateral of the first increase)
  notional    the first order's notional in USD
  leverage    the episode's median order leverage (notional / collateral over its increases)
  decisions   the number of decisions (distinct minutes with increases)
and, for context, two quantities that are not "first order": the episode's peak position in USD and the
declared capital (the convention). Groups: previous episode's return on declared capital (7 buckets),
whether it reached the line, whether it contained a recorded GMX liquidation.
Weights: each trader counts at most 10 pairs (min(1, 10/n_pairs)). Intervals: 200 whole-trader bootstrap
draws (the same draws for every group, so differences between groups are paired).
Regression-to-the-mean check on triplets (prev2 -> prev -> next): next/prev2 and prev/prev2.
Robustness: drop every pair that touches the trader's largest development episode (largest peak position).
Writes results/p1_*.csv and results/p1_tables.md.
"""
import sys

import numpy as np
import pandas as pd

from common import boot_counts, cap_weights, ci, trader_codes, wmean_draws, wmedian, wmedian_draws

D = sys.argv[1] if len(sys.argv) > 1 else 'data'
R = sys.argv[2] if len(sys.argv) > 2 else 'results'
d = pd.read_parquet(f'{D}/panel.parquet')

RATIOS = dict(collateral=('first_collateral', 'prev_first_collateral'), notional=('first_notional', 'prev_first_notional'),
              leverage=('median_leverage', 'prev_median_leverage'), decisions=('decisions', 'prev_decisions'),
              peak_position=('peak_book_usd', 'prev_peak_book_usd'), declared_capital=('capital', 'prev_capital'))
BUCKETS = [-np.inf, -0.30, -0.10, -0.03, 0.0, 0.03, 0.10, np.inf]
LABELS = ['< -30%', '-30..-10%', '-10..-3%', '-3..0%', '0..+3%', '+3..+10%', '> +10%']
REF = '0..+3%'


def pairs_of(frame):
    p = frame[frame.consecutive].copy()
    for name, (a, b) in RATIOS.items():
        with np.errstate(divide='ignore', invalid='ignore'):
            p[f'lr_{name}'] = np.log(p[a].astype(float) / p[b].astype(float))
        p.loc[~np.isfinite(p[f'lr_{name}']), f'lr_{name}'] = np.nan
    p['prev_bucket'] = pd.cut(p.prev_ret, BUCKETS, labels=LABELS, right=False)
    p['prev_reached_'] = p.prev_reached.astype(bool).map({True: 'reached', False: 'did not reach'})
    p['prev_liq_'] = p.prev_liq.astype(bool).map({True: 'GMX liquidation', False: 'no liquidation'})
    p['w'] = cap_weights(p.trader)
    return p


def table(p, by, ref, names, counts=None, seed_offset=0):
    """Per group: pairs, traders, weighted median ratio and geometric mean ratio with CIs, share escalated (>1),
    and the geometric-mean ratio of the group to the reference group with a paired CI."""
    code, nt = trader_codes(p.trader)
    if counts is None:
        counts = boot_counts(nt, seed=20261022 + seed_offset)
    rows = []
    gm_draws = {}
    for gname, idx in p.groupby(by, observed=True).indices.items():
        g = p.iloc[idx]
        row = dict(group=gname, pairs=len(g), traders=g.trader.nunique())
        for n in names:
            x, w = g[f'lr_{n}'].to_numpy(), g.w.to_numpy()
            ok = np.isfinite(x)
            med = np.exp(wmedian(x, w))
            md = np.exp(wmedian_draws(x, w, code[idx], counts))
            gm = np.exp(np.average(x[ok], weights=w[ok]))
            gd = wmean_draws(x, w, code[idx], counts)
            gm_draws[(gname, n)] = gd
            row[f'{n}_median'] = med
            row[f'{n}_median_ci'] = ci(md)
            row[f'{n}_geo'] = gm
            row[f'{n}_geo_ci'] = tuple(np.exp(ci(gd)))
            row[f'{n}_up'] = float(np.average(x[ok] > 0, weights=w[ok]))
            row[f'{n}_n'] = int(ok.sum())
        rows.append(row)
    for row in rows:
        for n in names:
            if (ref, n) in gm_draws and row['group'] != ref:
                g = p[p[by] == row['group']]
                r0 = p[p[by] == ref]
                pt = np.average(g[f'lr_{n}'].dropna(), weights=g.w[g[f'lr_{n}'].notna()]) - \
                    np.average(r0[f'lr_{n}'].dropna(), weights=r0.w[r0[f'lr_{n}'].notna()])
                diff = gm_draws[(row['group'], n)] - gm_draws[(ref, n)]
                row[f'{n}_vs_ref'] = float(np.exp(pt))
                row[f'{n}_vs_ref_ci'] = tuple(np.exp(ci(diff)))
    return pd.DataFrame(rows), counts


def md(t, names, title, show_ref=True):
    head = '| Group | Pairs | Traders | ' + ' | '.join(f'{n}: median [CI] / geo-mean [CI] / share up' for n in names) + ' |'
    lines = [f'**{title}**', '', head, '|' + '---|' * (3 + len(names))]
    for _, r in t.iterrows():
        cells = []
        for n in names:
            c = (f"{r[f'{n}_median']:.2f} [{r[f'{n}_median_ci'][0]:.2f}, {r[f'{n}_median_ci'][1]:.2f}] / "
                 f"{r[f'{n}_geo']:.2f} [{r[f'{n}_geo_ci'][0]:.2f}, {r[f'{n}_geo_ci'][1]:.2f}] / {r[f'{n}_up']:.0%}")
            cells.append(c)
        lines.append(f"| {r['group']} | {r['pairs']:,} | {r['traders']:,} | " + ' | '.join(cells) + ' |')
    if show_ref:
        lines += ['', 'Geometric-mean ratio of each group to the reference group (paired whole-trader bootstrap 95% CI):', '',
                  '| Group | ' + ' | '.join(names) + ' |', '|' + '---|' * (1 + len(names))]
        for _, r in t.iterrows():
            if f'{names[0]}_vs_ref' in r and isinstance(r.get(f'{names[0]}_vs_ref_ci'), tuple):
                lines.append(f"| {r['group']} | " + ' | '.join(
                    f"{r[f'{n}_vs_ref']:.2f} [{r[f'{n}_vs_ref_ci'][0]:.2f}, {r[f'{n}_vs_ref_ci'][1]:.2f}]" for n in names) + ' |')
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    import os
    os.makedirs(R, exist_ok=True)
    names = list(RATIOS)
    p = pairs_of(d)
    out = [f'Pairs: {len(p):,} from {p.trader.nunique():,} traders '
           f'(every pair is consecutive in the all-period episode numbering).\n']
    allt = {}
    for by, ref, title in (('prev_bucket', REF, 'By previous episode return on declared capital (reference 0..+3%)'),
                           ('prev_reached_', 'did not reach', 'By whether the previous episode reached the line (reference: did not)'),
                           ('prev_liq_', 'no liquidation', 'By a recorded GMX liquidation in the previous episode (reference: none)')):
        t, counts = table(p, by, ref, names)
        if by == 'prev_bucket':
            t['order'] = t.group.map({l: i for i, l in enumerate(LABELS)})
            t = t.sort_values('order').drop(columns='order')
        allt[by] = t
        t.to_csv(f'{R}/p1_{by}.csv', index=False)
        out.append(md(t, names, title))

    # Robustness: drop pairs touching each trader's largest development episode (largest peak position).
    largest = d.loc[d.groupby('trader').peak_book_usd.idxmax(), ['trader', 'episode']]
    big = set(map(tuple, largest.to_numpy()))
    touch = [((t, e) in big) or ((t, pe) in big) for t, e, pe in zip(p.trader, p.episode, p.prev_episode)]
    q = p[~np.array(touch)].copy()
    q['w'] = cap_weights(q.trader)
    out.append(f'\n### Excluding each trader\'s largest episode (by peak position): {len(q):,} pairs, {q.trader.nunique():,} traders\n')
    for by, ref, title in (('prev_bucket', REF, 'By previous return, largest episode excluded'),
                           ('prev_reached_', 'did not reach', 'By previous reach, largest episode excluded'),
                           ('prev_liq_', 'no liquidation', 'By previous GMX liquidation, largest episode excluded')):
        t, _ = table(q, by, ref, names, seed_offset=1)
        if by == 'prev_bucket':
            t['order'] = t.group.map({l: i for i, l in enumerate(LABELS)})
            t = t.sort_values('order').drop(columns='order')
        t.to_csv(f'{R}/p1_{by}_exlargest.csv', index=False)
        out.append(md(t, names, title))

    # Regression to the mean: triplets prev2 -> prev -> next.
    tri = d[d.consecutive].copy()
    g = d.groupby('trader')
    d['prev2_first_collateral'] = g.first_collateral.shift(2)
    d['prev2_first_notional'] = g.first_notional.shift(2)
    d['prev2_median_leverage'] = g.median_leverage.shift(2)
    tri = d[d.consecutive & d.prev2_first_collateral.notna()].copy()
    tri['prev_bucket'] = pd.cut(tri.prev_ret, BUCKETS, labels=LABELS, right=False)
    tri['prev_reached_'] = tri.prev_reached.astype(bool).map({True: 'reached', False: 'did not reach'})
    tri['prev_liq_'] = tri.prev_liq.astype(bool).map({True: 'GMX liquidation', False: 'no liquidation'})
    for nm, a, b in (('next/prev', 'first_collateral', 'prev_first_collateral'),
                     ('prev/prev2', 'prev_first_collateral', 'prev2_first_collateral'),
                     ('next/prev2', 'first_collateral', 'prev2_first_collateral'),
                     ('notional next/prev2', 'first_notional', 'prev2_first_notional'),
                     ('leverage next/prev2', 'median_leverage', 'prev2_median_leverage')):
        with np.errstate(divide='ignore', invalid='ignore'):
            tri[f'lr_{nm}'] = np.log(tri[a] / tri[b])
        tri.loc[~np.isfinite(tri[f'lr_{nm}']), f'lr_{nm}'] = np.nan
    tri['w'] = cap_weights(tri.trader)
    tn = ['next/prev', 'prev/prev2', 'next/prev2', 'notional next/prev2', 'leverage next/prev2']
    out.append(f'\n### Regression-to-the-mean check on triplets (prev2 -> prev -> next): {len(tri):,} triplets, '
               f'{tri.trader.nunique():,} traders. Collateral unless stated.\n')
    for by, ref, title in (('prev_bucket', REF, 'Triplets by previous return'),
                           ('prev_reached_', 'did not reach', 'Triplets by previous reach'),
                           ('prev_liq_', 'no liquidation', 'Triplets by previous GMX liquidation')):
        t, _ = table(tri, by, ref, tn, seed_offset=2)
        if by == 'prev_bucket':
            t['order'] = t.group.map({l: i for i, l in enumerate(LABELS)})
            t = t.sort_values('order').drop(columns='order')
        t.to_csv(f'{R}/p1_triplets_{by}.csv', index=False)
        out.append(md(t, tn, title))
    open(f'{R}/p1_tables.md', 'w').write('\n'.join(out))
    print('\n'.join(out))
