"""Per-leg collateral ledger, GMX liquidation re-simulation and the collateral-aware replay subclass.

Ledger (one leg = one GMX position lifecycle, the engine's leg_id):
  in   = wallet input at every increase (V1: gross collateral added before the margin fee; V2: net collateral
         added plus the charges GMX took from it) + every collateral top-up revealed by a gap between a record's
         pre-collateral and the previous record's post-collateral (collateral-only changes are not items)
  out  = wallet proceeds at every reduction (collateral released + realised PnL - charges, floored at 0)
         + every withdrawal revealed by a negative gap; at a V1 liquidation the user gets nothing; at a V2
         liquidation the remainder (collateral + PnL + impact - charges) is returned in the main measure and
         lost in the upper bound ('_ub')
  destroyed = max(0, in - out); a leg still held at the end is valued at the last minute (see value()).
Simulation: from each record's post state (size, entry, collateral), mark every later minute until the next
record of the leg; remaining = collateral value + PnL - closing fee - holding cost accrued since the record.
"""
import numpy as np

from common import ASSETS, DRAWDOWN, MINUTE, Replay, V1_LIQUIDATION_FEE_USD, V1_POSITION_FEE, V2_POSITION_FEE

LATE = 60          # minutes past a recorded liquidation that the simulation keeps marking
TOL = 1e-6


class Calibration:
    def __init__(self, npz):
        z = np.load(npz)
        self.grid = z['v2_grid']
        self.v2 = {k.split('|', 1)[1].rsplit('|', 1)[0]: z[k] for k in z.files if k.startswith('v2|')}
        self.v1 = {}
        for k in z.files:
            if k.startswith('v1|') and k.endswith('|t'):
                token = k.split('|')[1]
                self.v1[token] = (z[k], z[f'v1|{token}|R'])

    def accrued(self, st, times):
        """Holding cost per leg since the record that set state st, at times (ms array)."""
        if st['protocol'] == 'v2':
            cum = self.v2.get(f"{st['market']}|{st['side']}")
            if cum is None:
                return np.zeros(len(times))
            return st['S'] * (np.interp(times, self.grid, cum) - st['cum0'])
        curve = self.v1.get(st['token'])
        if curve is None:
            return np.zeros(len(times))
        return st['S'] * np.maximum(np.interp(times, *curve) - st['efr0'], 0.0) / 1e6

    def reference(self, st):
        if st['protocol'] == 'v2':
            cum = self.v2.get(f"{st['market']}|{st['side']}")
            st['cum0'] = float(np.interp(st['t'], self.grid, cum)) if cum is not None else 0.0
        else:
            curve = self.v1.get(st['token'])
            r0 = float(np.interp(st['t'], *curve)) if curve is not None else 0.0
            efr = st.get('efr', np.nan)
            st['efr0'] = float(efr) if efr is not None and np.isfinite(efr) else r0


