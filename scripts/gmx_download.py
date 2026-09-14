#!/usr/bin/env python3
"""Download GMX v2 public order history in resumable UTC-day partitions.

No key, wallet, Alchemy subscription or blockchain transaction is used.
This exports indexed order history, not a complete account balance sheet.
"""
import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import socket
import time
import urllib.error
import urllib.request

ENDPOINT = 'https://gmx.squids.live/gmx-synthetics-arbitrum:prod/api/graphql'
ROOT = Path(__file__).resolve().parents[1]
FIELDS = '''id eventName orderKey orderType decreasePositionSwapType isFundingFeeSettle
account marketAddress swapPath initialCollateralTokenAddress initialCollateralDeltaAmount
srcChainId positionKey positionLifecycleId positionSizeInUsd positionSizeInTokens sizeDeltaUsd
sizeDeltaInTokens triggerPrice acceptablePrice executionPrice collateralTokenPriceMin
collateralTokenPriceMax indexTokenPriceMin indexTokenPriceMax swapImpactUsd swapFeeUsd
collateralTotalCostAmount priceImpactDiffUsd priceImpactUsd priceImpactAmount totalImpactUsd
proportionalPendingImpactUsd positionFeeAmount liquidationFeeAmount minCollateralFactorForLiquidation
borrowingFeeAmount fundingFeeAmount traderDiscountAmount pnlUsd basePnlUsd isLong uiFeeReceiver
uiFeeFactor minOutputAmount executionAmountOut shouldUnwrapNativeToken contractTriggerPrice
numberOfParts twapGroupId reason reasonBytes timestamp transactionHash'''.split()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


class PublicReader:
    def __init__(self, out, offline, max_requests, max_bytes):
        self.out, self.offline = out, offline
        self.max_requests, self.max_bytes = max_requests, max_bytes
        self.requests = self.bytes = 0
        self.last_start = 0
        self.ledger_path = out / 'requests.json'
        self.ledger = json.loads(self.ledger_path.read_text()) if self.ledger_path.exists() else []

    def query(self, query):
        payload = json.dumps({'query': query}, sort_keys=True).encode()
        key = hashlib.sha256(ENDPOINT.encode() + b'\n' + payload).hexdigest()
        for item in self.ledger:
            if item['key'] == key and item.get('success'):
                raw = (self.out / item['response_file']).read_bytes()
                assert len(raw) == item['bytes'] and hashlib.sha256(raw).hexdigest() == item['sha256']
                return json.loads(raw)['data']
        if self.offline:
            raise RuntimeError('Offline cache missing for the next query')
        for attempt in range(3):
            cap = 2 * 1024 * 1024
            if self.requests >= self.max_requests or self.bytes + cap + 1 > self.max_bytes:
                raise RuntimeError('This run reached its request or byte limit; completed pages are saved')
            time.sleep(max(0, 1.0 - (time.monotonic() - self.last_start)))
            self.last_start = time.monotonic()
            self.requests += 1
            item = {'key': key, 'endpoint': ENDPOINT, 'query': query,
                    'started_utc': datetime.now(timezone.utc).isoformat(), 'success': False,
                    'response_file': f'responses/{len(self.ledger)+1:06d}-{key}.json', 'bytes': 0}
            self.ledger.append(item)
            save(self.ledger_path, self.ledger)
            raw = b''
            transient = False
            try:
                request = urllib.request.Request(ENDPOINT, data=payload, headers={
                    'Content-Type': 'application/json', 'User-Agent': 'bounded-gmx-history-download/1.0'})
                try:
                    response = urllib.request.urlopen(request, timeout=25)
                except urllib.error.HTTPError as exc:
                    response = exc
                with response:
                    item['status'] = response.status
                    raw = response.read(cap + 1)
                item['bytes'] = len(raw)
                self.bytes += len(raw)
                item['sha256'] = hashlib.sha256(raw).hexdigest()
                item['truncated'] = len(raw) > cap
                target = self.out / item['response_file']
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                if item['truncated']:
                    item['error'] = 'Response exceeded its size limit'
                elif item['status'] != 200:
                    item['error'] = f'HTTP {item["status"]}'
                    transient = item['status'] in (429, 500, 502, 503, 504)
                else:
                    parsed = json.loads(raw)
                    if parsed.get('errors'):
                        item['error'] = str(parsed['errors'])
                    else:
                        item['success'] = True
            except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
                item['error'] = str(exc)
                transient = True
            except ValueError as exc:
                item['error'] = 'Invalid JSON response: ' + str(exc)
            finally:
                item['elapsed_seconds'] = time.monotonic() - self.last_start
                save(self.ledger_path, self.ledger)
            if item['success']:
                return parsed['data']
            if not transient or attempt == 2:
                raise RuntimeError(item['error'])
            time.sleep(2 ** (attempt + 1))


def query_rows(day, cursor):
    begin = int(datetime.combine(day, datetime.min.time(), timezone.utc).timestamp())
    where = f'timestamp_gte:{begin},timestamp_lt:{begin+86400}'
    query = ('{rows:tradeActions(limit:250,orderBy:id_ASC,where:{' + where +
             ',id_gt:' + json.dumps(cursor) + '}){' + ' '.join(FIELDS) + '}}')
    return begin, where, query


