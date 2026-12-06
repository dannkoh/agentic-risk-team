"""Run from llm_monitor/ on the cluster (SCRIPT=veto_check_results/panel/<this file> with job_veto_check.sbatch): veto_check.py with re-entry positions counted.

A re-entry is a position the engine opens from a recorded ADD to a position the engine no longer holds (the monitor,
the exit stop or a simulated liquidation closed it earlier than the record did). It is opened with that order's size
and collateral alone. Counted per arm: such positions, those opened above 50x, their venue liquidations and the
collateral lost on them. Nothing else changes: every other outcome must equal veto_check.py's.
"""
import multiprocessing
import os
import sys

multiprocessing.set_start_method('fork')
sys.path.insert(0, os.getcwd())
import veto_check as V          # noqa: E402

se = V.se
R = se.LiqReplay
_inc, _liq, _sum = R._apply_increase, R._venue_liquidate, R.summary


def apply_increase(self, r, k, t, f):
    info = self.recs[r['_item']]
    reentry = (not info['carry_in'] and info['simulable'] and f > 0 and self.current_leg(info['leg_id']) is None
               and not (info['first'] or info['pre_size'] <= 0))
    _inc(self, r, k, t, f)
    if reentry:
        L = self.current_leg(info['leg_id'])
        if L is not None:
            L['reentry'] = True
            self.re_legs = getattr(self, 're_legs', 0) + 1
            if L['S_open'] > 50 * max(L['C_open'], 1e-9):
                self.re_legs_50x = getattr(self, 're_legs_50x', 0) + 1


def venue_liquidate(self, L, k, rem_open, thr):
    if L.get('reentry'):
        self.re_liq = getattr(self, 're_liq', 0) + 1
    return _liq(self, L, k, rem_open, thr)


def summary(self):
    s = _sum(self)
    s.update(re_legs=getattr(self, 're_legs', 0), re_legs_50x=getattr(self, 're_legs_50x', 0), re_liq=getattr(self, 're_liq', 0),
             re_destroyed=sum(max(L['win'] - L['wout'], 0.0) for L in self.done if L.get('reentry')),
             re_posted=sum(L['win'] for L in self.done if L.get('reentry')))
    return s


R._apply_increase, R._venue_liquidate, R.summary = apply_increase, venue_liquidate, summary
V.OUTCOMES = V.OUTCOMES + ('re_legs', 're_legs_50x', 're_liq', 're_destroyed', 're_posted', 'legs')
V.main()