def leg_states(rows, prices, calib):
    """Ledger and post-record states of one leg. rows: list of record dicts in source order."""
    first = rows[0]
    leg = dict(leg_id=first['leg_id'], protocol=first['protocol'], asset=first['asset'], side=first['side'],
               market=first['leg_id'].split(':')[2], token=first['token'], under=first['under'],
               carry_in=first['kind'] != 'increase', records=len(rows), increases=0, reductions=0,
               liquidated=False, t_liq=np.nan, liq_order=np.nan, liq_pre_coll=np.nan, liq_remaining=np.nan,
               liq_size=np.nan, gap_before_liq=0.0, topups=0, topup_usd=0.0, withdrawals=0, withdraw_usd=0.0,
               first_coll=np.nan, first_size=np.nan, t_open=first['t_src'], t_last=rows[-1]['t_src'],
               closed=rows[-1]['post_size'] <= 0 if np.isfinite(rows[-1]['post_size']) else False,
               simulable=True)
    flows, states = [], []          # per record: (wallet in, wallet out main, wallet out ub); post states
    prev = None
    for r in rows:
        gap = 0.0
        if prev is not None:
            if r['protocol'] == 'v2':
                if np.isfinite(r['pre_tok']) and np.isfinite(prev['post_tok']):
                    d = r['pre_tok'] - prev['post_tok']
                    if abs(d) > TOL * max(abs(r['pre_tok']), abs(prev['post_tok']), 1e-12):
                        gap = d * r['coll_price']
            elif np.isfinite(r['pre_coll']) and np.isfinite(prev['post_coll']):
                d = r['pre_coll'] - prev['post_coll']
                if abs(d) > TOL * max(abs(r['pre_coll']), 1e-9) + 1e-9:
                    gap = d
        topup, withdraw = max(gap, 0.0), max(-gap, 0.0)
        leg['topups'] += topup > 0
        leg['topup_usd'] += topup
        leg['withdrawals'] += withdraw > 0
        leg['withdraw_usd'] += withdraw
        win = (r['wallet_in'] if np.isfinite(r['wallet_in']) else 0.0) + topup
        out_main = r['proceeds_if_liq_returns'] + withdraw
        out_ub = r['proceeds'] + withdraw
        flows.append((win, out_main, out_ub))
        if r['kind'] == 'increase':
            leg['increases'] += 1
            if not np.isfinite(leg['first_coll']):
                leg['first_coll'], leg['first_size'] = r['post_coll'], r['post_size']
        else:
            leg['reductions'] += 1
        if r['kind'] == 'source_liquidation':
            leg.update(liquidated=True, t_liq=r['t_src'], liq_pre_coll=r['pre_coll'], liq_remaining=r['liq_remaining'],
                       liq_size=r['pre_size'], gap_before_liq=gap, liq_order=r['order_type'])
        k = prices.index(r['t_src'])
        st = dict(protocol=r['protocol'], side=r['side'], asset=r['asset'], market=leg['market'], token=r['token'],
                  under=r['under'], t=r['t_src'], k=k, S=r['post_size'], E=r['entry'], efr=r['efr'],
                  coll=r['post_coll'], tok=r['post_tok'], item=r['item'], kind=r['kind'])
        if r['protocol'] == 'v1' or r['under'] == 'USD':
            st['uref'] = 1.0
        else:
            st['uref'] = prices.opens[k, ASSETS[r['under']]]
        calib.reference(st)
        if st['S'] > 0 and not (np.isfinite(st['E']) and np.isfinite(st['coll'])):
            leg['simulable'] = False
        states.append(st)
        prev = r
    return leg, flows, states


def value(st, k, price_row, prices, calib):
    """What the leg in state st returns if closed at minute k at prices price_row (BTC, ETH): never below zero."""
    if not st['S'] > 0:
        return 0.0
    a = ASSETS[st['asset']]
    coll = st['coll']
    if st['protocol'] == 'v2' and st['under'] != 'USD':
        coll *= price_row[ASSETS[st['under']]] / st['uref']
    pnl = st['side'] * st['S'] * (price_row[a] / st['E'] - 1)
    fee = (V1_POSITION_FEE if st['protocol'] == 'v1' else V2_POSITION_FEE) * st['S']
    acc = calib.accrued(st, np.array([prices.first_ms + k * MINUTE], np.float64))[0]
    return max(coll + pnl - fee - acc, 0.0)


VARIANTS = ('m05', 'm10', 'venue', 'm05_nocost')


def simulate(leg, states, prices, calib, end_ms, oracle_coll=None):
    """First simulated liquidation minute (ms) per variant and price source, or nan.

    Returns dict {f'{variant}_{price}': (time_ms, segment_is_last)} where price is 'open' (minute open) or
    'hl' (the minute's low for a long, high for a short). oracle_coll: replace the collateral of the last
    segment of a liquidated leg by the liquidation record's pre-collateral (diagnostic of unseen top-ups)."""
    res = {f'{v}_{p}': (np.nan, False) for v in VARIANTS for p in ('open', 'hl')}
    if leg['carry_in'] or not leg['simulable']:
        return res
    a = ASSETS[leg['asset']]
    n = len(states)
    last_k = prices.index(end_ms) - 1
    for i, st in enumerate(states):
        if not st['S'] > 0:
            continue
        k0 = st['k'] + 1
        if i + 1 < n:
            nxt = states[i + 1]
            k1 = nxt['k'] + (LATE if nxt['kind'] == 'source_liquidation' else 0)
        else:
            k1 = last_k
        k1 = min(k1, len(prices.opens) - 1)
        if k1 < k0:
            continue
        is_last = i + 1 < n and states[i + 1]['kind'] == 'source_liquidation'
        times = prices.first_ms + np.arange(k0, k1 + 1, dtype=np.float64) * MINUTE
        acc = calib.accrued(st, times)
        fee = (V1_POSITION_FEE if st['protocol'] == 'v1' else V2_POSITION_FEE) * st['S']
        coll0 = st['coll']
        if oracle_coll is not None and is_last:
            coll0 = oracle_coll
        for p in ('open', 'hl'):
            if all(np.isfinite(res[f'{v}_{p}'][0]) for v in VARIANTS):
                continue
            if p == 'open':
                price = prices.opens[k0:k1 + 1, a]
            else:
                price = (prices.lows if st['side'] > 0 else prices.highs)[k0:k1 + 1, a]
            if st['protocol'] == 'v2' and st['under'] != 'USD':
                u = ASSETS[st['under']]
                upath = price if u == a else prices.opens[k0:k1 + 1, u]
                coll = coll0 * upath / st['uref']
            else:
                coll = coll0
            pnl = st['side'] * st['S'] * (price / st['E'] - 1)
            base = coll + pnl - fee
            rem = base - acc
            checks = dict(m05=rem <= 0.005 * st['S'], m10=rem <= 0.01 * st['S'],
                          m05_nocost=base <= 0.005 * st['S'])
            if st['protocol'] == 'v2':
                checks['venue'] = rem <= max(0.005 * st['S'], 1.0)
            else:
                checks['venue'] = coll + np.minimum(pnl, 0.0) - fee - acc < V1_LIQUIDATION_FEE_USD
            for v, hit in checks.items():
                key = f'{v}_{p}'
                if np.isfinite(res[key][0]):
                    continue
                j = np.flatnonzero(hit)
                if j.size:
                    res[key] = (float(times[j[0]]), is_last)
        if all(np.isfinite(x[0]) for x in res.values()):
            break
    return res


