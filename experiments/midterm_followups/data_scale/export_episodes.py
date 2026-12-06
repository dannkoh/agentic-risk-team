"""Episode shards (episodes-XXXXX.pkl) for a development window that starts before July 2024.

The real-collateral engine reads its episodes from pickled shards: per shard, a list of dicts with account, episode,
start_ms, end_ms, capital and items (the account's fill-eligible GMX instructions in source order), split and
capital-declared by pretrade.accounts.episodes exactly as for the midterm. Those shards cover episodes that start on or
after 2024-07-01 only. This script writes the same shards for episodes that start on or after --start and end by --end.

Each account's whole history from 2021 is read so that episode numbers and declared capital are the same as in the
full pipeline, but nothing on or after --end is read (the GMX readers filter by the window end), so no 2025 data
enters. An episode is kept only when its end is known from data before --end: an episode still open at --end
('data_end') is dropped, and so is one that went flat less than 24 hours before --end, since an order after --end could
have continued it.

Usage (on the cluster, through Slurm):
  python -B export_episodes.py --dataset-root <gmx-arbitrum> --out <folder> [--shards <shards.json>]
         [--start 2024-01-01] [--end 2025-01-01] [--workers 12] [--limit N]
Writes <out>/episodes-XXXXX.pkl, <out>/shard-XXXXX.json and, at the end, <out>/summary.json. Finished shards are kept,
so a stopped job resumes.
"""
import argparse
import json
import os
import pickle
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from pretrade import accounts

MINUTE, DAY = 60_000, 86_400_000
H2_START = 1719792000000          # 2024-07-01 00:00 UTC: the midterm's development episodes start here


def ms(day):
    return int(pd.Timestamp(day, tz='UTC').timestamp() * 1000)


def kept(e, start_ms, end_ms):
    if e['start_ms'] < start_ms or e['end_ms'] > end_ms or e['end_reason'] == 'data_end':
        return False
    if e['end_reason'] == 'flat' and e['end_ms'] - MINUTE + accounts.FLAT_GAP > end_ms:
        return False
    return True


def run(args):
    number, members, dataset_root, out, scratch, start_ms, end_ms = args
    started = time.time()
    records, anchors = accounts.read_accounts(number, members, dataset_root, scratch)
    result, failures, dropped = [], {}, Counter()
    for account in members:
        if not records[account]:
            continue
        try:
            eps, _ = accounts.account_episodes(account, records[account], anchors[account])
        except (ValueError, ArithmeticError, KeyError) as error:
            failures[account] = f'{type(error).__name__}: {error}'      # as pretrade.accounts: reported, not guessed
            continue
        for i, e in enumerate(eps):
            if e['start_ms'] < start_ms:
                continue
            if not kept(e, start_ms, end_ms):
                dropped[e['end_reason']] += 1
                continue
            result.append(dict(account=account, episode=i, start_ms=e['start_ms'], end_ms=e['end_ms'],
                               end_reason=e['end_reason'], flat_start=e['flat_start'], capital=e['capital'],
                               capital_basis=e['capital_basis'], peak_book_usd=e['peak_book_usd'], items=e['items']))
    with open(Path(out) / f'episodes-{number:05d}.pkl', 'wb') as f:
        pickle.dump(result, f)
    months = Counter(pd.Timestamp(e['start_ms'], unit='ms').strftime('%Y-%m') for e in result)
    notes = dict(shard=number, accounts=len(members), episodes=len(result), failed_accounts=failures,
                 dropped_open_at_end=dict(dropped), by_start_month=dict(months),
                 h2_episodes=sum(e['start_ms'] >= H2_START for e in result), seconds=round(time.time() - started, 1))
    (Path(out) / f'shard-{number:05d}.json').write_text(json.dumps(notes))
    return notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dataset-root', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--shards', help='an existing shards.json from pretrade.accounts (planned afresh when omitted)')
    ap.add_argument('--start', default='2024-01-01')
    ap.add_argument('--end', default='2025-01-01')
    ap.add_argument('--workers', type=int, default=12)
    ap.add_argument('--limit', type=int)
    # The GMX V2 reader spills to this folder and refuses to start unless it keeps 20% of the filesystem (at least
    # 372 GiB) free, which the shared /nfs-stor never has; Slurm's per-job TMPDIR on the node's local disk does.
    ap.add_argument('--scratch', default=os.environ.get('TMPDIR', '/tmp'))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    start_ms, end_ms = ms(a.start), ms(a.end)
    sealed_end = ms('2026-09-01') if os.environ.get('UNSEAL_FINAL_TEST') == '1' else ms('2025-01-01')
    if end_ms > sealed_end:
        raise SystemExit('the sealed period (2025 onward) is not read before the final evaluation '
                         '(UNSEAL_FINAL_TEST=1 opens it up to 2026-09-01)')
    if sealed_end > ms('2025-01-01'):
        print('WARNING: UNSEAL_FINAL_TEST=1 - exporting episodes from the sealed test period', flush=True)
    accounts.END_MS = end_ms              # read_accounts and account_episodes read this window end at call time
    plan = json.loads(Path(a.shards).read_text()) if a.shards else accounts.plan(a.dataset_root, out)
    shards = plan['shards'][:a.limit]
    todo = [(i, m, a.dataset_root, str(out), a.scratch, start_ms, end_ms) for i, m in enumerate(shards)
            if not (out / f'shard-{i:05d}.json').exists()]
    print(f'{len(shards)} shards, {len(todo)} to do; checksummed {accounts.verify_inputs_once(a.dataset_root)} source files', flush=True)
    with ProcessPoolExecutor(a.workers) as pool:
        for n in pool.map(run, todo):
            print(n['shard'], n['episodes'], n['h2_episodes'], n['seconds'], flush=True)
    notes = [json.loads((out / f'shard-{i:05d}.json').read_text()) for i in range(len(shards))]
    months = Counter()
    for n in notes:
        months.update(n['by_start_month'])
    summary = dict(start=a.start, end=a.end, shards=len(shards), episodes=sum(n['episodes'] for n in notes),
                   h2_episodes=sum(n['h2_episodes'] for n in notes), midterm_h2_episodes=53701,
                   failed_accounts=sum(len(n['failed_accounts']) for n in notes),
                   dropped_open_at_end=dict(sum((Counter(n['dropped_open_at_end']) for n in notes), Counter())),
                   by_start_month=dict(sorted(months.items())))
    (out / 'summary.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
