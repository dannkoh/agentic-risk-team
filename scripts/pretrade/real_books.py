"""Account states of real GMX books at the moment of each real risk-increasing instruction.

The replay journal records the account after every event (equity, gross and BTC/ETH
long/short notional); the engine fills at the marked price with commission only, so the
equity just before a fill is the post-fill equity plus the commission paid. The running
peak starts at the starting capital and includes every earlier equity observation.

The output uses the account columns of pretrade.rows (weights, room, leverage, delta,
fee), so a real book can be labelled with pretrade.rows.peak_breach and scored by the
same models as the sampled books.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .rows import DRAWDOWN, HORIZONS, labelled_columns, market_inputs, split_of

ASSETS = ('btc', 'eth')
IDENTIFIERS = ('window_id', 'account', 'scenario_id', 'capital', 'regime', 'event_sequence', 'source_id', 'asset')
NOTIONALS = [f'{a}_{side}_notional' for a in ASSETS for side in ('long', 'short')]
JOURNAL_COLUMNS = ['event_sequence', 'time_ms', 'event_type', 'kind', 'status', 'commission_delta', 'equity',
                   *NOTIONALS, 'window_id', 'account', 'scenario_id', 'source_id', 'asset']
# The engine keeps money as decimals; parquet parts may hold them as text.
MONEY = ['commission_delta', 'equity', *NOTIONALS]


def running_peak_before(journal, snapshots, capital, drawdown=DRAWDOWN):
    """Highest equity seen before each journal event (exclusive), and whether the boundary was already reached.

    Order within the run: journal events at a time come before the snapshot taken at that
    time, and journal events follow their event_sequence. The replay has no risk gate, so an
    account can keep trading after reaching the boundary; a gated account could not, so
    decisions after the first breach describe states the gate would never see.
    """
    events = pd.DataFrame(dict(time_ms=journal['time_ms'].to_numpy(), kind=0,
                               order=journal['event_sequence'].to_numpy(),
                               equity=journal['equity'].to_numpy(np.float64), row=np.arange(len(journal))))
    marks = pd.DataFrame(dict(time_ms=snapshots['time_ms'].to_numpy(), kind=1, order=np.arange(len(snapshots)),
                              equity=snapshots['equity'].to_numpy(np.float64), row=-1))
    merged = pd.concat([events, marks], ignore_index=True).sort_values(['time_ms', 'kind', 'order'], kind='stable')
    equity = merged['equity'].to_numpy()
    peak = np.maximum.accumulate(np.maximum(equity, capital))
    breached = np.logical_or.accumulate(equity <= (1 - drawdown) * peak)
    merged['peak_before'] = np.concatenate([[capital], peak[:-1]])
    merged['breached_before'] = np.concatenate([[False], breached[:-1]])
    events = merged[merged['row'] >= 0].sort_values('row')
    return events['peak_before'].to_numpy(), events['breached_before'].to_numpy()


def decision_states(journal, snapshots, capital, *, drawdown=DRAWDOWN):
    """One row per accepted risk-increasing instruction of a replay run, in the pretrade account terms.

    journal: execution-journal rows of one run (event_sequence, time_ms, event_type, kind, status,
    commission_delta, equity and the btc/eth long/short notionals after the event).
    snapshots: the run's account snapshots (time_ms, equity). capital: the run's starting capital.
    Decisions after the run first reached the boundary, books that are flat in net terms and
    accounts at or below the boundary are dropped and counted in the returned frame's attrs.
    """
    journal = journal.sort_values('event_sequence', kind='stable').reset_index(drop=True)
    peak, breached = running_peak_before(journal, snapshots, float(capital), drawdown)
    take = ((journal['event_type'] == 'instruction') & (journal['kind'] == 'increase')
            & (journal['status'] == 'accepted')).to_numpy()
    after_breach = int((take & breached).sum())
    take = take & ~breached
    rows = journal[take].copy()
    peak = peak[take]
    commission = rows['commission_delta'].to_numpy(np.float64)
    equity_before = rows['equity'].to_numpy(np.float64) + commission
    net = {a: (rows[f'{a}_long_notional'].to_numpy(np.float64) - rows[f'{a}_short_notional'].to_numpy(np.float64))
           for a in ASSETS}
    gross = np.abs(net['btc']) + np.abs(net['eth'])
    with np.errstate(divide='ignore', invalid='ignore'):
        room = (equity_before - (1 - drawdown) * peak) / equity_before
        leverage = gross / equity_before
        result = pd.DataFrame(dict(
            time_ms=rows['time_ms'].to_numpy(), event_sequence=rows['event_sequence'].to_numpy(),
            equity_before=equity_before, peak_before=peak, gross=gross,
            w_btc=net['btc'] / gross, w_eth=net['eth'] / gross,
            room=room, leverage=leverage, delta=room / leverage, fee=commission / gross))
    for column in ('source_id', 'asset', 'window_id', 'scenario_id'):
        if column in rows:
            result[column] = rows[column].to_numpy()
    usable = (gross > 0) & (equity_before > 0) & (room > 0)
    dropped = dict(after_first_breach=after_breach, flat_net_book=int((gross <= 0).sum()),
                   at_or_below_boundary=int(((gross > 0) & ~(room > 0)).sum()))
    result = result[usable].reset_index(drop=True)
    result.attrs['dropped'] = dropped
    return result


def real_rows(inputs, states, horizons):
    """Labelled rows for real-book decision states, in the training-row layout plus run identifiers.

    inputs: pretrade.rows.market_inputs. states: decision_states for any number of runs. The
    decision bar is the one that closes at the instruction time; the fill is the next bar's open,
    as in the replay. Decisions without complete inputs, or whose longest path would leave the
    data or cross a block boundary, are dropped and counted in attrs.
    """
    longest = max(horizons)
    end_ms = inputs['candle_end'].asi8 // 1_000_000
    bar = pd.Index(end_ms).get_indexer(states['time_ms'].to_numpy())
    known = (bar >= 0) & (bar <= len(end_ms) - longest - 2)
    known[known] = inputs['valid'][bar[known]]
    split = np.full(len(states), '', dtype=object)
    split[known] = split_of(inputs['candle_end'], bar[known], longest)
    keep = split != ''
    states, bar, split = states[keep].reset_index(drop=True), bar[keep], split[keep]
    decisions, repeat = np.unique(bar, return_inverse=True)
    weights = states[['w_btc', 'w_eth']].to_numpy(np.float64)
    columns = labelled_columns(inputs, decisions, repeat, weights, states['room'].to_numpy(np.float64),
                               states['leverage'].to_numpy(np.float64), states['fee'].to_numpy(np.float64), horizons)
    frame = pd.DataFrame(dict(row_id=np.arange(len(states)), split=split, **columns))
    for column in IDENTIFIERS:
        if column in states:
            frame[column] = states[column].to_numpy()
    frame.attrs['dropped'] = dict(no_bar_or_inputs=int((~known).sum()), crosses_block=int((known & ~keep).sum()))
    return frame


def part_order(path):
    match = re.fullmatch(r'part-(\d+)-(\d+)\.parquet', Path(path).name)
    if not match:
        raise ValueError(f'Unexpected replay part name: {path}')
    return tuple(map(int, match.groups()))


def replay_runs(run_root, limit=None):
    """(summary, journal, snapshots) for each run of a completed replay, with parts checked against the manifest."""
    run_root = Path(run_root)
    manifest = json.loads((run_root / 'run-manifest.json').read_text())
    if manifest.get('status') != 'complete':
        raise ValueError('Replay run is incomplete')
    by_job = defaultdict(lambda: defaultdict(list))
    for table, parts in manifest['tables'].items():
        for part in parts:
            by_job[part_order(part['path'])[0]][table].append(part)

    def read(parts, wanted=None):
        frames = []
        for part in sorted(parts, key=lambda p: part_order(p['path'])[1]):
            path = run_root / part['path']
            if path.stat().st_size != part['bytes']:
                raise ValueError(f'Part size differs from the replay manifest: {path}')
            columns = None if wanted is None else [c for c in wanted if c in pq.ParquetFile(path).schema_arrow.names]
            frame = pq.read_table(path, columns=columns).to_pandas()
            if len(frame) != part['rows']:
                raise ValueError(f'Part row count differs from the replay manifest: {path}')
            frames.append(frame)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=wanted or [])

    for number in sorted(by_job)[:limit]:
        tables = by_job[number]
        summary = read(tables['scenario_summary']).iloc[0]
        journal = read(tables.get('execution_journal', []), JOURNAL_COLUMNS)
        snapshots = read(tables.get('account_snapshots', []), ['time_ms', 'equity'])
        for frame, columns in ((journal, MONEY), (snapshots, ['equity'])):
            for column in columns:
                if column in frame:
                    frame[column] = pd.to_numeric(frame[column].astype(str), errors='raise')
        yield summary, journal, snapshots


def build(market_root, run_roots, out, *, horizons, limit=None):
    """Real-book rows for every run of one or more replays; label statistics are never computed for sealed rows."""
    states, dropped, runs = [], Counter(), 0
    for run_root in run_roots:
        for summary, journal, snapshots in replay_runs(run_root, limit):
            state = decision_states(journal, snapshots, float(summary['capital']))
            dropped.update(state.attrs['dropped'])
            for column in ('window_id', 'account', 'scenario_id', 'capital', 'regime'):
                if column in summary and column not in state:
                    state[column] = summary[column]
            states.append(state)
            runs += 1
    states = pd.concat(states, ignore_index=True)
    frame = real_rows(market_inputs(market_root), states, sorted(horizons))
    dropped.update(frame.attrs['dropped'])
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out / 'rows_real.parquet')
    summary = dict(replays=[str(r) for r in run_roots], runs=runs, decisions=len(states), rows=len(frame),
                   dropped=dict(dropped), horizons=sorted(horizons), splits={})
    for name, part in frame.groupby('split'):
        entry = dict(rows=len(part), windows=int(part['window_id'].nunique()),
                     scenarios=int(part['scenario_id'].nunique()),
                     leverage_quantiles=part['leverage'].quantile([0.05, 0.5, 0.95]).round(2).tolist(),
                     room_quantiles=part['room'].quantile([0.05, 0.5, 0.95]).round(4).tolist())
        if name != 'sealed_test':
            entry['positive_rate'] = {h: float(part[f'y_h{h}'].mean()) for h in sorted(horizons)}
        summary['splits'][name] = entry
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, default=str))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--market-root', required=True, help='Folder containing pre_processed/ and features/.')
    parser.add_argument('--replay', nargs='+', required=True, help='Replay output folders (with run-manifest.json).')
    parser.add_argument('--out', required=True)
    parser.add_argument('--horizons', type=int, nargs='+', default=list(HORIZONS))
    parser.add_argument('--limit', type=int, help='Only the first N runs of each replay, for smoke tests.')
    args = parser.parse_args()
    print(json.dumps(build(args.market_root, args.replay, args.out, horizons=args.horizons, limit=args.limit),
                     indent=2, default=str))


if __name__ == '__main__':
    main()