def export_day(reader, day):
    out = reader.out / day.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    rows, cursor = [], ''
    begin, where, _ = query_rows(day, cursor)
    before = reader.query('{before:tradeActionsConnection(orderBy:[id_ASC],where:{' + where + '}){totalCount}}')['before']['totalCount']
    page = 0
    while True:
        _, _, query = query_rows(day, cursor)
        items = reader.query(query)['rows']
        ids = [row['id'] for row in items]
        assert ids == sorted(ids) and len(set(ids)) == len(ids)
        assert all(value > cursor for value in ids)
        assert all(begin <= row['timestamp'] < begin + 86400 for row in items)
        rows.extend(items)
        save(out / 'progress.json', {'date_utc': str(day), 'rows_cached': len(rows),
                                    'expected_before': before, 'complete': False})
        page += 1
        print(f'{day}: {len(rows):,} order records cached', flush=True)
        if len(items) < 250:
            break
        cursor = ids[-1]
    after = reader.query('{after:tradeActionsConnection(orderBy:[id_ASC],where:{' + where + '}){totalCount}}')['after']['totalCount']
    assert len({row['id'] for row in rows}) == len(rows)
    if len(rows) != before or before != after:
        raise RuntimeError(f'Indexer count changed or disagrees: before={before}, rows={len(rows)}, after={after}')
    # Preserve source values, including nulls and large integer strings, exactly.
    with (out / 'trade-actions.jsonl').open('w') as stream:
        for row in rows:
            stream.write(json.dumps(row, separators=(',', ':')) + '\n')
    with (out / 'trade-actions.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=['utc'] + FIELDS)
        writer.writeheader()
        for row in sorted(rows, key=lambda r: (r['timestamp'], r['id'])):
            converted = {k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in row.items()}
            writer.writerow({'utc': datetime.fromtimestamp(row['timestamp'], timezone.utc).isoformat(), **converted})
    executions = [r for r in rows if r['eventName'] == 'OrderExecuted' and r['positionKey']
                  and int(r['executionPrice'] or 0) > 0]
    events = {}
    for row in rows:
        events[row['eventName']] = events.get(row['eventName'], 0) + 1
    summary = {'date_utc': str(day), 'complete_indexer_day': True,
               'order_state_rows': len(rows), 'indexer_count_before': before, 'indexer_count_after': after,
               'distinct_accounts_all_order_states': len({r['account'].lower() for r in rows}),
               'executed_position_actions': len(executions),
               'distinct_executed_position_accounts': len({r['account'].lower() for r in executions}),
               'distinct_perp_markets_executed': len({r['marketAddress'] for r in executions}),
               'event_counts': events, 'pages': page,
               'jsonl_bytes': (out / 'trade-actions.jsonl').stat().st_size,
               'csv_bytes': (out / 'trade-actions.csv').stat().st_size,
               'scope': 'All GMX v2 Arbitrum indexed order states, including swaps/non-crypto markets where present. Requests are not executions. CSV is a viewing aid sorted by timestamp then ID, not a resolution of same-block chronology. JSONL preserves nulls and protocol-scaled integer strings. This is not a complete balance, fee, transfer, price or V1 export. Count agreement is indexer consistency, not independent chain completeness.'}
    save(out / 'summary.json', summary)
    save(out / 'progress.json', {'date_utc': str(day), 'rows_cached': len(rows), 'complete': True})
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', type=date.fromisoformat, required=True, help='First UTC date, YYYY-MM-DD')
    parser.add_argument('--days', type=int, default=1)
    parser.add_argument('--output', type=Path, default=ROOT / '.local/gmx-download')
    parser.add_argument('--max-requests', type=int, default=60, help='New HTTP attempts per invocation, including retries')
    parser.add_argument('--max-mib', type=int, default=64, help='Response-body budget per invocation')
    parser.add_argument('--offline', action='store_true', help='Verify/re-export cached pages without network')
    args = parser.parse_args()
    if not 1 <= args.days <= 1830 or args.max_requests < 1 or args.max_mib < 3:
        parser.error('Invalid days or resource limits')
    if args.start + timedelta(days=args.days) > datetime.now(timezone.utc).date():
        parser.error('Only complete past UTC days may be requested')
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / '.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        reader = PublicReader(args.output, args.offline, args.max_requests, args.max_mib * 1024 * 1024)
        summaries = []
        try:
            for i in range(args.days):
                summaries.append(export_day(reader, args.start + timedelta(days=i)))
        except (RuntimeError, AssertionError) as exc:
            print('Stopped with saved progress:', exc, flush=True)
            raise SystemExit(2)
        finally:
            run = {'start': str(args.start), 'days_requested': args.days, 'days_completed': len(summaries),
                   'new_http_attempts': reader.requests, 'new_response_bytes': reader.bytes,
                   'lifetime_http_attempts': len(reader.ledger),
                   'lifetime_response_bytes': sum(r['bytes'] for r in reader.ledger),
                   'offline': args.offline, 'limits_per_invocation': {'requests': args.max_requests, 'MiB': args.max_mib},
                   'summaries': summaries}
            save(args.output / 'last-run.json', run)
            print(json.dumps(run, indent=2), flush=True)


if __name__ == '__main__':
    main()
