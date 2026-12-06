"""Compact markdown tables for results.md, built from the CSV outputs of p1, p1b, p2, p2b and p3.
Writes results/report_tables.md."""
import ast
import sys

import pandas as pd

R = sys.argv[1] if len(sys.argv) > 1 else 'results'
import re
T = lambda s: tuple(float(x) for x in re.findall(r'[-+]?(?:\d+\.?\d*(?:[eE][-+]?\d+)?|nan|inf)', s.replace('np.float64', ''))) if isinstance(s, str) else s
out = []


def ratio(v, c):
    c = T(c)
    return f'{v:.2f} [{c[0]:.2f}, {c[1]:.2f}]'


# ---- Part 1 ----
NAMES = ['collateral', 'notional', 'leverage', 'decisions', 'peak_position', 'declared_capital']
for by, title in (('prev_bucket', 'previous return on declared capital'), ('prev_reached_', 'previous reach'),
                  ('prev_liq_', 'previous recorded GMX liquidation')):
    for tag, lab in (('', 'all pairs'), ('_exlargest', "pairs not touching the trader's largest episode")):
        t = pd.read_csv(f'{R}/p1_{by}{tag}.csv')
        out += [f'#### P1 {title}, {lab}: geometric-mean ratio next/previous [95% CI] (weighted median in brackets after "med")', '',
                '| Previous | Pairs | Traders | ' + ' | '.join(NAMES) + ' |', '|' + '---|' * (3 + len(NAMES))]
        for _, r in t.iterrows():
            out.append(f'| {r.group} | {r.pairs:,} | {r.traders:,} | ' + ' | '.join(
                f"{ratio(r[f'{n}_geo'], r[f'{n}_geo_ci'])} med {r[f'{n}_median']:.2f}" for n in NAMES) + ' |')
        out += ['', 'Same, as the ratio of each group\'s geometric mean to the reference group\'s (paired CI):', '',
                '| Previous | ' + ' | '.join(NAMES) + ' |', '|' + '---|' * (1 + len(NAMES))]
        for _, r in t.iterrows():
            if isinstance(r.get(f'{NAMES[0]}_vs_ref_ci'), str):
                out.append(f'| {r.group} | ' + ' | '.join(ratio(r[f'{n}_vs_ref'], r[f'{n}_vs_ref_ci']) for n in NAMES) + ' |')
        out.append('')

for by, title in (('prev_bucket', 'previous return'), ('prev_reached_', 'previous reach'), ('prev_liq_', 'previous GMX liquidation')):
    t = pd.read_csv(f'{R}/p1_triplets_{by}.csv')
    names = ['next/prev', 'prev/prev2', 'next/prev2', 'notional next/prev2', 'leverage next/prev2']
    out += [f'#### P1 triplets by {title}: geometric-mean ratio [95% CI] (collateral unless named)', '',
            '| Previous | Triplets | ' + ' | '.join(names) + ' |', '|' + '---|' * (2 + len(names))]
    for _, r in t.iterrows():
        out.append(f'| {r.group} | {r.pairs:,} | ' + ' | '.join(ratio(r[f'{n}_geo'], r[f'{n}_geo_ci']) for n in names) + ' |')
    out.append('')

b = pd.read_csv(f'{R}/p1b_reaction.csv')
out += ['#### P1b next/previous in the group against the reference, raw and adjusted for the step into the previous episode', '',
        '| Previous | n | collateral raw | collateral adj. | notional raw | notional adj. | leverage raw | leverage adj. | decisions raw | decisions adj. |',
        '|---|---|---|---|---|---|---|---|---|---|']
for (by, g), s in b.groupby(['grouping', 'group'], sort=False):
    cells = []
    for m in ('collateral', 'notional', 'leverage', 'decisions'):
        for adj in ('raw', 'step-adjusted'):
            r = s[(s.metric == m) & (s.adjustment == adj)].iloc[0]
            cells.append(f'{r.ratio_vs_ref:.2f} [{r.lo:.2f}, {r.hi:.2f}]')
    out.append(f"| {g} (vs {s.reference.iloc[0]}) | {s[s.metric == 'collateral'].n.iloc[0]:,} | " + ' | '.join(cells) + ' |')
out.append('')

# ---- Part 2 ----
m = pd.read_csv(f'{R}/p2_mh.csv')
pp = lambda v: f'{100 * v:+.1f}'
out += ['#### P2 Mantel-Haenszel contrasts (percentage points; RR = MH risk ratio)', '',
        '| Cells | Exposure | Outcome | Exposed / sample | Exposed / controls in cells with both | Naive RD [CI] | MH rates exposed / control | MH RD [CI] | MH RR [CI] |',
        '|---|---|---|---|---|---|---|---|---|']
for _, r in m.iterrows():
    a, c, d_ = T(r.naive_rd_ci), T(r.mh_rd_ci), T(r.mh_rr_ci)
    out.append(f'| {r.analysis} | {r.exposure} | {r.outcome} | {r.exposed:,} / {r.episodes:,} | {r.exposed_in_cells:,} / {r.controls_in_cells:,} | '
               f'{pp(r.naive_rd)} [{pp(a[0])}, {pp(a[1])}] | {100 * r.mh_rate_exposed:.1f}% / {100 * r.mh_rate_control:.1f}% | '
               f'{pp(r.mh_rd)} [{pp(c[0])}, {pp(c[1])}] | {r.mh_rr:.2f} [{d_[0]:.2f}, {d_[1]:.2f}] |')
