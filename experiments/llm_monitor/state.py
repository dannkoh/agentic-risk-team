"""Numbers for the agents' tools and for the deterministic monitor. Pure computation; never changes the replay.

* ``review_state``: every held position at a review minute k: collateral net of accrued holding cost, remaining
  share, leverage, distance to liquidation (as a price move and in volatility units), the zero-drift 24-hour barrier
  probability as held (the barrier gate's score), and the admissible keep: the largest tenth whose probability is
  within gamma after a trim settled as the engine settles it (0 = close when none is).
* ``MarketView``: market signals for one asset over a window, from minutes before k only.
No dates or absolute prices leave this module, only relative quantities, so a model cannot recognise the period.
"""
import numpy as np
from scipy.stats import norm

HORIZON_MIN = 1440
V1_FEE, V2_FEE, V1_LIQ_USD = 0.001, 0.0007, 5.0
HOUR = 3_600_000
TENTHS = np.round(np.arange(10, 0, -1) / 10, 1)            # 1.0 .. 0.1


def barrier_p(S, coll, E, P, side, v1, sigma_min):
    """policy_lib.arithmetic_arrays' p_arith (without its floor), vectorised over sizes S and collaterals coll."""
    S, coll = np.asarray(S, float), np.asarray(coll, float)
    fee_close = (V1_FEE if v1 else V2_FEE) * S
    thr = np.full_like(S, V1_LIQ_USD) if v1 else np.maximum(0.005 * S, 1.0)
    with np.errstate(divide='ignore', invalid='ignore'):
        p_liq = E * (1 - side * (coll - fee_close - thr) / S)
        dist = side * (P - p_liq) / P
        sig_day = sigma_min * np.sqrt(HORIZON_MIN)
        p = np.where(dist <= 0, 1.0, 2 * norm.sf(np.maximum(dist, 0) / sig_day))
    return p, dist, sig_day


def keep_curve(S, coll_net, E, P, side, v1, sigma_min):
    """Probability after keeping each tenth; the closed part's PnL and fee settle into the collateral (engine trim)."""
    dS = (1 - TENTHS) * S
    coll_f = coll_net + side * dS * (P / E - 1) - (V1_FEE if v1 else V2_FEE) * dS
    p, _, _ = barrier_p(TENTHS * S, coll_f, E, P, side, v1, sigma_min)
    return np.where(coll_f <= 0, 1.0, p)


def admissible_keep(curve, gamma):
    ok = np.asarray(curve) <= gamma
    return float(TENTHS[np.argmax(ok)]) if ok.any() else 0.0


class Sigma:
    """EWMA minute volatility (60-minute half-life) over the whole price panel, once per process."""
    _cache = {}

    @classmethod
    def of(cls, P):
        if id(P) not in cls._cache:
            lr = np.vstack([np.zeros((1, P.closes.shape[1])), np.diff(np.log(P.closes), axis=0)])
            lam = 0.5 ** (1 / 60)
            var = np.empty_like(lr)
            var[0] = (lr[1:61] ** 2).mean(axis=0)
            for i in range(1, len(lr)):
                var[i] = lam * var[i - 1] + (1 - lam) * lr[i] ** 2
            cls._cache[id(P)] = np.sqrt(var)
        return cls._cache[id(P)]


def _r(x, d=4):
    x = float(x)
    return round(x, d) if np.isfinite(x) else None


def review_state(replay, k, t, gamma, exit_f):
    """Every held leg at review minute k: dict(legs=[dict(tag, key, keep, forced, allowed, p, values)], account)."""
    sigma = Sigma.of(replay.P)
    g = replay.k0 + k
    legs, coll_total, size_total = [], 0.0, 0.0
    tags = replay.__dict__.setdefault('_monitor_tags', {})      # a position keeps its tag for the whole episode
    for key, L in replay.book.items():
        if L['S'] <= 0:
            continue
        cv, acc, pnl, rem = replay.leg_view(L, k)
        coll = cv - acc
        a, side, v1 = L['a'], L['side'], L['protocol'] == 'v1'
        price = float(replay.opens[k, a])
        s_min = float(sigma[max(g - 1, 0), a])
        p, dist, sig_day = (float(np.atleast_1d(x)[0]) for x in barrier_p([L['S']], [coll], L['E'], price, side, v1, s_min))
        keep = admissible_keep(keep_curve(L['S'], coll, L['E'], price, side, v1, s_min), gamma)
        forced = bool(rem <= 0 or (exit_f is not None and rem <= exit_f * cv))
        allowed = ['close'] if forced else (['continue', 'reduce', 'close'] if 0 < keep < 1 else ['continue', 'close'])
        values = dict(asset=str(L['asset']), side='long' if side > 0 else 'short', size_usd=_r(L['S'], 2),
                      collateral_usd=_r(coll, 2), remaining_usd=_r(rem, 2), collateral_left_share=_r(rem / cv if cv > 0 else 0),
                      leverage=_r(L['S'] / coll if coll > 0 else np.inf, 2), unrealised_return=_r(side * (price / L['E'] - 1)),
                      dist_to_liquidation=_r(dist), dist_sigma=_r(dist / sig_day if sig_day > 0 else np.inf, 3),
                      p_liq_24h=_r(p, 5), admissible_keep=keep, hours_held=_r((t - L['open_ms']) / HOUR, 2),
                      trims_so_far=int(L.get('trims', 0)))
        legs.append(dict(tag=tags.setdefault(key, f'L{len(tags) + 1}'), key=key, keep=keep, forced=forced, allowed=allowed, p=p, values=values))
        coll_total += max(coll, 0.0)
        size_total += L['S']
    account = dict(open_positions=len(legs), collateral_usd=_r(coll_total, 2), size_usd=_r(size_total, 2),
                   hours_in_episode=_r((t - replay.start) / HOUR, 2))
    return dict(legs=legs, account=account, gamma=gamma, exit_threshold=exit_f)


class MarketView:
    """Signals for one asset at global minute index g, from bars before g only."""

    def __init__(self, P, g, assets):
        self.P, self.g, self.assets = P, g, assets
        self.sigma = Sigma.of(P)

    def signals(self, asset, window_minutes=60):
        if asset not in self.assets:
            return dict(error=f'unknown asset {asset!r}; choose from {sorted(self.assets)}')
        a, g = self.assets[asset], self.g
        w = int(min(max(window_minutes, 5), 7 * 1440))
        j = max(g - w, 0)
        closes = self.P.closes[j:g, a]
        lr = np.diff(np.log(closes)) if len(closes) > 1 else np.zeros(1)
        ewma = self.sigma[max(g - 1, 0), a] * np.sqrt(HORIZON_MIN)
        week = self.sigma[max(g - 7 * 1440, 0):g, a]
        return dict(asset=asset, window_minutes=w,
                    return_=_r(self.P.opens[g, a] / self.P.opens[j, a] - 1),
                    high_low_range=_r((self.P.highs[j:g, a].max() - self.P.lows[j:g, a].min()) / self.P.opens[g, a]) if g > j else None,
                    realised_vol_day=_r(lr.std() * np.sqrt(HORIZON_MIN)),
                    ewma_vol_day=_r(ewma),
                    vol_vs_7day_median=_r(ewma / (np.median(week) * np.sqrt(HORIZON_MIN))) if len(week) else None)
