#!/usr/bin/env python3
"""Read-only service workload audit; no transport, Store or acquisition writes.

Request windows use retained attempt timestamps. Time outside measured request
intervals is unclassified (pacing, cooldown, local work, stopped process, etc.).
It is never labelled measured idle time. Counts across entity types are not a
trade population or a valid basis for a whole-dataset completion forecast.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics

from gmx_local_queue import priority

DONE = {'complete', 'available_response_collected', 'available_evidence_reused'}
PRIMARY = {'positionChanges', 'tradeActions'}


def read_json(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def journal(path):
    if not path.exists():
        return [], False
    body = path.read_bytes()
    partial = bool(body and not body.endswith(b'\n'))
    lines = body.splitlines()
    if partial:
        lines = lines[:-1]
    return [json.loads(line) for line in lines if line.strip()], partial


def timestamp(value):
    if value is None:
        return None
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def identity_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def snapshot(root):
    tasks = read_json(root / 'checkpoints/inventory.json', [])
    related, partial = journal(root / 'manifests/related-tasks.jsonl')
    tasks = {task['id']: task for task in tasks + related}
    checkpoints = {}
    for key in tasks:
        path = root / ('checkpoints/chunks/' + hashlib.sha256(key.encode()).hexdigest() + '.json')
        checkpoints[key] = read_json(path, {})
    return tasks, checkpoints, partial


def request_kind(start):
    relative = Path(start.get('expected_raw_ref', 'unknown'))
    parts = relative.parts
    protocol, entity = (parts[1], parts[2]) if len(parts) >= 3 and parts[0] == 'raw' else ('unknown', 'unknown')
    payload = start.get('request')
    query = payload.get('query', '') if isinstance(payload, dict) else ''
    mode = 'connection' if re.search(r'\bpage\s*:', query) else 'list' if re.search(r'\brows\s*:', query) else 'other'
    limit = re.search(r'(?:limit|first)\s*:\s*(\d+)', query)
    return protocol, entity, mode, int(limit.group(1)) if limit else None


def merged_seconds(intervals, lo, hi):
    merged = []
    for a, b in sorted((max(a, lo), min(b, hi)) for a, b in intervals if a < hi and b > lo):
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return sum(b - a for a, b in merged)


def request_windows(records, now, services, windows=(1800, 3600)):
    starts = {row['attempt_id']: row for row in records if row.get('event') == 'started' and 'attempt_id' in row}
    finishes = {row['attempt_id']: row for row in records if row.get('event') == 'finished' and 'attempt_id' in row}
    attempts, unmatched = [], []
    for key, start in starts.items():
        began = timestamp(start.get('started_at_utc'))
        if began is None:
            continue
        protocol, entity, mode, size = request_kind(start)
        common = {'service': start.get('service', 'unknown'), 'protocol': protocol, 'entity': entity,
                  'mode': mode, 'requested_limit': size, 'began': began, 'fingerprint': start.get('request_fingerprint'),
                  'expected_raw_ref': start.get('expected_raw_ref')}
        finish = finishes.get(key)
        if finish is None:
            unmatched.append({**common, 'attempt_id': key})
            continue
        elapsed = finish.get('elapsed_seconds')
        if not isinstance(elapsed, (int, float)) or isinstance(elapsed, bool) or elapsed < 0:
            continue
        attempts.append({**common, **finish, 'elapsed_seconds': elapsed, 'ended': began + elapsed})
    result = {}
    for seconds in windows:
        lo = now - seconds
        groups = []
        for service in sorted(services | {row['service'] for row in attempts}):
            all_service = [row for row in attempts if row['service'] == service]
            finished = [row for row in all_service if lo <= row['ended'] <= now]
            occupied = merged_seconds([(row['began'], row['ended']) for row in all_service], lo, now)
            times = sorted(row['elapsed_seconds'] for row in finished)
            groups.append({'service': service, 'window_seconds': seconds, 'window_start_utc': iso(lo),
                'started_attempts': sum(row.get('service') == service and lo <= timestamp(row['started_at_utc']) <= now
                                        for row in starts.values() if row.get('started_at_utc')),
                'finished_attempts': len(finished), 'successful_responses': sum(bool(row.get('success')) for row in finished),
                'failed_responses': sum(not row.get('success') for row in finished),
                'success_fraction_of_finished': sum(bool(row.get('success')) for row in finished) / len(finished) if finished else None,
                'successful_responses_per_wall_hour': sum(bool(row.get('success')) for row in finished) * 3600 / seconds,
                'request_elapsed_seconds_median': statistics.median(times) if times else None,
                'request_elapsed_seconds_p90': times[math.floor(.9 * (len(times) - 1))] if times else None,
                'measured_request_interval_seconds': occupied,
                'unclassified_wall_seconds': seconds - occupied,
                'measured_historical_cooldown_seconds': None, 'measured_idle_seconds': None,
                'unfinished_attempts_started_in_window': sum(row['service'] == service and lo <= row['began'] <= now for row in unmatched)})
        entities = []
        for key in sorted({(row['service'], row['protocol'], row['entity'], row['mode']) for row in attempts if lo <= row['ended'] <= now}):
            rows = [row for row in attempts if (row['service'], row['protocol'], row['entity'], row['mode']) == key and lo <= row['ended'] <= now]
            entities.append({'service': key[0], 'protocol': key[1], 'entity': key[2], 'request_mode': key[3],
                             'successes': sum(bool(row.get('success')) for row in rows),
                             'failures': sum(not row.get('success') for row in rows),
                             'elapsed_seconds': sum(row['elapsed_seconds'] for row in rows),
                             'request_limits': sorted({row['requested_limit'] for row in rows if row['requested_limit'] is not None})})
        result[str(seconds)] = {'services': groups, 'entities': entities}
    return result, attempts, unmatched


def primary_bounds(estimate, tasks, checkpoints, caps, configured_rate):
    """Conservative bound: subtract every accepted same-entity occurrence.

    This can understate remaining primary rows when account queries overlap or
    include other markets. It cannot overclaim completed primary extraction.
    No terminal-page overhead is added to this data-page-only lower bound.
    """
    strata = estimate.get('monthly_strata', [])
    selected, conflict = {}, False
    for row in strata:
        if row.get('entity') not in PRIMARY:
            continue
        key = (row['entity'], row.get('asset'), row.get('start'), row.get('end'), row.get('filter_signature'))
        value = row.get('indexed_rows')
        if type(value) is not int or value < 0:
            continue
        if key in selected and selected[key] != value:
            conflict = True
        selected[key] = value
    if (conflict or not selected or estimate.get('missing_counts') or estimate.get('monthly_count_observations_missing', 0)
            or {key[0] for key in selected} != PRIMARY):
        return {'status': 'unknown_missing_or_conflicting_count_inventory', 'entities': [], 'full_job_eta_seconds': None}
    by_entity = []
    for entity in sorted(PRIMARY):
        indexed = sum(value for key, value in selected.items() if key[0] == entity)
        matching = [(task, checkpoints[task['id']]) for task in tasks.values() if task.get('protocol') == 'v2' and task['entity'] == entity]
        accepted = sum(cp.get('rows', 0) for _, cp in matching)
        limits = []
        for task, cp in matching:
            cap_key = identity_hash({key: task.get(key) for key in ('url', 'entity', 'fields', 'dialect')})
            values = [task.get('page_size', 500), cp.get('page_size', 500), caps.get(cap_key, 500)]
            if any(type(value) is not int or not 1 <= value <= 500 for value in values):
                raise ValueError('Effective page capacities must be integer bounds from 1 through 500')
            limits.append(min(values))
        max_limit = max(limits) if limits else None
        remaining = max(0, indexed - accepted)
        pages = math.ceil(remaining / max_limit) if max_limit else None
        by_entity.append({'entity': entity, 'counted_primary_rows': indexed, 'all_scope_accepted_row_occurrences': accepted,
                          'remaining_primary_rows_lower_bound': remaining, 'maximum_effective_requested_page_limit': max_limit,
                          'remaining_data_requests_lower_bound': pages,
                          'pacing_seconds_lower_bound': pages / configured_rate if pages is not None else None})
    return {'status': 'count_defined_component_lower_bound_only', 'count_snapshot_utc': estimate.get('generated_at_utc'),
            'distinct_count_strata': len(selected), 'entities': by_entity,
            'shared_service': 'gmx-squid', 'remaining_data_requests_lower_bound': sum(row['remaining_data_requests_lower_bound'] for row in by_entity) if all(row['remaining_data_requests_lower_bound'] is not None for row in by_entity) else None,
            'full_job_eta_seconds': None,
            'qualification': 'Logical data-page equivalents under current page limits, not guaranteed new network requests. The pacing figure assumes uncached requests at the current rate. Subtracting overlapping/nonprimary occurrences is conservative. Excludes terminal requests, retries, account/relationship/state work and all other services. Do not add overlapping queue task scenarios.'}


def report(data_root, *, now=None):
    root = Path(data_root).resolve()
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    tasks, checkpoints, partial_tasks = snapshot(root)
    records, partial_requests = journal(root / 'manifests/requests.jsonl')
    config = read_json(root / 'config.json', {})
    progress = read_json(root / 'reports/progress.json', {})
    cooldowns = read_json(root / 'checkpoints/services.json', {})
    current = read_json(root / 'reports/current-task.json', {})
    service_rows = defaultdict(Counter)
    entity_rows = defaultdict(Counter)
    primary_last_response = {}
    queue_examples = defaultdict(list)
    connection_candidates = defaultdict(list)
    raw_pages = defaultdict(list)
    for key, task in tasks.items():
        cp = checkpoints[key]
        status = cp.get('status', 'pending')
        service = task.get('service', 'unknown')
        row = service_rows[service]
        row['planned_tasks'] += 1
        row['status_' + status] += 1
        row['accepted_row_occurrences'] += cp.get('rows', 0)
        row['committed_pages'] += len(cp.get('pages', []))
        entry = entity_rows[(service, task.get('protocol'), task.get('entity'))]
        entry['status_' + status] += 1
        entry['accepted_row_occurrences'] += cp.get('rows', 0)
        entry['committed_pages'] += len(cp.get('pages', []))
        if status not in DONE:
            row['outstanding_tasks_including_failed'] += 1
            if status != 'validation_failed':
                tier = 'tier0' if priority(task) <= 2 else 'tier1' if priority(task) < 20 else 'bulk'
                row[tier + '_outstanding_tasks'] += 1
                entry[tier + '_outstanding_tasks'] += 1
                if len(queue_examples[(service, tier)]) < 8:
                    queue_examples[(service, tier)].append({'task_id': key, 'entity': task['entity'], 'scope': task.get('scope'), 'declared_priority': task.get('priority'), 'effective_priority_from_current_code': priority(task)})
                if str(task.get('scope') or '').startswith('cohort_full_history') and priority(task) < 20:
                    row['legacy_high_priority_full_account_history_tasks'] += 1
                if task.get('source_module') == 'gmx_local_v2_accounting':
                    row['additional_accounting_outstanding_tasks'] += 1
                    row['additional_accounting_high_priority_tasks'] += priority(task) < 20
            if task.get('dialect') == 'squid' and not task.get('time_field') and cp.get('pages') and cp.get('count_before') is not None and cp.get('rows') == cp.get('count_before'):
                connection_candidates[task['entity']].append({'task_id': key, 'accepted_rows': cp['rows'], 'status': status,
                                                             'last_committed_page_rows': cp['pages'][-1]['rows'], 'error': cp.get('error')})
        for index, page in enumerate(cp.get('pages', [])):
            raw_pages[page['raw_ref']].append({'service': service, 'protocol': task.get('protocol'), 'entity': task['entity'],
                                             'task_id': key, 'page_index': index, 'rows': page['rows'],
                                             'is_terminal_empty_page': page['rows'] == 0 and bool(cp.get('terminal_empty_page'))})
    windows, attempts, unmatched = request_windows(records, now, set(service_rows))
    successful_by_raw = {row['raw_ref']: row for row in attempts if row.get('success')}
    for seconds, window in windows.items():
        lo = now - int(seconds)
        recent_pages = [page for raw, pages in raw_pages.items() if raw in successful_by_raw and lo <= successful_by_raw[raw]['ended'] <= now for page in pages]
        for row in window['services']:
            pages = [page for page in recent_pages if page['service'] == row['service']]
            row['committed_page_occurrences_with_response_in_window'] = len(pages)
            row['accepted_row_occurrences_with_response_in_window'] = sum(page['rows'] for page in pages)
            row['empty_terminal_page_occurrences_with_response_in_window'] = sum(page['is_terminal_empty_page'] for page in pages)
            row['queries_completed_in_window'] = sum(task.get('service') == row['service'] and lo <= timestamp(cp['completed_at_utc']) <= now for key, cp in checkpoints.items() if cp.get('completed_at_utc') for task in [tasks[key]])
    for entity in PRIMARY:
        retained = [successful_by_raw[raw]['ended'] for raw, pages in raw_pages.items() if raw in successful_by_raw and any(page['protocol'] == 'v2' and page['entity'] == entity for page in pages)]
        primary_last_response[entity] = {'last_retained_page_response_utc': iso(max(retained)) if retained else None,
                                       'seconds_since_last_retained_page_response': max(0, now - max(retained)) if retained else None}
    rate = config.get('initial_requests_per_second_per_service', 1)
    if not isinstance(rate, (int, float)) or isinstance(rate, bool) or rate <= 0:
        raise ValueError('Invalid configured service request pacing')
    services = []
    active = current.get('active_service_tasks', progress.get('active_service_tasks', {}))
    for service, values in sorted(service_rows.items()):
        deadline = cooldowns.get(service, 0)
        services.append({'service': service, **dict(values), 'current_active_task_snapshot': active.get(service),
                         'current_cooldown_until_utc': iso(deadline) if deadline > now else None,
                         'current_cooldown_remaining_seconds': max(0, deadline - now),
                         'one_request_per_outstanding_task_pacing_seconds': values['outstanding_tasks_including_failed'] / rate,
                         'task_bound_qualification': 'Scenario assuming one uncached request per unresolved query, not a proven network lower bound. Cache reuse, supersession or batching can reduce it; extra pages add work; failed/unavailable queries may remain unresolved.'})
    historical_modes = []
    for entity in ('orders', 'positionFeesEntities', 'swapInfos', 'swapFeesInfos', 'multichainFundingReceiveEvents'):
        for mode in ('list', 'connection'):
            rows = [row for row in attempts if row['protocol'] == 'v2' and row['entity'] == entity and row['mode'] == mode]
            if not rows:
                continue
            successful = [row for row in rows if row.get('success')]
            historical_modes.append({'entity': entity, 'mode': mode, 'successes': len(successful), 'failures': len(rows) - len(successful),
                'successful_elapsed_median': statistics.median(row['elapsed_seconds'] for row in successful) if successful else None,
                'successful_requested_limits': sorted({row['requested_limit'] for row in successful if row['requested_limit'] is not None}),
                'failed_elapsed_seconds': sum(row['elapsed_seconds'] for row in rows if not row.get('success'))})
    bounds = primary_bounds(read_json(root / 'reports/v2-activity-estimate.json', {}), tasks, checkpoints,
                            read_json(root / 'checkpoints/entity-page-caps.json', {}), rate)
    result = {'snapshot_utc': iso(now), 'data_root': str(root), 'progress_snapshot_utc': progress.get('updated_at_utc'),
            'current_task_snapshot_utc': current.get('updated_at_utc'), 'request_windows': windows, 'services': services,
            'by_entity': [{'service': key[0], 'protocol': key[1], 'entity': key[2], **dict(value)} for key, value in sorted(entity_rows.items())],
            'primary_last_committed_page_response': primary_last_response, 'primary_remaining_lower_bounds': bounds,
            'terminal_connection_revalidation_candidates': {entity: {'tasks': len(rows), 'examples': rows[:8]} for entity, rows in sorted(connection_candidates.items())},
            'retained_relationship_request_modes': historical_modes,
            'queue_examples': [{'service': key[0], 'tier': key[1], 'examples': value} for key, value in sorted(queue_examples.items())],
            'queue_code_sha256': hashlib.sha256(Path(__file__).with_name('gmx_local_queue.py').read_bytes()).hexdigest(),
            'live_process_loaded_code_version_verified': False,
            'partial_task_journal_tail_ignored': partial_tasks, 'partial_request_journal_tail_ignored': partial_requests,
            'unmatched_attempts_total': len(unmatched), 'full_job_eta_seconds': None,
            'planning_category': 'conditional source workload only; full acquisition and reconstruction duration is uncalibrated',
            'uncalibrated_work': ['V1 request/feed histories and all deployment regimes', 'V1/V2 full recovered-account populations',
                'native account/market/virtual-inventory accounting and action-block supplements', 'complete custody/refunds/starting balances and historical rule reconstruction',
                'targeted transaction/receipt recovery not yet quantitatively sampled', 'remaining oracle/header/rate/candle source gaps'],
            'limitations': ['Only local snapshots are read; active acquisition can advance between reads.',
                'Successful responses are not completed queries or fully reconstructed records.',
                'Page-window attribution uses response completion time, not an unavailable exact commit timestamp; cache reuse can be older.',
                'Historical cooldown/idle duration is not recorded, so only current deadlines and unclassified wall time are reported.',
                'Current queue-code priorities may differ from the already running process until rollout.',
                'Do not divide mixed entity rows by throughput or add overlapping task/data-page bounds.',
                'Some native chart/history routes remain source-limited; queue completion would not certify all requested coverage.']}
    result['conditional_backlog_illustration'] = conditional_backlog(result)
    return result


def conditional_backlog(result):
    """A declared one-response-per-query scenario, never a completion forecast.

    Terminal failures and superseded parents remain visible separately. They
    cannot be treated as runnable requests or counted again with split children.
    A service without observed successful throughput has no timed projection.
    """
    window = result.get('request_windows', {}).get('3600', {})
    rates = {row['service']: row for row in window.get('services', [])}
    rows = []
    for queue in result['services']:
        service = queue['service']
        pending = sum(queue.get('status_' + state, 0) for state in ('pending', 'active', 'deferred'))
        terminal = sum(queue.get('status_' + state, 0) for state in ('validation_failed', 'source_limited'))
        superseded = queue.get('status_superseded_by_split', 0)
        unknown = queue.get('outstanding_tasks_including_failed', 0) - pending - terminal - superseded
        if any(type(value) is not int or value < 0 for value in (pending, terminal, superseded, unknown)):
            raise ValueError('Inconsistent outstanding task status counts')
        observed = rates.get(service, {})
        rate = observed.get('successful_responses_per_wall_hour')
        valid_rate = (isinstance(rate, (float, int)) and not isinstance(rate, bool)
                      and math.isfinite(rate) and rate > 0)
        days = pending / rate / 24 if pending and valid_rate else 0.0 if not pending else None
        rows.append({'service': service, 'pending_active_or_deferred_queries': pending,
            'terminal_unresolved_queries': terminal, 'superseded_parent_queries_excluded': superseded,
            'unclassified_outstanding_queries': unknown,
            'successful_responses_per_wall_hour': rate if valid_rate else None,
            'observed_window_start_utc': observed.get('window_start_utc'),
            'observed_window_seconds': observed.get('window_seconds'),
            'conditional_days_for_pending_queries': days,
            'status': 'no_pending_queries' if not pending else 'conditional_projection' if valid_rate
                      else 'unknown_no_observed_successful_throughput'})
    return {'snapshot_utc': result['snapshot_utc'], 'services': rows, 'services_run_in_parallel': True,
        'assumption': 'Each pending, active or deferred query needs exactly one fresh successful response at the last observed hour rate.',
        'qualification': 'Neither a lower nor upper bound: reuse or batching may reduce requests; pagination, retries and new discovery may increase them. Deferred work may require a new run or recovery. Unavailable sources and reconstruction have no calibrated duration.',
        'full_job_eta_seconds': None, 'recovery_guaranteed': False}


def markdown(result):
    scenario = result.get('conditional_backlog_illustration') or conditional_backlog(result)
    lines = ['# GMX workload and service constraints', '', 'Read-only snapshot: ' + result['snapshot_utc'] + '.', '',
             'No reliable total completion date is established. The earlier one-week working allowance is superseded by the explicit conditional workload below.', '',
             '| Service | Outstanding queries | High-priority tier | Bulk | Current cooldown seconds |',
             '|---|---:|---:|---:|---:|']
    for row in result['services']:
        lines.append(f"| {row['service']} | {row.get('outstanding_tasks_including_failed', 0):,} | {row.get('tier1_outstanding_tasks', 0):,} | {row.get('bulk_outstanding_tasks', 0):,} | {row['current_cooldown_remaining_seconds']:.1f} |")
    lines += ['', '## Conditional request workload', '', scenario['assumption'], '',
              '| Service | Pending / active / deferred queries | Terminal unresolved | Superseded parents excluded | Conditional days |',
              '|---|---:|---:|---:|---:|']
    for row in scenario['services']:
        days = row['conditional_days_for_pending_queries']
        label = f'{days:.2f}' if days is not None else 'Unknown: no measured successful throughput'
        lines.append(f"| {row['service']} | {row['pending_active_or_deferred_queries']:,} | {row['terminal_unresolved_queries']:,} | {row['superseded_parent_queries_excluded']:,} | {label} |")
    lines += ['', 'Services run in parallel; do not add these durations together. ' + scenario['qualification'], '']
    for seconds, window in result['request_windows'].items():
        lines += ['', f"## Last {int(seconds) // 60} minutes", '',
                  '| Service | Successful / failed responses | Committed pages with response in window | Request interval seconds | Unclassified seconds |',
                  '|---|---:|---:|---:|---:|']
        for row in window['services']:
            lines.append(f"| {row['service']} | {row['successful_responses']:,} / {row['failed_responses']:,} | {row['committed_page_occurrences_with_response_in_window']:,} | {row['measured_request_interval_seconds']:.1f} | {row['unclassified_wall_seconds']:.1f} |")
    lines += ['', 'Unclassified time includes pacing, cooldown, local work and stopped intervals. The journal does not support an exact historical idle/cooldown decomposition.', '',
              '## Primary history and scheduling', '',
              'Latest retained primary-page responses: `' + json.dumps(result['primary_last_committed_page_response'], sort_keys=True) + '`.', '',
              'Count-defined lower bounds: `' + json.dumps(result['primary_remaining_lower_bounds'], sort_keys=True) + '`.', '',
              'The current queue code places most additional accounting history into bulk and alternates accounting versus ordinary bulk within each service. The snapshot contains ' + str(sum(row.get('legacy_high_priority_full_account_history_tasks', 0) for row in result['services'])) + ' outstanding legacy full-account tasks still assigned high-tier priority. High-tier relationship tasks can also postpone dated primary bulk while they remain active or new higher-tier work arrives. Current disk code is not proof of the version loaded by the running process.', '',
              'High-tier outstanding entities: `' + json.dumps([{'service': row['service'], 'entity': row['entity'], 'tasks': row.get('tier1_outstanding_tasks', 0)} for row in result['by_entity'] if row.get('tier1_outstanding_tasks')], sort_keys=True) + '`.', '',
              '## Relationship query evidence', '',
              'Retained list/connection comparisons: `' + json.dumps(result['retained_relationship_request_modes'], sort_keys=True) + '`.', '',
              'Incomplete queries whose accepted rows already equal their initial count: `' + json.dumps(result['terminal_connection_revalidation_candidates'], sort_keys=True) + '`.', '',
              'These are candidates for source-validated connection terminal witnesses, not permission to declare completion from a count alone. Revalidation must retain the original filter/count, compare node IDs against the accepted final page and require hasNextPage=false. Related fee/swap rows are not bounded by the number of order keys. No source calls were made by this audit.', '',
              '## Work with no calibrated full-population request model', '']
    lines += ['- ' + text for text in result['uncalibrated_work']]
    lines += ['', '## Limits', ''] + ['- ' + text for text in result['limitations']]
    return '\n'.join(lines) + '\n'


def write_report(result, output_dir):
    destination = Path(output_dir).resolve()
    if destination.is_relative_to(Path(result['data_root']).resolve()):
        raise ValueError('Workload audit outputs must be outside the acquisition destination')
    destination.mkdir(parents=True, exist_ok=True)
    for name, body in [('workload-review.json', json.dumps(result, indent=2, sort_keys=True) + '\n'), ('workload-review.md', markdown(result))]:
        path = destination / name
        temporary = path.with_suffix(path.suffix + '.tmp')
        temporary.write_text(body)
        os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    result = report(args.data_root)
    write_report(result, args.output_dir)
    print(json.dumps({'snapshot_utc': result['snapshot_utc'], 'services': result['services'],
                      'primary_last_committed_page_response': result['primary_last_committed_page_response'],
                      'primary_remaining_lower_bounds': result['primary_remaining_lower_bounds']}, indent=2))


if __name__ == '__main__':
    main()