out.append('')
bal = pd.read_csv(f'{R}/p2_balance.csv')
bal = bal[bal.analysis == 'primary cells']
out += ['#### P2 balance inside the primary cells (standardized difference exposed - control: raw sample / MH-weighted in cells)', '',
        '| Covariate | ' + ' | '.join(bal.exposure.unique()) + ' |', '|' + '---|' * (1 + bal.exposure.nunique())]
for cov, s in bal.groupby('covariate', sort=False):
    out.append(f'| {cov} | ' + ' | '.join(f'{r.raw_std_diff:+.2f} / {r.cell_std_diff:+.2f}' for _, r in s.iterrows()) + ' |')
out.append('')
p = pd.read_csv(f'{R}/p2b_permutation.csv')
out += ['#### P2b observed contrast against the within-trader permutation null (percentage points)', '',
        '| Statistic | Exposure | Outcome | Observed | Null mean (trader trait only) | Null 95% range | Order-dependent part | p |',
        '|---|---|---|---|---|---|---|---|']
for _, r in p.iterrows():
    out.append(f'| {r.statistic} | {r.exposure} | {r.outcome} | {pp(r.observed)} | {pp(r.null_mean)} | [{pp(r.null_lo)}, {pp(r.null_hi)}] | '
               f'{pp(r.order_dependent)} | {r.p_value:.3f} |')
out.append('')

# ---- Part 3 ----
for tag, lab in (('', 'primary'), ('_embargo', 'embargo (training episodes ending after 2024-10-01 dropped)')):
    s = pd.read_csv(f'{R}/p3_scores{tag}.csv')
    out += [f'#### P3 test AUROC [95% CI], {lab}', '',
            '| Target | Model | Subset | Prevalence | S0 | S1 | S1T | S1L | S1H | S0H |', '|---|---|---|---|---|---|---|---|---|---|']
    for (tg, mo, su), g in s.groupby(['target', 'model', 'subset'], sort=False):
        g = g.set_index('features')
        out.append(f'| {tg} | {mo} | {su} | {g.prevalence.iloc[0]:.3f} | ' + ' | '.join(
            f"{g.loc[f, 'auroc']:.3f} [{T(g.loc[f, 'auroc_ci'])[0]:.3f}, {T(g.loc[f, 'auroc_ci'])[1]:.3f}]" for f in
            ('S0', 'S1', 'S1T', 'S1L', 'S1H', 'S0H')) + ' |')
    out.append('')
    out += [f'#### P3 test log loss / Brier, {lab}', '',
            '| Target | Model | Subset | S0 | S1 | S1T | S1L | S1H | S0H |', '|---|---|---|---|---|---|---|---|---|']
    for (tg, mo, su), g in s.groupby(['target', 'model', 'subset'], sort=False):
        g = g.set_index('features')
        out.append(f'| {tg} | {mo} | {su} | ' + ' | '.join(
            f"{g.loc[f, 'logloss']:.4f} / {g.loc[f, 'brier']:.4f}" for f in ('S0', 'S1', 'S1T', 'S1L', 'S1H', 'S0H')) + ' |')
    out.append('')
    gn = pd.read_csv(f'{R}/p3_gains{tag}.csv')
    out += [f'#### P3 paired gains, {lab} (log loss: negative = better; Brier skill = 1 - Brier(A)/Brier(B))', '',
            '| Target | Model | Subset | A - B | dAUROC [CI] | dLog loss [CI] | Brier skill [CI] | dLog loss base-rate shifted [CI] |',
            '|---|---|---|---|---|---|---|---|']
    for _, g in gn.iterrows():
        if g.comparison == 'S1 - S0':
            continue
        a, l_, bs, rl = T(g.d_auroc_ci), T(g.d_logloss_ci), T(g.brier_skill_ci), T(g.d_recal_logloss_ci)
        out.append(f'| {g.target} | {g.model} | {g.subset} | {g.comparison} | {g.d_auroc:+.3f} [{a[0]:+.3f}, {a[1]:+.3f}] | '
                   f'{g.d_logloss:+.4f} [{l_[0]:+.4f}, {l_[1]:+.4f}] | {100 * g.brier_skill:+.1f}% [{100 * bs[0]:+.1f}, {100 * bs[1]:+.1f}] | '
                   f'{g.d_recal_logloss:+.4f} [{rl[0]:+.4f}, {rl[1]:+.4f}] |')
    out.append('')
imp = pd.read_csv(f'{R}/p3_importance.csv')
out += ['#### P3 grouped permutation importance, HGB S1H, primary (increase in test log loss)', '',
        '| Target | ' + ' | '.join(imp.group.unique()) + ' |', '|' + '---|' * (1 + imp.group.nunique())]
for tg, s in imp.groupby('target', sort=False):
    out.append(f'| {tg} | ' + ' | '.join(f'{r.logloss_increase:.4f}' for _, r in s.iterrows()) + ' |')
open(f'{R}/report_tables.md', 'w').write('\n'.join(out) + '\n')
print(len(out), 'lines')
