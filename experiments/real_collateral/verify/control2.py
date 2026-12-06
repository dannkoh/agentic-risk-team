"""Verifier's control: is the 'declared OR collateral' gain more than a tighter stop? Declared running-peak stops with lock
at rho in {15, 20, 30, 50}% (looser end of the frontier) on the builder's frictionless engine (CollReplay with a rho line), collateral destroyed by
the builder's hybrid(), so the arms are directly comparable with coll_* and both_* (same engine, same accounting).
Output verify/work/control-XXXXX.parquet. Usage: python -B control.py [n_shards]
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

EXP = REPO_ROOT + '/experiments/real_collateral'
sys.path.insert(0, EXP)
import run_shards as RS                    # noqa: E402  (builder's code, used read-only)
from legs import CollReplay                # noqa: E402
from common import CF, Policy              # noqa: E402

OUT = f'{EXP}/verify/work'
RHOS = (0.15, 0.20, 0.30, 0.50)


class RhoReplay(CollReplay):
    """CollReplay whose line is the declared running-peak line at rho instead of 10% (phi is a dummy that routes the
    builder's _check_line / _segment through _hit)."""

    def __init__(self, *a, rho=0.1, **k):
        super().__init__(*a, phi=0.0, **k)
        self.rho = rho

    def _hit(self, equity, peaks):
        return equity <= (1 - self.rho) * peaks


def shard(path):
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    rec = pd.read_parquet(f'{EXP}/work/records-{name}.parquet').sort_values(['account', 'episode', 'item'])
    grouped = {key: g.to_dict('records') for key, g in rec.groupby(['account', 'episode'], sort=False)}
    rows = []
    for e in pickle.load(open(path, 'rb')):
        legs = RS.ledger_of(grouped.get((e['account'], e['episode']), []))
        end_k = RS._P.index(e['end_ms']) - 1
        ledger_map = {r['item']: (f[0], f[1]) for lid, (leg, flows, states, rs) in legs.items() for f, r in zip(flows, rs)}
        items = [dict(r, _item=i) for i, r in enumerate(e['items'])]
        opens, closes, prior, funding = RS._P.window(e['start_ms'], e['end_ms'])
        for rho in RHOS:
            rp = RhoReplay(opens, closes, prior, e['start_ms'], e['capital'], rho=rho, ledger=ledger_map,
                           **RS.NO_FRICTION).run(items, funding, policy=Policy())
            s = rp.summary()
            held = {lid for lid, leg in rp.legs.items() if leg[2]}
            h = RS.hybrid(legs, set(rp.applied), rp.closed, held, end_k)
            rows.append(dict(account=e['account'], episode=e['episode'], arm=f'rho_{rho:g}', stopped_ms=s['stopped_ms'],
                             increase_orders=s['increase_orders'], cut_orders=s['cut_orders'], max_drawdown=s['max_drawdown'],
                             reached=s['first_breach_ms'] is not None, **h))
    pd.DataFrame(rows).to_parquet(f'{OUT}/control2-{name}.parquet')
    return name, len(rows)


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl'))
    if len(sys.argv) > 1:
        paths = paths[:int(sys.argv[1])]
    with ProcessPoolExecutor(2, initializer=RS._load) as pool:
        for name, n in pool.map(shard, paths):
            print(name, n, flush=True)
