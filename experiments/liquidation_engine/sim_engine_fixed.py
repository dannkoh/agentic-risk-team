"""VERIFIER'S FIXED COPY of sim_engine.py (adversarial verification, 2026-10-22). Two changes, switchable by the
environment variable LIQ_FIXES (default 'AB'):

  A (material). In the original, an increase the policy REFUSES in full (fraction 0) returns from ``_instruction``
     before ``_apply_increase``, so a held leg keeps ``exact=True`` with its pre-order state. The next recorded
     reduction on that leg then takes the record's real post-state (size, collateral) and the record's real
     proceeds, which include the refused add's size and collateral: the refused order silently re-enters the leg,
     wallet-out is credited with collateral that was never posted, destroyed is understated and net PnL
     overstated. Fix: a refused increase on a held leg makes the leg carried (``exact=False``) at its own state,
     posts nothing for the order, and still applies the revealed collateral-only top-up / withdrawal of that
     record (the trader's deposit is not part of the refused order). A refused increase on a fresh leg still
     creates nothing.
  B (minor). For a carried leg, the released-collateral fraction of a partial reduction was
     (pre - post) / pre, which on GMX includes the loss and the fees taken from collateral; the engine then also
     subtracted the loss and the fee from the leg, double counting them (the total value is conserved, only the
     split between paid-out and kept-in-leg changes). Fix: rel = clip((pre - post + min(PnL, 0) - fees) / pre).

Everything else is byte-identical to sim_engine.py. Original docstring follows.

Simulated-liquidation engine: the shared replay with every held leg liquidated by GMX's own rule from its own state.

Development period only (H2 2024). Builds on the real-collateral experiment (read-only imports of its ``common`` and
``legs`` modules; nothing there is edited) and on the shared ``pretrade.fast_replay.Replay``.

What the engine does
--------------------
``LiqReplay`` is a ``Replay`` subclass. The parent keeps one declared-capital cross-margin account per episode (needed
for the old declared 10% stop and the CPPI monitor); this subclass adds a per-leg isolated-margin book in posted
collateral and replaces the recorded GMX liquidations by the venue rule:

* per leg (one GMX position lifetime): size S (USD at entry), average entry E, collateral C (USD at a reference
  minute; non-stable V2 collateral moves with its underlying's Binance price), protocol, market, side, holding-cost
  reference (``legs.Calibration``), a wallet-in / wallet-out ledger;
* every minute while held: remaining = C + side x S x (P / E - 1) - closing fee (7 bp V2, 10 bp V1) - holding cost
  accrued since the reference; the leg is liquidated when remaining <= max(0.5% x S, $1) (V2) or, for V1, when
  C + min(PnL, 0) - fee - accrued < $5, exactly as ``legs.simulate``'s ``venue`` variant. The check uses the minute's
  adverse extreme (``price='hl'``, primary) or the minute open (``price='open'``);
* at a venue liquidation the trader gets back the V2 remainder (``remainder='main'``: min(remaining at the minute open,
  threshold), floored at 0) or nothing (upper bound, tracked in the same run as ``destroyed_ub``); V1 returns nothing;
* recorded ``source_liquidation`` items are skipped (``recorded=False``; with ``recorded=True`` they are applied and
  nothing is simulated: the record ledger); recorded reductions take their recorded fraction of what is held; refused
  orders vanish; the window runs ``LATE`` = 60 minutes past the episode's end_ms (an episode whose last record is a
  liquidation ends at that record's time, so the liquidation minute itself lies past end_ms);
* when the leg is exactly as recorded (every increase admitted in full, no policy trim), its state after each applied
  record is the record's own post state and its flows are the record ledger's (so the as-traded run with recorded
  liquidations reproduces the ledger to the dollar). Once a policy has clipped or trimmed the leg, its state is
  carried by the engine: size f x dS at the record's execution price, collateral posted in full
  (``collateral='same'``) or scaled with the admitted size (``collateral='scaled'``), position fee on the admitted
  size, modelled holding cost settled into collateral, recorded reductions valued at the record's execution price
  with the record's released-collateral fraction.
* policy trims keep the collateral in the leg (that is what moves the liquidation price away); policy closes and the
  account stop return the leg's remaining collateral at the minute open.

Policies: ``LiqPolicy`` has the shared hooks (``stop``, ``size``, ``review``, ``review_minutes``) plus
``leg_stop`` (close a leg when remaining <= f x its collateral, checked at each minute open), ``leg_review``
(per-leg keep fraction at review minutes), ``phi``/``both`` (the account-level collateral line of the real-collateral
experiment, with lock) and ``recorded`` (apply recorded liquidations instead of simulating). Rule factories are at
the bottom; ``arms()`` lists the experiment's arms.

Use: ``replay_episode(episode, policy) -> dict`` (see its docstring).
"""
import bisect
import glob
import os
import pickle
import sys
import zlib

import numpy as np
import pandas as pd
from scipy.special import ndtr

HERE = os.path.dirname(os.path.abspath(__file__))
RC = os.environ.get('RC_CODE', os.path.join(os.path.dirname(HERE), 'real_collateral'))
WORK = os.environ.get('ENGINE_WORK', f'{HERE}/work')
if RC not in sys.path:
    sys.path.insert(0, RC)
import common as rc                                                   # noqa: E402  (read-only)
from common import ASSETS, CF, DRAWDOWN, MINUTE, Replay, V1_LIQUIDATION_FEE_USD, V1_POSITION_FEE, V2_POSITION_FEE  # noqa: E402
from legs import Calibration, leg_states                              # noqa: E402  (read-only)
from pretrade.system import GRID                                      # noqa: E402

