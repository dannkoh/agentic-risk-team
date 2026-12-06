"""E0 census of what the position-change reader never sees, pre-2025 only, BTC and ETH.

V2 (tables/acquisition/orders): every order's lifecycle from its OrderCreated / OrderExecuted / OrderCancelled /
OrderFrozen events: counts by order type and terminal status, cancellation and freeze reasons, resting stop-loss
orders that never fired, collateral-only orders, and what the trader did after a refusal the venue imposed
(next increase on the same market and side within 1, 5 and 60 minutes and 24 hours; size relative to the refused
order), against the same follow-up rates after an executed increase.
V1 (tables/acquisition/v1_request_events): PositionRouter requests created, executed and cancelled, with the same
resubmission analysis after a cancelled increase; OrderBook stop-loss and take-profit orders created, executed,
cancelled and updated.
Writes JSON and CSV tables to --out and prints the headline tables.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import argparse, glob, json, os, re
from collections import Counter
import duckdb

D = DATA_ROOT + '/gmx-arbitrum/tables/acquisition'
SEALED = 1735689600  # 2025-01-01T00:00:00Z in seconds
TOKENS = {'0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f': 'BTC', '0x82af49447d8a07e3bd95bd0d56f35241523fbab1': 'ETH'}
WINDOWS = {'1m': 60, '5m': 300, '60m': 3600, '24h': 86400}


def files(table, protocol):
    out = []
    for part in ('year=2021', 'year=2022', 'year=2023', 'year=2024', 'time=unknown'):
        out += glob.glob(f'{D}/{table}/protocol={protocol}/{part}/**/*.parquet', recursive=True)
    return sorted(out)


def classify_reason(s):
    if s is None:
        return 'none'
    t = str(s)
    low = t.lower()
    if 'user' in low:
        return 'user cancelled'
    if 'acceptableprice' in low or 'acceptable_price' in low or 'price' in low:
        return 'price not acceptable'
    if 'openinterest' in low or 'reserve' in low or 'pool' in low or 'maxsize' in low or 'globalsize' in low:
        return 'open-interest or reserve cap'
    if 'collateral' in low or 'leverage' in low or 'liquidat' in low or 'margin' in low:
        return 'collateral or leverage limit'
    if 'size' in low or 'minposition' in low:
        return 'size limit'
    if 'expired' in low or 'timeout' in low or 'delay' in low or 'oracle' in low:
        return 'timing or oracle'
    return 'other: ' + t[:60]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--threads', type=int, default=8)
    ap.add_argument('--skip-v2', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET threads={a.threads}")
    con.execute("SET preserve_insertion_order=false")
    report = {}

    def save(name, rel_or_sql):
        df = con.execute(rel_or_sql).df() if isinstance(rel_or_sql, str) else rel_or_sql.df()
        df.to_csv(f'{a.out}/{name}.csv', index=False)
        print(f'\n## {name}\n{df.to_string(index=False, max_rows=80)[:12000]}', flush=True)
        return df

    # ------------------------------------------------------------------ V2 orders
    fs = [] if a.skip_v2 else files('orders', 'v2')
    if not a.skip_v2:
        print('v2 order files', len(fs), flush=True)
        con.read_parquet(fs, hive_partitioning=False, union_by_name=True).create_view('raw_v2')
        con.execute(f"""
            CREATE TABLE ev AS
            SELECT lower(account) AS account, orderKey, decision_asset AS asset, eventName,
                   TRY_CAST(orderType AS INTEGER) AS order_type, TRY_CAST(isLong AS BOOLEAN) AS is_long,
                   TRY_CAST(source_timestamp_seconds AS BIGINT) AS ts,
                   TRY_CAST(sizeDeltaUsd AS DOUBLE) / 1e30 AS size_usd,
                   TRY_CAST(initialCollateralDeltaAmount AS DOUBLE) AS coll_delta_raw,
                   TRY_CAST(triggerPrice AS DOUBLE) AS trigger_price, TRY_CAST(acceptablePrice AS DOUBLE) AS acceptable_price,
                   TRY_CAST(executionPrice AS DOUBLE) AS execution_price,
                   COALESCE(reason, cancelledReason, frozenReason) AS reason_text, status, source_entity
            FROM raw_v2
            WHERE decision_asset IN ('BTC','ETH') AND TRY_CAST(source_timestamp_seconds AS BIGINT) < {SEALED}""")
        report['v2_rows'] = con.execute("SELECT count(*), min(ts), max(ts), count(DISTINCT orderKey), count(DISTINCT account) FROM ev").fetchall()[0]
        print('v2 rows, min ts, max ts, orders, accounts:', report['v2_rows'], flush=True)
        save('v2_event_names', "SELECT source_entity, eventName, status, count(*) n FROM ev GROUP BY 1,2,3 ORDER BY n DESC")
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
        reasons = Counter()
        for (r, n) in con.execute("SELECT reason_text, count(*) FROM lifecycle WHERE terminal IN ('cancelled','frozen only') GROUP BY 1 ORDER BY 2 DESC").fetchall():
            reasons[str(r)[:120]] += n
        report['v2_reason_vocabulary'] = reasons.most_common(60)
        print('\n## v2 cancel/freeze reason vocabulary (top 60)')
        for r, n in reasons.most_common(60):
            print(f'{n:>9}  {r}')
        con.create_function('classify_reason', classify_reason, ['VARCHAR'], 'VARCHAR', null_handling='special')
        con.execute("ALTER TABLE lifecycle ADD COLUMN reason_class VARCHAR; UPDATE lifecycle SET reason_class = classify_reason(reason_text)")
        con.execute("""ALTER TABLE lifecycle ADD COLUMN kind VARCHAR; UPDATE lifecycle SET kind = CASE
            WHEN order_type IN (2,3) AND COALESCE(created_size, executed_size, 0) = 0 AND COALESCE(created_coll,0) > 0 THEN 'collateral deposit only'
            WHEN order_type IN (4,5,6) AND COALESCE(created_size, executed_size, 0) = 0 THEN 'collateral withdrawal only'
            WHEN order_type = 2 THEN 'market increase' WHEN order_type = 3 THEN 'limit increase'
            WHEN order_type = 4 THEN 'market decrease' WHEN order_type = 5 THEN 'limit decrease (take profit)'
            WHEN order_type = 6 THEN 'stop-loss decrease' WHEN order_type = 7 THEN 'liquidation'
            WHEN order_type IN (0,1) THEN 'swap' ELSE 'other/unknown type ' || COALESCE(order_type::VARCHAR,'null') END""")
        save('v2_lifecycle_by_kind_terminal', """
            SELECT kind, terminal, count(*) n, count(DISTINCT account) accounts, round(sum(COALESCE(created_size, executed_size))/1e6, 1) size_musd
            FROM lifecycle GROUP BY 1,2 ORDER BY 1, n DESC""")
        save('v2_lifecycle_by_year', """
            SELECT strftime(to_timestamp(first_ts), '%Y') AS yr, kind, terminal, count(*) n FROM lifecycle GROUP BY 1,2,3 ORDER BY 1,2,n DESC""")
        save('v2_refusals_by_reason', """
            SELECT kind, terminal, reason_class, count(*) n, count(DISTINCT account) accounts FROM lifecycle
            WHERE terminal IN ('cancelled','frozen only') GROUP BY 1,2,3 ORDER BY 1, n DESC""")
        # stop-losses: created but never executed, and how many positions ever had one resting
        save('v2_stop_loss_summary', """
            SELECT terminal, count(*) n, count(DISTINCT account) accounts,
                   round(avg(CASE WHEN cancelled_ts IS NOT NULL THEN cancelled_ts - created_ts END)/3600, 1) mean_hours_to_cancel,
                   round(median(CASE WHEN cancelled_ts IS NOT NULL THEN cancelled_ts - created_ts END)/3600, 2) median_hours_to_cancel
            FROM lifecycle WHERE kind = 'stop-loss decrease' GROUP BY 1 ORDER BY n DESC""")
        report['v2_accounts_with_any_increase'] = con.execute("SELECT count(DISTINCT account) FROM lifecycle WHERE kind IN ('market increase','limit increase') AND executed").fetchone()[0]
        report['v2_accounts_with_any_stop_loss_order'] = con.execute("SELECT count(DISTINCT account) FROM lifecycle WHERE kind = 'stop-loss decrease'").fetchone()[0]
        report['v2_accounts_with_any_resting_never_fired_stop'] = con.execute("SELECT count(DISTINCT account) FROM lifecycle WHERE kind = 'stop-loss decrease' AND NOT executed").fetchone()[0]
        # how far a stop sat from the entry when placed, for positions we can pair: stop created within 60 s of an executed increase on same account/asset/side
        save('v2_stop_distance_at_placement', """
            WITH inc AS (SELECT account, asset, is_long, executed_ts, execution_price FROM (
                            SELECT l.account, l.asset, l.is_long, l.executed_ts, e.execution_price
                            FROM lifecycle l JOIN ev e ON e.orderKey = l.orderKey AND e.eventName = 'OrderExecuted'
                            WHERE l.kind IN ('market increase','limit increase') AND l.executed) WHERE execution_price IS NOT NULL),
                 sl AS (SELECT account, asset, is_long, created_ts, trigger_price, terminal FROM lifecycle WHERE kind = 'stop-loss decrease' AND trigger_price > 0),
                 pairs AS (SELECT sl.*, inc.execution_price,
                                  CASE WHEN sl.is_long THEN 1 - sl.trigger_price / inc.execution_price ELSE sl.trigger_price / inc.execution_price - 1 END AS distance
                           FROM sl JOIN inc ON inc.account = sl.account AND inc.asset = sl.asset AND inc.is_long = sl.is_long
                                            AND sl.created_ts BETWEEN inc.executed_ts - 5 AND inc.executed_ts + 600)
            SELECT terminal, count(*) n, round(quantile_cont(distance, 0.1), 4) q10, round(quantile_cont(distance, 0.5), 4) median,
                   round(quantile_cont(distance, 0.9), 4) q90 FROM pairs WHERE distance BETWEEN -0.5 AND 0.9 GROUP BY 1""")

        # resubmission after a venue-imposed refusal of an increase, against the follow-up after an executed increase
        con.execute("""
            CREATE TABLE increases AS
            SELECT orderKey, account, asset, is_long, kind, terminal, reason_class,
                   COALESCE(executed_ts, cancelled_ts, frozen_ts, created_ts) AS t_end, created_ts,
                   COALESCE(created_size, executed_size) AS size_usd
            FROM lifecycle WHERE kind IN ('market increase','limit increase') AND created_ts IS NOT NULL""")
        con.execute("""
            CREATE TABLE follow AS
            SELECT i.*, n.created_ts AS next_created, n.size_usd AS next_size, n.terminal AS next_terminal
            FROM increases i ASOF LEFT JOIN increases n
              ON n.account = i.account AND n.asset = i.asset AND n.is_long = i.is_long AND n.created_ts > i.t_end""")
        save('v2_follow_up_after_increase', f"""
            SELECT CASE WHEN terminal = 'executed' THEN 'executed increase (control)'
                        WHEN terminal IN ('cancelled','frozen only') AND reason_class = 'user cancelled' THEN 'user-cancelled increase'
                        WHEN terminal IN ('cancelled','frozen only') THEN 'venue-refused increase: ' || reason_class
                        ELSE terminal END AS what,
                   kind, count(*) n, count(DISTINCT account) accounts,
                   {', '.join(f"round(avg(CASE WHEN next_created - t_end <= {s} THEN 1 ELSE 0 END), 4) next_within_{k}" for k, s in WINDOWS.items())},
                   round(avg(CASE WHEN next_created IS NULL OR next_created - t_end > 7*86400 THEN 1 ELSE 0 END), 4) quiet_7d,
                   round(median(CASE WHEN next_created - t_end <= 3600 THEN next_size / NULLIF(size_usd, 0) END), 3) median_size_ratio_within_60m,
                   round(avg(CASE WHEN next_created - t_end <= 3600 AND next_size >= 0.9 * size_usd THEN 1 ELSE 0 END), 4) resubmitted_at_90pct_within_60m
            FROM follow GROUP BY 1,2 ORDER BY 1,2""")
        save('v2_refusal_concentration', """
            WITH r AS (SELECT account, count(*) n FROM increases WHERE terminal IN ('cancelled','frozen only') AND reason_class <> 'user cancelled' GROUP BY 1)
            SELECT count(*) accounts_with_refusals, sum(n) refusals,
                   round(sum(CASE WHEN n >= 10 THEN n ELSE 0 END) / sum(n), 3) share_from_accounts_with_10_or_more,
                   round(sum(CASE WHEN n >= 100 THEN n ELSE 0 END) / sum(n), 3) share_from_accounts_with_100_or_more FROM r""")

    # ------------------------------------------------------------------ V1 request events
    fs = files('v1_request_events', 'v1')
    print('\nv1 request files', len(fs), flush=True)
    con.read_parquet(fs, hive_partitioning=False, union_by_name=True).create_view('raw_v1')
    con.execute(f"""
        CREATE TABLE v1 AS
        SELECT lower(account) account, event_name, contract_family, lower(indexToken) index_token, TRY_CAST(isLong AS BOOLEAN) is_long,
               COALESCE(TRY_CAST(timestamp AS BIGINT), TRY_CAST(block_timestamp AS BIGINT), TRY_CAST(blockTimestamp AS BIGINT)) ts,
               TRY_CAST(sizeDelta AS DOUBLE)/1e30 size_usd, TRY_CAST(triggerPrice AS DOUBLE)/1e30 trigger_price,
               TRY_CAST(triggerAboveThreshold AS BOOLEAN) trigger_above, request_identity, request_kind, request_action,
               TRY_CAST(block_number AS BIGINT) block_number, transaction_hash
        FROM raw_v1 WHERE account IS NOT NULL""")
    con.execute(f"UPDATE v1 SET ts = NULL WHERE ts <= 1600000000")   # zero or hex-only timestamps
    con.execute(f"DELETE FROM v1 WHERE ts IS NOT NULL AND ts >= {SEALED}")
    con.execute("ALTER TABLE v1 ADD COLUMN asset VARCHAR")
    for addr, sym in TOKENS.items():
        con.execute("UPDATE v1 SET asset = ? WHERE index_token = ?", [sym, addr])
    report['v1_rows'] = con.execute("SELECT count(*), min(ts), max(ts), count(*) FILTER (WHERE ts IS NULL), count(DISTINCT account) FROM v1").fetchall()[0]
    print('v1 rows, min ts, max ts, null ts, accounts:', report['v1_rows'])
    save('v1_events_by_asset', "SELECT contract_family, event_name, COALESCE(asset, 'other') asset, count(*) n, count(DISTINCT account) accounts FROM v1 GROUP BY 1,2,3 ORDER BY 1,2,n DESC")
    save('v1_events_by_year', "SELECT strftime(to_timestamp(ts), '%Y') AS yr, event_name, count(*) n FROM v1 WHERE asset IS NOT NULL AND ts IS NOT NULL GROUP BY 1,2 ORDER BY 1,2")
    # PositionRouter increase requests: created vs executed vs cancelled, per asset and year
    save('v1_position_router_increase_outcomes', """
        SELECT asset, strftime(to_timestamp(ts), '%Y') AS yr,
               count(*) FILTER (WHERE event_name='CreateIncreasePosition') created,
               count(*) FILTER (WHERE event_name='ExecuteIncreasePosition') executed,
               count(*) FILTER (WHERE event_name='CancelIncreasePosition') cancelled,
               round(count(*) FILTER (WHERE event_name='CancelIncreasePosition') / NULLIF(count(*) FILTER (WHERE event_name='CreateIncreasePosition'), 0), 4) cancel_share
        FROM v1 WHERE asset IS NOT NULL AND ts IS NOT NULL GROUP BY 1,2 ORDER BY 1,2""")
    # resubmission after a cancelled increase request, against the follow-up after an executed one
    con.execute("""
        CREATE TABLE v1_inc AS SELECT account, asset, is_long, ts, size_usd, event_name FROM v1
        WHERE asset IS NOT NULL AND ts IS NOT NULL AND event_name IN ('CancelIncreasePosition','ExecuteIncreasePosition')""")
    con.execute("""
        CREATE TABLE v1_created AS SELECT account, asset, is_long, ts, size_usd FROM v1
        WHERE asset IS NOT NULL AND ts IS NOT NULL AND event_name = 'CreateIncreasePosition'""")
    con.execute("""
        CREATE TABLE v1_follow AS
        SELECT i.*, c.ts AS next_created, c.size_usd AS next_size
        FROM v1_inc i ASOF LEFT JOIN v1_created c ON c.account = i.account AND c.asset = i.asset AND c.is_long = i.is_long AND c.ts > i.ts""")
    save('v1_follow_up_after_increase', f"""
        SELECT event_name, count(*) n, count(DISTINCT account) accounts,
               {', '.join(f"round(avg(CASE WHEN next_created - ts <= {s} THEN 1 ELSE 0 END), 4) next_within_{k}" for k, s in WINDOWS.items())},
               round(avg(CASE WHEN next_created IS NULL OR next_created - ts > 7*86400 THEN 1 ELSE 0 END), 4) quiet_7d,
               round(median(CASE WHEN next_created - ts <= 3600 THEN next_size / NULLIF(size_usd, 0) END), 3) median_size_ratio_within_60m,
               round(avg(CASE WHEN next_created - ts <= 3600 AND next_size >= 0.9 * size_usd THEN 1 ELSE 0 END), 4) resubmitted_at_90pct_within_60m
        FROM v1_follow GROUP BY 1 ORDER BY 1""")
    # OrderBook: resting decrease orders; a stop-loss protects a long when it triggers below, a short when it triggers above
    save('v1_orderbook_decrease_orders', """
        SELECT asset, CASE WHEN is_long = NOT trigger_above THEN 'stop-loss' WHEN is_long = trigger_above THEN 'take-profit' ELSE 'unknown' END AS order_role,
               event_name, count(*) n, count(DISTINCT account) accounts
        FROM v1 WHERE contract_family = 'OrderBook' AND asset IS NOT NULL
              AND event_name IN ('CreateDecreaseOrder','ExecuteDecreaseOrder','CancelDecreaseOrder','UpdateDecreaseOrder')
        GROUP BY 1,2,3 ORDER BY 1,2,3""")
    report['v1_accounts_with_executed_increase'] = con.execute("SELECT count(DISTINCT account) FROM v1 WHERE asset IS NOT NULL AND event_name='ExecuteIncreasePosition'").fetchone()[0]
    report['v1_accounts_with_any_stop_loss_order'] = con.execute("""SELECT count(DISTINCT account) FROM v1 WHERE asset IS NOT NULL AND contract_family='OrderBook'
        AND event_name='CreateDecreaseOrder' AND is_long = NOT trigger_above""").fetchone()[0]
    json.dump(report, open(f'{a.out}/report.json', 'w'), indent=1, default=str)
    print('\nreport:', json.dumps(report, indent=1, default=str))


if __name__ == '__main__':
    main()
