"""GMX V2 take-profit (orderType 5, limit decrease) and stop-loss (orderType 6) orders on BTC and ETH, one row per order
created 2024-06-01 .. 2024-12-31 UTC, with every update and the terminal event seen before 2025-01-01.

Inputs (read only): tables/acquisition/orders/protocol=v2 partitions year=2023, year=2024 and time=unknown (exactly
the census inputs, so the census lifecycle can be reproduced first), plus year=2025/month=01 read only for events of
orders created in 2024 (an event dated 2024 stored there is used; a terminal event dated 2025 is only counted, and the
order stays "live" at 2025-01-01). Only tradeActions events with a source time before 2025-01-01 are used; the
source_entity='orders' snapshot rows (no event time, status as of the snapshot) are never used.

Prices: GMX V2 stores prices as USD x 10^(30 - index-token decimals). The exponent is found per market from the
executed orders' indexTokenPriceMin (the only exponent in {22, 24, 12, 18} that puts the median in the asset's
H2 2024 range) and must equal 30 - 8 (BTC) or 30 - 18 (ETH).

Outputs (--out): stop_orders.parquet, census_repro_*.csv (census tables recomputed from the same events and compared
cell by cell with the saved census tables), period_lifecycle.csv, period_stop_loss_summary.csv, price_scale.csv,
reasons.csv, report.json.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse, glob, json, os, sys, time
import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from keccak import keccak256, position_key  # noqa: E402

D = os.environ.get('STOPS_D', DATA_ROOT + '/gmx-arbitrum/tables/acquisition/orders/protocol=v2')
CENSUS = os.environ.get('STOPS_CENSUS', DATA_ROOT + '/census/out')
SEALED = 1735689600      # 2025-01-01T00:00:00Z
START = int(os.environ.get('STOPS_START', 1717200000))   # default 2024-06-01T00:00:00Z; earlier for the data-scale runs
JUL1 = 1719792000        # 2024-07-01T00:00:00Z
DEC = {'BTC': 8, 'ETH': 18}
RANGE = {'BTC': (48_000.0, 110_000.0), 'ETH': (2_000.0, 4_200.0)}   # Binance 1m low / high 2024-06..12: 48,888-108,367 / 2,112-4,110
if START < 1717200000:   # GMX V2 began in August 2023: Binance 1m low / high 2023-08..2024-12 is about 24,900-108,400 / 1,520-4,110
    RANGE = {'BTC': (15_000.0, 110_000.0), 'ETH': (800.0, 4_200.0)}

ERRORS = """OrderNotFulfillableAtAcceptablePrice(uint256,uint256) EmptyPosition() InsufficientCollateralUsd(int256)
InsufficientCollateralAmount(uint256,int256) InvalidDecreaseOrderSize(uint256,uint256) UnableToWithdrawCollateral(int256)
LiquidatablePosition(string,int256,int256,int256) PositionShouldNotBeLiquidated(string,int256,int256,int256)
MinPositionSize(uint256,uint256) InvalidOrderPrices(uint256,uint256,uint256,uint256) PriceImpactLargerThanOrderSize(int256,uint256)
InsufficientOutputAmount(uint256,uint256) InsufficientSwapOutputAmount(uint256,uint256) OrderValidFromTimeNotReached(uint256,uint256)
InvalidPositionSizeValues(uint256,uint256) UnexpectedPositionState() InsufficientReserve(uint256,uint256)
InsufficientReserveForOpenInterest(uint256,uint256) MaxOpenInterestExceeded(uint256,uint256) DisabledFeature(bytes32) EmptyOrder()
OrderTypeCannotBeCreated(uint256) UnsupportedOrderType(uint256) UnsupportedOrderType() InvalidKeeperForFrozenOrder(address)
NegativeExecutionPrice(int256,uint256,uint256,int256,uint256) InsufficientExecutionGasForErrorHandling(uint256,uint256)
InsufficientExecutionGas(uint256,uint256,uint256) MaxAutoCancelOrdersExceeded(uint256,uint256)
InvalidCollateralTokenForMarket(address,address) EmptyPrimaryPrice(address) PnlOvercorrected(int256,uint256)
OracleTimestampsAreSmallerThanRequired(uint256,uint256) OracleTimestampsAreLargerThanRequestExpirationTime(uint256,uint256,uint256)
InvalidSizeDeltaForAdl(uint256,uint256) MaxPoolAmountExceeded(uint256,uint256) MaxPoolUsdForDepositExceeded(uint256,uint256)
UsdDeltaExceedsPoolValue(int256,uint256) InsufficientPoolAmount(uint256,uint256) InvalidPositionMarket(address)
EmptySizeDeltaInTokens() InvalidTokenIn(address,address) EmptyMarket() OrderAlreadyFrozen() InvalidOrderType(uint256)
InsufficientWntAmountForExecutionFee(uint256,uint256) InsufficientExecutionFee(uint256,uint256) EmptyAccount()
InvalidReceiver(address) PositionNotFound(bytes32) InsufficientFundsToPayForCosts(uint256,string)
InvalidOutputToken(address,address) InvalidSwapOutputToken(address,address) SwapPriceImpactExceedsAmountIn(uint256,int256)
UsdDeltaExceedsLongOpenInterest(int256,uint256) UsdDeltaExceedsShortOpenInterest(int256,uint256) Error(string) Panic(uint256)""".split()
SELECTOR = {'0x' + keccak256(s.encode()).hex()[:8]: s.split('(')[0] for s in ERRORS}


def files(parts):
    out = []
    for p in parts:
        out += glob.glob(f'{D}/{p}/**/*.parquet', recursive=True)
    return sorted(out)


def decode(reason, rbytes):
    """Readable cancel / freeze reason: the reason string when GMX gave one, else the custom error name."""
    if reason not in (None, '', 'None'):
        return str(reason)
    if rbytes in (None, '', 'None', '0x'):
        return 'none'
    sel = str(rbytes)[:10].lower()
    name = SELECTOR.get(sel, 'unknown ' + sel)
    if name == 'Error':           # Error(string): decode the message
        try:
            raw = bytes.fromhex(str(rbytes)[10:])
            n = int.from_bytes(raw[32:64], 'big')
            name = 'Error: ' + raw[64:64 + n].decode('utf-8', 'replace')
        except Exception:
            pass
    return name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--threads', type=int, default=8)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    con = duckdb.connect()
    con.execute(f'SET threads={a.threads}')
    con.execute('SET preserve_insertion_order=false')
    report = {'selectors_known': len(SELECTOR)}

    def save(name, sql_or_df, show=True):
        df = con.execute(sql_or_df).df() if isinstance(sql_or_df, str) else sql_or_df
        df.to_csv(f'{a.out}/{name}.csv', index=False)
        if show:
            print(f'\n## {name}\n{df.to_string(index=False, max_rows=120)[:15000]}', flush=True)
        return df

    # ---------------------------------------------------------------- events, exactly the census scope
    fs = files(('year=2023', 'year=2024', 'time=unknown'))
    print('files', len(fs), flush=True)
    con.read_parquet(fs, hive_partitioning=False, union_by_name=True).create_view('raw')
    sel = f"""
        SELECT lower(account) AS account, orderKey, decision_asset AS asset, eventName,
               TRY_CAST(orderType AS INTEGER) AS order_type, TRY_CAST(isLong AS BOOLEAN) AS is_long,
               TRY_CAST(source_timestamp_seconds AS BIGINT) AS ts,
               TRY_CAST(sizeDeltaUsd AS DOUBLE) / 1e30 AS size_usd,
               TRY_CAST(initialCollateralDeltaAmount AS DOUBLE) AS coll_delta_raw,
               TRY_CAST(triggerPrice AS DOUBLE) AS trigger_price, TRY_CAST(acceptablePrice AS DOUBLE) AS acceptable_price,
               TRY_CAST(executionPrice AS DOUBLE) AS execution_price,
               COALESCE(reason, cancelledReason, frozenReason) AS reason_text, status, source_entity,
               lower(marketAddress) AS market, lower(initialCollateralTokenAddress) AS coll_token,
               lower(positionKey) AS position_key_rec, transactionHash AS tx, source_entity_id AS event_id,
               CAST(triggerPrice AS VARCHAR) AS trigger_raw, CAST(acceptablePrice AS VARCHAR) AS acceptable_raw,
               CAST(executionPrice AS VARCHAR) AS execution_raw,
               TRY_CAST(indexTokenPriceMin AS DOUBLE) AS idx_min, TRY_CAST(indexTokenPriceMax AS DOUBLE) AS idx_max,
               CAST(initialCollateralDeltaAmount AS VARCHAR) AS coll_delta_str, CAST(sizeDeltaUsd AS VARCHAR) AS size_raw,
               reason AS reason_raw, reasonBytes AS reason_bytes, TRY_CAST(decreasePositionSwapType AS INTEGER) AS swap_type,
               TRY_CAST(positionSizeInUsd AS DOUBLE) / 1e30 AS position_size_after_usd,
               CAST(positionLifecycleId AS VARCHAR) AS lifecycle_id"""
    con.execute(f"""CREATE TABLE ev AS {sel} FROM raw
                    WHERE decision_asset IN ('BTC','ETH') AND TRY_CAST(source_timestamp_seconds AS BIGINT) < {SEALED}""")
    report['ev_rows'] = con.execute('SELECT count(*), count(DISTINCT orderKey), min(ts), max(ts) FROM ev').fetchone()
    report['ev_source_entities'] = con.execute('SELECT source_entity, count(*) FROM ev GROUP BY 1').fetchall()
    report['raw_rows_dropped_by_census_filter'] = con.execute(f"""SELECT source_entity, decision_asset IN ('BTC','ETH'),
        TRY_CAST(source_timestamp_seconds AS BIGINT) IS NULL, count(*) FROM raw
        WHERE NOT (decision_asset IN ('BTC','ETH') AND COALESCE(TRY_CAST(source_timestamp_seconds AS BIGINT) < {SEALED}, false))
        GROUP BY ALL""").fetchall()
    print('ev rows / keys / ts range:', report['ev_rows'], report['ev_source_entities'], flush=True)
    print('rows outside the census filter:', report['raw_rows_dropped_by_census_filter'], flush=True)

    # ---------------------------------------------------------------- census lifecycle, same SQL as census.py
    con.execute("""
        CREATE TABLE lifecycle AS
        SELECT orderKey, any_value(account) account, any_value(asset) asset,
               max(order_type) order_type, bool_or(is_long) is_long,
               min(CASE WHEN eventName='OrderCreated' THEN ts END) created_ts,
               min(CASE WHEN eventName='OrderExecuted' THEN ts END) executed_ts,
               min(CASE WHEN eventName='OrderCancelled' THEN ts END) cancelled_ts,
               min(CASE WHEN eventName='OrderFrozen' THEN ts END) frozen_ts,
               min(CASE WHEN eventName='OrderUpdated' THEN ts END) updated_ts,
               max(CASE WHEN eventName='OrderCreated' THEN size_usd END) created_size,
               max(CASE WHEN eventName='OrderExecuted' THEN size_usd END) executed_size,
               max(CASE WHEN eventName='OrderCreated' THEN coll_delta_raw END) created_coll,
               max(CASE WHEN eventName='OrderCreated' THEN trigger_price END) trigger_price,
               any_value(CASE WHEN eventName IN ('OrderCancelled','OrderFrozen') THEN reason_text END) reason_text,
               bool_or(eventName='OrderExecuted') executed, bool_or(eventName='OrderCancelled') cancelled,
               bool_or(eventName='OrderFrozen') frozen, bool_or(eventName='OrderCreated') created,
               min(ts) first_ts
        FROM ev GROUP BY orderKey""")
    con.execute("""
        ALTER TABLE lifecycle ADD COLUMN terminal VARCHAR;
        UPDATE lifecycle SET terminal = CASE WHEN executed THEN 'executed' WHEN cancelled THEN 'cancelled'
                                             WHEN frozen THEN 'frozen only' WHEN created THEN 'created only' ELSE 'no creation seen' END""")
    con.execute("""ALTER TABLE lifecycle ADD COLUMN kind VARCHAR; UPDATE lifecycle SET kind = CASE
        WHEN order_type IN (2,3) AND COALESCE(created_size, executed_size, 0) = 0 AND COALESCE(created_coll,0) > 0 THEN 'collateral deposit only'
        WHEN order_type IN (4,5,6) AND COALESCE(created_size, executed_size, 0) = 0 THEN 'collateral withdrawal only'
        WHEN order_type = 2 THEN 'market increase' WHEN order_type = 3 THEN 'limit increase'
        WHEN order_type = 4 THEN 'market decrease' WHEN order_type = 5 THEN 'limit decrease (take profit)'
        WHEN order_type = 6 THEN 'stop-loss decrease' WHEN order_type = 7 THEN 'liquidation'
        WHEN order_type IN (0,1) THEN 'swap' ELSE 'other/unknown type ' || COALESCE(order_type::VARCHAR,'null') END""")
    repro_kt = save('census_repro_lifecycle_by_kind_terminal', """
        SELECT kind, terminal, count(*) n, count(DISTINCT account) accounts, round(sum(COALESCE(created_size, executed_size))/1e6, 1) size_musd
        FROM lifecycle GROUP BY 1,2 ORDER BY 1, n DESC""", show=False)
    repro_sl = save('census_repro_stop_loss_summary', """
        SELECT terminal, count(*) n, count(DISTINCT account) accounts,
               round(avg(CASE WHEN cancelled_ts IS NOT NULL THEN cancelled_ts - created_ts END)/3600, 1) mean_hours_to_cancel,
               round(median(CASE WHEN cancelled_ts IS NOT NULL THEN cancelled_ts - created_ts END)/3600, 2) median_hours_to_cancel
        FROM lifecycle WHERE kind = 'stop-loss decrease' GROUP BY 1 ORDER BY n DESC""", show=False)
    repro_yr = save('census_repro_lifecycle_by_year', """
        SELECT strftime(to_timestamp(first_ts), '%Y') AS yr, kind, terminal, count(*) n FROM lifecycle GROUP BY 1,2,3 ORDER BY 1,2,n DESC""", show=False)
    comp = {}
    for name, mine, keys in (('v2_lifecycle_by_kind_terminal', repro_kt, ['kind', 'terminal']),
                             ('v2_stop_loss_summary', repro_sl, ['terminal']),
                             ('v2_lifecycle_by_year', repro_yr, ['yr', 'kind', 'terminal'])):
        path = f'{CENSUS}/{name}.csv'
        if not os.path.exists(path):
            comp[name] = 'census file missing'
            continue
        theirs = pd.read_csv(path).rename(columns={'year': 'yr'})
        if 'yr' in theirs:
            theirs['yr'] = theirs['yr'].astype(str)
        m = mine.copy()
        if 'yr' in m:
            m['yr'] = m['yr'].astype(str)
        j = theirs.merge(m, on=keys, how='outer', suffixes=('_census', '_repro'), indicator=True)
        cond = (j['_merge'] != 'both') | (j['n_census'] != j['n_repro'])
        if 'accounts_census' in j:
            cond = cond | (j['accounts_census'] != j['accounts_repro'])
        bad = j[cond]
        comp[name] = {'rows': int(len(j)), 'mismatched_rows': int(len(bad)),
                      'examples': bad.head(10).astype(str).to_dict('records')}
    report['census_reproduction'] = comp
    print('\n## census reproduction', json.dumps(comp, indent=1, default=str), flush=True)

    # ---------------------------------------------------------------- orders in the period (types 5 / 6)
    con.execute(f"""CREATE TABLE period AS SELECT * FROM lifecycle
                    WHERE order_type IN (5, 6) AND created_ts >= {START} AND created_ts < {SEALED}""")
    save('period_lifecycle', """
        SELECT order_type, kind, terminal, count(*) n, count(DISTINCT account) accounts,
               round(sum(COALESCE(created_size, executed_size))/1e6, 1) size_musd FROM period GROUP BY 1,2,3 ORDER BY 1,2, n DESC""")
    save('period_stop_loss_summary', """
        SELECT terminal, count(*) n, count(DISTINCT account) accounts,
               round(avg(CASE WHEN cancelled_ts IS NOT NULL THEN cancelled_ts - created_ts END)/3600, 1) mean_hours_to_cancel,
               round(median(CASE WHEN cancelled_ts IS NOT NULL THEN cancelled_ts - created_ts END)/3600, 2) median_hours_to_cancel
        FROM period WHERE kind = 'stop-loss decrease' GROUP BY 1 ORDER BY n DESC""")
    report['period_type56_without_creation_seen'] = con.execute(f"""SELECT order_type, count(*) FROM lifecycle
        WHERE order_type IN (5,6) AND NOT created AND first_ts >= {START} GROUP BY 1""").fetchall()
    report['pre_june_orders_live_on_jul1'] = con.execute(f"""SELECT order_type, count(*) FROM lifecycle
        WHERE order_type IN (5,6) AND created_ts < {START} AND COALESCE(executed_ts, cancelled_ts, {SEALED}) >= {JUL1}
        GROUP BY 1 ORDER BY 1""").fetchall()
    report['created_in_2024_before_june'] = con.execute(f"""SELECT order_type, count(*) FROM lifecycle
        WHERE order_type IN (5,6) AND created_ts >= 1704067200 AND created_ts < {START} GROUP BY 1 ORDER BY 1""").fetchall()
    print('no creation seen:', report['period_type56_without_creation_seen'], ' pre-June live on 1 July:',
          report['pre_june_orders_live_on_jul1'], flush=True)

    # 2025-01 partition: only events of the period's orders
    fs25 = files(('year=2025/month=01',))
    con.read_parquet(fs25, hive_partitioning=False, union_by_name=True).create_view('raw25a')
    have = {r[0] for r in con.execute('DESCRIBE raw25a').fetchall()}
    need = {r[0] for r in con.execute('DESCRIBE raw').fetchall()}
    missing = sorted(need - have)
    report['p2025_01_missing_columns'] = missing
    con.execute('CREATE VIEW raw25 AS SELECT *' + ''.join(f', NULL::VARCHAR AS "{c}"' for c in missing) + ' FROM raw25a')
    con.execute(f"""CREATE TABLE ev25 AS {sel} FROM raw25
                    WHERE decision_asset IN ('BTC','ETH') AND orderKey IN (SELECT orderKey FROM period)""")
    report['p2025_01_events_of_period_orders'] = con.execute(f"""SELECT ts < {SEALED} dated_2024, eventName, count(*) FROM ev25
        GROUP BY ALL ORDER BY 1, 2""").fetchall()
    report['p2025_01_terminal_events_of_orders_live_at_end'] = con.execute(f"""SELECT e.eventName, count(DISTINCT e.orderKey) FROM ev25 e
        JOIN period p USING (orderKey) WHERE e.ts >= {SEALED} AND p.terminal IN ('created only', 'frozen only')
        AND e.eventName IN ('OrderExecuted', 'OrderCancelled') GROUP BY 1""").fetchall()
    print('2025-01 partition:', report['p2025_01_events_of_period_orders'], report['p2025_01_terminal_events_of_orders_live_at_end'], flush=True)
    n_misplaced = con.execute(f'SELECT count(*) FROM ev25 WHERE ts < {SEALED}').fetchone()[0]

    # ---------------------------------------------------------------- price scale per market
    scale = con.execute(f"""
        SELECT asset, market, count(*) n_exec, median(idx_min) med_idx_min, median(execution_price) med_exec,
               min(execution_price) min_exec, max(execution_price) max_exec
        FROM ev WHERE eventName = 'OrderExecuted' AND ts >= {START} AND idx_min > 0 GROUP BY 1, 2 ORDER BY 1, 3 DESC""").df()
    exps = []
    for _, r in scale.iterrows():
        lo, hi = RANGE[r['asset']]
        fits = [k for k in (22, 24, 12, 18, 20, 14) if lo <= r['med_idx_min'] / 10.0 ** k <= hi]
        exps.append(fits[0] if len(fits) == 1 else None)
    scale['exponent_found'] = exps
    scale['exponent_rule'] = [30 - DEC[x] for x in scale['asset']]
    scale['med_idx_min_usd'] = scale['med_idx_min'] / 10.0 ** scale['exponent_rule']
    scale['min_exec_usd'] = scale['min_exec'] / 10.0 ** scale['exponent_rule']
    scale['max_exec_usd'] = scale['max_exec'] / 10.0 ** scale['exponent_rule']
    save('price_scale', scale)
    report['price_scale_all_markets_match_rule'] = bool((scale['exponent_found'] == scale['exponent_rule']).all())

    # ---------------------------------------------------------------- per-order rows
    evs = con.execute(f"""
        SELECT e.* FROM ev e WHERE e.orderKey IN (SELECT orderKey FROM period)
        UNION ALL SELECT e.* FROM ev25 e WHERE e.ts < {SEALED}""").df()
    evs['seq'] = pd.to_numeric(evs['event_id'].str.split(':').str[-1], errors='coerce')
    evs = evs.sort_values(['orderKey', 'ts', 'seq']).reset_index(drop=True)
    evs['p_scale'] = 10.0 ** (30 - evs['asset'].map(DEC))
    for c in ('trigger_price', 'acceptable_price', 'execution_price', 'idx_min', 'idx_max'):
        evs[c + '_usd'] = evs[c] / evs['p_scale']
    report['events_used'] = evs.groupby('eventName').size().to_dict()

    cr = evs[evs.eventName == 'OrderCreated']
    report['orders_with_several_created_events'] = int((cr.groupby('orderKey').size() > 1).sum())
    cr = cr.drop_duplicates('orderKey', keep='first').set_index('orderKey')
    keys = con.execute('SELECT orderKey FROM period ORDER BY created_ts, orderKey').df()['orderKey']
    o = pd.DataFrame(index=pd.Index(keys, name='orderKey'))
    o['account'] = cr['account']
    o['asset'] = cr['asset']
    o['market'] = cr['market']
    o['is_long'] = cr['is_long']
    o['order_type'] = cr['order_type']
    o['order_key'] = o.index.str.lower()
    o['collateral_token'] = cr['coll_token']
    o['position_key_recorded'] = cr['position_key_rec']
    t1 = time.time()
    combos = {k: position_key(*k) for k in set(zip(o['account'], o['market'], o['collateral_token'], o['is_long']))}
    o['position_key'] = [combos[k] for k in zip(o['account'], o['market'], o['collateral_token'], o['is_long'])]
    print(f'position keys: {len(combos)} combos in {time.time() - t1:.0f}s', flush=True)
    o['position_key_matches_recorded'] = o['position_key'] == o['position_key_recorded']
    o['position_lifecycle_id_at_creation'] = cr['lifecycle_id']
    o['created_ts'] = cr['ts'].astype('int64')
    o['created_tx'] = cr['tx']
    o['trigger_price_raw'] = cr['trigger_raw']
    o['trigger_price_usd'] = cr['trigger_price_usd']
    o['acceptable_price_usd'] = cr['acceptable_price_usd']
    o['size_delta_usd'] = cr['size_usd']
    o['initial_collateral_delta_raw'] = cr['coll_delta_str']
    o['decrease_position_swap_type'] = cr['swap_type']
    lc = con.execute('SELECT orderKey, kind, terminal AS census_terminal FROM period').df().set_index('orderKey')
    o['kind'] = lc['kind']
    o['census_terminal'] = lc['census_terminal']

    up = evs[evs.eventName == 'OrderUpdated']
    upd = {k: [dict(ts=int(r.ts), trigger_price_usd=float(r.trigger_price_usd), trigger_price_raw=str(r.trigger_raw),
                    acceptable_price_usd=float(r.acceptable_price_usd), size_delta_usd=float(r.size_usd))
               for r in g.itertuples()] for k, g in up.groupby('orderKey')}
    o['updates'] = [upd.get(k, []) for k in o.index]
    o['n_updates'] = o['updates'].map(len)

    first = lambda name: evs[evs.eventName == name].drop_duplicates('orderKey', keep='first').set_index('orderKey')
    ex, ca, fr = first('OrderExecuted'), first('OrderCancelled'), first('OrderFrozen')
    o['executed_ts'] = ex['ts'].reindex(o.index).astype('Int64')
    o['cancelled_ts'] = ca['ts'].reindex(o.index).astype('Int64')
    o['frozen_ts'] = fr['ts'].reindex(o.index).astype('Int64')
    o['n_frozen'] = evs[evs.eventName == 'OrderFrozen'].groupby('orderKey').size().reindex(o.index).fillna(0).astype(int)
    o['status'] = np.select([o['executed_ts'].notna(), o['cancelled_ts'].notna(), o['frozen_ts'].notna()],
                            ['executed', 'cancelled', 'frozen'], 'live')
    o['terminal_ts'] = o['executed_ts'].fillna(o['cancelled_ts']).fillna(o['frozen_ts']).astype('Int64')
    report['orders_executed_and_cancelled'] = int((o['executed_ts'].notna() & o['cancelled_ts'].notna()).sum())
    o['cancel_reason'] = [decode(r, b) if isinstance(r, str) or isinstance(b, str) else None
                          for r, b in zip(ca['reason_raw'].reindex(o.index), ca['reason_bytes'].reindex(o.index))]
    o.loc[o['cancelled_ts'].isna(), 'cancel_reason'] = None
    o['cancel_reason_selector'] = ca['reason_bytes'].reindex(o.index).str[:10]
    o['frozen_reason'] = [decode(None, b) if isinstance(b, str) else None for b in fr['reason_bytes'].reindex(o.index)]
    o.loc[o['frozen_ts'].isna(), 'frozen_reason'] = None
    o['execution_price_raw'] = ex['execution_raw'].reindex(o.index)
    o['execution_price_usd'] = ex['execution_price_usd'].reindex(o.index)
    o['exec_index_price_min_usd'] = ex['idx_min_usd'].reindex(o.index)
    o['exec_index_price_max_usd'] = ex['idx_max_usd'].reindex(o.index)
    o['executed_size_delta_usd'] = ex['size_usd'].reindex(o.index)
    o['executed_tx'] = ex['tx'].reindex(o.index)
    o['position_size_after_exec_usd'] = ex['position_size_after_usd'].reindex(o.index)
    o['cancel_index_price_min_usd'] = ca['idx_min_usd'].reindex(o.index)
    o['position_lifecycle_id_at_terminal'] = ex['lifecycle_id'].reindex(o.index).fillna(ca['lifecycle_id'].reindex(o.index))
    report['lifecycle_id_examples'] = o[['position_lifecycle_id_at_creation', 'position_lifecycle_id_at_terminal']].dropna().head(5).values.tolist()
    report['lifecycle_id_null_at_creation'] = int(o['position_lifecycle_id_at_creation'].isna().sum())
    both = o[['position_lifecycle_id_at_creation', 'position_lifecycle_id_at_terminal']].dropna()
    report['lifecycle_id_creation_ne_terminal'] = [int((both.iloc[:, 0] != both.iloc[:, 1]).sum()), int(len(both))]
    # trigger in force at the terminal event (last update at or before it), and at the end of 2024
    last_trig, trig_end = [], []
    for k, trig0, tend, ups in zip(o.index, o['trigger_price_usd'], o['terminal_ts'], o['updates']):
        t = trig0
        for u in ups:
            if pd.isna(tend) or u['ts'] <= tend:
                t = u['trigger_price_usd']
        last_trig.append(t)
        trig_end.append(ups[-1]['trigger_price_usd'] if ups else trig0)
    o['trigger_price_usd_at_terminal'] = last_trig
    o['trigger_price_usd_last'] = trig_end
    o['updates_after_terminal'] = [sum(1 for u in ups if not pd.isna(tend) and u['ts'] > tend)
                                   for ups, tend in zip(o['updates'], o['terminal_ts'])]
    o = o.reset_index(drop=True)

    # ---------------------------------------------------------------- checks inside the job
    chk = {}
    chk['rows'] = int(len(o))
    chk['rows_by_type_status'] = o.groupby(['order_type', 'status']).size().reset_index(name='n').values.tolist()
    chk['status_vs_census_terminal'] = pd.crosstab(o['status'], o['census_terminal']).to_dict()
    chk['position_key_matches_recorded'] = int(o['position_key_matches_recorded'].sum())
    chk['misplaced_2024_events_in_2025_partition'] = int(n_misplaced)
    for asset, (lo, hi) in RANGE.items():
        m = o['asset'] == asset
        for c in ('execution_price_usd', 'exec_index_price_min_usd'):
            v = o.loc[m, c].dropna()
            chk[f'{asset}_{c}_in_range'] = [int(v.between(lo, hi).sum()), int(len(v)), float(v.min()), float(v.max())]
        v = o.loc[m, 'trigger_price_usd']
        chk[f'{asset}_trigger_in_range'] = [int(v.between(lo, hi).sum()), int(len(v))]
        chk[f'{asset}_trigger_within_half_to_double_range'] = int(v.between(lo / 2, hi * 2).sum())
        chk[f'{asset}_trigger_zero'] = int((v == 0).sum())
        chk[f'{asset}_trigger_quantiles'] = v.quantile([0, .001, .01, .5, .99, .999, 1]).round(2).tolist()
    exs = o[(o.status == 'executed') & (o.kind == 'stop-loss decrease')]
    r = (exs['execution_price_usd'] / exs['trigger_price_usd_at_terminal'] - 1).abs()
    chk['executed_sl_exec_vs_trigger_abs_dev_quantiles'] = r.quantile([.5, .9, .99, .999, 1]).round(5).tolist()
    chk['executed_sl_within_2pct_all'] = [int((r <= 0.02).sum()), int(len(r))]
    samp = exs.sample(n=min(200, len(exs)), random_state=0)
    rs = (samp['execution_price_usd'] / samp['trigger_price_usd_at_terminal'] - 1).abs()
    chk['executed_sl_sample200_within_2pct'] = [int((rs <= 0.02).sum()), int(len(rs))]
    report['checks'] = chk
    reasons = o[o.status.isin(['cancelled', 'frozen'])].groupby(['order_type', 'status', 'cancel_reason', 'frozen_reason'],
                                                                 dropna=False).size().reset_index(name='n')
    save('reasons', reasons)
    print('\n## checks', json.dumps(chk, indent=1, default=str), flush=True)

    # ---------------------------------------------------------------- write
    upd_type = pa.list_(pa.struct([('ts', pa.int64()), ('trigger_price_usd', pa.float64()), ('trigger_price_raw', pa.string()),
                                   ('acceptable_price_usd', pa.float64()), ('size_delta_usd', pa.float64())]))
    fields = []
    for c in o.columns:
        if c == 'updates':
            fields.append(pa.field(c, upd_type))
        elif c in ('executed_ts', 'cancelled_ts', 'frozen_ts', 'terminal_ts', 'created_ts'):
            fields.append(pa.field(c, pa.int64()))
        elif c in ('order_type', 'decrease_position_swap_type', 'n_updates', 'n_frozen', 'updates_after_terminal'):
            fields.append(pa.field(c, pa.int32()))
        elif c in ('is_long', 'position_key_matches_recorded'):
            fields.append(pa.field(c, pa.bool_()))
        elif pd.api.types.is_numeric_dtype(o[c].dtype):
            fields.append(pa.field(c, pa.float64()))
        else:
            fields.append(pa.field(c, pa.string()))
    schema = pa.schema(fields)
    arrays = []
    for f in schema:
        col = o[f.name]
        if f.name == 'updates':
            arrays.append(pa.array(col.tolist(), type=f.type))
        elif pa.types.is_integer(f.type):
            arrays.append(pa.array([None if pd.isna(x) else int(x) for x in col], type=f.type))
        elif pa.types.is_boolean(f.type):
            arrays.append(pa.array([None if pd.isna(x) else bool(x) for x in col], type=f.type))
        elif pa.types.is_string(f.type):
            arrays.append(pa.array([None if (x is None or x is pd.NA or (isinstance(x, float) and np.isnan(x))) else str(x) for x in col], type=f.type))
        else:
            arrays.append(pa.array(col.astype('float64').to_numpy(), type=f.type))
    pq.write_table(pa.Table.from_arrays(arrays, schema=schema), f'{a.out}/stop_orders.parquet', compression='zstd')
    report['seconds'] = round(time.time() - t0)
    json.dump(report, open(f'{a.out}/report.json', 'w'), indent=1, default=str)
    print('\nwrote', len(o), 'rows;', json.dumps({k: report[k] for k in report if k not in ('checks', 'census_reproduction')}, default=str), flush=True)


if __name__ == '__main__':
    main()
