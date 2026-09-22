"""Read-only population audit and bounded source-price checks for a feature export.

The population scan distinguishes Arrow nulls, NaNs and infinities and separates
leading unavailable values from later missingness. It does not impute values or
claim that every post-warmup null is a calculation defect. The independent price
checks deliberately cover a small declared subset of formulas and timestamps.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
import json
import math
from pathlib import Path
import resource
import sys
import time
import zipfile

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .data import save_json, sha
from .market_features import MarketFeatures


MINUTE = 60_000
CHECK_FEATURES = (
    'log_return_1', 'log_return_80', 'sma_distance_10', 'sma_distance_100',
    'log1p_volume', 'log1p_trade_count', 'candle_body', 'candle_range',
    'time_of_day_sin', 'time_of_day_cos',
)
CHECK_DAYS = ('2021-09-13', '2023-08-01', '2026-08-30')


def iso(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat()


def _count(mask):
    return int(pc.sum(mask.cast(pa.int64())).as_py() or 0)


def scan_values(path, features, *, batch_size=32768):
    """Scan every feature value with memory bounded by one Arrow batch."""
    states = {name: dict(nulls=0, nans=0, positive_infinities=0, negative_infinities=0,
        finite_values=0, leading_unavailable_rows=0, first_finite_ms=None,
        last_finite_ms=None, minimum=None, maximum=None,
        later_unavailable_examples_ms=[]) for name in features}
    rows, incomplete, intervals, first_complete = 0, 0, [], None
    for batch in pq.ParquetFile(path).iter_batches(
            batch_size=batch_size, columns=['candle_end_utc', *features]):
        stamps = pc.divide_checked(batch.column(0).cast(pa.int64()), 1_000_000)
        any_missing = pa.array([False] * batch.num_rows)
        for name, column in zip(features, list(batch.columns)[1:]):
            state = states[name]
            finite = pc.fill_null(pc.is_finite(column), False)
            missing = pc.invert(finite)
            any_missing = pc.or_(any_missing, missing)
            state['nulls'] += column.null_count
            state['nans'] += _count(pc.fill_null(pc.is_nan(column), False))
            state['positive_infinities'] += _count(pc.fill_null(pc.equal(column, math.inf), False))
            state['negative_infinities'] += _count(pc.fill_null(pc.equal(column, -math.inf), False))
            count = _count(finite)
            state['finite_values'] += count
            first = pc.index(finite, True).as_py()
            later = missing
            if state['first_finite_ms'] is None:
                state['leading_unavailable_rows'] += batch.num_rows if first < 0 else first
                if first < 0:
                    continue
                state['first_finite_ms'] = stamps[first].as_py()
                later = pc.and_(missing, pa.array([False] * first + [True] * (batch.num_rows - first)))
            if count:
                observed = pc.filter(column, finite)
                low, high = pc.min(observed).as_py(), pc.max(observed).as_py()
                state['minimum'] = low if state['minimum'] is None else min(low, state['minimum'])
                state['maximum'] = high if state['maximum'] is None else max(high, state['maximum'])
                state['last_finite_ms'] = pc.filter(stamps, finite)[-1].as_py()
            remaining = 5 - len(state['later_unavailable_examples_ms'])
            if remaining > 0:
                state['later_unavailable_examples_ms'].extend(pc.filter(stamps, later).slice(0, remaining).to_pylist())
        incomplete += _count(any_missing)
        if first_complete is None:
            first = pc.index(any_missing, False).as_py()
            if first >= 0:
                first_complete = stamps[first].as_py()
        for stamp in pc.filter(stamps, any_missing).to_pylist():
            if intervals and stamp == intervals[-1]['last_ms'] + MINUTE:
                intervals[-1]['last_ms'] = stamp
                intervals[-1]['rows'] += 1
            else:
                intervals.append(dict(first_ms=stamp, last_ms=stamp, rows=1))
        rows += batch.num_rows
    for state in states.values():
        state['unavailable_after_first_finite'] = rows - state['finite_values'] - state['leading_unavailable_rows']
    for interval in intervals:
        interval['first_utc'], interval['last_utc'] = iso(interval['first_ms']), iso(interval['last_ms'])
    return dict(rows=rows, complete_rows=rows - incomplete, incomplete_rows=incomplete,
        first_complete_ms=first_complete, features=states, incomplete_intervals=intervals,
        leading_definition='Consecutive nonfinite or null rows before the first finite value, not a claim about indicator warm-up correctness.')


def expected_simple_features(rows, index):
    """Independent formulas; rows are sorted completed canonical minute candles."""
    row, previous = rows[index], rows[index - 1]
    close = row['close']
    phase = (row['completed_at_ms'] % 86400000) / 86400000
    return {
        'log_return_1': math.log(close / previous['close']),
        'log_return_80': math.log(close / rows[index - 80]['close']),
        'sma_distance_10': close / (math.fsum(v['close'] for v in rows[index - 9:index + 1]) / 10) - 1,
        'sma_distance_100': close / (math.fsum(v['close'] for v in rows[index - 99:index + 1]) / 100) - 1,
        'log1p_volume': math.log1p(row['volume']),
        'log1p_trade_count': math.log1p(row['trade_count']),
        'candle_body': (close - row['open']) / previous['close'],
        'candle_range': (row['high'] - row['low']) / previous['close'],
        'time_of_day_sin': math.sin(2 * math.pi * phase),
        'time_of_day_cos': math.cos(2 * math.pi * phase),
    }


def source_checks(reader, data_root, days=CHECK_DAYS):
    manifest_path = data_root / '_control/manifests/binance-files.json'
    manifest = json.loads(manifest_path.read_text())
    pins = {str(manifest_path): sha(manifest_path)}
    con = duckdb.connect()
    con.execute("SET threads=4")
    con.execute("SET memory_limit='2GB'")
    results = []
    try:
        for symbol in reader.symbols:
            for day in days:
                start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()) * 1000
                end = start + 86400000
                # Include the prior calendar month when the bounded warm-up crosses a month boundary.
                months = {(datetime.fromtimestamp(t / 1000, timezone.utc).year,
                           datetime.fromtimestamp(t / 1000, timezone.utc).month) for t in (start - 100 * MINUTE, end - 1)}
                selected = [f for f in manifest['files'] if f['path'].startswith(
                    f'market_data/tables/candles/symbol={symbol}/interval=1m/')
                    and any(f'/year={y}/month={m:02d}/' in f['path'] for y, m in months)
                    and f['path'].endswith('.parquet')]
                if len(selected) != len(months):
                    raise ValueError(f'Expected one authenticated canonical partition per month: {symbol} {day}')
                for item in selected:
                    path = data_root / item['path']
                    if str(path) not in pins:
                        if sha(path) != item['sha256']:
                            raise ValueError(f'Canonical candle checksum mismatch: {path}')
                        pins[str(path)] = item['sha256']
                con.read_parquet([str(data_root / f['path']) for f in selected], hive_partitioning=False).create_view('candles', replace=True)
                table = con.execute('''SELECT completed_at_ms, exchange, product, price_family,
                    cast(open_raw AS DOUBLE) AS open, cast(high_raw AS DOUBLE) AS high,
                    cast(low_raw AS DOUBLE) AS low, cast(close_raw AS DOUBLE) AS close,
                    cast(base_volume_raw AS DOUBLE) AS volume, trade_count
                    FROM candles WHERE completed_at_ms >= ? AND completed_at_ms <= ?
                    ORDER BY completed_at_ms''', [start - 99 * MINUTE, end]).to_arrow_table()
                rows = table.to_pylist()
                if len(rows) != 1540 or any(b['completed_at_ms'] - a['completed_at_ms'] != MINUTE for a, b in zip(rows, rows[1:])):
                    raise ValueError(f'Canonical check slice is incomplete or duplicated: {symbol} {day}')
                if {(r['exchange'], r['product'], r['price_family']) for r in rows} != {('binance', 'USD-M perpetual', 'perpetual_trade_price')}:
                    raise ValueError('Canonical candles do not describe Binance perpetual trade prices.')
                exported = reader.history(symbol, start_ms=start + MINUTE, end_ms=end + 1,
                    observation_time_ms=end, columns=CHECK_FEATURES).rows.to_pylist()
                if len(exported) != 1440:
                    raise ValueError('The export is missing selected bounded check rows.')
                metrics = {name: dict(compared=0, failures=0, max_absolute_error=0.0) for name in CHECK_FEATURES}
                examples = []
                for index, observed in enumerate(exported, 100):
                    stamp = rows[index]['completed_at_ms']
                    if int(observed['candle_end_utc'].timestamp() * 1000) != stamp:
                        raise ValueError('Feature and source timestamps are misaligned.')
                    expected = expected_simple_features(rows, index)
                    for name, value in expected.items():
                        got = observed[name]
                        passed = got is not None and math.isclose(got, value, rel_tol=1e-9, abs_tol=1e-11)
                        metric = metrics[name]
                        metric['compared'] += 1
                        metric['failures'] += int(not passed)
                        if got is not None:
                            metric['max_absolute_error'] = max(metric['max_absolute_error'], abs(got - value))
                        if not passed and len(examples) < 10:
                            examples.append(dict(feature=name, completed_at_ms=stamp, observed=got, expected=value))
                results.append(dict(symbol=symbol, day=day, rows=1440, metrics=metrics, failure_examples=examples,
                    feature_semantics_example=dict(name='sma_distance_100', timestamp=iso(rows[-1]['completed_at_ms']),
                        exported=exported[-1]['sma_distance_100'], recomputed=expected_simple_features(rows, len(rows) - 1)['sma_distance_100'],
                        source_candles=100, candle_interval_minutes=1, window_minutes=100)))
    finally:
        con.close()
    return dict(scope='Bounded comparison, not full feature-formula or all-date source validation.',
        absolute_tolerance=1e-11, relative_tolerance=1e-9, days=list(days),
        comparisons=sum(m['compared'] for row in results for m in row['metrics'].values()),
        failures=sum(m['failures'] for row in results for m in row['metrics'].values()), results=results,
        source_files=[dict(path=p, sha256=h) for p, h in pins.items()])


def audit_source_overlap(bundle, data_root):
    """Compare six directly recoverable features over every local source overlap.

    This is independent of the 128-feature builder, and is not a claim that the
    remaining formulas agree. Floating comparison uses the same declared small
    tolerance as the bounded check; null versus numeric differences always fail.
    """
    bundle, data_root = Path(bundle).resolve(), Path(data_root).resolve()
    manifest_path = data_root / '_control/manifests/binance-files.json'
    manifest = json.loads(manifest_path.read_text())
    pins = {str(manifest_path): sha(manifest_path)}
    con = duckdb.connect()
    con.execute('SET threads=4')
    con.execute("SET memory_limit='4GB'")
    con.execute("SET TimeZone='UTC'")
    feature_expressions = {
        'log_return_1': 'ln(close / previous_close)',
        'candle_body': '(close - open) / previous_close',
        'candle_range': '(high - low) / previous_close',
        'log1p_volume': 'ln(1 + volume)',
        'log1p_trade_count': 'ln(1 + trade_count)',
        'taker_buy_imbalance_1': 'CASE WHEN volume=0 THEN NULL ELSE (2*buy_volume-volume)/volume END',
    }
    results, started = [], time.monotonic()
    try:
        for symbol in ('BTCUSDT', 'ETHUSDT'):
            selected = [f for f in manifest['files'] if f['path'].startswith(
                f'market_data/tables/candles/symbol={symbol}/interval=1m/') and f['path'].endswith('.parquet')]
            for item in selected:
                path = data_root / item['path']
                if sha(path) != item['sha256']:
                    raise ValueError(f'Canonical checksum mismatch: {path}')
                pins[str(path)] = item['sha256']
            feature_path = bundle / f'{symbol}-features.parquet'
            pins[str(feature_path)] = sha(feature_path)
            con.read_parquet(str(feature_path)).create_view('features', replace=True)
            con.read_parquet([str(data_root / f['path']) for f in selected], hive_partitioning=False).create_view('candles', replace=True)
            con.execute('''CREATE OR REPLACE TEMP TABLE source AS SELECT completed_at_ms,
                source_ref, source_row_number,
                cast(open_raw AS DOUBLE) AS open, cast(high_raw AS DOUBLE) AS high,
                cast(low_raw AS DOUBLE) AS low, cast(close_raw AS DOUBLE) AS close,
                cast(base_volume_raw AS DOUBLE) AS volume, trade_count,
                cast(taker_buy_base_volume_raw AS DOUBLE) AS buy_volume,
                lag(cast(close_raw AS DOUBLE)) OVER (ORDER BY completed_at_ms) AS previous_close,
                lag(completed_at_ms) OVER (ORDER BY completed_at_ms) AS previous_ms
                FROM candles''')
            shape = con.execute('''SELECT count(*) AS rows, count(DISTINCT completed_at_ms) AS unique_times,
                min(completed_at_ms) AS first_ms,max(completed_at_ms) AS last_ms,
                count(*) FILTER(WHERE previous_ms IS NOT NULL AND completed_at_ms-previous_ms<>60000) AS gaps
                FROM source''').to_arrow_table().to_pylist()[0]
            if shape['rows'] != shape['unique_times'] or shape['gaps']:
                raise ValueError('Canonical source overlap contains duplicate or noncontiguous timestamps.')
            projections = ','.join(f'{value} AS expected_{name},f.{name} AS observed_{name}'
                for name, value in feature_expressions.items())
            con.execute(f'''CREATE OR REPLACE TEMP TABLE compared AS SELECT source.completed_at_ms,
                source_ref, source_row_number,{projections} FROM source
                JOIN features f ON epoch_ms(f.candle_end_utc)=source.completed_at_ms
                WHERE previous_close IS NOT NULL''')
            conditions = {name: f'''((observed_{name} IS NULL)<>(expected_{name} IS NULL)
                OR abs(observed_{name}-expected_{name})>greatest(1e-11,1e-9*greatest(abs(observed_{name}),abs(expected_{name}))))'''
                for name in feature_expressions}
            mismatch = ' OR '.join(conditions.values())
            count = con.execute('SELECT count(*) FROM compared').fetchone()[0]
            metrics = {}
            for name, condition in conditions.items():
                metric = con.execute(f'''SELECT count(*) FILTER(WHERE {condition}) AS failures,
                    max(abs(observed_{name}-expected_{name})) AS max_absolute_error FROM compared''').to_arrow_table().to_pylist()[0]
                metrics[name] = dict(compared=count, **metric)
            examples = con.execute(f'SELECT * FROM compared WHERE {mismatch} ORDER BY completed_at_ms LIMIT 30').to_arrow_table().to_pylist()
            intervals = con.execute(f'''WITH failed AS (SELECT completed_at_ms,
                completed_at_ms-row_number() OVER(ORDER BY completed_at_ms)*60000 AS run FROM compared WHERE {mismatch})
                SELECT min(completed_at_ms) AS first_ms,max(completed_at_ms) AS last_ms,count(*) AS rows
                FROM failed GROUP BY run ORDER BY first_ms''').to_arrow_table().to_pylist()
            for row in intervals:
                row.update(first_utc=iso(row['first_ms']), last_utc=iso(row['last_ms']))
            results.append(dict(symbol=symbol, source_shape=shape, compared_rows=count,
                source_rows_not_compared=shape['rows'] - count,
                features=metrics, differing_rows=sum(v['rows'] for v in intervals),
                differing_intervals=intervals, first_thirty_examples=examples))
    finally:
        con.close()
    return dict(scope='All overlapping authenticated local canonical rows for six directly recoverable feature formulas. Other 122 formulas are not independently recomputed here.',
        feature_expressions=feature_expressions, absolute_tolerance=1e-11, relative_tolerance=1e-9,
        series=results, source_files=[dict(path=p, sha256=h) for p, h in pins.items()],
        seconds=time.monotonic() - started, code_sha256=sha(Path(__file__)))


def verify_downloaded_daily_archives(bundle, data_root, archives):
    """Recheck saved official daily ZIPs without making network requests.

    Daily versus monthly archive disagreement is a source distinction, not proof
    that either producer's indicator calculation is wrong. Keep both versions.
    """
    bundle, data_root, archives = (Path(p).resolve() for p in (bundle, data_root, archives))
    manifest_path = data_root / '_control/manifests/binance-files.json'
    manifest = json.loads(manifest_path.read_text())
    selected = [f for f in manifest['files'] if f['path'].startswith(
        'market_data/tables/candles/symbol=BTCUSDT/interval=1m/year=2023/month=11/')]
    if len(selected) != 1:
        raise ValueError('Expected one authenticated November 2023 BTC source partition.')
    canonical = data_root / selected[0]['path']
    if sha(canonical) != selected[0]['sha256']:
        raise ValueError('Canonical source checksum mismatch.')
    feature_path = bundle / 'BTCUSDT-features.parquet'
    pins = [dict(path=str(p), sha256=sha(p)) for p in (manifest_path, canonical, feature_path)]
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.read_parquet(str(canonical), hive_partitioning=False).create_view('canonical')
    con.read_parquet(str(feature_path)).create_view('features')
    results = []
    try:
        for day in ('2023-11-10', '2023-11-14'):
            archive = archives / f'BTCUSDT-1m-{day}.zip'
            checksum = archives / f'{archive.name}.CHECKSUM'
            if sha(archive) != checksum.read_text().split()[0]:
                raise ValueError(f'Daily archive checksum mismatch: {archive}')
            pins.extend(dict(path=str(p), sha256=sha(p)) for p in (archive, checksum))
            rows = []
            with zipfile.ZipFile(archive) as z:
                if len(z.namelist()) != 1:
                    raise ValueError('Expected one CSV member in the daily archive.')
                with z.open(z.namelist()[0]) as stream:
                    for row in csv.reader(io.TextIOWrapper(stream)):
                        try:
                            int(row[0])
                        except ValueError:
                            continue
                        rows.append(row)
            if len(rows) != 1440 or any(int(b[0]) - int(a[0]) != MINUTE for a, b in zip(rows, rows[1:])):
                raise ValueError('Daily archive must contain exactly one complete minute sequence.')
            first, last = int(rows[0][0]) + MINUTE, int(rows[-1][0]) + MINUTE
            monthly = con.execute('SELECT * FROM canonical WHERE completed_at_ms BETWEEN ? AND ? ORDER BY completed_at_ms',
                [first, last]).to_arrow_table().to_pylist()
            exported = con.execute('SELECT * FROM features WHERE epoch_ms(candle_end_utc) BETWEEN ? AND ? ORDER BY candle_end_utc',
                [first, last]).to_arrow_table().to_pylist()
            if len(monthly) != 1440 or len(exported) != 1440:
                raise ValueError('Daily archive does not have a complete comparison slice.')
            metrics = {name: dict(compared=0, failures=0, max_absolute_error=0.) for name in (
                'log_return_1', 'candle_body', 'candle_range', 'log1p_volume', 'log1p_trade_count', 'taker_buy_imbalance_1')}
            raw_disagreements, feature_disagreements = [], []
            for i, (row, local, feature) in enumerate(zip(rows, monthly, exported)):
                stamp = int(row[0]) + MINUTE
                if stamp != local['completed_at_ms'] or stamp != int(feature['candle_end_utc'].timestamp() * 1000):
                    raise ValueError('Archive and feature timestamps do not align.')
                mapping = {1: 'open_raw', 2: 'high_raw', 3: 'low_raw', 4: 'close_raw',
                    5: 'base_volume_raw', 8: 'trade_count', 9: 'taker_buy_base_volume_raw'}
                fields = [name for index, name in mapping.items() if Decimal(row[index]) != Decimal(str(local[name]))]
                if fields:
                    raw_disagreements.append(dict(completed_at_ms=stamp, fields=fields, daily_csv=row,
                        monthly={name: local[name] for name in mapping.values()}))
                if i == 0:
                    continue  # Previous daily candle is outside this authenticated archive.
                close, previous, volume = float(row[4]), float(rows[i - 1][4]), float(row[5])
                expected = dict(log_return_1=math.log(close / previous),
                    candle_body=(close - float(row[1])) / previous,
                    candle_range=(float(row[2]) - float(row[3])) / previous,
                    log1p_volume=math.log1p(volume), log1p_trade_count=math.log1p(int(row[8])),
                    taker_buy_imbalance_1=None if volume == 0 else (2 * float(row[9]) - volume) / volume)
                failed = {}
                for name, value in expected.items():
                    observed = feature[name]
                    passed = observed is None if value is None else observed is not None and math.isclose(observed, value, rel_tol=1e-9, abs_tol=1e-11)
                    metrics[name]['compared'] += 1
                    metrics[name]['failures'] += int(not passed)
                    if value is not None and observed is not None:
                        metrics[name]['max_absolute_error'] = max(metrics[name]['max_absolute_error'], abs(observed - value))
                    if not passed:
                        failed[name] = dict(observed=observed, expected=value)
                if failed:
                    feature_disagreements.append(dict(completed_at_ms=stamp, features=failed))
            results.append(dict(day=day, daily_rows=1440, monthly_differing_rows=len(raw_disagreements),
                monthly_disagreements=raw_disagreements, feature_comparison_rows=1439, feature_metrics=metrics,
                feature_differing_rows=len(feature_disagreements), feature_disagreements=feature_disagreements))
    finally:
        con.close()
    return dict(scope='Two saved official daily archives versus saved monthly candles and six directly recoverable features; no downloads or replacement of source data.',
        days=results, pins=pins, code_sha256=sha(Path(__file__)))


def audit(bundle, manifest, data_root, output):
    bundle, manifest, data_root, output = map(lambda p: Path(p).resolve(), (bundle, manifest, data_root, output))
    if output.exists():
        raise ValueError('Use a fresh output directory; existing evidence is preserved.')
    started = time.monotonic()
    reader = MarketFeatures(bundle, feature_manifest_path=manifest, availability_delay_ms=0)
    summary = json.loads((bundle / 'summary.json').read_text())
    output.mkdir(parents=True)
    populations = []
    for entry in summary['series']:
        symbol = entry['key']['symbol']
        result = scan_values(bundle / entry['output_files'][0], reader.feature_names)
        result.update(symbol=symbol, first_candle_end_utc=entry['first_candle_end_utc'],
            last_candle_end_utc=entry['last_candle_end_utc'], gap_count=entry['gap_count'])
        result['summary_checks'] = dict(rows=entry['rows'] == result['rows'],
            complete_rows=entry['rows_complete_for_all_128'] == result['complete_rows'],
            per_feature_missing_values=all(entry['missing_values_by_feature'][n] == v['nulls'] + v['nans'] for n, v in result['features'].items()))
        populations.append(result)
        save_json(output / f'{symbol}-population.json', result)
        print(json.dumps(dict(symbol=symbol, rows=result['rows'], incomplete_rows=result['incomplete_rows'], summary_checks=result['summary_checks'])), flush=True)
    checks = source_checks(reader, data_root)
    save_json(output / 'bounded-source-checks.json', checks)
    reader.verify_sources()
    result = dict(status='complete', population_scope='Every timestamp, symbol and value in both exported Parquet files; SHA-256 of every bundle file and registry.',
        provenance=reader.provenance, series=[{k: v for k, v in p.items() if k != 'features'} for p in populations],
        nonfinite_values=sum(v['nans'] + v['positive_infinities'] + v['negative_infinities'] for p in populations for v in p['features'].values()),
        bounded_source_checks={k: v for k, v in checks.items() if k != 'results'},
        seconds=time.monotonic() - started, peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024),
        reproduction=dict(python=sys.executable, module='gmx_pilot.feature_bundle_audit', bundle=str(bundle), manifest=str(manifest), data_root=str(data_root)),
        audit_code=dict(path=str(Path(__file__).resolve()), sha256=sha(Path(__file__))))
    save_json(output / 'audit.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True)
    parser.add_argument('--manifest')
    parser.add_argument('--data-root', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('population', 'source-overlap', 'daily-archives'), default='population')
    parser.add_argument('--archives-dir')
    args = parser.parse_args()
    if args.mode == 'population':
        if not args.manifest:
            parser.error('--manifest is required for the population audit.')
        result = audit(args.bundle, args.manifest, args.data_root, args.output)
        print(json.dumps({k: result[k] for k in ('status', 'nonfinite_values', 'seconds', 'peak_rss_bytes')}))
    else:
        if args.mode == 'daily-archives' and not args.archives_dir:
            parser.error('--archives-dir is required to recheck saved daily archives.')
        output = Path(args.output).resolve()
        if output.exists():
            raise ValueError('Use a fresh output directory; existing evidence is preserved.')
        started = time.monotonic()
        result = (audit_source_overlap(args.bundle, args.data_root) if args.mode == 'source-overlap'
            else verify_downloaded_daily_archives(args.bundle, args.data_root, args.archives_dir))
        result['seconds'] = time.monotonic() - started
        result['peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024)
        output.mkdir(parents=True)
        save_json(output / f'{args.mode}.json', result)
        print(json.dumps(dict(mode=args.mode, output=str(output), seconds=result['seconds'], peak_rss_bytes=result['peak_rss_bytes'])))


if __name__ == '__main__':
    main()
