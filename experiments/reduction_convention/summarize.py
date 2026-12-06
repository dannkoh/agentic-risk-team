"""Summaries, paired convention differences and briefing comparisons with trader-bootstrap intervals.

Weights: each development episode gets w = min(1, 10 / n), n = the trader's number of development episodes.
Bootstrap: 200 draws resampling whole traders with replacement (seed 0); an episode's weight in a draw is
w times its trader's multiplicity. Every paired difference is computed on the same draw.

Metrics per (convention, arm):
  reached           sum w*reached / sum w (reached = some mark at or below 90% of the running peak)
  depth             sum w*max(max_drawdown - 10%, 0) / sum w
  p90, p99          weighted quantiles of max_drawdown (pretrade.system.weighted_quantiles rule)
  usd_lost_m        sum w*max(0, capital - final equity), $M (declared-capital replay)
  orders_cut        sum w*cut_orders / sum w*increase_orders (as pretrade.system.summarize)
  exposure_removed  1 - sum w*exposure / sum w*exposure(as_traded, same convention)
  mean_return       sum w*(final equity / capital - 1) / sum w
Derived arms (as in frontier_summary.py): 'hindsight:<arm>' applies <arm> only to episodes that reach the line
as traded (under the same convention) and keeps the as-traded row elsewhere.

Usage: python -B summarize.py rows.parquet OUT_DIR
"""
import json, sys
import numpy as np, pandas as pd

DRAWS, CAP, SEED = 200, 10, 0
CONVENTIONS = ['fraction', 'notional', 'notional_rc', 'notional_mark']
ARMS = ['as_traded', 'stop', 'first_book', 'no_loss_adds', 'gross_1x', 'stop+gross_1x', 'lock_2%',
        'stop+cppi_gate+monitor γ=5%', 'stop+cppi_gate+monitor γ=1%', 'hindsight:first_book', 'hindsight:gross_1x']
COLS = ['reached', 'depth', 'max_drawdown', 'loss_usd', 'cut_orders', 'increases', 'exposure', 'ret', 'final_equity',
        'partial_hits', 'capped', 'stopped', 'monitor_cut', 'cut_notional']
METRICS = ['reached', 'depth', 'p90', 'p99', 'usd_lost_m', 'orders_cut', 'exposure_removed', 'mean_return']
CPPI5, CPPI1 = 'stop+cppi_gate+monitor γ=5%', 'stop+cppi_gate+monitor γ=1%'


def load(path):
    d = pd.read_parquet(path)
    d['depth'] = np.maximum(d['max_drawdown'] - 0.10, 0.0)
    for c in ('reached', 'stopped'):
        d[c] = d[c].astype(float)
    base = d[(d.convention == 'fraction') & (d.policy == 'as_traded')].sort_values(['account', 'episode'])
    index = pd.MultiIndex.from_frame(base[['account', 'episode']])
    accounts, code = np.unique(base['account'].to_numpy(), return_inverse=True)
    w = np.minimum(1.0, CAP / np.bincount(code))[code]
    G = {}
    for (c, p), g in d.groupby(['convention', 'policy'], sort=False):
        g = g.set_index(['account', 'episode']).loc[index]
        G[(c, p)] = {k: g[k].to_numpy(np.float64) for k in COLS}
    for c in CONVENTIONS:
        if (c, 'as_traded') not in G:
            continue
        hit = G[(c, 'as_traded')]['reached'] > 0
        for p in ('first_book', 'gross_1x'):
            G[(c, f'hindsight:{p}')] = {k: np.where(hit, G[(c, p)][k], G[(c, 'as_traded')][k]) for k in COLS}
    return d, G, index, code, w


def quantiles(x, W, qs):
    """Weighted quantiles of x for every row of W (pretrade.system.weighted_quantiles rule)."""
    order = np.argsort(x, kind='stable')
    xs = x[order]
    cum = np.cumsum(W[:, order], axis=1)
    cum /= cum[:, -1:]
    out = []
    for q in qs:
        i = np.minimum((cum < q).sum(axis=1), len(x) - 1)
        out.append(xs[i])
    return out


