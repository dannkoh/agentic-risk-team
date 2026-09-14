#!/usr/bin/env python3
"""Query stored GMX V1 Chainlink price observations for a UTC date interval.

Uses only the Python standard library. This is the legacy V1 price schema;
the current GMX V2 Subsquid endpoint has a different schema.
"""
import argparse
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

ENDPOINT = (
    "https://api.goldsky.com/api/public/project_cmgptuc4qhclc01rh9s4q554a/"
    "subgraphs/gmx-arbitrum-stats/synts-stats-230627214534-0265e1f/gn"
)
TOKENS = {
    "BTC": "0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f",
    "ETH": "0x82af49447d8a07e3bd95bd0d56f35241523fbab1",
}
QUERY = """
query HistoricalPrices($token: String!, $start: Int!, $end: Int!, $after: ID!) {
  chainlinkPrices(
    first: 1000
    orderBy: id
    orderDirection: asc
    where: {
      token: $token
      period: any
      timestamp_gte: $start
      timestamp_lt: $end
      id_gt: $after
    }
  ) {
    id
    token
    timestamp
    value
    blockNumber
    period
  }
}
"""


def date_seconds(value):
    return int(datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", choices=TOKENS, default="BTC")
    parser.add_argument("--start", default="2021-09-09")
    parser.add_argument("--end", default="2021-09-16", help="Exclusive UTC end date")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    start, end = date_seconds(args.start), date_seconds(args.end)
    if end <= start:
        parser.error("--end must be after --start")
    folder = args.output or (Path(__file__).resolve().parents[1] / ".local/gmx-graphql-prices" /
                             (args.symbol + "-" + args.start + "_" + args.end))
    folder.mkdir(parents=True, exist_ok=True)
    rows, ledger, cursor, seen = [], [], "", set()
    while True:
        variables = {"token": TOKENS[args.symbol], "start": start, "end": end, "after": cursor}
        payload = {"query": QUERY, "variables": variables}
        page_number = len(ledger) + 1
        (folder / ("request-%04d.json" % page_number)).write_text(json.dumps(payload, indent=2) + "\n")
        request = urllib.request.Request(
            ENDPOINT, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/json",
                     "User-Agent": "gmx-historical-price-example/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            raw = error.read()
            (folder / ("http-error-%04d.json" % page_number)).write_text(json.dumps({
                "status": error.code, "body": raw.decode(errors="replace")}, indent=2) + "\n")
            raise RuntimeError("HTTP %s from GraphQL endpoint: %s" %
                               (error.code, raw[:500].decode(errors="replace"))) from error
        (folder / ("response-%04d.json" % page_number)).write_bytes(raw)
        result = json.loads(raw)
        if result.get("errors"):
            raise RuntimeError(json.dumps(result["errors"], indent=2))
        page = result["data"]["chainlinkPrices"]
        if not isinstance(page, list):
            raise ValueError("Expected a list of price observations")
        for row in page:
            if row["id"] <= cursor or row["id"] in seen:
                raise ValueError("Pagination did not advance uniquely")
            if row["token"] != TOKENS[args.symbol] or row["period"] != "any":
                raise ValueError("Unexpected token or period")
            if not start <= int(row["timestamp"]) < end or int(row["value"]) <= 0:
                raise ValueError("Unexpected timestamp or price")
            seen.add(row["id"])
            cursor = row["id"]
        rows.extend(page)
        ledger.append({"page": page_number, "rows": len(page), "bytes": len(raw),
                       "sha256": hashlib.sha256(raw).hexdigest()})
        print("Page %d: %d observations" % (page_number, len(page)), flush=True)
        if not page:
            break
        time.sleep(1)

    rows.sort(key=lambda row: (int(row["timestamp"]), row["id"]))
    for row in rows:
        row["datetime_utc"] = datetime.fromtimestamp(int(row["timestamp"]), timezone.utc).isoformat()
        # These two legacy Chainlink series store raw eight-decimal answers.
        # This conversion must not be reused for fastPrices or V2 oracle logs.
        with localcontext() as context:
            context.prec = 50
            row["price_usd"] = format(Decimal(row["value"]) / Decimal(10**8), "f")
    (folder / "prices.json").write_text(json.dumps(rows, indent=2) + "\n")
    summary = {"endpoint": ENDPOINT, "symbol": args.symbol,
               "start_inclusive_utc": args.start, "end_exclusive_utc": args.end,
               "observations": len(rows), "first": rows[0] if rows else None,
               "last": rows[-1] if rows else None, "reached_empty_page": True,
               "pages": ledger,
               "scope": "Stored V1 Chainlink feed observations; irregular timing, not candles or final Vault execution prices. Indexed IDs may collapse same-token updates in the same second."}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("Saved %d observations to %s" % (len(rows), folder / "prices.json"))
    if rows:
        print("Returned span:", rows[0]["datetime_utc"], "through", rows[-1]["datetime_utc"])
    else:
        print("No stored observations returned for the requested interval.")


if __name__ == "__main__":
    main()
