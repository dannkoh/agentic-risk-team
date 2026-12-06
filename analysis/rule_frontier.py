"""Rule frontier on the development episodes, no stop: how much of the tail each simple rule removes per order it cuts."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import Replay                            # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy                                 # noqa: E402

_P = None
def _load(*a):
    global _P
    _P = MinutePrices(*a)

def drawdown_lock(k):
    def size(replay, r, k_, t, n):
        equity = replay._value(replay.opens[k_])[0]
        return 0.0 if equity < (1 - k) * max(replay.peak, equity) else 1.0
    return size

def later_decisions(limit):
    def make():
        seen = []
        def size(replay, r, k, t, n):
            if r['decision_time_ms'] not in seen:
                seen.append(r['decision_time_ms'])
            return 1.0 if seen.index(r['decision_time_ms']) <= limit else 0.0
        return size
    return make

def gross_cap(m):
    def size(replay, r, k, t, n):
        gross = replay._value(replay.opens[k])[1]
        room = m * replay.capital - gross
        return float(np.clip(room / n, 0.0, 1.0))
    return size

RULES = {f'lock_{k:g}%': (lambda k=k: drawdown_lock(k / 100)) for k in (0.25, 0.5, 1, 2, 3, 5, 7.5)}
RULES.update({f'max_{n}_later': later_decisions(n) for n in (1, 2, 4, 8)})
RULES.update({f'gross_{m}x': (lambda m=m: gross_cap(m)) for m in (1, 2, 3, 5)})

def _shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        for name, make in RULES.items():
            s = Replay(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(
                e['items'], funding, policy=Policy(stop=False, size=make())).summary()
            rows.append(dict(account=e['account'], episode=e['episode'], policy=name, reached=s['first_breach_ms'] is not None,
                             max_drawdown=s['max_drawdown'], exposure=s['exposure'], increases=s['increase_orders'],
                             cut_orders=s['cut_orders'], loss_usd=max(0.0, e['capital'] - s['final_equity'])))
    return rows

if __name__ == '__main__':
    C = DATA_ROOT + '/cf'
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    kl = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
    with ProcessPoolExecutor(10, initializer=_load, initargs=(kl, f'{C}/funding', to_ms('2024-06-30'), to_ms('2025-01-02'))) as pool:
        rows = [r for part in pool.map(_shard, sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl'))) for r in part]
    pd.DataFrame(rows).to_parquet(sys.argv[2])
