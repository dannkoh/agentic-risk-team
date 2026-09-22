"""Build causal, shared market observations from pinned canonical inputs.

DuckDB authenticates and aggregates inputs; NumPy/Pandas calculate rolling features. Candle inputs are cut before any derived
calculation, placed on a dense minute grid, and aggregated into completed UTC
hours/days. Missing observations remain missing, with an explicit cause. This
module does not alter canonical prices or any accounting/simulation result.
"""
from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import resource
import sys
import time
from urllib.parse import parse_qs, urlparse

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .market_feature_specs import DAY, HOUR, MINUTE, FEATURES, catalogue


REASONS = ('source_gap', 'invalid_source_value', 'missing_source_field', 'insufficient_history')


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for part in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            digest.update(part)
    return digest.hexdigest()


def _sql_string(value):
    return "'" + str(value).replace("'", "''") + "'"


def _connection():
    db = duckdb.connect()
    db.execute("SET memory_limit='16GB'")
    db.execute('SET threads=8')
    return db


def _arrow(db, query):
    return db.execute(query).to_arrow_table()


def _reason_window(field, window, expected, denominator=None, denominator_reason='undefined_zero_denominator'):
    """A full window is mandatory; causes follow actual dependent observations."""
    expression = f"CASE WHEN count(*) OVER {window} < {expected} THEN 'insufficient_history' "
    for reason in REASONS:
        expression += f"WHEN count(*) FILTER (WHERE {field}_reason={_sql_string(reason)}) OVER {window}>0 THEN {_sql_string(reason)} "
    expression += f"WHEN count({field}) OVER {window} < {expected} THEN 'missing_source_field' "
    if denominator:
        expression += f"WHEN ({denominator})=0 THEN '{denominator_reason}' "
    return expression + 'ELSE NULL END'


def _project(db, table, symbol, cadence, definitions, extra=()):
    fields = [_sql_string(symbol) + '::VARCHAR AS symbol', 'end_ms::BIGINT AS end_ms', 'source_gap::BOOLEAN AS source_gap']
    for name, value, reason in definitions:
        fields.extend((f'CASE WHEN ({reason}) IS NULL THEN ({value})::DOUBLE ELSE NULL END AS "{name}"',
                       f'({reason})::VARCHAR AS "{name}__reason"'))
    fields.extend(extra)
    result = _arrow(db, f'SELECT {",".join(fields)} FROM {table} ORDER BY end_ms')
    expected = {item['name'] for item in FEATURES if item['cadence'] == cadence}
    if set(name for name, _, _ in definitions) != expected:
        raise ValueError(f'Builder and catalogue disagree for {cadence}.')
    return result


def _input_expression(columns, canonical, simple):
    name = canonical if canonical in columns else simple if simple in columns else None
    return f'CAST("{name}" AS VARCHAR)' if name else 'NULL::VARCHAR'


