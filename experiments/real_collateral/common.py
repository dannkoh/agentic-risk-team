"""Shared code for the real-collateral experiment (development period H2 2024 only).

* DevPrices: Binance minute opens / highs / lows / closes for BTC and ETH and Binance funding, read only for
  2024-06-29 .. 2025-01-01 (no 2025 rows are read: klines are filtered by open_time, funding by the year=2024
  partition and settlement time). window() is the same as pretrade.escalation.MinutePrices.window.
* parse_item: one GMX record (an episode item) turned into flat, USD-valued collateral fields read from the
  record and its raw evidence. How every number is valued is documented in results.md (section 2).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import bisect
import json
import os
import sys

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

# Paths and the data window can be moved with environment variables (defaults: the development half-year as run
# for the midterm). RC_START / RC_END are UTC dates; RC_START sits two days before the first episode for look-back.
sys.path.insert(0, os.environ.get('RC_SCRIPTS', REPO_ROOT + '/scripts'))
from pretrade.escalation import MinutePrices                      # noqa: E402
from pretrade.fast_replay import ASSETS, DRAWDOWN, MINUTE, Replay  # noqa: E402
from pretrade.accounts import EXCHANGE                             # noqa: E402
from pretrade.system import Policy                                 # noqa: E402

CF = os.environ.get('RC_CF', DATA_ROOT + '/cf')
EXP = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('RC_WORK', f'{EXP}/work')
EPISODES = os.environ.get('RC_EPISODES', f'{CF}/episodes')   # folder of episodes-*.pkl
KLINES = [f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet' for s in ('BTC', 'ETH')]


def ms(day):
    return int(pd.Timestamp(day, tz='UTC').timestamp() * 1000)


START_MS, END_MS = ms(os.environ.get('RC_START', '2024-06-29')), ms(os.environ.get('RC_END', '2025-01-01'))
# Nothing from SEALED_MS on may be read, whatever RC_END says. UNSEAL_FINAL_TEST=1 is the one deliberate exception:
# it opens the sealed test period (2025-01-01 .. 2026-09-01, pretrade/rows.py) for the final evaluation, decided on
# 2026-12-03. Any run that sets it is a final-test run and must say so in its outputs.
UNSEALED = os.environ.get('UNSEAL_FINAL_TEST') == '1'
SEALED_MS = ms('2026-09-01') if UNSEALED else ms('2025-01-01')
if UNSEALED:
    print('WARNING: UNSEAL_FINAL_TEST=1 - reading the sealed test period up to 2026-09-01', file=sys.stderr)
assert END_MS <= SEALED_MS, 'RC_END reaches into the sealed period'
USD = 1e30
EPISODE_CAP = 10

# Collateral tokens. V1 stores collateral in USD (fixed at deposit), so the token never matters for V1.
# V2 stores token amounts; their USD value moves with the token. Underlying used to move the value between records:
UNDERLYING = {
    '0xaf88d065e77c8cc2239327c5edb3a432268e5831': 'USD',   # USDC
    '0xff970a61a04b1ca14834a43f5de4533ebddb5cc8': 'USD',   # USDC.e
    '0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9': 'USD',   # USDT
    '0xda10009cbd5d07dd0cecc66161fc93d7c9000da1': 'USD',   # DAI
    '0x17fc002b466eec40dae837fc4be5c67993ddbd6f': 'USD',   # FRAX
    '0x5d3a1ff2b6bab83b63cd9ad0787074081a52ef34': 'USD',   # USDe
    '0x82af49447d8a07e3bd95bd0d56f35241523fbab1': 'ETH',   # WETH
    '0x5979d7b546e38e414f7e9822514be443a4800529': 'ETH',   # wstETH (value moves with ETH; ratio kept from the record)
    '0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f': 'BTC',   # WBTC
    '0x6c84a8f1c29108f47a79964b5fe888d4f4d0de40': 'BTC',   # tBTC
}
V1_POSITION_FEE = 0.001      # GMX V1 margin fee on size (10 bp)
V2_POSITION_FEE = 0.0007     # GMX V2 BTC/ETH position fee when it worsens balance (7 bp; 5 bp otherwise)
V1_LIQUIDATION_FEE_USD = 5.0


class DevPrices(MinutePrices):
    """MinutePrices restricted to the development window, plus minute highs and lows."""

    def __init__(self, start_ms=START_MS, end_ms=END_MS):
        assert end_ms <= SEALED_MS, 'prices from the sealed period'
        frames = []
        bounds = [pd.Timestamp(t, unit='ms', tz='UTC') for t in (start_ms, end_ms)]
        for path in KLINES:
            table = pq.read_table(path, columns=['open_time', 'open', 'high', 'low', 'close'],
                                  filters=[('open_time', '>=', bounds[0]), ('open_time', '<', bounds[1])])
            table = table.set_column(0, 'open_time', table.column('open_time').cast(pa.int64()))
            frames.append(table.to_pandas().sort_values('open_time').reset_index(drop=True))
        times = frames[0]['open_time'].to_numpy(np.int64)
        if not all(np.array_equal(times, f['open_time'].to_numpy(np.int64)) for f in frames):
            raise ValueError('BTC and ETH minutes differ')
        if (np.diff(times) != MINUTE).any():
            raise ValueError('minute candles are not contiguous')
        if times[-1] >= end_ms:
            raise ValueError('read past the end of the development period')
        self.first_ms = int(times[0])
        col = lambda c: np.column_stack([f[c].to_numpy(np.float64) for f in frames])
        self.opens, self.highs, self.lows, self.closes = col('open'), col('high'), col('low'), col('close')
        dataset = ds.dataset(f'{CF}/funding', format='parquet', partitioning='hive')
        years = list(range(pd.Timestamp(start_ms, unit='ms').year, pd.Timestamp(end_ms - 1, unit='ms').year + 1))
        table = dataset.to_table(columns=['symbol', 'settlement_time_ms', 'funding_rate_raw'],
                                 filter=ds.field('year').isin(years) & (ds.field('settlement_time_ms') < end_ms))
        rates = table.to_pandas()
        rates = rates[rates['symbol'].isin(['BTCUSDT', 'ETHUSDT'])].drop_duplicates(['symbol', 'settlement_time_ms'])
        rates = rates.sort_values('settlement_time_ms')
        self.funding_ms = (rates['settlement_time_ms'].to_numpy(np.int64) // MINUTE) * MINUTE
        self.funding = [dict(time_ms=int(t), asset=s.removesuffix('USDT'), rate=str(r)) for t, s, r in
                        zip(self.funding_ms, rates['symbol'], rates['funding_rate_raw'])]

    def index(self, time_ms):
        return (int(time_ms) - self.first_ms) // MINUTE


# ---------- records ----------

def _int(x):
    return int(x) if x not in (None, '') else None


def _values(row):
    v = row.get('source_values_json') if row else None
    return json.loads(v) if v else {}


def _index_decimals(price_raw):
    """GMX V2 prices are USD x 10^(30 - token decimals); pick the decimals that give a plausible BTC/ETH price."""
    for d in (8, 18, 6, 12):
        p = price_raw / 10 ** (30 - d)
        if 300 <= p <= 500_000:
            return d
    return None


def parse_item(r):
    """Flat collateral fields of one record. USD amounts are floats; see results.md section 2 for semantics."""
    out = dict(leg_id=r['leg_id'], protocol=r['protocol'], asset=r['asset'], side=int(r['side']), kind=r['kind'],
               full_close=bool(r.get('full_close')), order_type=r.get('source_order_type'),
               t_src=int(r['source_time_ms']), t_dec=int(r['decision_time_ms']), fill=bool(r['fill_eligible']),
               notional=float(r['notional']), pre_size=_int(r['pre_size_raw']) / USD if r.get('pre_size_raw') else np.nan,
               post_size=_int(r['post_size_raw']) / USD if r.get('post_size_raw') else np.nan,
               token=(r.get('collateral_token') or '').lower())
    nan = np.nan
    out.update(under='USD', coll_price=nan, pre_coll=nan, post_coll=nan, pre_tok=nan, post_tok=nan, wallet_in=0.0,
               proceeds=0.0, proceeds_if_liq_returns=0.0, fees=nan, borrow_fee=nan, funding_fee=nan, base_pnl=nan,
               impact=nan, pnl_usd=nan, entry=nan, size_tokens=nan, liq_remaining=nan, efr=nan, prev_state_ms=nan,
               v2_pnl_check=nan, parse_issue='')
    ev = json.loads(r['raw_evidence_json'])
    if r['protocol'] == 'v2':
        under = UNDERLYING.get(out['token'])
        typed = ev.get('typed') or {}
        dec = typed.get('collateral_token_decimals')
        price = float(typed['collateral_price_usd']) if typed.get('collateral_price_usd') else None
        out['under'] = under
        prim = ev.get('primary') or {}
        pv = _values(prim)
        ex = _values(ev['executed'][0]) if ev.get('executed') else {}
        if dec is None or price is None or under is None or r.get('source_post_collateral_raw') is None \
                or r.get('source_pre_collateral_raw') is None:
            out['parse_issue'] = 'v2_collateral_unvalued'
        else:
            scale = 10.0 ** dec
            pre_t, post_t = int(r['source_pre_collateral_raw']) / scale, int(r['source_post_collateral_raw']) / scale
            out.update(coll_price=price, pre_tok=pre_t, post_tok=post_t, pre_coll=pre_t * price, post_coll=post_t * price)
            fees = (_int(pv.get('feesAmount')) or 0) / scale * price
            out['fees'] = fees
            out['borrow_fee'] = (_int(ex.get('borrowingFeeAmount')) or 0) / scale * price if ex else nan
            out['funding_fee'] = (_int(ex.get('fundingFeeAmount')) or 0) / scale * price if ex else nan
            base = (_int(pv.get('basePnlUsd')) or 0) / USD
            impact = (_int(pv.get('priceImpactUsd')) or 0) / USD
            out.update(base_pnl=base, impact=impact)
            if ex.get('pnlUsd') is not None:
                out['pnl_usd'] = _int(ex['pnlUsd']) / USD
                out['v2_pnl_check'] = out['pnl_usd'] - (base + impact - fees) if r['kind'] != 'increase' else nan
            if r['kind'] == 'increase':
                out['wallet_in'] = out['post_coll'] - out['pre_coll'] + fees        # net collateral added + charges
            else:
                ret = out['pre_coll'] - out['post_coll'] + base + impact - fees      # collateral released + PnL - charges
                out['proceeds_if_liq_returns'] = max(ret, 0.0)
                out['proceeds'] = max(ret, 0.0) if r['kind'] == 'decrease' else 0.0
                if r['kind'] == 'source_liquidation':
                    out['liq_remaining'] = ret
        ep = _int(pv.get('executionPrice'))
        tokens, size_usd = _int(pv.get('sizeInTokens')), _int(pv.get('sizeInUsd'))
        d = _index_decimals(ep) if ep else None
        if d is not None and tokens and size_usd:
            out['size_tokens'] = tokens / 10.0 ** d
            out['entry'] = (size_usd / USD) / out['size_tokens']
    else:
        prim = ev.get('primary') or {}
        pv = _values(prim)
        state = ev.get('state')
        sv = _values(state)
        prev = ev.get('previous_state') or {}
        prev_raw = _values(prev.get('raw')) if prev else {}
        out['prev_state_ms'] = prev.get('time_ms', nan) if prev else nan
        pre = _int(r.get('source_pre_collateral_raw'))
        post = _int(r.get('source_post_collateral_raw'))
        if pre is None and prev and prev.get('collateral') is not None:
            pre = int(prev['collateral'])
        out['pre_coll'] = pre / USD if pre is not None else nan
        out['post_coll'] = post / USD if post is not None else nan
        fee = (_int(pv.get('fee')) or 0) / USD
        if r['kind'] == 'increase':
            gross = _int(prim.get('collateral_delta_raw'))
            out['wallet_in'] = gross / USD if gross is not None else nan
            out['fees'] = fee
            if np.isnan(out['pre_coll']) and gross is not None and post is not None:
                out['pre_coll'] = (post - gross) / USD + fee
            out['entry'] = (_int(sv.get('averagePrice')) or 0) / USD or nan
            out['efr'] = _int(sv.get('entryFundingRate')) if sv.get('entryFundingRate') else nan
        elif r['kind'] == 'decrease':
            pnl = 0.0
            for x in ev.get('pnl_same_transaction_same_key') or []:
                xv = _values(x)
                if xv.get('delta') is not None:
                    pnl += (1 if xv.get('hasProfit') == 'true' else -1) * int(xv['delta']) / USD
            withdraw = (_int(pv.get('collateralDelta')) or 0) / USD
            out.update(fees=fee, base_pnl=pnl, pnl_usd=pnl - fee)
            if out['full_close']:
                usd_out = max(pnl, 0.0) + out['pre_coll'] - max(-pnl, 0.0)
            else:
                usd_out = max(pnl, 0.0) + withdraw
            out['proceeds'] = out['proceeds_if_liq_returns'] = max(usd_out - fee, 0.0)
            if state is not None and state.get('event_name') == 'UpdatePosition':
                out['entry'] = (_int(sv.get('averagePrice')) or 0) / USD or nan
                out['efr'] = _int(sv.get('entryFundingRate')) if sv.get('entryFundingRate') else nan
        else:  # V1 LiquidatePosition: the collateral goes to the pool, the keeper takes the liquidation fee
            mark = (_int(pv.get('markPrice')) or 0) / USD
            avg = (_int(prev_raw.get('averagePrice')) or 0) / USD
            size = out['pre_size']
            margin = sum(float(_values(x).get('feeUsd') or 0) for x in ev.get('fee_context_same_transaction') or []) / USD
            if mark and avg and not np.isnan(out['pre_coll']):
                move = out['side'] * (mark / avg - 1) * size
                out['liq_remaining'] = out['pre_coll'] + min(move, 0.0) - margin
            out['fees'] = margin
            out['entry'] = avg or nan
            out['efr'] = _int(prev_raw.get('entryFundingRate')) if prev_raw.get('entryFundingRate') else nan
    return out


def episode_records(e):
    """DataFrame of an episode's fill-eligible records in source order (item = position in e['items'])."""
    rows = []
    for i, r in enumerate(e['items']):
        if not r['fill_eligible']:
            continue
        x = parse_item(r)
        x['item'] = i
        rows.append(x)
    return rows


def weights(frame, key='account'):
    n = frame.groupby(key)[key].transform('size').to_numpy()
    return np.minimum(1.0, EPISODE_CAP / n)


def weighted_quantile(values, w, q):
    o = np.argsort(values)
    c = np.cumsum(w[o]) / w.sum()
    return float(values[o][min(np.searchsorted(c, q), len(values) - 1)])
