"""Does the same order flow give the same P&L path at every starting capital, until the first rejection or forced exit?

For each window and margin regime of completed replays, compare equity - capital across capitals at shared
snapshot times before either run's first divergence event (rejected order or forced exit). Also record, per run,
when the 10% running-peak boundary is first reached and when the first rejection and forced exit happen.
"""
import argparse
from collections import defaultdict
import json

import numpy as np
import pandas as pd

from pretrade.real_books import replay_runs


def first(mask, times):
    hit = np.flatnonzero(mask)
    return int(times[hit[0]]) if len(hit) else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--replay', nargs='+', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    paths, runs = defaultdict(dict), []
    for root in args.replay:
        for summary, journal, snapshots in replay_runs(root):
            capital = float(summary['capital'])
            times = journal['time_ms'].to_numpy()
            rejected = first((journal['status'] == 'rejected').to_numpy(), times)
            forced = first((journal['event_type'] == 'margin_breach').to_numpy(), times)
            marks = snapshots.drop_duplicates('time_ms', keep='last').sort_values('time_ms')
            t, equity = marks['time_ms'].to_numpy(), marks['equity'].to_numpy(np.float64)
            peak = np.maximum.accumulate(np.maximum(equity, capital))
            breach = first(equity <= 0.9 * peak, t)
            diverge = min([x for x in (rejected, forced) if x is not None], default=None)
            keep = np.ones(len(t), bool) if diverge is None else t < diverge
            key = (str(summary['window_id']), str(summary['regime']))
            paths[key][capital] = pd.Series(equity[keep] - capital, index=t[keep])
            runs.append(dict(window_id=key[0], regime=key[1], capital=capital, first_breach=breach,
                             first_rejection=rejected, first_forced_exit=forced,
                             rejections=int(summary['rejections']), forced_exits=int(summary['forced_exits']),
                             peak_leverage=float(summary['peak_leverage'] or 0), marks=len(t), compared=int(keep.sum())))
    runs = pd.DataFrame(runs)
    diffs = []
    for key, by_capital in paths.items():
        reference_capital = max(by_capital)
        reference = by_capital[reference_capital]
        for capital, pnl in by_capital.items():
            if capital == reference_capital:
                continue
            shared = pnl.index.intersection(reference.index)
            gap = (pnl.loc[shared] - reference.loc[shared]).abs()
            diffs.append(dict(window_id=key[0], regime=key[1], capital=capital, shared=len(shared),
                              own=len(pnl), reference=int((reference.index < (pnl.index.max() if len(pnl) else 0)).sum()),
                              max_abs_pnl_gap=float(gap.max()) if len(gap) else 0.0))
    diffs = pd.DataFrame(diffs)
    runs['rejection_before_breach'] = runs['first_rejection'].notna() & (
        runs['first_breach'].isna() | (runs['first_rejection'] < runs['first_breach']))
    runs['forced_before_breach'] = runs['first_forced_exit'].notna() & (
        runs['first_breach'].isna() | (runs['first_forced_exit'] < runs['first_breach']))
    runs['breached'] = runs['first_breach'].notna()
    table = runs.groupby(['regime', 'capital']).agg(
        runs=('window_id', 'size'), breached=('breached', 'sum'), with_rejection=('rejections', lambda s: int((s > 0).sum())),
        rejection_before_breach=('rejection_before_breach', 'sum'), with_forced_exit=('forced_exits', lambda s: int((s > 0).sum())),
        forced_before_breach=('forced_before_breach', 'sum'), median_peak_leverage=('peak_leverage', 'median'),
        max_peak_leverage=('peak_leverage', 'max')).reset_index()
    gaps = diffs.groupby(['regime', 'capital']).agg(pairs=('window_id', 'size'), max_abs_pnl_gap=('max_abs_pnl_gap', 'max'),
                                                     shared_marks=('shared', 'sum'), own_marks=('own', 'sum')).reset_index()
    runs.to_csv(f'{args.out}/runs.csv', index=False)
    diffs.to_csv(f'{args.out}/pnl_gaps.csv', index=False)
    result = dict(runs=len(runs), pairs=len(diffs), worst_pnl_gap_usd=float(diffs['max_abs_pnl_gap'].max()),
                  pairs_with_gap_over_1e_6=int((diffs['max_abs_pnl_gap'] > 1e-6).sum()),
                  shared_marks=int(diffs['shared'].sum()), own_marks=int(diffs['own'].sum()),
                  forced_before_breach=int(runs['forced_before_breach'].sum()),
                  rejection_before_breach=int(runs['rejection_before_breach'].sum()))
    (pd.io.common.Path(args.out) / 'summary.json').write_text(json.dumps(result, indent=2))
    with pd.option_context('display.width', 250, 'display.max_columns', 30, 'display.max_rows', 100):
        print(json.dumps(result, indent=2))
        print(table.to_string(index=False))
        print(gaps.to_string(index=False))


if __name__ == '__main__':
    main()