def build_tables(candles, funding=None, *, symbol, start_ms, end_ms, connection=None,
                 funding_coverage=None):
    """Normalize onto a dense minute grid, then calculate complete UTC bars."""
    from .market_feature_calculations import calculate, calculate_pair
    from .market_feature_specs import CADENCE_MS, CADENCE_OFFSETS
    if symbol not in ('BTCUSDT', 'ETHUSDT'):
        raise ValueError('Unsupported shared-market symbol.')
    if type(start_ms) is not int or type(end_ms) is not int or start_ms % MINUTE or end_ms % MINUTE or end_ms < start_ms:
        raise ValueError('Candle boundaries must be ordered integer minute ends.')
    own = connection is None
    db = connection or _connection()
    if isinstance(candles, str):
        source = candles
        columns = [row[0] for row in db.execute(f'DESCRIBE {source}').fetchall()]
    else:
        db.register('input_candles', candles)
        source, columns = 'input_candles', candles.column_names
    time_column = 'completed_at_ms' if 'completed_at_ms' in columns else 'end_ms'
    selected = f'SELECT * FROM {source} WHERE "{time_column}">={start_ms} AND "{time_column}"<={end_ms}'
    if 'symbol' in columns:
        selected += f' AND symbol={_sql_string(symbol)}'
    db.execute(f'CREATE OR REPLACE TEMP VIEW selected_candles AS {selected}')
    bad = db.execute(f'SELECT count(*)-count(DISTINCT "{time_column}"), count(*) FILTER (WHERE "{time_column}" % {MINUTE} != 0) FROM selected_candles').fetchone()
    if bad != (0, 0):
        raise ValueError('Duplicate or unaligned canonical minute candles.')
    if 'open_time_ms' in columns and db.execute(f'SELECT count(*) FROM selected_candles WHERE open_time_ms+{MINUTE} != "{time_column}"').fetchone()[0]:
        raise ValueError('Candle open and completion times disagree.')
    fields = [('open','open_raw','open'), ('close','close_raw','close'), ('high','high_raw','high'),
              ('low','low_raw','low'), ('base','base_volume_raw','base_volume'),
              ('quote','quote_volume_raw','quote_volume'), ('trades','trade_count','trade_count'),
              ('taker','taker_buy_quote_volume_raw','taker_buy_quote_volume')]
    normalized = [f'"{time_column}"::BIGINT AS end_ms']
    for alias, canonical, simple in fields:
        raw = _input_expression(columns, canonical, simple)
        cast = f'TRY_CAST({raw} AS DOUBLE)'
        positive = alias in ('open','close','high','low')
        valid = f'({cast} IS NOT NULL AND isfinite({cast}) AND {cast}{">" if positive else ">="}0)'
        if alias == 'trades': valid += f' AND trunc({cast})={cast}'
        normalized.extend((f'CASE WHEN {valid} THEN {cast} END AS {alias}',
            f"CASE WHEN {raw} IS NULL THEN 'missing_source_field' WHEN NOT ({valid}) THEN 'invalid_source_value' ELSE NULL END AS {alias}_reason"))
    db.execute(f'CREATE OR REPLACE TEMP TABLE norm AS SELECT {",".join(normalized)} FROM selected_candles')
    dense_fields = ','.join(f"n.{a},CASE WHEN n.end_ms IS NULL THEN 'source_gap' ELSE n.{a}_reason END AS {a}_reason" for a,_,_ in fields)
    db.execute(f"CREATE OR REPLACE TEMP TABLE dense AS SELECT grid.end_ms,n.end_ms IS NULL AS source_gap,{dense_fields} FROM range({start_ms},{end_ms+MINUTE},{MINUTE}) grid(end_ms) LEFT JOIN norm n USING(end_ms)")
    db.execute("""CREATE OR REPLACE TEMP TABLE minute_base AS WITH validated AS (
        SELECT * EXCLUDE(high_reason,low_reason,taker_reason),
         CASE WHEN high_reason IS NOT NULL THEN high_reason WHEN low_reason IS NOT NULL THEN low_reason
              WHEN high<low OR close>high OR close<low OR open>high OR open<low THEN 'invalid_source_value' END AS high_reason,
         CASE WHEN low_reason IS NOT NULL THEN low_reason WHEN high_reason IS NOT NULL THEN high_reason
              WHEN high<low OR close>high OR close<low OR open>high OR open<low THEN 'invalid_source_value' END AS low_reason,
         CASE WHEN taker_reason IS NOT NULL THEN taker_reason WHEN quote_reason IS NOT NULL THEN quote_reason
              WHEN taker>quote THEN 'invalid_source_value' END AS taker_reason
        FROM dense), returns AS (
        SELECT *, ln(close/lag(close) OVER w) AS r,
            CASE WHEN row_number() OVER w=1 THEN 'insufficient_history'
                 ELSE coalesce(close_reason,lag(close_reason) OVER w) END AS r_reason
        FROM validated WINDOW w AS (ORDER BY end_ms))
        SELECT *, r*r AS variation, CASE WHEN r<0 THEN r*r WHEN r IS NOT NULL THEN 0 END AS downside,
               r_reason AS variation_reason,r_reason AS downside_reason FROM returns""")
    result = {}
    aggregate_fields = [a for a,_,_ in fields] + ['variation','downside']
    for cadence in dict.fromkeys(f['cadence'] for f in FEATURES if f['source']=='candles' and f['cadence']!='pair'):
        interval, offset = CADENCE_MS[cadence], CADENCE_OFFSETS.get(cadence,0)
        if interval == MINUTE:
            frame = _arrow(db,'SELECT * FROM minute_base ORDER BY end_ms')
        else:
            count = interval//MINUTE
            group = f'(floor((end_ms-1-{offset})::DOUBLE/{interval})::BIGINT+1)*{interval}+{offset}'
            summaries = []
            for alias in aggregate_fields:
                operation = (f'arg_min({alias},end_ms)' if alias=='open' else f'arg_max({alias},end_ms)' if alias=='close'
                    else f'max({alias})' if alias=='high' else f'min({alias})' if alias=='low' else f'sum({alias} ORDER BY end_ms)')
                reason = f"CASE WHEN count(*)<{count} THEN 'insufficient_history' " + ''.join(
                    f"WHEN count(*) FILTER(WHERE {alias}_reason='{r}')>0 THEN '{r}' " for r in REASONS) + 'ELSE NULL END'
                summaries.extend((f'CASE WHEN ({reason}) IS NULL THEN {operation} END AS {alias}',f'{reason} AS {alias}_reason'))
            frame = _arrow(db,f"SELECT {group} AS end_ms, bool_or(source_gap) OR count(*)!={count} AS source_gap,{','.join(summaries)} FROM minute_base GROUP BY 1 HAVING end_ms<={end_ms} ORDER BY end_ms")
        result[cadence] = calculate(frame,symbol=symbol,cadence=cadence)
    if funding is not None:
        result['funding'] = build_funding(funding,symbol=symbol,end_ms=end_ms,coverage=funding_coverage)
    if own: db.close()
    return result


