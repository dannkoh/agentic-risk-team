"""Refused orders that come back (Table 8, task 4): the fixed engine with resubmission of refused increase orders.

Every replay so far assumes that a refused order vanishes. GMX's own cancellations say that many traders place the
order again within minutes (refusal/estimate.py). ``ResubmitReplay`` is ``sim_engine_fixed.LiqReplay`` with one
addition: when the policy's size hook refuses an increase order in whole or in part, the refused remainder can be placed
again later, as a new increase order on the same leg. Three scenarios bracket each policy:

  vanish  the midterm's assumption: a refused order is gone (the plain engine; no resubmission).
  now     refused orders return at once: the refused remainder is placed one minute later and admitted in full,
          whatever the policy says (the trader routes round the refusal). The upper bracket.
  emp     refused orders return as GMX's refused traders did: with the probability estimated from the cancellations, the
          refused remainder is placed again after a delay drawn from the estimated delays, and it passes through the
          same policy again at that moment (so a gate may admit it if the position has become safer, or refuse it
          again, after which it vanishes). One resubmission per refused order.

The resubmitted order: size delta = the refused share of the original size delta; collateral = the original order's
collateral when the original was refused in full and nothing when it was partly admitted (the trader already posted the
full collateral with the admitted part, collateral='same'), so a resubmission that is admitted in full restores the
original order; execution at the Binance open of the resubmission minute; no top-up or withdrawal. An order that was
part of an open position (a partly admitted order, or a refused addition) returns only while that same position is still
open. Its collateral is in that position, so after a close or a liquidation it would open a new position with none, which
the venue liquidates at once. The order's
policy-independent inputs (hour, volatility, fee, trader history, ...) are those of the original order. Lock refusals
after an account stop are not resubmitted (the stop's lock is a refusal of a different kind and stays vanishing).

Cost accounting is per original order: increase_orders and increase_notional count original orders only; an order is
'refused' (cut_orders) when its notional was not admitted in full after any resubmission, and cut_notional is the
original notional never admitted. Exposure (notional x minutes held) comes from the engine as before, so the exposure a
refusal removes shrinks when the order comes back.

Random draws are common across arms: whether an order returns and after how long depends only on (account, episode,
item), so two policies that refuse the same order see the same trader response.
"""
import heapq
import zlib

import numpy as np

import policy_lib as pl

se = pl.se
MINUTE = se.MINUTE
SYN = 10_000_000          # synthetic item id = SYN + original item (one resubmission per original order)
SCENARIOS = ('vanish', 'now', 'emp')


def draws(episode, item):
    """(u_return, u_delay) for one original order, the same under every policy."""
    rng = np.random.default_rng([zlib.crc32(episode['account'].encode()), int(episode['episode']), int(item), 17])
    return rng.random(2)


