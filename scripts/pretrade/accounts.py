"""Training rows from every GMX BTC/ETH account, replayed as traded on Binance prices.

Stages (python -m pretrade.accounts <stage> ...):
  plan    split the accounts into shards of similar work by their number of orders
  shard   extract, order, split into episodes, replay and label the shards of one task
  merge   combine the tasks' rows and episodes, with a manifest

Each account's whole history is read once from the GMX V1 vault events and V2
position changes, with the pilot's validation and same-block ordering (gmx.ordering),
and split into episodes. An episode starts with a risk-increasing order when no
episode is open. It ends once the trader holds nothing (positions under $10 count as
closed) and places no order for 24 hours, or after 30 days without an order. The
account is declared when the episode starts: its capital equals the trader's typical
position, the median peak position of their episodes that ended in the previous 30
days, or the episode's first order when there are none. A normal order is then the
whole account, and deeper losses come from the trader's own escalation.

Episodes are replayed as traded, with no risk limit, on an exchange that allows 100x
(initial margin 1%, maintenance 0.5%), until the episode ends or the exchange closes
the account (pretrade.fast_replay). Every accepted risk-increasing fill gives one row:
the account just before the fill, labelled with the frozen-book running-peak breach of
pretrade.rows. Rows whose account is already at or below 90% of its peak are left out:
there the mandate is already breached. Design: docs/pretrade-real-book-design-review-2026-10-22.md.
"""
import argparse
import bisect
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import hashlib
import heapq
import json
import multiprocessing
from pathlib import Path
import shutil
import statistics
import time

import duckdb
import numpy as np
import pandas as pd

from gmx import v1_vault_events, v2_position_changes
from gmx.ordering import normalize

from .fast_replay import MINUTE, Replay
from .rows import DRAWDOWN, HORIZONS, SPLITS, labelled_columns, market_inputs, split_of

DAY = 86_400_000
USD = 10 ** 30                    # GMX stores USD sizes with 30 decimals
DUST = 10 * USD                   # positions under $10 count as closed
FLAT_GAP = DAY                    # holding nothing this long with no order ends an episode
IDLE = 30 * DAY                   # no order this long ends an episode
CAPITAL_LOOKBACK = 30 * DAY
EXCHANGE = dict(initial=0.01, maintenance=0.005)
START_MS = int(pd.Timestamp(SPLITS['train'][0], tz='UTC').timestamp() * 1000)
END_MS = int(pd.Timestamp(SPLITS['sealed_test'][1], tz='UTC').timestamp() * 1000)
IDENTIFIERS = ('account', 'episode', 'capital', 'flat_start', 'source_id', 'asset', 'notional')
TABLES = (('v1', 'vault_events'), ('v2', 'position_changes'))


# ---------- plan ----------

def plan(dataset_root, out, *, target_actions=40_000, max_accounts=4_000, threads=8):
    """Shards of accounts with similar numbers of BTC/ETH actions (heaviest accounts placed first)."""
    root = Path(dataset_root)
    manifest = json.loads((root / '_control/manifests/account-preparation.json').read_text())
    files = [str(root / f['path']) for f in manifest['files'] if (f.get('protocol'), f.get('table')) in TABLES]
    con = duckdb.connect()
    con.execute(f'SET threads={threads}')
    con.read_parquet(files, hive_partitioning=False, union_by_name=True).create_view('source')
    counts = con.execute('''SELECT lower(account) AS account, count(*) AS actions FROM (
        SELECT DISTINCT account, protocol, source_identity FROM source
        WHERE asset IN ('BTC', 'ETH')
          AND ((protocol = 'v1' AND event_name IN ('IncreasePosition', 'DecreasePosition', 'LiquidatePosition'))
               OR protocol = 'v2')) GROUP BY 1''').df()
    valid = counts['account'].str.fullmatch(r'0x[0-9a-f]{40}')
    counts = counts[valid].sort_values(['actions', 'account'], ascending=[False, True])
    shards = max(int(np.ceil(counts['actions'].sum() / target_actions)), int(np.ceil(len(counts) / max_accounts)))
    heap = [(0, i) for i in range(shards)]
    members = [[] for _ in range(shards)]
    for account, actions in counts.itertuples(index=False):
        load, i = heapq.heappop(heap)
        members[i].append(account)
        heapq.heappush(heap, (load + int(actions), i))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    result = dict(accounts=len(counts), invalid_accounts=int((~valid).sum()), actions=int(counts['actions'].sum()),
                  shards=[sorted(m) for m in members])
    (out / 'shards.json').write_text(json.dumps(result))
    return result


