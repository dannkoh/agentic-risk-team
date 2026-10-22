"""Development-test metrics for every method and horizon, with paired block bootstrap.

Score files hold one column per method and horizon, named '<method>__h<minutes>', plus
row_id, the labels and the account columns. Every method is scored on the same
resampled blocks (days, and separately weeks), so differences between methods have
paired confidence intervals. The reference is the calibrated formula (B2+).
"""
import argparse
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from .rows import book_kind

REFERENCE, ARITHMETIC = 'B2_plus', 'B1_arithmetic'
HEADLINE_HORIZON = 60
BINS = 50
# Rows whose reference probability lies here are where a gate's threshold would sit.
BAND = (0.001, 0.10)
PAIRS = [('B3_xgboost', 'MLP_monotone_temp'), ('MLP_monotone_temp', 'MLP_free_temp'),
         ('MLP_monotone_temp', 'MLP_separate_temp'), ('B3_xgboost', 'B3_xgboost_volatility'),
         ('B3_xgboost_volatility', 'B3_xgboost_formula_inputs')]
BLOCKS = dict(day=('1D', 2000), week=('7D', 1000))
SCORE = re.compile(r'^(?P<method>.+)__h(?P<horizon>\d+)$')
EPS = 1e-6


class Ranked:
    """A score sorted once, so AUROC under many sets of bootstrap weights is a few array passes."""
    def __init__(self, y, p):
        self.order = np.argsort(p, kind='stable')
        ordered = p[self.order]
        self.starts = np.flatnonzero(np.concatenate([[True], ordered[1:] != ordered[:-1]]))
        self.y = y[self.order]

    def auroc(self, weights):
        """Weighted Mann-Whitney AUROC for each row of weights (draws x rows); ties count one half."""
        w = weights[:, self.order]
        neg = np.add.reduceat(w * (1 - self.y), self.starts, axis=1)
        pos = np.add.reduceat(w * self.y, self.starts, axis=1)
        below = np.cumsum(neg, axis=1) - neg
        return (pos * (below + 0.5 * neg)).sum(axis=1) / (pos.sum(axis=1) * neg.sum(axis=1))


def equal_mass_bins(values, bins, seed=0):
    """Equal-count bins by rank; ties are broken at random so tied values spread across bins."""
    order = np.lexsort((np.random.default_rng(seed).random(len(values)), values))
    groups = np.empty(len(values), dtype=np.int64)
    groups[order] = np.arange(len(values)) * bins // len(values)
    return groups


def within_auroc(y, p, groups, w):
    """AUROC inside each group, averaged with weights equal to its weighted positive-negative pairs."""
    total = weight = 0.0
    for g in np.unique(groups):
        m = groups == g
        pairs = (w[m] * y[m]).sum() * (w[m] * (1 - y[m])).sum()
        if pairs:
            total += roc_auc_score(y[m], p[m], sample_weight=w[m]) * pairs
            weight += pairs
    return total / weight


def expected_calibration_error(y, p, w, bins=15):
    """Equal-count bins, weighted absolute gap between mean prediction and observed rate."""
    order = np.argsort(p)
    return sum(w[c].sum() * abs(np.average(p[c], weights=w[c]) - np.average(y[c], weights=w[c]))
               for c in np.array_split(order, bins)) / w.sum()


def block_codes(frame, spec):
    """Block of each row: a time floor such as '1D', or 'column:<name>' for a categorical column."""
    if spec.startswith('column:'):
        return pd.factorize(frame[spec.split(':', 1)[1]])
    return pd.factorize(pd.DatetimeIndex(frame['decision_time']).floor(spec))


def block_weights(frame, spec, draws, seed, chunk=100):
    """Row weights for bootstrap draws that resample whole blocks (of time, or of a column) with replacement."""
    codes, blocks = block_codes(frame, spec)
    rng = np.random.default_rng(seed)
    for start in range(0, draws, chunk):
        picks = rng.integers(0, len(blocks), (min(chunk, draws - start), len(blocks)))
        counts = np.stack([np.bincount(row, minlength=len(blocks)) for row in picks])
        yield counts[:, codes].astype(np.float64)


def load_scores(paths):
    frames = [pd.read_parquet(p) for p in paths]
    base = frames[0]
    for other in frames[1:]:
        if not np.array_equal(base['row_id'].to_numpy(), other['row_id'].to_numpy()):
            raise ValueError('Score files do not cover the same rows in the same order.')
        base = pd.concat([base, other[[c for c in other if SCORE.match(c)]]], axis=1)
    return base


def interval(values):
    return [float(v) for v in np.percentile(values, [2.5, 97.5])]


