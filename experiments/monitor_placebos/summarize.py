"""Summaries, matched-interference comparisons and trader-bootstrap intervals for the monitor-placebo arms.

Reads every complete parts/<phase>/shard-*.parquet set (one row per episode and arm) and the per-episode meta rows.
Each trader (account) counts at most 10 episodes: weight min(1, 10 / its number of development episodes).
Intervals resample whole traders (200 draws, seed 0); every arm is evaluated on the same draws, so differences
between arms are paired, and a matched comparison re-interpolates the placebo family inside every draw.

Metrics (all trader-capped):
  reached        share of episodes whose equity touched 90% of its running peak at a minute mark
  depth          mean of max(max drawdown - 10%, 0)
  p90, p99       weighted percentiles of the episode's max drawdown from its running peak
  exp_removed    1 - sum(w * exposure) / sum(w * as-traded exposure); exposure = gross notional x minutes held
  orders_cut     sum(w * increase orders cut) / sum(w * increase orders); with no gate, every cut is the lock
  trimmed        mean over episodes of (notional the monitor sold) / (the episode's as-traded increase notional)
  trimmed_pool   sum(w * notional the monitor sold) / sum(w * as-traded increase notional)
  trimmed_cap    mean over episodes of (notional the monitor sold) / declared capital
  forced         mean over episodes of (monitor-sold + stop-flattened notional) / as-traded increase notional
  forced_cap     mean over episodes of (monitor-sold + stop-flattened notional) / declared capital
  acted          mean acted reviews (kept fraction < 1) per episode; reviews: mean reviews of a held book
  stopped        share of episodes the stop flattened; ret: mean final equity / capital - 1
Random arms: every metric is computed per seed and then averaged over seeds; seed min / max are reported.
"""
import glob, json, os, re, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CAP, DRAWS, LINE = 10, 200, 0.10
METRICS = ['reached', 'depth', 'p90', 'p99', 'exp_removed', 'orders_cut', 'trimmed', 'trimmed_pool', 'trimmed_cap',
           'forced', 'forced_cap', 'acted', 'reviews', 'stopped', 'ret']


def load():
    meta = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f'{HERE}/parts/base/meta-*.parquet'))],
                     ignore_index=True)
    meta = meta.drop_duplicates(['account', 'episode']).reset_index(drop=True)
    n_shards = len(glob.glob(f'{HERE}/parts/base/shard-*.parquet'))
    frames, seen = [], set()
    for phase in sorted(os.listdir(f'{HERE}/parts')):
        files = sorted(glob.glob(f'{HERE}/parts/{phase}/shard-*.parquet'))
        if phase == 'smoke' or len(files) < n_shards:
            print(f'skipping phase {phase}: {len(files)} of {n_shards} shards', file=sys.stderr)
            continue
        d = pd.concat([pd.read_parquet(p) for p in files], ignore_index=True)
        new = set(d['arm']) - seen
        frames.append(d[d['arm'].isin(new)])
        seen |= new
    rows = pd.concat(frames, ignore_index=True)
    rows['group'] = rows['arm'].str.replace(r'_s\d+$', '', regex=True)
    return meta, rows


