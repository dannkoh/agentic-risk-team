"""Engine variants for the lock-versus-restart and review-cadence experiment (development period only).

Tracked(Replay) is pretrade.fast_replay.Replay with two additions and nothing else changed:

1. Per-minute records. For every minute k of the episode window it stores
     g[k]  gross notional of the book held through minute k, marked at the minute open (exactly the
           quantity the engine adds to `exposure` for that minute, so g.sum() == exposure);
     e[k]  equity at the minute's last mark (after the minute's orders), and
     pk[k] the engine's running peak after that mark (only when full=True; used for the as-traded account).
   Minutes after an early return at an exchange forced exit keep g = 0 and e = NaN.

2. Stop variants (`cooloff`):
     None  LOCK: the engine's own stop. Flatten at the first minute mark at or below 0.9 x running peak,
           then no new risk until the episode's end. Nothing is overridden; the base engine runs as is.
     0     RESTART: flatten the same way; the running peak used by the line is reset to the equity right
           after the flatten (after its fees), the line re-arms and new risk is admitted at once (even in
           the same minute).
     m>0   COOLOFF_m: flatten; no new risk for m minutes (every increase arriving before stop + m minutes
           is cut); then the line is re-armed from the equity at the stop (the book is flat in between,
           so equity cannot change), as in RESTART.
   Under every variant the overall running peak (never reset) is tracked separately, so the depth past
   the ORIGINAL line and the maximum drawdown from the overall running peak are measured identically.

run() and _segment() are copies of the base methods with recording added. The one behavioural difference
is an exact no-op skip: a review time with no orders or settlement while the book is flat is not visited
(the base visits it and changes nothing). validate_against_base() in run_arms.py checks every summary
field against the unmodified engine for the as-traded account, the LOCK stop and a CPPI gate+monitor rung.

CPPI policies are copied from analysis/cppi.py with the horizon H made a parameter and an exact
fast path in the monitor (when the full book already passes, the grid is not evaluated; same arithmetic).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import sys

import numpy as np
from scipy.special import ndtr

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.fast_replay import ASSETS, MINUTE, DRAWDOWN, Replay  # noqa: E402
from pretrade.system import GRID                                   # noqa: E402


class Tracked(Replay):
    def __init__(self, *args, cooloff=None, full=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.cooloff, self.full = cooloff, full
        self.g = np.zeros(self.n)
        self.e = np.full(self.n, np.nan)
        self.pk = np.full(self.n, np.nan) if full else None
        # Overall (never reset) running peak; only needed when the line can re-arm.
        self.peak_all, self.max_dd_all, self.first_breach_all = self.capital, 0.0, None
        self.stops, self.first_stop_ms, self.cool_until = 0, None, None
        self.lock_cuts, self.lock_cut_notional = 0, 0.0      # increases cut because the account was stopped
        self.cut_log = []                                     # (minute, removed notional) of every cut
        self._k = 0

    # ----- overall running peak (only differs from the engine's peak when the line re-arms) -----
    def _observe(self, times_ms, equity, gross):
        if len(equity) == 1:
            # Scalar path for a single mark: the same IEEE operations as the base method's array path,
            # so every field is bitwise identical (checked against the base engine in run_arms.py).
            e, g = float(equity[0]), float(gross[0])
            if self.cooloff is not None:
                peak_all = e if e > self.peak_all else self.peak_all
                dd = 1.0 - e / peak_all
                if dd > self.max_dd_all:
                    self.max_dd_all = dd
                if self.first_breach_all is None and e <= (1 - DRAWDOWN) * peak_all:
                    self.first_breach_all = int(times_ms[0])
                self.peak_all = peak_all
            peak = e if e > self.peak else self.peak
            dd = 1.0 - e / peak
            if dd > self.max_drawdown:
                self.max_drawdown = dd
            gap = (1 - DRAWDOWN) * peak - e
            if gap > self.worst_gap:
                self.worst_gap = gap
            self.equity = e
            if self.first_breach_ms is None and e <= (1 - DRAWDOWN) * peak:
                self.first_breach_ms = int(times_ms[0])
            self.peak = peak
            if g > self.peak_gross:
                self.peak_gross = g
            return
        if self.cooloff is not None:
            peaks = np.maximum.accumulate(np.maximum(equity, self.peak_all))
            self.max_dd_all = max(self.max_dd_all, float((1.0 - equity / peaks).max()))
            if self.first_breach_all is None:
                hit = np.flatnonzero(equity <= (1 - DRAWDOWN) * peaks)
                if hit.size:
                    self.first_breach_all = int(times_ms[hit[0]])
            self.peak_all = float(peaks[-1])
        super()._observe(times_ms, equity, gross)

    # ----- stop variants -----
    def _flatten(self, prices, time_ms):
        super()._flatten(prices, time_ms)
        self.stops += 1
        if self.first_stop_ms is None:
            self.first_stop_ms = time_ms
        if self.cooloff is None:
            return                                   # LOCK: the base engine's behaviour
        self.peak = self.equity                      # the line re-arms from the equity at the stop
        if self.cooloff == 0:
            self.stopped_ms = None                   # RESTART: new risk admitted at once
        else:
            self.cool_until = time_ms + self.cooloff * MINUTE

    def _rearm(self, t):
        if self.cool_until is not None and t >= self.cool_until:
            self.stopped_ms, self.cool_until = None, None

    def _instruction(self, r, k, t):
        self._rearm(t)
        self._k = k
        if r['kind'] == 'increase' and self.stopped_ms is not None:
            self.lock_cuts += 1
            self.lock_cut_notional += float(r['notional'])
        super()._instruction(r, k, t)

    def _review(self, k, t):
        self._rearm(t)
        super()._review(k, t)

    def _cut(self, requested, removed):
        self.cut_log.append((self._k, removed))
        super()._cut(requested, removed)

    # ----- recording -----
    def _record(self, i0, equity, gross, peak_before):
        j = len(equity)
        if not j:
            return
        self.g[i0:i0 + j] = gross
        self.e[i0:i0 + j] = equity
        if self.full:
            self.pk[i0:i0 + j] = np.maximum.accumulate(np.maximum(equity, peak_before))

    def _point(self, k, gross):
        self.g[k] = gross
        self.e[k] = self.equity
        if self.full:
            self.pk[k] = self.peak

    def _segment(self, i0, i1):
        if i1 <= i0:
            return i1
        if not self.held():
            self.e[i0:i1] = self.equity
            if self.full:
                self.pk[i0:i1] = self.peak
            return i1
        prices = self.opens[i0:i1]
        equity = self.cash - self.entry_cost + prices @ self.quantity
        gross = prices @ (self.long + self.short)
        times = self.start + np.arange(i0, i1) * MINUTE
        hit = np.flatnonzero(equity <= self.maintenance * gross)
        if self._stopping():
            last = int(hit[0]) + 1 if hit.size else len(times)
            peaks = np.maximum.accumulate(np.maximum(equity[:last], self.peak))
            line = np.flatnonzero(equity[:last] <= (1 - DRAWDOWN) * peaks)
            if line.size:
                j = int(line[0])
                self._record(i0, equity[:j], gross[:j], self.peak)
                self._observe(times[:j + 1], equity[:j + 1], gross[:j + 1])
                self.exposure += float(gross[:j].sum())
                self._flatten(self.opens[i0 + j], int(times[j]))
                self._point(i0 + j, 0.0)
                return i0 + j + 1
        if hit.size:
            j = int(hit[0])
            self._record(i0, equity[:j], gross[:j], self.peak)
            if j:
                self._observe(times[:j], equity[:j], gross[:j])
            self.exposure += float(gross[:j].sum())
            self._close_all(self.opens[i0 + j], int(times[j]))
            equity_j, gross_j = self._value(self.opens[i0 + j])
            self._observe(times[j:j + 1], np.array([equity_j]), np.array([gross_j]))
            self._point(i0 + j, 0.0)
            return i0 + j + 1
        self._record(i0, equity, gross, self.peak)
        self._observe(times, equity, gross)
        self.exposure += float(gross.sum())
        return i1

    def run(self, instructions, funding, stop_at_forced_exit=True, policy=None):
        self.policy = policy
        by_time, settle = {}, {}
        for r in instructions:
            if r['fill_eligible']:
                by_time.setdefault(r['decision_time_ms'], []).append(r)
        for f in funding:
            settle.setdefault(f['time_ms'], []).append(f)
        end = self.start + self.n * MINUTE
        reviews = set()
        if policy is not None and policy.review is not None:
            reviews = set(range(self.start + policy.review_minutes * MINUTE, end, policy.review_minutes * MINUTE))
        times = sorted(t for t in set(by_time) | set(settle) | reviews if self.start <= t < end)
        i = 0
        for t in times:
            k = (t - self.start) // MINUTE
            if t not in by_time and t not in settle and not self.held():
                continue                       # a review of a flat book: the base visits it and changes nothing
            i = self._segment(i, k)
            if stop_at_forced_exit and self.forced_exit_ms is not None:
                return self
            if i > k:
                continue
            if t in settle:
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
            self._check_line(prices, t)
            if t in reviews:
                self._review(k, t)
            for r in by_time.get(t, []):
                self._instruction(r, k, t)
                if self._maintenance(prices, t) and stop_at_forced_exit:
                    return self
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            self._check_line(prices, t)
            held = self._value(prices)[1]
            self.exposure += held  # the book held through this minute
            self._point(k, held)
            i = k + 1
        self._segment(i, self.n)
        return self

    def overall(self):
        """Reached the ORIGINAL line, and the maximum drawdown from the overall running peak."""
        if self.cooloff is None:
            return self.first_breach_ms, self.max_drawdown
        return self.first_breach_all, self.max_dd_all


# ---------- closed-form CPPI gate and monitor (copied from analysis/cppi.py, H a parameter) ----------

_P = _COV = None


def load_prices(klines, funding, start_ms, end_ms):
    """Process-pool initializer: minute prices and the 60-minute-half-life EWMA covariance of minute log returns."""
    global _P, _COV
    import pandas as pd
    from pretrade.escalation import MinutePrices
    _P = MinutePrices(klines, funding, start_ms, end_ms)
    r = np.vstack([np.zeros((1, 2)), np.diff(np.log(_P.closes), axis=0)])
    f = pd.DataFrame(dict(bb=r[:, 0] ** 2, ee=r[:, 1] ** 2, be=r[:, 0] * r[:, 1])).ewm(halflife=60, adjust=False).mean()
    _COV = f.to_numpy()
    return _P


def prices():
    return _P


def chance(books, cushion, t, H):
    g = max(0, (t - _P.first_ms) // MINUTE - 1)
    bb, ee, be = _COV[g]
    var = books[:, 0] ** 2 * bb + books[:, 1] ** 2 * ee + 2 * books[:, 0] * books[:, 1] * be
    sd = np.sqrt(np.maximum(var, 1e-30) * H)
    p = np.where(cushion > 0, 2 * ndtr(-cushion / sd), 1.0)
    p[np.abs(books).sum(axis=1) == 0] = 0.0
    return p


def chance_one(b0, b1, cushion, t, H):
    """chance() for one book, with the same elementwise arithmetic in the same order (bitwise identical)."""
    g = max(0, (t - _P.first_ms) // MINUTE - 1)
    bb, ee, be = _COV[g]
    if abs(b0) + abs(b1) == 0:
        return 0.0
    if not cushion > 0:
        return 1.0
    var = b0 * b0 * bb + b1 * b1 * ee + 2 * b0 * b1 * be
    sd = np.sqrt(max(var, 1e-30) * H)
    return float(2 * ndtr(-cushion / sd))


def largest(ok):
    ok = np.array(ok, bool)
    ok[-1] = True
    return float(GRID[np.argmax(ok)])


def cppi_gate(gamma, H):
    def size(replay, r, k, t, n):
        prices_k = replay.opens[k]
        equity = replay._value(prices_k)[0]
        books = np.repeat((replay.quantity * prices_k)[None, :], len(GRID), axis=0)
        books[:, ASSETS[r['asset']]] += int(r['side']) * GRID * n
        cushion = equity - GRID * n * replay.rate - (1 - DRAWDOWN) * max(replay.peak, equity)
        return largest(chance(books, cushion, t, H) <= gamma)
    return size


def cppi_monitor(gamma, H):
    def review(replay, k, t):
        prices_k = replay.opens[k]
        equity = replay._value(prices_k)[0]
        book = (replay.quantity * prices_k)[None, :]
        line = equity - (1 - DRAWDOWN) * max(replay.peak, equity)
        # Fast path: GRID[0] == 1.0, so if the whole book passes, largest() would return 1.0. Same arithmetic.
        if chance_one(float(GRID[0] * book[0, 0]), float(GRID[0] * book[0, 1]), line, t, H) <= gamma:
            return 1.0
        books = GRID[:, None] * book
        cushion = np.full(len(GRID), line)
        return largest(chance(books, cushion, t, H) <= gamma)
    return review
