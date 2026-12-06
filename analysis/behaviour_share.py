"""How much of the development-period tail comes from the trader's later risk-increasing orders.

Every episode is replayed with no stop under four order policies; reductions keep their recorded fraction
of whatever is held, so refusing an add also shrinks later partial closes in proportion.
  as_traded        every order as recorded
  first_book       only the episode's first decision (its first minute of increases) is admitted
  no_loss_adds     refuse any increase into a leg whose unrealised price return is negative
  no_adds_below_pk refuse any increase while equity is below its running peak
Episodes are weighted so each trader counts at most 10; 'prior' is the account's number of earlier episodes.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, json, pickle, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import ASSETS, DRAWDOWN, Replay          # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy                                 # noqa: E402

_P = None


def _load(klines, funding, start, end):
    global _P
    _P = MinutePrices(klines, funding, start, end)


def policies(episode):
    inc = [r['decision_time_ms'] for r in episode['items'] if r.get('kind') == 'increase' and r.get('fill_eligible')]
    first_t = min(inc) if inc else None

    def first_book(replay, r, k, t, n):
        return 1.0 if r['decision_time_ms'] == first_t else 0.0

    def no_loss_adds(replay, r, k, t, n):
        leg = replay.legs.get(r['leg_id'])
        if leg and leg[2]:
            price = replay.opens[k, ASSETS[r['asset']]]
            if leg[1] * (price / leg[3] - 1) < 0:
                return 0.0
        return 1.0

    def no_adds_below_peak(replay, r, k, t, n):
        equity = replay._value(replay.opens[k])[0]
        return 0.0 if equity < max(replay.peak, equity) else 1.0

    return dict(as_traded=None, first_book=Policy(stop=False, size=first_book),
                no_loss_adds=Policy(stop=False, size=no_loss_adds),
                no_adds_below_pk=Policy(stop=False, size=no_adds_below_peak)), len(set(inc))


def _shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        named, decisions = policies(e)
        for name, policy in named.items():
            r = Replay(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], funding, policy=policy)
            s = r.summary()
            rows.append(dict(account=e['account'], episode=e['episode'], prior=e['episode'], decisions=decisions,
                             policy=name, capital=e['capital'], reached=s['first_breach_ms'] is not None,
                             max_drawdown=s['max_drawdown'], forced=s['forced_exit_ms'] is not None,
                             liquidations=s['liquidations'], ret=s['final_equity'] / e['capital'] - 1,
                             loss_usd=max(0.0, e['capital'] - s['final_equity']), exposure=s['exposure'],
                             cut=s['cut_notional'], increases=s['increase_orders'], cut_orders=s['cut_orders']))
    return rows


if __name__ == '__main__':
    episodes, out = sys.argv[1], sys.argv[2]
    S = DATA_ROOT + '/cf'
    klines = [f'{S}/klines/BTCUSDT-1m-2021-01-01-2026-08-31-klines.parquet', f'{S}/klines/ETHUSDT-1m-2021-01-01-2026-08-31-klines.parquet']
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    paths = sorted(glob.glob(episodes + '/episodes-*.pkl'))
    with ProcessPoolExecutor(10, initializer=_load, initargs=(klines, f'{S}/funding', to_ms('2024-06-30'), to_ms('2025-01-02'))) as pool:
        rows = [r for part in pool.map(_shard, paths) for r in part]
    pd.DataFrame(rows).to_parquet(out)
    print('rows', len(rows))
