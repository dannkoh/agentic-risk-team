"""Trader ids: the rank of the wallet address among all development-period accounts, the same integer ids as the
anonymised tables in output/panel/deepseek/tables (build_tables.py: enumerate(sorted(accounts))). Outputs in this
folder carry only these ids; the address-to-id map is cached next to the raw episode shards in the scratchpad."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, os, pickle
from concurrent.futures import ProcessPoolExecutor

C = DATA_ROOT + '/cf'
CACHE = f'{C}/wallet_chain_trader_ids.pkl'


def _accounts(path):
    return {e['account'] for e in pickle.load(open(path, 'rb'))}


def trader_ids():
    if os.path.exists(CACHE):
        return pickle.load(open(CACHE, 'rb'))
    with ProcessPoolExecutor(2) as pool:
        accounts = set().union(*pool.map(_accounts, sorted(glob.glob(C + '/episodes/episodes-*.pkl'))))
    ids = {a: i for i, a in enumerate(sorted(accounts))}
    pickle.dump(ids, open(CACHE, 'wb'))
    return ids