FIXES = os.environ.get('LIQ_FIXES', 'AB')
FIX_REFUSED, FIX_RELFRAC = 'A' in FIXES, 'B' in FIXES
NO_FRICTION = dict(initial=-np.inf, maintenance=-np.inf)   # legs are isolated: no account-level close-out
EXEC_TOL = 0.05                                             # a record-derived execution price further than this from the Binance open is replaced by the open
TOL = 1e-6
H_CPPI = 120


def largest(ok):
    """The largest grid fraction (tenths, 1.0 .. 0.0) that is admissible; zero always is."""
    ok = np.array(ok, dtype=bool)
    ok[-1] = True
    return float(GRID[np.argmax(ok)])


# ---------- context shared by one process ----------

class Context:
    """Prices, calibration, the EWMA covariance for the CPPI monitor, and the per-shard record cache."""

    def __init__(self):
        self.P = rc.DevPrices()
        self.cal = Calibration(f'{rc.WORK}/calibration.npz')
        r = np.vstack([np.zeros((1, 2)), np.diff(np.log(self.P.closes), axis=0)])
        f = pd.DataFrame(dict(bb=r[:, 0] ** 2, ee=r[:, 1] ** 2, be=r[:, 0] * r[:, 1])).ewm(halflife=60, adjust=False).mean()
        self.cov = f.to_numpy()
        self._index = None
        self._shard_cache = {}

    def shard_of(self, account, episode):
        if self._index is None:
            frames = []
            for p in sorted(glob.glob(f'{rc.WORK}/records-*.parquet')):
                t = pd.read_parquet(p, columns=['account', 'episode']).drop_duplicates()
                t['shard'] = os.path.basename(p)[len('records-'):-len('.parquet')]
                frames.append(t)
            ix = pd.concat(frames, ignore_index=True)
            self._index = dict(zip(zip(ix.account, ix.episode), ix.shard))
        return self._index[(account, episode)]

    def shard_rows(self, shard):
        """{(account, episode): [record dicts in item order]} of one shard (at most two shards cached)."""
        if shard not in self._shard_cache:
            if len(self._shard_cache) >= 2:
                self._shard_cache.pop(next(iter(self._shard_cache)))
            rec = pd.read_parquet(f'{rc.WORK}/records-{shard}.parquet').sort_values(['account', 'episode', 'item'])
            self._shard_cache[shard] = {key: g.to_dict('records') for key, g in rec.groupby(['account', 'episode'], sort=False)}
        return self._shard_cache[shard]

    def rows_for(self, episode, shard=None):
        shard = shard or self.shard_of(episode['account'], episode['episode'])
        return self.shard_rows(shard).get((episode['account'], episode['episode']), [])


_CTX = None


def ctx():
    global _CTX
    if _CTX is None:
        _CTX = Context()
    return _CTX


# ---------- per-episode record information ----------

def prepare_records(episode, rows=None, c=None):
    """Per item: the record's ledger flows and post state (``legs.leg_states``), the revealed top-up / withdrawal,
    the order's own wallet input, the size delta, the record-derived execution price and the released fraction."""
    c = c or ctx()
    if rows is None:
        rows = c.rows_for(episode)
    by_leg = {}
    for r in rows:
        by_leg.setdefault(r['leg_id'], []).append(r)
    info = {}
    for lid, rs in by_leg.items():
        leg, flows, states = leg_states(rs, c.P, c.cal)
        prev, E_prev = None, np.nan
        for i, (r, f, st) in enumerate(zip(rs, flows, states)):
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
            pre, post = (r['pre_size'] if np.isfinite(r['pre_size']) else 0.0), (r['post_size'] if np.isfinite(r['post_size']) else 0.0)
            dS = post - pre
            # execution price implied by the record (first increase: the entry; add: size / tokens added; reduction: base PnL)
            p_exec = np.nan
            if r['kind'] == 'increase':
                if pre <= 0 or i == 0 or not np.isfinite(E_prev):
                    p_exec = r['entry']
                elif np.isfinite(r['entry']) and r['entry'] > 0:
                    tok = post / r['entry'] - pre / E_prev
                    p_exec = dS / tok if tok > 0 else np.nan
            elif np.isfinite(r['base_pnl']) and np.isfinite(E_prev) and dS < 0:
                p_exec = E_prev * (1 + r['base_pnl'] / (r['side'] * -dS))
            rel = 0.0
            if r['kind'] != 'increase' and not r['full_close'] and np.isfinite(r['pre_coll']) and r['pre_coll'] > 0 and np.isfinite(r['post_coll']):
                released = r['pre_coll'] - r['post_coll']
                if FIX_RELFRAC:   # B: the loss and the fees GMX took from collateral are not released collateral
                    loss = min((r['base_pnl'] if np.isfinite(r['base_pnl']) else 0.0) + (r['impact'] if np.isfinite(r['impact']) else 0.0), 0.0)
                    released += loss - (r['fees'] if np.isfinite(r['fees']) else 0.0)
                rel = float(np.clip(released / r['pre_coll'], 0.0, 1.0))
            info[r['item']] = dict(leg_id=lid, kind=r['kind'], st=st, win=f[0], out_main=f[1], out_ub=f[2], topup=topup,
                                   withdraw=withdraw, order_coll=max(f[0] - topup, 0.0), dS=dS, pre_size=pre, post_size=post,
                                   p_exec=p_exec, fee=r['fees'] if np.isfinite(r['fees']) else 0.0, rel_frac=rel, first=i == 0,
                                   full_close=bool(r['full_close']), carry_in=leg['carry_in'], simulable=leg['simulable'],
                                   protocol=r['protocol'], market=leg['market'], token=r['token'], under=r['under'],
                                   asset=r['asset'], side=int(r['side']))
            if np.isfinite(r['entry']) and r['entry'] > 0:
                E_prev = r['entry']
            prev = r
    return info


