"""Table 8, task 4a: how traders react to a refused order, from GMX's own cancellations (before 2025).

GMX's keepers cancel a market increase order when its fill price has moved past the trader's acceptable price or it
would breach an open-interest limit, with no action by the trader. Those cancellations are the only refusals in the data.
This script measures what the trader did next, and turns it into the return model the replays use (resubmit.py, 'emp').

Refusals: V2 market increase orders on BTC / ETH cancelled or frozen for a reason other than the user's own
cancellation (census/census.py's classification, reused verbatim), before 2025-01-01. Control: executed V2 market increase
orders. Follow-up: the next increase order the same account creates on the same asset and side after the refused order
ended (cancellation time) or the executed order filled.

Outputs (to --out):
  follow_up.csv        share followed within 1, 2, 5, 10, 30, 60, 240 minutes and 24 hours; resubmitted size >= 50% / 90% of
                       the refused size within 60 minutes and 24 hours; quiet for a week. Refused vs executed, V2; V1
                       cancelled increase requests as a check.
  matched.csv          the same refused-minus-executed differences within cells of (account, asset, hour-volatility
                       quintile), so the comparison holds the trader and the market's speed fixed, with 95% intervals
                       from 200 draws of whole accounts.
  return_model.json    the 'emp' scenario: p_return = share of refusals followed within 24 hours by an increase on the
                       same asset and side of at least half the refused size; delays_min = the observed delays of those
                       returns in whole minutes (at least 1), sorted.
Usage: python -B estimate.py --out DIR [--threads 16]
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse
import glob
import json
import os
import sys

import duckdb
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, f'{EXP}/census')
from census import SEALED, classify_reason, files  # noqa: E402

KLINES = os.environ.get('KLINES', DATA_ROOT + '/cf/klines')
WINDOWS = [1, 2, 5, 10, 30, 60, 240, 1440]
DRAWS = 200


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--threads', type=int, default=16)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    con = duckdb.connect()
    con.execute(f'SET threads={a.threads}')
    con.read_parquet(files('orders', 'v2'), hive_partitioning=False, union_by_name=True).create_view('raw_v2')
    con.execute(f"""
        CREATE TABLE ev AS
        SELECT lower(account) AS account, orderKey, decision_asset AS asset, eventName,
               TRY_CAST(orderType AS INTEGER) AS order_type, TRY_CAST(isLong AS BOOLEAN) AS is_long,
               TRY_CAST(source_timestamp_seconds AS BIGINT) AS ts, TRY_CAST(sizeDeltaUsd AS DOUBLE) / 1e30 AS size_usd,
               TRY_CAST(initialCollateralDeltaAmount AS DOUBLE) AS coll_delta_raw,
               COALESCE(reason, cancelledReason, frozenReason) AS reason_text
        FROM raw_v2 WHERE decision_asset IN ('BTC','ETH') AND TRY_CAST(source_timestamp_seconds AS BIGINT) < {SEALED}""")
    con.execute("""
        CREATE TABLE lc AS
        SELECT orderKey, any_value(account) account, any_value(asset) asset, max(order_type) order_type, bool_or(is_long) is_long,
               min(CASE WHEN eventName='OrderCreated' THEN ts END) created_ts, min(CASE WHEN eventName='OrderExecuted' THEN ts END) executed_ts,
               min(CASE WHEN eventName='OrderCancelled' THEN ts END) cancelled_ts, min(CASE WHEN eventName='OrderFrozen' THEN ts END) frozen_ts,
               max(CASE WHEN eventName='OrderCreated' THEN size_usd END) created_size, max(CASE WHEN eventName='OrderExecuted' THEN size_usd END) executed_size,
               max(CASE WHEN eventName='OrderCreated' THEN coll_delta_raw END) created_coll,
               any_value(CASE WHEN eventName IN ('OrderCancelled','OrderFrozen') THEN reason_text END) reason_text,
               bool_or(eventName='OrderExecuted') executed, bool_or(eventName='OrderCancelled') cancelled, bool_or(eventName='OrderFrozen') frozen
        FROM ev GROUP BY orderKey""")
    con.create_function('classify_reason', classify_reason, ['VARCHAR'], 'VARCHAR', null_handling='special')
    inc = con.execute("""
        SELECT account, asset, is_long, order_type, created_ts, executed_ts, COALESCE(cancelled_ts, frozen_ts) AS refused_ts,
               COALESCE(created_size, executed_size) AS size_usd, executed, classify_reason(reason_text) AS reason_class
        FROM lc WHERE order_type IN (2, 3) AND COALESCE(created_size, executed_size, 0) > 0 AND created_ts IS NOT NULL""").df()
    inc = inc.dropna(subset=['account', 'asset', 'is_long']).reset_index(drop=True)
    inc['is_long'] = inc.is_long.astype(bool)
    inc['kind'] = np.where(inc.order_type == 2, 'market', 'limit')
    inc['status'] = np.where(inc.executed, 'executed',
                             np.where(inc.refused_ts.notna() & (inc.reason_class != 'user cancelled'), 'refused by GMX', 'other'))
    inc['t_end'] = np.where(inc.executed, inc.executed_ts, inc.refused_ts)
    print('V2 increase orders', len(inc), inc.groupby(['kind', 'status']).size().to_dict(), flush=True)

    # next increase order created on the same account, asset and side after t_end
    nxt = inc[['account', 'asset', 'is_long', 'created_ts', 'size_usd']].rename(columns={'created_ts': 'next_ts', 'size_usd': 'next_size'})
    nxt = nxt.sort_values('next_ts')
    base = inc[(inc.kind == 'market') & inc.status.isin(['executed', 'refused by GMX'])].dropna(subset=['t_end']).copy()
    base['t_end'] = base.t_end.astype('int64')
    base = base.sort_values('t_end')
    nxt['next_ts'] = nxt.next_ts.astype('int64')
    base = pd.merge_asof(base, nxt, left_on='t_end', right_on='next_ts', by=['account', 'asset', 'is_long'],
                         direction='forward', allow_exact_matches=False)
    dt = (base.next_ts - base.t_end).to_numpy(float)          # seconds, NaN when no later order
    ratio = (base.next_size / base.size_usd).to_numpy(float)
    for m in WINDOWS:
        base[f'within_{m}m'] = (dt <= 60 * m).astype(float)
    for share in (50, 90):
        base[f'size{share}_within_60m'] = ((dt <= 3600) & (ratio >= share / 100)).astype(float)
        base[f'size{share}_within_24h'] = ((dt <= 86400) & (ratio >= share / 100)).astype(float)
    base['quiet_7d'] = (~(dt <= 7 * 86400)).astype(float)
    outcomes = [c for c in base.columns if c.startswith(('within_', 'size50', 'size90', 'quiet'))]
    fu = base.groupby('status')[outcomes].mean().T
    counts = base.groupby('status').size()
    accounts = base.groupby('status').account.nunique()
    fu = fu.reset_index().rename(columns={'index': 'outcome'})
    fu.to_csv(f'{a.out}/follow_up.csv', index=False)
    print('\n## follow-up after a market increase (V2, before 2025)', dict(orders=counts.to_dict(), accounts=accounts.to_dict()))
    print(fu.to_string(index=False), flush=True)

    # hour volatility at the order (Binance 1m closes, 60-minute realised volatility up to the order's minute)
    vol = []
    for sym, asset in (('BTCUSDT', 'BTC'), ('ETHUSDT', 'ETH')):
        k = pd.read_parquet(glob.glob(f'{KLINES}/{sym}-1m-*.parquet')[0], columns=['open_time', 'close'],
                            filters=[('open_time', '<', pd.Timestamp('2025-01-01', tz='UTC'))])
        k = k.sort_values('open_time')
        r = np.log(k.close).diff()
        v = r.pow(2).rolling(60, min_periods=30).mean().pow(0.5)
        open_s = k.open_time.dt.tz_convert('UTC').dt.tz_localize(None).astype('datetime64[s]').astype('int64')   # unit-safe (file is ms)
        vol.append(pd.DataFrame(dict(asset=asset, minute=(open_s // 60 + 1).to_numpy(), vol=v.to_numpy())))
    vol = pd.concat(vol)
    base['minute'] = base.created_ts.astype('int64') // 60
    base = base.merge(vol, on=['asset', 'minute'], how='left')
    assert base.loc[base.asset.isin(['BTC', 'ETH']), 'vol'].notna().mean() > 0.9, 'volatility join failed'
    base['vq'] = pd.qcut(base.vol.rank(method='first'), 5, labels=False)
    print('orders without a volatility value', int(base.vol.isna().sum()), flush=True)

    # matched: within cells of (account, asset, volatility quintile), refused minus executed, weighted by refusals per cell
    base['cell'] = base.account + '|' + base.asset + '|' + base.vq.astype(str)
    ref = base.status.eq('refused by GMX').to_numpy()
    cells = base.groupby('cell').status.agg(lambda s: s.eq('refused by GMX').any() and s.eq('executed').any())
    keep = base.cell.map(cells).to_numpy(bool)
    mb = base[keep].reset_index(drop=True)
    print(f'matched cells: {cells.sum():,}; refusals in them {int((keep & ref).sum()):,} of {int(ref.sum()):,}', flush=True)
    acc_codes, acc = pd.factorize(mb.account)
    cell_codes, _ = pd.factorize(mb.cell)
    is_ref = mb.status.eq('refused by GMX').to_numpy()
    rng = np.random.default_rng(0)
    wdraw = np.vstack([np.ones(len(acc))] + [np.bincount(rng.integers(0, len(acc), len(acc)), minlength=len(acc)) for _ in range(DRAWS)])
    rows = []
    for o in outcomes:
        y = mb[o].to_numpy(float)
        est = []
        for wa in wdraw:
            ww = wa[acc_codes]
            nr = np.bincount(cell_codes, ww * is_ref)
            ne = np.bincount(cell_codes, ww * ~is_ref)
            sr = np.bincount(cell_codes, ww * is_ref * y)
            s_e = np.bincount(cell_codes, ww * ~is_ref * y)
            ok = (nr > 0) & (ne > 0)
            rr, re_ = sr[ok] / nr[ok], s_e[ok] / ne[ok]
            est.append([np.average(rr, weights=nr[ok]), np.average(re_, weights=nr[ok])])
        est = np.array(est)
        d = est[:, 0] - est[:, 1]
        rows.append(dict(outcome=o, refused=est[0, 0], executed_same_cells=est[0, 1], difference=d[0],
                         ci_low=float(np.percentile(d[1:], 2.5)), ci_high=float(np.percentile(d[1:], 97.5))))
    mt = pd.DataFrame(rows)
    mt.to_csv(f'{a.out}/matched.csv', index=False)
    print('\n## matched within (account, asset, volatility quintile)\n', mt.to_string(index=False), flush=True)

    # return model for the replays
    rb = base[ref]
    ret = (rb.next_ts - rb.t_end <= 86400) & (rb.next_size >= 0.5 * rb.size_usd)
    delays = np.maximum(np.ceil((rb.next_ts - rb.t_end)[ret].to_numpy(float) / 60), 1).astype(int)
    model = dict(p_return=float(ret.mean()), delays_min=sorted(int(x) for x in delays), n_refusals=int(len(rb)),
                 n_accounts=int(rb.account.nunique()),
                 delay_quantiles_min={q: float(np.quantile(delays, q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)},
                 definition='a refusal returns when the same account creates an increase order on the same asset and side '
                            'within 24 hours of the cancellation with at least half the refused size; delay in whole minutes')
    json.dump(model, open(f'{a.out}/return_model.json', 'w'))
    print('\nreturn model: p_return %.4f over %d refusals; delay quantiles %s' % (model['p_return'], model['n_refusals'],
                                                                              model['delay_quantiles_min']), flush=True)

    # V1: cancelled increase requests (PositionRouter keeper cancellations), same follow-up, as a check
    fs = files('v1_request_events', 'v1')
    con.read_parquet(fs, hive_partitioning=False, union_by_name=True).create_view('raw_v1')
    v1 = con.execute(f"""
        SELECT lower(account) account, event_name, lower(indexToken) token, TRY_CAST(isLong AS BOOLEAN) is_long,
               COALESCE(TRY_CAST(timestamp AS BIGINT), TRY_CAST(block_timestamp AS BIGINT), TRY_CAST(blockTimestamp AS BIGINT)) ts,
               TRY_CAST(sizeDelta AS DOUBLE)/1e30 size_usd
        FROM raw_v1 WHERE event_name IN ('CreateIncreasePosition','ExecuteIncreasePosition','CancelIncreasePosition')""").df()
    v1 = v1[(v1.ts > 1_600_000_000) & (v1.ts < SEALED)].dropna(subset=['ts'])
    v1['ts'] = v1.ts.astype('int64')
    cr = v1[v1.event_name == 'CreateIncreasePosition'][['account', 'token', 'is_long', 'ts', 'size_usd']].rename(
        columns={'ts': 'next_ts', 'size_usd': 'next_size'}).sort_values('next_ts')
    b1 = v1[v1.event_name != 'CreateIncreasePosition'].sort_values('ts')
    b1 = pd.merge_asof(b1, cr, left_on='ts', right_on='next_ts', by=['account', 'token', 'is_long'], direction='forward',
                       allow_exact_matches=False)
    d1 = (b1.next_ts - b1.ts).to_numpy(float)
    r1 = (b1.next_size / b1.size_usd).to_numpy(float)
    for m in WINDOWS:
        b1[f'within_{m}m'] = (d1 <= 60 * m).astype(float)
    b1['size50_within_24h'] = ((d1 <= 86400) & (r1 >= 0.5)).astype(float)
    t1 = b1.groupby('event_name')[[f'within_{m}m' for m in WINDOWS] + ['size50_within_24h']].mean()
    t1['n'] = b1.groupby('event_name').size()
    t1.to_csv(f'{a.out}/follow_up_v1.csv')
    print('\n## V1 (all index tokens) follow-up after an executed or cancelled increase request\n', t1.to_string(), flush=True)
    json.dump(dict(v2_counts={str(k): int(v) for k, v in counts.items()}, v2_accounts={str(k): int(v) for k, v in accounts.items()},
                   matched_cells=int(cells.sum()), refusals_in_matched_cells=int((keep & ref).sum())),
              open(f'{a.out}/summary.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
