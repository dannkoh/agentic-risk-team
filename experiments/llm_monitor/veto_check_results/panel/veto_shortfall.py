"""Run from llm_monitor/ on the cluster (SCRIPT=veto_check_results/panel/<this file> with job_veto_check.sbatch): veto_check.py with the venue's shortfall logged at each simulated liquidation.

shortfall       sum over venue liquidations of max(-remaining, 0) at the price the venue check used (the minute's
                adverse extreme under price='hl'): an upper bound on what the pool would be short.
shortfall_open  the same at the minute open.
Nothing else changes: every other outcome must equal veto_check.py's.
"""
import multiprocessing
import os
import sys

multiprocessing.set_start_method('fork')
sys.path.insert(0, os.getcwd())
import veto_check as V          # noqa: E402

se = V.se
_liq, _sum = se.LiqReplay._venue_liquidate, se.LiqReplay.summary


def venue_liquidate(self, L, k, rem_open, thr):
    a, side, S = L['a'], L['side'], L['S']
    ph = self.opens[k, a] if self.price_mode == 'open' else (self.lows if side > 0 else self.highs)[k, a]
    if L['u'] is None:
        cv = L['C']
    elif L['u'] == a:
        cv = L['C'] * ph / L['uref']
    else:
        cv = self._coll_val(L, k)
    rem = cv + side * S * (ph / L['E'] - 1) - self._feerate(L) * S - self._accrued_at(L, k)
    self.shortfall = getattr(self, 'shortfall', 0.0) + max(-float(rem), 0.0)
    self.shortfall_open = getattr(self, 'shortfall_open', 0.0) + max(-float(rem_open), 0.0)
    return _liq(self, L, k, rem_open, thr)


def summary(self):
    s = _sum(self)
    s['shortfall'], s['shortfall_open'] = getattr(self, 'shortfall', 0.0), getattr(self, 'shortfall_open', 0.0)
    return s


se.LiqReplay._venue_liquidate, se.LiqReplay.summary = venue_liquidate, summary
V.OUTCOMES = V.OUTCOMES + ('shortfall', 'shortfall_open', 'destroyed_on_liquidated', 'liq_coll', 'liq_size')
V.main()
