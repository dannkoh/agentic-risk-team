"""Trader-capped summaries, trader-bootstrap intervals and tables for the lock/cadence experiment.

Usage: python -B summarize.py PARTS_DIR OUT_PREFIX
Writes OUT_PREFIX.json (every metric for every arm: point, 95% interval; and paired differences) and
OUT_PREFIX.md (the tables used in results.md), and prints the sanity checks.

Weights: each episode gets w = min(1, 10 / n), n = the trader's (account's) number of development episodes.
Intervals: 200 draws resampling whole traders with replacement; an episode's weight in a draw is
w x (times its trader was drawn); 2.5th and 97.5th percentiles. Differences are paired (same draw).
"""
import glob
import json
import sys

import numpy as np
import pandas as pd

CAP, DRAWS, SEED, DD = 10, 200, 0, 0.10
COLUMNS = ['account', 'episode', 'arm', 'capital', 'reached', 'max_dd', 'stops', 'final_equity', 'exposure',
           'increases', 'cut_orders', 'cut_notional', 'monitor_cut', 'reviews', 'forced', 'lock_cuts',
           'lock_cut_notional', 'removed_total', 'removed_within', 'removed_before_breach0', 'removed_before_stop',
           'cut_orders_within', 'cut_notional_within', 'recovered_any0', 'ends_above0', 'minutes_above_after_breach0',
           'increase_notional', 'liquidations']


def load(parts):
    frames = []
    for p in sorted(glob.glob(f'{parts}/arms-*.parquet')):
        f = pd.read_parquet(p)
        f = f[~f['arm'].str.startswith('base_')]
        frames.append(f[[c for c in COLUMNS if c in f.columns]])
    return pd.concat(frames, ignore_index=True)


def wquantile_rows(x, W, q):
    """system.weighted_quantiles for every row of W at once (row 0 is the point estimate)."""
    order = np.argsort(x, kind='stable')
    xs = x[order]
    cum = np.cumsum(W[:, order], axis=1)
    cum /= cum[:, -1:]
    out = np.empty(len(W))
    for r in range(len(W)):
        out[r] = xs[min(np.searchsorted(cum[r], q), len(xs) - 1)]
    return out


