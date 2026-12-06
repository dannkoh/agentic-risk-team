"""Closed-form cushion-over-volatility (CPPI) gate and monitor with the stop, against our XGBoost team, on development.

Book volatility: EWMA covariance (60-minute half-life) of BTC and ETH one-minute log returns, known at the close of the
minute before the decision. Frozen-book chance of reaching the line within H = 120 minutes with zero drift is
2 * Phi(-cushion / (sigma_book * sqrt(H))); gate and monitor keep the largest tenth with that chance <= gamma.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys
from concurrent.futures import ProcessPoolExecutor
from scipy.special import ndtr
import numpy as np, pandas as pd
sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import ASSETS, MINUTE, DRAWDOWN, Replay  # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy, GRID                           # noqa: E402

H = 120
_P = _COV = None


def _load(*a):
    global _P, _COV
    _P = MinutePrices(*a)
    r = np.vstack([np.zeros((1, 2)), np.diff(np.log(_P.closes), axis=0)])
    f = pd.DataFrame(dict(bb=r[:, 0] ** 2, ee=r[:, 1] ** 2, be=r[:, 0] * r[:, 1])).ewm(halflife=60, adjust=False).mean()
    _COV = f.to_numpy()


def chance(books, cushion, t):
    g = max(0, (t - _P.first_ms) // MINUTE - 1)
    bb, ee, be = _COV[g]
    var = books[:, 0] ** 2 * bb + books[:, 1] ** 2 * ee + 2 * books[:, 0] * books[:, 1] * be
    sd = np.sqrt(np.maximum(var, 1e-30) * H)
    p = np.where(cushion > 0, 2 * ndtr(-cushion / sd), 1.0)
    p[np.abs(books).sum(axis=1) == 0] = 0.0
    return p


def largest(ok):
    ok = np.array(ok, bool); ok[-1] = True
    return float(GRID[np.argmax(ok)])


def cppi_gate(gamma):
    def size(replay, r, k, t, n):
        prices = replay.opens[k]
        equity = replay._value(prices)[0]
        books = np.repeat((replay.quantity * prices)[None, :], len(GRID), axis=0)
        books[:, ASSETS[r['asset']]] += int(r['side']) * GRID * n
        cushion = equity - GRID * n * replay.rate - (1 - DRAWDOWN) * max(replay.peak, equity)
        return largest(chance(books, cushion, t) <= gamma)
    return size


def cppi_monitor(gamma):
    def review(replay, k, t):
        prices = replay.opens[k]
        equity = replay._value(prices)[0]
        books = GRID[:, None] * (replay.quantity * prices)[None, :]
        cushion = np.full(len(GRID), equity - (1 - DRAWDOWN) * max(replay.peak, equity))
        return largest(chance(books, cushion, t) <= gamma)
    return review


def gross_1x(replay, r, k, t, n):
    gross = replay._value(replay.opens[k])[1]
    return float(np.floor(10 * np.clip((replay.capital - gross) / n, 0, 1)) / 10)


def rungs():
    yield 'as_traded', None
    yield 'stop', Policy()
    yield 'stop+gross_1x', Policy(size=gross_1x)
    for g in (0.01, 0.02, 0.05, 0.10, 0.20):
        yield f'stop+cppi_gate+monitor γ={g:.0%}', Policy(size=cppi_gate(g), review=cppi_monitor(g))
    for g in (0.01, 0.05):
        yield f'stop+cppi_monitor γ={g:.0%}', Policy(review=cppi_monitor(g))
        yield f'stop+gross_1x+cppi_monitor γ={g:.0%}', Policy(size=gross_1x, review=cppi_monitor(g))


def _shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        for name, policy in rungs():
            s = Replay(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], funding, policy=policy).summary()
            rows.append(dict(account=e['account'], episode=e['episode'], policy=name, reached=s['first_breach_ms'] is not None,
                             max_drawdown=s['max_drawdown'], exposure=s['exposure'], increases=s['increase_orders'],
                             cut_orders=s['cut_orders'], monitor_cut=s['monitor_cut'], stopped=s['stopped_ms'] is not None,
                             ret=s['final_equity'] / e['capital'] - 1))
    return rows


if __name__ == '__main__':
    C = DATA_ROOT + '/cf'
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    kl = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
    paths = sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl'))
    if len(sys.argv) > 3:
        paths = paths[:int(sys.argv[3])]
    with ProcessPoolExecutor(10, initializer=_load, initargs=(kl, f'{C}/funding', to_ms('2024-06-29'), to_ms('2025-01-02'))) as pool:
        rows = [r for part in pool.map(_shard, paths) for r in part]
    pd.DataFrame(rows).to_parquet(sys.argv[2])
