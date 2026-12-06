"""Training rows from every GMX BTC/ETH account, replayed as traded on Binance prices.

One command (python -m pretrade.accounts) writes rows_real.parquet, episodes.parquet and
manifest.json. Accounts are grouped into shards of similar work so that one job can
replay many at once; finished shards are kept, so a stopped job resumes.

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
the account (pretrade.fast_replay). A trader's accepted risk-increasing fills in one
minute form one decision, which gives one row: the account just before them, labelled
with the frozen-book running-peak breach of pretrade.rows. Rows whose account is already
at or below 90% of its peak are left out: there the mandate is already breached. The
rows' weight column counts each trader as at most TRADER_CAP decisions per period, in
training and in evaluation. Design: docs/design.md.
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
TRADER_CAP = 10                   # decisions per trader and period at full weight; the top 1% place 49% of orders
SHARD_VERSION = 2                 # raise when what a shard writes changes, so older shards are replayed again
START_MS = int(pd.Timestamp(SPLITS['train'][0], tz='UTC').timestamp() * 1000)
END_MS = int(pd.Timestamp(SPLITS['sealed_test'][1], tz='UTC').timestamp() * 1000)
IDENTIFIERS = ('account', 'episode', 'capital', 'flat_start', 'source_id', 'asset', 'notional', 'orders')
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


def account_episodes(account, records, anchors):
    """One account's ordered instructions split into episodes, and the end of its usable history."""
    window = dict(id=account, account=account, start_ms=START_MS, end_ms=END_MS)
    _, instructions, segments, _ = normalize(records, anchors, [window])
    stop = segments[0]['effective_end_ms']
    return episodes(instructions, stop), stop


def account_states(account, records, anchors, prices):
    """Episodes and replayed decision states of one account."""
    account_episode_list, stop = account_episodes(account, records, anchors)
    episode_rows, states = [], []
    for number, e in enumerate(account_episode_list):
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


def read_accounts(number, accounts, dataset_root, work):
    """Each account's GMX V1 and V2 records and anchors, read through a scratch folder that is then removed."""
    root = Path(dataset_root)
    manifest = json.loads((root / '_control/manifests/account-preparation.json').read_text())
    windows = [dict(id=a, account=a, start_ms=START_MS, end_ms=END_MS) for a in accounts]
    folder = Path(work) / f'shard-{number:05d}'
    if folder.exists():
        shutil.rmtree(folder)
    limits = study_limits(len(accounts))
    v1 = v1_vault_events.extract(root, manifest, windows, folder, limits=limits)
    v2 = v2_position_changes.extract(root, manifest, windows, folder, limits=limits)
    shutil.rmtree(folder)
    records, anchors = defaultdict(list), defaultdict(list)
    for r in v1['records'] + v2['records']:
        records[r['window_id']].append(r)
    for a in v1['anchors'] + v2['anchors']:
        anchors[a['window_id']].append(a)
    return records, anchors