class CollReplay(Replay):
    """The shared engine, plus: which records it applied, which legs a stop or forced exit closed (and at what
    prices), and, with phi, a stop on collateral units instead of the declared line: flatten (and lock) at the
    first minute mark where equity - capital <= -phi * K, K = running peak of the episode's net committed
    collateral (wallet in minus wallet out over applied records, from the ledger). With both=True the stop fires at
    whichever line (declared or collateral) is reached first."""

    def __init__(self, *args, phi=None, ledger=None, both=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.phi, self.ledger, self.both = phi, ledger or {}, both
        self.applied, self.closed = [], []
        self.nc = self.K = 0.0

    # --- bookkeeping ---
    def _instruction(self, r, k, t):
        leg = self.legs.get(r['leg_id'])
        held = bool(leg and leg[2])
        filled = len(self.states)
        super()._instruction(r, k, t)
        applied = len(self.states) > filled if r['kind'] == 'increase' else held
        if applied:
            self.applied.append(r['_item'])
            win, wout = self.ledger.get(r['_item'], (0.0, 0.0))
            self.nc += win - wout
            self.K = max(self.K, self.nc)

    def _close_all(self, prices, time_ms, forced=True):
        for leg_id, leg in self.legs.items():
            if leg[2]:
                self.closed.append((leg_id, int(time_ms), float(prices[0]), float(prices[1]), bool(forced)))
        super()._close_all(prices, time_ms, forced)

    # --- the collateral line ---
    def _hit(self, equity, peaks):
        declared = equity <= (1 - DRAWDOWN) * peaks
        if self.phi is None:
            return declared
        collateral = (equity <= self.capital - self.phi * self.K) if self.K > 0 else np.zeros(np.shape(equity), bool)
        return (declared | collateral) if self.both else collateral

    def _check_line(self, prices, time_ms):
        if self.phi is None:
            return super()._check_line(prices, time_ms)
        if self._stopping() and self.held() and bool(self._hit(np.array([self.equity]), np.array([self.peak]))[0]):
            self._flatten(prices, time_ms)

    def _segment(self, i0, i1):
        if self.phi is None:
            return super()._segment(i0, i1)
        if i1 <= i0 or not self.held():
            return i1
        prices = self.opens[i0:i1]
        equity = self.cash - self.entry_cost + prices @ self.quantity
        gross = prices @ (self.long + self.short)
        times = self.start + np.arange(i0, i1) * MINUTE
        hit = np.flatnonzero(equity <= self.maintenance * gross)
        if self._stopping():
            last = int(hit[0]) + 1 if hit.size else len(times)
            peaks = np.maximum.accumulate(np.maximum(equity[:last], self.peak))
            line = np.flatnonzero(self._hit(equity[:last], peaks))
            if line.size:
                j = int(line[0])
                self._observe(times[:j + 1], equity[:j + 1], gross[:j + 1])
                self.exposure += float(gross[:j].sum())
                self._flatten(self.opens[i0 + j], int(times[j]))
                return i0 + j + 1
        if hit.size:
            j = int(hit[0])
            if j:
                self._observe(times[:j], equity[:j], gross[:j])
            self.exposure += float(gross[:j].sum())
            self._close_all(self.opens[i0 + j], int(times[j]))
            equity_j, gross_j = self._value(self.opens[i0 + j])
            self._observe(times[j:j + 1], np.array([equity_j]), np.array([gross_j]))
            return i0 + j + 1
        self._observe(times, equity, gross)
        self.exposure += float(gross.sum())
        return i1
