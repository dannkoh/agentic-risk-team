"""Verifier's independent recomputation (does not use common.parse_item, legs.py or run_shards.py).

Per leg, collateral destroyed is computed by USD CONSERVATION instead of the builder's wallet-in / wallet-out ledger:
  V2: destroyed = max(0, sum of charges at increases (position + borrowing + funding fee - discount, executed values)
                        - sum of executed pnlUsd at reductions - collateral-token revaluation between records
                        [+ collateral still in the leg - its value, if held])
      (the liquidation remainder counts as returned, as in the builder's main measure; top-ups cancel out)
  V1: destroyed = max(0, sum of margin fees (IncreasePosition / DecreasePosition 'fee') - sum of realised UpdatePnl deltas
                        + collateral lost at a LiquidatePosition)
Posted collateral = sum of collateral deposited at increases (V2 post - pre + charges; V1 collateralDelta), no top-ups.
Engine runs use the UNMODIFIED pretrade.fast_replay.Replay with EXCHANGE, as traded and with Policy() (stop + lock).
Legs the stop closes are valued at the stop minute's Binance open: collateral + side * S * (P / E - 1) - 7 / 10 bp of S,
with no holding cost (the builder adds a modelled holding cost).
Output: verify/work/indep-XXXXX.parquet (one row per episode).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import json
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, REPO_ROOT + '/scripts')
from pretrade.escalation import MinutePrices          # noqa: E402
from pretrade.fast_replay import ASSETS, MINUTE, Replay  # noqa: E402
from pretrade.accounts import EXCHANGE                 # noqa: E402
from pretrade.system import Policy                     # noqa: E402

CF = DATA_ROOT + '/cf'
OUT = REPO_ROOT + '/experiments/real_collateral/verify/work'
DEC = {'0xaf88d065e77c8cc2239327c5edb3a432268e5831': 6, '0xff970a61a04b1ca14834a43f5de4533ebddb5cc8': 6,
       '0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9': 6, '0xda10009cbd5d07dd0cecc66161fc93d7c9000da1': 18,
       '0x17fc002b466eec40dae837fc4be5c67993ddbd6f': 18, '0x5d3a1ff2b6bab83b63cd9ad0787074081a52ef34': 18,
       '0x82af49447d8a07e3bd95bd0d56f35241523fbab1': 18, '0x5979d7b546e38e414f7e9822514be443a4800529': 18,
       '0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f': 8, '0x6c84a8f1c29108f47a79964b5fe888d4f4d0de40': 18}
UNDER = {'0x82af49447d8a07e3bd95bd0d56f35241523fbab1': 1, '0x5979d7b546e38e414f7e9822514be443a4800529': 1,
         '0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f': 0, '0x6c84a8f1c29108f47a79964b5fe888d4f4d0de40': 0}
INDEX_DEC = {'BTC': 8, 'ETH': 18}
P = None


def ms(day):
    return int(pd.Timestamp(day, tz='UTC').timestamp() * 1000)


def _load():
    """MinutePrices.window on development rows only: klines before 2025-01-01, funding from the year=2024 partition."""
    global P
    import pyarrow as pa
    import pyarrow.dataset as ds
    import pyarrow.parquet as pq
    P = MinutePrices.__new__(MinutePrices)
    lo, hi = pd.Timestamp('2024-06-29', tz='UTC'), pd.Timestamp('2025-01-01', tz='UTC')
    frames = []
    for s in ('BTC', 'ETH'):
        t = pq.read_table(f'{CF}/klines/{s}USDT-1m-2021-01-01-2026-08-31-klines.parquet', columns=['open_time', 'open', 'close'],
                          filters=[('open_time', '>=', lo), ('open_time', '<', hi)])
        t = t.set_column(0, 'open_time', t.column('open_time').cast(pa.int64()))
        frames.append(t.to_pandas().sort_values('open_time').reset_index(drop=True))
    times = frames[0].open_time.to_numpy(np.int64)
    assert all(np.array_equal(times, f.open_time.to_numpy(np.int64)) for f in frames) and (np.diff(times) == MINUTE).all()
    assert times[-1] < ms('2025-01-01')
    P.first_ms = int(times[0])
    P.opens = np.column_stack([f.open.to_numpy(np.float64) for f in frames])
    P.closes = np.column_stack([f.close.to_numpy(np.float64) for f in frames])
    rates = ds.dataset(f'{CF}/funding', format='parquet', partitioning='hive').to_table(
        columns=['symbol', 'settlement_time_ms', 'funding_rate_raw'], filter=ds.field('year') == 2024).to_pandas()
    rates = rates[rates.symbol.isin(['BTCUSDT', 'ETHUSDT']) & (rates.settlement_time_ms < ms('2025-01-01'))]
    rates = rates.drop_duplicates(['symbol', 'settlement_time_ms']).sort_values('settlement_time_ms')
    P.funding_ms = (rates.settlement_time_ms.to_numpy(np.int64) // MINUTE) * MINUTE
    P.funding = [dict(time_ms=int(t), asset=s.removesuffix('USDT'), rate=str(r))
                 for t, s, r in zip(P.funding_ms, rates.symbol, rates.funding_rate_raw)]


def vals(x):
    return json.loads(x.get('source_values_json') or '{}') if x else {}


def I(x):
    return int(x) if x not in (None, '') else 0


def record(r):
    """My own reading of one record: charges, pnl, deposit, post-state (USD)."""
    ev = json.loads(r['raw_evidence_json'])
    tok = (r.get('collateral_token') or '').lower()
    out = dict(kind=r['kind'], proto=r['protocol'], leg=r['leg_id'], asset=r['asset'], side=int(r['side']),
               t_src=int(r['source_time_ms']), t_dec=int(r['decision_time_ms']),
               S=I(r['post_size_raw']) / 1e30, charges=0.0, pnl=0.0, deposit=0.0, coll=0.0, E=np.nan, liq_lost=0.0,
               under=UNDER.get(tok, -1), cprice=1.0)
    pv = vals(ev.get('primary'))
    if r['protocol'] == 'v2':
        ex = vals(ev['executed'][0]) if ev.get('executed') else {}
        dec = DEC[tok]
        price = I(pv.get('collateralTokenPriceMin') or ex.get('collateralTokenPriceMin')) / 10 ** (30 - dec)
        out['cprice'] = price
        u = lambda a: I(a) / 10 ** dec * price
        pre, post = u(r['source_pre_collateral_raw']), u(r['source_post_collateral_raw'])
        out['coll'] = post
        out['pre_tok'] = I(r['source_pre_collateral_raw']) / 10 ** dec
        if r['kind'] == 'increase':
            ch = u(ex.get('positionFeeAmount')) + u(ex.get('borrowingFeeAmount')) + u(ex.get('fundingFeeAmount')) \
                - u(ex.get('traderDiscountAmount'))
            out['charges'] = ch
            out['deposit'] = post - pre + ch
        else:
            if ex.get('pnlUsd') is not None:
                out['pnl'] = I(ex['pnlUsd']) / 1e30
            else:
                out['pnl'] = (I(pv.get('basePnlUsd')) + I(pv.get('priceImpactUsd'))) / 1e30 - u(pv.get('feesAmount'))
        tokens, usd = I(pv.get('sizeInTokens')), I(pv.get('sizeInUsd'))
        if tokens and usd:
            out['E'] = usd / 1e30 / (tokens / 10 ** INDEX_DEC[r['asset']])
    else:
        sv = vals(ev.get('state'))
        out['coll'] = I(r.get('source_post_collateral_raw')) / 1e30
        fee = I(pv.get('fee')) / 1e30
        if r['kind'] == 'increase':
            out['charges'] = fee
            out['deposit'] = I((ev.get('primary') or {}).get('collateral_delta_raw')) / 1e30
        elif r['kind'] == 'decrease':
            pnl = 0.0
            for x in ev.get('pnl_same_transaction_same_key') or []:
                xv = vals(x)
                if xv.get('delta') is not None:
                    pnl += (1 if xv.get('hasProfit') == 'true' else -1) * int(xv['delta']) / 1e30
            out['charges'] = fee
            out['pnl'] = pnl
        else:
            pre = r.get('source_pre_collateral_raw')
            if pre in (None, ''):
                pre = (ev.get('previous_state') or {}).get('collateral')
            out['liq_lost'] = I(pre) / 1e30
        if sv.get('averagePrice'):
            out['E'] = I(sv['averagePrice']) / 1e30
    return out


def leg_value(st, prices):
    """Value of a held leg at prices (BTC, ETH), from its last applied record st; floored at 0."""
    if not st['S'] > 0 or not np.isfinite(st['E']):
        return 0.0
    coll = st['coll']
    if st['proto'] == 'v2' and st['under'] >= 0:
        coll *= prices[st['under']] / st['uref']
    pnl = st['side'] * st['S'] * (prices[ASSETS[st['asset']]] / st['E'] - 1)
    return max(coll + pnl - (0.0007 if st['proto'] == 'v2' else 0.001) * st['S'], 0.0)


class Logged(Replay):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.app, self.shut = set(), {}

    def _instruction(self, r, k, t):
        leg = self.legs.get(r['leg_id'])
        q0 = leg[2] if leg else 0.0
        super()._instruction(r, k, t)
        if self.legs[r['leg_id']][2] != q0:
            self.app.add(r['_i'])

    def _close_all(self, prices, time_ms, forced=True):
        for lid, leg in self.legs.items():
            if leg[2]:
                self.shut[lid] = (int(time_ms), np.array(prices, float))
        super()._close_all(prices, time_ms, forced)


def destroyed(recs, applied, shut, end_prices, per_leg=None):
    """Sum over legs of max(0, loss by conservation); recs: list of (i, rec) in source order."""
    by = {}
    for i, x in recs:
        by.setdefault(x['leg'], []).append((i, x))
    tot = posted = 0.0
    for lid, rs in by.items():
        if rs[0][1]['kind'] != 'increase':
            continue                                           # carry-in leg
        loss, last = 0.0, None
        for i, x in rs:
            if applied is not None and i not in applied:
                continue
            loss += x['charges'] - x['pnl'] + x['liq_lost']
            if last is not None and x['proto'] == 'v2':
                # collateral-token revaluation since the previous applied record (tokens held in between)
                loss -= x['pre_tok'] * (x['cprice'] - last['cprice'])
            posted += x['deposit']
            last = x
        if last is None:
            continue
        if last['S'] > 0 and last['kind'] != 'source_liquidation':   # still held: in - out includes collateral in the leg
            prices = shut[lid][1] if (shut is not None and lid in shut) else end_prices
            coll_now = last['coll']                  # at the last record's collateral price; leg_value moves it to now
            loss += coll_now - leg_value(last, prices)
        tot += max(loss, 0.0)
        if per_leg is not None:
            per_leg.append(dict(leg_id=lid, destroyed_mine=max(loss, 0.0), loss_mine=loss))
    return tot, posted


def shard(path):
    name = os.path.basename(path).replace('.pkl', '').replace('episodes-', '')
    rows, leg_rows = [], []
    for e in pickle.load(open(path, 'rb')):
        items = [dict(r, _i=i) for i, r in enumerate(e['items'])]
        recs = []
        for i, r in enumerate(e['items']):
            if r['fill_eligible']:
                x = record(r)
                k = (x['t_src'] - P.first_ms) // MINUTE
                x['uref'] = P.opens[k, x['under']] if x['under'] >= 0 else 1.0
                recs.append((i, x))
        opens, closes, prior, funding = P.window(e['start_ms'], e['end_ms'])
        end_prices = P.opens[(e['end_ms'] - P.first_ms) // MINUTE - 1]   # the builder's end_k
        at = Logged(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(items, funding)
        sp = Logged(opens, closes, prior, e['start_ms'], e['capital'], **EXCHANGE).run(items, funding, policy=Policy())
        sa, ss = at.summary(), sp.summary()
        pl = []
        d_at, posted = destroyed(recs, None, None, end_prices, pl)
        leg_rows.extend(dict(x, account=e['account'], episode=e['episode']) for x in pl)
        d_sp, _ = destroyed(recs, sp.app, sp.shut, end_prices)
        carry = {x['leg'] for i, x in recs if x['kind'] != 'increase' and x['leg'] not in
                 {y['leg'] for j, y in recs if y['kind'] == 'increase' and j < i}}
        liq = [(x['t_src'], x['t_dec']) for i, x in recs if x['kind'] == 'source_liquidation' and x['leg'] not in carry]
        stop = ss['stopped_ms']
        rows.append(dict(account=e['account'], episode=e['episode'], capital=e['capital'], posted=posted,
                         destroyed_at=d_at, destroyed_stop=d_sp, reached=sa['first_breach_ms'] is not None,
                         max_dd=sa['max_drawdown'], loss_decl=max(0.0, e['capital'] - sa['final_equity']),
                         stop_reached=ss['first_breach_ms'] is not None, stop_dd=ss['max_drawdown'],
                         cut=ss['cut_orders'], inc=ss['increase_orders'], stopped_ms=stop, n_liq=len(liq),
                         liq_avoided_strict=sum(stop is not None and stop <= (t // MINUTE) * MINUTE for t, _ in liq),
                         liq_avoided_engine=sum(stop is not None and stop <= td for _, td in liq),
                         v1=any(x['proto'] == 'v1' for _, x in recs)))
    pd.DataFrame(rows).to_parquet(f'{OUT}/indep-{name}.parquet')
    pd.DataFrame(leg_rows).to_parquet(f'{OUT}/indeplegs-{name}.parquet')
    return name, len(rows)


if __name__ == '__main__':
    paths = sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl'))
    if len(sys.argv) > 1:
        paths = paths[:int(sys.argv[1])]
    with ProcessPoolExecutor(2, initializer=_load) as pool:
        for name, n in pool.map(shard, paths):
            print(name, n, flush=True)