# ---------- episodes and capital ----------

def book_usd(sizes):
    return sum(v for v in sizes.values() if v > DUST) / USD


def episodes(instructions, end_ms):
    """Split one account's eligible instructions (in source order) into episodes and declare capital.

    Returns dicts with start_ms, end_ms, end_reason, flat_start, capital, capital_basis,
    peak_book_usd and items (the instructions replayed in the episode).
    """
    sizes, result, current = {}, [], None
    last_order = flat_since = None

    def close(end, reason):
        current.update(end_ms=min(end, end_ms), end_reason=reason)
        result.append(current)

    for r in instructions:
        if not r['fill_eligible']:
            continue
        t = r['decision_time_ms']
        flat = book_usd(sizes) == 0
        if current is not None:
            if flat and flat_since is not None and t - flat_since >= FLAT_GAP:
                close(max(flat_since, current['start_ms']) + MINUTE, 'flat')
                current = None
            elif t - last_order >= IDLE:
                close(last_order + IDLE, 'idle')
                current = None
        if current is None and r['kind'] == 'increase':
            recent = [e['peak_book_usd'] for e in result if e['end_ms'] > t - CAPITAL_LOOKBACK and e['peak_book_usd'] > 0]
            capital = statistics.median(recent) if recent else float(r['notional'])
            if capital > 0:
                current = dict(start_ms=t, flat_start=flat, capital=capital,
                               capital_basis='recent_episodes' if recent else 'first_order', peak_book_usd=0.0,
                               items=[])
        sizes[r['slot']] = int(r['post_size_raw'])
        if current is not None:
            current['items'].append(r)
            current['peak_book_usd'] = max(current['peak_book_usd'], book_usd(sizes))
        last_order = t
        now_flat = book_usd(sizes) == 0
        flat_since = (flat_since if flat and flat_since is not None else t) if now_flat else None
    if current is not None:
        if flat_since is not None:
            close(max(flat_since, current['start_ms']) + MINUTE, 'flat')
        else:
            close(last_order + IDLE, 'idle' if last_order + IDLE < end_ms else 'data_end')
    return result


# ---------- market for the replay ----------

