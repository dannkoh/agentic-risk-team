"""Verifier: how robust is "46% of LOCK's removed exposure falls while the as-traded account is back above its line"?

Independent of engine.py: uses verify/independent_replay.Logged (base Replay + observation log).
For LOCK and RESTART, splits removed exposure (as-traded gross minus controlled gross, per minute) by the as-traded
state at that minute:
  above        e > 0.9 P (the builder's definition)
  above_5      e > 0.95 P (at most 5% below its running peak: well inside the mandate)
  above_rest   above at this minute and at every later minute of the episode (durably recovered)
  above_ends   above at this minute, in an episode whose as-traded account ends above its line
Trader-capped weights (min(1, 10/n) over all development episodes of the account, n from the as-traded parts).

Usage: python -B verify/interference_robustness.py OUT_PARQUET [--workers 2]
"""
import argparse
import glob
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import independent_replay as ir                     # noqa: E402
from pretrade.accounts import EXCHANGE              # noqa: E402
from pretrade.fast_replay import MINUTE, DRAWDOWN   # noqa: E402
from pretrade.system import Policy                  # noqa: E402


def run_shard(path):
    P = ir.cppi._P
    rows = []
    for ep in pickle.load(open(path, 'rb')):
        opens, closes, prior, funding = P.window(ep['start_ms'], ep['end_ms'])
        mk = lambda **kw: ir.Logged(opens, closes, prior, ep['start_ms'], ep['capital'], **EXCHANGE, **kw)  # noqa: E731
        base = mk().run(ep['items'], funding)
        G0, E0, P0, _, _ = base.minutes()
        valid = np.ones(len(G0), bool)
        if base.forced_exit_ms is not None:
            valid[(base.forced_exit_ms - ep['start_ms']) // MINUTE:] = False
        above = (E0 > (1 - DRAWDOWN) * P0) & valid
        above5 = (E0 > 0.95 * P0) & valid
        rest = np.flip(np.logical_and.accumulate(np.flip(above))) if len(above) else above
        ends = bool(above[-1]) if len(above) else True
        row = dict(account=ep['account'], episode=ep['episode'], exposure0=base.exposure)
        for name, kw in (('lock', {}), ('restart', dict(restart=True))):
            r = mk(**kw).run(ep['items'], funding, policy=Policy(stop=True))
            G = r.minutes()[0]
            rem = G0 - G
            row.update({f'{name}_removed': rem.sum(), f'{name}_above': rem[above].sum(), f'{name}_above5': rem[above5].sum(),
                        f'{name}_rest': rem[rest].sum(), f'{name}_ends': rem[above].sum() if ends else 0.0})
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--workers', type=int, default=2)
    a = ap.parse_args()
    paths = sorted(glob.glob(f'{ir.CF}/episodes/episodes-*.pkl'))
    t0 = time.time()
    with ProcessPoolExecutor(a.workers, initializer=ir.load, initargs=(ir.KLINES, ir.FUNDING, ir.START, ir.END)) as pool:
        d = pd.concat(list(pool.map(run_shard, paths)), ignore_index=True)
    d.to_parquet(a.out)
    n = d.groupby('account').size()
    w = (10 / n).clip(upper=1).reindex(d.account).to_numpy()
    E = w @ d.exposure0
    for arm in ('lock', 'restart'):
        R = w @ d[f'{arm}_removed']
        print(arm, f'removed {R / E:.4f} of as-traded exposure;',
              ', '.join(f'{k}: {w @ d[f"{arm}_{k}"] / E:.4f} ({w @ d[f"{arm}_{k}"] / R:.1%} of removal)'
                        for k in ('above', 'above5', 'rest', 'ends')))
    print(f'{len(d)} episodes, {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