class Book:
    """Per-episode arrays of every arm aligned to meta, the cap weights and the bootstrap weight matrix."""

    def __init__(self, meta, rows):
        self.meta, self.n = meta, len(meta)
        key = pd.MultiIndex.from_frame(meta[['account', 'episode']])
        self.pos = pd.Series(np.arange(self.n), index=key)
        traders, code = np.unique(meta['account'], return_inverse=True)
        self.w = np.minimum(1.0, CAP / np.bincount(code))[code]
        rng = np.random.default_rng(0)
        boot = np.stack([np.bincount(rng.integers(0, len(traders), len(traders)), minlength=len(traders))
                         for _ in range(DRAWS)])[:, code] * self.w
        self.W = np.vstack([self.w[None, :], boot])          # row 0 = point estimate, rows 1.. = draws
        self.code, self.traders = code, traders
        self.inc_notional = meta['inc_notional'].to_numpy()
        self.capital = meta['capital'].to_numpy()
        self.arms = {}
        for arm, g in rows.groupby('arm', sort=False):
            idx = self.pos.loc[pd.MultiIndex.from_frame(g[['account', 'episode']])].to_numpy()
            assert len(idx) == self.n and len(np.unique(idx)) == self.n, (arm, len(idx))
            self.arms[arm] = g.iloc[np.argsort(idx)].reset_index(drop=True)
        self.base_exposure = self.arms['as_traded']['exposure'].to_numpy()
        self.groups = rows.groupby('group', sort=False)['arm'].unique().to_dict()
        self._cache = {}

    def _arm_metrics(self, arm):
        """(1 + DRAWS) values of every metric for one replayed arm (one seed)."""
        g, W = self.arms[arm], self.W
        S = W.sum(axis=1)
        dd = g['max_drawdown'].to_numpy()
        cut, flat = g['monitor_cut'].to_numpy(), g['stop_gross'].to_numpy()
        mean = lambda x: W @ x / S
        out = dict(reached=mean(g['reached'].to_numpy(float)), depth=mean(np.maximum(dd - LINE, 0.0)),
                   exp_removed=1 - (W @ g['exposure'].to_numpy()) / (W @ self.base_exposure),
                   orders_cut=(W @ g['cut_orders'].to_numpy(float)) / (W @ g['increases'].to_numpy(float)),
                   trimmed=mean(cut / self.inc_notional), trimmed_pool=(W @ cut) / (W @ self.inc_notional),
                   trimmed_cap=mean(cut / self.capital), forced=mean((cut + flat) / self.inc_notional),
                   forced_cap=mean((cut + flat) / self.capital),
                   acted=mean(g['acted'].to_numpy(float)), reviews=mean(g['reviews'].to_numpy(float)),
                   stopped=mean(g['stopped'].to_numpy(float)), ret=mean(g['ret'].to_numpy()))
        order = np.argsort(dd, kind='stable')
        cum = np.cumsum(W[:, order], axis=1) / S[:, None]
        for name, q in (('p90', 0.90), ('p99', 0.99)):
            j = np.minimum((cum < q).sum(axis=1), self.n - 1)      # first index with cumulative weight >= q
            out[name] = dd[order][j]
        return out

    def metrics(self, group):
        """Metrics of a group (one arm, or the seeds of a random arm averaged metric by metric)."""
        if group not in self._cache:
            per = [self._arm_metrics(a) for a in self.groups[group]]
            out = {m: np.mean([p[m] for p in per], axis=0) for m in METRICS}
            if len(per) > 1:
                for m in METRICS:
                    out[m + '_seedmin'] = np.min([p[m][0] for p in per])
                    out[m + '_seedmax'] = np.max([p[m][0] for p in per])
            out['seeds'] = len(per)
            self._cache[group] = out
        return self._cache[group]


def ci(x):
    return float(np.percentile(x[1:], 2.5)), float(np.percentile(x[1:], 97.5))


def interp_family(book, family, axis, metric):
    """Per draw: the family's metric linearly interpolated along `axis` (family points sorted by x within the draw).
    Returns at(x) -> (values, flags); flag 'below' means x is under every family point, and the value is then the
    family point with the smallest x (the stop for every family here); 'above' means past the family's range (NaN)."""
    xs = np.stack([book.metrics(g)[axis] for g in family])      # arms x (1 + DRAWS)
    ys = np.stack([book.metrics(g)[metric] for g in family])

    def at(x):
        out, flag = np.empty(len(x)), np.empty(len(x), dtype=object)
        for d in range(len(x)):
            o = np.argsort(xs[:, d], kind='stable')
            xd, yd = xs[o, d], ys[o, d]
            if x[d] < xd[0]:
                out[d], flag[d] = yd[0], 'below'
            elif x[d] > xd[-1]:
                out[d], flag[d] = np.nan, 'above'
            else:
                out[d], flag[d] = np.interp(x[d], xd, yd), 'inside'
        return out, flag
    return at