def evaluate(paths, out, *, seed=20261021, blocks=BLOCKS):
    """Every metric weights rows by the score files' weight column (each trader capped), if they have one."""
    frame = load_scores(paths)
    w = frame['weight'].to_numpy(np.float64) if 'weight' in frame else np.ones(len(frame))
    found = [SCORE.match(c) for c in frame if SCORE.match(c)]
    horizons = sorted({int(f['horizon']) for f in found})
    methods = list(dict.fromkeys(f['method'] for f in found))
    kinds = book_kind(frame['w_btc'].to_numpy(), frame['w_eth'].to_numpy())
    y = {h: frame[f'y_h{h}'].to_numpy(np.float64) for h in horizons}
    p = {(h, m): frame[f'{m}__h{h}'].to_numpy(np.float64) for h in horizons for m in methods if f'{m}__h{h}' in frame}
    clipped = {k: np.clip(v, EPS, 1 - EPS) for k, v in p.items()}
    squared = {k: (v - y[k[0]]) ** 2 for k, v in p.items()}
    logs = {k: -(y[k[0]] * np.log(v) + (1 - y[k[0]]) * np.log(1 - v)) for k, v in clipped.items()}
    band = {h: (p[(h, REFERENCE)] >= BAND[0]) & (p[(h, REFERENCE)] <= BAND[1]) for h in horizons if (h, REFERENCE) in p}
    ranked = {k: Ranked(y[k[0]], v) for k, v in p.items()}

    def measure(weights):
        """Metric arrays, one value per row of weights, for every horizon and method."""
        total = weights.sum(axis=1)
        result = {}
        for k in p:
            r = dict(auroc=ranked[k].auroc(weights), brier=weights @ squared[k] / total,
                     log_loss=weights @ logs[k] / total)
            if k[0] in band:
                b = band[k[0]]
                inside = weights[:, b].sum(axis=1)
                r['band_brier'] = weights[:, b] @ squared[k][b] / inside
                r['band_log_loss'] = weights[:, b] @ logs[k][b] / inside
            result[k] = r
        return result

    point = {k: {m: float(v[0]) for m, v in r.items()} for k, r in measure(w[None, :]).items()}
    boot = {}
    for name, (spec, draws) in blocks.items():
        parts = [measure(counts * w) for counts in block_weights(frame, spec, draws, seed)]
        boot[name] = {k: {m: np.concatenate([part[k][m] for part in parts]) for m in parts[0][k]} for k in p}

    def paired(h, a, b, metric):
        return {name: interval(boot[name][(h, a)][metric] - boot[name][(h, b)][metric]) for name in boot}

    results = {}
    for h in horizons:
        present = [m for m in methods if (h, m) in p]
        arithmetic = equal_mass_bins(p[(h, ARITHMETIC)], BINS) if (h, ARITHMETIC) in p else None
        formula = equal_mass_bins(p[(h, REFERENCE)], BINS) if (h, REFERENCE) in p else None
        entry = dict(rows=len(frame), weighted_rows=float(w.sum()), positive_rate=float(np.average(y[h], weights=w)),
                     methods={}, pairs={})
        if h in band:
            b = band[h]
            entry['band'] = dict(share_of_rows=float(w[b].sum() / w.sum()), positive_rate=float(np.average(y[h][b], weights=w[b])))
        for m in present:
            k = (h, m)
            r = dict(point[k], ece=float(expected_calibration_error(y[h], p[k], w)))
            r['auroc_95ci'] = {name: interval(boot[name][k]['auroc']) for name in boot}
            if arithmetic is not None:
                r['beyond_arithmetic_auroc'] = float(within_auroc(y[h], p[k], arithmetic, w))
            if formula is not None:
                r['beyond_formula_auroc'] = float(within_auroc(y[h], p[k], formula, w))
            if h in band:
                b = band[h]
                r['band_ece'] = float(expected_calibration_error(y[h][b], p[k][b], w[b], bins=10))
                r['band_mean_prediction'] = float(np.average(p[k][b], weights=w[b]))
            if (h, REFERENCE) in p and m != REFERENCE:
                ref = (h, REFERENCE)
                r['brier_skill'] = 1 - point[k]['brier'] / point[ref]['brier']
                r['brier_skill_95ci'] = {name: interval(1 - boot[name][k]['brier'] / boot[name][ref]['brier'])
                                         for name in boot}
                r['log_loss_minus_reference_95ci'] = paired(h, m, REFERENCE, 'log_loss')
                if h in band:
                    r['band_brier_skill'] = 1 - point[k]['band_brier'] / point[ref]['band_brier']
                    r['band_brier_minus_reference_95ci'] = paired(h, m, REFERENCE, 'band_brier')
            r['by_book'] = {}
            for kind in ('single', 'same_sign', 'hedged'):
                s = kinds == kind
                r['by_book'][kind] = dict(rows=int(s.sum()),
                                          auroc=float(roc_auc_score(y[h][s], p[k][s], sample_weight=w[s])),
                                          brier=float(np.average(squared[k][s], weights=w[s])),
                                          log_loss=float(np.average(logs[k][s], weights=w[s])))
            entry['methods'][m] = r
        for a, b in PAIRS:
            if (h, a) in p and (h, b) in p:
                entry['pairs'][f'{a} - {b}'] = {metric: paired(h, a, b, metric) for metric in ('brier', 'log_loss', 'auroc')}
        results[h] = entry

    order = {}
    for m in methods:
        columns = [f'{m}__h{h}' for h in horizons]
        if all(c in frame for c in columns):
            drop = -np.diff(frame[columns].to_numpy(), axis=1).min(axis=1)
            order[m] = dict(share=float((drop > 1e-9).mean()), share_above_0_005=float((drop > 0.005).mean()),
                            largest=max(float(drop.max()), 0.0) + 0.0)
    report = dict(reference=REFERENCE, headline_horizon=HEADLINE_HORIZON, band=BAND,
                  row_weights='weight column' if 'weight' in frame else 'none',
                  bootstrap={k: dict(block=spec, draws=d) for k, (spec, d) in blocks.items()},
                  results=results, horizon_order=order)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'results.json').write_text(json.dumps(report, indent=2, default=float))
    (out / 'results.md').write_text(table(report))
    return report


