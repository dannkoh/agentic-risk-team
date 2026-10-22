"""Effective number of independent traders per date block (Kish) when every risk-increasing order counts once,
and when each trader's weight is capped at k orders. Also: the share of each block's orders and traders that
were already active in an earlier block."""
import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from pretrade.activity_counts import TABLES
from pretrade.rows import SPLITS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset-root', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    root, out = Path(args.dataset_root), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((root / '_control/manifests/account-preparation.json').read_text())
    files = [str(root / f['path']) for f in manifest['files'] if (f.get('protocol'), f.get('table')) in TABLES]
    con = duckdb.connect()
    con.execute("SET threads=8")
    con.read_parquet(files, hive_partitioning=False, union_by_name=True).create_view('source')
    cases = ' '.join(f"WHEN t < {int(pd.Timestamp(end, tz='UTC').timestamp())} THEN '{name}'"
                     for name, (_, end) in SPLITS.items())
    start = int(pd.Timestamp(SPLITS['train'][0], tz='UTC').timestamp())
    # Same-minute orders by one trader count as one decision.
    counts = con.execute(f'''
      SELECT split, account, count(DISTINCT t // 60) AS n FROM (
        SELECT account, timestamp_seconds AS t, CASE {cases} ELSE 'after' END AS split FROM source
        WHERE asset IN ('BTC', 'ETH') AND timestamp_seconds >= {start}
          AND event_name IN ('IncreasePosition', 'increase')
        QUALIFY row_number() OVER (PARTITION BY protocol, source_identity ORDER BY payload_sha256) = 1)
      GROUP BY split, account''').df()
    order = list(SPLITS)
    result, seen = {}, set()
    for split in order:
        n = counts.loc[counts['split'] == split, 'n'].astype(float)
        accounts = set(counts.loc[counts['split'] == split, 'account'])
        row = dict(decisions=int(n.sum()), traders=len(n),
                   kish_traders_order_weighted=float(n.sum() ** 2 / (n ** 2).sum()))
        for cap in (1, 10, 100):
            w = n.clip(upper=cap)
            row[f'kish_traders_cap_{cap}'] = float(w.sum() ** 2 / (w ** 2).sum())
        row['traders_seen_in_earlier_blocks'] = len(accounts & seen)
        row['decisions_by_traders_seen_earlier'] = int(counts.loc[(counts['split'] == split)
                                                                  & counts['account'].isin(seen), 'n'].sum())
        seen |= accounts
        result[split] = row
    (out / 'kish.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
