"""Float64 replay of one episode with the accounting rules of gmx.engine and gmx.replay.

At each minute boundary the order is the same as replay.py: funding settlements
(valued at the completed candle's close), then the mark at the minute open with a
maintenance check, then the minute's instructions in source order, each followed
by a maintenance check. Between events the book is constant, so equity is affine
in the two price paths and every minute is marked at once with array arithmetic.

Besides the equity path statistics, the replay records the account state just
before every accepted risk-increasing fill: equity after the decision minute's
mark, the running peak including that mark, and the net BTC/ETH notionals after
the fill. tests/test_pretrade_accounts.py checks it against the Decimal engine.

The summary also gives the breach capital: the largest starting capital at which
the same fills would still breach the line. Profit and loss do not depend on the
capital, so this is exact while the exchange refuses no order and closes no account.
"""
import numpy as np

MINUTE = 60_000
ASSETS = {'BTC': 0, 'ETH': 1}
DRAWDOWN = 0.10


class Replay:
    """One account episode on a shared-margin account with starting capital ``capital``.

    opens and closes: (n, 2) minute candles for BTC and ETH, row i opening at start + i minutes.
    prior_close: (2,) close of the minute before start, used to value a settlement at start.
    """

    def __init__(self, opens, closes, prior_close, start, capital, initial, maintenance, rate=5e-4):
        self.opens, self.closes, self.prior_close = opens, closes, prior_close
        self.start, self.n = start, len(opens)
        self.cash = self.capital = float(capital)
        self.initial, self.maintenance, self.rate = initial, maintenance, rate
        self.legs = {}  # leg_id -> [asset, side, quantity, entry]
        self.quantity = np.zeros(2)
        self.long, self.short = np.zeros(2), np.zeros(2)
        self.entry_cost = 0.0
        self.peak = self.capital
        self.max_drawdown = 0.0
        # Largest (1 - DRAWDOWN) * peak - equity over the marks; a breach once it reaches zero.
        self.worst_gap = -DRAWDOWN * self.capital
        self.first_breach_ms = self.forced_exit_ms = None
        self.rejections = self.liquidations = self.underwater_adds = 0
        self.peak_gross = 0.0
        self.states = []

    # Book aggregates, rebuilt after every fill.
    def _rebuild(self):
        self.quantity[:] = 0.0
        self.long[:] = 0.0
        self.short[:] = 0.0
        self.entry_cost = 0.0
        for asset, side, quantity, entry in self.legs.values():
            self.quantity[asset] += quantity
            self.entry_cost += quantity * entry
            (self.long if side > 0 else self.short)[asset] += abs(quantity)

    def held(self):
        return bool(self.long.any() or self.short.any())

    def _value(self, prices):
        equity = self.cash - self.entry_cost + prices @ self.quantity
        gross = prices @ (self.long + self.short)
        return equity, gross

    def _observe(self, times_ms, equity, gross):
        """Fold observations into the running peak, drawdown and first breach."""
        peaks = np.maximum.accumulate(np.maximum(equity, self.peak))
        drawdown = 1.0 - equity / peaks
        self.max_drawdown = max(self.max_drawdown, float(drawdown.max()))
        self.worst_gap = max(self.worst_gap, float(((1 - DRAWDOWN) * peaks - equity).max()))
        if self.first_breach_ms is None:
            hit = np.flatnonzero(equity <= (1 - DRAWDOWN) * peaks)
            if hit.size:
                self.first_breach_ms = int(times_ms[hit[0]])
        self.peak = float(peaks[-1])
        self.peak_gross = max(self.peak_gross, float(gross.max()))

    def _close_all(self, prices, time_ms):
        for leg in self.legs.values():
            asset, _, quantity, entry = leg
            if quantity:
                self.cash += quantity * (prices[asset] - entry) - abs(quantity) * prices[asset] * self.rate
                leg[2] = leg[3] = 0.0
        self._rebuild()
        if self.forced_exit_ms is None:
            self.forced_exit_ms = time_ms

    def _maintenance(self, prices, time_ms):
        """Forced exit of every leg at the last marked prices when equity is at or below maintenance."""
        equity, gross = self._value(prices)
        if gross > 0 and equity <= self.maintenance * gross:
            self._close_all(prices, time_ms)
            return True
        return False

    def _segment(self, i0, i1):
        """Mark minutes i0..i1-1, which contain no events; stop at a maintenance breach."""
        if i1 <= i0 or not self.held():
            return i1
        prices = self.opens[i0:i1]
        equity = self.cash - self.entry_cost + prices @ self.quantity
        gross = prices @ (self.long + self.short)
        times = self.start + np.arange(i0, i1) * MINUTE
        hit = np.flatnonzero(equity <= self.maintenance * gross)
        if hit.size:
            j = int(hit[0])
            if j:
                self._observe(times[:j], equity[:j], gross[:j])
            self._close_all(self.opens[i0 + j], int(times[j]))
            equity_j, gross_j = self._value(self.opens[i0 + j])
            self._observe(times[j:j + 1], np.array([equity_j]), np.array([gross_j]))
            return i0 + j + 1
        self._observe(times, equity, gross)
        return i1

    def run(self, instructions, funding, stop_at_forced_exit=True):
        """instructions: dicts in source order with decision_time_ms, fill_eligible, leg_id, asset,
        side, kind and notional (increase) or fraction_numerator_raw/denominator_raw (reductions).
        funding: dicts with time_ms, asset and rate."""
        by_time, settle = {}, {}
        for r in instructions:
            if r['fill_eligible']:
                by_time.setdefault(r['decision_time_ms'], []).append(r)
        for f in funding:
            settle.setdefault(f['time_ms'], []).append(f)
        end = self.start + self.n * MINUTE
        times = sorted(t for t in set(by_time) | set(settle) if self.start <= t < end)
        i = 0
        for t in times:
            k = (t - self.start) // MINUTE
            i = self._segment(i, k)
            if stop_at_forced_exit and self.forced_exit_ms is not None:
                return self
            if i > k:
                continue
            if t in settle:
                # Valued at the completed candle's close; the check uses the last marked prices.
                completed = self.closes[k - 1] if k else self.prior_close
                for f in settle[t]:
                    asset = ASSETS[f['asset']]
                    for leg in self.legs.values():
                        if leg[0] == asset and leg[2]:
                            self.cash -= leg[2] * completed[asset] * float(f['rate'])
                if self._maintenance(self.opens[k - 1] if k else self.opens[0], t) and stop_at_forced_exit:
                    return self
            prices = self.opens[k]
            if self._maintenance(prices, t) and stop_at_forced_exit:
                return self
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            for r in by_time.get(t, []):
                self._instruction(r, k, t)
                if self._maintenance(prices, t) and stop_at_forced_exit:
                    return self
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            i = k + 1
        self._segment(i, self.n)
        return self

    def _instruction(self, r, k, t):
        asset, side = ASSETS[r['asset']], int(r['side'])
        price = self.opens[k, asset]
        leg = self.legs.setdefault(r['leg_id'], [asset, side, 0.0, 0.0])
        if r['kind'] == 'increase':
            notional = float(r['notional'])
            fee = notional * self.rate
            equity, gross = self._value(self.opens[k])
            if equity - fee < self.initial * (gross + notional):
                self.rejections += 1
                return
            peak = max(self.peak, equity)
            if equity <= (1 - DRAWDOWN) * peak:
                self.underwater_adds += 1
            delta = side * notional / price
            leg[3] = (abs(leg[2]) * leg[3] + notional) / abs(leg[2] + delta)
            leg[2] += delta
            self.cash -= fee
            self._rebuild()
            net = self.quantity * self.opens[k]
            self.states.append(dict(time_ms=t, source_id=r.get('source_id'), asset=r['asset'],
                                    notional=notional, commission=fee, equity_before=equity,
                                    peak_before=peak, net_btc=float(net[0]), net_eth=float(net[1])))
        else:
            if not leg[2]:
                return
            self.liquidations += r['kind'] == 'source_liquidation'
            if r['kind'] == 'source_liquidation' or r.get('full_close'):
                fraction = 1.0
            else:
                fraction = float(r['fraction_numerator_raw']) / float(r['fraction_denominator_raw'])
            if not fraction:
                return
            quantity = leg[2] if fraction == 1.0 else leg[2] * fraction
            self.cash += quantity * (price - leg[3]) - abs(quantity) * price * self.rate
            leg[2] = 0.0 if fraction == 1.0 else leg[2] - quantity
            if not leg[2]:
                leg[3] = 0.0
            self._rebuild()

    def summary(self):
        """liquidations: GMX liquidations replayed as closes; underwater_adds: accepted risk-increasing
        orders placed while the account was already at or past the line."""
        return dict(capital=self.capital, peak_equity=self.peak, max_drawdown=self.max_drawdown,
                    first_breach_ms=self.first_breach_ms, forced_exit_ms=self.forced_exit_ms,
                    breach_capital=self.capital + self.worst_gap / DRAWDOWN, rejections=self.rejections,
                    liquidations=self.liquidations, underwater_adds=self.underwater_adds,
                    peak_gross=self.peak_gross, filled_increases=len(self.states))
