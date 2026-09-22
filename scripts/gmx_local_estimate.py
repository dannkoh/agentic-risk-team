"""Offline, evidence-bounded sizing of V2 decision-market primary activity only.

Counts are source observations, not chain completeness or unique traders. Estimates
exclude related orders/fees, account expansion, V1, oracle/rules history and derived
research tables. Low/base/high are observed-rate scenarios, not confidence bounds.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import gzip
import json
import math
from pathlib import Path
import re

from gmx_local_store import canonical, digest, read_json, read_journal, utcnow
from gmx_local_v2 import _epoch

ENTITIES = ('positionChanges', 'tradeActions')
MINIMUM_SAMPLE_ROWS = 1000
MINIMUM_SAMPLE_DAYS = 2


def _year(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).year


def _parts(page):
    return page.get('parquet_parts') or ([{'path': page['parquet_ref'], 'sha256': page.get('parquet_sha256')}]
                                         if page.get('parquet_ref') else [])


def _base_filter(where):
    return canonical({key: value for key, value in where.items()
                      if key not in ('timestamp_gte', 'timestamp_lt', 'id_gt')})


def _rates(values, denominator='rows'):
    values = [value for value in values if value[denominator] > 0]
    if not values:
        return None
    output = {'observations': len(values), 'rows': sum(value.get('rows', 0) for value in values)}
    for field in ('compressed_raw_bytes', 'parquet_bytes', 'response_body_bytes'):
        items = [value for value in values if value.get(field) is not None]
        if items:
            rates = [value[field] / value[denominator] for value in items]
            output[field + '_per_row'] = {'low': min(rates),
                'base': sum(value[field] for value in items) / sum(value[denominator] for value in items),
                'high': max(rates)}
    sizes = sorted({value['requested_page_size'] for value in values if value.get('requested_page_size')})
    output['requested_page_sizes'] = sizes
    output['observed_returned_page_rows'] = {'minimum': min(value['rows'] for value in values),
                                           'maximum': max(value['rows'] for value in values)}
    output['empirical_spread_available'] = len(values) > 1
    return output


def _sample_support(values):
    nonempty = [value for value in values if value['rows'] > 0]
    rows = sum(value['rows'] for value in nonempty)
    days = {value['sample_day'] for value in nonempty if value.get('sample_day') is not None}
    full_pages = sum(value['rows'] == value.get('requested_page_size') for value in nonempty)
    reasons = []
    if rows < MINIMUM_SAMPLE_ROWS:
        reasons.append('fewer_than_1000_sampled_rows')
    if len(days) < MINIMUM_SAMPLE_DAYS:
        reasons.append('fewer_than_two_distinct_UTC_days')
    if not full_pages:
        reasons.append('no_full_returned_page')
    return {'supported': not reasons, 'sampled_rows': rows, 'distinct_UTC_days': len(days),
            'full_returned_pages': full_pages, 'suppression_reasons': reasons,
            'thresholds': {'minimum_rows': MINIMUM_SAMPLE_ROWS, 'minimum_days': MINIMUM_SAMPLE_DAYS,
                           'minimum_full_returned_pages': 1},
            'historical_year_representativeness_verified': False}


def _select(values, entity, year, asset):
    diagnostic = None
    for label, predicate in (
        ('entity_year_asset', lambda value: value['entity'] == entity and value['year'] == year and value['asset'] == asset),
        ('entity_asset_all_years', lambda value: value['entity'] == entity and value['asset'] == asset),
        ('entity_all_years_assets', lambda value: value['entity'] == entity),
    ):
        selected = [value for value in values if predicate(value)]
        if any(value['rows'] > 0 for value in selected):
            if diagnostic is None:
                diagnostic = (label, selected)
            if _sample_support(selected)['supported']:
                return label, selected
    return diagnostic or ('unavailable_no_same_entity_observations', [])


def _read_counts(root, tasks, checkpoints):
    import pyarrow.parquet as pq
    observations, missing, seen = [], [], {}
    for task in tasks:
        if task.get('source_module') != 'gmx_local_counts':
            continue
        cp = checkpoints.get(task['id'], {})
        records = []
        for page in cp.get('pages', []):
            for part in _parts(page):
                path = root / part['path']
                body = path.read_bytes()
                if part.get('sha256') and digest(body) != part['sha256']:
                    raise ValueError('Count Parquet checksum mismatch: ' + str(path))
                records.extend({**row, 'count_parquet_ref': part['path'], 'count_raw_ref': page['raw_ref']}
                               for row in pq.ParquetFile(path).read().to_pylist())
        by_key = {(row['counted_entity'], row['decision_asset']): row for row in records}
        if len(by_key) != len(records):
            raise ValueError('Count checkpoint repeats an entity/asset observation')
        for spec in task['specifications']:
            row = by_key.get((spec['entity'], spec['asset']))
            if row is None:
                missing.append({'entity': spec['entity'], 'asset': spec['asset'],
                                'start': task['start'], 'end': task['end'], 'task_id': task['id']})
                continue
            count = row['indexed_row_count']
            if isinstance(count, str) and count.isdecimal():
                count = int(count)
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise ValueError('Count observations must contain nonnegative exact integers')
            if int(row['interval_start_timestamp']) != task['start'] or int(row['interval_end_exclusive_timestamp']) != task['end']:
                raise ValueError('Count Parquet interval differs from inventory')
            if json.loads(row['filter_json']) != spec['where']:
                raise ValueError('Count Parquet filter differs from inventory')
            key = (spec['entity'], spec['asset'], task['start'], task['end'], _base_filter(spec['where']))
            if key in seen:
                if seen[key] != count:
                    raise ValueError('Conflicting repeated monthly count observation')
                continue
            seen[key] = count
            observations.append({'entity': spec['entity'], 'asset': spec['asset'], 'start': task['start'],
                'end': task['end'], 'year': _year(task['start']), 'indexed_rows': count,
                'filter_signature': _base_filter(spec['where']), 'count_task_id': task['id'],
                'count_parquet_ref': row['count_parquet_ref'], 'count_raw_ref': row['count_raw_ref'],
                'observed_at_utc': cp.get('completed_at_utc', cp.get('updated_at_utc'))})
    groups = defaultdict(list)
    for observation in observations:
        groups[(observation['entity'], observation['asset'], observation['filter_signature'])].append(observation)
    for group in groups.values():
        ordered = sorted(group, key=lambda row: row['start'])
        if any(a['end'] > b['start'] for a, b in zip(ordered, ordered[1:])):
            raise ValueError('Overlapping monthly count intervals cannot be added')
    return observations, missing


def _journal_metrics(root):
    # Stream unrelated (often much larger) charts, native headers and key-batch
    # request bodies without retaining them in the forecast's Python heap.
    path = root / 'manifests/requests.jsonl'
    started, finished = {}, {}
    if path.exists():
        with path.open('rb') as stream:
            for line in stream:
                if not line.endswith(b'\n'):
                    break  # A concurrent writer may still be appending its tail.
                record = json.loads(line)
                attempt_id = record.get('attempt_id')
                if attempt_id is None:
                    continue
                if record.get('event') == 'started':
                    match = re.match(r'^raw/v2/(positionChanges|tradeActions)/year=(\d+)/', record.get('expected_raw_ref',''))
                    if match:
                        query = record.get('request',{}).get('query','')
                        size = re.search(r'\b(?:limit|first)\s*:\s*(\d+)',query)
                        started[attempt_id] = {'entity':match.group(1), 'year':int(match.group(2)),
                            'request_fingerprint':record.get('request_fingerprint'),
                            'requested_page_size':int(size.group(1)) if size else None}
                elif record.get('event') == 'finished':
                    begin = started.pop(attempt_id, None) or finished.get(attempt_id)
                    if begin is None:
                        continue
                    # Last durable finish wins, matching the earlier journal pass.
                    finished[attempt_id] = {**begin, **{key:record.get(key) for key in (
                        'request_fingerprint','raw_ref','success','response_bytes','elapsed_seconds')}}
    by_raw, requests = {}, defaultdict(list)
    for value in finished.values():
        requests[value['request_fingerprint']].append(value)
        if value.get('success'):
            by_raw[value['raw_ref']] = value
    return by_raw, requests


def _page_sample(root, task, cp, page, journal):
    raw = root / page['raw_ref']
    record = journal.get(page['raw_ref'])
    if record is None:
        envelope = json.loads(gzip.decompress(raw.read_bytes()))
        record = envelope
    query = record.get('request', {}).get('query', '')
    size = re.search(r'\blimit\s*:\s*(\d+)', query)
    size = record.get('requested_page_size') or (int(size.group(1)) if size else cp.get('page_size', task.get('page_size', 500)))
    return {'entity': task['entity'], 'year': _year(task['start']), 'asset': task['asset'],
            'sample_day': datetime.fromtimestamp(task['start'], timezone.utc).date().isoformat(),
            'rows': page['rows'], 'raw_ref': page['raw_ref'],
            'compressed_raw_bytes': raw.stat().st_size,
            'parquet_bytes': sum((root / part['path']).stat().st_size for part in _parts(page)),
            'response_body_bytes': record.get('response_bytes'),
            'elapsed_seconds': record.get('elapsed_seconds'),
            'requested_page_size': size, 'request_fingerprint': record.get('request_fingerprint')}


def _request_scenarios(samples, request_groups, entity):
    fingerprints = {row['request_fingerprint'] for row in samples if row['entity'] == entity}
    completed = []
    failures = []
    for fingerprint, attempts in request_groups.items():
        if attempts[0]['entity'] != entity:
            continue
        failures.extend(attempt for attempt in attempts if not attempt.get('success'))
        if fingerprint not in fingerprints:
            continue
        successful = [attempt for attempt in attempts if attempt.get('success')]
        if not successful:
            continue
        # Request starts are at least one second apart. Failed-attempt latency is
        # retained; provider cooldown and scheduler idle time cannot be forecast.
        elapsed = sum(max(1.0, attempt.get('elapsed_seconds', 0)) for attempt in attempts)
        completed.append({'seconds': elapsed, 'attempts': len(attempts),
                          'failed_attempts': sum(not attempt.get('success') for attempt in attempts)})
    if not completed:
        return None
    times = [value['seconds'] for value in completed]
    return {'low': min(times), 'base': sum(times) / len(times), 'high': max(times),
            'successful_logical_requests_observed': len(completed),
            'attempts_for_observed_successes': sum(value['attempts'] for value in completed),
            'failed_attempts_before_observed_successes': sum(value['failed_attempts'] for value in completed),
            'all_entity_failed_attempts_observed': len(failures),
            'failed_attempt_seconds_observed': sum(value.get('elapsed_seconds', 0) for value in failures),
            'cooldown_and_queue_idle_seconds_forecast': None,
            'is_completion_wall_clock_eta': False}


def _forecast(observation, daily, samples, request_groups):
    applicable = [value for value in daily if value['entity'] == observation['entity'] and value['asset'] == observation['asset']
                  and value['filter_signature'] == observation['filter_signature']
                  and observation['start'] <= value['start'] and value['end'] <= observation['end']]
    accepted = sum(value['accepted_rows'] for value in applicable)
    if accepted > observation['indexed_rows']:
        return {**observation, 'accepted_rows': accepted, 'remaining_rows': None,
                'forecast_status': 'count_conflict_accepted_rows_exceed_monthly_count', 'forecast': None}
    remaining = observation['indexed_rows'] - accepted
    fallback, selected = _select(samples, observation['entity'], observation['year'], observation['asset'])
    rates = _rates(selected)
    support = _sample_support(selected)
    unfinished = [value for value in applicable if value['status'] != 'complete']
    result = {**observation, 'accepted_rows': accepted, 'remaining_rows': remaining,
              'planned_daily_chunks': len(applicable), 'unfinished_daily_chunks': len(unfinished),
              'sample_stratum': fallback, 'sample_rates': rates, 'forecast': None,
              'sample_rates_usage': 'diagnostic_observed_page_overhead_not_a_budget_forecast',
              'minimum_evidence_gate': support,
              'forecast_status': 'measured_scenario' if support['supported'] else 'insufficient_representative_evidence',
              'target_year_sampled': any(value['year'] == observation['year'] for value in selected),
              'sample_includes_full_returned_page': any(value['rows'] == value['requested_page_size'] for value in selected),
              'rates_generalize_beyond_sample_not_verified': True}
    if not support['supported']:
        result['timing_observations'] = _request_scenarios(samples, request_groups, observation['entity'])
        return result
    result['sample_rates_usage'] = 'supported_scenario_rates_with_explicit_historical_fallback'
    forecasts = {}
    for field in ('compressed_raw_bytes', 'parquet_bytes', 'response_body_bytes'):
        rate = rates.get(field + '_per_row') if rates else None
        forecasts[field] = {label: math.ceil(remaining * rate[label]) for label in ('low', 'base', 'high')} if rate else ({label: 0 for label in ('low', 'base', 'high')} if remaining == 0 else None)
    sizes = rates['requested_page_sizes'] if rates else []
    if sizes:
        requested = min(sizes)
        low_data = math.ceil(remaining / max(sizes))
        high_data = math.ceil(remaining / requested) + max(0, len(unfinished) - 1) if remaining else 0
        # Observed completed-day fractional-page overhead provides the base
        # distribution assumption; otherwise only arithmetic request bounds exist.
        completed = [value for value in daily if value['entity'] == observation['entity'] and value['asset'] == observation['asset']
                     and value['status'] == 'complete' and value['accepted_rows'] > 0]
        overhead = (sum(max(0, value['nonempty_pages'] - value['accepted_rows'] / value['page_size']) for value in completed) / len(completed)) if completed else None
        base_data = min(high_data, max(low_data, math.ceil(remaining / requested + (overhead or 0) * len(unfinished)))) if overhead is not None else None
        requests = {'low': low_data + len(unfinished),
                    'base': base_data + len(unfinished) if base_data is not None else None,
                    'high': high_data + len(unfinished),
                    'terminal_empty_page_requests': len(unfinished), 'minimum_observed_page_size': requested,
                    'base_fragmentation_overhead_per_day': overhead,
                    'base_completed_days_observed': len(completed),
                    'bound_is_valid_if_future_page_size_not_smaller_than_observed': True}
    elif not remaining:
        requests = {label: len(unfinished) for label in ('low', 'base', 'high')}
    else:
        requests = None
    forecasts['logical_requests'] = requests
    timing = _request_scenarios(samples, request_groups, observation['entity'])
    forecasts['active_request_seconds'] = ({label: requests[label] * timing[label] if requests[label] is not None else None
                                          for label in ('low', 'base', 'high')} if requests and timing else None)
    result.update(forecast=forecasts, timing_observations=timing,
                  forecast_excludes_empty_page_bytes=True,
                  known_empty_page_bytes_model_status='add_measured_terminal_overhead_below')
    # Empty terminals cost bytes even for genuinely empty dates. Use same-entity
    # measured empty pages without dividing zero rows into byte rates.
    empty = [value for value in samples if value['entity'] == observation['entity'] and value['rows'] == 0]
    if empty:
        for field in ('compressed_raw_bytes', 'response_body_bytes'):
            values = [value[field] for value in empty if value.get(field) is not None]
            if values and forecasts[field] is not None:
                rate = {'low': min(values), 'base': sum(values) / len(values), 'high': max(values)}
                for label in ('low', 'base', 'high'):
                    forecasts[field][label] += math.ceil(len(unfinished) * rate[label])
        result['forecast_excludes_empty_page_bytes'] = False
        result['known_empty_page_bytes_model_status'] = 'same_entity_observed_terminal_page_overhead_added'
    return result


def _aggregate(rows, missing, lo, hi):
    included = [row for row in rows if lo <= row['start'] and row['end'] <= hi]
    crossing = [row for row in rows if row['start'] < hi and row['end'] > lo and row not in included]
    absent = [row for row in missing if row['start'] < hi and row['end'] > lo]
    result = {'start': lo, 'end_exclusive': hi, 'contained_count_strata': len(included),
              'missing_count_strata': len(absent), 'boundary_crossing_count_strata': len(crossing),
              'known_counted_rows_in_fully_contained_strata': sum(row['indexed_rows'] for row in included),
              'known_accepted_rows_in_fully_contained_strata': sum(row['accepted_rows'] for row in included),
              'known_remaining_rows_in_fully_contained_strata': sum(row['remaining_rows'] for row in included) if all(row.get('remaining_rows') is not None for row in included) else None,
              'exact_scope_row_total': bool(included) and not absent and not crossing,
              'boundary_intervals_require_daily_counts_not_proportional_allocation': [
                  {key: row[key] for key in ('entity', 'asset', 'start', 'end')} for row in crossing],
              'forecast_for_fully_contained_observed_strata': {},
              'supported_component_subtotals_not_full_scope': {}}
    for metric in ('compressed_raw_bytes', 'parquet_bytes', 'response_body_bytes', 'logical_requests', 'active_request_seconds'):
        scenario = {}
        for label in ('low', 'base', 'high'):
            values = [(row.get('forecast') or {}).get(metric) for row in included]
            scenario[label] = sum(value[label] for value in values) if values and all(value is not None and value.get(label) is not None for value in values) else None
        result['forecast_for_fully_contained_observed_strata'][metric] = scenario
        components = {}
        for label in ('low', 'base', 'high'):
            supported = [(row, (row.get('forecast') or {}).get(metric)) for row in included]
            supported = [(row, value[label]) for row, value in supported if value is not None and value.get(label) is not None]
            components[label] = {'subtotal': sum(value for _, value in supported) if supported else None,
                'supported_count_strata': len(supported), 'unsupported_count_strata': len(included) - len(supported),
                'entities': sorted({row['entity'] for row, _ in supported}),
                'is_full_scope_total': False}
        result['supported_component_subtotals_not_full_scope'][metric] = components
    result['forecast_covers_entire_scope'] = result['exact_scope_row_total'] and all(
        value['base'] is not None for value in result['forecast_for_fully_contained_observed_strata'].values())
    return result


def estimate(store, tasks):
    """Read committed evidence once, then save JSON/Markdown through the Store guard."""
    root = Path(store.root)
    task_map = {}
    for task in tasks:
        if task['id'] in task_map and task_map[task['id']] != task:
            raise ValueError('Conflicting task IDs in forecast input')
        task_map[task['id']] = task
    tasks = list(task_map.values())
    checkpoints = {}
    by_raw, request_groups = _journal_metrics(root)
    daily, candidates, totals = [], defaultdict(list), defaultdict(int)
    seen_raw, seen_parquet = set(), set()
    for task in tasks:
        cp = read_json(root / 'checkpoints/chunks' / (digest(task['id'].encode()) + '.json'), {})
        if task.get('source_module') == 'gmx_local_counts':
            checkpoints[task['id']] = cp
        primary = task.get('protocol') == 'v2' and task.get('entity') in ENTITIES and task.get('scope', '').startswith('decision_market_')
        group = 'v2_primary_activity' if primary else 'shared_inputs' if task.get('protocol') == 'shared' or task.get('scope', '').startswith('shared_') else 'other_acquisition'
        for page in cp.get('pages', []):
            if page['raw_ref'] not in seen_raw:
                totals[group + '_committed_compressed_raw_bytes'] += (root / page['raw_ref']).stat().st_size
                seen_raw.add(page['raw_ref'])
            for part in _parts(page):
                if part['path'] not in seen_parquet:
                    totals[group + '_committed_parquet_bytes'] += (root / part['path']).stat().st_size
                    seen_parquet.add(part['path'])
            if primary:
                candidates[(task['entity'], _year(task['start']), task['asset'])].append((task, {'page_size':cp.get('page_size',task.get('page_size',500))}, page))
        if primary:
            count = sum(page['rows'] for page in cp.get('pages', []))
            if count != cp.get('rows', 0):
                raise ValueError('Accepted checkpoint count differs from page row sum')
            daily.append({'entity': task['entity'], 'asset': task['asset'], 'start': task['start'], 'end': task['end'],
                'filter_signature': _base_filter(task['where']), 'task_id': task['id'], 'accepted_rows': count,
                'status': cp.get('status', 'pending'), 'page_size': cp.get('page_size', task.get('page_size', 500)),
                'nonempty_pages': sum(page['rows'] > 0 for page in cp.get('pages', []))})
    groups = defaultdict(list)
    for row in daily:
        groups[(row['entity'], row['asset'], row['filter_signature'])].append(row)
    for group in groups.values():
        group.sort(key=lambda row: row['start'])
        if any(a['end'] > b['start'] for a, b in zip(group, group[1:])):
            raise ValueError('Overlapping primary activity tasks would double count accepted rows')
    samples = []
    for group in candidates.values():
        # Bounded deterministic sampling prevents a forecast from decompressing
        # every historical page when the acquisition eventually reaches millions.
        indexes = sorted({round(i * (len(group) - 1) / min(63, len(group) - 1)) for i in range(min(64, len(group)))}) if len(group) > 1 else [0]
        samples.extend(_page_sample(root, *group[index], by_raw) for index in indexes)
    observations, missing = _read_counts(root, tasks, checkpoints)
    rows = [_forecast(observation, daily, samples, request_groups) for observation in observations]
    start, end, followup = (_epoch(store.config[key]) for key in ('study_start_utc', 'study_end_exclusive_utc', 'followup_end_exclusive_utc'))
    trailing = end - 365 * 86400
    report = {'generated_at_utc': utcnow(), 'estimate_version': 3,
        'status': 'measured_partial_scope_forecast' if observations else 'awaiting_monthly_count_observations',
        'scope': 'V2_BTC_ETH_decision_market_positionChanges_and_tradeActions_only',
        'counts_are_unique_accounts': False, 'chain_completeness_verified': False,
        'full_dataset_storage_bytes_estimate': None, 'full_dataset_completion_eta': None,
        'monthly_count_observations': len(observations), 'monthly_count_observations_missing': len(missing),
        'count_inventory_present': any(task.get('source_module') == 'gmx_local_counts' for task in tasks),
        'missing_counts': missing, 'monthly_strata': rows, 'observed_storage': dict(totals),
        'sampled_committed_pages': len(samples), 'sampled_nonempty_pages': sum(row['rows'] > 0 for row in samples),
        'sampled_accepted_rows': sum(row['rows'] for row in samples),
        'sample_selection': 'up_to_64_evenly_spaced_committed_pages_per_entity_year_asset',
        'required_entity_evidence': {entity: _sample_support([value for value in samples if value['entity'] == entity]) for entity in ENTITIES},
        'sample_strata': [{'entity': entity, 'year': year, 'asset': asset,
                          'nonempty_pages': sum(value['rows'] > 0 for value in samples if (value['entity'], value['year'], value['asset']) == (entity, year, asset)),
                          'accepted_sample_rows': sum(value['rows'] for value in samples if (value['entity'], value['year'], value['asset']) == (entity, year, asset)),
                          'rates': _rates([value for value in samples if (value['entity'], value['year'], value['asset']) == (entity, year, asset)])}
                         for entity, year, asset in sorted(candidates)],
        'scopes': {name: _aggregate(rows, missing, lo, hi) for name, lo, hi in (
            ('full_primary_inventory_with_followup', start, followup), ('study', start, end),
            ('trailing_365_day_study_window', trailing, end), ('followup', end, followup))},
        'unknown_additional_storage_and_time': ['all_V1_sources', 'V2_related_orders_fees_swaps_claims',
            'selected_and_discovered_account_full_portfolios_and_cash', 'shared_native_oracle_and_chart_history',
            'historical_rules_and_deployment_regimes', 'headers_receipts_and_transactions',
            'derived_tables_features_indexes_and_temporary_spill'],
        'limitations': [
            'Budget scenarios are suppressed until their same-entity sample has 1000 rows, two distinct UTC days and at least one full returned page.',
            'Suppressed page rates remain diagnostic only; mixed supported/unsupported totals remain unknown with separate supported subtotals.',
            'Low/base/high use observed page byte rates and request latencies; they are scenarios, not confidence intervals.',
            'Missing monthly counts and boundary-crossing months are not extrapolated by calendar duration.',
            'Byte rates fall back within the same entity only; tiny early pages may inflate observed high costs.',
            'Shared inputs are counted once in observed storage and are reusable across study/trailing-year windows.',
            'Request forecasts include one explicit empty terminal page per unfinished daily primary chunk.',
            'Active request seconds exclude unknown future throttling, cooldowns, queue competition and local processing.',
            'Failures without a successful sampled counterpart are reported but cannot yield a calibrated completion forecast.',
            'Source counts and committed pages are an offline snapshot and may have different retrieval times.',
            'Raw/error evidence, manifests, environments and reference handoff are outside committed-page storage totals.',
            'A full dataset forecast remains unknown even when the two primary activity entities have complete monthly counts.',
        ]}
    markdown = _markdown(report)
    store.save('reports/v2-activity-estimate.json', report)
    store.write_bytes('reports/v2-activity-estimate.md', markdown.encode())
    return report


def _markdown(report):
    lines = ['# V2 primary activity estimate', '',
        'This forecast covers BTC/ETH decision-market position changes and trade actions. Total dataset size and completion time remain unknown.', '',
        f"Observed monthly count strata: {report['monthly_count_observations']}; missing: {report['monthly_count_observations_missing']}. "
        f"Byte-rate sample: {report['sampled_nonempty_pages']} nonempty committed pages, {report['sampled_accepted_rows']:,} sampled records.", '',
        '| Scope | Fully contained indexed records | Accepted records within those counts | Exact scope total? |',
        '|---|---:|---:|---|']
    for name, scope in report['scopes'].items():
        lines.append(f"| {name} | {scope['known_counted_rows_in_fully_contained_strata']:,} | {scope['known_accepted_rows_in_fully_contained_strata']:,} | {'yes' if scope['exact_scope_row_total'] else 'no'} |")
    forecast = report['scopes']['full_primary_inventory_with_followup']['forecast_for_fully_contained_observed_strata']
    lines.extend(['', 'Budget scenarios require at least 1,000 sampled rows, two distinct UTC days and one full returned page for each entity. Until then, observed byte rates are diagnostic only. Missing historical years remain an explicit fallback even after this minimum is met.', '', 'Remaining work in the fully contained observed count strata:', '', '| Metric | Low | Base | High |', '|---|---:|---:|---:|'])
    for metric, values in forecast.items():
        cells = ['unknown' if values[label] is None else f'{values[label]:,.0f}' for label in ('low', 'base', 'high')]
        lines.append('| ' + metric + ' | ' + ' | '.join(cells) + ' |')
    subtotals = report['scopes']['full_primary_inventory_with_followup']['supported_component_subtotals_not_full_scope']
    lines.extend(['', 'Supported component subtotals (excluded components keep the full total unknown):', '', '| Metric | Supported base subtotal | Included entities | Unsupported strata |', '|---|---:|---|---:|'])
    for metric, values in subtotals.items():
        base = values['base']
        subtotal = 'unknown' if base['subtotal'] is None else f"{base['subtotal']:,.0f}"
        lines.append(f"| {metric} | {subtotal} | {', '.join(base['entities']) or 'none'} | {base['unsupported_count_strata']} |")
    lines.extend(['', 'These scenarios exclude account expansion, related records, V1, shared oracle/chart history, rules, receipts and derived research tables. Active request seconds are not a wall-clock completion estimate.', '',
                  'Shared inputs are reusable across study and trailing-year research. The trailing window is exactly 365 days ending at the fixed study end. Monthly counts crossing either boundary remain unallocated until finer count evidence exists.', '',
                  'Full per-month count provenance, fallback strata, measured page rates, retry observations and limitations are retained in the JSON report.', ''])
    return '\n'.join(lines)
