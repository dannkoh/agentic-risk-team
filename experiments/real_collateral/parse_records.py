"""Stage 0: every fill-eligible record of every development episode as flat USD collateral fields.

Writes work/records-XXXXX.parquet (one row per record, keyed by account, episode, item) and
work/episodes-XXXXX.parquet (one row per episode: start, end, declared capital, item counts).
Usage: python -B parse_records.py [n_shards]
"""
import glob
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from common import EPISODES, WORK, episode_records


def shard(path):
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    rows, eps = [], []
    for e in pickle.load(open(path, 'rb')):
        recs = episode_records(e)
        for x in recs:
            x.update(account=e['account'], episode=e['episode'])
        rows += recs
        eps.append(dict(account=e['account'], episode=e['episode'], start_ms=e['start_ms'], end_ms=e['end_ms'],
                        capital=e['capital'], shard=name, items=len(e['items']), records=len(recs)))
    pd.DataFrame(rows).to_parquet(f'{WORK}/records-{name}.parquet')
    pd.DataFrame(eps).to_parquet(f'{WORK}/episodes-{name}.parquet')
    return name, len(eps), len(rows)


if __name__ == '__main__':
    os.makedirs(WORK, exist_ok=True)
    paths = sorted(glob.glob(f'{EPISODES}/episodes-*.pkl'))
    if len(sys.argv) > 1:
        paths = paths[:int(sys.argv[1])]
    with ProcessPoolExecutor(int(os.environ.get('RC_WORKERS', 2))) as pool:
        for name, n, m in pool.map(shard, paths):
            print(name, n, m, flush=True)