def build_pair(btc, eth, *, connection=None):
    from .market_feature_calculations import calculate_pair
    return calculate_pair(btc,eth)


def _numeric(value, *, positive=False):
    if value is None:
        return None, 'missing_source_field'
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None, 'invalid_source_value'
    if not math.isfinite(result) or (positive and result <= 0):
        return None, 'invalid_source_value'
    return result, None


def _covered(start, end, intervals):
    cursor = start
    for interval in sorted(intervals, key=lambda x: x['start_ms']):
        lo, hi = interval['start_ms'], interval['end_ms']
        if hi <= cursor:
            continue
        if lo > cursor:
            return False
        cursor = max(cursor, hi)
        if cursor >= end:
            return True
    return cursor >= end


def build_funding(funding, *, symbol, end_ms, coverage=None):
    from .market_funding_features import FundingHistory
    definitions=[f for f in FEATURES if f['cadence']=='funding']
    rows=[r for r in funding.to_pylist() if r.get('symbol',symbol)==symbol and r.get('settlement_time_ms',r.get('end_ms'))<=end_ms]
    if coverage is None:
        first=min((r.get('settlement_time_ms',r.get('end_ms')) for r in rows),default=end_ms)
        coverage=[dict(start_ms=first,end_ms=end_ms+1)]
    history=FundingHistory(rows,coverage=coverage,store_end_ms=end_ms)
    output=[]
    for event in history.events:
        row=history.at(event['end_ms'],definitions)
        row.pop('window_context')
        row['symbol']=symbol
        output.append(row)
    fields=[('symbol',pa.string()),('end_ms',pa.int64()),('source_gap',pa.bool_())]
    for item in definitions:
        fields.extend([(item['name'],pa.float64()),(item['name']+'__reason',pa.string())])
    fields.extend([('interval_hours',pa.float64()),('interval_hours__reason',pa.string()),
                   ('latest_settlement_ms',pa.int64()),('event_count_24h',pa.int64()),('nominal_interval_hours_sum_24h',pa.float64())])
    return pa.Table.from_pylist(output,schema=pa.schema(fields))


