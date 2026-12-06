"""Verifier: independent re-implementation of the stop variants and the within-mandate pairing on a shard subset.

Does NOT import engine.py or run_arms.py. Uses the unmodified pretrade.fast_replay.Replay plus a logging hook on
_observe, its own RESTART / COOLOFF subclass, and cppi.py's own gate and monitor (H = 120 hard-coded there) for
the CPPI review-interval arms. Per-minute gross / equity / peak are rebuilt from the chronological _observe log.

Usage: python -B verify/independent_replay.py OUT_DIR --shards 12 --seed 7 --workers 2
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse
import glob
import importlib.util
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.accounts import EXCHANGE                     # noqa: E402
from pretrade.fast_replay import MINUTE, DRAWDOWN, Replay  # noqa: E402
from pretrade.system import Policy                         # noqa: E402

spec = importlib.util.spec_from_file_location('cppi_orig', REPO_ROOT + '/analysis/cppi.py')
cppi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cppi)

CF = DATA_ROOT + '/cf'
KLINES = [f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
FUNDING = f'{CF}/funding_2024'
to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)  # noqa: E731
START, END = to_ms('2024-06-29'), to_ms('2025-01-01')


class Logged(Replay):
    """Base engine; every observation is logged in order. Optional restart / cool-off after a stop."""

    def __init__(self, *a, restart=False, cool=None, **k):
        super().__init__(*a, **k)
        self.log_t, self.log_e, self.log_g = [], [], []
        self.restart, self.cool, self.nstops, self.cool_end = restart, cool, 0, None
        self.first_stop = None

    def _observe(self, times_ms, equity, gross):
        self.log_t.append(np.asarray(times_ms, np.int64).copy())
        self.log_e.append(np.asarray(equity, float).copy())
        self.log_g.append(np.asarray(gross, float).copy())
        super()._observe(times_ms, equity, gross)

    def _flatten(self, prices, time_ms):
        super()._flatten(prices, time_ms)
        self.nstops += 1
        if self.first_stop is None:
            self.first_stop = time_ms
        if self.restart:
            self.peak = self.equity          # re-arm from the equity after the flatten
            if self.cool is None:
                self.stopped_ms = None
            else:
                self.cool_end = time_ms + self.cool * MINUTE

    def _instruction(self, r, k, t):
        if self.cool_end is not None and t >= self.cool_end:
            self.stopped_ms, self.cool_end = None, None
        super()._instruction(r, k, t)

    def minutes(self):
        """Per-minute gross (last observation in the minute; 0 if unobserved), equity, overall peak."""
        n = self.n
        t = np.concatenate(self.log_t) if self.log_t else np.zeros(0, np.int64)
        e = np.concatenate(self.log_e) if self.log_e else np.zeros(0)
        g = np.concatenate(self.log_g) if self.log_g else np.zeros(0)
        k = (t - self.start) // MINUTE
        peak = np.maximum.accumulate(np.maximum(e, self.capital)) if len(e) else e
        G = np.zeros(n)
        E = np.full(n, np.nan)
        P = np.full(n, np.nan)
        # last observation per minute
        if len(k):
            last = np.r_[k[1:] != k[:-1], True]
            G[k[last]] = g[last]
            E[k[last]] = e[last]
            P[k[last]] = peak[last]
        # carry equity and peak forward over unobserved minutes
        s = pd.Series(E).ffill().fillna(self.capital).to_numpy()
        p = pd.Series(P).ffill().fillna(self.capital).to_numpy()
        maxdd = float((1 - e / peak).max()) if len(e) else 0.0
        reached = bool((e <= (1 - DRAWDOWN) * peak).any()) if len(e) else False
        return G, s, p, maxdd, reached


def load(*a):
    cppi._load(*a)


def run_shard(path):
    P = cppi._P
    rows = []
    for ep in pickle.load(open(path, 'rb')):
        opens, closes, prior, funding = P.window(ep['start_ms'], ep['end_ms'])
        mk = lambda **kw: Logged(opens, closes, prior, ep['start_ms'], ep['capital'], **EXCHANGE, **kw)  # noqa: E731
        base = mk().run(ep['items'], funding)
        G0, E0, P0, dd0, re0 = base.minutes()
        above = E0 > (1 - DRAWDOWN) * P0
        if base.forced_exit_ms is not None:      # after an exchange forced exit: not above
            above[(base.forced_exit_ms - ep['start_ms']) // MINUTE:] = False
        row0 = dict(account=ep['account'], episode=ep['episode'])
        rows.append(dict(row0, arm='as_traded', reached=re0, max_dd=dd0, final=base.equity, exposure=base.exposure,
                         gsum=G0.sum(), within=0.0, stops=0, cut=0, inc=base.increases, mon=0.0,
                         ends_above=bool(above[-1]) if len(above) else True, forced=base.forced_exit_ms is not None))

        def policy(size=None, review=None, minutes=120):
            p = Policy(stop=True, size=size, review=review)
            p.review_minutes = minutes
            return p
        arms = [('lock', {}, policy()), ('restart', dict(restart=True), policy()),
                ('cooloff_60', dict(restart=True, cool=60), policy()),
                ('cooloff_1440', dict(restart=True, cool=1440), policy()),
                ('cppi_gm_d120', {}, policy(cppi.cppi_gate(0.05), cppi.cppi_monitor(0.05), 120)),
                ('cppi_gm_d5', {}, policy(cppi.cppi_gate(0.05), cppi.cppi_monitor(0.05), 5)),
                ('cppi_mon_d5', {}, policy(None, cppi.cppi_monitor(0.05), 5)),
                ('cppi_gm_d120_restart', dict(restart=True), policy(cppi.cppi_gate(0.05), cppi.cppi_monitor(0.05), 120))]
        for name, kw, pol in arms:
            r = mk(**kw).run(ep['items'], funding, policy=pol)
            G, E, Pk, dd, re = r.minutes()
            removed = G0 - G
            rows.append(dict(row0, arm=name, reached=re, max_dd=dd, final=r.equity, exposure=r.exposure, gsum=G.sum(),
                             within=float(removed[above].sum()), stops=r.nstops, cut=r.cut_orders, inc=r.increases,
                             mon=r.monitor_cut, ends_above=np.nan, forced=r.forced_exit_ms is not None))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--shards', type=int, default=12)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--workers', type=int, default=2)
    a = ap.parse_args()
    paths = sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl'))
    pick = sorted(np.random.default_rng(a.seed).choice(len(paths), a.shards, replace=False))
    paths = [paths[i] for i in pick]
    print('shards', [Path(p).stem for p in paths], flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(a.workers, initializer=load, initargs=(KLINES, FUNDING, START, END)) as pool:
        frames = list(pool.map(run_shard, paths))
    out = pd.concat(frames, ignore_index=True)
    out.to_parquet(a.out)
    print(f'done {len(out)} rows in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
