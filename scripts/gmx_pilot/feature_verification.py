"""Verify the external feature builder on a bounded, authenticated candle slice.

This is integration evidence, not the user's full feature build or experiment
data. Recursive indicator history starts at this slice's boundary.
"""
import argparse
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import resource
import sys
import time

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .data import save_json, sha


START_MS = 1631491200000  # 2021-09-13 00:00 UTC
END_MS = START_MS + 86400000


def verify(project, data_root, output):
    project, data_root, output = map(lambda p: Path(p).resolve(), (project, data_root, output))
    if output.exists():
        raise ValueError('Choose a fresh output directory to preserve existing evidence.')
    producer = project / 'feature_eng/build_features.py'
    registry = project / 'feature_eng/feature_manifest_128.json'
    if not producer.is_file() or not registry.is_file():
        raise ValueError('The external feature builder and ordered manifest are required.')
    manifest_path = data_root / '_control/manifests/binance-files.json'
    manifest = json.loads(manifest_path.read_text())
    selected = [f for f in manifest['files']
                if f['path'].startswith('market_data/tables/candles/')
                and '/year=2021/month=09/' in f['path']
                and f['path'].endswith('.parquet')]
    if len(selected) != 2:
        raise ValueError('Expected the two authenticated September 2021 symbol partitions.')
    input_pins = [dict(path=str(manifest_path), sha256=sha(manifest_path))]
    for item in selected:
        path = data_root / item['path']
        if sha(path) != item['sha256']:
            raise ValueError(f'Candle input checksum mismatch: {path}')
        input_pins.append(dict(path=str(path), sha256=item['sha256']))
    started = time.monotonic()
    output.mkdir(parents=True)
    con = duckdb.connect()
    try:
        source = con.read_parquet([str(data_root / f['path']) for f in selected],
                                  hive_partitioning=False)
        source.filter(f'open_time_ms >= {START_MS} AND open_time_ms < {END_MS}').create_view('slice')
        identity = con.execute('SELECT DISTINCT exchange, product, price_family, symbol, interval FROM slice').fetchall()
        expected = {('binance', 'USD-M perpetual', 'perpetual_trade_price', symbol, '1m')
                    for symbol in ('BTCUSDT', 'ETHUSDT')}
        if set(identity) != expected:
            raise ValueError('Source identity differs from the agreed perpetual trade series.')
        counts = dict(con.execute('SELECT symbol, count(*) FROM slice GROUP BY symbol').fetchall())
        if counts != {'BTCUSDT': 1440, 'ETHUSDT': 1440}:
            raise ValueError('This verification requires both complete selected UTC days.')
        # The old collection and current external extractor use different labels
        # for the same source. Preserve original labels and document this mapping.
        table = con.execute("""SELECT * REPLACE ('um' AS product, 'trade' AS price_family),
              product AS original_product, price_family AS original_price_family
              FROM slice ORDER BY symbol, open_time_ms""").to_arrow_table()
        raw = output / 'bounded-candles.parquet'
        pq.write_table(table, raw, compression='zstd')
    finally:
        con.close()
    code_pins = [dict(path=str(path), sha256=sha(path)) for path in
                 [producer, project / 'feature_eng/calculate_features.py',
                  project / 'feature_eng/feature_engine.py', registry]]
    sys.path.insert(0, str(project))
    builder = importlib.import_module('feature_eng.build_features')
    summary = builder.generate_dataset(raw, output / 'features', symbols=['BTCUSDT', 'ETHUSDT'])
    if summary['status'] != 'complete' or summary['rows'] != 2880:
        raise AssertionError('External builder did not complete the bounded real-candle integration.')
    # Verify causal calculations on actual candles: extending a series beyond
    # noon must not change any feature that was already completed by noon.
    noon = START_MS + 12 * 3600000
    prefix_input = output / 'prefix-candles.parquet'
    prefix = table.filter(pc.less_equal(table['completed_at_ms'], noon))
    pq.write_table(prefix, prefix_input, compression='zstd')
    prefix_summary = builder.generate_dataset(prefix_input, output / 'prefix-features',
                                              symbols=['BTCUSDT', 'ETHUSDT'])
    prefix_checks = []
    for symbol in ('BTCUSDT', 'ETHUSDT'):
        full = pq.ParquetFile(output / 'features' / f'{symbol}-features.parquet').read()
        short = pq.ParquetFile(output / 'prefix-features' / f'{symbol}-features.parquet').read()
        earlier = full.filter(pc.less_equal(full['candle_end_utc'].cast(pa.int64()), noon * 1000000))
        if not earlier.equals(short):
            raise AssertionError(f'Future candles changed already-completed {symbol} features.')
        prefix_checks.append(dict(symbol=symbol, rows=short.num_rows, features=128,
                                  exact_equal=True, cutoff_ms=noon))
    from .market_features import MarketFeatures
    immediate = MarketFeatures(output / 'features', feature_manifest_path=registry,
                               availability_delay_ms=0)
    delayed = MarketFeatures(output / 'features', feature_manifest_path=registry,
                             availability_delay_ms=250)
    reader_checks = []
    for symbol in ('BTCUSDT', 'ETHUSDT'):
        current = immediate.latest(symbol, observation_time_ms=noon)
        waiting = delayed.latest(symbol, observation_time_ms=noon + 249)
        available = delayed.latest(symbol, observation_time_ms=noon + 250)
        future_requested = immediate.history(symbol, start_ms=START_MS + 60000,
            end_ms=END_MS + 60000, observation_time_ms=noon)
        first = immediate.latest(symbol, observation_time_ms=START_MS + 60000)
        before = immediate.latest(symbol, observation_time_ms=START_MS)
        chosen = [immediate.feature_names[0], immediate.feature_names[-1]]
        projected = immediate.latest(symbol, observation_time_ms=noon, columns=chosen)
        checks = dict(
            current_completed_row=current.coverage['candle_end_ms'] == noon,
            declared_delay_excludes_early_row=waiting.coverage['candle_end_ms'] == noon - 60000,
            row_available_at_declared_boundary=available.coverage['candle_end_ms'] == noon,
            future_history_filtered=future_requested.rows.num_rows == 720
                and future_requested.coverage['future_excluded'],
            warmup_nulls_preserved=sum(first.coverage['null_counts'].values()) > 0,
            no_row_before_first_completion=before.rows.num_rows == 0,
            caller_selected_columns=projected.rows.column_names == ['candle_end_utc', 'symbol', *chosen],
        )
        if not all(checks.values()):
            raise AssertionError(f'{symbol} reader integration failed: {checks}')
        reader_checks.append(dict(symbol=symbol, checks=checks,
            current_coverage=current.coverage, delayed_coverage=waiting.coverage,
            future_requested_coverage=future_requested.coverage))
    immediate.verify_sources()
    for pin in code_pins:
        if sha(pin['path']) != pin['sha256']:
            raise RuntimeError('External source changed during verification; use a stable revision.')
    import numpy
    import pandas
    import pyarrow
    evidence = dict(status='complete',
        scope='Actual external builder and authenticated market candles; bounded verification only, not full exported feature history.',
        start_ms=START_MS, end_ms=END_MS, input_rows_by_symbol=counts,
        input_files=input_pins, external_code=code_pins,
        bounded_input=dict(path=str(raw), sha256=sha(raw)),
        identity_mapping={'product': {'USD-M perpetual': 'um'},
                          'price_family': {'perpetual_trade_price': 'trade'}},
        feature_rows=summary['rows'], feature_count=summary['feature_count'],
        prefix_invariance=prefix_checks, prefix_rows=prefix_summary['rows'],
        reader_checks=reader_checks, feature_bundle_provenance=immediate.provenance,
        delay_scope='0 and 250 ms are verification cases only; no deployment delay is selected.',
        reader_code=dict(path=str(Path(__file__).with_name('market_features.py')),
                         sha256=sha(Path(__file__).with_name('market_features.py'))),
        warmup='Indicator state begins at the selected day; this does not replace the full historical export.',
        actual_publication_latency='unknown', elapsed_seconds=time.monotonic() - started,
        peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        runtime={'python': sys.version, 'numpy': numpy.__version__, 'pandas': pandas.__version__,
                 'pyarrow': pyarrow.__version__, 'duckdb': duckdb.__version__},
        completed_at_utc=datetime.now(timezone.utc).isoformat())
    save_json(output / 'verification.json', evidence)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--data-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.project, args.data_root, args.output)
    print(json.dumps({'status': result['status'], 'feature_rows': result['feature_rows'],
                      'feature_count': result['feature_count']}))


if __name__ == '__main__':
    main()