def _manifest_entries(root, end_ms):
    path = root/'_control/manifests/binance-files.json'
    manifest = json.loads(path.read_text())
    output = []
    pattern = re.compile(r'symbol=(BTCUSDT|ETHUSDT)/(?:interval=1m/)?year=(\d+)/month=(\d+)/')
    for entry in manifest['files']:
        candle = entry['path'].startswith('market_data/tables/candles/') and '/interval=1m/' in entry['path']
        funding = entry['path'].startswith('funding_and_fees/funding/tables/')
        match = pattern.search(entry['path'])
        if not (candle or funding) or not match or not entry['path'].endswith('.parquet'):
            continue
        symbol, year, month = match.groups()
        year, month = int(year), int(month)
        lo = int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp()*1000)
        hi = int(datetime(year+(month==12), 1 if month==12 else month+1, 1, tzinfo=timezone.utc).timestamp()*1000)
        if lo >= end_ms:
            continue
        file_path = (root/entry['path']).resolve()
        if not file_path.is_relative_to(root):
            raise ValueError('Canonical manifest path leaves dataset root.')
        metadata = pq.ParquetFile(file_path)
        basis = 'canonical_month_partition'
        verified = manifest.get('source_coverage',{}).get(entry['path'])
        if verified:
            if verified.get('sha256')!=entry['sha256'] or not verified.get('source_file_complete'):
                raise ValueError('Unverified additive source coverage.')
            lo,hi,basis=verified['start_ms'],verified['end_ms'],verified['coverage_basis']
        elif 'source_url' in metadata.schema_arrow.names and metadata.metadata.num_rows:
            # These are collection request identifiers, not future market values.
            identifiers = metadata.read(columns=['source_url']).column(0).unique().to_pylist()
            if len(identifiers)!=1:
                raise ValueError('Canonical partition combines ambiguous source requests.')
            url = identifiers[0]
            query = parse_qs(urlparse(url).query)
            daily = re.search(r'-(\d{4}-\d{2}-\d{2})\.zip$',urlparse(url).path)
            if 'startTime' in query and 'endTime' in query:
                lo, hi = int(query['startTime'][0]), int(query['endTime'][0])+1
                limit = int(query.get('limit',['1000'])[0])
                if metadata.metadata.num_rows>=limit:
                    raise ValueError('A limit-sized REST source cannot establish complete request coverage without pagination evidence.')
                basis = 'complete_rest_request_bounds'
            elif daily:
                lo = int(datetime.fromisoformat(daily.group(1)).replace(tzinfo=timezone.utc).timestamp()*1000)
                hi, basis = lo+DAY, 'daily_archive_calendar_bounds'
            elif '/monthly/' in url:
                basis = 'monthly_archive_calendar_bounds'
            else:
                raise ValueError(f'Cannot establish source coverage from {url}')
        if lo < end_ms:
            output.append(dict(entry, symbol=symbol, kind='candles' if candle else 'funding',
                               start_ms=lo, end_ms=hi, coverage_basis=basis))
    return dict(path=str(path), sha256=sha(path)), output


