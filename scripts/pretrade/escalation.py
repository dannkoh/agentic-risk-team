"""The counterfactual effect of each risk-increasing order on its real episode.

Every development-period episode (the episodes-*.pkl that pretrade.system writes) is replayed as
traded, then once more for each risk-increasing order with only that order refused. The trader's
other orders are kept: later increases as recorded, reductions as their recorded fraction of whatever
is held. The order's effect is the difference between the two replays:

pnl        final equity with the order minus without it (USD); negative: the order lost money
drawdown   the episode's worst fall from its running peak (USD) with the order minus without it;
           positive: the order deepened the worst drawdown

Both are also given per dollar of the order's notional, so neither depends on the declared capital.
Each order is described by the state it was placed in, all known at that moment: whether its leg was
open, the leg's unrealised price return (adding to a winner or to a loser, and how deep), how many
earlier orders in the episode added to a loser, and the episode's PnL so far per dollar of its first
order. Outputs in --out: orders.parquet (one row per order) and summary.json / summary.md, where each
trader counts as at most TRADER_CAP orders per group and intervals resample whole traders.
"""
import argparse
import bisect
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import pickle

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from .fast_replay import ASSETS, MINUTE, Replay

EXCHANGE = dict(initial=0.01, maintenance=0.005)
MAX_ORDERS = 60          # orders refused one at a time per episode; longer episodes are sampled
TRADER_CAP = 10          # orders per trader and group at full weight in the summary
LOSS_EDGES = (0.0, -0.01, -0.03, -0.10)


