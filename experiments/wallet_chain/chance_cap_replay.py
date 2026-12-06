"""Chance control for the capital cap (c): the same tightening, placed at random episodes, replayed with the stop.

Arm (c) lowered the declared capital of 10,145 episodes, each to a ratio r = capped / recorded capital. The control
takes those ratios and applies them to randomly chosen episodes that are not a trader's first development episode
(the cap can never touch a first episode), then replays each chosen episode with the stop at r x its recorded capital:
  within   each trader's ratios go to the same number of that trader's own non-first episodes, drawn at random
  global   all ratios go to the same number of non-first episodes drawn at random across all traders
Seeds 0..SEEDS-1 for each mode. Every other episode is as under `stop`. Output: chance_cap.parquet.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import Replay                            # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy                                 # noqa: E402
from ids import trader_ids                                          # noqa: E402

C = DATA_ROOT + '/cf'
HERE = REPO_ROOT + '/experiments/wallet_chain'
SEEDS = 10
_P = _JOBS = _IDS = None


def _load(klines, funding, start, end, jobs):
    global _P, _JOBS, _IDS
    _P = MinutePrices(klines, funding, start, end)
    _JOBS = jobs
    _IDS = trader_ids()


def assignments():
    raw = pd.read_parquet(f'{HERE}/episode_arms.parquet', columns=['trader', 'episode', 'start_ms', 'arm', 'capital', 'recorded_capital'])
    c = raw[raw.arm == 'cap_loss'].sort_values(['trader', 'start_ms', 'episode']).reset_index(drop=True)
    first = ~c.trader.duplicated()
    capped = (c.capital < c.recorded_capital - 1e-9).to_numpy()
    ratio = (c.capital / c.recorded_capital).to_numpy()
    eligible = np.flatnonzero(~first.to_numpy())
    acc, epi, rec = c.trader.to_numpy(), c.episode.to_numpy(), c.recorded_capital.to_numpy()
    by_trader = pd.Series(eligible).groupby(acc[eligible]).apply(list).to_dict()
    capped_by_trader = pd.Series(np.flatnonzero(capped)).groupby(acc[capped]).apply(list).to_dict()
    jobs = {}  # (trader, episode) -> list of (mode, seed, capital)
    for seed in range(SEEDS):
        rng = np.random.default_rng([seed, 7])
        # within trader
        for account, idx in capped_by_trader.items():
            chosen = rng.choice(by_trader[account], size=len(idx), replace=False)
            for j, i in zip(chosen, rng.permutation(idx)):
                jobs.setdefault((acc[j], int(epi[j])), []).append(('within', seed, float(ratio[i] * rec[j])))
        # global
        chosen = rng.choice(eligible, size=int(capped.sum()), replace=False)
        for j, i in zip(chosen, rng.permutation(np.flatnonzero(capped))):
            jobs.setdefault((acc[j], int(epi[j])), []).append(('global', seed, float(ratio[i] * rec[j])))
    return jobs


def _shard(path):
    rows = []
    for e in pickle.load(open(path, 'rb')):
        todo = _JOBS.get((_IDS[e['account']], e['episode']))
        if not todo:
            continue
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        for mode, seed, capital in todo:
            s = Replay(opens, closes, prior, e['start_ms'], capital, **EXCHANGE).run(e['items'], funding, policy=Policy()).summary()
            rows.append(dict(trader=_IDS[e['account']], episode=e['episode'], mode=mode, seed=seed, capital=capital,
                             recorded_capital=e['capital'], pnl=s['final_equity'] - capital,
                             reached=s['first_breach_ms'] is not None, liquidations=s['liquidations'],
                             max_drawdown=s['max_drawdown'], increases=s['increase_orders'], cut_orders=s['cut_orders']))
    return rows


if __name__ == '__main__':
    t0 = time.time()
    trader_ids()
    jobs = assignments()
    print('episodes to replay', len(jobs), 'replays', sum(map(len, jobs.values())), f'{time.time() - t0:.0f}s', flush=True)
    to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
    kl = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
    paths = sorted(glob.glob(C + '/episodes/episodes-*.pkl'))
    if len(sys.argv) > 1:
        paths = paths[:int(sys.argv[1])]
    rows = []
    with ProcessPoolExecutor(2, initializer=_load, initargs=(kl, f'{C}/funding', to_ms('2024-06-29'), to_ms('2025-01-02'), jobs)) as pool:
        for part in pool.map(_shard, paths):
            rows += part
    pd.DataFrame(rows).to_parquet(f'{HERE}/chance_cap.parquet' if len(sys.argv) == 1 else f'{HERE}/chance_cap_smoke.parquet')
    print('rows', len(rows), f'{time.time() - t0:.0f}s')