def validate_output(table, *, symbol, cadence):
    """Scan the actual persisted representation, not just sampled Python rows."""
    if table.schema.field('end_ms').type != pa.int64() or table.schema.field('source_gap').type != pa.bool_():
        raise ValueError('Invalid shared feature identifier types.')
    for field in ('symbol', 'end_ms', 'source_gap'):
        if table[field].null_count:
            raise ValueError(f'Null shared feature identifier: {field}')
    if len(table):
        if not pc.all(pc.equal(table['symbol'], symbol)).as_py():
            raise ValueError('Unexpected shared feature symbol.')
        if len(table)>1 and not pc.all(pc.greater(table['end_ms'].slice(1), table['end_ms'].slice(0,len(table)-1))).as_py():
            raise ValueError('Unordered or duplicated shared feature timestamp.')
    checked = 0
    missing = {}
    for item in FEATURES:
        if item['cadence'] != cadence:
            continue
        name = item['name']
        value, reason = table[name], table[name+'__reason']
        if value.type != pa.float64() or reason.type != pa.string():
            raise ValueError(f'Invalid shared feature value/reason types: {name}')
        if len(table) and not pc.all(pc.equal(pc.is_null(value),pc.invert(pc.is_null(reason)))).as_py():
            raise ValueError(f'Value/null-reason mismatch: {name}')
        if len(table) and not pc.all(pc.fill_null(pc.is_finite(value),True)).as_py():
            raise ValueError(f'Nonfinite shared feature value: {name}')
        permitted = pa.array([*REASONS,'undefined_zero_denominator','undefined_zero_variance','undefined_no_settlements'],type=pa.string())
        if len(table) and not pc.all(pc.or_(pc.fill_null(pc.is_in(reason,value_set=permitted),True), pc.is_null(reason))).as_py():
            raise ValueError(f'Unknown shared feature missing reason: {name}')
        checked += len(table)
        missing[name] = value.null_count
    return dict(rows=len(table), feature_cells_checked=checked, finite_or_explicitly_missing=True,
                ordered_unique_times=True, missing_counts=missing)


