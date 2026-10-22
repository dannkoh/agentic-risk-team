"""Toy inputs shaped like the pilot replay: one 30-day window, BTC/ETH minute candles, funding, a trader stream."""
from decimal import Decimal
import numpy as np

MIN = 60000
START = 1709251200000  # 2024-03-01T00:00Z


def prices(n, seed=1):
    rng = np.random.default_rng(seed)
    z = rng.standard_normal((n + 1, 2))
    z[:, 1] = 0.8 * z[:, 0] + 0.6 * z[:, 1]
    lr = z * np.array([0.0008, 0.0010])
    path = np.exp(np.cumsum(lr, axis=0)) * np.array([60000.0, 3000.0])
    opens = np.round(path[:-1], 2)
    closes = np.round(path[1:], 2)  # close of minute i == open of i+1 approx; keep separate
    return opens, closes


def market(n, seed=1):
    o, c = prices(n, seed)
    candles = {'BTC': {}, 'ETH': {}}
    for j, a in enumerate(('BTC', 'ETH')):
        for i in range(-1, n):
            t = START + i * MIN
            k = max(i, 0)
            candles[a][t] = dict(open=Decimal(f'{o[k, j]:.2f}'), close=Decimal(f'{c[k, j]:.2f}'),
                                 completed_at_ms=t + MIN, open_time_ms=t,
                                 source_id=f'binance:um:{a}USDT:1m:{t}',
                                 source_ref=f'market_data/raw/um/{a}USDT/1m/{a}USDT-1m-2024-03.zip',
                                 source_sha256='a' * 64)
    funding = []
    for t in range(START, START + n * MIN, 8 * 3600 * 1000):
        for a in ('BTC', 'ETH'):
            funding.append(dict(asset=a, time_ms=t, rate='0.0001', source_id=f'{a}:{t}', parent_source_id=a))
    return candles, funding, o, c


def stream(n, actions=300, open_share=0.5, seed=2):
    """Lifecycles on four slots; positions open about open_share of the window."""
    rng = np.random.default_rng(seed)
    rows = []
    seq = 0
    slots = [('BTC', 1), ('BTC', -1), ('ETH', 1), ('ETH', -1)]
    per_slot = actions // len(slots)
    for asset, side in slots:
        # Split the window into lifecycles of open then flat spans.
        t = int(rng.integers(0, n // 10))
        made = 0
        life = 0
        while made < per_slot and t < n - 5:
            dur = int(rng.integers(60, 2 * 1440))
            gap = int(dur * (1 - open_share) / open_share)
            k = int(rng.integers(2, max(8, actions // 25)))
            times = np.sort(rng.integers(t, min(n - 2, t + dur), size=k))
            size = 0
            slot = f'v2:{asset}:{side}'
            leg = f'{slot}|open:{asset}{side}{life}'
            for j, m in enumerate(times):
                ms = START + int(m) * MIN + int(rng.integers(1, MIN))
                if j == 0 or (j < k - 1 and rng.random() < 0.6):
                    notional = int(rng.integers(1000, 200000))
                    pre, post = size, size + notional
                    rows.append(dict(kind='increase', notional=str(notional), pre=pre, post=post))
                    size = post
                elif j < k - 1:
                    cut = int(size * rng.uniform(0.1, 0.7))
                    if cut <= 0:
                        continue
                    rows.append(dict(kind='decrease', delta=cut, pre=size, post=size - cut, full_close=False))
                    size -= cut
                else:
                    rows.append(dict(kind='decrease', delta=size, pre=size, post=0, full_close=True))
                    size = 0
                r = rows[-1]
                r.update(window_id='w', asset=asset, side=side, leg_id=leg, source_id=f's{seq}',
                         source_time_ms=ms, decision_time_ms=(ms // MIN + 1) * MIN, fill_eligible=True,
                         order_quality='native_transaction_log_order', pre_size_raw=str(r['pre']),
                         post_size_raw=str(r['post']))
                if r['kind'] == 'decrease':
                    r['fraction_numerator_raw'] = str(r['pre'] if r['full_close'] else r['delta'])
                    r['fraction_denominator_raw'] = str(r['pre'])
                seq += 1
                made += 1
            life += 1
            t = int(times[-1]) + gap
    rows.sort(key=lambda r: (r['decision_time_ms'], r['source_time_ms']))
    for i, r in enumerate(rows):
        r['source_sequence'] = i
    return rows
