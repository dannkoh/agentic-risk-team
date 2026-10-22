"""How much real GMX BTC/ETH trading falls in each date block of the pre-trade study.

Reads the collected source activity (GMX v1 vault events and v2 position changes) with the
event definitions of gmx_pilot.selection, removes duplicate source rows the same way, and
counts actions, risk-increasing proposals, traders, positions and trader-months per block.
Only structural columns are read: no sizes beyond zero/non-zero, prices, PnL or outcomes.
"""
import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from .rows import SPLITS

TABLES = (('v1', 'vault_events'), ('v2', 'position_changes'))
COUNTS = '''
  count(*) FILTER (WHERE primary_action) AS actions,
  count(*) FILTER (WHERE primary_action AND exposure) AS exposure_actions,
  count(*) FILTER (WHERE increase_action) AS increases,
  count(*) FILTER (WHERE reduction_action) AS reductions,
  count(*) FILTER (WHERE event_name IN ('LiquidatePosition')) AS liquidations,
  count(DISTINCT account) AS traders,
  count(DISTINCT account || ':' || month) AS trader_months,
  count(DISTINCT protocol || ':' || coalesce(market, 'vault') || ':' || position_key) AS positions,
  count(*) FILTER (WHERE increase_action AND asset = 'BTC') AS btc_increases,
  count(*) FILTER (WHERE increase_action AND asset = 'ETH') AS eth_increases,
  count(*) FILTER (WHERE increase_action AND is_long) AS long_increases,
  count(DISTINCT CASE WHEN increase_action THEN account END) AS traders_with_increases'''


def counts(root, threads=4, memory_gib=16):
    root = Path(root)
    manifest = json.loads((root / '_control/manifests/account-preparation.json').read_text())
    files = [str(root / f['path']) for f in manifest['files'] if (f.get('protocol'), f.get('table')) in TABLES]
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{memory_gib}GB'")
    con.execute(f'SET threads={threads}')
    con.execute("SET TimeZone='UTC'")
    con.read_parquet(files, hive_partitioning=False).create_view('source')
    cases = ' '.join(f"WHEN t < {int(pd.Timestamp(end, tz='UTC').timestamp() * 1000)} THEN '{name}'"
                     for name, (_, end) in SPLITS.items())
    start = int(pd.Timestamp(SPLITS['train'][0], tz='UTC').timestamp() * 1000)
    # Event flags as in gmx_pilot.selection; one row per (protocol, source_identity).
    con.execute(f'''CREATE TEMP TABLE base AS
      SELECT *, CASE {cases} ELSE 'after_market_data' END AS split FROM (
        SELECT account, protocol, asset, is_long, position_key, market, event_name,
               timestamp_seconds * 1000 AS t, strftime(to_timestamp(timestamp_seconds), '%Y-%m') AS month,
               (protocol = 'v2' OR event_name IN ('IncreasePosition', 'DecreasePosition', 'LiquidatePosition')) AS primary_action,
               (event_name = 'LiquidatePosition' OR (size_delta_usd_raw IS NOT NULL AND size_delta_usd_raw <> '0')) AS exposure,
               event_name IN ('IncreasePosition', 'increase') AS increase_action,
               event_name IN ('DecreasePosition', 'decrease', 'LiquidatePosition') AS reduction_action
        FROM source
        WHERE asset IN ('BTC', 'ETH')
          AND ((protocol = 'v1' AND event_name IN ('IncreasePosition', 'DecreasePosition', 'LiquidatePosition', 'ClosePosition'))
               OR protocol = 'v2')
        QUALIFY row_number() OVER (PARTITION BY protocol, source_identity ORDER BY payload_sha256) = 1)
      WHERE t >= {start}''')
    by_split = con.execute(f'SELECT split, {COUNTS} FROM base GROUP BY split ORDER BY min(t)').df()
    total = con.execute(f"SELECT 'all' AS split, {COUNTS} FROM base").df()
    overlap = con.execute('''SELECT count(*) AS traders, count(*) FILTER (WHERE blocks > 1) AS in_several_blocks
                             FROM (SELECT account, count(DISTINCT split) AS blocks FROM base
                                   WHERE increase_action GROUP BY account)''').df()
    per_month = con.execute('''SELECT split, month, count(*) FILTER (WHERE increase_action) AS increases,
                                      count(DISTINCT account) AS traders FROM base GROUP BY split, month ORDER BY month''').df()
    return pd.concat([by_split, total], ignore_index=True), overlap, per_month


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--dataset-root', required=True, help='GMX collection root (with _control/manifests).')
    parser.add_argument('--out', required=True)
    parser.add_argument('--threads', type=int, default=4)
    args = parser.parse_args()
    table, overlap, per_month = counts(args.dataset_root, threads=args.threads)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / 'activity_by_block.csv', index=False)
    per_month.to_csv(out / 'activity_by_month.csv', index=False)
    (out / 'trader_overlap.json').write_text(overlap.to_json(orient='records'))
    with pd.option_context('display.width', 250, 'display.max_columns', 30):
        print(table.to_string(index=False))
        print(overlap.to_string(index=False))


if __name__ == '__main__':
    main()