def build_store(canonical_root, output, *, end_ms):
    root, output = Path(canonical_root).resolve(), Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError('Output must be new or empty; previous stores are never overwritten.')
    began = time.monotonic()
    code = [Path(__file__), *[Path(__file__).with_name(name) for name in ('market_feature_specs.py','market_feature_math.py','market_feature_calculations.py','market_funding_features.py')]]
    code_pins = [dict(path=str(p.resolve()), sha256=sha(p)) for p in code]
    source_manifest, entries = _manifest_entries(root, end_ms)
    signatures = {}
    for entry in entries:
        path = (root/entry['path']).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f'Canonical path leaves dataset root: {entry["path"]}')
        before = path.stat()
        if sha(path) != entry['sha256']:
            raise ValueError(f'Canonical checksum mismatch or invalid path: {entry["path"]}')
        stat = path.stat()
        if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns):
            raise ValueError(f'Canonical input changed while authenticating: {path}')
        signatures[str(path)] = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    output.mkdir(parents=True, exist_ok=True)
    db, files, starts, funding_coverage, hourly = _connection(), [], {}, {}, {}
    def write(symbol, cadence, table):
        checks = validate_output(table,symbol=symbol,cadence=cadence)
        path = output/symbol/f'{cadence}.parquet'
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, path, compression='zstd', row_group_size=32768)
        timestamps = table.column('end_ms')
        files.append(dict(symbol=symbol, cadence=cadence, path=str(path.relative_to(output)), sha256=sha(path), bytes=path.stat().st_size,
                          first_ms=timestamps[0].as_py() if len(table) else None, last_ms=timestamps[-1].as_py() if len(table) else None, rows=len(table), validation=checks))
    for symbol in ('BTCUSDT', 'ETHUSDT'):
        candles = [e for e in entries if e['symbol']==symbol and e['kind']=='candles']
        fund = [e for e in entries if e['symbol']==symbol and e['kind']=='funding']
        if not candles:
            raise ValueError(f'No canonical candle files for {symbol}.')
        paths = [str(root/e['path']) for e in candles]
        db.read_parquet(paths, hive_partitioning=False).create_view('canonical_candles', replace=True)
        names=[row[0] for row in db.execute('DESCRIBE canonical_candles').fetchall()]
        timestamp='completed_at_ms' if 'completed_at_ms' in names else 'end_ms'
        starts[symbol]=int(db.execute(f'SELECT min({timestamp}) FROM canonical_candles WHERE {timestamp}<={end_ms}').fetchone()[0])
        # Filter funding before materialization as well; no held-out values are examined.
        funding = (db.read_parquet([str(root/e['path']) for e in fund], hive_partitioning=False)
                   .filter(f'settlement_time_ms <= {end_ms}').to_arrow_table()) if fund else pa.table({'settlement_time_ms': pa.array([], type=pa.int64())})
        # A request beginning before the first recorded settlement does not
        # establish pre-inception feature history. Keep exact request bounds in
        # input_files; expose only history beginning at the first source fact.
        funding_first = pc.min(funding['settlement_time_ms']).as_py() if len(funding) else end_ms+1
        funding_coverage[symbol] = [dict(start_ms=max(e['start_ms'],funding_first), end_ms=min(e['end_ms'], end_ms+1),
                                       path=e['path'],basis=e['coverage_basis']) for e in fund
                                   if min(e['end_ms'],end_ms+1)>max(e['start_ms'],funding_first)]
        tables = build_tables('canonical_candles', funding, symbol=symbol, start_ms=starts[symbol], end_ms=end_ms,
                              connection=db, funding_coverage=funding_coverage[symbol])
        hourly[symbol] = tables['hour']
        for cadence, table in tables.items():
            write(symbol, cadence, table)
    write('ETH_BTC', 'pair', build_pair(hourly['BTCUSDT'], hourly['ETHUSDT'], connection=db))
    db.close()
    for path, before in signatures.items():
        stat = Path(path).stat()
        if before != (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns):
            raise ValueError(f'Canonical input changed during build: {path}')
    if sha(source_manifest['path']) != source_manifest['sha256']:
        raise ValueError('Canonical manifest changed during build.')
    if any(sha(p['path'])!=p['sha256'] for p in code_pins):
        raise ValueError('Feature calculation code changed during build.')
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_rss_bytes = rss if sys.platform == 'darwin' else rss*1024
    manifest = dict(status='complete', catalogue=catalogue(), source_manifest=source_manifest,
        input_files=entries, files=files, source_start_ms=starts, source_end_ms=end_ms, end_ms=end_ms,
        funding_coverage=funding_coverage, calculation_code=code_pins,
        missing_reasons=[*REASONS, 'undefined_zero_denominator', 'undefined_zero_variance', 'undefined_no_settlements'],
        build_seconds=time.monotonic()-began, stored_bytes=sum(f['bytes'] for f in files), peak_rss_bytes=peak_rss_bytes,
        runtime=dict(python=platform.python_version(),duckdb=duckdb.__version__,pyarrow=pa.__version__,numpy=np.__version__,pandas=pd.__version__,platform=sys.platform,
                     memory_limit='16GB',threads=8),
        selection='All earlier available canonical monthly/daily/REST inputs under the existing replay manifest; derived values filtered before calculation at explicit inclusive completed-value cutoff. Feature design and development diagnostics do not use later outcomes.',
        timing='Exclusive UTC candle ends; actual unrounded funding settlement milliseconds. Availability delay is applied by the reader.',
        research_status='Descriptive measurements; no outcome selection or fitted predictive claims.')
    temporary = output/'manifest.json.tmp'
    temporary.write_text(json.dumps(manifest, indent=2)+'\n')
    temporary.replace(output/'manifest.json')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--canonical-root', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--end', required=True, help='Inclusive completed-value cutoff, ISO8601 with UTC offset.')
    args = parser.parse_args()
    parsed = datetime.fromisoformat(args.end.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parser.error('--end must include a timezone offset.')
    end_ms = int(parsed.timestamp()*1000)
    if end_ms % MINUTE:
        parser.error('--end must be an exact minute boundary.')
    manifest = build_store(args.canonical_root, args.output, end_ms=end_ms)
    print(json.dumps({key: manifest[key] for key in ('status', 'end_ms', 'build_seconds', 'stored_bytes')}))


if __name__ == '__main__':
    main()
