"""Verifier's robustness probe (beyond the task's specification): 'notional_reject'.

Same as the 'notional' convention (a recorded partial decrease closes its recorded USD size of the replay leg's
entry-cost USD), except where that USD exceeds what the replay leg holds: GMX V1 (Vault.decreasePosition requires
size >= sizeDelta) and V2 market decreases (order type 4; DecreasePositionUtils reverts on an oversized market
decrease) are REJECTED (nothing is closed), while V2 limit / take-profit (5) and stop-loss (6) decreases are capped
at the leg, as in 'notional'. Our reading of the GMX contracts, not verified against chain data here.
Only episodes with a partial decrease are replayed; the others cannot differ and are copied from rows.parquet.
Policies come from the group's template scripts. Usage: python -B reject_probe.py EPISODES_DIR ROWS OUT.parquet
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob, pickle, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, REPO_ROOT + '/scripts')
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pretrade.fast_replay import Replay
from pretrade.accounts import EXCHANGE
import indep_replay as IR


class NotionalReject(Replay):
    rejected = 0

    def _instruction(self, r, k, t):
        if r['kind'] == 'decrease' and not r.get('full_close'):
            leg = self.legs.get(r['leg_id'])
            if leg is not None and leg[2]:
                f = float(r['notional']) / (abs(leg[2]) * leg[3])
                r = dict(r)
                if f >= 1 - 1e-12:
                    if r['protocol'] == 'v1' or str(r.get('source_order_type')) == '4':
                        self.rejected += 1
                        return
                    r['full_close'] = True
                else:
                    r['fraction_numerator_raw'], r['fraction_denominator_raw'] = repr(float(f)), '1'
        return super()._instruction(r, k, t)


def _shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        if not any(r['kind'] == 'decrease' and not r.get('full_close') for r in e['items']):
            continue
        opens, closes, prior, funding = IR._P.window(e['start_ms'], e['end_ms'])
        for arm, pol in IR.arms(e):
            rep = NotionalReject(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], funding, policy=pol)
            s = rep.summary()
            rows.append(dict(account=e['account'], episode=e['episode'], convention='notional_reject', policy=arm,
                             capital=e['capital'], reached=s['first_breach_ms'] is not None, max_drawdown=s['max_drawdown'],
                             final_equity=s['final_equity'], ret=s['final_equity'] / e['capital'] - 1,
                             loss_usd=max(0.0, e['capital'] - s['final_equity']), exposure=s['exposure'],
                             increases=s['increase_orders'], cut_orders=s['cut_orders'], rejected=rep.rejected))
    return rows


if __name__ == '__main__':
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    paths = sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl'))
    with ProcessPoolExecutor(2, initializer=IR._load, initargs=(IR.KL, f'{IR.C}/funding', to_ms('2024-06-29'), to_ms('2025-01-02'))) as pool:
        new = pd.DataFrame([r for part in pool.map(_shard, paths) for r in part])
    base = pd.read_parquet(sys.argv[2], columns=['account', 'episode', 'convention', 'policy', 'capital', 'reached', 'max_drawdown',
                                                 'final_equity', 'ret', 'loss_usd', 'exposure', 'increases', 'cut_orders'])
    base = base[base.convention == 'fraction']
    keyed = new.set_index(['account', 'episode', 'policy'])
    rest = base.set_index(['account', 'episode', 'policy']).drop(index=keyed.index, errors='ignore').reset_index()
    out = pd.concat([rest.assign(convention='notional_reject', rejected=0), new], ignore_index=True)
    out.to_parquet(sys.argv[3])
    print('replayed rows', len(new), 'total', len(out), 'rejected orders', int(new.rejected.sum()))
