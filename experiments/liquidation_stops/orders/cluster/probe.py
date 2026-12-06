"""Probe of the GMX V2 order events for decrease orders of type 5 / 6 (take-profit / stop-loss), BTC and ETH.

Reads year=2024 and time=unknown partitions (and year=2025/month=01 only to check where late-2024 events are stored).
Prints which columns are filled per event name, how prices are scaled per market, and a few example rows.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, sys
import duckdb

D = DATA_ROOT + '/gmx-arbitrum/tables/acquisition/orders/protocol=v2'
SEALED = 1735689600

for m in ('eth_hash', 'Crypto.Hash.keccak', 'Cryptodome.Hash.keccak', 'sha3', 'eth_utils'):
    try:
        __import__(m)
        print('import ok', m)
    except Exception:
        print('import missing', m)

fs = sorted(glob.glob(f'{D}/year=2024/**/*.parquet', recursive=True) + glob.glob(f'{D}/time=unknown/**/*.parquet', recursive=True))
fs25 = sorted(glob.glob(f'{D}/year=2025/month=01/**/*.parquet', recursive=True))
print('files 2024+unknown', len(fs), '2025-01', len(fs25), flush=True)
con = duckdb.connect()
con.execute('SET threads=8')
con.execute('SET preserve_insertion_order=false')
con.read_parquet(fs, hive_partitioning=False, union_by_name=True, filename=True).create_view('raw')
print(con.execute('DESCRIBE raw').df().to_string(), flush=True)


def show(title, sql):
    df = con.execute(sql).df()
    print(f'\n## {title}\n{df.to_string(index=False, max_rows=200, max_colwidth=90)}', flush=True)
    return df


show('source entity, partition kind, ts null, asset', """
    SELECT source_entity, CASE WHEN filename LIKE '%time=unknown%' THEN 'unknown' ELSE 'y2024' END part,
           TRY_CAST(source_timestamp_seconds AS BIGINT) IS NULL ts_null, decision_asset, count(*) n
    FROM raw GROUP BY ALL ORDER BY n DESC LIMIT 40""")
con.execute("""
    CREATE TABLE e AS SELECT * FROM raw
    WHERE decision_asset IN ('BTC','ETH') AND orderKey IN (
        SELECT DISTINCT orderKey FROM raw WHERE TRY_CAST(orderType AS INTEGER) IN (5, 6) AND decision_asset IN ('BTC','ETH'))""")
show('events of type-5/6 orderKeys: entity, eventName, orderType', """
    SELECT source_entity, eventName, orderType, status, count(*) n, count(DISTINCT orderKey) k,
           min(TRY_CAST(source_timestamp_seconds AS BIGINT)) min_ts, max(TRY_CAST(source_timestamp_seconds AS BIGINT)) max_ts
    FROM e GROUP BY ALL ORDER BY n DESC""")
cols = [r[0] for r in con.execute('DESCRIBE e').fetchall()]
nn = ', '.join(f'round(avg(CASE WHEN "{c}" IS NOT NULL AND CAST("{c}" AS VARCHAR) NOT IN (\'None\', \'\') THEN 1 ELSE 0 END), 3) AS "{c}"' for c in cols)
df = con.execute(f'SELECT source_entity, eventName, count(*) n, {nn} FROM e GROUP BY ALL ORDER BY n DESC').df()
print('\n## non-null share per column, by entity and eventName')
print(df.set_index(['source_entity', 'eventName']).T.to_string(), flush=True)
show('markets', """
    SELECT decision_asset, lower(marketAddress) market, count(*) n, count(DISTINCT orderKey) k,
           round(median(log10(TRY_CAST(triggerPrice AS DOUBLE))), 3) med_log10_trigger,
           round(median(log10(TRY_CAST(executionPrice AS DOUBLE))), 3) med_log10_exec,
           round(median(log10(TRY_CAST(indexTokenPriceMin AS DOUBLE))), 3) med_log10_idxmin
    FROM e WHERE source_entity = 'tradeActions' GROUP BY ALL ORDER BY n DESC""")
show('executed type 6: execution / trigger ratio quantiles by market', """
    SELECT lower(marketAddress) market, count(*) n,
           quantile_cont(TRY_CAST(executionPrice AS DOUBLE) / TRY_CAST(triggerPrice AS DOUBLE), [0.01, 0.1, 0.5, 0.9, 0.99]) q,
           quantile_cont(TRY_CAST(indexTokenPriceMin AS DOUBLE) / TRY_CAST(triggerPrice AS DOUBLE), [0.01, 0.5, 0.99]) q_idx
    FROM e WHERE source_entity = 'tradeActions' AND eventName = 'OrderExecuted' AND TRY_CAST(orderType AS INTEGER) = 6
    GROUP BY ALL""")
show('orderKey multiplicity of events', """
    SELECT eventName, n_per_key, count(*) keys FROM (
        SELECT orderKey, eventName, count(*) n_per_key FROM e WHERE source_entity = 'tradeActions' GROUP BY ALL)
    GROUP BY ALL ORDER BY 1, 2 LIMIT 40""")
show('reasons', """
    SELECT eventName, reason, cancelledReason, frozenReason, left(reasonBytes, 10) sel, count(*) n FROM e
    WHERE eventName IN ('OrderCancelled', 'OrderFrozen') GROUP BY ALL ORDER BY n DESC LIMIT 40""")
show('position keys: distinct per order (tradeActions)', """
    SELECT eventName, count(*) n, count(positionKey) pk_nonnull, count(position_key) pk2_nonnull,
           count(DISTINCT positionKey) d_pk, count(DISTINCT initialCollateralTokenAddress) d_coll
    FROM e WHERE source_entity = 'tradeActions' AND CAST(positionKey AS VARCHAR) NOT IN ('None', '') GROUP BY ALL""")
for ev in ('OrderCreated', 'OrderUpdated', 'OrderExecuted', 'OrderCancelled', 'OrderFrozen'):
    rows = con.execute(f"SELECT * FROM e WHERE source_entity = 'tradeActions' AND eventName = '{ev}' LIMIT 2").df()
    for _, r in rows.iterrows():
        print(f'\n-- example {ev}:', {k: str(v)[:100] for k, v in r.items() if str(v) not in ('None', 'nan', '', 'NaT')}, flush=True)
rows = con.execute("SELECT * FROM e WHERE source_entity <> 'tradeActions' LIMIT 2").df()
for _, r in rows.iterrows():
    print('\n-- example non-tradeActions:', {k: str(v)[:100] for k, v in r.items() if str(v) not in ('None', 'nan', '', 'NaT')}, flush=True)

# where are events of late December stored? (2025-01 partition checked only for ts < SEALED of type-5/6 orderKeys)
con.read_parquet(fs25, hive_partitioning=False, union_by_name=True).create_view('raw25')
show('2025-01 partition: rows with ts before 2025 (any type), and type-5/6 events by month bucket', f"""
    SELECT TRY_CAST(source_timestamp_seconds AS BIGINT) < {SEALED} pre2025, source_entity, count(*) n,
           min(TRY_CAST(source_timestamp_seconds AS BIGINT)) min_ts FROM raw25 GROUP BY ALL""")
show('2024 partition: rows dated 2025+', f"""
    SELECT source_entity, count(*) n FROM raw WHERE TRY_CAST(source_timestamp_seconds AS BIGINT) >= {SEALED} GROUP BY ALL""")
