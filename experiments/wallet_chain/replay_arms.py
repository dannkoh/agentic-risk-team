"""Replay every development episode under the per-episode and chained arms the wallet chain needs.

Arms replayed here (one row per episode and arm), all but as_traded with the stop and lock:
  as_traded        no control (policy None), as in the system ladder
  stop             the stop and lock with the recorded declared capital (Policy())
  cap_loss         (c) the declared capital of an episode may not rise above the capital of the trader's previous
                   development episode under this same arm when that episode reached the line or ended with a
                   USD loss (final equity below its capital). The cap chains: the previous episode's capital is
                   its capped capital, and its outcome is its capped replay (line and caps move with the capital).
  cap_reach        (c') the same, but the cap applies only after an episode that reached the line (sensitivity)
  cap_loss_cool7d  (c) and the 7-day cool-off of (d) together: an episode that starts within 7 days after the
                   recorded end of an admitted episode that blew up (reached the capped line, or a recorded GMX
                   liquidation replayed on a held leg) is refused whole; the cap looks at the last admitted episode
  event_cool_{24h,72h,7d}
                   (extension) a cool-off timed from the blow-up event instead of the episode end: after the stop
                   fires (first breach) or a recorded GMX liquidation is replayed on a held leg at time t, every
                   increase before t + X is refused, in the rest of this episode and in later episodes
                   (an engine subclass, EventCool)

Arms that block whole episodes on the recorded-capital stop replay (the spec's cool-offs, the 30-day wallet loss
budget) need no replay: an admitted episode replays exactly as under `stop` (each episode is its own account) and
a blocked one holds nothing. They are built from the `stop` rows in chain.py.

Each trader's episodes are all in one shard (checked in meta.py), so every chain runs inside one worker.
Rows carry the integer trader id (ids.py), not the wallet address.
Usage: replay_arms.py OUT.parquet [N_SHARDS]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import Replay                            # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy                                 # noqa: E402
from ids import trader_ids                                          # noqa: E402

C = DATA_ROOT + '/cf'
HOUR = 3_600_000
DAY = 24 * HOUR
_P = _IDS = None


def _load(*a):
    global _P, _IDS
    _P = MinutePrices(*a)
    _IDS = trader_ids()


class EventCool(Replay):
    """The replay with a cool-off timed from blow-up events: increases before cool_until are refused (and counted
    as cut); a recorded GMX liquidation replayed on a held leg at t extends cool_until to t + hold_ms. The stop's
    breach is carried to the next episode by the caller (the lock already covers the rest of this one)."""

    def __init__(self, *args, hold_ms, cool_until, **kwargs):
        super().__init__(*args, **kwargs)
        self.hold_ms, self.cool_until = hold_ms, cool_until

    def _instruction(self, r, k, t):
        if r['kind'] == 'increase' and self.stopped_ms is None and t < self.cool_until:
            notional = float(r['notional'])
            self.increases += 1
            self._cut(notional, notional)
            return
        before = self.liquidations
        super()._instruction(r, k, t)
        if self.liquidations > before:
            self.cool_until = max(self.cool_until, t + self.hold_ms)


def window(e):
    return _P.window(e['start_ms'], e['end_ms'])


def replay(e, capital, policy):
    opens, closes, prior, funding = window(e)
    return Replay(opens, closes, prior, e['start_ms'], capital, **EXCHANGE).run(e['items'], funding, policy=policy).summary()


def row(e, arm, capital, s, blocked=False):
    return dict(trader=_IDS[e['account']], episode=e['episode'], start_ms=e['start_ms'], end_ms=e['end_ms'], arm=arm,
                recorded_capital=e['capital'], capital=capital, blocked=blocked, reached=s['first_breach_ms'] is not None,
                first_breach_ms=s['first_breach_ms'], max_drawdown=s['max_drawdown'],
                final_equity=s['final_equity'], pnl=s['final_equity'] - capital,
                liquidations=s['liquidations'], stopped=s['stopped_ms'] is not None,
                forced=s['forced_exit_ms'] is not None, increases=s['increase_orders'], cut_orders=s['cut_orders'],
                refused=s['refused'], rejections=s['rejections'], filled=s['filled_increases'],
                exposure=s['exposure'], peak_gross=s['peak_gross'])


def _shard(path):
    started = time.time()
    by_account = {}
    for e in pickle.load(open(path, 'rb')):
        by_account.setdefault(e['account'], []).append(e)
    rows = []
    for account, eps in by_account.items():
        eps.sort(key=lambda e: (e['start_ms'], e['episode']))
        prev = {'cap_loss': None, 'cap_reach': None, 'cap_loss_cool7d': None}
        last_trigger_end = None                       # cap_loss_cool7d
        cool_until = {h: -1 for h in (24, 72, 168)}   # event cool-offs
        for e in eps:
            a = row(e, 'as_traded', e['capital'], replay(e, e['capital'], None))
            b = row(e, 'stop', e['capital'], replay(e, e['capital'], Policy()))
            rows += [a, b]
            for arm in ('cap_loss', 'cap_reach', 'cap_loss_cool7d'):
                if arm == 'cap_loss_cool7d' and last_trigger_end is not None and e['start_ms'] - last_trigger_end <= 7 * DAY:
                    rows.append(dict(b, arm=arm, blocked=True))
                    continue
                p = prev[arm]
                capital = e['capital']
                if p is not None and (p['reached'] or (arm != 'cap_reach' and p['pnl'] < 0)):
                    capital = min(capital, p['capital'])
                r = row(e, arm, capital, replay(e, capital, Policy())) if capital < e['capital'] else dict(b, arm=arm)
                rows.append(r)
                prev[arm] = r
                if arm == 'cap_loss_cool7d' and (r['reached'] or r['liquidations'] > 0):
                    last_trigger_end = e['end_ms']
            for h in cool_until:
                opens, closes, prior, funding = window(e)
                rp = EventCool(opens, closes, prior, e['start_ms'], e['capital'], hold_ms=h * HOUR,
                               cool_until=cool_until[h], **EXCHANGE).run(e['items'], funding, policy=Policy())
                s = rp.summary()
                r = row(e, f'event_cool_{h}h', e['capital'], s)
                r['blocked'] = s['increase_orders'] > 0 and s['filled_increases'] == 0 and s['cut_orders'] == s['increase_orders']
                rows.append(r)
                carry = rp.cool_until
                if s['first_breach_ms'] is not None:
                    carry = max(carry, s['first_breach_ms'] + h * HOUR)
                cool_until[h] = carry
    return rows, path, round(time.time() - started, 1)


if __name__ == '__main__':
    out = sys.argv[1]
    paths = sorted(glob.glob(C + '/episodes/episodes-*.pkl'))
    if len(sys.argv) > 2:
        paths = paths[:int(sys.argv[2])]
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    kl = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
    trader_ids()  # build the id cache once before the workers start
    rows, t0 = [], time.time()
    with ProcessPoolExecutor(2, initializer=_load, initargs=(kl, f'{C}/funding', to_ms('2024-06-29'), to_ms('2025-01-02'))) as pool:
        for part, path, sec in pool.map(_shard, paths):
            rows += part
            print(f'{path.split("/")[-1]} {len(part)} rows {sec}s (elapsed {time.time() - t0:.0f}s)', flush=True)
    pd.DataFrame(rows).to_parquet(out)
    print('rows', len(rows))
