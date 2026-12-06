"""Figure: each gate against the leverage cap at the same share of increase orders cut, October-December episodes.

For every gate threshold, the leverage cap's frontier (the builder's caps plus the verifier's extra caps) is interpolated
linearly to the gate's orders cut, and the figure shows gate minus cap, in points of the as-traded run, for liquidations
avoided and for collateral saved (= 100 - collateral destroyed, % of as traded). Error bars: the verifier's 95% intervals
for the learned gate at the three levels of the paper's table (the wider of the trader and calendar-day bootstraps).
Reads liquidation_policy/frontier.csv and verify/frontier_extra.csv; writes images/frontier.pdf.
python -B images/make_frontier.py
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

D = REPO_ROOT + '/experiments/liquidation_policy'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'frontier.pdf')

f = pd.read_csv(f'{D}/frontier.csv')
x = pd.read_csv(f'{D}/verify/frontier_extra.csv')
x['family'] = x.family.replace({'cap_extra': 'cap'})
a = pd.concat([f, x], ignore_index=True)
a['saved'] = 1 - a.destroyed_pct
cap = a[a.family == 'cap'].drop_duplicates('orders_cut').sort_values('orders_cut')

# verifier, liquidation_policy/results.md section 8: G1 minus the dense cap at 14.9 / 33.5 / 47.2% of orders cut
CI_X = [14.9, 33.5, 47.2]
CI = {'liq_avoided': [(4.3, 3.1, 5.6), (1.2, -0.7, 3.4), (-0.1, -2.3, 1.9)],
      'saved': [(-0.4, -1.5, 0.6), (-2.9, -5.1, -1.2), (-1.9, -3.9, 0.0)]}

INK, MUTED, GRID = '#1f1f1e', '#6b6a64', '#e4e3df'
SERIES = [  # fixed categorical order, validated with scripts/validate_palette.js (light); labels give contrast relief
    ('g1', 'Tree gate', '#2a78d6', 'o'),
    ('g3', 'Barrier gate', '#eb6834', 's'),
    ('g2', 'Position-only gate', '#1baf7a', '^'),
]
plt.rcParams.update({'font.family': 'serif', 'font.size': 8, 'axes.edgecolor': MUTED, 'axes.labelcolor': INK,
                     'xtick.color': MUTED, 'ytick.color': MUTED, 'axes.linewidth': 0.6})
fig, axes = plt.subplots(1, 2, figsize=(5.5, 2.45), sharex=True)
panels = [('liq_avoided', 'Liquidations avoided,\ngate minus cap (points)'), ('saved', 'Collateral saved,\ngate minus cap (points)')]
for ax, (col, ylabel) in zip(axes, panels):
    ax.axhline(0, color=MUTED, lw=0.9, zorder=2)
    for fam, label, color, marker in SERIES:
        g = a[(a.family == fam) & (a.orders_cut > 0) & (a.orders_cut <= cap.orders_cut.max())].sort_values('orders_cut')
        d = 100 * (g[col].to_numpy() - np.interp(g.orders_cut, cap.orders_cut, cap[col]))
        ax.plot(100 * g.orders_cut, d, color=color, lw=1.4, marker=marker, ms=3.4, markeredgecolor='white',
                markeredgewidth=0.4, label=label, zorder=3)
    est, lo, hi = np.array(CI[col]).T
    ax.errorbar(CI_X, est, yerr=[est - lo, hi - est], fmt='none', ecolor=SERIES[0][2], elinewidth=0.9, capsize=2,
                zorder=4)
    ax.set_xlim(0, 80)
    ax.set_xlabel('Increase orders refused (%)')
    ax.set_ylabel(ylabel)
    ax.grid(True, color=GRID, lw=0.5)
    ax.set_axisbelow(True)
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    ax.text(79, 0.4, 'leverage cap', ha='right', va='bottom', fontsize=6.5, color=MUTED)
axes[0].set_ylim(-11, 7)
axes[1].set_ylim(-6, 6)
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc='lower center', ncol=3, frameon=False, fontsize=7, bbox_to_anchor=(0.5, -0.01),
           handlelength=2.0, columnspacing=1.6)
fig.tight_layout(rect=(0, 0.08, 1, 1), w_pad=2.0)
fig.savefig(OUT, bbox_inches='tight')
print(OUT)