# ---------- the policy object ----------

class LiqPolicy:
    """The shared hooks plus the leg-level ones. ``size(replay, r, k, t, notional) -> fraction``;
    ``review(replay, k, t) -> keep`` for every leg; ``leg_review(replay, key, L, k, t) -> keep`` for one leg;
    ``leg_stop``: close a leg at the first minute open where remaining <= leg_stop x its collateral;
    ``phi`` / ``both``: account-level collateral line (flatten and lock), as the real-collateral experiment;
    ``stop``: the declared 10% running-peak stop with lock; ``recorded``: apply recorded liquidations, simulate none."""

    def __init__(self, stop=False, size=None, review=None, leg_review=None, leg_stop=None, phi=None, both=False,
                 review_minutes=120, recorded=False):
        self.stop, self.size, self.review, self.leg_review, self.leg_stop = stop, size, review, leg_review, leg_stop
        self.phi, self.both, self.review_minutes, self.recorded = phi, both, review_minutes, recorded


# ---------- the engine ----------

class LiqReplay(Replay):
    def __init__(self, opens, closes, prior, start, capital, highs, lows, k0, recs, c, price='hl', remainder='main',
                 collateral='same', **kw):
        super().__init__(opens, closes, prior, start, capital, **kw)
        self.highs, self.lows, self.k0, self.recs, self.c = highs, lows, k0, recs, c
        self.price_mode, self.remainder_mode, self.coll_mode = price, remainder, collateral
        self.P, self.cal = c.P, c.cal
        self.book, self.life, self.done = {}, {}, []
        self.nc = self.K = 0.0
        self.liq_events = 0
        self.liq_coll = self.liq_size = 0.0
        self.policy_closes = self.policy_trims = self.leg_stops = 0
        self.increase_notional = 0.0
        self.first_t = None
        self.applied = []
        self.phi = self.leg_stop_f = None
        self.both = self.recorded = False
        self.untracked = 0
        self.refused_on_held, self.refused_topup = 0, 0.0   # A: refused increases that hit a held leg, and their revealed top-ups

    # ----- leg state helpers -----
    def _feerate(self, L):
        return V1_POSITION_FEE if L['protocol'] == 'v1' else V2_POSITION_FEE

    def _coll_val(self, L, k):
        if L['u'] is None:
            return L['C']
        return L['C'] * self.P.opens[self.k0 + k, L['u']] / L['uref']

    def _accrued_at(self, L, k):
        return float(self.cal.accrued(L, np.array([self.start + k * MINUTE], np.float64))[0])

    def leg_view(self, L, k):
        """(collateral value, accrued holding cost, unrealised PnL, remaining) of leg L at the open of minute k."""
        cv = self._coll_val(L, k)
        acc = self._accrued_at(L, k)
        pnl = L['side'] * L['S'] * (self.opens[k, L['a']] / L['E'] - 1)
        return cv, acc, pnl, cv + pnl - self._feerate(L) * L['S'] - acc

    def current_leg(self, leg_id):
        life = self.life.get(leg_id)
        return self.book.get((leg_id, life)) if life is not None else None

    def _set_reference(self, L, k, t):
        L['k_ref'], L['t'] = self.k0 + k, t
        L['uref'] = self.P.opens[self.k0 + k, L['u']] if L['u'] is not None else 1.0
        L['efr'] = np.nan
        self.cal.reference(L)

    def _new_leg(self, info, k, t):
        lid = info['leg_id']
        life = self.life.get(lid, -1) + 1
        self.life[lid] = life
        u = ASSETS.get(info['under']) if (info['protocol'] == 'v2' and info['under'] != 'USD') else None
        L = dict(leg_id=lid, life=life, protocol=info['protocol'], asset=info['asset'], a=ASSETS[info['asset']],
                 side=info['side'], market=info['market'], token=info['token'], under=info['under'], u=u,
                 S=0.0, E=np.nan, C=0.0, uref=1.0, k_ref=self.k0 + k, t=t, cum0=0.0, efr0=0.0, efr=np.nan, exact=False,
                 win=0.0, wout=0.0, wout_ub=0.0, open_ms=t, close_ms=None, closed_by=None, t_liq=np.nan,
                 coll_at_liq=0.0, size_at_liq=0.0, S_open=0.0, C_open=0.0, trims=0)
        self.book[(lid, life)] = L
        return L

    def _finish(self, L, k, why):
        L['closed_by'], L['close_ms'] = why, self.start + k * MINUTE
        L['S'] = 0.0
        self.done.append(self.book.pop((L['leg_id'], L['life'])))

    def _engine_close(self, leg_id, fraction, k):
        """The parent's cash accounting for closing a fraction of an engine leg at the minute open."""
        leg = self.legs.get(leg_id)
        if not leg or not leg[2]:
            return
        price = self.opens[k, leg[0]]
        quantity = leg[2] if fraction >= 1 else leg[2] * fraction
        self.cash += quantity * (price - leg[3]) - abs(quantity) * price * self.rate
        leg[2] = 0.0 if fraction >= 1 else leg[2] - quantity
        if not leg[2]:
            leg[3] = 0.0
        self._rebuild()

    # ----- flows at records -----
    def _apply_increase(self, r, k, t, f):
        info = self.recs[r['_item']]
        if info['carry_in'] or not info['simulable']:
            self.untracked += 1
            return
        L = self.current_leg(info['leg_id'])
        fresh = L is None
        if f <= 0:   # A: a refused order posts nothing, but the leg it was meant for is no longer "as recorded"
            if fresh:
                return
            self.refused_on_held += 1
            self.refused_topup += info['topup']
            cv = self._coll_val(L, k) - self._accrued_at(L, k)
            wout = min(info['withdraw'], max(cv, 0.0))
            L.update(C=cv - wout + info['topup'], exact=False)
            self._set_reference(L, k, t)
            L['win'] += info['topup']
            L['wout'] += wout
            L['wout_ub'] += wout
            self.nc += info['topup'] - wout
            self.K = max(self.K, self.nc)
            return
        if fresh:
            L = self._new_leg(info, k, t)
        st = info['st']
        exact = f >= 1 and ((fresh and (info['first'] or info['pre_size'] <= 0)) or
                            (not fresh and L['exact'] and abs(info['pre_size'] - L['S']) <= 1e-6 * max(L['S'], 1.0)))
        if exact:
            L.update(S=st['S'], E=st['E'], C=st['coll'], uref=st['uref'], k_ref=st['k'], t=st['t'],
                     cum0=st.get('cum0', 0.0), efr0=st.get('efr0', 0.0), exact=True)
            win, wout, wout_ub = info['win'], info['out_main'], info['out_ub']   # a withdrawal revealed at this record
        else:
            cv = self._coll_val(L, k) - self._accrued_at(L, k) if L['S'] > 0 else 0.0
            wout = wout_ub = min(info['withdraw'], max(cv, 0.0))
            cv -= wout
            dS = f * info['dS']
            p = info['p_exec']
            po = self.opens[k, L['a']]
            if not (np.isfinite(p) and abs(p / po - 1) <= EXEC_TOL):
                p = po
            S_new = L['S'] + dS
            E_new = S_new / (L['S'] / L['E'] + dS / p) if L['S'] > 0 else p
            oc = info['order_coll'] if self.coll_mode == 'same' else f * info['order_coll']
            win = oc + info['topup']
            L.update(S=S_new, E=E_new, C=cv + win - self._feerate(L) * dS, exact=False)
            self._set_reference(L, k, t)
        L['win'] += win
        L['wout'] += wout
        L['wout_ub'] += wout_ub
        self.nc += win - wout
        self.K = max(self.K, self.nc)
        if fresh:
            L['S_open'], L['C_open'] = L['S'], L['C']

    def _apply_reduction(self, r, k, t, fraction):
        info = self.recs[r['_item']]
        L = self.current_leg(info['leg_id'])
        if L is None or not L['S'] > 0:
            return False
        st = info['st']
        if L['exact']:
            out_main, out_ub = info['out_main'], info['out_ub']
            L['win'] += info['topup']
            self.nc += info['topup']
            if st['S'] > 0:
                L.update(S=st['S'], E=st['E'] if np.isfinite(st['E']) and st['E'] > 0 else L['E'], C=st['coll'],
                         uref=st['uref'], k_ref=st['k'], t=st['t'], cum0=st.get('cum0', 0.0), efr0=st.get('efr0', 0.0))
            closed = not st['S'] > 0
        else:
            cv = self._coll_val(L, k) - self._accrued_at(L, k) + info['topup']
            L['win'] += info['topup']
            self.nc += info['topup']
            w = min(info['withdraw'], max(cv, 0.0))
            cv -= w
            p = info['p_exec']
            po = self.opens[k, L['a']]
            if not (np.isfinite(p) and abs(p / po - 1) <= EXEC_TOL):
                p = po
            dS = fraction * L['S'] if fraction < 1 else L['S']
            pnl = L['side'] * dS * (p / L['E'] - 1)
            fee = self._feerate(L) * dS
            if fraction >= 1:
                ret = max(cv + pnl - fee, 0.0)
                if info['kind'] == 'source_liquidation':   # recorded liquidation on a clipped leg (recorded mode only)
                    ret = ret if L['protocol'] == 'v2' else 0.0
                    out_main, out_ub = w + ret, w
                else:
                    out_main = out_ub = w + ret
                closed = True
            else:
                rf = info['rel_frac']
                out = rf * cv + max(pnl, 0.0)
                C_new = (1 - rf) * cv + min(pnl, 0.0) - fee
                if C_new < 0:
                    out, C_new = max(out + C_new, 0.0), 0.0
                out_main = out_ub = w + out
                L.update(S=L['S'] - dS, C=C_new)
                self._set_reference(L, k, t)
                closed = False
        L['wout'] += out_main
        L['wout_ub'] += out_ub
        self.nc -= out_main
        if closed:
            self._finish(L, k, 'recorded_liquidation' if info['kind'] == 'source_liquidation' else 'record')
        return True

    # ----- venue and policy actions on legs -----
    def _first_hit(self, L, i0, i1):
        """Earliest minute in [i0, i1) where the venue rule (adverse extreme) or the policy's leg stop (open) fires."""
        a, S, E, side = L['a'], L['S'], L['E'], L['side']
        times = self.start + np.arange(i0, i1, dtype=np.float64) * MINUTE
        acc = self.cal.accrued(L, times)
        fee = self._feerate(L) * S
        po = self.opens[i0:i1, a]
        ph = po if self.price_mode == 'open' else (self.lows if side > 0 else self.highs)[i0:i1, a]
        if L['u'] is None:
            cvo = cvh = L['C']
        else:
            uo = self.P.opens[self.k0 + i0:self.k0 + i1, L['u']] / L['uref']
            cvo = L['C'] * uo
            cvh = L['C'] * ph / L['uref'] if L['u'] == a else cvo
        pnl_o = side * S * (po / E - 1)
        pnl_h = side * S * (ph / E - 1)
        rem_o = cvo + pnl_o - fee - acc
        if L['protocol'] == 'v2':
            thr = max(0.005 * S, 1.0)
            venue = (cvh + pnl_h - fee - acc) <= thr
        else:
            thr = 0.0
            venue = (cvh + np.minimum(pnl_h, 0.0) - fee - acc) < V1_LIQUIDATION_FEE_USD
        jv = None
        if not self.recorded:                      # recorded mode applies the record's liquidations, simulates none
            jv = np.flatnonzero(venue)
            jv = int(jv[0]) if jv.size else None
        jp = None
        if self.leg_stop_f is not None:
            hit = np.flatnonzero(rem_o <= self.leg_stop_f * cvo)
            jp = int(hit[0]) if hit.size else None
        if jp is not None and (jv is None or jp <= jv):
            return i0 + jp, 'policy', float(rem_o[jp]), thr
        if jv is not None:
            return i0 + jv, 'venue', float(rem_o[jv]), thr
        return None

    def _next_leg_event(self, i0, i1):
        best, events = i1, []
        for key, L in self.book.items():
            h = self._first_hit(L, i0, i1)
            if h is None:
                continue
            if h[0] < best:
                best, events = h[0], [(key,) + h[1:]]
            elif h[0] == best:
                events.append((key,) + h[1:])
        return best, events

    def _venue_liquidate(self, L, k, rem_open, thr):
        cv = self._coll_val(L, k)
        ret = max(0.0, min(rem_open, thr)) if (L['protocol'] == 'v2' and self.remainder_mode == 'main') else 0.0
        L['wout'] += ret
        L['t_liq'], L['coll_at_liq'], L['size_at_liq'] = self.start + k * MINUTE, cv, L['S']
        self.liq_events += 1
        self.liq_coll += cv
        self.liq_size += L['S']
        self.nc -= ret
        self._engine_close(L['leg_id'], 1.0, k)
        self._finish(L, k, 'venue')

    def _policy_close(self, L, k, why):
        cv, acc, pnl, rem = self.leg_view(L, k)
        ret = max(rem, 0.0)
        L['wout'] += ret
        L['wout_ub'] += ret
        self.nc -= ret
        self.policy_closes += 1
        self._engine_close(L['leg_id'], 1.0, k)
        self._finish(L, k, why)

    def _policy_trim(self, L, keep, k, t):
        if keep <= 0:
            self._policy_close(L, k, 'trim')
            return
        cv, acc, _, _ = self.leg_view(L, k)
        dS = (1 - keep) * L['S']
        pnl = L['side'] * dS * (self.opens[k, L['a']] / L['E'] - 1)
        C_new = cv - acc + pnl - self._feerate(L) * dS
        if C_new <= 0:
            self._policy_close(L, k, 'trim')
            return
        L.update(S=L['S'] - dS, C=C_new, exact=False)
        L['trims'] += 1
        self.policy_trims += 1
        self._set_reference(L, k, t)
        self._engine_close(L['leg_id'], 1 - keep, k)

    def _leg_events_at(self, k, phase):
        """Event-minute checks: the policy's leg stop at the open (before the trader's orders) or the venue rule on
        the minute's extreme (after them)."""
        if not self.book or (phase == 'post' and self.recorded):
            return
        changed = False
        for key, L in list(self.book.items()):
            h = self._first_hit(L, k, k + 1)
            if h is None:
                continue
            if phase == 'pre' and h[1] == 'policy':
                self.leg_stops += 1
                self._policy_close(L, k, 'leg_stop')
                changed = True
            elif phase == 'post' and h[1] == 'venue':
                self._venue_liquidate(L, k, h[2], h[3])
                changed = True
        if changed:
            prices = self.opens[k]
            t = self.start + k * MINUTE
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            self._check_line(prices, t)

    # ----- account-level line (declared and / or collateral) -----
    def _hit(self, equity, peaks):
        declared = equity <= (1 - DRAWDOWN) * peaks
        if self.phi is None:
            return declared
        collateral = (equity <= self.capital - self.phi * self.K) if self.K > 0 else np.zeros(np.shape(equity), bool)
        return (declared | collateral) if self.both else collateral

    def _check_line(self, prices, time_ms):
        if self._stopping() and self.held() and bool(self._hit(np.array([self.equity]), np.array([self.peak]))[0]):
            self._flatten(prices, time_ms)

    def _close_all(self, prices, time_ms, forced=True):
        k = int((time_ms - self.start) // MINUTE)
        for key, L in list(self.book.items()):
            self._policy_close(L, k, 'forced' if forced else 'stop')
        super()._close_all(prices, time_ms, forced)

    def _mark(self, i0, i1):
        """Mark minutes i0..i1-1 (no leg events inside) on the declared account, with the account line if stopping."""
        if i1 <= i0 or not self.held():
            return i1
        prices = self.opens[i0:i1]
        equity = self.cash - self.entry_cost + prices @ self.quantity
        gross = prices @ (self.long + self.short)
        times = self.start + np.arange(i0, i1) * MINUTE
        if self._stopping():
            peaks = np.maximum.accumulate(np.maximum(equity, self.peak))
            line = np.flatnonzero(self._hit(equity, peaks))
            if line.size:
                j = int(line[0])
                self._observe(times[:j + 1], equity[:j + 1], gross[:j + 1])
                self.exposure += float(gross[:j].sum())
                self._flatten(self.opens[i0 + j], int(times[j]))
                return i0 + j + 1
        self._observe(times, equity, gross)
        self.exposure += float(gross.sum())
        return i1

    def _segment(self, i0, i1):
        while i0 < i1 and self.held():
            j, events = self._next_leg_event(i0, i1)
            end = self._mark(i0, j)
            if end < j or j >= i1:
                return end if end < j else i1
            prices = self.opens[j]
            t = self.start + j * MINUTE
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            for key, kind, rem_o, thr in events:
                L = self.book.get(key)
                if L is None:
                    continue
                if kind == 'policy':
                    self.leg_stops += 1
                    self._policy_close(L, j, 'leg_stop')
                else:
                    self._venue_liquidate(L, j, rem_o, thr)
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            self.exposure += float(gross)
            self._check_line(prices, t)
            i0 = j + 1
        return i1

    def _review(self, k, t):
        if not self.held() or self.stopped_ms is not None or not self.book:
            return
        self.reviews += 1
        before = self._value(self.opens[k])[1]
        if self.policy.leg_review is not None:
            for key, L in list(self.book.items()):
                keep = float(self.policy.leg_review(self, key, L, k, t))
                if keep < 1:
                    self._policy_trim(L, keep, k, t)
        elif self.policy.review is not None:
            keep = float(self.policy.review(self, k, t))
            if keep < 1:
                for key, L in list(self.book.items()):
                    self._policy_trim(L, keep, k, t)
        self.monitor_cut += before - self._value(self.opens[k])[1]

    # ----- instructions (the parent's accounting, with the leg book) -----
    def _instruction(self, r, k, t):
        if r['_item'] not in self.recs:
            return
        asset, side = ASSETS[r['asset']], int(r['side'])
        price = self.opens[k, asset]
        leg = self.legs.setdefault(r['leg_id'], [asset, side, 0.0, 0.0])
        if r['kind'] == 'increase':
            notional = float(r['notional'])
            self.increases += 1
            self.increase_notional += notional
            if self.first_t is None:
                self.first_t = t
            if self.stopped_ms is not None:
                self._cut(notional, notional)
                return
            keep = 1.0
            if self.policy is not None and self.policy.size is not None:
                keep = float(self.policy.size(self, r, k, t, notional))
                self.kept.append(keep)
                if keep < 1:
                    self._cut(notional, notional * (1 - keep))
                    if keep <= 0:
                        if FIX_REFUSED:
                            self._apply_increase(r, k, t, 0.0)
                        return
                    notional *= keep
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
            self._apply_increase(r, k, t, keep)
            self.applied.append(r['_item'])
            net = self.quantity * self.opens[k]
            self.states.append(dict(time_ms=t, source_id=r.get('source_id'), asset=r['asset'], notional=notional,
                                    commission=fee, equity_before=equity, peak_before=peak, net_btc=float(net[0]),
                                    net_eth=float(net[1])))
        else:
            if r['kind'] == 'source_liquidation' and not self.recorded:
                return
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
            if r['kind'] == 'source_liquidation':
                self.liquidated_notional += abs(quantity) * price
            self.cash += quantity * (price - leg[3]) - abs(quantity) * price * self.rate
            leg[2] = 0.0 if fraction == 1.0 else leg[2] - quantity
            if not leg[2]:
                leg[3] = 0.0
            self._rebuild()
            self._apply_reduction(r, k, t, fraction)
            self.applied.append(r['_item'])

    def run(self, instructions, funding, stop_at_forced_exit=True, policy=None):
        self.policy = policy
        self.leg_stop_f = getattr(policy, 'leg_stop', None)
        self.phi, self.both = getattr(policy, 'phi', None), getattr(policy, 'both', False)
        self.recorded = bool(getattr(policy, 'recorded', False))
        by_time, settle = {}, {}
        for r in instructions:
            if r['fill_eligible']:
                by_time.setdefault(r['decision_time_ms'], []).append(r)
        for f in funding:
            settle.setdefault(f['time_ms'], []).append(f)
        end = self.start + self.n * MINUTE
        reviews = set()
        if policy is not None and (policy.review is not None or policy.leg_review is not None):
            reviews = set(range(self.start + policy.review_minutes * MINUTE, end, policy.review_minutes * MINUTE))
        times = sorted(t for t in set(by_time) | set(settle) | reviews if self.start <= t < end)
        i = 0
        for t in times:
            k = (t - self.start) // MINUTE
            i = self._segment(i, k)
            if stop_at_forced_exit and self.forced_exit_ms is not None:
                return self._end()
            if i > k:
                continue
            if t in settle:
                completed = self.closes[k - 1] if k else self.prior_close
                for f in settle[t]:
                    asset = ASSETS[f['asset']]
                    for leg in self.legs.values():
                        if leg[0] == asset and leg[2]:
                            self.cash -= leg[2] * completed[asset] * float(f['rate'])
            prices = self.opens[k]
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            self._check_line(prices, t)
            if self.leg_stop_f is not None:
                self._leg_events_at(k, 'pre')
            if t in reviews:
                self._review(k, t)
            for r in by_time.get(t, []):
                self._instruction(r, k, t)
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            self._check_line(prices, t)
            self._leg_events_at(k, 'post')
            self.exposure += self._value(prices)[1]
            i = k + 1
        self._segment(i, self.n)
        return self._end()

    def _end(self):
        """Legs still held at the episode's last minute are valued there (remaining collateral, floored at zero)."""
        k = self.n - 1
        for key, L in list(self.book.items()):
            cv, acc, pnl, rem = self.leg_view(L, k)
            ret = max(rem, 0.0)
            L['wout'] += ret
            L['wout_ub'] += ret
            self._finish(L, k, 'end')
        return self

    def summary(self):
        s = super().summary()
        legs = self.done
        win = sum(L['win'] for L in legs)
        wout = sum(L['wout'] for L in legs)
        destroyed = sum(max(L['win'] - L['wout'], 0.0) for L in legs)
        destroyed_ub = sum(max(L['win'] - L['wout_ub'], 0.0) for L in legs)
        s.update(posted=win, out=wout, destroyed=destroyed, destroyed_ub=destroyed_ub, ledger_net=wout - win,
                 destroyed_on_liquidated=sum(max(L['win'] - L['wout'], 0.0) for L in legs if L['closed_by'] == 'venue'),
                 liq_events=self.liq_events, liq_coll=self.liq_coll, liq_size=self.liq_size, legs=len(legs),
                 policy_closes=self.policy_closes, policy_trims=self.policy_trims, leg_stops=self.leg_stops,
                 increase_notional=self.increase_notional, K=self.K, untracked=self.untracked,
                 recorded_liquidations_applied=self.liquidations, refused_on_held=self.refused_on_held,
                 refused_topup=self.refused_topup)
        return s

    def leg_rows(self):
        keys = ('leg_id', 'life', 'protocol', 'asset', 'side', 'S_open', 'C_open', 'open_ms', 'close_ms', 'closed_by',
                't_liq', 'coll_at_liq', 'size_at_liq', 'win', 'wout', 'wout_ub', 'trims', 'exact')
        return [dict({k: L[k] for k in keys}, destroyed=max(L['win'] - L['wout'], 0.0)) for L in self.done]


# ---------- one episode ----------

LATE = 60   # minutes marked past the episode's end_ms (the venue's grace after a last-record liquidation, as legs.simulate)


def replay_episode(episode, policy, price='hl', remainder='main', collateral='same', recs=None, keep_legs=False,
                   exchange=None, c=None, late=LATE, return_replay=False):
    """Replay one episode (a dict with account, episode, start_ms, end_ms, capital, items) under ``policy``
    (a ``LiqPolicy``; None = as traded) and return the summary dict: the shared engine's fields (final_equity,
    max_drawdown, first_breach_ms, stopped_ms, increase_orders, cut_orders, cut_notional, monitor_cut, exposure,
    ...) plus posted (wallet in, USD), out, destroyed, destroyed_ub, ledger_net (out - posted, the trader's cash
    result), destroyed_on_liquidated, liq_events, liq_coll (collateral in legs the venue liquidated), liq_size,
    legs, policy_closes, policy_trims, leg_stops, increase_notional (requested), K. With keep_legs, also 'legs':
    one row per leg lifetime. ``recs`` = prepare_records(episode) (computed if None). ``exchange`` defaults to
    NO_FRICTION (no account-level close-out: legs are isolated). ``late``: minutes marked past end_ms (an episode
    whose last record is a liquidation ends at that record's time, so the liquidation minute itself lies past end_ms;
    the extension covers it and the venue's grace, clamped to the development data; legs still held at the extended
    end are valued there)."""
    c = c or ctx()
    if recs is None:
        recs = prepare_records(episode, c=c)
    items = [dict(r, _item=i) for i, r in enumerate(episode['items'])]
    end_ms = min(episode['end_ms'] + late * MINUTE, rc.END_MS)
    opens, closes, prior, funding = c.P.window(episode['start_ms'], end_ms)
    k0 = c.P.index(episode['start_ms'])
    k1 = k0 + len(opens)
    rp = LiqReplay(opens, closes, prior, episode['start_ms'], episode['capital'], c.P.highs[k0:k1], c.P.lows[k0:k1], k0,
                   recs, c, price=price, remainder=remainder, collateral=collateral, **(exchange or NO_FRICTION))
    rp.run(items, funding, policy=policy)
    s = rp.summary()
    if keep_legs:
        s['legs'] = rp.leg_rows()
    return (s, rp) if return_replay else s


# ---------- rules ----------

def order_info(replay, r):
    return replay.recs[r['_item']]


def leg_cap(N, scaled=False):
    """R2 (per leg): clip an increase so the leg's size stays within N x the collateral behind it after the order."""
    def size(replay, r, k, t, notional):
        info = order_info(replay, r)
        if info['carry_in'] or info['dS'] <= 0:
            return 1.0
        L = replay.current_leg(info['leg_id'])
        S_held, cv = 0.0, 0.0
        if L is not None and L['S'] > 0:
            cv0, acc, _, _ = replay.leg_view(L, k)
            S_held, cv = L['S'], cv0 - acc
        oc, top = info['order_coll'], info['topup']
        coll = cv + top + (GRID * oc if scaled else oc)
        return largest(S_held + GRID * info['dS'] <= N * coll)
    return size


def account_cap(N, scaled=False):
    """R2 (account): clip an increase so the sum of leg sizes stays within N x the collateral behind all held legs."""
    def size(replay, r, k, t, notional):
        info = order_info(replay, r)
        if info['carry_in'] or info['dS'] <= 0:
            return 1.0
        S_tot = C_tot = 0.0
        for L in replay.book.values():
            cv0, acc, _, _ = replay.leg_view(L, k)
            S_tot += L['S']
            C_tot += cv0 - acc
        oc, top = info['order_coll'], info['topup']
        coll = C_tot + top + (GRID * oc if scaled else oc)
        return largest(S_tot + GRID * info['dS'] <= N * coll)
    return size


def no_adds_sinking(g=None, loss=None):
    """R3: refuse an increase to a held leg whose remaining / collateral < g, or whose unrealised loss exceeds
    ``loss`` x its collateral; a fresh leg is always admitted."""
    def size(replay, r, k, t, notional):
        info = order_info(replay, r)
        L = replay.current_leg(info['leg_id'])
        if L is None or not L['S'] > 0:
            return 1.0
        cv, acc, pnl, rem = replay.leg_view(L, k)
        if cv <= 0:
            return 0.0
        if g is not None and rem / cv < g:
            return 0.0
        if loss is not None and -pnl > loss * cv:
            return 0.0
        return 1.0
    return size


def distance_monitor(m):
    """R4: at each review, trim a leg to the largest tenth that keeps remaining / size >= m (collateral stays in
    the leg, so the trim moves the liquidation price away)."""
    def leg_review(replay, key, L, k, t):
        cv, acc, pnl, rem = replay.leg_view(L, k)
        if rem <= 0:
            return 0.0
        return largest(GRID * L['S'] * m <= rem)
    return leg_review


def first_book(replay, r, k, t, notional):
    """R5: admit only the increases of the episode's first decision minute."""
    return 1.0 if t == replay.first_t else 0.0


def chance(rate, values, probabilities, rng):
    """R6: cut an order with probability ``rate`` to a fraction drawn from the matched distribution."""
    def size(replay, r, k, t, notional):
        return float(rng.choice(values, p=probabilities)) if rng.random() < rate else 1.0
    return size


def combine(*sizes):
    def size(replay, r, k, t, notional):
        f = 1.0
        for s in sizes:
            f = min(f, float(s(replay, r, k, t, notional)))
            if f <= 0:
                return 0.0
        return f
    return size


def cppi_monitor(gamma, c=None):
    """R8: the closed-form CPPI monitor of analysis/cppi.py (frozen-book chance of touching the
    declared line within 120 minutes, zero drift), keep the largest tenth with chance <= gamma."""
    c = c or ctx()

    def review(replay, k, t):
        prices = replay.opens[k]
        equity = replay._value(prices)[0]
        books = GRID[:, None] * (replay.quantity * prices)[None, :]
        cushion = np.full(len(GRID), equity - (1 - DRAWDOWN) * max(replay.peak, equity))
        g = max(0, (t - c.P.first_ms) // MINUTE - 1)
        bb, ee, be = c.cov[g]
        var = books[:, 0] ** 2 * bb + books[:, 1] ** 2 * ee + 2 * books[:, 0] * books[:, 1] * be
        sd = np.sqrt(np.maximum(var, 1e-30) * H_CPPI)
        p = np.where(cushion > 0, 2 * ndtr(-cushion / sd), 1.0)
        p[np.abs(books).sum(axis=1) == 0] = 0.0
        return largest(p <= gamma)
    return review


def match_chance(kept):
    """The rate at which a gate cut an order and the distribution of the fractions it kept (cut orders only)."""
    kept = np.asarray(kept, np.float64)
    cut = kept[kept < 1]
    values = GRID[1:]
    counts = np.array([np.isclose(cut, v).sum() for v in values], np.float64)
    probabilities = counts / counts.sum() if counts.sum() else np.full(len(values), 1 / len(values))
    return (float(len(cut) / len(kept)) if len(kept) else 0.0), values, probabilities


def chance_rng(seed, episode):
    return np.random.default_rng([seed, zlib.crc32(episode['account'].encode()), episode['episode']])


def arms(stage='main'):
    """(name, policy, options) of every arm. options: price / remainder / collateral keyword arguments."""
    P = LiqPolicy
    if stage == 'main':
        yield 'R0_as_traded', None, {}
        yield 'R0r_recorded', P(recorded=True), {}
        for f in (0.5, 0.25):
            yield f'R1_leg_f{int(f * 100)}', P(leg_stop=f), {}
        for phi in (0.25, 0.5):
            yield f'R1_acct_phi{int(phi * 100)}', P(stop=True, phi=phi), {}
        for N in (5, 10, 20, 50):
            yield f'R2_leg_N{N}', P(size=leg_cap(N)), {}
        for N in (5, 10, 20, 50):
            yield f'R2_acct_N{N}', P(size=account_cap(N)), {}
        yield 'R3_g75', P(size=no_adds_sinking(g=0.75)), {}
        yield 'R3_g50', P(size=no_adds_sinking(g=0.5)), {}
        yield 'R3_loss25', P(size=no_adds_sinking(loss=0.25)), {}
        for m in (0.02, 0.05):
            for cad in (15, 120):
                yield f'R4_m{int(m * 100)}_{cad}', P(leg_review=distance_monitor(m), review_minutes=cad), {}
        yield 'R5_first_book', P(size=first_book), {}
        yield 'R7a_N10_g50_f50', P(size=combine(leg_cap(10), no_adds_sinking(g=0.5)), leg_stop=0.5), {}
        yield 'R7b_N20_m5_15', P(size=leg_cap(20), leg_review=distance_monitor(0.05), review_minutes=15), {}
        yield 'R8_declared_stop', P(stop=True), {}
        yield 'R8_declared_stop_cppi1', P(stop=True, review=cppi_monitor(0.01)), {}
        # bracket: posted collateral scales with the admitted size
        for N in (5, 10, 20, 50):
            yield f'R2_leg_N{N}_scaled', P(size=leg_cap(N, scaled=True)), dict(collateral='scaled')
        yield 'R7a_N10_g50_f50_scaled', P(size=combine(leg_cap(10, scaled=True), no_adds_sinking(g=0.5)), leg_stop=0.5), dict(collateral='scaled')
        yield 'R7b_N20_m5_15_scaled', P(size=leg_cap(20, scaled=True), leg_review=distance_monitor(0.05), review_minutes=15), dict(collateral='scaled')
    elif stage == 'open':
        yield 'R0_as_traded_open', None, dict(price='open')
        yield 'R1_leg_f50_open', P(leg_stop=0.5), dict(price='open')
        yield 'R2_leg_N10_open', P(size=leg_cap(10)), dict(price='open')
        yield 'R4_m5_15_open', P(leg_review=distance_monitor(0.05), review_minutes=15), dict(price='open')
        yield 'R7a_N10_g50_f50_open', P(size=combine(leg_cap(10), no_adds_sinking(g=0.5)), leg_stop=0.5), dict(price='open')
