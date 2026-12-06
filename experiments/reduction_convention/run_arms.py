"""Replay every arm under four conventions for applying a recorded partial reduction (development period only).

Conventions (they differ only for recorded decreases with full_close False; full closes and GMX
liquidations ('source_liquidation') close the whole leg under all four):
  fraction       the engine as it is (pretrade.fast_replay.Replay): a partial decrease closes its recorded
                 fraction fraction_numerator_raw / fraction_denominator_raw (= delta_size_raw / pre_size_raw,
                 checked exactly in check_data.py) of whatever the replay leg holds.
  notional       the task's convention, literally: a partial decrease closes its recorded USD size
                 delta_size_raw / 1e30 (= the notional field, checked exactly) of the leg's USD size, capped at
                 the whole leg. The leg's USD size is GMX's own unit: sizeInUsd is the entry-cost notional (it
                 accumulates each increase's sizeDeltaUsd and falls in proportion on a decrease), which in the
                 replay is |quantity| x average entry price. So the replay closes the token fraction
                 min(1, usd / (|q| * entry)). As traded this equals the recorded fraction (up to float
                 rounding) except on legs GMX already held when the episode started (carried-in legs, which the
                 replay starts from zero) and after increases the replay itself refused for initial margin, where
                 the recorded USD can exceed what the replay holds.
  notional_rc    replay-consistent notional: closes the USD amount (entry-cost notional) that the as-traded
                 replay of the same episode closed at this order (its recorded fraction times the as-traded
                 replay's leg), capped at the whole leg. If the as-traded replay never applied this order (it
                 had ended at an exchange forced exit, or held nothing on the leg), the recorded USD is used.
                 It equals `notional` wherever the replay's as-traded leg equals GMX's position; it differs on
                 legs GMX already held when the episode started (carried-in legs, which the replay starts from
                 zero) and after increases the replay itself refused for initial margin. It makes as_traded
                 identical to `fraction` by construction, so it isolates the refused-add effect.
  notional_mark  sensitivity: the recorded USD size read as market value at the fill price (Binance minute
                 open): the fraction min(1, usd / (|q| * price)). Not GMX's unit, so even as traded it differs.

Arms (policy functions copied from analysis/behaviour_share.py, rule_frontier.py and cppi.py,
with the same names as in the ready-made dev_policies table):
  as_traded                     no policy
  stop                          Policy(): flatten at the first mark at or below the line, then lock
  first_book                    no stop; only increases at the episode's first increase decision minute
  no_loss_adds                  no stop; refuse an increase into a held leg with negative unrealised return
  gross_1x                      no stop; each increase cut (continuous fraction) so gross <= 1 x declared capital
  stop+gross_1x                 the stop; the same cap on a grid of tenths (cppi.py's gross_1x)
  lock_2%                       no stop; refuse increases while equity < 98% of its running peak
  stop+cppi_gate+monitor γ=5%   the stop; closed-form CPPI gate and 120-minute monitor at gamma 5%
  stop+cppi_gate+monitor γ=1%   the same at gamma 1%

Episodes with no partial decrease cannot differ between conventions (the subclass only departs from the engine
inside a partial decrease); by default their other-convention rows are copied from the fraction rows
(copied=True). --no-skip replays them anyway (used in the smoke test to show the copy is exact).

Usage: python -B run_arms.py EPISODES_DIR OUT.parquet [--shards N] [--no-skip] [--workers 2]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse, glob, pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from scipy.special import ndtr

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import ASSETS, MINUTE, DRAWDOWN, Replay  # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy, GRID                           # noqa: E402

C = DATA_ROOT + '/cf'
KLINES = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
FUNDING = f'{C}/funding'
USD = 1e30
SNAP = 1e-12          # a convention fraction this close to 1 closes the whole leg
H = 120
CONVENTIONS = ('fraction', 'notional', 'notional_rc', 'notional_mark')


class ConventionReplay(Replay):
    """Replay with a choice of how a recorded partial decrease is applied, plus diagnostics.

    Diagnostics (all conventions; they only read state):
      partial_hits     partial decreases that found a held leg
      capped           of those, how many the convention turned into a whole-leg close (recorded fraction < 1)
      gap_usd          sum over partial hits of |convention fraction - recorded fraction| x leg mark value
      leg_vs_record    largest |leg USD size / recorded pre_size - 1| at a partial hit
      closed           {id(order): entry-cost USD closed} for every partial decrease applied (the reference
                       that notional_rc reads from the as-traded fraction replay)
    """

    def __init__(self, *a, convention='fraction', reference=None, **k):
        super().__init__(*a, **k)
        assert convention in CONVENTIONS
        assert convention != 'notional_rc' or reference is not None
        self.convention, self.reference = convention, reference
        self.closed = {}
        self.partial_hits = self.capped = 0
        self.gap_usd = self.leg_vs_record = 0.0

    def _instruction(self, r, k, t):
        if r['kind'] != 'decrease' or r.get('full_close'):
            return super()._instruction(r, k, t)
        recorded = float(r['fraction_numerator_raw']) / float(r['fraction_denominator_raw'])
        leg = self.legs.get(r['leg_id'])
        if leg is None or not leg[2]:
            return super()._instruction(r, k, t)      # nothing held: the engine records the leg and returns
        price = self.opens[k, ASSETS[r['asset']]]
        usd = int(r['delta_size_raw']) / USD
        pre = int(r['pre_size_raw']) / USD
        cost, mark = abs(leg[2]) * leg[3], abs(leg[2]) * price
        self.partial_hits += 1
        if pre > 0:
            self.leg_vs_record = max(self.leg_vs_record, abs(cost / pre - 1))
        if self.convention == 'fraction':
            self.closed[id(r)] = recorded * cost
            return super()._instruction(r, k, t)      # the engine, unchanged
        if self.convention == 'notional':
            fraction = usd / cost
        elif self.convention == 'notional_rc':
            fraction = self.reference.get(id(r), usd) / cost
        else:
            fraction = usd / mark
        if fraction >= 1 - SNAP:
            fraction = 1.0
            self.capped += recorded < 1 - SNAP
        self.gap_usd += abs(fraction - recorded) * mark
        if not fraction:
            return
        # The engine's reduction arithmetic with this fraction.
        quantity = leg[2] if fraction == 1.0 else leg[2] * fraction
        self.cash += quantity * (price - leg[3]) - abs(quantity) * price * self.rate
        leg[2] = 0.0 if fraction == 1.0 else leg[2] - quantity
        if not leg[2]:
            leg[3] = 0.0
        self._rebuild()


# ---------- prices and CPPI moments (cppi.py) ----------

_P = _COV = None


def _load(klines, funding, start, end):
    global _P, _COV
    _P = MinutePrices(klines, funding, start, end)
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


# ---------- rule policies (behaviour_share.py, rule_frontier.py, cppi.py) ----------

def gross_1x_tenths(replay, r, k, t, n):           # cppi.py
    gross = replay._value(replay.opens[k])[1]
    return float(np.floor(10 * np.clip((replay.capital - gross) / n, 0, 1)) / 10)


def gross_cap(m):                                    # rule_frontier.py
    def size(replay, r, k, t, n):
        gross = replay._value(replay.opens[k])[1]
        return float(np.clip((m * replay.capital - gross) / n, 0.0, 1.0))
    return size


def drawdown_lock(x):                                # rule_frontier.py
    def size(replay, r, k_, t, n):
        equity = replay._value(replay.opens[k_])[0]
        return 0.0 if equity < (1 - x) * max(replay.peak, equity) else 1.0
    return size


def no_loss_adds(replay, r, k, t, n):                # behaviour_share.py
    leg = replay.legs.get(r['leg_id'])
    if leg and leg[2]:
        price = replay.opens[k, ASSETS[r['asset']]]
        if leg[1] * (price / leg[3] - 1) < 0:
            return 0.0
    return 1.0


def arms(e):
    inc = [r['decision_time_ms'] for r in e['items'] if r.get('kind') == 'increase' and r.get('fill_eligible')]
    first_t = min(inc) if inc else None

    def first_book(replay, r, k, t, n):              # behaviour_share.py
        return 1.0 if r['decision_time_ms'] == first_t else 0.0

    yield 'as_traded', None
    yield 'stop', Policy()
    yield 'first_book', Policy(stop=False, size=first_book)
    yield 'no_loss_adds', Policy(stop=False, size=no_loss_adds)
    yield 'gross_1x', Policy(stop=False, size=gross_cap(1))
    yield 'stop+gross_1x', Policy(size=gross_1x_tenths)
    yield 'lock_2%', Policy(stop=False, size=drawdown_lock(0.02))
    for g in (0.05, 0.01):
        yield f'stop+cppi_gate+monitor γ={g:.0%}', Policy(size=cppi_gate(g), review=cppi_monitor(g))


def row(e, convention, arm, rep, partial, copied=False):
    s = rep.summary()
    return dict(account=e['account'], episode=e['episode'], convention=convention, policy=arm, capital=e['capital'],
                partial_decreases=partial, copied=copied,
                reached=s['first_breach_ms'] is not None, max_drawdown=s['max_drawdown'],
                final_equity=s['final_equity'], ret=s['final_equity'] / e['capital'] - 1,
                loss_usd=max(0.0, e['capital'] - s['final_equity']), exposure=s['exposure'],
                increases=s['increase_orders'], cut_orders=s['cut_orders'], cut_notional=s['cut_notional'],
                monitor_cut=s['monitor_cut'], stopped=s['stopped_ms'] is not None,
                forced=s['forced_exit_ms'] is not None, liquidations=s['liquidations'], rejections=s['rejections'],
                partial_hits=rep.partial_hits, capped=rep.capped, gap_usd=rep.gap_usd,
                leg_vs_record=rep.leg_vs_record)


def _shard(args):
    path, skip = args
    started = time.time()
    rows = []
    for e in pickle.load(open(path, 'rb')):
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        partial = sum(1 for r in e['items'] if r['kind'] == 'decrease' and not r.get('full_close') and r['fill_eligible'])
        fraction_rows, reference = {}, None
        for convention in CONVENTIONS:
            for arm, policy in arms(e):
                if convention != 'fraction' and skip and partial == 0:
                    rows.append(dict(fraction_rows[arm], convention=convention, copied=True))
                    continue
                rep = ConventionReplay(opens, closes, prior, e['start_ms'], e['capital'], convention=convention,
                                       reference=reference, **EXCHANGE).run(e['items'], funding, policy=policy)
                rows.append(row(e, convention, arm, rep, partial))
                if convention == 'fraction' and arm == 'as_traded':
                    reference = rep.closed
                if convention == 'fraction':
                    fraction_rows[arm] = rows[-1]
    return rows, path, time.time() - started


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('episodes'); ap.add_argument('out')
    ap.add_argument('--shards', type=int); ap.add_argument('--no-skip', action='store_true')
    ap.add_argument('--workers', type=int, default=2)
    a = ap.parse_args()
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    paths = sorted(glob.glob(a.episodes + '/episodes-*.pkl'))[:a.shards]
    # Largest shards first so the two workers finish together.
    import os
    paths.sort(key=lambda p: -os.path.getsize(p))
    t0 = time.time()
    out = []
    with ProcessPoolExecutor(a.workers, initializer=_load, initargs=(KLINES, FUNDING, to_ms('2024-06-29'), to_ms('2025-01-02'))) as pool:
        for i, (rows, path, sec) in enumerate(pool.map(_shard, [(p, not a.no_skip) for p in paths])):
            out += rows
            print(f'{i + 1}/{len(paths)} {path.rsplit("/", 1)[-1]} {sec:.0f}s elapsed {time.time() - t0:.0f}s', flush=True)
    pd.DataFrame(out).to_parquet(a.out)
    print('rows', len(out), 'minutes', round((time.time() - t0) / 60, 1))
