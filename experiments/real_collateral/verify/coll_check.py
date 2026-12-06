"""Verifier: an independent implementation of the collateral stop (and declared-or-collateral stop) at phi = 50%.

Design differs from the builder's CollReplay on purpose:
* K comes from my own record parse (indep.record): wallet in = deposit at increases (no revealed top-ups),
  wallet out = (pre - post collateral) + executed pnlUsd at V2 reductions (remainder returned at a V2 liquidation),
  V1: pre - post + realised pnl - fee, 0 at a liquidation.
* Pass 1 runs the UNMODIFIED Replay as traded with no exchange margin rules and traces every mark (equity, running peak,
  K, held); the stop time tau is the first mark where the account holds a book and equity - capital <= -phi K
  (or also equity <= 0.9 peak for 'both').
* Pass 2 replays with Policy(stop=False) and flattens exactly at tau (the lock then refuses later increases), so
  the arm's applied records and the legs it closes come from the base engine.
* Collateral destroyed by USD conservation (indep.destroyed), legs closed at tau valued without holding cost.
Output verify/work/collcheck-XXXXX.parquet.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import indep
from indep import CF, MINUTE, Policy, Replay, destroyed, record

OUT = REPO_ROOT + '/experiments/real_collateral/verify/work'
FREE = dict(initial=-np.inf, maintenance=-np.inf)
PHI = 0.5


def flows(x):
    if x['kind'] == 'increase':
        return x['deposit'], 0.0
    if x['kind'] == 'source_liquidation':
        return 0.0, (max(x['pre_coll'] + x['pnl'], 0.0) if x['proto'] == 'v2' else 0.0)
    return 0.0, max(x['pre_coll'] - x['coll'] + x['pnl'] - (x['charges'] if x['proto'] == 'v1' else 0.0), 0.0)


class Trace(Replay):
    def __init__(self, *a, flow=None, **k):
        super().__init__(*a, **k)
        self.flow, self.nc, self.K, self.marks, self.phase = flow, 0.0, 0.0, [], 'pre'

    def _instruction(self, r, k, t):
        leg = self.legs.get(r['leg_id'])
        q0, n0 = (leg[2] if leg else 0.0), len(self.states)
        super()._instruction(r, k, t)
        if self.legs[r['leg_id']][2] != q0 or len(self.states) != n0:
            win, wout = self.flow.get(r['_i'], (0.0, 0.0))
            self.nc += win - wout
            self.K = max(self.K, self.nc)
        self.phase = 'post'

    def _observe(self, times_ms, equity, gross):
        peaks = np.maximum.accumulate(np.maximum(equity, self.peak))
        held = self.held()
        for t, e, p in zip(times_ms, equity, peaks):
            self.marks.append((int(t), float(e), float(p), self.K, held, self.phase))
        self.phase = 'pre'
        super()._observe(times_ms, equity, gross)


class StopAt(Replay):
    """Flatten at tau: at the mark (pre / post the minute's instructions) or inside a marked segment."""

    def __init__(self, *a, tau=None, phase=None, **k):
        super().__init__(*a, **k)
        self.tau, self.tphase, self.calls, self.app, self.shut = tau, phase, {}, set(), {}

    def _instruction(self, r, k, t):
        leg = self.legs.get(r['leg_id'])
        q0 = leg[2] if leg else 0.0
        super()._instruction(r, k, t)
        if self.legs[r['leg_id']][2] != q0:
            self.app.add(r['_i'])

    def _close_all(self, prices, time_ms, forced=True):
        for lid, leg in self.legs.items():
            if leg[2]:
                self.shut[lid] = (int(time_ms), np.array(prices, float))
        super()._close_all(prices, time_ms, forced)

    def _check_line(self, prices, time_ms):
        n = self.calls.get(time_ms, 0)
        self.calls[time_ms] = n + 1
        if self.tau is not None and time_ms == self.tau and self.stopped_ms is None and self.held() \
                and (('pre', 'post')[min(n, 1)] == self.tphase):
            self._flatten(prices, time_ms)

    def _segment(self, i0, i1):
        if self.tau is None or self.stopped_ms is not None:
            return super()._segment(i0, i1)
        kt = (self.tau - self.start) // MINUTE
        if self.tphase == 'seg' and i0 <= kt < i1 and self.held():
            super()._segment(i0, kt + 1)
            self._flatten(self.opens[kt], self.tau)
            return kt + 1
        return super()._segment(i0, i1)


def shard(path):
    P = indep.P
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    rows = []
    for e in pickle.load(open(path, 'rb')):
        items = [dict(r, _i=i) for i, r in enumerate(e['items'])]
        recs, flow = [], {}
        for i, r in enumerate(e['items']):
            if r['fill_eligible']:
                x = record(r)
                x['pre_coll'] = (x['pre_tok'] * x['cprice']) if x['proto'] == 'v2' else int(r.get('source_pre_collateral_raw') or 0) / 1e30
                k = (x['t_src'] - P.first_ms) // MINUTE
                x['uref'] = P.opens[k, x['under']] if x['under'] >= 0 else 1.0
                recs.append((i, x))
                flow[i] = flows(x)
        first_inc = {}
        for i, x in recs:
            first_inc.setdefault(x['leg'], x['kind'])
        for i, x in recs:                                  # carry-in legs: the engine never applies them; ignore
            if first_inc[x['leg']] != 'increase':
                flow[i] = (0.0, 0.0)
        opens, closes, prior, funding = P.window(e['start_ms'], e['end_ms'])
        end_prices = P.opens[(e['end_ms'] - P.first_ms) // MINUTE - 1]
        tr = Trace(opens, closes, prior, e['start_ms'], e['capital'], flow=flow, **FREE).run(items, funding)
        liq = [x['t_src'] for i, x in recs if x['kind'] == 'source_liquidation' and first_inc[x['leg']] == 'increase']
        out = dict(account=e['account'], episode=e['episode'], n_liq=len(liq))
        for arm in ('coll', 'both'):
            tau = phase = None
            for t, eq, pk, K, held, ph in tr.marks:
                hit = (K > 0 and eq <= e['capital'] - PHI * K) or (arm == 'both' and eq <= 0.9 * pk)
                if held and hit:
                    tau, phase = t, ph
                    break
            # a segment mark ('pre' phase recorded by _segment calls) at a minute with no event is a 'seg' stop
            if tau is not None and phase == 'pre':
                ev_times = {int(r['decision_time_ms']) for r in e['items'] if r['fill_eligible']} | {f['time_ms'] for f in funding}
                if tau not in ev_times:
                    phase = 'seg'
            sp = StopAt(opens, closes, prior, e['start_ms'], e['capital'], tau=tau, phase=phase, **FREE).run(
                items, funding, policy=Policy(stop=False))
            s = sp.summary()
            d, _ = destroyed(recs, sp.app, sp.shut, end_prices)
            out.update({f'{arm}_tau': tau, f'{arm}_stopped': s['stopped_ms'], f'{arm}_destroyed': d,
                        f'{arm}_cut': s['cut_orders'], f'{arm}_inc': s['increase_orders'],
                        f'{arm}_avoided': sum(s['stopped_ms'] is not None and s['stopped_ms'] <= (t // MINUTE) * MINUTE for t in liq)})
        rows.append(out)
    pd.DataFrame(rows).to_parquet(f'{OUT}/collcheck-{name}.parquet')
    return name, len(rows)


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl'))
    if len(sys.argv) > 1:
        paths = paths[:int(sys.argv[1])]
    with ProcessPoolExecutor(2, initializer=indep._load) as pool:
        for name, n in pool.map(shard, paths):
            print(name, n, flush=True)