def metrics(g, base, W):
    s = W.sum(axis=1)
    p90, p99 = quantiles(g['max_drawdown'], W, (0.90, 0.99))
    return dict(reached=W @ g['reached'] / s, depth=W @ g['depth'] / s, p90=p90, p99=p99,
                usd_lost_m=W @ g['loss_usd'] / 1e6, orders_cut=(W @ g['cut_orders']) / np.maximum(W @ g['increases'], 1e-12),
                exposure_removed=1 - (W @ g['exposure']) / (W @ base['exposure']),
                mean_return=W @ g['ret'] / s)


def ci(a):
    return [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))]


def main(path, out):
    d, G, index, code, w = load(path)
    rng = np.random.default_rng(SEED)
    T = code.max() + 1
    counts = np.stack([np.bincount(rng.integers(0, T, T), minlength=T) for _ in range(DRAWS)])
    W = np.vstack([w[None, :], counts[:, code] * w[None, :]])          # row 0 is the point estimate
    M = {}
    for c in CONVENTIONS:
        for p in ARMS:
            if (c, p) in G:
                M[(c, p)] = metrics(G[(c, p)], G[(c, 'as_traded')], W)
    res = dict(episodes=int(len(w)), traders=int(T), draws=DRAWS, levels=[], convention_diffs=[], comparisons=[],
               diagnostics=[], rankings={}, unweighted=[])
    for (c, p), m in M.items():
        res['levels'].append(dict(convention=c, arm=p, **{k: float(v[0]) for k, v in m.items()},
                                  **{f'{k}_ci': ci(v[1:]) for k, v in m.items()}))
    # paired convention differences per arm
    for c in CONVENTIONS[1:]:
        for p in ARMS:
            if (c, p) not in M:
                continue
            a, b = M[(c, p)], M[('fraction', p)]
            res['convention_diffs'].append(dict(convention=c, arm=p, **{k: float(a[k][0] - b[k][0]) for k in METRICS},
                                                **{f'{k}_ci': ci(a[k][1:] - b[k][1:]) for k in METRICS}))
    # briefing comparisons: (label, arm A, arm B); difference A - B and, for some, the share removed 1 - A/B
    comps = [('5.1 first_book - as_traded', 'first_book', 'as_traded'),
             ('5.1 no_loss_adds - as_traded', 'no_loss_adds', 'as_traded'),
             ('5.1 first_book - no_loss_adds', 'first_book', 'no_loss_adds'),
             ('5.2 gross_1x - lock_2%', 'gross_1x', 'lock_2%'),
             ('5.2 gross_1x - first_book', 'gross_1x', 'first_book'),
             ('5.2 gross_1x - no_loss_adds', 'gross_1x', 'no_loss_adds'),
             ('5.2 hindsight:gross_1x - gross_1x', 'hindsight:gross_1x', 'gross_1x'),
             ('5.2 hindsight:first_book - gross_1x', 'hindsight:first_book', 'gross_1x'),
             ('5.3 stop - as_traded', 'stop', 'as_traded'),
             ('5.3 stop+gross_1x - stop', 'stop+gross_1x', 'stop'),
             ('5.3 cppi5 - stop', CPPI5, 'stop'),
             ('5.3 cppi5 - stop+gross_1x', CPPI5, 'stop+gross_1x'),
             ('5.3 cppi1 - stop+gross_1x', CPPI1, 'stop+gross_1x'),
             ('5.3 cppi1 - cppi5', CPPI1, CPPI5),
             ('ranking check: stop+gross_1x - lock_2%', 'stop+gross_1x', 'lock_2%')]
    for label, A, B in comps:
        per = {}
        for c in CONVENTIONS:
            if (c, A) not in M:
                continue
            a, b = M[(c, A)], M[(c, B)]
            diff = {k: a[k] - b[k] for k in METRICS}
            share = {k: 1 - a[k] / b[k] for k in ('reached', 'depth')}
            per[c] = (diff, share)
            res['comparisons'].append(dict(label=label, convention=c, **{k: float(v[0]) for k, v in diff.items()},
                                           **{f'{k}_ci': ci(v[1:]) for k, v in diff.items()},
                                           reached_removed=float(share['reached'][0]), reached_removed_ci=ci(share['reached'][1:]),
                                           depth_removed=float(share['depth'][0]), depth_removed_ci=ci(share['depth'][1:])))
        for c in CONVENTIONS[1:]:
            if c not in per:
                continue
            dd = {k: per[c][0][k] - per['fraction'][0][k] for k in METRICS}
            sh = {k: per[c][1][k] - per['fraction'][1][k] for k in ('reached', 'depth')}
            res['comparisons'].append(dict(label=label, convention=f'{c} minus fraction', **{k: float(v[0]) for k, v in dd.items()},
                                           **{f'{k}_ci': ci(v[1:]) for k, v in dd.items()},
                                           reached_removed=float(sh['reached'][0]), reached_removed_ci=ci(sh['reached'][1:]),
                                           depth_removed=float(sh['depth'][0]), depth_removed_ci=ci(sh['depth'][1:])))
    # diagnostics: how often the convention changed anything (unweighted counts and trader-capped shares)
    for c in CONVENTIONS[1:]:
        for p in ARMS:
            if (c, p) not in G or p.startswith('hindsight'):
                continue
            g, f = G[(c, p)], G[('fraction', p)]
            changed = np.abs(g['final_equity'] - f['final_equity']) > 1e-9 * np.maximum(np.abs(f['final_equity']), 1.0)
            changed |= np.abs(g['max_drawdown'] - f['max_drawdown']) > 1e-12
            up = (g['reached'] > f['reached']); down = (g['reached'] < f['reached'])
            res['diagnostics'].append(dict(convention=c, arm=p, episodes_with_partial_hit=int((g['partial_hits'] > 0).sum()),
                                           partial_hits=int(g['partial_hits'].sum()), capped=int(g['capped'].sum()),
                                           episodes_changed=int(changed.sum()), share_changed_w=float(w @ changed / w.sum()),
                                           reach_gained=int(up.sum()), reach_lost=int(down.sum()),
                                           max_abs_dret=float(np.max(np.abs(g['ret'] - f['ret']))),
                                           max_abs_ddd=float(np.max(np.abs(g['max_drawdown'] - f['max_drawdown'])))))
    # rankings per convention (point estimates)
    for c in CONVENTIONS:
        res['rankings'][c] = {k: [p for p, _ in sorted(((p, M[(c, p)][k][0]) for p in ARMS if (c, p) in M), key=lambda x: x[1])]
                              for k in ('reached', 'depth', 'p90', 'p99', 'usd_lost_m', 'orders_cut')}
    # unweighted aggregates as the briefing's sections 5.1 / 5.2 computed them (frontier_summary.py)
    for c in CONVENTIONS:
        base = G[(c, 'as_traded')]
        for p in ARMS:
            if (c, p) not in G:
                continue
            g = G[(c, p)]
            res['unweighted'].append(dict(convention=c, arm=p, usd_lost_m=float(g['loss_usd'].sum() / 1e6),
                                          orders_cut=float(g['cut_orders'].sum() / g['increases'].sum()),
                                          orders_cut_base=float(g['cut_orders'].sum() / base['increases'].sum()),
                                          exposure_removed=float(1 - g['exposure'].sum() / base['exposure'].sum())))
    with open(f'{out}/summary.json', 'w') as fh:
        json.dump(res, fh, indent=1, ensure_ascii=False)
    write_tables(res, out)


