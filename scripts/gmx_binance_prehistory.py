#!/usr/bin/env python3
"""Add earlier USD-M history without replacing any established source files.

The existing collector supplies immutable storage, normalization, throttling and
checkpoints. This wrapper retains its old manifest and publishes an additive
manifest only after schema, source hashes, timestamps and overlaps are checked.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import fcntl
import gzip
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse

from gmx_binance_collect import (
    BASE, FUNDING, SYMBOLS, Collector, candle, canonical, file_sha, funding,
    identifier, iso, ms, next_month, now, sha, merge_committed_files,
)
from datetime import datetime, timezone

KLINES = 'https://fapi.binance.com/fapi/v1/klines'
DISCOVERY_START = '2019-08-01'
END = '2021-08-01'


def history_tasks(first_observations, end=END):
    result = []
    for symbol in SYMBOLS:
        for stream in ('klines', 'fundingRate'):
            first = first_observations[symbol][stream]['first_timestamp_ms']
            month = datetime.fromtimestamp(first / 1000, timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            while ms(month.isoformat()) < ms(end):
                following = next_month(month)
                period = month.strftime('%Y-%m')
                label = '1m' if stream == 'klines' else 'fundingRate'
                name = f'{symbol}-{label}-{period}.zip'
                task = dict(symbol=symbol, stream=stream, kind='monthly', period=period,
                            start_ms=ms(month.isoformat()), end_ms=min(ms(following.isoformat()), ms(end)),
                            url=BASE + f'monthly/{stream}/{symbol}/' + ('1m/' if stream == 'klines' else '') + name)
                task['id'] = identifier(task)
                result.append(task)
                month = following
    return result


merge_files = merge_committed_files


class EarlierCollector(Collector):
    def envelope(self, task, body, request, files):
        envelope = gzip.compress(canonical({'request': request, 'body': body.decode(),
                                          'parsed_response_is_original': True}).encode(), mtime=0)
        ref = self.raw_base(task) / 'rest' / f'{sha(envelope)}.json.gz'
        self.atomic(ref, envelope, True)
        files.append(self.file(self.root / ref))
        return str(ref), sha(envelope)

    def rest_rows(self, task, files):
        cursor = task['start_ms']
        previous = None
        for page in range(128):
            if cursor >= task['end_ms']:
                return
            params = {'symbol': task['symbol'], 'startTime': cursor,
                      'endTime': task['end_ms'] - 1, 'limit': 1500 if task['stream'] == 'klines' else 1000}
            if task['stream'] == 'klines':
                params['interval'] = '1m'
            url = (KLINES if task['stream'] == 'klines' else FUNDING) + '?' + urllib.parse.urlencode(params)
            body, request = self.request(url, 4 * 1024 ** 2)
            data = json.loads(body)
            if not isinstance(data, list) or len(data) > params['limit']:
                raise ValueError('Invalid REST page')
            ref, digest = self.envelope(task, body, request, files)
            for index, item in enumerate(data, 1):
                if task['stream'] == 'klines':
                    if not isinstance(item, list) or len(item) != 12:
                        raise ValueError('Invalid REST candle fields')
                    row = candle([str(value) for value in item], task, ref, digest, index)
                    t = row['open_time_ms']
                else:
                    # Empty historical markPrice means absent, not a zero price.
                    normalized_item = dict(item)
                    if normalized_item.get('markPrice') == '':
                        normalized_item['markPrice'] = None
                    row = funding(normalized_item, task, ref, digest, index, rest=True)
                    t = row['settlement_time_ms']
                row.update(source_url=url, source_kind='rest')
                if t < cursor or previous is not None and t <= previous:
                    raise ValueError('REST pagination duplicates or regresses')
                previous = t
                yield row
            if not data:
                return
            cursor = previous + (60000 if task['stream'] == 'klines' else 1)
        raise ValueError('Monthly REST range exceeds bounded page count')

    def process(self, task):
        old = self.load_cp(task)
        if old and old['status'] == 'complete':
            return old
        tick = time.monotonic()
        self.write_cp(task, {'status': 'active', 'started_at_utc': now()})
        try:
            try:
                path, digest, files, origin = self.archive(task)
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
                files = []
                result = self.write_table(task, self.rest_rows(task, files), files)
                origin = 'rest_archive_unavailable'
            else:
                result = self.write_table(task, self.archive_rows(task, path, digest), files)
            if not result['rows']:
                raise ValueError('Discovered history month unexpectedly empty')
            result.update(origin=origin, elapsed_seconds=time.monotonic() - tick, finished_at_utc=now())
            return self.write_cp(task, result)
        except Exception as exc:
            self.write_cp(task, {'status': 'failed', 'error': str(exc), 'error_type': type(exc).__name__})
            raise

    def discover(self, evidence):
        path = evidence / 'first-observations.json'
        if path.exists():
            return json.loads(path.read_text())
        result = {}
        for symbol in SYMBOLS:
            result[symbol] = {}
            for stream in ('klines', 'fundingRate'):
                params = {'symbol': symbol, 'startTime': ms(DISCOVERY_START), 'endTime': ms(END) - 1, 'limit': 1}
                if stream == 'klines':
                    params['interval'] = '1m'
                url = (KLINES if stream == 'klines' else FUNDING) + '?' + urllib.parse.urlencode(params)
                body, request = self.request(url, 1024 ** 2)
                data = json.loads(body)
                if not isinstance(data, list) or len(data) != 1:
                    raise ValueError('Expected one first source observation')
                t = data[0][0] if stream == 'klines' else data[0]['fundingTime']
                if type(t) is not int or not ms(DISCOVERY_START) <= t < ms(END):
                    raise ValueError('Discovery timestamp outside requested range')
                record = {'request': request, 'body': body.decode(), 'first_timestamp_ms': t,
                          'first_timestamp_utc': iso(t),
                          'meaning': 'first observation returned by this source, not an asserted instrument launch time'}
                result[symbol][stream] = record
        path.write_text(json.dumps(result, indent=2) + '\n')
        return result


def verify(root, files, original_files, checkpoints, first):
    import duckdb
    from collections import Counter
    for entry in files:
        path = (root / entry['path']).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size != entry['bytes'] or file_sha(path) != entry['sha256']:
            raise ValueError(f'File identity mismatch: {entry["path"]}')
    con = duckdb.connect()
    con.execute("SET memory_limit='2GB'")
    con.execute('SET threads=4')
    result = {'verified_at_utc': now(), 'files_hash_verified': len(files),
              'established_files_preserved': len(original_files),
              'added_files': len(files) - len(original_files), 'streams': {}, 'earlier_tasks': []}
    try:
        for stream, folder, field in [('klines', 'market_data/tables/candles/', 'open_time_ms'),
                                      ('fundingRate', 'funding_and_fees/funding/tables/', 'settlement_time_ms')]:
            paths = [str(root / f['path']) for f in files if f['path'].startswith(folder) and f['path'].endswith('.parquet')]
            con.read_parquet(paths, hive_partitioning=False, union_by_name=True).create_view('source', replace=True)
            duplicated = con.execute(f'SELECT count(*) FROM (SELECT symbol,{field},count(*) n FROM source GROUP BY 1,2 HAVING n>1)').fetchone()[0]
            if duplicated:
                raise ValueError('Canonical source observations overlap')
            coverage = con.execute(f'SELECT symbol,count(*),min({field}),max({field}),count(*) FILTER (WHERE {field}<{ms(END)}) FROM source GROUP BY 1 ORDER BY 1').fetchall()
            stats = {'duplicate_timestamp_groups': duplicated, 'symbols': []}
            for symbol, count, lo, hi, earlier in coverage:
                row = {'symbol': symbol, 'rows': count, 'first_ms': lo, 'first_utc': iso(lo),
                       'last_ms': hi, 'last_utc': iso(hi), 'added_earlier_rows': earlier}
                if lo != first[symbol][stream]['first_timestamp_ms']:
                    raise ValueError('Prepared source does not start at discovered source observation')
                if stream == 'klines':
                    gaps = con.execute(f'''SELECT previous+60000 AS start_ms,{field} AS end_ms,({field}-previous)/60000-1 AS missing_minutes
                        FROM (SELECT {field},lag({field}) OVER(ORDER BY {field}) previous FROM source WHERE symbol=?)
                        WHERE {field}-previous<>60000 ORDER BY {field}''', [symbol]).fetchall()
                    row['internal_gaps'] = [dict(zip(('start_ms', 'end_ms', 'missing_minutes'), g)) for g in gaps]
                    row['internal_missing_minutes'] = int(sum(g[2] for g in gaps))
                    invalid = con.execute('''SELECT count(*) FROM source WHERE symbol=? AND
                        (open_time_ms%60000<>0 OR close_time_ms<>open_time_ms+59999 OR completed_at_ms<>open_time_ms+60000
                         OR price_family<>'perpetual_trade_price' OR product<>'USD-M perpetual')''', [symbol]).fetchone()[0]
                    if invalid:
                        raise ValueError('Canonical candle grid or price basis changed')
                    row['invalid_timestamps_or_basis'] = invalid
                else:
                    row['missing_associated_prices'] = con.execute('SELECT count(*) FROM source WHERE symbol=? AND associated_price_raw IS NULL', [symbol]).fetchone()[0]
                    row['missing_reported_intervals'] = con.execute('SELECT count(*) FROM source WHERE symbol=? AND funding_interval_hours_raw IS NULL', [symbol]).fetchone()[0]
                    gap_candidates = con.execute(f'''SELECT previous,{field},{field}-previous FROM
                        (SELECT {field},lag({field}) OVER(ORDER BY {field}) previous FROM source WHERE symbol=?)
                        WHERE {field}-previous>8*3600000+60000 ORDER BY {field}''', [symbol]).fetchall()
                    row['intervals_above_eight_hours_plus_one_minute'] = [dict(zip(('previous_ms', 'settlement_ms', 'elapsed_ms'), g)) for g in gap_candidates]
                    row['interval_caution'] = 'Diagnostic only; missing reported intervals are not replaced with assumed intervals.'
                stats['symbols'].append(row)
            result['streams'][stream] = stats
        for cp in checkpoints:
            result['earlier_tasks'].append({'task_id': cp['task']['id'], 'symbol': cp['task']['symbol'],
                'stream': cp['task']['stream'], 'period': cp['task']['period'], 'origin': cp['origin'], 'rows': cp['rows'],
                'first_timestamp_ms': cp['first_timestamp_ms'], 'last_timestamp_ms': cp['last_timestamp_ms'],
                'candle_gaps': cp.get('candle_gaps', []), 'parquet_ref': cp['parquet_ref']})
        result['origins'] = dict(Counter(cp['origin'] for cp in checkpoints))
        return result
    finally:
        con.close()


def run(root, output, workers=4):
    root, output = Path(root).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    collector = EarlierCollector(root, workers=workers)
    manifest = root / '_control/manifests/binance-files.json'
    lock = root / '_control/checkpoints/binance-collector.lock'
    with open(lock, 'a+') as locked:
        try:
            fcntl.flock(locked, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('Another collector owns these partitions') from exc
        original_path = output / 'original-binance-files.json'
        if not original_path.exists():
            with open(original_path, 'xb') as handle:
                handle.write(manifest.read_bytes())
        original = json.loads(original_path.read_text())
        current = json.loads(manifest.read_text())
        # A resumed run may already contain this extension, but may never remove
        # or replace an original source file.
        if merge_files(current['files'], original['files']) != sorted(current['files'], key=lambda f: f['path']):
            raise ValueError('Current manifest no longer includes the preserved sources')
        first = collector.discover(output)
        tasks = history_tasks(first)
        (output / 'inventory.json').write_text(json.dumps({'end_exclusive_utc': END, 'tasks': tasks}, indent=2) + '\n')
        results, errors = [], []
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            pending = {pool.submit(collector.process, task): task for task in tasks}
            for future in concurrent.futures.as_completed(pending):
                task = pending[future]
                try:
                    cp = future.result()
                    results.append(cp)
                    print(canonical({'symbol': task['symbol'], 'stream': task['stream'], 'period': task['period'],
                                     'rows': cp['rows'], 'origin': cp['origin'], 'done': len(results), 'total': len(tasks)}), flush=True)
                except Exception as exc:
                    errors.append({'task': task, 'error': str(exc)})
                (output / 'progress.json').write_text(json.dumps({'completed': len(results), 'tasks': len(tasks), 'errors': errors}, indent=2) + '\n')
        if errors:
            raise RuntimeError(f'{len(errors)} source tasks failed; canonical manifest has not been changed')
        merged = merge_files(current['files'], [f for cp in results for f in cp['files']])
        evidence = verify(root, merged, original['files'], results, first)
        evidence.update(original_manifest_sha256=file_sha(original_path),
                        requests_this_run=collector.requests, network_bytes_this_run=collector.network_bytes,
                        errors_this_run=dict(collector.errors), wall_seconds=time.monotonic() - collector.started_clock,
                        normalization_code_sha256=file_sha(Path(__file__).with_name('gmx_binance_collect.py')),
                        extension_code_sha256=file_sha(__file__), source_disagreements_policy='Established inputs retained unchanged; no daily/monthly replacement')
        coverage = dict(current.get('source_coverage', {}))
        for cp in results:
            task = cp['task']
            parquet = next(f for f in cp['files'] if f['path'] == cp['parquet_ref'])
            record = dict(sha256=parquet['sha256'], symbol=task['symbol'], stream=task['stream'],
                          start_ms=task['start_ms'], end_ms=task['end_ms'],
                          first_observation_ms=cp['first_timestamp_ms'], last_observation_ms=cp['last_timestamp_ms'],
                          source_file_complete=True, pagination_verified=cp['origin'] == 'rest_archive_unavailable',
                          coverage_basis='verified_paginated_rest_bounds' if cp['origin'] == 'rest_archive_unavailable'
                              else 'checksum_verified_monthly_archive',
                          raw_files=[f for f in cp['files'] if f['path'] != cp['parquet_ref']],
                          candle_gaps=cp.get('candle_gaps', []))
            if cp['parquet_ref'] in coverage and coverage[cp['parquet_ref']] != record:
                raise ValueError('Previously committed coverage evidence changed')
            coverage[cp['parquet_ref']] = record
        if merged != current['files'] or coverage != current.get('source_coverage'):
            body = {**current, 'updated_at_utc': now(), 'files': merged, 'source_coverage': coverage}
            collector.save('_control/manifests/binance-files.json', body)
        evidence['expanded_manifest_sha256'] = file_sha(manifest)
        (output / 'expanded-binance-files.json').write_bytes(manifest.read_bytes())
        (output / 'verification.json').write_text(json.dumps(evidence, indent=2) + '\n')
        print(canonical({'status': 'complete', 'verification': str(output / 'verification.json'),
                         'expanded_manifest_sha256': evidence['expanded_manifest_sha256']}), flush=True)
        return evidence


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    run(args.root, args.output, args.workers)
