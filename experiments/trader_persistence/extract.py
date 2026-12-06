"""Step 1: one pass over the development episode pickles.

For every episode it writes (a) the state at the episode's start read from its recorded orders
(first order's asset, side, notional, posted collateral, leverage, order type, protocol, start hour,
whether it adds to a position already open), its size (peak book in USD, number of decisions,
increase orders) and its recorded GMX liquidations, and (b) two sanity replays with the group's
engine: as traded (no policy) and the stop with the lock (Policy(stop=True)).

Usage: python -B extract.py OUT_DIR [N_SHARDS]
Writes OUT_DIR/episode_state.parquet and OUT_DIR/sanity_replay.parquet.
Prices: Binance minute candles from 2024-06-29 to 2025-01-01 and the 2024 funding files only
(no 2025+ data is opened; the script asserts every episode ends by 2025-01-01 00:00 UTC).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import Replay                            # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy                                 # noqa: E402

C = DATA_ROOT + '/cf'
USD = 1e30
DUST = 10.0
to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
START, END = to_ms('2024-06-29'), to_ms('2025-01-01')
_P = None


def _load():
    global _P
    klines = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
    funding = sorted(glob.glob(f'{C}/funding/symbol=*USDT/year=2024/**/*.parquet', recursive=True))
    _P = MinutePrices(klines, funding, START, END)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def state(e):
    items = e['items']
    inc = [r for r in items if r.get('kind') == 'increase' and r.get('fill_eligible')]
    first = inc[0]
    t0 = first['decision_time_ms']
    first_dec = [r for r in inc if r['decision_time_ms'] == t0]
    # Peak book in USD: each slot's size after every order (slots seen first with their pre-order size).
    sizes, peak = {}, 0.0
    for r in items:
        if r['slot'] not in sizes:
            sizes[r['slot']] = _f(r.get('pre_size_raw')) / USD
        sizes[r['slot']] = _f(r.get('post_size_raw')) / USD
        peak = max(peak, sum(v for v in sizes.values() if v > DUST))
    lev = [_f(r.get('source_ratio')) for r in inc]
    lev = [x for x in lev if 0 < x < 1000]
    red_types = [r.get('source_order_type') for r in items if r.get('kind') == 'decrease']
    return dict(
        account=e['account'], episode=e['episode'], start_ms=e['start_ms'], end_ms=e['end_ms'], capital=e['capital'],
        protocol=first.get('protocol'), asset=first['asset'], side=int(first['side']),
        first_time_ms=t0, first_notional=_f(first['notional']), first_collateral=_f(first.get('collateral_usd')),
        first_leverage=_f(first.get('source_ratio')), first_order_type=first.get('source_order_type'),
        first_collateral_token=(first.get('collateral_token') or '').lower(),
        first_pre_size=_f(first.get('pre_size_raw')) / USD,
        first_dec_orders=len(first_dec), first_dec_notional=sum(_f(r['notional']) for r in first_dec),
        first_dec_pairs=len({(r['asset'], int(r['side'])) for r in first_dec}),
        decisions=len({r['decision_time_ms'] for r in inc}), increase_orders=len(inc),
        assets_sides=len({(r['asset'], int(r['side'])) for r in inc}),
        median_leverage=float(np.median(lev)) if lev else np.nan,
        reductions=sum(r.get('kind') == 'decrease' for r in items),
        stop_loss_closes=sum(t == 6 for t in red_types),
        gmx_liq=sum(r.get('kind') == 'source_liquidation' for r in items),
        peak_book_usd=peak, n_items=len(items))


def _shard(path):
    states, sanity = [], []
    for e in pickle.load(open(path, 'rb')):
        states.append(state(e))
        opens, closes, prior, funding = _P.window(e['start_ms'], e['end_ms'])
        for name, policy in (('as_traded', None), ('stop', Policy(stop=True))):
            s = Replay(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(
                e['items'], funding, policy=policy).summary()
            sanity.append(dict(account=e['account'], episode=e['episode'], policy=name,
                               reached=s['first_breach_ms'] is not None, max_drawdown=s['max_drawdown'],
                               ret=s['final_equity'] / e['capital'] - 1, loss_usd=max(0.0, e['capital'] - s['final_equity']),
                               increases=s['increase_orders'], cut_orders=s['cut_orders'], liquidations=s['liquidations'],
                               forced=s['forced_exit_ms'] is not None, stopped=s['stopped_ms'] is not None))
    return states, sanity


if __name__ == '__main__':
    out = sys.argv[1]
    paths = sorted(glob.glob(f'{C}/episodes/episodes-*.pkl'))
    if len(sys.argv) > 2:
        paths = paths[:int(sys.argv[2])]
    # Heaviest shards first so the two workers finish together.
    import os
    paths = sorted(paths, key=os.path.getsize, reverse=True)
    st, sa = [], []
    with ProcessPoolExecutor(2, initializer=_load) as pool:
        for i, (a, b) in enumerate(pool.map(_shard, paths)):
            st += a
            sa += b
            print(f'{i + 1}/{len(paths)} shards, {len(st)} episodes', flush=True)
    st, sa = pd.DataFrame(st), pd.DataFrame(sa)
    assert st.end_ms.max() <= END, 'an episode ends after 2025-01-01: the price window would need 2025 data'
    assert st.start_ms.min() >= to_ms('2024-07-01')
    st.to_parquet(f'{out}/episode_state.parquet')
    sa.to_parquet(f'{out}/sanity_replay.parquet')
    print('episodes', len(st), 'accounts', st.account.nunique())
