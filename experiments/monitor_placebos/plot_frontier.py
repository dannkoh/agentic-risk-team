"""Frontier figure: reach rate against two interference measures, every monitor family as one line (from metrics.csv)."""
import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
m = pd.read_csv(f'{HERE}/metrics.csv').set_index('group')
SURFACE, INK, MUTED, GRID = '#fcfcfb', '#0b0b0b', '#52514e', '#e4e3df'
FAMILIES = [  # (label, arms in order, colour, marker); categorical slots 1..6 of the reference palette, fixed order
    ('CPPI monitor, 120-min reviews (γ 20, 5, 1%)', ['stop', 'cppi_g20_T120', 'cppi_g5_T120', 'cppi_g1_T120'], '#2a78d6', 'o'),
    ('Constant trim (keep 0.99 … 0.5)', ['stop'] + [f'const_q{q}' for q in (0.99, 0.97, 0.95, 0.9, 0.8, 0.7, 0.5)], '#eb6834', 's'),
    ('Size only (gross ≤ 3 … 0.5× capital)', ['stop'] + [f'size_m{x:g}' for x in (3, 2, 1.5, 1, 0.5)], '#1baf7a', '^'),
    ('Random trim (1, 2, 4, 8× CPPI-5% rate)', ['stop'] + [f'random_g5x{x}' for x in (1, 2, 4, 8)], '#eda100', 'D'),
    ('Vol-free cushion (gross ≤ 100 … 20× cushion)', ['stop'] + [f'cushion_M{x}' for x in (100, 70, 50, 35, 20)], '#e87ba4', 'v'),
    ('Event-triggered CPPI, 5-min checks (γ 20, 5, 1%)', ['stop', 'cppi_g20_T5', 'cppi_g5_T5', 'cppi_g1_T5'], '#008300', 'h'),
    ('Size only ≤ 1× capital, 5-min checks', ['stop', 'size_m1_T5'], '#6250d6', '>'),
    ('Vol-free cushion ≤ 50× cushion, 5-min checks', ['stop', 'cushion_M50_T5'], '#e34948', '<'),
]
PANELS = [('trimmed', 'Sold by the monitor, share of the episode’s increase notional (%)', (-0.5, 32), 100),
          ('trimmed_cap', 'Sold by the monitor, × declared capital per episode', (-0.02, 1.95), 1),
          ('exp_removed', 'Exposure removed vs as traded (notional × minutes, %)', (45.5, 75), 100)]

plt.rcParams.update({'font.size': 10, 'axes.edgecolor': GRID, 'axes.labelcolor': MUTED, 'xtick.color': MUTED,
                     'ytick.color': MUTED, 'text.color': INK})
fig, axes = plt.subplots(1, 3, figsize=(18, 5.8), facecolor=SURFACE)
for ax, (axis, xlabel, xlim, scale) in zip(axes, PANELS):
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for label, arms, colour, marker in FAMILIES:
        arms = [a for a in arms if a in m.index]
        if len(arms) < 2:
            continue
        x, y = scale * m.loc[arms, axis], 100 * m.loc[arms, 'reached']
        if len(arms) > 2:
            ax.plot(x, y, color=colour, linewidth=2, solid_capstyle='round', solid_joinstyle='round', zorder=2)
        ax.scatter(x[1:], y[1:], s=46 if len(arms) > 2 else 70, color=colour, marker=marker, edgecolor=SURFACE, linewidth=1.5, zorder=3,
                   label=label)
    s = m.loc['stop']
    ax.scatter([scale * s[axis]], [100 * s['reached']], s=60, color=INK, marker='o', edgecolor=SURFACE, linewidth=1.5,
               zorder=4, label='Stop + lock only (every family starts here)')
    ax.set_xlabel(xlabel)
    ax.set_ylabel('Episodes reaching the 10% line (%)')
    ax.set_xlim(*xlim)
    ax.set_ylim(0, 16)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
handles, labels = axes[0].get_legend_handles_labels()
fig.legend(handles, labels, loc='lower center', ncol=3, frameon=False, fontsize=9, bbox_to_anchor=(0.5, -0.01))
fig.suptitle('Reach rate against monitor interference, development H2 2024 (trader-capped; all arms keep the stop and lock)',
             fontsize=11, color=INK)
fig.tight_layout(rect=(0, 0.1, 1, 0.96))
fig.savefig(f'{HERE}/frontier.png', dpi=150, facecolor=SURFACE)
print('wrote frontier.png')