def table(report):
    def ci(pair):
        return f'[{pair[0]:+.3f}, {pair[1]:+.3f}]'

    kinds = list(report['bootstrap'])
    labels = ' '.join(f'[{k} CI]' for k in kinds)
    lines = [f"Reference: {report['reference']}. Intervals: 95% paired bootstrap over "
             + ', '.join(f"{k} blocks ({v['draws']} draws)" for k, v in report['bootstrap'].items())
             + f". Decision band: reference probability {report['band'][0]:.1%} to {report['band'][1]:.0%}."
             + f" Row weights: {report['row_weights']}."]
    for h, entry in report['results'].items():
        band = entry.get('band', {})
        lines += ['', f"### Horizon {h} min: {entry['rows']:,} rows, positive rate {entry['positive_rate']:.3f}; "
                      f"decision band {band.get('share_of_rows', float('nan')):.1%} of rows "
                      f"(positive rate {band.get('positive_rate', float('nan')):.3f})", '',
                  f'| Method | Brier | Brier skill vs B2+ {labels} | Log loss | AUROC | Beyond arithmetic | '
                  'Beyond formula | Band Brier skill | ECE |',
                  '|---|---|---|---|---|---|---|---|---|']
        for m, r in entry['methods'].items():
            skill = '—'
            if 'brier_skill' in r:
                skill = f"{r['brier_skill']:+.3f} " + ' '.join(ci(r['brier_skill_95ci'][k]) for k in kinds)
            band_skill = f"{r['band_brier_skill']:+.3f}" if 'band_brier_skill' in r else '—'
            lines.append(f"| {m} | {r['brier']:.4f} | {skill} | {r['log_loss']:.4f} | {r['auroc']:.3f} | "
                         f"{r.get('beyond_arithmetic_auroc', float('nan')):.3f} | "
                         f"{r.get('beyond_formula_auroc', float('nan')):.3f} | {band_skill} | {r['ece']:.4f} |")
        if entry['pairs']:
            names = ' '.join(f'[{k}]' for k in kinds)
            lines += ['', f'| Paired difference | Brier {names} | Log loss {names} |', '|---|---|---|']
            for name, d in entry['pairs'].items():
                lines.append(f"| {name} | {' '.join(ci4(d['brier'][k]) for k in kinds)} | "
                             f"{' '.join(ci4(d['log_loss'][k]) for k in kinds)} |")
    lines += ['', '### Rows where a longer horizon gets a lower probability', '',
              '| Method | Any drop | Drop > 0.005 | Largest drop |', '|---|---|---|---|']
    for m, v in report['horizon_order'].items():
        lines.append(f"| {m} | {v['share']:.4f} | {v['share_above_0_005']:.4f} | {v['largest']:.4f} |")
    return '\n'.join(lines).strip() + '\n'


def ci4(pair):
    return f'[{pair[0]:+.4f}, {pair[1]:+.4f}]'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--scores', nargs='+', required=True, help='Score parquet files from baselines and mlp.')
    parser.add_argument('--out', required=True)
    parser.add_argument('--seed', type=int, default=20261021)
    parser.add_argument('--group-column', help='Resample whole groups of this column instead of weeks (e.g. account, '
                                               'since one trader makes many decisions).')
    args = parser.parse_args()
    blocks = dict(BLOCKS)
    if args.group_column:
        blocks = dict(day=BLOCKS['day'], group=(f'column:{args.group_column}', 2000))
    report = evaluate(args.scores, args.out, seed=args.seed, blocks=blocks)
    print(table(report))


if __name__ == '__main__':
    main()
