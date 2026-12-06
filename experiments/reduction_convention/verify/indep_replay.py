"""Independent re-implementation of the 'notional' convention for the verifier.

Differences from run_arms.py ConventionReplay:
- the decrease is applied by the UNMODIFIED engine (super()._instruction) on a copy of the order whose
  fraction fields are replaced by the notional fraction (or full_close=True when capped), so the engine's own
  reduction arithmetic is used, not a re-implementation of it;
- the USD size is read from the 'notional' field (not delta_size_raw);
- policies are imported from the group's template scripts (behaviour_share.py, rule_frontier.py, cppi.py),
  not from run_arms.py's copies.
Writes one row per (episode, arm, convention) for conventions fraction and notional.
Usage: python -B indep_replay.py EPISODES_DIR OUT.parquet SHARD_STRIDE
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, REPO_ROOT + '/scripts')
sys.path.insert(0, REPO_ROOT + '/analysis')
from pretrade.fast_replay import Replay
from pretrade.accounts import EXCHANGE
from pretrade.system import Policy
import behaviour_share as BS, rule_frontier as RF, cppi as CP

C = DATA_ROOT + '/cf'
KL = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]


class Notional(Replay):
    def _instruction(self, r, k, t):
        if r['kind'] == 'decrease' and not r.get('full_close'):
            leg = self.legs.get(r['leg_id'])
            if leg is not None and leg[2]:
                held_usd = abs(leg[2]) * leg[3]
                f = float(r['notional']) / held_usd
                r = dict(r)
                if f >= 1 - 1e-12:
                    r['full_close'] = True
                else:
                    r['fraction_numerator_raw'], r['fraction_denominator_raw'] = repr(float(f)), '1'
        return super()._instruction(r, k, t)


def _load(*a):
    CP._load(*a)               # sets cppi's own _P and _COV
    global _P
    _P = CP._P


def arms(e):
    named, _ = BS.policies(e)
    yield 'as_traded', None
    yield 'stop', Policy()
    yield 'first_book', named['first_book']
    yield 'no_loss_adds', named['no_loss_adds']
    yield 'gross_1x', Policy(stop=False, size=RF.RULES['gross_1x']())
    yield 'stop+gross_1x', Policy(size=CP.gross_1x)
    yield 'lock_2%', Policy(stop=False, size=RF.RULES['lock_2%']())
    for g in (0.05, 0.01):
        yield f'stop+cppi_gate+monitor γ={g:.0%}', Policy(size=CP.cppi_gate(g), review=CP.cppi_monitor(g))


def _shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        if not any(r['kind'] == 'decrease' and not r.get('full_close') for r in e['items']):
            continue
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        for conv, cls in (('fraction', Replay), ('notional', Notional)):
            for arm, pol in arms(e):
                s = cls(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], funding, policy=pol).summary()
                rows.append(dict(account=e['account'], episode=e['episode'], convention=conv, policy=arm,
                                 reached=s['first_breach_ms'] is not None, max_drawdown=s['max_drawdown'],
                                 final_equity=s['final_equity'], exposure=s['exposure'], increases=s['increase_orders'],
                                 cut_orders=s['cut_orders']))
    return rows


if __name__ == '__main__':
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    paths = sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl'))[::int(sys.argv[3])]
    print('shards', [os.path.basename(p) for p in paths], flush=True)
    with ProcessPoolExecutor(2, initializer=_load, initargs=(KL, f'{C}/funding', to_ms('2024-06-29'), to_ms('2025-01-02'))) as pool:
        rows = [r for part in pool.map(_shard, paths) for r in part]
    pd.DataFrame(rows).to_parquet(sys.argv[2])
    print('rows', len(rows))