class ResubmitReplay(se.LiqReplay):
    def __init__(self, *a, scenario='vanish', ret=None, ei=None, episode=None, **kw):
        super().__init__(*a, **kw)
        self.recs = dict(self.recs)              # synthetic records stay in this replay
        self.scenario, self.ret, self.ei, self.episode = scenario, ret, ei, episode
        self.resub_scheduled = self.resub_admitted = self.resub_dropped = 0
        self.resub_admitted_notional = 0.0

    # ----- scheduling -----
    def _schedule(self, r, k, t, keep):
        orig = r['_item']
        if self.scenario == 'now':
            delay = 1
        else:
            u_ret, u_del = draws(self.episode, orig)
            if u_ret >= self.ret['p_return']:
                return
            d = self.ret['delays_min']
            delay = max(int(d[min(int(u_del * len(d)), len(d) - 1)]), 1)
        t2 = t + delay * MINUTE
        if t2 >= self.start + self.n * MINUTE:
            return
        syn = SYN + orig
        info = dict(self.recs[orig])
        info.update(dS=info['dS'] * (1 - keep), order_coll=info['order_coll'] if keep <= 0 else 0.0, topup=0.0, withdraw=0.0,
                    win=0.0, p_exec=np.nan, first=False, pre_size=np.nan, st={})
        self.recs[syn] = info
        if self.ei is not None and orig in self.ei.item and syn not in self.ei.item:
            self.ei.item[syn] = self.ei.item[orig]
        rr = dict(r, _item=syn, notional=float(r['notional']) * (1 - keep), decision_time_ms=t2, _resub=True,
                  _orig_full=keep <= 0, _home=self._open_life(info['leg_id']))
        self._by_time.setdefault(t2, []).append(rr)
        if t2 not in self._pushed:
            self._pushed.add(t2)
            heapq.heappush(self._heap, t2)
        self.resub_scheduled += 1

    def _open_life(self, leg_id):
        """Which position of the leg is open now (its life number), or None when none is."""
        L = self.current_leg(leg_id)
        return L['life'] if L is not None and L['S'] > 0 else None

    def _instruction(self, r, k, t):
        if r.get('_resub') and r['_home'] is not None and self._open_life(self.recs[r['_item']]['leg_id']) != r['_home']:
            self.resub_dropped += 1          # the position this order belonged to has closed: nothing is left to add to
            return
        if not r.get('_resub'):
            n = len(self.kept)
            super()._instruction(r, k, t)
            if (self.scenario != 'vanish' and r['kind'] == 'increase' and len(self.kept) > n and self.kept[-1] < 1
                    and r['_item'] in self.recs and r['_item'] < SYN):
                self._schedule(r, k, t, self.kept[-1])
            return
        # a resubmitted remainder: counters are kept per original order
        snap = (self.increases, self.increase_notional, self.cut_orders, self.cut_notional, self.refused, len(self.kept),
                len(self.applied))
        size = None
        if self.scenario == 'now' and self.policy is not None:
            size, self.policy.size = self.policy.size, None
        try:
            super()._instruction(r, k, t)
        finally:
            if size is not None:
                self.policy.size = size
        keep = self.kept[-1] if len(self.kept) > snap[5] else 1.0
        admitted = float(r['notional']) * keep if len(self.applied) > snap[6] else 0.0
        self.increases, self.increase_notional, self.cut_orders, self.cut_notional, self.refused = snap[:5]
        del self.kept[snap[5]:]
        if admitted > 0:
            self.resub_admitted += 1
            self.resub_admitted_notional += admitted
            self.cut_notional -= admitted
            if admitted >= float(r['notional']) * (1 - 1e-9):
                self.cut_orders -= 1
                self.refused -= int(r['_orig_full'])

    # ----- sim_engine_fixed.LiqReplay.run with a time heap, so resubmissions can be added while replaying -----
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
        self._by_time = by_time
        self._pushed = {t for t in set(by_time) | set(settle) | reviews if self.start <= t < end}
        self._heap = sorted(self._pushed)
        i = 0
        while self._heap:
            t = heapq.heappop(self._heap)
            k = (t - self.start) // MINUTE
            i = self._segment(i, k)
            if stop_at_forced_exit and self.forced_exit_ms is not None:
                return self._end()
            if i > k:
                continue
            if t in settle:
                completed = self.closes[k - 1] if k else self.prior_close
                for f in settle[t]:
                    asset = se.ASSETS[f['asset']]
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
            for r in list(by_time.get(t, [])):
                self._instruction(r, k, t)
            equity, gross = self._value(prices)
            self._observe(np.array([t]), np.array([equity]), np.array([gross]))
            self._check_line(prices, t)
            self._leg_events_at(k, 'post')
            self.exposure += self._value(prices)[1]
            i = k + 1
        self._segment(i, self.n)
        return self._end()

    def summary(self):
        s = super().summary()
        s.update(resub_scheduled=self.resub_scheduled, resub_admitted=self.resub_admitted, resub_dropped=self.resub_dropped,
                 resub_admitted_notional=self.resub_admitted_notional)
        return s


def replay_episode(episode, policy, scenario='vanish', ret=None, ei=None, recs=None, c=None, return_replay=False):
    """sim_engine_fixed.replay_episode with the resubmission scenario (defaults: price 'hl', remainder 'main',
    collateral 'same', no account friction, 60 late minutes)."""
    c = c or se.ctx()
    if recs is None:
        recs = se.prepare_records(episode, c=c)
    items = [dict(r, _item=i) for i, r in enumerate(episode['items'])]
    end_ms = min(episode['end_ms'] + se.LATE * MINUTE, se.rc.END_MS)
    opens, closes, prior, funding = c.P.window(episode['start_ms'], end_ms)
    k0 = c.P.index(episode['start_ms'])
    k1 = k0 + len(opens)
    rp = ResubmitReplay(opens, closes, prior, episode['start_ms'], episode['capital'], c.P.highs[k0:k1], c.P.lows[k0:k1], k0,
                        recs, c, price='hl', remainder='main', collateral='same', scenario=scenario, ret=ret, ei=ei,
                        episode=episode, **se.NO_FRICTION)
    rp.run(items, funding, policy=policy)
    s = rp.summary()
    return (s, rp) if return_replay else s
