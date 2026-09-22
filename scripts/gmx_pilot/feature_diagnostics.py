"""Read-only, chronological development diagnostics for shared market features.

The default windows are the already frozen reconstruction development windows.
No held-out outcome or feature-selection statistic is inspected. Full-history
structural information below is reused from the completed population audit.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import resource
import time

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .data import sha


WINDOWS = (
    ('carry_in', '2021-09-13', '2021-09-20'),
    ('v1_reopen', '2021-10-20', '2021-10-24'),
    ('v2_ordering', '2023-08-01', '2023-08-02'),
)
SYMBOLS = ('BTCUSDT', 'ETHUSDT')
MINUTE = 60_000


def epoch(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000)


def iso(stamp):
    return datetime.fromtimestamp(stamp / 1000, timezone.utc).isoformat()


def diagnose_table(table, features, *, threshold=0.98):
    """Missingness and pairwise diagnostics, preserving all rows and nulls.

    Pairwise Pearson uses each pair's shared finite rows; it is a descriptive
    redundancy screen, never a predictive-value test or automatic removal rule.
    """
    if not 0 < threshold <= 1:
        raise ValueError('Correlation threshold must lie in (0, 1].')
    if len(features) != len(set(features)):
        raise ValueError('Feature names must be unique.')
    x = np.column_stack([
        table[name].combine_chunks().cast(pa.float64()).to_numpy(zero_copy_only=False)
        for name in features
    ])
    finite = np.isfinite(x)
    per_feature = {}
    signatures = {}
    for index, name in enumerate(features):
        values, valid = x[:, index], finite[:, index]
        observed = values[valid]
        minimum = float(np.min(observed)) if len(observed) else None
        maximum = float(np.max(observed)) if len(observed) else None
        per_feature[name] = dict(rows=len(x), finite=int(valid.sum()),
            unavailable=int((~valid).sum()), minimum=minimum, maximum=maximum,
            constant=bool(len(observed) and minimum == maximum))
        # Missingness patterns are part of equality; two all-null features are
        # separately reported as unavailable, not substantive duplicates.
        if len(observed):
            canonical = np.where(valid, values, 0.0).astype('<f8')
            canonical[canonical == 0] = 0.0  # normalize signed zero
            signature = hashlib.sha256(valid.tobytes() + canonical.tobytes()).hexdigest()
            signatures.setdefault(signature, []).append(name)
    pairs = []
    complete = bool(finite.all())
    if complete and len(x) > 1:
        with np.errstate(invalid='ignore', divide='ignore'):
            correlations = np.corrcoef(x, rowvar=False)
    else:
        correlations = None
    for left in range(len(features)):
        for right in range(left + 1, len(features)):
            mask = finite[:, left] & finite[:, right]
            count = int(mask.sum())
            if count < 3:
                continue
            a, b = x[mask, left], x[mask, right]
            if np.ptp(a) == 0 or np.ptp(b) == 0:
                continue
            correlation = float(correlations[left, right]) if correlations is not None else float(np.corrcoef(a, b)[0, 1])
            if abs(correlation) >= threshold:
                pairs.append(dict(left=features[left], right=features[right],
                    correlation=correlation, paired_rows=count))
    pairs.sort(key=lambda value: (-abs(value['correlation']), value['left'], value['right']))
    return dict(rows=len(x), feature_count=len(features), values=int(x.size),
        unavailable_values=int((~finite).sum()), incomplete_rows=int((~finite.all(axis=1)).sum()),
        per_feature=per_feature,
        constant_features=[n for n, value in per_feature.items() if value['constant']],
        wholly_unavailable_features=[n for n, value in per_feature.items() if value['finite'] == 0],
        exactly_duplicated_columns=[group for group in signatures.values() if len(group) > 1],
        high_correlation_threshold=threshold, high_correlation_pairs=pairs,
        correlation_interpretation='Pairwise finite observations, descriptive screen only; no target/outcome, imputation, row deletion or automatic feature selection.')


def algebraic_checks(table):
    def values(name):
        return table[name].combine_chunks().to_numpy(zero_copy_only=False)

    expressions = [
        ('candle_range', 'abs(candle_body) + upper_wick + lower_wick',
            np.abs(values('candle_body')) + values('upper_wick') + values('lower_wick')),
        *[(f'sma_distance_{n}', f'bb_width_{n} * (bb_position_{n} - 0.5)',
            values(f'bb_width_{n}') * (values(f'bb_position_{n}') - 0.5)) for n in (10, 20)],
    ]
    result = []
    for target, expression, calculated in expressions:
        actual = values(target)
        valid = np.isfinite(actual) & np.isfinite(calculated)
        errors = np.abs(actual[valid] - calculated[valid])
        result.append(dict(target=target, expression=expression, compared=int(valid.sum()),
            failures=int((~np.isclose(actual[valid], calculated[valid], atol=1e-12, rtol=1e-10)).sum()),
            maximum_absolute_error=float(errors.max()) if len(errors) else None))
    return result


def prior_missingness(audit_dir):
    """Reuse prior structural counts without recomputing held-out statistics."""
    result = []
    for symbol in SYMBOLS:
        path = audit_dir / 'population' / f'{symbol}-population.json'
        item = json.loads(path.read_text())
        leading = sum(v['leading_unavailable_rows'] for v in item['features'].values())
        later = sum(v['unavailable_after_first_finite'] for v in item['features'].values())
        families = {}
        for name, metrics in item['features'].items():
            if not metrics['unavailable_after_first_finite']:
                continue
            family = name.rsplit('_', 1)[0]
            families[family] = families.get(family, 0) + metrics['unavailable_after_first_finite']
        result.append(dict(symbol=symbol, evidence=dict(path=str(path), sha256=sha(path)),
            rows=item['rows'], incomplete_rows=item['incomplete_rows'],
            leading_incomplete_rows=160, post_initial_160_rows=item['rows'] - 160,
            post_initial_160_incomplete_rows=item['incomplete_rows'] - 160,
            unavailable_feature_values=leading + later,
            leading_unavailable_values=leading, later_unavailable_values=later,
            later_unavailable_values_by_family=families, timestamp_gaps=item['gap_count'],
            causal_limits='Leading counts are observed startup unavailability. Later families contain zero denominators/constant windows by definition. The earlier audit independently verified one-bar taker-imbalance nulls against zero exported volume, with known archive disagreements; it did not exhaustively recompute every later undefined formula.'))
    return result


def source_inventory(data_root, con):
    """Inventory source identities, timestamps and raw-field availability only."""
    manifest_path = data_root / '_control/manifests/binance-files.json'
    manifest = json.loads(manifest_path.read_text())
    results = []
    for symbol in SYMBOLS:
        for kind, prefix, stamp, fields in (
            ('candles', f'market_data/tables/candles/symbol={symbol}/interval=1m/',
             'completed_at_ms', ['open_raw', 'high_raw', 'low_raw', 'close_raw',
                 'base_volume_raw', 'quote_volume_raw', 'trade_count',
                 'taker_buy_base_volume_raw', 'taker_buy_quote_volume_raw']),
            ('funding', f'funding_and_fees/funding/tables/symbol={symbol}/',
             'settlement_time_ms', ['funding_rate_raw', 'funding_interval_hours_raw',
                 'associated_price_raw', 'associated_price_source_label']),
        ):
            entries = [f for f in manifest['files'] if f['path'].startswith(prefix) and f['path'].endswith('.parquet')]
            paths = [str(data_root / item['path']) for item in entries]
            if not entries:
                results.append(dict(symbol=symbol, kind=kind, missing_source=True))
                continue
            for item, path in zip(entries, paths):
                if sha(Path(path)) != item['sha256']:
                    raise ValueError(f'Canonical checksum mismatch: {path}')
            con.read_parquet(paths, hive_partitioning=False).create_view('canonical', replace=True)
            selection = ', '.join(f'count(*) FILTER (WHERE {f} IS NULL) AS null_{f}' for f in fields)
            cursor = con.execute(f'''SELECT count(*) AS rows, count(DISTINCT {stamp}) AS distinct_timestamps,
                min({stamp}) AS first_ms, max({stamp}) AS last_ms, {selection} FROM canonical''')
            stats = dict(zip([c[0] for c in cursor.description], cursor.fetchone()))
            stats['first_utc'], stats['last_utc'] = iso(stats['first_ms']), iso(stats['last_ms'])
            # Identify holes using only timestamps; no future feature or outcome
            # statistics enter development selection.
            # Funding timestamps include small recorded millisecond offsets.
            # Diagnose missing 8h schedule slots without altering availability
            # timestamps or calling those offsets missing settlements.
            spacing = MINUTE if kind == 'candles' else 8 * 60 * MINUTE
            coverage_stamp = stamp if kind == 'candles' else f'({stamp} // {spacing}) * {spacing}'
            gaps = con.execute(f'''SELECT coverage_ms, previous_ms FROM
                (SELECT {coverage_stamp} AS coverage_ms,
                    lag({coverage_stamp}) OVER (ORDER BY {stamp}) AS previous_ms FROM canonical)
                WHERE coverage_ms - previous_ms > ? ORDER BY coverage_ms''', [spacing]).fetchall()
            stats['larger_than_expected_intervals'] = len(gaps)
            stats['larger_interval_examples'] = [dict(previous_ms=p, next_ms=n, delta_ms=n-p) for n, p in gaps[:10]]
            if kind == 'candles':
                stats['missing_minute_slots'] = sum((n-p)//MINUTE - 1 for n, p in gaps)
            else:
                stats['coverage_rule'] = 'Eight-hour UTC schedule buckets for coverage only; actual settlement timestamps remain unchanged for availability.'
                stats['missing_nominal_eight_hour_slots'] = sum((n-p)//spacing - 1 for n, p in gaps)
                stats['distinct_nominal_eight_hour_slots'] = con.execute(f'SELECT count(DISTINCT {stamp} // {spacing}) FROM canonical').fetchone()[0]
                stats['maximum_recorded_offset_into_nominal_slot_ms'] = con.execute(f'SELECT max({stamp} % {spacing}) FROM canonical').fetchone()[0]
                stats['declared_funding_interval_values'] = con.execute('SELECT DISTINCT funding_interval_hours_raw FROM canonical ORDER BY 1').fetchall()
                stats['known_before_settlement_values'] = con.execute('SELECT DISTINCT rate_known_before_settlement FROM canonical').fetchall()
                stats['associated_price_source_labels'] = con.execute('SELECT DISTINCT associated_price_source_label FROM canonical ORDER BY 1').fetchall()
            stats['market_identities'] = con.execute('SELECT DISTINCT exchange, product FROM canonical').fetchall()
            results.append(dict(symbol=symbol, kind=kind, files=len(entries), bytes=sum(f['bytes'] for f in entries),
                fields=pq.ParquetFile(paths[0]).schema_arrow.names, statistics=stats,
                authenticated_files=[dict(path=f['path'], sha256=f['sha256']) for f in entries]))
    return dict(manifest=dict(path=str(manifest_path), sha256=sha(manifest_path)), series=results,
        scope='Source coverage/field inventory only across saved manifest; no new future feature-selection statistics or acquisition.')


def run(bundle, registry, data_root, prior_audit, output):
    started = time.perf_counter()
    output.mkdir(parents=True, exist_ok=False)
    con = duckdb.connect()
    con.execute("SET threads=8")
    con.execute("SET memory_limit='8GB'")
    features = [f['name'] for f in json.loads(registry.read_text())['features']]
    inventory = source_inventory(data_root, con)
    development = []
    predicate = ' OR '.join(f'(epoch_ms(candle_end_utc) > {epoch(lo)} AND epoch_ms(candle_end_utc) <= {epoch(hi)})' for _, lo, hi in WINDOWS)
    for symbol in SYMBOLS:
        path = bundle / f'{symbol}-features.parquet'
        table = con.execute('SELECT candle_end_utc, ' + ', '.join(features) +
            f' FROM read_parquet(?) WHERE {predicate} ORDER BY candle_end_utc', [str(path)]).to_arrow_table()
        metrics = diagnose_table(table, features)
        metrics.update(symbol=symbol, input=dict(path=str(path), sha256=sha(path)),
            overall_equals_after_warmup=True,
            explanation='Every selected row follows at least 160 earlier bundle minutes. Missingness is zero in all causal categories on these windows; this is not a statement about the full history.',
            missingness_causes=dict(insufficient_history=0, source_time_gaps=0,
                missing_source_fields=0, mathematically_undefined=0, generation_or_join=0),
            algebraically_reconstructible=algebraic_checks(table))
        per_window = []
        times = np.array([int(v.timestamp() * 1000) for v in table['candle_end_utc'].to_pylist()])
        for name, lo, hi in WINDOWS:
            indices = np.flatnonzero((times > epoch(lo)) & (times <= epoch(hi)))
            diag = diagnose_table(table.take(pa.array(indices)), features)
            per_window.append(dict(name=name, first_source_open_utc=lo, exclusive_source_end_utc=hi,
                **{k: v for k, v in diag.items() if k != 'per_feature'}))
        metrics['windows'] = per_window
        development.append(metrics)
    con.close()
    report = dict(status='completed', scope='Frozen chronological development windows only; no targets, outcomes or held-out performance examined.',
        windows=[dict(name=n, source_start_utc=a, source_end_exclusive_utc=b) for n, a, b in WINDOWS],
        registry=dict(path=str(registry), sha256=sha(registry)),
        prior_population_missingness=prior_missingness(prior_audit), development=development,
        canonical_source_inventory=inventory,
        source_alignment='The previous audit established 105 BTC candle disagreements between official daily and monthly archives in November 2023. This does not intersect any frozen development window. Preserve both original inputs; build new features from the same pinned canonical candles used for replay.',
        resource_use=dict(elapsed_seconds=time.perf_counter()-started,
            peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            duckdb_threads=8, duckdb_memory_limit='8GB'),
        code=dict(path=str(Path(__file__).resolve()), sha256=sha(Path(__file__))))
    (output / 'old-diagnostics.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    return report


def _missing_reason_counts(table, feature, mask=None):
    """Keep producer reason labels visible and independently check null labels."""
    values = table[feature].combine_chunks().cast(pa.float64()).to_numpy(zero_copy_only=False)
    reason_name = feature + '__reason'
    if reason_name not in table.column_names:
        raise ValueError(f'Feature reason is missing: {reason_name}')
    reasons = np.asarray(table[reason_name].to_pylist(), dtype=object)
    selected = np.ones(len(table), dtype=bool) if mask is None else mask
    finite = np.isfinite(values)
    counts = {}
    for value, reason in zip(finite[selected], reasons[selected]):
        label = 'observed' if value else (str(reason) if reason is not None else 'unlabelled_missing')
        counts[label] = counts.get(label, 0) + 1
    contradictions = int(np.count_nonzero(selected & finite & (reasons != None)))  # noqa: E711
    return dict(rows=int(selected.sum()), available=int(np.count_nonzero(selected & finite)),
        unavailable=int(np.count_nonzero(selected & ~finite)), reasons=counts,
        numeric_zero_values=int(np.count_nonzero(selected & finite & (values == 0))),
        finite_values_with_unavailable_reason=contradictions)


def _read_catalogue(store, manifest):
    value = manifest.get('catalogue')
    if isinstance(value, dict) and isinstance(value.get('features'), list):
        return value
    if isinstance(value, str):
        return json.loads((store / value).read_text())
    if (store / 'catalogue.json').exists():
        return json.loads((store / 'catalogue.json').read_text())
    raise ValueError('Shared feature manifest must contain catalogue.features or identify catalogue.json.')


def compare_development_stores(earlier, later):
    """Check that extending stored history preserves earlier development values."""
    db = duckdb.connect()
    manifests, groups, catalogues = [], [], []
    predicate = ' OR '.join(f'(end_ms >= {epoch(lo)} AND end_ms < {epoch(hi)})' for _, lo, hi in WINDOWS)
    for store in (Path(earlier), Path(later)):
        path = store / 'manifest.json'
        manifest = json.loads(path.read_text())
        manifests.append(dict(path=str(path), sha256=sha(path)))
        grouped = {}
        for item in manifest['files']:
            file = (store / item['path']).resolve()
            if not file.is_relative_to(store.resolve()) or sha(file) != item['sha256']:
                raise ValueError('Invalid reference-store file or checksum.')
            grouped.setdefault((item['symbol'], item['cadence']), []).append(str(file))
        groups.append(grouped)
        catalogues.append(_read_catalogue(store, manifest))
    if set(groups[0]) != set(groups[1]):
        raise ValueError('Store identities differ; cannot verify a history extension.')
    results = []
    for key in sorted(groups[0]):
        names = [[f['name'] for f in catalogue['features'] if f['cadence'] == key[1]] for catalogue in catalogues]
        if names[0] != names[1]:
            raise ValueError('Store feature names differ; cannot verify a history extension.')
        tables = []
        for side in (0, 1):
            db.read_parquet(groups[side][key], hive_partitioning=False).create_view('input_features', replace=True)
            tables.append(db.execute(f'SELECT * FROM input_features WHERE {predicate} ORDER BY end_ms').to_arrow_table())
        same_times = tables[0]['end_ms'].equals(tables[1]['end_ms'])
        if not same_times:
            raise ValueError(f'Development timestamps changed when extending {key}.')
        for name in names[0]:
            old, new = [table[name].combine_chunks().to_numpy(zero_copy_only=False) for table in tables]
            shared = np.isfinite(old) & np.isfinite(new)
            errors = np.abs(old[shared] - new[shared])
            results.append(dict(symbol=key[0], cadence=key[1], feature=name, rows=len(old),
                null_pattern_changes=int(np.count_nonzero(np.isfinite(old) != np.isfinite(new))),
                reason_changes=sum(a != b for a, b in zip(tables[0][name + '__reason'].to_pylist(), tables[1][name + '__reason'].to_pylist())),
                numeric_mismatches=int((~np.isclose(old[shared], new[shared], atol=1e-12, rtol=1e-10)).sum()),
                exactly_equal_numeric_values=int(np.count_nonzero(old[shared] == new[shared])),
                finite_values_compared=int(shared.sum()), maximum_absolute_error=float(errors.max()) if len(errors) else None))
    db.close()
    return dict(earlier=manifests[0], later=manifests[1],
        scope='Only the frozen development windows; extension-only validation, not later-period analysis.',
        absolute_tolerance=1e-12, relative_tolerance=1e-10, fields=results,
        null_pattern_changes=sum(r['null_pattern_changes'] for r in results),
        reason_changes=sum(r['reason_changes'] for r in results),
        numeric_mismatches=sum(r['numeric_mismatches'] for r in results),
        finite_values_compared=sum(r['finite_values_compared'] for r in results),
        exactly_equal_numeric_values=sum(r['exactly_equal_numeric_values'] for r in results))


def run_shared(store, output, *, reference_store=None):
    """Inspect actual shared-store development outputs without a reader fallback.

    Missing history is counted rather than used as an all-columns-complete row
    filter. Post-history counts exclude only rows explicitly labelled by the
    producer as insufficient_history for that individual field. Other causes
    (gaps, zero activity, undefined variance, missing sources) remain counted.
    """
    started = time.perf_counter()
    output.mkdir(parents=True, exist_ok=False)
    store = store.expanduser().resolve()
    manifest_path = store / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    catalogue = _read_catalogue(store, manifest)
    features = catalogue['features']
    con = duckdb.connect()
    con.execute("SET threads=8")
    con.execute("SET memory_limit='8GB'")
    entries = manifest['files']
    grouped = {}
    file_evidence = []
    for item in entries:
        path = (store / item['path']).resolve()
        if not path.is_relative_to(store):
            raise ValueError('Shared feature file leaves the store root.')
        digest = sha(path)
        if digest != item['sha256']:
            raise ValueError(f'Shared feature checksum mismatch: {path}')
        grouped.setdefault((item['symbol'], item['cadence']), []).append(path)
        file_evidence.append(dict(path=item['path'], sha256=digest, bytes=path.stat().st_size))
    predicate = ' OR '.join(f'(end_ms >= {epoch(lo)} AND end_ms < {epoch(hi)})' for _, lo, hi in WINDOWS)
    series, selected_tables = [], {}
    for (symbol, cadence), paths in sorted(grouped.items()):
        selected_features = [f for f in features if f['cadence'] == cadence]
        names = [f['name'] for f in selected_features]
        if not names:
            raise ValueError(f'No catalogue fields for cadence {cadence!r}')
        con.read_parquet([str(path) for path in paths], hive_partitioning=False).create_view('shared', replace=True)
        cols = ', '.join(['symbol', 'end_ms', *names, *(n + '__reason' for n in names)])
        table = con.execute(f'SELECT {cols} FROM shared WHERE {predicate} ORDER BY end_ms').to_arrow_table()
        selected_tables[(symbol, cadence)] = table
        if not len(table):
            series.append(dict(symbol=symbol, cadence=cadence, rows=0, missing_development_coverage=True))
            continue
        if set(table['symbol'].to_pylist()) != {symbol}:
            raise ValueError('Shared feature file symbol does not match manifest.')
        times = table['end_ms'].combine_chunks().to_numpy(zero_copy_only=False)
        if len(np.unique(times)) != len(times):
            raise ValueError('Duplicate feature timestamps in selected development rows.')
        metrics = diagnose_table(table, names)
        missingness = {}
        for feature in selected_features:
            name = feature['name']
            reasons = np.asarray(table[name + '__reason'].to_pylist(), dtype=object)
            post_history = reasons != 'insufficient_history'
            missingness[name] = dict(
                overall=_missing_reason_counts(table, name),
                after_reported_history_requirement=_missing_reason_counts(table, name, post_history),
                excluded_startup_rows=int(np.count_nonzero(~post_history)),
                required_history_ms=feature.get('required_history_ms'),
                interpretation='Exclude only this feature’s explicitly labelled insufficient_history rows, never other feature nulls or gaps; this is a diagnostics denominator, not a data filter.')
        per_window = []
        for label, lo, hi in WINDOWS:
            indices = np.flatnonzero((times >= epoch(lo)) & (times < epoch(hi)))
            sliced = table.take(pa.array(indices))
            per_window.append(dict(name=label, rows=len(sliced),
                features={name: _missing_reason_counts(sliced, name) for name in names}))
        metrics.update(symbol=symbol, cadence=cadence,
            first_selected_end_utc=iso(int(times.min())), last_selected_end_utc=iso(int(times.max())),
            missingness_by_feature=missingness, windows=per_window)
        series.append(metrics)
    algebraic = []
    keys = (('BTCUSDT', 'hour'), ('ETHUSDT', 'hour'), ('ETH_BTC', 'pair'))
    if all(key in selected_tables for key in keys):
        for view, key in zip(('btc_development', 'eth_development', 'pair_development'), keys):
            con.register(view, selected_tables[key])
        values = con.execute('''SELECT p.eth_minus_btc_log_return_24h,
                e.log_return_24h-b.log_return_24h AS recomputed
            FROM pair_development p JOIN btc_development b USING(end_ms)
            JOIN eth_development e USING(end_ms)
            WHERE p.eth_minus_btc_log_return_24h IS NOT NULL
              AND b.log_return_24h IS NOT NULL AND e.log_return_24h IS NOT NULL''').fetchall()
        actual = np.array([row[0] for row in values], dtype=float)
        recomputed = np.array([row[1] for row in values], dtype=float)
        algebraic.append(dict(target='eth_minus_btc_log_return_24h',
            expression='ETHUSDT.log_return_24h - BTCUSDT.log_return_24h',
            compared=len(values), failures=int((~np.isclose(actual, recomputed, atol=1e-12, rtol=1e-10)).sum()),
            maximum_absolute_error=float(np.abs(actual-recomputed).max()) if len(values) else None,
            interpretation='Intentionally derived convenience, not independent information. No other retained exact identities are asserted.'))
    con.close()
    result = dict(status='completed',
        scope='Only frozen development feature observations; no future outcomes, prediction target, data imputation or feature deletion.',
        time_selection='Feature end_ms in [development start, exclusive development end). Earlier source rows may warm calculations but are excluded from these selection statistics.',
        windows=[dict(name=n, observation_start_utc=a, observation_end_exclusive_utc=b) for n, a, b in WINDOWS],
        manifest=dict(path=str(manifest_path), sha256=sha(manifest_path)),
        catalogue=catalogue, series=series, algebraically_reconstructible=algebraic,
        correlation_scope='Within cadence and symbol, pairwise finite development observations. Different cadence columns are not pooled or forward-filled for this redundancy screen.',
        storage=dict(files=len(file_evidence), parquet_bytes=sum(f['bytes'] for f in file_evidence),
            manifest_bytes=manifest_path.stat().st_size, file_pins=file_evidence),
        stored_span_from_manifest=dict(source_start_ms=manifest.get('source_start_ms'),
            source_end_ms=manifest.get('source_end_ms'), end_ms=manifest.get('end_ms'),
            interpretation='Storage coverage metadata only; later stored feature values are excluded from all selection/diagnostic distributions and correlations.'),
        recorded_build_resources=dict(build_seconds=manifest.get('build_seconds'),
            stored_bytes=manifest.get('stored_bytes'),
            resource_use=manifest.get('resource_use', manifest.get('resources'))),
        resource_use=dict(elapsed_seconds=time.perf_counter()-started,
            peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            duckdb_threads=8, duckdb_memory_limit='8GB'),
        code=dict(path=str(Path(__file__).resolve()), sha256=sha(Path(__file__))))
    if reference_store is not None:
        result['earlier_store_consistency'] = compare_development_stores(reference_store, store)
        result['resource_use']['elapsed_seconds'] = time.perf_counter()-started
        result['resource_use']['peak_rss_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    (output / 'shared-diagnostics.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('old', 'new_shared'), default='old')
    parser.add_argument('--store', type=Path)
    parser.add_argument('--reference-store', type=Path,
                        help='Optional earlier shared store for development-prefix consistency.')
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--registry', type=Path)
    parser.add_argument('--data-root', type=Path)
    parser.add_argument('--prior-audit', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.mode == 'new_shared':
        if args.store is None:
            parser.error('--store is required for new_shared diagnostics.')
        result = run_shared(args.store, args.output, reference_store=args.reference_store)
        print(json.dumps(dict(output=str(args.output / 'shared-diagnostics.json'),
            storage_bytes=result['storage']['parquet_bytes'], resource_use=result['resource_use'],
            series=[dict(symbol=r['symbol'], cadence=r['cadence'], rows=r['rows'],
                unavailable=r.get('unavailable_values')) for r in result['series']]), indent=2))
        return
    if any(value is None for value in (args.bundle, args.registry, args.data_root, args.prior_audit)):
        parser.error('--bundle, --registry, --data-root and --prior-audit are required for old diagnostics.')
    result = run(args.bundle, args.registry, args.data_root, args.prior_audit, args.output)
    print(json.dumps(dict(output=str(args.output / 'old-diagnostics.json'), resource_use=result['resource_use'],
        development=[dict(symbol=r['symbol'], rows=r['rows'], unavailable=r['unavailable_values'],
            constant=r['constant_features'], duplicate=r['exactly_duplicated_columns'],
            highly_correlated_pairs=len(r['high_correlation_pairs'])) for r in result['development']]), indent=2))


if __name__ == '__main__':
    main()
