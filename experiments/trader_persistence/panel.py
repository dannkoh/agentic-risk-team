"""Step 3: one analysis table, one row per development episode, with start state, outcome and trader history.

Sources: data/episode_state.parquet (from the pickles) joined to dev_episodes.parquet on (trader, episode)
(the join is exact, see sanity.py); market state at the first decision from Binance minute closes
(2024-06-29 .. 2025-01-01). History uses only the account's earlier development episodes, all of which end
before the episode starts (asserted), plus the all-period count of earlier episodes (`episode`).
Writes data/panel.parquet.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import MINUTE                            # noqa: E402

D = sys.argv[1] if len(sys.argv) > 1 else 'data'
T = DATA_ROOT + '/deepseek/tables'
C = DATA_ROOT + '/cf'
to_ms = lambda d: int(pd.Timestamp(d, tz='UTC').timestamp() * 1000)
HOUR, DAY = 3_600_000, 86_400_000

st = pd.read_parquet(f'{D}/episode_state.parquet')
ids = {a: i for i, a in enumerate(sorted(st.account.unique()))}
st['trader'] = st.account.map(ids)
ep = pd.read_parquet(f'{T}/dev_episodes.parquet')
keep = ['trader', 'episode', 'reached', 'max_drawdown', 'ret', 'loss_usd', 'gmx_liquidations', 'w', 'duration_hours',
        'exposure', 'limit_closes', 'market_closes']
d = st.merge(ep[keep], on=['trader', 'episode'], how='inner', validate='1:1')
assert len(d) == len(st) == len(ep)
d = d.drop(columns=['account']).sort_values(['trader', 'episode']).reset_index(drop=True)
assert (d.groupby('trader').start_ms.diff().fillna(0) >= 0).all()

# ---- market state at the first decision (closes of the minutes before it) ----
klines = [f'{C}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]
funding = sorted(glob.glob(f'{C}/funding/symbol=*USDT/year=2024/**/*.parquet', recursive=True))
P = MinutePrices(klines, funding, to_ms('2024-06-29'), to_ms('2025-01-01'))
lr = np.vstack([np.zeros((1, 2)), np.diff(np.log(P.closes), axis=0)])     # lr[i]: return of minute i (close i / close i-1)
c1, c2 = np.cumsum(lr, axis=0), np.cumsum(lr ** 2, axis=0)
k = ((d.first_time_ms.to_numpy() - P.first_ms) // MINUTE).astype(int)   # decision minute index; last complete minute is k-1
a = (d.asset == 'ETH').to_numpy().astype(int)
assert (k - 1 - 1440 >= 1).all()


def window(n):
    hi, lo = k - 1, k - 1 - n
    s1 = c1[hi, a] - c1[lo, a]
    s2 = c2[hi, a] - c2[lo, a]
    return s1, np.sqrt(np.maximum(s2 / n - (s1 / n) ** 2, 0) * 1440)     # return over n minutes, daily-scaled vol


ret1h, d['vol_1h'] = window(60)
ret24, d['vol_24h'] = window(1440)
d['signed_ret_24h'] = d.side * ret24
d['signed_ret_1h'] = d.side * ret1h

# ---- calendar ----
t = pd.to_datetime(d.first_time_ms, unit='ms', utc=True)
d['hour'] = t.dt.hour
d['weekday'] = t.dt.weekday
d['start_date'] = pd.to_datetime(d.start_ms, unit='ms', utc=True).dt.strftime('%Y-%m-%d')
d['start_block4h'] = d.start_date + '-' + (pd.to_datetime(d.start_ms, unit='ms', utc=True).dt.hour // 4).astype(str)
d['month'] = pd.to_datetime(d.start_ms, unit='ms', utc=True).dt.month

# ---- derived per-episode quantities ----
d['first_vs_capital'] = d.first_notional / d.capital
d['adds_existing'] = d.first_pre_size > 10
d['liq'] = d.gmx_liquidations > 0
d['big_loss'] = d.loss_usd > 0.1 * d.capital
d['single'] = d.decisions == 1
STABLE = {'0xaf88d065e77c8cc2239327c5edb3a432268e5831', '0xff970a61a04b1ca14834a43f5de4533ebddb5cc8',  # USDC, USDC.e
          '0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9', '0x17fc002b466eec40dae837fc4be5c67993ddbd6f',  # USDT, FRAX
          '0xda10009cbd5d07dd0cecc66161fc93d7c9000da1', '0x5d3a1ff2b6bab83b63cd9ad0787074081a52ef34'}  # DAI, USDe
d['collateral_kind'] = np.where(d.first_collateral_token.isin(STABLE), 'stable', 'volatile')
d['order_kind'] = np.where(d.protocol == 'v1', 'v1', np.where(d.first_order_type == 3, 'limit', 'market'))

# ---- trader history (development period only; earlier episodes all end before this one starts) ----
g = d.groupby('trader', sort=False)
d['n_prev_dev'] = g.cumcount()
for c in ('end_ms', 'start_ms', 'episode', 'reached', 'liq', 'gmx_liquidations', 'ret', 'max_drawdown', 'decisions',
          'loss_usd', 'capital', 'first_collateral', 'first_notional', 'median_leverage', 'first_leverage',
          'stop_loss_closes', 'duration_hours', 'peak_book_usd', 'big_loss', 'single'):
    d[f'prev_{c}'] = g[c].shift()
# An episode that ends flat is closed one minute after its last order's minute, so in 33 bot-like cases the next
# episode starts inside that closing minute; the earlier episode's book is already flat, so its outcome is known.
assert (d.prev_end_ms.isna() | (d.prev_end_ms <= d.start_ms + MINUTE)).all(), 'an earlier episode ends after the next starts'
d['consecutive'] = d.prev_episode.notna() & (d.episode - d.prev_episode == 1)
d['gap_hours'] = (d.start_ms - d.prev_end_ms) / HOUR
d['prev_loss_frac'] = d.prev_loss_usd / d.prev_capital
d['prev_bad'] = (d.prev_reached.astype(float) + d.prev_liq.astype(float)).gt(0).where(d.prev_reached.notna())

# cumulative over all earlier development episodes (shifted so the episode itself is excluded)
for c, name in (('reached', 'cum_reached'), ('liq', 'cum_liq_eps'), ('gmx_liquidations', 'cum_liq'),
                ('big_loss', 'cum_big_loss'), ('loss_usd', 'cum_loss_usd')):
    d[name] = g[c].transform(lambda s: s.astype(float).cumsum().shift(fill_value=0.0))
d['cum_ret_mean'] = g.ret.transform(lambda s: s.expanding().mean().shift())
d['cum_maxdd_max'] = g.max_drawdown.transform(lambda s: s.expanding().max().shift())
d['hist_med_leverage'] = g.median_leverage.transform(lambda s: s.expanding().median().shift())
d['hist_med_collateral'] = g.first_collateral.transform(lambda s: s.expanding().median().shift())
d['hist_med_notional'] = g.first_notional.transform(lambda s: s.expanding().median().shift())
d['hist_med_decisions'] = g.decisions.transform(lambda s: s.expanding().median().shift())
# expanding median of declared capital including this episode (known at its start): label sensitivity only
d['trader_med_capital_to_date'] = g.capital.transform(lambda s: s.expanding().median())


def since(flag):
    """Hours from the end of the most recent earlier episode with flag to this start (NaN if none)."""
    last = d.end_ms.where(d[flag].astype(bool))
    last = last.groupby(d.trader).transform(lambda s: s.ffill().shift())
    return (d.start_ms - last) / HOUR


d['hours_since_reach'] = since('reached')
d['hours_since_liq'] = since('liq')


def recent(days):
    """Earlier development episodes of the trader that ended within `days` before this start."""
    out = np.zeros(len(d))
    for _, idx in d.groupby('trader').indices.items():
        if len(idx) < 2:
            continue
        s, e = d.start_ms.to_numpy()[idx], d.end_ms.to_numpy()[idx]
        for j in range(1, len(idx)):
            out[idx[j]] = np.sum(e[:j] > s[j] - days * DAY)
    return out


d['eps_last_7d'] = recent(7)
d['eps_last_30d'] = recent(30)
d.to_parquet(f'{D}/panel.parquet')
print(d.shape)
print('episodes with a previous development episode', int(d.prev_episode.notna().sum()),
      'of which consecutive in the all-period numbering', int(d.consecutive.sum()))
print('single-decision episodes', int(d.single.sum()), 'adds to an open position at start', int(d.adds_existing.sum()))
print(d[['vol_1h', 'vol_24h', 'signed_ret_24h', 'first_leverage', 'first_collateral', 'first_vs_capital']].describe().T.to_string())
