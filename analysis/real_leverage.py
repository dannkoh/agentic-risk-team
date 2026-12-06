"""The real-leverage cap on the development episodes: each order cut so the leg stays within N times the
collateral the trader posted on GMX, with and without the stop. Also re-records as traded and the stop so every
arm carries the recorded GMX liquidations it still held and the notional they closed.

Usage: python real_leverage.py EPISODES_DIR OUT.parquet [WORKERS]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                         # noqa: E402
from pretrade.fast_replay import Replay                               # noqa: E402
from pretrade.accounts import EXCHANGE                                # noqa: E402
from pretrade.system import Policy, REAL_LEVERAGE_CAPS, real_leverage_cap  # noqa: E402

_P = None


def _load(*a):
    global _P
    _P = MinutePrices(*a)


def rungs():
    yield 'as_traded', None
    yield 'stop', Policy()
    for cap in REAL_LEVERAGE_CAPS:
        yield f'real_cap_{cap:g}x', Policy(stop=False, size=real_leverage_cap(cap))
        yield f'stop+real_cap_{cap:g}x', Policy(size=real_leverage_cap(cap))


def _shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        for name, policy in rungs():
            s = Replay(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(e['items'], funding, policy=policy).summary()
            rows.append(dict(account=e['account'], episode=e['episode'], policy=name, capital=e['capital'],
                             reached=s['first_breach_ms'] is not None, max_drawdown=s['max_drawdown'],
                             forced=s['forced_exit_ms'] is not None, stopped=s['stopped_ms'] is not None,
                             liquidations=s['liquidations'], liquidated_notional=s['liquidated_notional'],
                             ret=s['final_equity'] / e['capital'] - 1, loss_usd=max(0.0, e['capital'] - s['final_equity']),
                             exposure=s['exposure'], cut=s['cut_notional'], increases=s['increase_orders'],
                             cut_orders=s['cut_orders'], monitor_cut=s['monitor_cut']))
    return rows


if __name__ == '__main__':
    C = DATA_ROOT + '/cf'
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    kl = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    paths = sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl'))
    with ProcessPoolExecutor(workers, initializer=_load, initargs=(kl, f'{C}/funding', to_ms('2024-06-29'), to_ms('2025-01-02'))) as pool:
        rows = [r for part in pool.map(_shard, paths) for r in part]
    d = pd.DataFrame(rows)
    d.to_parquet(sys.argv[2])
    base = d[d.policy == 'as_traded']
    n = base.groupby('account').size()
    E0, I0, L0 = base.exposure.sum(), base.increases.sum(), base.liquidated_notional.sum()

    def q(x, w, p):
        o = np.argsort(x); c = np.cumsum(w[o]) / w.sum(); return float(x[o][np.searchsorted(c, p)])

    out = []
    for name, g in d.groupby('policy', sort=False):
        w = np.minimum(1.0, 10 / g['account'].map(n).to_numpy()); dd = g.max_drawdown.to_numpy()
        out.append(dict(policy=name, reached=np.average(g.reached, weights=w), depth=np.average(np.maximum(dd - .1, 0), weights=w),
                        p99=q(dd, w, .99), loss_musd=g.loss_usd.sum() / 1e6, mean_ret=np.average(g.ret, weights=w),
                        orders_cut=g.cut_orders.sum() / I0, exposure_removed=1 - g.exposure.sum() / E0,
                        liq_per_episode=np.average(g.liquidations, weights=w), liq_episodes=np.average(g.liquidations > 0, weights=w),
                        liquidated_notional_vs_traded=g.liquidated_notional.sum() / L0))
    pd.set_option('display.width', 250)
    print(pd.DataFrame(out).round(4).to_string(index=False))