class MinutePrices:
    """Binance minute opens and closes for BTC and ETH between two times, and funding settlements."""

    def __init__(self, klines, funding, start_ms, end_ms):
        frames = []
        bounds = [pd.Timestamp(ms, unit='ms', tz='UTC') for ms in (start_ms, end_ms)]
        for path in klines:
            table = pq.read_table(path, columns=['open_time', 'open', 'close'],
                                  filters=[('open_time', '>=', bounds[0]), ('open_time', '<', bounds[1])])
            # open_time is a UTC millisecond timestamp; compare it as integer milliseconds.
            table = table.set_column(0, 'open_time', table.column('open_time').cast(pa.int64()))
            frames.append(table.to_pandas().sort_values('open_time').reset_index(drop=True))
        times = frames[0]['open_time'].to_numpy(np.int64)
        if not all(np.array_equal(times, f['open_time'].to_numpy(np.int64)) for f in frames):
            raise ValueError('BTC and ETH minutes differ')
        if (np.diff(times) != MINUTE).any():
            raise ValueError('minute candles are not contiguous')
        self.first_ms = int(times[0])
        self.opens = np.column_stack([f['open'].to_numpy(np.float64) for f in frames])
        self.closes = np.column_stack([f['close'].to_numpy(np.float64) for f in frames])
        table = ds.dataset(funding, format='parquet', partitioning='hive').to_table(
            columns=['symbol', 'settlement_time_ms', 'funding_rate_raw'])
        rates = table.to_pandas()
        rates = rates[rates['symbol'].isin(['BTCUSDT', 'ETHUSDT'])].drop_duplicates(['symbol', 'settlement_time_ms'])
        rates = rates.sort_values('settlement_time_ms')
        # Settlements off the minute boundary move to the boundary that starts their minute, as in the replay.
        self.funding_ms = (rates['settlement_time_ms'].to_numpy(np.int64) // MINUTE) * MINUTE
        self.funding = [dict(time_ms=int(t), asset=s.removesuffix('USDT'), rate=str(r)) for t, s, r in
                        zip(self.funding_ms, rates['symbol'], rates['funding_rate_raw'])]

    def window(self, start_ms, end_ms):
        i0 = (start_ms - self.first_ms) // MINUTE
        i1 = min((end_ms - self.first_ms) // MINUTE, len(self.opens))
        prior = self.closes[i0 - 1] if i0 > 0 else self.opens[0]
        lo, hi = bisect.bisect_left(self.funding_ms, start_ms), bisect.bisect_left(self.funding_ms, end_ms)
        return self.opens[i0:i1], self.closes[i0:i1], prior, self.funding[lo:hi]


class Traced(Replay):
    """The replay with the worst fall from the running peak in USD, and, if asked, each order's state."""

    def __init__(self, *args, trace=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.trace, self.orders, self.worst = trace, [], 0.0

    def _observe(self, times_ms, equity, gross):
        peaks = np.maximum.accumulate(np.maximum(equity, self.peak))
        self.worst = max(self.worst, float((peaks - equity).max()))
        super()._observe(times_ms, equity, gross)

    def _instruction(self, r, k, t):
        if not (self.trace and r['kind'] == 'increase'):
            return super()._instruction(r, k, t)
        leg = self.legs.get(r['leg_id'])
        price = self.opens[k, ASSETS[r['asset']]]
        held = bool(leg and leg[2])
        state = dict(index=r['_index'], time_ms=t, asset=r['asset'], notional=float(r['notional']), leg_open=held,
                     leg_return=leg[1] * (price / leg[3] - 1) if held else np.nan,
                     pnl_so_far=self._value(self.opens[k])[0] - self.capital)
        filled = len(self.states)
        super()._instruction(r, k, t)
        if len(self.states) > filled:  # the exchange accepted it
            self.orders.append(state)


def replay(prices, episode, items, trace=False):
    opens, closes, prior, funding = prices.window(episode['start_ms'], episode['end_ms'])
    return Traced(opens, closes, prior, episode['start_ms'], episode['capital'], trace=trace, **EXCHANGE).run(items, funding)


def episode_effects(prices, episode, rng):
    """One row per risk-increasing order the as-traded replay accepted (at most MAX_ORDERS, sampled)."""
    items = [dict(r, _index=i) for i, r in enumerate(episode['items'])]
    base = replay(prices, episode, items, trace=True)
    orders = list(base.orders)
    sampled = len(orders) > MAX_ORDERS
    if sampled:
        orders = [orders[i] for i in sorted(rng.choice(len(orders), MAX_ORDERS, replace=False))]
    first = next((o['notional'] for o in base.orders), np.nan)
    loss_adds, rows = 0, []
    for o in base.orders:
        o['earlier_loss_adds'] = loss_adds
        loss_adds += bool(o['leg_open'] and o['leg_return'] < 0)
    for o in orders:
        without = replay(prices, episode, [r for r in items if r['_index'] != o['index']])
        rows.append(dict(account=episode['account'], episode=episode['episode'], sampled=sampled,
                         minutes_in=(o['time_ms'] - episode['start_ms']) // MINUTE, first_order=first,
                         pnl_so_far_per_first=o['pnl_so_far'] / first,
                         pnl=base.equity - without.equity, drawdown=base.worst - without.worst,
                         forced_with=base.forced_exit_ms is not None, forced_without=without.forced_exit_ms is not None,
                         **{k: v for k, v in o.items() if k != 'pnl_so_far'}))
    return rows


_PRICES = None


def _shard(args):
    path, seed = args
    with open(path, 'rb') as f:
        episodes = pickle.load(f)
    rng = np.random.default_rng(seed)
    rows = []
    for e in episodes:
        rows += episode_effects(_PRICES, e, rng)
    return rows


def _load(klines, funding, start_ms, end_ms):
    global _PRICES
    _PRICES = MinutePrices(klines, funding, start_ms, end_ms)


def group_of(frame):
    """New leg, into a winner, or into a loser by the depth of the leg's unrealised price return."""
    labels = np.full(len(frame), 'new leg', dtype=object)
    r = frame['leg_return'].to_numpy()
    open_ = frame['leg_open'].to_numpy()
    labels[open_ & (r > 0)] = 'into a winner'
    edges = LOSS_EDGES + (-np.inf,)
    for upper, lower in zip(edges[:-1], edges[1:]):
        name = f'into a loser, {-upper:.0%} to {-lower:.0%}' if np.isfinite(lower) else f'into a loser, beyond {-upper:.0%}'
        labels[open_ & (r <= upper) & (r > lower)] = name
    return labels


def summarize(orders, cap=TRADER_CAP, draws=200, seed=0):
    """Per group: orders, traders, share that lost money, mean and median PnL per dollar added, share that
    deepened the worst drawdown by more than 0.1% of the order and the mean deepening per dollar; each
    trader at most cap orders per group."""
    o = orders.assign(group=group_of(orders), per_dollar=orders['pnl'] / orders['notional'],
                      dd_per_dollar=orders['drawdown'] / orders['notional'])
    rng = np.random.default_rng(seed)
    rows = []
    for name, g in o.groupby('group', sort=False):
        accounts, code = np.unique(g['account'].to_numpy(), return_inverse=True)
        w = np.minimum(1.0, cap / np.bincount(code))[code]
        # Deeper means by more than twice the order's own commission, which any order adds at a trough.
        lost, per, deeper, dd = ((g['pnl'] < 0).to_numpy(float), g['per_dollar'].to_numpy(),
                                 (g['dd_per_dollar'] > 0.001).to_numpy(float), g['dd_per_dollar'].to_numpy())
        boot = np.stack([np.bincount(rng.integers(0, len(accounts), len(accounts)), minlength=len(accounts))
                         for _ in range(draws)])[:, code] * w
        mean = lambda x, ws: ws @ x / ws.sum(axis=-1)
        rows.append(dict(group=name, orders=len(g), traders=len(accounts),
                         lost=float(mean(lost, w)), lost_95ci=np.percentile(mean(lost, boot), [2.5, 97.5]).tolist(),
                         per_dollar=float(mean(per, w)),
                         per_dollar_95ci=np.percentile(mean(per, boot), [2.5, 97.5]).tolist(),
                         per_dollar_median=float(np.median(per)), deeper=float(mean(deeper, w)),
                         dd_per_dollar=float(mean(dd, w))))
    order = ['new leg', 'into a winner'] + [n for n in sorted({r['group'] for r in rows}) if n.startswith('into a loser')]
    return sorted(rows, key=lambda r: order.index(r['group']) if r['group'] in order else len(order))


def table(rows):
    lines = ['| Order | Orders | Traders | Lost money [95% CI] | Mean PnL per $ added [95% CI] | Median per $ | '
             'Deepened worst drawdown | Drawdown added per $ |', '|---|---|---|---|---|---|---|---|']
    for r in rows:
        lines.append(f"| {r['group']} | {r['orders']:,} | {r['traders']:,} | {r['lost']:.1%} "
                     f"[{r['lost_95ci'][0]:.1%}, {r['lost_95ci'][1]:.1%}] | {r['per_dollar']:+.2%} "
                     f"[{r['per_dollar_95ci'][0]:+.2%}, {r['per_dollar_95ci'][1]:+.2%}] | {r['per_dollar_median']:+.2%} | "
                     f"{r['deeper']:.1%} | {r['dd_per_dollar']:.2%} |")
    return '\n'.join(lines) + '\n'


def run(episodes, klines, funding, out, *, workers, start_ms, end_ms, seed=20261022):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    paths = sorted(Path(episodes).glob('episodes-*.pkl'))
    with ProcessPoolExecutor(max_workers=workers, initializer=_load, initargs=(klines, funding, start_ms, end_ms)) as pool:
        rows = [r for part in pool.map(_shard, [(str(p), seed + i) for i, p in enumerate(paths)]) for r in part]
    orders = pd.DataFrame(rows)
    orders.to_parquet(out / 'orders.parquet')
    summary = summarize(orders)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, default=float))
    (out / 'summary.md').write_text(table(summary))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--episodes', required=True, help="Folder with pretrade.system's episodes-*.pkl.")
    parser.add_argument('--klines', nargs=2, required=True, help='BTCUSDT and ETHUSDT 1-minute kline parquet files.')
    parser.add_argument('--funding', required=True, help='Binance funding tables (hive-partitioned parquet).')
    parser.add_argument('--out', required=True)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--start', default='2024-06-30', help='First minute of prices to load (UTC date).')
    parser.add_argument('--end', default='2025-01-02', help='End of prices to load (UTC date).')
    args = parser.parse_args()
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    run(args.episodes, args.klines, args.funding, args.out, workers=args.workers,
        start_ms=to_ms(args.start), end_ms=to_ms(args.end))
    print((Path(args.out) / 'summary.md').read_text())


if __name__ == '__main__':
    # Run the imported module, so worker processes find _shard and _load under pretrade.escalation.
    from pretrade.escalation import main
    main()