def main(parts, prefix):
    d = load(parts)
    base = d[d.arm == 'as_traded'].set_index(['account', 'episode']).sort_index()
    index = base.index
    accounts, code = np.unique(index.get_level_values('account'), return_inverse=True)
    w = np.minimum(1.0, CAP / np.bincount(code))[code]
    rng = np.random.default_rng(SEED)
    counts = np.stack([np.bincount(rng.integers(0, len(accounts), len(accounts)), minlength=len(accounts))
                       for _ in range(DRAWS)])
    W = np.vstack([w[None, :], counts[:, code] * w[None, :]])        # row 0: point; rows 1..: draws
    exposure0 = base['exposure'].to_numpy()
    notional0 = base['increase_notional'].to_numpy()
    final0 = base['final_equity'].to_numpy()

    def mean(x):
        return (W @ x) / W.sum(axis=1)

    def ratio(x, y):
        return (W @ x) / (W @ y)

    results, unweighted = {}, {}
    for arm, g in d.groupby('arm', sort=False):
        g = g.set_index(['account', 'episode']).loc[index]
        col = lambda c: g[c].to_numpy(np.float64)                     # noqa: E731
        stops, maxdd, final, capital = col('stops'), col('max_dd'), col('final_equity'), col('capital')
        loss = np.maximum(capital - final, 0.0)
        removed_total = exposure0 - col('exposure')                    # equals the per-minute sum up to rounding
        m = dict(
            reached=mean(col('reached')),
            stopped=mean((stops >= 1).astype(float)),
            stops_per_episode=mean(stops),
            stops_per_stopped_episode=ratio(stops, (stops >= 1).astype(float)),
            depth=mean(np.maximum(maxdd - DD, 0.0)),
            p50=wquantile_rows(maxdd, W, 0.5), p90=wquantile_rows(maxdd, W, 0.9), p99=wquantile_rows(maxdd, W, 0.99),
            loss_musd=(W @ loss) / 1e6,
            pnl_musd=(W @ (final - capital)) / 1e6,
            pnl_vs_traded_musd=(W @ (final - final0)) / 1e6,
            mean_return=mean(final / capital - 1),
            orders_cut=ratio(col('cut_orders'), col('increases')),
            orders_cut_by_stop=ratio(col('lock_cuts'), col('increases')),
            orders_cut_within=ratio(col('cut_orders_within'), col('increases')),
            exposure_removed=1 - ratio(col('exposure'), exposure0),
            removed_within=ratio(col('removed_within'), exposure0),
            removed_within_share=ratio(col('removed_within'), removed_total) if arm != 'as_traded' else 0 * mean(stops),
            removed_before_stop=ratio(col('removed_before_stop'), exposure0),
            removed_after_stop=ratio(removed_total - col('removed_before_stop'), exposure0),
            removed_before_breach0=ratio(col('removed_before_breach0'), exposure0),
            order_cut_notional_share=ratio(col('cut_notional'), notional0),
            monitor_trim_musd=(W @ col('monitor_cut')) / 1e6,
            monitor_trim_share=ratio(col('monitor_cut'), notional0),
            reviews_per_episode=mean(col('reviews')),
            forced=mean(col('forced').astype(float)),
        )
        results[arm] = m
        unweighted[arm] = dict(loss_musd=float(loss.sum() / 1e6), pnl_musd=float((final - capital).sum() / 1e6),
                               exposure_removed=float(1 - g['exposure'].sum() / exposure0.sum()),
                               orders_cut=float(g['cut_orders'].sum() / g['increases'].sum()))

    def point(arm, metric):
        v = results[arm][metric]
        return dict(point=float(v[0]), lo=float(np.percentile(v[1:], 2.5)), hi=float(np.percentile(v[1:], 97.5)))

    def diff(arm, ref, metric):
        v = results[arm][metric] - results[ref][metric]
        return dict(point=float(v[0]), lo=float(np.percentile(v[1:], 2.5)), hi=float(np.percentile(v[1:], 97.5)))

    metrics = list(next(iter(results.values())).keys())
    report = dict(episodes=int(len(index)), traders=int(len(accounts)), weight_total=float(w.sum()),
                  arms={a: {m: point(a, m) for m in metrics} for a in results}, unweighted=unweighted)
    pairs = [(a, 'lock') for a in ('restart', 'cooloff_60', 'cooloff_1440', 'as_traded')]
    for kind in ('gm', 'mon'):
        for dlt in (5, 15, 30, 60, 240):
            pairs.append((f'cppi_{kind}_d{dlt}', f'cppi_{kind}_d120'))
            pairs.append((f'cppi_{kind}_d{dlt}_h{dlt}', f'cppi_{kind}_d120'))
            pairs.append((f'cppi_{kind}_d{dlt}_h{dlt}', f'cppi_{kind}_d{dlt}'))
        pairs.append((f'cppi_{kind}_d120_restart', f'cppi_{kind}_d120'))
        for dlt in (5, 15, 30, 60, 120, 240):
            pairs.append((f'cppi_{kind}_d{dlt}', 'lock'))
            pairs.append((f'cppi_{kind}_d{dlt}', 'cppi_gate'))
    pairs.append(('cppi_gate', 'lock'))
    pairs.append(('cppi_gm_d120_restart', 'restart'))
    pairs.append(('cppi_mon_d120_restart', 'restart'))
    report['differences'] = {f'{a} - {r}': {m: diff(a, r, m) for m in metrics}
                             for a, r in pairs if a in results and r in results}

    # How much of each rung's protection and cost is the lock: per draw, (RESTART twin - LOCK) relative to the
    # LOCK rung's own effect (protection: as traded - LOCK; cost: LOCK - 0).
    def share(num, den):
        v = num / den
        return dict(point=float(v[0]), lo=float(np.percentile(v[1:], 2.5)), hi=float(np.percentile(v[1:], 97.5)))
    T = results['as_traded']
    report['lock_share'] = {}
    for lock_arm, restart_arm in (('lock', 'restart'), ('cppi_gm_d120', 'cppi_gm_d120_restart'),
                                  ('cppi_mon_d120', 'cppi_mon_d120_restart'), ('lock', 'cooloff_1440'),
                                  ('lock', 'cooloff_60')):
        if restart_arm not in results:
            continue
        L, S = results[lock_arm], results[restart_arm]
        report['lock_share'][f'{lock_arm} vs {restart_arm}'] = dict(
            depth=share(S['depth'] - L['depth'], T['depth'] - L['depth']),
            p99=share(S['p99'] - L['p99'], T['p99'] - L['p99']),
            loss_musd=share(S['loss_musd'] - L['loss_musd'], T['loss_musd'] - L['loss_musd']),
            exposure_removed=share(L['exposure_removed'] - S['exposure_removed'], L['exposure_removed']),
            removed_within=share(L['removed_within'] - S['removed_within'], L['removed_within']),
            orders_cut=share(L['orders_cut'] - S['orders_cut'], L['orders_cut']))

    # As-traded behaviour after the first breach, among episodes that reach the line (the LOCK's stopped set).
    reached0 = base['reached'].to_numpy(bool)
    wr = w[reached0]
    after = dict(
        reaching_episodes=int(reached0.sum()),
        recovers_above_line_later=float(wr @ base['recovered_any0'].to_numpy(float)[reached0] / wr.sum()),
        ends_above_line=float(wr @ base['ends_above0'].to_numpy(float)[reached0] / wr.sum()),
        median_minutes_above_line_after_breach=float(np.median(base['minutes_above_after_breach0'].to_numpy(float)[reached0])),
        as_traded_pnl_after_stop_musd=None)
    lock = d[d.arm == 'lock'].set_index(['account', 'episode']).loc[index]
    gap = (final0 - lock['final_equity'].to_numpy())[reached0]
    after['as_traded_minus_lock_final_equity_musd_w'] = float(wr @ gap / 1e6)
    after['share_where_as_traded_ends_richer_than_lock'] = float(wr @ (gap > 0) / wr.sum())
    report['after_breach_as_traded'] = after

    # Sanity checks against the cluster ladder (system_ladder) and section 5.3.
    A = report['arms']
    checks = [('as_traded reached', A['as_traded']['reached']['point'], 0.1493, 0.0005),
              ('as_traded depth', A['as_traded']['depth']['point'], 0.0272, 0.0005),
              ('as_traded p99', A['as_traded']['p99']['point'], 0.822, 0.0015),
              ('lock reached', A['lock']['reached']['point'], 0.1493, 0.0005),
              ('lock depth', A['lock']['depth']['point'], 0.0010, 0.00005),
              ('lock p99', A['lock']['p99']['point'], 0.120, 0.0015),
              ('lock orders cut', A['lock']['orders_cut']['point'], 0.235, 0.0015),
              ('lock exposure removed (cluster 49.4%)', A['lock']['exposure_removed']['point'], 0.4936, 0.002)]
    if 'cppi_gm_d120' in A:
        checks += [('cppi gate+monitor reached (5.3: 8.1%)', A['cppi_gm_d120']['reached']['point'], 0.0811, 0.0010),
                   ('cppi monitor-only reached (5.3: 10.4%)', A['cppi_mon_d120']['reached']['point'], 0.1043, 0.0010),
                   ('cppi gate+monitor orders cut (table: 25.6%)', A['cppi_gm_d120']['orders_cut']['point'], 0.2562, 0.0015),
                   ('cppi monitor-only orders cut (table: 20.8%)', A['cppi_mon_d120']['orders_cut']['point'], 0.2079, 0.0015)]
    checks.append(('as_traded USD lost, unweighted $M (5.1: 53.9)', unweighted['as_traded']['loss_musd'], 53.9, 0.1))
    report['sanity'] = [dict(name=n, value=v, target=t, tolerance=tol, ok=bool(abs(v - t) <= tol)) for n, v, t, tol in checks]
    for c in report['sanity']:
        print(f"{'PASS' if c['ok'] else 'FAIL'}  {c['name']}: {c['value']:.5g} (target {c['target']})")
    with open(f'{prefix}.json', 'w') as f:
        json.dump(report, f, indent=1)
    with open(f'{prefix}.md', 'w') as f:
        f.write(tables(report))
    print(tables(report))


