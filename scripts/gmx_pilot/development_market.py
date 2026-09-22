"""Bounded development-window acquisition and shared, disk-backed execution tape.

The original collector remains responsible for official checksums, source parsing,
exact second bars and resumable raw downloads. This module selects complete account
windows and makes their original aggregate trades efficiently queryable. No trade
tick changes the existing ordinary minute valuation clock.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import statistics
import time

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

import gmx_binance_finer as finer
from .data import sha, serial
from .execution_tool import ExecutionError, _integer

DAY = 86_400_000
WINDOWS = ('carry_in', 'v1_reopen', 'v2_ordering')
REASONS = {
    'carry_in': 'Complete seven-day window; carry-in anchor, both assets/directions, eight source legs.',
    'v1_reopen': 'Complete four-day window; source reopen mechanics, both assets/directions, eight source legs.',
    'v2_ordering': 'Complete one-day window; source protocol V2 ordering, both assets/directions, four source legs.',
}
SCHEMA = pa.schema([
    ('aggregate_id', pa.int64()), ('time_ms', pa.int64()),
    ('price_raw', pa.string()), ('quantity_raw', pa.string()),
    ('first_trade_id', pa.int64()), ('last_trade_id', pa.int64()),
    ('buyer_maker', pa.bool_()), ('archive_csv_line', pa.int64()),
])


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    try:
        with temporary.open('w') as out:
            json.dump(serial(value), out, sort_keys=True, indent=2, allow_nan=False)
            out.write('\n'); out.flush(); os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def file_pin(path):
    path = Path(path).resolve()
    return dict(path=str(path), bytes=path.stat().st_size, sha256=sha(path))


def verify_pin(pin):
    path = Path(pin['path'])
    if not path.is_file() or path.stat().st_size != pin['bytes'] or sha(path) != pin['sha256']:
        raise ValueError(f"Evidence file changed or missing: {path}")


def freeze_selection(expanded, output):
    """Inspect source mechanics only; persist before any new policy outcome exists."""
    expanded, output = Path(expanded), Path(output)
    path = output / 'selection.json'
    if path.exists():
        value = json.loads(path.read_text())
        if tuple(w['window_id'] for w in value['windows']) != WINDOWS:
            raise ValueError('Frozen window selection differs; use a separate experiment output.')
        for pin in value['inputs']:
            verify_pin(pin)
        return value
    segments = {s['window_id']: s for s in json.loads((expanded/'segments.json').read_text())}
    con = duckdb.connect()
    windows = []
    for name in WINDOWS:
        s = segments[name]
        if s['censor_reasons'] or s['effective_end_ms'] != s['requested_end_ms']:
            raise ValueError('Development selection requires complete source windows.')
        r = con.execute('''SELECT list(DISTINCT asset ORDER BY asset),
            list(DISTINCT side ORDER BY side), count(DISTINCT leg_id), count(*),
            list(DISTINCT protocol ORDER BY protocol)
            FROM read_parquet(?) WHERE window_id=?''',
            [str(expanded/'source_instructions.parquet'), name]).fetchone()
        windows.append(dict(window_id=name, id=name, account=s['account'],
            start_ms=s['start_ms'], end_ms=s['effective_end_ms'],
            start=datetime.fromtimestamp(s['start_ms']/1000,timezone.utc).isoformat(),
            end=datetime.fromtimestamp(s['effective_end_ms']/1000,timezone.utc).isoformat(),
            assets=r[0], sides=r[1], source_legs=r[2], instructions=r[3], protocols=r[4],
            starting_convention=s['starting_convention'], selection_reason=REASONS[name]))
    con.close()
    value = dict(frozen_at_utc=now(), status='frozen_before_new_policy_outcomes', windows=windows,
        selection_basis='Existing source dates, assets, directions and mechanics only; no return or new policy-outcome selection.',
        exploratory=True, untouched_test_period=False, finer_followup_ms=0,
        followup_rule='Measurements ending after each account window remain incomplete; no extra follow-up assumed.',
        finer_lookback_ms=0,
        indicator_lookback='Use existing completed minute history, not finer ticks; availability enforced by the state reader.',
        inputs=[file_pin(expanded/n) for n in ('segments.json','source_instructions.parquet','config.json')])
    atomic_json(path,value)
    return value


def tasks_for(selection):
    days = set()
    for w in selection['windows']:
        for start in range(w['start_ms']//DAY*DAY, w['end_ms'], DAY):
            days.add(datetime.fromtimestamp(start/1000,timezone.utc).date().isoformat())
    return [dict(symbol=symbol,date=day,stream='aggTrades',product='binance_usdm_perpetual',
        start_ms=finer.ms(day),end_ms=finer.ms(day)+DAY,
        url=finer.BASE+f'{symbol}/{symbol}-aggTrades-{day}.zip')
        for day in sorted(days) for symbol in finer.SYMBOLS]


def build_trade_partition(collector, cp):
    """Convert every raw record once, independently checking continuity and counts."""
    task = cp['task']; root = collector.root
    key = hashlib.sha256(finer.canonical(task).encode()).hexdigest()[:24]
    checkpoint = root/f'_control/checkpoints/binance-development-trades-{key}.json'
    if checkpoint.exists():
        old = json.loads(checkpoint.read_text())
        if old['task'] != task or old['archive_sha256'] != cp['files'][0]['sha256']:
            raise ValueError('Trade checkpoint source identity changed.')
        verify_pin(old['trades'])
        return old
    raw = root/cp['files'][0]['path']
    parent = root/'market_data/tables/aggregate_trades'/task['symbol']/task['date'][:4]/task['date'][5:7]/task['date'][8:10]
    parent.mkdir(parents=True,exist_ok=True)
    temporary = parent/'.trades.parquet.tmp'
    writer = None; batch = []; previous = None; first = None; count = ties = 0; gaps = []
    query_examples = []
    effective_times = [task['start_ms']+12345,task['start_ms']+DAY//2+567]
    expected_queries = {t: None for t in effective_times}
    try:
        writer = pq.ParquetWriter(temporary,SCHEMA,compression='zstd',compression_level=6)
        for row in finer.archive_rows(raw,task):
            if previous:
                if row['id'] <= previous['id'] or row['time_ms'] < previous['time_ms']:
                    raise ValueError('Original trade IDs/timestamps regress or duplicate.')
                ties += row['time_ms'] == previous['time_ms']
                if row['id'] != previous['id']+1:
                    gaps.append(dict(start_ms=previous['time_ms'],end_ms=row['time_ms']+1,
                        previous_id=previous['id'],next_id=row['id'],missing_ids=row['id']-previous['id']-1))
            else:
                first = row
            for effective in effective_times:
                if expected_queries[effective] is None and row['time_ms'] > effective:
                    expected_queries[effective] = dict(time_ms=row['time_ms'],aggregate_id=row['id'],price=row['price_raw'])
            batch.append(dict(aggregate_id=row['id'],time_ms=row['time_ms'],price_raw=row['price_raw'],
                quantity_raw=row['quantity_raw'],first_trade_id=row['first'],last_trade_id=row['last'],
                buyer_maker=row['buyer_maker'],archive_csv_line=row['line']))
            count += 1; previous = row
            if len(batch) == 32768:
                writer.write_table(pa.Table.from_pylist(batch,schema=SCHEMA)); batch=[]
        if batch:
            writer.write_table(pa.Table.from_pylist(batch,schema=SCHEMA))
        writer.close(); writer=None
        if not count or count != cp['stats']['aggregate_records']:
            raise ValueError('Trade count differs from independently derived second bars.')
        if len(gaps) != cp['stats']['agg_id_gap_count'] or ties != cp['stats']['timestamp_ties']:
            raise ValueError('Raw continuity differs from previous collector audit.')
        with temporary.open('rb') as f: os.fsync(f.fileno())
        digest = sha(temporary); target = parent/f'trades-{digest[:16]}.parquet'
        if target.exists():
            if sha(target) != digest: raise ValueError('Immutable trade file differs.')
            temporary.unlink()
        else: os.replace(temporary,target)
        # Independent SQL check of every stored row: ordering, IDs, raw values,
        # interval range and exact count; separate raw scan supplied expectations.
        con = duckdb.connect(); con.execute("SET memory_limit='2GB'");con.execute('SET threads=2')
        check = con.execute('''SELECT count(*),min(time_ms),max(time_ms),min(aggregate_id),max(aggregate_id),
            count(*) FILTER (WHERE price_raw IS NULL OR quantity_raw IS NULL),
            count(*) FILTER (WHERE previous_id IS NOT NULL AND aggregate_id<=previous_id),
            count(*) FILTER (WHERE previous_time IS NOT NULL AND time_ms<previous_time)
            FROM (SELECT *,lag(aggregate_id) OVER (ORDER BY aggregate_id) previous_id,
                lag(time_ms) OVER (ORDER BY aggregate_id) previous_time FROM read_parquet(?))''',[str(target)]).fetchone()
        if check != (count,first['time_ms'],previous['time_ms'],first['id'],previous['id'],0,0,0):
            raise ValueError('Stored trade table count/range/order mismatch.')
        for effective, expected in expected_queries.items():
            actual = con.execute('SELECT time_ms,aggregate_id,price_raw FROM read_parquet(?) WHERE time_ms>? ORDER BY time_ms,aggregate_id LIMIT 1',[str(target),effective]).fetchone()
            if expected is None or actual != (expected['time_ms'],expected['aggregate_id'],expected['price']):
                raise ValueError('Stored first-after lookup differs from raw archive scan.')
            query_examples.append(dict(effective_time_ms=effective,expected_from_raw=expected))
        con.close()
        result = dict(task=task, asset=task['symbol'].removesuffix('USDT'), verified=True,
            start_ms=task['start_ms'], end_ms=task['end_ms'], archive_sha256=cp['files'][0]['sha256'],
            source_id=cp['files'][0]['sha256'], trades=file_pin(target),
            original_files=[file_pin(root/f['path']) for f in cp['files']],
            derived_seconds=cp['derived_rows'], aggregate_records=count,
            first_aggregate_id=first['id'], last_aggregate_id=previous['id'],
            first_timestamp_ms=first['time_ms'], last_timestamp_ms=previous['time_ms'],
            timestamp_ties=ties, suspect_gaps=gaps, raw_checked_queries=query_examples,
            no_observation_seconds=cp['stats']['no_observed_trade_seconds'],
            completed_at_utc=now(), timestamp_unit='UTC Unix milliseconds',
            price_unit='USDT per base asset; exact source decimal text',
            quantity_unit=task['symbol'].removesuffix('USDT'))
        atomic_json(checkpoint,result)
        return result
    finally:
        if writer: writer.close()
        temporary.unlink(missing_ok=True)


class ParquetTradeTape:
    """One shared read-only DuckDB connection; no account-sized copies of trades.

    This is the private execution-price surface, never an agent history tool.
    first_after intentionally looks forward and must only be used by ExecutionTool.
    """
    def __init__(self,manifest_path,*,data_root=None,verify_files=True):
        self.manifest_path=Path(manifest_path).resolve()
        manifest=json.loads(self.manifest_path.read_text())
        if manifest.get('status')!='complete':raise ValueError('Trade inventory is not complete.')
        self.partitions={};self.coverage={};self.gaps={}
        for p in manifest['partitions']:
            if p.get('verified') is not True or p['end_ms']<=p['start_ms']:
                raise ValueError('Unverified or invalid execution coverage.')
            if data_root and not Path(p['trades']['path']).resolve().is_relative_to(Path(data_root).resolve()):
                raise ValueError('Trade partition outside declared data root.')
            if verify_files:verify_pin(p['trades'])
            asset=p['asset'];self.partitions.setdefault(asset,[]).append(p)
            self.gaps.setdefault(asset,[]).extend(p['suspect_gaps'])
        for asset, parts in self.partitions.items():
            parts.sort(key=lambda p:p['start_ms'])
            self.coverage[asset]=[(p['start_ms'],p['end_ms'],p['source_id']) for p in parts]
            for a,b in zip(parts,parts[1:]):
                if a['end_ms']>b['start_ms']:raise ValueError('Overlapping trade partitions.')
                if a['end_ms']==b['start_ms'] and a['last_aggregate_id']+1!=b['first_aggregate_id']:
                    self.gaps[asset].append(dict(start_ms=a['last_timestamp_ms'],end_ms=b['first_timestamp_ms']+1,
                        reason='Aggregate ID continuity fails across adjacent archive dates.'))
        self.connection=duckdb.connect();self.connection.execute("SET memory_limit='2GB'")
        self.connection.execute('SET threads=2')

    def close(self):
        self.connection.close()

    def first_after(self,asset,effective_ms):
        _integer(effective_ms,'effective_time')
        parts=self.partitions.get(asset,[])
        index=next((i for i,p in enumerate(parts) if p['start_ms']<=effective_ms<p['end_ms']),None)
        if index is None:
            code='sample_boundary' if parts and effective_ms>=parts[-1]['end_ms'] else 'missing_partition'
            raise ExecutionError(code,'No authenticated trade partition covers effective submission.')
        sources=[]; previous_end=None
        for p in parts[index:]:
            if previous_end is not None and previous_end!=p['start_ms']:
                raise ExecutionError('unknown_interval','Next trade would cross a missing archive partition.')
            sources.append(p['source_id']);previous_end=p['end_ms']
            record=self.connection.execute('''SELECT time_ms,aggregate_id,price_raw,archive_csv_line
                FROM read_parquet(?) WHERE time_ms>? ORDER BY time_ms,aggregate_id LIMIT 1''',
                [p['trades']['path'],effective_ms]).fetchone()
            if record is None:continue
            t,ident,price,line=record
            if any(g['start_ms']<=t and g['end_ms']>effective_ms for g in self.gaps.get(asset,())):
                raise ExecutionError('suspect_gap','Submission-to-fill interval intersects missing aggregate IDs.')
            return dict(asset=asset,time_ms=t,aggregate_id=ident,price=Decimal(price),
                source_id=f"{p['source_id']}:{ident}",coverage_source_ids=sources,
                archive_csv_line=line)
        raise ExecutionError('sample_boundary','No later observed trade inside available coverage; no fallback price.')


def collect(selection, data_root, output, workers=3):
    """Sequential immutable publication; independent symbol/day work in threads."""
    output=Path(output);root=Path(data_root).resolve();start=time.monotonic()
    previous_manifest=output/'coverage-manifest.json';previous=None
    if previous_manifest.exists():
        previous=json.loads(previous_manifest.read_text())
        atomic_json(output/'acquisition-attempts'/f"{sha(previous_manifest)}.json",previous)
    before=shutil.disk_usage(root);tasks=tasks_for(selection);results=[];failures=[]
    network_bytes=requests=0
    lock=root/'_control/.binance-finer.lock';lock.parent.mkdir(parents=True,exist_ok=True)
    def work(task):
        collector=finer.Collector(root)
        try:
            cp=collector.process(task)
            result=build_trade_partition(collector,cp)
            return result,None,collector.requests,collector.network_bytes
        except Exception as exc:
            return None,dict(task=task,error=type(exc).__name__+': '+str(exc)),collector.requests,collector.network_bytes
    with lock.open('a+') as handle:
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Another finer collector owns these partitions.')
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures={pool.submit(work,t):t for t in tasks}
            for future in as_completed(futures):
                task=futures[future]
                try:
                    result,error,n,b=future.result();requests+=n;network_bytes+=b
                    if error:
                        failures.append(error)
                        print(json.dumps(dict(symbol=task['symbol'],date=task['date'],error=error['error'])),flush=True)
                        continue
                    results.append(result)
                    print(json.dumps(dict(symbol=task['symbol'],date=task['date'],records=result['aggregate_records'],network_requests=n)),flush=True)
                except Exception as exc:
                    failures.append(dict(task=task,error=type(exc).__name__+': '+str(exc)))
                    print(json.dumps(dict(symbol=task['symbol'],date=task['date'],error=str(exc))),flush=True)
    results.sort(key=lambda p:(p['start_ms'],p['asset']))
    after=shutil.disk_usage(root)
    value=dict(status='complete' if not failures and len(results)==len(tasks) else 'incomplete',
        completed_at_utc=now(),selection=file_pin(output/'selection.json'),partitions=results,failures=failures,
        provider_spend_usd=0,full_history_backfill=False,network_requests=requests,transferred_bytes=network_bytes,
        elapsed_seconds=time.monotonic()-start,workers=workers,
        memory_measurement='macOS ru_maxrss process lifetime maximum bytes; shared threads, not a sum of worker peaks.',
        peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        free_disk_before_bytes=before.free,free_disk_after_bytes=after.free,total_disk_bytes=after.total,
        reserve_bytes=max(finer.RESERVE,int(after.total*.2)),
        aggregate_records=sum(p['aggregate_records'] for p in results),
        observed_second_bars=sum(p['derived_seconds'] for p in results),
        raw_archive_bytes=sum(p['original_files'][0]['bytes'] for p in results),
        aggregate_parquet_bytes=sum(p['trades']['bytes'] for p in results),
        derived_second_parquet_bytes=sum(p['original_files'][-1]['bytes'] for p in results),
        limitations=['Official checksums authenticate source archives, not independently guarantee exchange feed completeness.',
            'Missing aggregate IDs are suspect gaps; missing dates are unknown intervals, not quiet periods.',
            'No observed-trade seconds are not filled. Only independently checked contiguous IDs support quiet intervals.',
            'No finer follow-up beyond selected account windows; minute indicators use separately verified existing history.',
            'All selected dates are exploratory development data.'])
    if previous and previous['status']=='complete' and value['status']=='complete':
        if previous['partitions']!=value['partitions'] or previous['selection']!=value['selection']:
            raise ValueError('Completed immutable market inventory changed; preserve the old experiment.')
        # A successful rerun records its own costs without changing the stable
        # manifest referenced by already-started simulation runs.
        value['unchanged_coverage_manifest']=file_pin(previous_manifest)
        atomic_json(output/'resume-verification.json',value)
        attempt=output/'resume-verification.json'
    else:
        atomic_json(previous_manifest,value)
        attempt=previous_manifest
    atomic_json(output/'acquisition-attempts'/f'{sha(attempt)}.json',value)
    return value


def audit_archives(manifest_path,output):
    """Exact, independent source-record/Parquet replay without network acquisition.

    Serialised Arrow batches include every original field and preserve decimal
    spellings. Both streams use the same declared 32,768-row batch boundaries;
    matching hashes require equality of all decoded rows, not just aggregates.
    """
    manifest=json.loads(Path(manifest_path).read_text());start=time.monotonic();results=[]
    for p in manifest['partitions']:
        for pin in p['original_files']:verify_pin(pin)
        verify_pin(p['trades'])
        raw=Path(p['original_files'][0]['path'])
        if p['archive_sha256']!=sha(raw):raise ValueError('Archive provenance mismatch.')
        task=p['task'];source_digest=hashlib.sha256();table_digest=hashlib.sha256();batch=[];count=0
        for row in finer.archive_rows(raw,task):
            batch.append(dict(aggregate_id=row['id'],time_ms=row['time_ms'],price_raw=row['price_raw'],
                quantity_raw=row['quantity_raw'],first_trade_id=row['first'],last_trade_id=row['last'],
                buyer_maker=row['buyer_maker'],archive_csv_line=row['line']))
            count+=1
            if len(batch)==32768:
                source_digest.update(pa.RecordBatch.from_pylist(batch,schema=SCHEMA).serialize());batch=[]
        if batch:source_digest.update(pa.RecordBatch.from_pylist(batch,schema=SCHEMA).serialize())
        stored_count=0
        for b in pq.ParquetFile(p['trades']['path']).iter_batches(batch_size=32768):
            table_digest.update(b.serialize());stored_count+=b.num_rows
        if source_digest.digest()!=table_digest.digest() or count!=stored_count or count!=p['aggregate_records']:
            raise ValueError('Original aggregate records differ from decoded trade Parquet.')
        results.append(dict(asset=p['asset'],date=task['date'],records=count,
            exact_decoded_row_sha256=source_digest.hexdigest(),trades=p['trades']))
        print(json.dumps(dict(audit_asset=p['asset'],date=task['date'],records=count,status='exact')),flush=True)
    result=dict(status='passed',completed_at_utc=now(),manifest=file_pin(manifest_path),
        aggregate_records=sum(p['records'] for p in results),partitions=results,
        elapsed_seconds=time.monotonic()-start,network_requests=0,
        peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    atomic_json(Path(output)/'archive-row-verification.json',result)
    return result


def verify_queries(manifest_path,output):
    start=time.monotonic();tape=ParquetTradeTape(manifest_path);checks=[];timings=[];quiet_checks=[]
    manifest=json.loads(Path(manifest_path).read_text())
    for p in manifest['partitions']:
        for e in p['raw_checked_queries']:
            tick=time.monotonic();actual=tape.first_after(p['asset'],e['effective_time_ms']);timings.append(time.monotonic()-tick)
            expected=e['expected_from_raw']
            if any(actual[k]!=(Decimal(expected[k]) if k=='price' else expected[k])
                   for k in ('time_ms','aggregate_id','price')):
                raise AssertionError('Disk tape query differs from original archive scan.')
            # Query at the selected record timestamp must skip every tied trade.
            following=tape.first_after(p['asset'],actual['time_ms'])
            if following['time_ms']<=actual['time_ms']:raise AssertionError('Trade lookup is not strictly later.')
            checks.append(dict(asset=p['asset'],effective_time_ms=e['effective_time_ms'],selected=actual,
                equal_timestamp_lookup=following))
        quiet=tape.connection.execute('''SELECT prior_time,prior_id,time_ms,aggregate_id FROM (
            SELECT time_ms,aggregate_id,lag(time_ms) OVER(ORDER BY aggregate_id) prior_time,
            lag(aggregate_id) OVER(ORDER BY aggregate_id) prior_id FROM read_parquet(?)
            WHERE time_ms<?) WHERE aggregate_id=prior_id+1 AND time_ms-prior_time>1000
            ORDER BY time_ms LIMIT 1''',[p['trades']['path'],p['start_ms']+3600000]).fetchone()
        if quiet:
            before,previous_id,after,next_id=quiet
            selected=tape.first_after(p['asset'],before+1)
            if selected['time_ms']!=after or selected['aggregate_id']!=next_id:
                raise AssertionError('Verified quiet interval lookup failed.')
            quiet_checks.append(dict(asset=p['asset'],date=p['task']['date'],previous_time_ms=before,
                previous_id=previous_id,next_time_ms=after,next_id=next_id,selected=selected,
                basis='Consecutive aggregate IDs in authenticated source; no artificial candle or fill.'))
    # Reopening the disk connection must yield identical selections.
    tape.close();reopened=ParquetTradeTape(manifest_path)
    for check in checks:
        if reopened.first_after(check['asset'],check['effective_time_ms'])!=check['selected']:
            raise AssertionError('Reopened disk query differs.')
    reopened.close()
    result=dict(status='passed',completed_at_utc=now(),manifest=file_pin(manifest_path),
        raw_matched_queries=len(checks),strict_timestamp_queries=len(checks),restart_queries=len(checks),
        query_seconds_median=statistics.median(timings),query_seconds_max=max(timings),
        query_seconds_total=sum(timings),elapsed_seconds=time.monotonic()-start,
        peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        quiet_interval_queries=quiet_checks,checks=checks)
    atomic_json(Path(output)/'query-verification.json',result)
    return result


def performance_summary(manifest_path,output):
    manifest=json.loads(Path(manifest_path).read_text())
    selection=json.loads(Path(manifest['selection']['path']).read_text());requests=[]
    for partition in manifest['partitions']:
        pin=next(f for f in partition['original_files'] if f['path'].endswith('requests.json'))
        archive_request=json.loads(Path(pin['path']).read_text())['archive']
        if archive_request['started_at_utc']>=selection['frozen_at_utc']:
            requests.append(dict(asset=partition['asset'],date=partition['task']['date'],
                bytes=archive_request['response_bytes'],seconds=archive_request['elapsed_seconds']))
    aggregate_bytes=manifest['aggregate_parquet_bytes']
    result=dict(coverage_manifest=file_pin(manifest_path),selection_frozen_at_utc=selection['frozen_at_utc'],
        new_archive_requests=len(requests),network_archive_bytes=sum(r['bytes'] for r in requests),
        sum_individual_archive_request_seconds=sum(r['seconds'] for r in requests),
        median_individual_archive_bytes_per_second=statistics.median(r['bytes']/r['seconds'] for r in requests) if requests else None,
        network_timing_note='Individual request durations can overlap. Their sum is not elapsed wall time or total wall-clock network throughput.',
        acquisition_and_conversion_wall_seconds=manifest['elapsed_seconds'],
        stored_bytes=manifest['raw_archive_bytes']+aggregate_bytes+manifest['derived_second_parquet_bytes'],
        aggregate_parquet_bytes_per_record=aggregate_bytes/manifest['aggregate_records'],
        aggregate_records_per_combined_wall_second=manifest['aggregate_records']/manifest['elapsed_seconds'],
        requests=requests,reproduction_code=[file_pin(Path(__file__)),file_pin(Path(finer.__file__))])
    atomic_json(Path(output)/'performance.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root',type=Path,required=True)
    parser.add_argument('--expanded',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=3)
    parser.add_argument('--selection-only',action='store_true')
    parser.add_argument('--verify',action='store_true')
    parser.add_argument('--audit-archives',action='store_true')
    args=parser.parse_args()
    if not 1<=args.workers<=8:parser.error('workers must be between 1 and 8')
    selection=freeze_selection(args.expanded,args.out)
    if args.selection_only:
        print(json.dumps(selection));return
    if not args.verify:
        result=collect(selection,args.data_root,args.out,args.workers)
        if result['status']!='complete':raise RuntimeError('Some partitions failed; rerun resumes authenticated completed partitions.')
    result=verify_queries(args.out/'coverage-manifest.json',args.out)
    print(json.dumps(serial({k:v for k,v in result.items() if k not in ('checks','quiet_interval_queries')})))
    performance_summary(args.out/'coverage-manifest.json',args.out)
    if args.audit_archives:
        result=audit_archives(args.out/'coverage-manifest.json',args.out)
        print(json.dumps(serial({k:v for k,v in result.items() if k!='partitions'})))


if __name__=='__main__':main()
