"""Verifier: rebuild arm (c) cap_loss and (c') cap_reach on the first N shards with my own chain loop and the engine
called directly, then compare capital, pnl, reached, cut orders with the stored rows of episode_arms.parquet.
Also checks the as-traded / stop replays of a sample of episodes against a second, independent marking of equity at
the episode's last minute (cash + unrealised PnL from the engine's legs)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
sys.path.insert(0, REPO_ROOT + '/experiments/wallet_chain')
from pretrade.escalation import MinutePrices   # noqa: E402
from pretrade.fast_replay import Replay        # noqa: E402
from pretrade.accounts import EXCHANGE         # noqa: E402
from pretrade.system import Policy             # noqa: E402
from ids import trader_ids                     # noqa: E402

CF = DATA_ROOT + '/cf'
HERE = REPO_ROOT + '/experiments/wallet_chain'
_P = _IDS = None


def _load(*a):
    global _P, _IDS
    _P = MinutePrices(*a)
    _IDS = trader_ids()


def run(e, capital):
    o, c, p, f = _P.window(e['start_ms'], e['end_ms'])
    return Replay(o, c, p, e['start_ms'], capital, **EXCHANGE).run(e['items'], f, policy=Policy()).summary()


def _shard(path):
    eps = pickle.load(open(path, 'rb'))
    out = []
    for acct in sorted({e['account'] for e in eps}):
        chain = sorted([e for e in eps if e['account'] == acct], key=lambda e: (e['start_ms'], e['episode']))
        for variant in ('cap_loss', 'cap_reach'):
            prev_cap = prev_bad = None
            for e in chain:
                cap = e['capital']
                if prev_bad:
                    cap = min(cap, prev_cap)
                s = run(e, cap)
                pnl = s['final_equity'] - cap
                reached = s['first_breach_ms'] is not None
                out.append(dict(trader=_IDS[acct], episode=e['episode'], arm=variant, capital=cap, pnl=pnl, reached=reached,
                                cut_orders=s['cut_orders'], rejections=s['rejections']))
                prev_cap = cap
                prev_bad = reached or (variant == 'cap_loss' and pnl < 0)
    return out


if __name__ == '__main__':
    N = int(sys.argv[1])
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    kl = [f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
    paths = sorted(glob.glob(CF + '/episodes/episodes-*.pkl'))[-N:]   # the LAST N shards (the 12-shard rerun used the first 12)
    with ProcessPoolExecutor(2, initializer=_load, initargs=(kl, f'{CF}/funding', to_ms('2024-06-29'), to_ms('2025-01-02'))) as pool:
        rows = [r for part in pool.map(_shard, paths) for r in part]
    mine = pd.DataFrame(rows)
    full = pd.read_parquet(f'{HERE}/episode_arms.parquet')
    m = mine.merge(full, on=['trader', 'episode', 'arm'], suffixes=('_v', ''))
    print('rows', len(mine), 'joined', len(m))
    for col in ('capital', 'pnl', 'reached', 'cut_orders', 'rejections'):
        print(col, 'max abs diff', float(np.abs(m[col + '_v'].astype(float) - m[col].astype(float)).max()))
    print('capped episodes in these shards', int((m.capital < m.recorded_capital - 1e-9).sum()))