# ---------- tables ----------

def ci(x, fmt='{:.2%}', scale=1.0):
    return f"{fmt.format(x['point'] * scale)} [{fmt.format(x['lo'] * scale)}, {fmt.format(x['hi'] * scale)}]"


def pt(x, fmt='{:.2%}', scale=1.0):
    return fmt.format(x['point'] * scale)


def tables(R):
    A, D = R['arms'], R['differences']
    out = [f"Episodes {R['episodes']:,}; traders {R['traders']:,}; trader-capped weight total {R['weight_total']:,.0f}.\n"]
    names = dict(as_traded='As traded (no stop)', lock='LOCK (stop, no new risk to episode end)',
                 restart='RESTART (stop, peak reset, re-armed at once)', cooloff_60='COOLOFF_60',
                 cooloff_1440='COOLOFF_1440')
    out.append('### A1. Stop variants: protection\n')
    out.append('| Arm | Stopped at least once | Stop-outs per episode | per stopped episode | Reached the original line '
               '| Depth past the original line | Max drawdown p90 | p99 [95% CI] |')
    out.append('|---|---|---|---|---|---|---|---|')
    for a in names:
        if a not in A:
            continue
        x = A[a]
        out.append(f"| {names[a]} | {ci(x['stopped'])} | {pt(x['stops_per_episode'], '{:.4f}')} | "
                   f"{pt(x['stops_per_stopped_episode'], '{:.3f}')} | {pt(x['reached'])} | {ci(x['depth'], '{:.3%}')} | "
                   f"{pt(x['p90'], '{:.1%}')} | {ci(x['p99'], '{:.1%}')} |")
    out.append('\n### A2. Stop variants: cost and interference\n')
    out.append('| Arm | USD lost, $M (trader-capped) | Net PnL, $M | PnL vs as traded, $M | Orders cut [95% CI] '
               '| Exposure removed [95% CI] | Removed while as-traded above its line (% of as-traded exposure) [95% CI] '
               '| ... as share of exposure removed | Orders cut while as-traded above its line |')
    out.append('|---|---|---|---|---|---|---|---|---|')
    for a in names:
        if a not in A:
            continue
        x = A[a]
        out.append(f"| {names[a]} | {ci(x['loss_musd'], '{:.2f}')} | {pt(x['pnl_musd'], '{:+.2f}')} | "
                   f"{ci(x['pnl_vs_traded_musd'], '{:+.2f}')} | {ci(x['orders_cut'], '{:.1%}')} | "
                   f"{ci(x['exposure_removed'], '{:.1%}')} | {ci(x['removed_within'], '{:.1%}')} | "
                   f"{pt(x['removed_within_share'], '{:.1%}')} | {pt(x['orders_cut_within'], '{:.1%}')} |")
    out.append('\n### A3. Paired differences against LOCK (trader bootstrap, 200 draws)\n')
    out.append('| Arm − LOCK | Stopped share | Depth past original line | p99 max drawdown | USD lost, $M | Net PnL, $M '
               '| Orders cut | Exposure removed | Removed while as-traded above line |')
    out.append('|---|---|---|---|---|---|---|---|---|')
    for a in ('restart', 'cooloff_60', 'cooloff_1440'):
        k = f'{a} - lock'
        if k not in D:
            continue
        x = D[k]
        out.append(f"| {names[a]} | {ci(x['stopped'], '{:+.2%}')} | {ci(x['depth'], '{:+.3%}')} | {ci(x['p99'], '{:+.1%}')} | "
                   f"{ci(x['loss_musd'], '{:+.2f}')} | {ci(x['pnl_musd'], '{:+.2f}')} | {ci(x['orders_cut'], '{:+.1%}')} | "
                   f"{ci(x['exposure_removed'], '{:+.1%}')} | {ci(x['removed_within'], '{:+.1%}')} |")
    a = R['after_breach_as_traded']
    out.append(f"\nAs traded, among the {a['reaching_episodes']:,} episodes that reach the line (the set LOCK stops): "
               f"{a['recovers_above_line_later']:.1%} return above their line at some later minute and "
               f"{a['ends_above_line']:.1%} end the episode above it (trader-capped); median minutes above the line after "
               f"the first breach {a['median_minutes_above_line_after_breach']:.0f}. As-traded final equity minus LOCK final "
               f"equity, summed (trader-capped): ${a['as_traded_minus_lock_final_equity_musd_w']:+.2f}M; the as-traded "
               f"account ends richer than LOCK in {a['share_where_as_traded_ends_richer_than_lock']:.1%} of them.\n")

    def brow(label, a):
        x = A[a]
        return (f"| {label} | {ci(x['reached'])} | {pt(x['depth'], '{:.3%}')} | {ci(x['p99'], '{:.1%}')} | "
                f"{pt(x['loss_musd'], '{:.2f}')} | "
                f"{ci(x['exposure_removed'], '{:.1%}')} | {ci(x['orders_cut'], '{:.1%}')} | "
                f"{pt(x['monitor_trim_musd'], '{:.1f}')} | {pt(x['monitor_trim_share'], '{:.1%}')} | "
                f"{pt(x['reviews_per_episode'], '{:.1f}')} | {pt(x['removed_before_stop'], '{:.1%}')} | "
                f"{pt(x['removed_before_breach0'], '{:.2%}')} | "
                f"{pt(x['removed_within'], '{:.1%}')} |")
    head = ('| Arm | Reached [95% CI] | Depth | p99 [95% CI] | USD lost, $M | Exposure removed [95% CI] | Orders cut [95% CI] '
            '| Monitor-trimmed notional, $M | ... as share of as-traded increase notional | Reviews per episode '
            '| Removed outside the post-stop period | Removed before the as-traded first breach | Removed while as-traded above line |')
    out.append('### B1. CPPI γ = 5%, stop + lock, horizon H = 120 min, review interval swept\n')
    out.append(head)
    out.append('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for a, label in (('lock', 'Stop only (LOCK)'), ('cppi_gate', 'CPPI gate only')):
        if a in A:
            out.append(brow(label, a))
    for kind, label in (('gm', 'gate + monitor'), ('mon', 'monitor only')):
        for dlt in (5, 15, 30, 60, 120, 240):
            a = f'cppi_{kind}_d{dlt}'
            if a in A:
                out.append(brow(f'{label}, every {dlt} min', a))
    out.append('\n### B2. Horizon matched to the interval (H = review interval)\n')
    out.append(head)
    out.append('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for kind, label in (('gm', 'gate + monitor'), ('mon', 'monitor only')):
        for dlt in (5, 15, 30, 60, 120, 240):
            a = f'cppi_{kind}_d{dlt}_h{dlt}' if dlt != 120 else f'cppi_{kind}_d120'
            if a in A:
                out.append(brow(f'{label}, every {dlt} min, H = {dlt}', a))
    out.append('\n### B3. Paired differences against the 120-minute rung (same kind, H = 120)\n')
    out.append('| Comparison | Reached | Depth | p99 | Exposure removed | Orders cut |')
    out.append('|---|---|---|---|---|---|')
    for kind in ('gm', 'mon'):
        for dlt in (5, 15, 30, 60, 240):
            for a in (f'cppi_{kind}_d{dlt}', f'cppi_{kind}_d{dlt}_h{dlt}'):
                k = f'{a} - cppi_{kind}_d120'
                if k in D:
                    x = D[k]
                    out.append(f"| {k} | {ci(x['reached'], '{:+.2%}')} | {ci(x['depth'], '{:+.3%}')} | "
                               f"{ci(x['p99'], '{:+.2%}')} | {ci(x['exposure_removed'], '{:+.2%}')} | "
                               f"{ci(x['orders_cut'], '{:+.2%}')} |")
    out.append('\n### B4. Monitor value over the stop alone and over the gate alone\n')
    out.append('| Comparison | Reached | Depth | p99 | Exposure removed | Orders cut | USD lost, $M |')
    out.append('|---|---|---|---|---|---|---|')
    for k in ['cppi_gate - lock'] + [f'cppi_mon_d{x} - lock' for x in (5, 15, 30, 60, 120, 240)] + \
             [f'cppi_gm_d{x} - cppi_gate' for x in (5, 15, 30, 60, 120, 240)]:
        if k in D:
            x = D[k]
            out.append(f"| {k} | {ci(x['reached'], '{:+.2%}')} | {ci(x['depth'], '{:+.3%}')} | {ci(x['p99'], '{:+.2%}')} | "
                       f"{ci(x['exposure_removed'], '{:+.2%}')} | {ci(x['orders_cut'], '{:+.2%}')} | "
                       f"{ci(x['loss_musd'], '{:+.2f}')} |")
    out.append('\n### B5. The lock inside the CPPI rungs (120-minute reviews, H = 120)\n')
    out.append('| Arm | Stopped | Stop-outs per episode | Reached | Depth past original line | p99 | USD lost, $M '
               '| Orders cut | Exposure removed | Removed after the first stop | Removed while as-traded above line |')
    out.append('|---|---|---|---|---|---|---|---|---|---|---|')
    for a, label in (('lock', 'Stop, LOCK'), ('restart', 'Stop, RESTART'), ('cppi_gm_d120', 'CPPI gate+monitor, LOCK'),
                     ('cppi_gm_d120_restart', 'CPPI gate+monitor, RESTART'), ('cppi_mon_d120', 'CPPI monitor, LOCK'),
                     ('cppi_mon_d120_restart', 'CPPI monitor, RESTART')):
        if a in A:
            x = A[a]
            out.append(f"| {label} | {pt(x['stopped'])} | {pt(x['stops_per_episode'], '{:.4f}')} | {pt(x['reached'])} | "
                       f"{ci(x['depth'], '{:.3%}')} | {ci(x['p99'], '{:.1%}')} | {pt(x['loss_musd'], '{:.2f}')} | "
                       f"{ci(x['orders_cut'], '{:.1%}')} | {ci(x['exposure_removed'], '{:.1%}')} | "
                       f"{pt(x['removed_after_stop'], '{:.1%}')} | {pt(x['removed_within'], '{:.1%}')} |")
    out.append('\n| Difference | Depth | p99 | USD lost, $M | Orders cut | Exposure removed |')
    out.append('|---|---|---|---|---|---|')
    for k in ('restart - lock', 'cppi_gm_d120_restart - cppi_gm_d120', 'cppi_mon_d120_restart - cppi_mon_d120'):
        if k in D:
            x = D[k]
            out.append(f"| {k} | {ci(x['depth'], '{:+.3%}')} | {ci(x['p99'], '{:+.1%}')} | {ci(x['loss_musd'], '{:+.2f}')} | "
                       f"{ci(x['orders_cut'], '{:+.1%}')} | {ci(x['exposure_removed'], '{:+.1%}')} |")
    out.append('\n### B6. Share of each rung\'s effect that is the lock: (RESTART-twin − LOCK) over (as traded − LOCK) for '
               'protection, (LOCK − twin) over LOCK for cost; trader bootstrap\n')
    out.append('| LOCK rung vs twin | Depth past line | p99 drawdown | USD lost | Exposure removed | Removed while as-traded '
               'above line | Orders cut |')
    out.append('|---|---|---|---|---|---|---|')
    for k, x in R.get('lock_share', {}).items():
        out.append(f"| {k} | {ci(x['depth'], '{:.0%}')} | {ci(x['p99'], '{:.0%}')} | {ci(x['loss_musd'], '{:.0%}')} | "
                   f"{ci(x['exposure_removed'], '{:.0%}')} | {ci(x['removed_within'], '{:.0%}')} | "
                   f"{ci(x['orders_cut'], '{:.0%}')} |")
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
