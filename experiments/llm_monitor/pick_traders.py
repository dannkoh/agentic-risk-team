"""Pick the traders to score: a random sample of the traders active in the scored period, all their episodes kept.

Two groups: 'returning' traders also had an episode in the memory period (their own history is in memory), 'new'
traders did not. Within each group traders are drawn by hash in proportion to their activity band (episodes in the
scored period: 1, 2-5, 6-20, 21+), so a few heavy traders cannot dominate.
  python pick_traders.py --episodes $RC_EPISODES --split 2026-01-01 --returning 350 --new 200 --out traders.json
"""
import argparse
import collections
import glob
import hashlib
import json
import pickle

import pandas as pd

from run_monitor import pid

BANDS = ((1, 1), (2, 5), (6, 20), (21, 10 ** 9))


def h(t):
    return hashlib.blake2b(f'traders|{t}'.encode(), digest_size=4).digest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--episodes', required=True)
    ap.add_argument('--mem-from', default='2025-01-01')
    ap.add_argument('--split', default='2026-01-01')
    ap.add_argument('--returning', type=int, default=350)
    ap.add_argument('--new', type=int, default=200)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    lo, split = (int(pd.Timestamp(d, tz='UTC').timestamp() * 1000) for d in (a.mem_from, a.split))
    before, after = collections.Counter(), collections.Counter()
    for f in sorted(glob.glob(f'{a.episodes}/episodes-*.pkl')):
        for e in pickle.load(open(f, 'rb')):
            if e['start_ms'] >= split:
                after[pid(e['account'])] += 1
            elif e['start_ms'] >= lo:
                before[pid(e['account'])] += 1
    picked, report = {}, {}
    for group, n in (('returning', a.returning), ('new', a.new)):
        pool = [t for t in after if (t in before) == (group == 'returning')]
        total = len(pool)
        for b_lo, b_hi in BANDS:
            band = sorted((t for t in pool if b_lo <= after[t] <= b_hi), key=h)
            take = band[:round(n * len(band) / total)]
            picked.update({t: group for t in take})
            report[f'{group}_{b_lo}-{b_hi}'] = dict(traders=len(take), of=len(band), episodes=sum(after[t] for t in take))
    for group in ('returning', 'new'):
        ts = [t for t, g in picked.items() if g == group]
        report[group] = dict(traders=len(ts), episodes=sum(after[t] for t in ts))
    json.dump(dict(traders=sorted(picked), group=picked, report=report, split=a.split, mem_from=a.mem_from),
              open(a.out, 'w'), indent=1)
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