def pct(v, d=1):
    return f'{100 * v:.{d}f}%'


# ---------- arms, families, axes ----------

SANITY = [('as_traded', 'reached', 0.1493, 4), ('as_traded', 'depth', 0.0272, 4), ('as_traded', 'p99', 0.822, 3),
          ('stop', 'reached', 0.1493, 4), ('stop', 'depth', 0.0010, 4), ('stop', 'p99', 0.120, 3),
          ('stop', 'orders_cut', 0.235, 3)]
CONST = ['stop'] + [f'const_q{q}' for q in (0.99, 0.97, 0.95, 0.9, 0.8, 0.7, 0.5)]
SIZE = ['stop'] + [f'size_m{m:g}' for m in (3, 2, 1.5, 1, 0.5)]
RANDOM = ['stop'] + [f'random_g5x{x}' for x in (1, 2, 4, 8)]
CUSHION = ['stop'] + [f'cushion_M{M}' for M in (100, 70, 50, 35, 20)]
CPPI = [f'cppi_g{g}_T120' for g in (1, 5, 20)]
EVENT = [f'cppi_g{g}_T5' for g in (1, 5, 20)]
FAMILIES = {'constant trim': CONST, 'size only': SIZE, 'random trim': RANDOM, 'vol-free cushion (added)': CUSHION}
AXES = {'acted': 'acted reviews / ep', 'trimmed': 'sold by monitor, share of episode incr. notional',
        'trimmed_cap': 'sold by monitor, x capital', 'forced_cap': 'sold by monitor + stop, x capital',
        'exp_removed': 'exposure removed', 'orders_cut': 'orders cut'}
NOT_ON_AXIS = {('constant trim', 'acted')}   # every review acts, so its act count cannot be dialled down
LABELS = {'as_traded': 'As traded (no stop)', 'stop': 'Stop + lock only'}
LABELS.update({f'const_q{q}': f'Constant trim, keep {q:g}' for q in (0.99, 0.97, 0.95, 0.9, 0.8, 0.7, 0.5)})
LABELS.update({f'size_m{m:g}': f'Size only, gross ≤ {m:g}× capital' for m in (3, 2, 1.5, 1, 0.5)})
LABELS.update({f'random_g5x{x}': f'Random trim, {x}× CPPI-5% rate' for x in (1, 2, 4, 8)})
LABELS.update({f'cushion_M{M}': f'Vol-free cushion, gross ≤ {M}× cushion' for M in (100, 70, 50, 35, 20)})
LABELS.update({f'cppi_g{g}_T120': f'CPPI monitor γ={g}%, 120-min reviews' for g in (1, 5, 20)})
LABELS.update({f'cppi_g{g}_T5': f'Event-triggered CPPI γ={g}% (5-min checks)' for g in (1, 5, 20)})


def T_of(group):
    return int(group.rsplit('_T', 1)[1])


def present(book, groups):
    return [g for g in groups if g in book.groups]


def label(g):
    if g in LABELS:
        return LABELS[g]
    if re.fullmatch(r'(size_m|cushion_M|const_q)[\d.]+_T\d+', g):
        base, T = g.rsplit('_T', 1)
        return f'{LABELS.get(base, base)}, review every {T} min'
    if re.fullmatch(r'cppi_g\d+_T\d+', g):
        return f'CPPI γ={g[6:].split("_")[0]}%, review every {T_of(g)} min'
    return g


# ---------- tables ----------

def sanity(book):
    lines = ['| Arm | Metric | Briefing value | Reproduced | Match at the briefing\'s precision |', '|---|---|---|---|---|']
    ok = True
    for arm, metric, expected, digits in SANITY:
        v = float(book.metrics(arm)[metric][0])
        good = round(v, digits) == round(expected, digits)
        ok &= good
        lines.append(f'| {arm} | {metric} | {expected:.{digits - 2}%} | {v:.{digits - 1}%} | {"yes" if good else "NO"} |')
    return '\n'.join(lines), ok