def run_shard(number, accounts, dataset_root, work, prices):
    """Extract, order, episode and replay one shard; returns (episodes, states, notes)."""
    started = time.time()
    records, anchors = read_accounts(number, accounts, dataset_root, work)
    extracted = time.time()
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
    notes = dict(shard=number, version=SHARD_VERSION, accounts=len(accounts), records=sum(map(len, records.values())),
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
    """Account inputs of each replayed decision; drops flat books and accounts already at the boundary.

    A trader's fills in one minute form one decision: the account before the first of them, with
    the book after the last and the commission and notional of all of them.
    """
    keys = ['account', 'episode', 'time_ms']
    minute = states.groupby(keys, sort=False)
    last = states.drop_duplicates(keys, keep='last').set_index(keys)
    states = states.drop_duplicates(keys).set_index(keys).assign(
        net_btc=last['net_btc'], net_eth=last['net_eth'], commission=minute['commission'].sum(),
        notional=minute['notional'].sum(), orders=minute.size()).reset_index()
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
    frame.attrs['decisions'] = len(states)
    return frame


def trader_weights(rows, cap=TRADER_CAP):
    """min(1, cap / n) for a trader with n decisions in a period, so no trader counts as more than cap."""
    n = rows.groupby(['split', 'account'])['split'].transform('size').to_numpy()
    return np.minimum(1.0, cap / n).astype(np.float32)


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


# ---------- one command ----------

def build(dataset_root, market_root, out, *, workers, horizons, limit=None, target_actions=40_000):
    """Plan the shards, replay them in parallel, label every decision and write the outputs.

    Finished shards are kept in out/parts, so a stopped job resumes where it ended. limit keeps
    only the first shards, for a quick test.
    """
    global _PRICES
    out = Path(out)
    parts = out / 'parts'
    parts.mkdir(parents=True, exist_ok=True)
    if not (out / 'shards.json').exists():
        plan(dataset_root, out, target_actions=target_actions)
    shards = json.loads((out / 'shards.json').read_text())['shards'][:limit]
    inputs = market_inputs(market_root)
    _PRICES = Prices(inputs, dataset_root)
    print(f'{len(shards)} shards; checksummed {verify_inputs_once(dataset_root)} source files; '
          f'{_PRICES.funding_off_boundary} funding settlements moved to their minute boundary', flush=True)
    # A shard written by older code (another SHARD_VERSION) is replayed again rather than mixed in.
    done = lambda i: (parts / f'shard-{i:05d}.json').exists() and json.loads(
        (parts / f'shard-{i:05d}.json').read_text()).get('version') == SHARD_VERSION
    todo = [(i, shards[i], dataset_root, str(out / 'work'), str(parts)) for i in range(len(shards)) if not done(i)]
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('fork')) as pool:
        for notes in pool.map(_shard_worker, todo):
            print(json.dumps(notes), flush=True)

    read = lambda name: [f for f in (pd.read_parquet(parts / f'{name}-{i:05d}.parquet') for i in range(len(shards))) if len(f)]
    states, episodes_frame = pd.concat(read('states'), ignore_index=True), pd.concat(read('episodes'), ignore_index=True)
    decisions = decision_rows(states)
    dropped = Counter(decisions.attrs['dropped'])
    rows = []
    for start in range(0, len(decisions), 250_000):  # bounded memory for the path arrays
        chunk = label_rows(inputs, decisions.iloc[start:start + 250_000].reset_index(drop=True), sorted(horizons))
        dropped.update(chunk.attrs['dropped'])
        rows.append(chunk)
    rows = pd.concat(rows, ignore_index=True)
    rows['row_id'] = np.arange(len(rows))
    rows['weight'] = trader_weights(rows)
    rows.to_parquet(out / 'rows_real.parquet')
    # Episodes take the period of their start; sealed episodes are not summarised before the final report.
    starts = pd.to_datetime(episodes_frame['start_ms'], unit='ms', utc=True)
    episodes_frame['split'] = ''
    for name, (start, end) in SPLITS.items():
        episodes_frame.loc[(starts >= pd.Timestamp(start, tz='UTC')) & (starts < pd.Timestamp(end, tz='UTC')), 'split'] = name
    episodes_frame.to_parquet(out / 'episodes.parquet')

    notes = [json.loads((parts / f'shard-{i:05d}.json').read_text()) for i in range(len(shards))]
    failed = {a: e for n in notes for a, e in n['failed_accounts'].items()}
    code = sorted(Path(__file__).parents[1].glob('*/*.py'))
    manifest = dict(shards=len(shards), accounts=sum(n['accounts'] for n in notes), episodes=len(episodes_frame),
                    orders=len(states), decisions=decisions.attrs['decisions'], rows=len(rows), trader_cap=TRADER_CAP,
                    dropped=dict(dropped), failed_accounts=len(failed),
                    failure_examples=dict(list(failed.items())[:20]), horizons=sorted(horizons), exchange=EXCHANGE,
                    rules=dict(dust_usd=DUST / USD, flat_gap_hours=FLAT_GAP / 3_600_000, idle_days=IDLE / DAY,
                               capital='median peak position of episodes ended in the previous 30 days, else first order'),
                    episode_end_reasons=episodes_frame['end_reason'].value_counts().to_dict(),
                    capital_basis=episodes_frame['capital_basis'].value_counts().to_dict(),
                    shard_seconds=dict(extract=sum(n['extract_seconds'] for n in notes),
                                       replay=sum(n['replay_seconds'] for n in notes)),
                    code_sha256={str(c.relative_to(Path(__file__).parents[1])): hashlib.sha256(c.read_bytes()).hexdigest()
                                 for c in code},
                    splits={})
    for name, part in rows.groupby('split'):
        entry = dict(rows=len(part), weighted_rows=round(float(part['weight'].sum()), 1),
                     accounts=int(part['account'].nunique()),
                     leverage_quantiles=part['leverage'].quantile([0.05, 0.5, 0.95]).round(3).tolist(),
                     room_quantiles=part['room'].quantile([0.05, 0.5, 0.95]).round(4).tolist())
        if name != 'sealed_test':  # no label statistics for the sealed block
            entry['positive_rate'] = {h: float(part[f'y_h{h}'].mean()) for h in sorted(horizons)}
            entry['weighted_positive_rate'] = {h: float(np.average(part[f'y_h{h}'], weights=part['weight']))
                                               for h in sorted(horizons)}
        manifest['splits'][name] = entry
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2, default=str))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--dataset-root', required=True, help='GMX collection root (with _control/manifests).')
    parser.add_argument('--market-root', required=True, help='Folder containing pre_processed/ and features/.')
    parser.add_argument('--out', required=True)
    parser.add_argument('--workers', type=int, default=8, help='Shards replayed at once; each reader uses 4 threads.')
    parser.add_argument('--limit', type=int, help='Only the first N shards, for a quick test.')
    parser.add_argument('--horizons', type=int, nargs='+', default=list(HORIZONS))
    args = parser.parse_args()
    manifest = build(args.dataset_root, args.market_root, args.out, workers=args.workers, horizons=args.horizons,
                     limit=args.limit)
    print(json.dumps({k: v for k, v in manifest.items() if k != 'code_sha256'}, indent=2, default=str))


if __name__ == '__main__':
    main()
