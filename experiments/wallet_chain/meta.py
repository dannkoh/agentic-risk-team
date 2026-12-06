"""Episode metadata for the wallet chain: one row per development episode, read from the episode shards.

Writes meta.parquet: trader (integer id, ids.py), episode, shard, start_ms, end_ms, capital, increase items (fill-eligible),
recorded GMX liquidations, and the item count. Used to check that no trader is split across shards
and to describe the gaps between a trader's consecutive episodes.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys
from concurrent.futures import ProcessPoolExecutor
import pandas as pd

from ids import trader_ids

EP = DATA_ROOT + '/cf/episodes'


def _shard(path):
    shard = int(path.split('-')[-1].split('.')[0])
    rows = []
    for e in pickle.load(open(path, 'rb')):
        items = e['items']
        rows.append(dict(account=e['account'], episode=e['episode'], shard=shard, start_ms=e['start_ms'],
                         end_ms=e['end_ms'], capital=e['capital'], items=len(items),
                         increase_items=sum(r['kind'] == 'increase' and r['fill_eligible'] for r in items),
                         recorded_liquidations=sum(r['kind'] == 'source_liquidation' and r['fill_eligible'] for r in items)))
    return rows


if __name__ == '__main__':
    out = sys.argv[1]
    paths = sorted(glob.glob(EP + '/episodes-*.pkl'))
    with ProcessPoolExecutor(2) as pool:
        rows = [r for part in pool.map(_shard, paths) for r in part]
    m = pd.DataFrame(rows)
    print('episodes', len(m), 'accounts', m.account.nunique(), 'shards', m.shard.nunique())
    print('accounts in more than one shard', int((m.groupby('account').shard.nunique() > 1).sum()))
    ids = trader_ids()
    m.insert(0, 'trader', m.pop('account').map(ids))
    m.to_parquet(out)