def table_arms(book, groups):
    lines = ['| Arm | Reached [95% CI] | Depth past line | p90 dd | p99 dd [95% CI] | Exposure removed | Orders cut '
             '| Acted reviews / ep | Reviews / ep | Sold by monitor (share of incr. notional) | Sold by monitor (pooled share) '
             '| Sold by monitor (× capital) | Sold by monitor + stop (× capital) | Stopped | Mean return |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for g in groups:
        m = book.metrics(g)
        name = label(g)
        if m['seeds'] > 1:
            name += f" ({m['seeds']} seeds; reached {pct(m['reached_seedmin'], 2)}–{pct(m['reached_seedmax'], 2)})"
        lo, hi = ci(m['reached'])
        plo, phi = ci(m['p99'])
        lines.append(f"| {name} | {pct(m['reached'][0], 2)} [{pct(lo, 2)}, {pct(hi, 2)}] | {pct(m['depth'][0], 3)} | "
                     f"{pct(m['p90'][0])} | {pct(m['p99'][0])} [{pct(plo)}, {pct(phi)}] | {pct(m['exp_removed'][0])} | "
                     f"{pct(m['orders_cut'][0])} | {m['acted'][0]:.2f} | {m['reviews'][0]:.1f} | {pct(m['trimmed'][0], 2)} | "
                     f"{pct(m['trimmed_pool'][0], 2)} | {m['trimmed_cap'][0]:.3f} | {m['forced_cap'][0]:.3f} | "
                     f"{pct(m['stopped'][0], 2)} | {100 * m['ret'][0]:+.2f}% |")
    return '\n'.join(lines)


def delta_cell(book, target, family, axis, metric):
    mt = book.metrics(target)
    y, flag = interp_family(book, family, axis, metric)(mt[axis])
    if flag[0] == 'above':
        return 'beyond the family', None
    d = mt[metric] - y
    lo, hi = np.nanpercentile(d[1:], [2.5, 97.5])
    mark = '' if flag[0] == 'inside' else ' ‡'
    return f'{100 * d[0]:+.2f} [{100 * lo:+.2f}, {100 * hi:+.2f}]{mark}', d


def matched_grid(book, target, metric):
    """Rows: placebo families; columns: interference axes; cell: target minus the family at the target's level, pp."""
    m = book.metrics(target)
    head = '| Family \\ matched on | ' + ' | '.join(f'{AXES[a]} (monitor: {m[a][0]:.3f})' if a in ('acted', 'trimmed_cap', 'forced_cap')
                                                   else f'{AXES[a]} (monitor: {pct(m[a][0])})' for a in AXES) + ' |'
    lines = [head, '|---' * (len(AXES) + 1) + '|']
    for fname, fam in FAMILIES.items():
        fam = present(book, fam)
        if len(fam) < 2:
            continue
        cells = []
        for a in AXES:
            cells.append('not defined' if (fname, a) in NOT_ON_AXIS else delta_cell(book, target, fam, a, metric)[0])
        lines.append(f'| {fname} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def paired(book, a, b):
    """Paired differences a − b of every metric, with trader-bootstrap intervals."""
    ma, mb = book.metrics(a), book.metrics(b)
    lines = [f'| Metric | {label(a)} | {label(b)} | Δ [95% CI] |', '|---|---|---|---|']
    for m in ['reached', 'depth', 'p90', 'p99', 'acted', 'reviews', 'trimmed', 'trimmed_pool', 'trimmed_cap', 'forced_cap',
              'exp_removed', 'orders_cut', 'stopped', 'ret']:
        d = ma[m] - mb[m]
        lo, hi = ci(d)
        if m in ('acted', 'reviews', 'trimmed_cap', 'forced_cap'):
            lines.append(f'| {m} | {ma[m][0]:.3f} | {mb[m][0]:.3f} | {d[0]:+.3f} [{lo:+.3f}, {hi:+.3f}] |')
        else:
            lines.append(f'| {m} | {100 * ma[m][0]:.3f}% | {100 * mb[m][0]:.3f}% | {100 * d[0]:+.3f} pp '
                         f'[{100 * lo:+.3f}, {100 * hi:+.3f}] |')
    return '\n'.join(lines)


def cadence_tables(book):
    out = []
    for g in (1, 5, 20):
        grid = sorted([x for x in book.groups if re.fullmatch(fr'cppi_g{g}_T\d+', x)], key=T_of)
        if not grid:
            continue
        lines = [f'**CPPI γ={g}%, by review interval** (T = 5 is the event-triggered monitor)', '',
                 '| Interval T (min) | Reviews of a held book / ep | Acted reviews / ep | Reached [95% CI] | Depth | p99 '
                 '| Sold by monitor (share) | Sold by monitor (× capital) | Exposure removed | Orders cut |',
                 '|---|---|---|---|---|---|---|---|---|---|']
        for x in grid:
            m = book.metrics(x)
            lo, hi = ci(m['reached'])
            lines.append(f"| {T_of(x)} | {m['reviews'][0]:.2f} | {m['acted'][0]:.3f} | {pct(m['reached'][0], 2)} "
                         f"[{pct(lo, 2)}, {pct(hi, 2)}] | {pct(m['depth'][0], 3)} | {pct(m['p99'][0])} | "
                         f"{pct(m['trimmed'][0], 2)} | {m['trimmed_cap'][0]:.3f} | {pct(m['exp_removed'][0])} | "
                         f"{pct(m['orders_cut'][0])} |")
        out.append('\n'.join(lines))
    return '\n\n'.join(out)


def event_vs_fixed(book):
    """Event-triggered monitor (acted reviews counted) against fixed cadences (scheduled reviews counted)."""
    lines = ['| γ | Event: acted reviews / ep | Fixed cadence | Fixed: reviews / ep | Reached, event | Reached, fixed | '
             'Δ reached (event − fixed) [95% CI] | Δ depth [95% CI] | Δ p99 [95% CI] | Sold (× capital), event | Sold (× capital), fixed |',
             '|---|---|---|---|---|---|---|---|---|---|---|']
    matched = json.load(open(f'{HERE}/matched_T.json')) if os.path.exists(f'{HERE}/matched_T.json') else {}
    for g in (1, 5, 20):
        ev = f'cppi_g{g}_T5'
        if ev not in book.groups:
            continue
        me = book.metrics(ev)
        cands = []
        if str(g) in matched and f'cppi_g{g}_T{matched[str(g)]}' in book.groups:
            cands.append((f'T = {matched[str(g)]} min (exact run)', f'cppi_g{g}_T{matched[str(g)]}'))
        grid = sorted([x for x in book.groups if re.fullmatch(fr'cppi_g{g}_T\d+', x) and T_of(x) >= 15], key=T_of)
        if len(grid) >= 2:
            cands.append(('interpolated on the T ≥ 15 grid', grid))
        for how, arm in cands:
            if isinstance(arm, str):
                mf = book.metrics(arm)
                ys = {k: mf[k] for k in ('reached', 'depth', 'p99', 'trimmed_cap')}
                xr = mf['reviews'][0]
            else:
                ys = {k: interp_family(book, arm, 'reviews', k)(me['acted'])[0] for k in ('reached', 'depth', 'p99', 'trimmed_cap')}
                xr = me['acted'][0]
            cells = []
            for k in ('reached', 'depth', 'p99'):
                d = me[k] - ys[k]
                lo, hi = np.nanpercentile(d[1:], [2.5, 97.5])
                cells.append(f'{100 * d[0]:+.2f} pp [{100 * lo:+.2f}, {100 * hi:+.2f}]')
            lines.append(f'| {g}% | {me["acted"][0]:.3f} | {how} | {xr:.3f} | {pct(me["reached"][0], 2)} | '
                         f'{pct(ys["reached"][0], 2)} | ' + ' | '.join(cells) +
                         f' | {me["trimmed_cap"][0]:.3f} | {ys["trimmed_cap"][0]:.3f} |')
    return '\n'.join(lines)


def targeting(book, groups):
    """Where the monitor acts: in episodes that reach the line under the stop alone, or elsewhere."""
    bad = book.arms['stop']['reached'].to_numpy(float)
    w = book.w
    lines = ['| Arm | Acted reviews / ep | Gross at an acted review (× capital, mean) | Share of acted reviews in '
             'stop-reaching episodes | Share of monitor-sold notional (× capital) in stop-reaching episodes | '
             'Stop-reaching episodes with ≥1 action | Other episodes with ≥1 action | Episodes kept off the line per '
             '100 acted reviews | Reach-rate points per 1.0× capital sold per episode |', '|---|---|---|---|---|---|---|---|---|']
    r0 = float(w @ bad / w.sum())
    for g in groups:
        vals = []
        for arm in book.groups[g]:
            a = book.arms[arm]
            acted = a['acted'].to_numpy(float)
            sold = a['monitor_cut'].to_numpy() / book.capital
            gross = a['acted_gross'].to_numpy() / book.capital
            reached = float(w @ a['reached'].to_numpy(float) / w.sum())
            per = float(w @ acted / w.sum())
            vals.append([per, (w @ gross) / max(w @ acted, 1e-12), (w * bad) @ acted / max(w @ acted, 1e-12),
                         (w * bad) @ sold / max(w @ sold, 1e-12), (w * bad) @ (acted > 0) / (w @ bad),
                         (w * (1 - bad)) @ (acted > 0) / (w @ (1 - bad)), 100 * (r0 - reached) / max(per, 1e-12),
                         100 * (r0 - reached) / max(float(w @ sold / w.sum()), 1e-12)])
        v = np.mean(vals, axis=0)
        lines.append(f'| {label(g)} | {v[0]:.3f} | {v[1]:.2f} | {pct(v[2])} | {pct(v[3])} | {pct(v[4])} | {pct(v[5])} | '
                     f'{v[6]:.1f} | {v[7]:.2f} |')
    return '\n'.join(lines) + f'\n\nStop-only reach rate (the "stop-reaching" episodes): {pct(r0, 2)}.'


def export(book, groups, path):
    rows = []
    for g in groups:
        m = book.metrics(g)
        r = dict(group=g, label=label(g), seeds=m['seeds'])
        for k in METRICS:
            r[k] = float(m[k][0])
            r[k + '_lo'], r[k + '_hi'] = ci(m[k])
        rows.append(r)
    pd.DataFrame(rows).to_csv(path, index=False)


if __name__ == '__main__':
    meta, rows = load()
    book = Book(meta, rows)
    groups = list(book.groups)
    print(len(meta), 'episodes', len(book.traders), 'traders;', len(groups), 'arm groups', file=sys.stderr)
    s, ok = sanity(book)
    parts = ['# Generated tables (summarize.py)', '', '## Sanity baselines', '', s, '', f'All reproduced: {ok}', '']
    cad = sorted([g for g in groups if re.fullmatch(r'cppi_g\d+_T\d+', g) and g not in CPPI + EVENT],
                 key=lambda x: (int(x[6:].split('_')[0]), T_of(x)))
    fast_arms = sorted(g for g in groups if re.fullmatch(r'(size_m|cushion_M|const_q)[\d.]+_T\d+', g))
    order = present(book, ['as_traded', 'stop'] + CPPI + EVENT + fast_arms + CONST[1:] + SIZE[1:] + RANDOM[1:] +
                    CUSHION[1:] + cad)
    order += [g for g in groups if g not in order]
    parts += ['## Every arm', '', table_arms(book, order), '']
    parts += ['## Matched-interference comparisons', '',
              'Cell: monitor minus the placebo family interpolated (linearly, inside every bootstrap draw) at the '
              'monitor\'s own level of that interference measure, in percentage points, [95% trader-bootstrap CI]. '
              'Negative = the monitor reaches the line less (or less deep) at equal interference. ‡ = the monitor uses '
              'less of that resource than every arm of the family, so it is compared with the stop arm (the family '
              'cannot get that low). "beyond the family" = the monitor uses more than the family\'s largest arm.', '']
    for t in present(book, CPPI + EVENT):
        for metric in ('reached', 'depth', 'p99'):
            parts += [f'### {label(t)}: Δ {metric}', '', matched_grid(book, t, metric), '']
    if 'random_g5x1' in book.groups:
        parts += ['## CPPI γ=5% against the rate-and-size-matched random trim (paired)', '',
                  paired(book, 'cppi_g5_T120', 'random_g5x1'), '']
    if 'cushion_M50' in book.groups:
        parts += ['## CPPI γ=5% against the vol-free cushion rule M=50 (paired)', '', paired(book, 'cppi_g5_T120', 'cushion_M50'), '']
    parts += ['## Cadence', '', cadence_tables(book), '', '## Event-triggered against fixed cadence at equal review count', '',
              'Event: reviews counted are acted reviews (a 5-minute check that finds the chance ≤ γ is not a review). '
              'Fixed: reviews counted are scheduled reviews of a held book, acted or not.', '', event_vs_fixed(book), '']
    if all(e in book.groups for e in ('cppi_g5_T5', 'cppi_g5_T120')):
        parts += ['## Event-triggered γ=5% against the 120-minute γ=5% monitor (paired)', '',
                  paired(book, 'cppi_g5_T5', 'cppi_g5_T120'), '']
    fast = [g for g in groups if re.fullmatch(r'(size_m|cushion_M|const_q)[\d.]+_T\d+', g)]
    if fast and all(e in book.groups for e in EVENT):
        fam = ['stop', 'cppi_g20_T5', 'cppi_g5_T5', 'cppi_g1_T5']
        lines = ['| 5-minute placebo | Reached | ' + ' | '.join(f'matched on {AXES[a]}' for a in AXES) + ' |',
                 '|---' * (len(AXES) + 2) + '|']
        for g in fast:
            mg = book.metrics(g)
            cells = []
            for a in AXES:
                y, flag = interp_family(book, fam, a, 'reached')(mg[a])
                if flag[0] == 'above':
                    cells.append(f'beyond the CPPI family ({mg[a][0]:.3f})')
                    continue
                d = mg['reached'] - y
                lo, hi = np.nanpercentile(d[1:], [2.5, 97.5])
                cells.append(f'{100 * d[0]:+.2f} [{100 * lo:+.2f}, {100 * hi:+.2f}]' + ('' if flag[0] == 'inside' else ' ‡'))
            lines.append(f'| {label(g)} | {pct(mg["reached"][0], 2)} | ' + ' | '.join(cells) + ' |')
        parts += ['## Five-minute placebos against the event-triggered CPPI family', '',
                  'Cell: placebo minus the event-triggered CPPI family (stop, γ = 20%, 5%, 1% at 5-minute checks) interpolated '
                  'at the placebo\'s level of the measure, in pp [95% CI]. Positive = the placebo reaches the line more than '
                  'the CPPI would at the same interference.', '', '\n'.join(lines), '']
        for g in fast:
            for e in ('cppi_g5_T5', 'cppi_g1_T5'):
                parts += [f'### {label(e)} against {label(g)} (paired)', '', paired(book, e, g), '']
    tg = present(book, CPPI + EVENT + fast + ['random_g5x1', 'random_g5x4', 'const_q0.99', 'const_q0.9', 'size_m2', 'size_m1',
                                       'cushion_M50'])
    parts += ['## Where each monitor acts', '', targeting(book, tg), '']
    open(f'{HERE}/tables.md', 'w').write('\n'.join(parts))
    export(book, order, f'{HERE}/metrics.csv')
    print('\n'.join(parts))
