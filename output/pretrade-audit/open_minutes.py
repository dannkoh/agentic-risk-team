"""How many account-minutes have at least one open BTC/ETH GMX position, per date block, and how concentrated
activity is across traders. Sizes the cost of replaying every account minute by minute.

A position slot is open after an event whose stored post-event size is positive (v2 changes, v1 UpdatePosition)
and closed after a v1 Close/Liquidate or a zero post-size. An account is open while any of its slots is open.
Approximate by design: ties within one second are ordered by size, and slots open before the data start count
from their first observed event.
"""
import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from pretrade.activity_counts import TABLES
from pretrade.rows import SPLITS


def ms(day):
    return int(pd.Timestamp(day, tz='UTC').timestamp())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset-root', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--threads', type=int, default=8)
    parser.add_argument('--dust-usd', type=float, default=0.0, help='Treat positions smaller than this as closed.')
    args = parser.parse_args()
    root, out = Path(args.dataset_root), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((root / '_control/manifests/account-preparation.json').read_text())
    files = [str(root / f['path']) for f in manifest['files'] if (f.get('protocol'), f.get('table')) in TABLES]
    con = duckdb.connect()
    con.execute(f"SET threads={args.threads}")
    con.execute("SET memory_limit='40GB'")
    con.read_parquet(files, hive_partitioning=False, union_by_name=True).create_view('source')
    start, end = ms(SPLITS['train'][0]), ms(SPLITS['sealed_test'][1])
    con.execute(f'''CREATE TEMP TABLE states AS
      SELECT account, protocol || ':' || coalesce(market, 'vault') || ':' || position_key AS slot,
             timestamp_seconds AS t,
             CASE WHEN protocol = 'v1' AND event_name IN ('ClosePosition', 'LiquidatePosition') THEN 0
                  ELSE coalesce(TRY_CAST(source_size_usd_raw AS DOUBLE), 0) / 1e30 END AS size
      FROM source
      WHERE asset IN ('BTC', 'ETH') AND timestamp_seconds >= {start} AND timestamp_seconds < {end}
        AND ((protocol = 'v1' AND event_name IN ('UpdatePosition', 'ClosePosition', 'LiquidatePosition'))
             OR protocol = 'v2')
      QUALIFY row_number() OVER (PARTITION BY protocol, source_identity ORDER BY payload_sha256) = 1''')
    dust = args.dust_usd
    con.execute(f'''CREATE TEMP TABLE changes AS
      SELECT account, t, sum(d) AS d FROM (
        SELECT account, t, CASE WHEN prev <= {dust} AND size > {dust} THEN 1 WHEN prev > {dust} AND size <= {dust} THEN -1 ELSE 0 END AS d
        FROM (SELECT account, t, size, lag(size, 1, 0) OVER (PARTITION BY slot ORDER BY t, size DESC) AS prev
              FROM states))
      WHERE d <> 0 GROUP BY account, t''')
    con.execute(f'''CREATE TEMP TABLE spans AS
      SELECT account, t, coalesce(next_t, {end}) AS next_t FROM (
        SELECT account, t, sum(d) OVER (PARTITION BY account ORDER BY t) AS open_count,
               lead(t) OVER (PARTITION BY account ORDER BY t) AS next_t
        FROM changes) WHERE open_count > 0''')
    blocks = ' UNION ALL '.join(f"SELECT '{name}' AS block, {ms(a)} AS a, {ms(b)} AS b" for name, (a, b) in SPLITS.items())
    by_block = con.execute(f'''SELECT block, count(DISTINCT account) AS accounts,
        sum(greatest(0, least(next_t, b) - greatest(t, a))) / 60.0 AS open_account_minutes
      FROM spans, ({blocks}) WHERE next_t > a AND t < b GROUP BY block ORDER BY min(a)''').df()
    long_spans = con.execute(f'''SELECT sum(next_t - t) FILTER (WHERE next_t - t > 90 * 86400) / 60.0 AS over_90d,
        sum(next_t - t) FILTER (WHERE next_t - t > 365 * 86400) / 60.0 AS over_365d,
        count(*) FILTER (WHERE next_t = {end}) AS open_at_data_end FROM spans''').df().iloc[0].to_dict()
    per_account = con.execute('SELECT account, sum(next_t - t) / 60.0 AS minutes FROM spans GROUP BY account').df()
    q = per_account['minutes'].quantile([0.5, 0.9, 0.99, 0.999]).round(0).tolist()
    top = per_account['minutes'].sort_values(ascending=False)
    share = {f'top_{p}pct': float(top.head(max(1, int(len(top) * p / 100))).sum() / top.sum()) for p in (1, 10)}
    increases = con.execute(f'''SELECT account, count(*) AS n FROM source
      WHERE asset IN ('BTC', 'ETH') AND timestamp_seconds >= {start}
        AND event_name IN ('IncreasePosition', 'increase')
      GROUP BY account''').df()
    nq = increases['n'].quantile([0.5, 0.9, 0.99, 0.999]).tolist()
    ntop = increases['n'].sort_values(ascending=False)
    nshare = {f'top_{p}pct': float(ntop.head(max(1, int(len(ntop) * p / 100))).sum() / ntop.sum()) for p in (1, 10)}
    result = dict(dust_usd=dust, long_spans=long_spans, open_account_minutes_total=float(by_block['open_account_minutes'].sum()),
                  by_block=by_block.to_dict(orient='records'),
                  per_account_open_minutes_quantiles_50_90_99_999=q, open_minutes_share=share,
                  accounts_with_open_minutes=len(per_account),
                  increases_per_account_quantiles_50_90_99_999=nq, increases_share=nshare,
                  accounts_with_increases=len(increases))
    (out / 'open_minutes.json').write_text(json.dumps(result, indent=2, default=float))
    print(json.dumps(result, indent=2, default=float))


if __name__ == '__main__':
    main()
