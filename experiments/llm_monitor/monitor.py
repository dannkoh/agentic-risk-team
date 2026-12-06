"""Replay hooks: the deterministic monitor and the monitoring agent, as ``leg_review`` hooks of the fixed engine.

At each review both read one snapshot (``state.review_state``) taken before any position of that review is cut:
* deterministic monitor: keep the admissible tenth (barrier probability within gamma; 0 = close);
* agent monitor: ask the monitoring agent (agents.monitor_agent) and apply continue (keep 1), reduce (keep the
  admissible tenth) or close (keep 0). No answer, an invalid answer or a usage limit -> the deterministic keep.
Positions at the exit threshold are closed without asking. ``TradeRecorder`` is a size hook that admits every order
in full and remembers the latest one, so the agent can see what the trader just did.
"""
import json

import state as ST

MINUTE = 60_000


class TradeRecorder:
    def __init__(self):
        self.last = None

    def __call__(self, replay, r, k, t, notional):
        info = replay.recs[r['_item']]
        L = replay.current_leg(info.get('leg_id'))
        self.last = dict(t=t, notional_usd=round(float(notional), 2),
                         collateral_usd=round(float(info.get('order_coll', 0.0) or 0.0), 2),
                         adds_to_held_position=bool(L is not None and L['S'] > 0))
        return 1.0

    def view(self, t):
        if self.last is None:
            return None
        return dict({k: v for k, v in self.last.items() if k != 't'}, minutes_ago=int((t - self.last['t']) // MINUTE))


class _Snapshot:
    def __init__(self):
        self.rid = self.t = None
        self.keeps = {}

    def fresh(self, replay, t):
        if self.rid == id(replay) and self.t == t:
            return False
        self.rid, self.t = id(replay), t
        return True


class Stats:
    def __init__(self):
        self.reviews = self.asked = self.legs = self.agent_legs = self.fallback_legs = self.fallback_undid_continue = 0
        self.status = {}

    def add(self, o):
        for k in ('reviews', 'asked', 'legs', 'agent_legs', 'fallback_legs', 'fallback_undid_continue'):
            setattr(self, k, getattr(self, k) + getattr(o, k))
        for s, n in o.status.items():
            self.status[s] = self.status.get(s, 0) + n

    def as_dict(self):
        return dict(reviews=self.reviews, asked=self.asked, legs=self.legs, agent_legs=self.agent_legs,
                    fallback_legs=self.fallback_legs, fallback_undid_continue=self.fallback_undid_continue,
                    **{f'status_{s}': n for s, n in self.status.items()})


def deterministic_monitor(gamma, exit_f=None, on_review=None):
    """``on_review(replay, k, t, state)``: optional callback (used to record the reference policy's decisions)."""
    snap = _Snapshot()

    def leg_review(replay, key, L, k, t):
        if snap.fresh(replay, t):
            st = ST.review_state(replay, k, t, gamma, exit_f)
            snap.keeps = {lg['key']: (0.0 if lg['forced'] else lg['keep']) for lg in st['legs']}
            if on_review:
                on_review(replay, k, t, st)
        return snap.keeps.get(key, 1.0)
    return leg_review


def recording_monitor(gamma, exit_f, on_review):
    """Never cuts anything. Shows ``on_review`` what the rule would have done, so the outcome of leaving it alone is seen."""
    snap = _Snapshot()

    def leg_review(replay, key, L, k, t):
        if snap.fresh(replay, t):
            on_review(replay, k, t, ST.review_state(replay, k, t, gamma, exit_f))
        return 1.0
    return leg_review


def agent_monitor(gamma, ask, trades, exit_f=None, screen=None, stats=None, log_path=None, episode_id='', trader_id=None):
    """``ask(replay, k, t, state, trade) -> (MonitorDecision | None, log)``; None for an offline run (always falls
    back, so the arm must equal the deterministic monitor). ``screen``: ask only when some position's barrier
    probability is at least this, otherwise keep the deterministic decision (a cost control)."""
    snap = _Snapshot()
    stats = stats if stats is not None else Stats()
    previous = {}                  # position tag -> the agent's last answer in this episode

    def decide(replay, k, t):
        st = ST.review_state(replay, k, t, gamma, exit_f)
        st['trader_id'] = trader_id
        st['previous'] = {tag: dict({k2: v for k2, v in p.items() if k2 != 't'}, minutes_ago=int((t - p['t']) // MINUTE)) for tag, p in previous.items()}
        stats.reviews += 1
        stats.legs += len(st['legs'])
        keeps = {lg['key']: 0.0 for lg in st['legs'] if lg['forced']}
        open_legs = [lg for lg in st['legs'] if not lg['forced']]
        if not open_legs:
            return keeps
        out, log = None, dict(status='offline')
        if ask is not None and (screen is None or max(lg['p'] for lg in open_legs) >= screen):
            stats.asked += 1
            out, log = ask(replay, k, t, st, trades.view(t))
        elif ask is not None:
            log = dict(status='screened')
        stats.status[log['status']] = stats.status.get(log['status'], 0) + 1
        chosen = {d.leg: d for d in out.decisions} if out is not None else {}
        rows = []
        for lg in open_legs:
            d = chosen.get(lg['tag'])
            keep = lg['keep'] if d is None else {'continue': 1.0, 'reduce': lg['keep'], 'close': 0.0}[d.action]
            if d is None:
                stats.fallback_legs += 1
                stats.fallback_undid_continue += int(keep < 1 and previous.get(lg['tag'], {}).get('action') == 'continue')
            else:
                stats.agent_legs += 1
                previous[lg['tag']] = dict(t=t, action=d.action, reason=d.reason)
            keeps[lg['key']] = keep
            rows.append(dict(leg=lg['tag'], keep=keep, deterministic_keep=lg['keep'], p=lg['p'],
                             action=d.action if d else None, reason=d.reason if d else None))
        if log_path and log['status'] != 'offline':
            with open(log_path, 'a') as f:
                f.write(json.dumps(dict(episode=episode_id, t=t, decisions=rows, **log), default=str) + '\n')
        return keeps

    def leg_review(replay, key, L, k, t):
        if snap.fresh(replay, t):
            snap.keeps = decide(replay, k, t)
        return snap.keeps.get(key, 1.0)
    return leg_review


def policy(se, leg_review, trades, review_minutes, exit_f):
    """The engine policy: the trade recorder (admits every order), the monitor and the exit-threshold stop."""
    return se.LiqPolicy(size=trades, leg_review=leg_review, review_minutes=review_minutes, leg_stop=exit_f)