class Prices:
    """Minute opens/closes for BTC and ETH on the label grid, and Binance funding settlements."""

    def __init__(self, inputs, dataset_root):
        self.opens = np.column_stack([inputs[a]['open'].to_numpy(np.float64) for a in ('btc', 'eth')])
        self.closes = np.column_stack([inputs[a]['close'].to_numpy(np.float64) for a in ('btc', 'eth')])
        self.first_ms = int(inputs['candle_end'][0].timestamp() * 1000) - MINUTE
        root = Path(dataset_root)
        inventory = json.loads((root / '_control/manifests/binance-files.json').read_text())
        paths = [str(root / f['path']) for f in inventory['files']
                 if f['path'].startswith('funding_and_fees/funding/tables/') and f['path'].endswith('.parquet')]
        con = duckdb.connect()
        funding = con.read_parquet(paths, hive_partitioning=False).filter(
            "symbol IN ('BTCUSDT', 'ETHUSDT')").project('symbol, settlement_time_ms, funding_rate_raw').df()
        funding = funding.drop_duplicates(['symbol', 'settlement_time_ms']).sort_values('settlement_time_ms')
        # Settlements off the minute boundary move to the boundary that starts their minute.
        self.funding_off_boundary = int((funding['settlement_time_ms'] % MINUTE != 0).sum())
        self.funding_ms = (funding['settlement_time_ms'].to_numpy(np.int64) // MINUTE) * MINUTE
        self.funding = [dict(time_ms=int(t), asset=s.removesuffix('USDT'), rate=str(r)) for t, s, r in
                        zip(self.funding_ms, funding['symbol'], funding['funding_rate_raw'])]

    def window(self, start_ms, end_ms):
        i0 = (start_ms - self.first_ms) // MINUTE
        i1 = min((end_ms - self.first_ms) // MINUTE, len(self.opens))
        prior = self.closes[i0 - 1] if i0 > 0 else self.opens[0]
        lo, hi = bisect.bisect_left(self.funding_ms, start_ms), bisect.bisect_left(self.funding_ms, end_ms)
        return self.opens[i0:i1], self.closes[i0:i1], prior, self.funding[lo:hi]


# ---------- one shard ----------

def verify_inputs_once(dataset_root):
    """Checksum every source file the GMX readers use once per task, not once per shard.

    The readers still compare each file with its manifest pin; the digests are computed in the
    parent before the worker pool forks, so every worker reuses them.
    """
    cache = {}

    def cached(function):
        def digest(path):
            key = str(Path(path).resolve())
            if key not in cache:
                cache[key] = function(path)
            return cache[key]
        return digest

    v1_vault_events._sha = cached(v1_vault_events._sha)
    v2_position_changes._hash = cached(v2_position_changes._hash)
    root = Path(dataset_root)
    manifest = json.loads((root / '_control/manifests/account-preparation.json').read_text())
    for entry in manifest['files']:
        if entry.get('protocol') == 'v1' and entry.get('table') == 'vault_events':
            v1_vault_events._sha(root / entry['path'])
        elif entry.get('protocol') == 'v2' and entry.get('table') in ('position_changes', 'trade_actions'):
            v2_position_changes._hash(root / entry['path'])
    v2_position_changes._hash(root / v2_position_changes.TOKEN_SOURCE)
    return len(cache)


def study_limits(accounts):
    return dict(profile='study', accounts=accounts, windows_per_account=1, days_per_window=2200,
                primary_actions_per_window=2_000_000, primary_actions_total=10_000_000, memory_gib=8)


def account_states(account, records, anchors, prices):
    """Episodes and replayed decision states of one account."""
    window = dict(id=account, account=account, start_ms=START_MS, end_ms=END_MS)
    _, instructions, segments, _ = normalize(records, anchors, [window])
    stop = segments[0]['effective_end_ms']
    episode_rows, states = [], []
    for number, e in enumerate(episodes(instructions, stop)):
        opens, closes, prior, funding = prices.window(e['start_ms'], e['end_ms'])
        replay = Replay(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], funding)
        summary = replay.summary()
        episode_rows.append(dict(account=account, episode=number, start_ms=e['start_ms'], end_ms=e['end_ms'],
                                 end_reason=e['end_reason'], flat_start=e['flat_start'],
                                 capital_basis=e['capital_basis'], peak_book_usd=e['peak_book_usd'],
                                 orders=len(e['items']), increases=sum(r['kind'] == 'increase' for r in e['items']),
                                 censored_at_ms=stop if stop < END_MS else None, **summary))
        for s in replay.states:
            states.append(dict(account=account, episode=number, capital=e['capital'], flat_start=e['flat_start'], **s))
    return episode_rows, states


def run_shard(number, accounts, dataset_root, work, prices):
    """Extract, order, episode and replay one shard; returns (episodes, states, notes)."""
    started = time.time()
    root = Path(dataset_root)
    manifest = json.loads((root / '_control/manifests/account-preparation.json').read_text())
    windows = [dict(id=a, account=a, start_ms=START_MS, end_ms=END_MS) for a in accounts]
    folder = Path(work) / f'shard-{number:05d}'
    if folder.exists():
        shutil.rmtree(folder)
    limits = study_limits(len(accounts))
    v1 = v1_vault_events.extract(root, manifest, windows, folder, limits=limits)
    v2 = v2_position_changes.extract(root, manifest, windows, folder, limits=limits)
    extracted = time.time()
    records, anchors = defaultdict(list), defaultdict(list)
    for r in v1['records'] + v2['records']:
        records[r['window_id']].append(r)
    for a in v1['anchors'] + v2['anchors']:
        anchors[a['window_id']].append(a)
    episode_rows, states, failures = [], [], {}
    for account in accounts:
        if not records[account]:
            continue
        try:
            e, s = account_states(account, records[account], anchors[account], prices)
        except (ValueError, ArithmeticError, KeyError) as error:
            # A source inconsistency the pilot rules cannot resolve; the account is reported, not guessed.
            failures[account] = f'{type(error).__name__}: {error}'
            continue
        episode_rows += e
        states += s
    shutil.rmtree(folder)
    notes = dict(shard=number, accounts=len(accounts), records=sum(map(len, records.values())),
                 episodes=len(episode_rows), states=len(states), failed_accounts=failures,
                 extract_seconds=round(extracted - started, 1), replay_seconds=round(time.time() - extracted, 1))
    return episode_rows, states, notes


_PRICES = None


def _shard_worker(args):
    number, accounts, dataset_root, work, out = args
    episode_rows, states, notes = run_shard(number, accounts, dataset_root, work, _PRICES)
    out = Path(out)
    pd.DataFrame(episode_rows).to_parquet(out / f'episodes-{number:05d}.parquet')
    pd.DataFrame(states).to_parquet(out / f'states-{number:05d}.parquet')
    (out / f'shard-{number:05d}.json').write_text(json.dumps(notes))
    return notes


# ---------- rows ----------

def decision_rows(states):
    """Account inputs of each replayed decision; drops flat books and accounts already at the boundary."""
    gross = states['net_btc'].abs() + states['net_eth'].abs()
    equity, peak = states['equity_before'], states['peak_before']
    with np.errstate(divide='ignore', invalid='ignore'):
        frame = states.assign(gross=gross, w_btc=states['net_btc'] / gross, w_eth=states['net_eth'] / gross,
                              room=(equity - (1 - DRAWDOWN) * peak) / equity, leverage=gross / equity,
                              fee=states['commission'] / gross)
    flat_book, broke = gross <= 0, equity <= 0
    keep = ~flat_book & ~broke & (frame['room'] > 0)
    dropped = dict(flat_net_book=int(flat_book.sum()), nonpositive_equity=int((~flat_book & broke).sum()),
                   at_or_below_boundary=int((~flat_book & ~broke & ~keep).sum()))
    frame = frame[keep].reset_index(drop=True)
    frame.attrs['dropped'] = dropped
    return frame


def label_rows(inputs, states, horizons):
    """Labelled rows in the training-row layout plus identifiers.

    The decision bar is the one that closes at the fill minute; the fill is that minute's open,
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


# ---------- stages ----------

def shard_stage(dataset_root, market_root, out, *, task, tasks, workers, horizons):
    """Process shards task, task + tasks, ...; then label all of their states once."""
    global _PRICES
    out = Path(out)
    parts = out / 'parts'
    parts.mkdir(parents=True, exist_ok=True)
    shards = json.loads((out / 'shards.json').read_text())['shards']
    mine = [i for i in range(len(shards)) if i % tasks == task]
    inputs = market_inputs(market_root)
    _PRICES = Prices(inputs, dataset_root)
    print(f'task {task}: checksummed {verify_inputs_once(dataset_root)} source files', flush=True)
    todo = [(i, shards[i], dataset_root, str(out / 'work'), str(parts)) for i in mine
            if not (parts / f'shard-{i:05d}.json').exists()]
    print(f'task {task}: {len(mine)} shards, {len(todo)} to run, funding off boundary: {_PRICES.funding_off_boundary}',
          flush=True)
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('fork')) as pool:
        for notes in pool.map(_shard_worker, todo):
            print(json.dumps(notes), flush=True)
    states = [pd.read_parquet(parts / f'states-{i:05d}.parquet') for i in mine]
    states = pd.concat([s for s in states if len(s)], ignore_index=True)
    decisions = decision_rows(states)
    rows = label_rows(inputs, decisions, sorted(horizons))
    rows.to_parquet(out / f'rows-task{task:03d}.parquet')
    notes = dict(task=task, shards=len(mine), states=len(states), decisions=len(decisions), rows=len(rows),
                 dropped={**decisions.attrs['dropped'], **rows.attrs['dropped']})
    (out / f'task{task:03d}.json').write_text(json.dumps(notes, indent=2))
    return notes


def merge_stage(out, *, horizons):
    """One rows file and one episodes file; label statistics are never computed for sealed rows."""
    out = Path(out)
    rows = pd.concat([pd.read_parquet(p) for p in sorted(out.glob('rows-task*.parquet'))], ignore_index=True)
    rows['row_id'] = np.arange(len(rows))
    rows.to_parquet(out / 'rows_real.parquet')
    episodes_frame = [pd.read_parquet(p) for p in sorted((out / 'parts').glob('episodes-*.parquet'))]
    episodes_frame = pd.concat([e for e in episodes_frame if len(e)], ignore_index=True)
    episodes_frame.to_parquet(out / 'episodes.parquet')
    tasks = [json.loads(p.read_text()) for p in sorted(out.glob('task*.json'))]
    shards = [json.loads(p.read_text()) for p in sorted((out / 'parts').glob('shard-*.json'))]
    dropped = Counter()
    for t in tasks:
        dropped.update(t['dropped'])
    code = sorted(Path(__file__).parents[1].glob('*/*.py'))
    failed = {a: e for s in shards for a, e in s['failed_accounts'].items()}
    manifest = dict(rows=len(rows), accounts=int(rows['account'].nunique()), episodes=len(episodes_frame),
                    dropped=dict(dropped), failed_accounts=len(failed), failure_examples=dict(list(failed.items())[:20]), horizons=sorted(horizons), exchange=EXCHANGE,
                    rules=dict(dust_usd=DUST / USD, flat_gap_hours=FLAT_GAP / 3_600_000, idle_days=IDLE / DAY,
                               capital='median peak position of episodes ended in the previous 30 days, else first order'),
                    episode_end_reasons=episodes_frame['end_reason'].value_counts().to_dict(),
                    capital_basis=episodes_frame['capital_basis'].value_counts().to_dict(),
                    shard_seconds=dict(extract=sum(s['extract_seconds'] for s in shards),
                                       replay=sum(s['replay_seconds'] for s in shards)),
                    code_sha256={str(p.relative_to(Path(__file__).parents[1])): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in code},
                    splits={})
    for name, part in rows.groupby('split'):
        entry = dict(rows=len(part), accounts=int(part['account'].nunique()),
                     leverage_quantiles=part['leverage'].quantile([0.05, 0.5, 0.95]).round(3).tolist(),
                     room_quantiles=part['room'].quantile([0.05, 0.5, 0.95]).round(4).tolist())
        if name != 'sealed_test':
            entry['positive_rate'] = {h: float(part[f'y_h{h}'].mean()) for h in sorted(horizons)}
        manifest['splits'][name] = entry
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2, default=str))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('stage', choices=['plan', 'shard', 'merge'])
    parser.add_argument('--dataset-root', help='GMX collection root (with _control/manifests).')
    parser.add_argument('--market-root', help='Folder containing pre_processed/ and features/.')
    parser.add_argument('--out', required=True)
    parser.add_argument('--task', type=int, default=0)
    parser.add_argument('--tasks', type=int, default=1)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--target-actions', type=int, default=40_000)
    parser.add_argument('--limit-shards', type=int, help='Keep only the first N shards in the plan (smoke runs).')
    parser.add_argument('--horizons', type=int, nargs='+', default=list(HORIZONS))
    args = parser.parse_args()
    if args.stage == 'plan':
        result = plan(args.dataset_root, args.out, target_actions=args.target_actions)
        if args.limit_shards:
            result['shards'] = result['shards'][:args.limit_shards]
            (Path(args.out) / 'shards.json').write_text(json.dumps(result))
        print(json.dumps({k: v for k, v in result.items() if k != 'shards'} | dict(shards=len(result['shards']))))
    elif args.stage == 'shard':
        print(json.dumps(shard_stage(args.dataset_root, args.market_root, args.out, task=args.task, tasks=args.tasks,
                                     workers=args.workers, horizons=args.horizons), indent=2))
    else:
        print(json.dumps(merge_stage(args.out, horizons=args.horizons), indent=2, default=str))


if __name__ == '__main__':
    main()