def pct(x, d=2):
    return f'{100 * x:.{d}f}%'


def fci(v, c, d=2, scale=100, unit='%'):
    return f'{scale * v:+.{d}f}{unit} [{scale * c[0]:+.{d}f}, {scale * c[1]:+.{d}f}]'


def write_tables(res, out):
    L = []
    lv = pd.DataFrame(res['levels'])
    L.append('## Levels per arm and convention (trader-capped; 95% trader-bootstrap CI on reached)\n')
    L.append('| Convention | Arm | Reached [95% CI] | Depth | p90 dd | p99 dd | USD lost ($M, w) | Orders cut | Exposure removed | Mean return |')
    L.append('|---|---|---|---|---|---|---|---|---|---|')
    for p in ARMS:
        for c in CONVENTIONS:
            r = lv[(lv.arm == p) & (lv.convention == c)]
            if not len(r):
                continue
            r = r.iloc[0]
            L.append(f"| {c} | {p} | {pct(r.reached)} [{pct(r.reached_ci[0])}, {pct(r.reached_ci[1])}] | {pct(r.depth, 3)} | "
                     f"{pct(r.p90, 1)} | {pct(r.p99, 1)} | {r.usd_lost_m:.2f} | {pct(r.orders_cut, 1)} | {pct(r.exposure_removed, 1)} | "
                     f"{100 * r.mean_return:+.3f}% |")
    cd = pd.DataFrame(res['convention_diffs'])
    for c in CONVENTIONS[1:]:
        L.append(f'\n## Paired difference {c} minus fraction, per arm (percentage points; USD in $M; 95% trader-bootstrap CI)\n')
        L.append('| Arm | Δ reached | Δ depth | Δ p90 | Δ p99 | Δ USD lost ($M) | Δ orders cut | Δ exposure removed | Δ mean return |')
        L.append('|---|---|---|---|---|---|---|---|---|')
        for _, r in cd[cd.convention == c].iterrows():
            L.append(f"| {r.arm} | {fci(r.reached, r.reached_ci)} | {fci(r.depth, r.depth_ci, 3)} | {fci(r.p90, r.p90_ci)} | "
                     f"{fci(r.p99, r.p99_ci)} | {fci(r.usd_lost_m, r.usd_lost_m_ci, 2, 1, '')} | {fci(r.orders_cut, r.orders_cut_ci)} | "
                     f"{fci(r.exposure_removed, r.exposure_removed_ci)} | {fci(r.mean_return, r.mean_return_ci, 3)} |")
    cm = pd.DataFrame(res['comparisons'])
    L.append('\n## Briefing comparisons (arm A minus arm B) under each convention, and the change in the comparison\n')
    L.append('| Comparison | Convention | Δ reached | Share of reaches removed (1 − A/B) | Δ depth | Share of depth removed | Δ p99 | Δ orders cut |')
    L.append('|---|---|---|---|---|---|---|---|')
    for _, r in cm.iterrows():
        L.append(f"| {r.label} | {r.convention} | {fci(r.reached, r.reached_ci)} | {fci(r.reached_removed, r.reached_removed_ci, 1)} | "
                 f"{fci(r.depth, r.depth_ci, 3)} | {fci(r.depth_removed, r.depth_removed_ci, 1)} | {fci(r.p99, r.p99_ci, 1)} | "
                 f"{fci(r.orders_cut, r.orders_cut_ci, 1)} |")
    dg = pd.DataFrame(res['diagnostics'])
    L.append('\n## Diagnostics: where the convention changed anything (unweighted counts unless marked)\n')
    L.append('| Convention | Arm | Episodes with a partial decrease on a held leg | Partial decreases applied | Turned into whole-leg closes | Episodes changed | Share changed (w) | Reach gained / lost | max abs Δ return | max abs Δ max dd |')
    L.append('|---|---|---|---|---|---|---|---|---|---|')
    for _, r in dg.iterrows():
        L.append(f"| {r.convention} | {r.arm} | {r.episodes_with_partial_hit:,} | {r.partial_hits:,} | {r.capped:,} | {r.episodes_changed:,} | "
                 f"{pct(r.share_changed_w)} | {r.reach_gained} / {r.reach_lost} | {r.max_abs_dret:.3g} | {r.max_abs_ddd:.3g} |")
    L.append('\n## Rankings (ascending, point estimates)\n')
    for k in ('reached', 'depth', 'p90', 'p99', 'usd_lost_m', 'orders_cut'):
        same = all(res['rankings'][c][k] == res['rankings']['fraction'][k] for c in CONVENTIONS)
        L.append(f'- {k}: identical across conventions: {same}')
        for c in CONVENTIONS:
            L.append(f'  - {c}: ' + ' < '.join(res['rankings'][c][k]))
    uw = pd.DataFrame(res['unweighted'])
    L.append('\n## Unweighted aggregates (the way briefing 5.1/5.2 computed USD lost, orders cut and exposure removed)\n')
    L.append('| Convention | Arm | USD lost ($M, unweighted) | Orders cut (unweighted, own increases) | Orders cut (unweighted, over as-traded increases) | Exposure removed (unweighted) |')
    L.append('|---|---|---|---|---|---|')
    for _, r in uw.iterrows():
        L.append(f'| {r.convention} | {r.arm} | {r.usd_lost_m:.1f} | {pct(r.orders_cut, 1)} | {pct(r.orders_cut_base, 1)} | {pct(r.exposure_removed, 1)} |')
    open(f'{out}/tables.md', 'w').write('\n'.join(L) + '\n')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
