#!/usr/bin/env python3
"""Collect, resume and inspect the fixed local GMX historical inventory."""
from __future__ import annotations

import argparse
from collections import Counter, OrderedDict
from contextlib import nullcontext
from datetime import datetime, timezone
import gzip
import importlib
import json
from pathlib import Path
import shutil
import sys
import time
import threading

from gmx_local_store import (Store, Deferred, DiskReserveError, CollectionStopped, canonical, digest,
                             graphql_payload, parquet_bytes, read_json, read_journal, utcnow, validate_page)
from gmx_local_queue import WorkQueue


def module_for(task):
    return importlib.import_module(task.get('source_module', 'gmx_local_' + task['protocol']))


def page_cap_key(task):
    return digest(canonical({key:task.get(key) for key in ('url','entity','fields','dialect')}).encode())


def load_tasks(store):
    if store.config.get('collection_scope') == 'gmx_binance_collection_v1':
        from gmx_local_scoped_io import load_scoped_tasks
        return load_scoped_tasks(store)
    tasks = read_json(store.root / 'checkpoints/inventory.json', [])
    extra = store.root / 'manifests/related-tasks.jsonl'
    tasks.extend(read_journal(extra, store))
    mapping = {}
    for task in tasks:
        if task['id'] in mapping and task_query_signature(mapping[task['id']]) != task_query_signature(task):
            raise ValueError('Task ID collision with different query: ' + task['id'])
        mapping[task['id']] = task
    return list(mapping.values())


def task_query_signature(task):
    return canonical({k: task.get(k) for k in ('protocol','entity','url','dialect','root_field','fields','where','order_by','time_field','start','end','from_block','to_block_exclusive','address','topics','method','payload','specifications','blocks','rpc_method','evidence_kind','transaction_hashes','pagination_record_cap','setters')})


def seed_accounting_blocks(store, tasks):
    """Recover block dependencies from pages accepted before the adapter existed."""
    if not store.config.get('additional_accounting_collection', False):
        return tasks
    import pyarrow.parquet as pq
    from gmx_local_v2_accounting import block_tasks
    path = 'checkpoints/accounting-block-seed.json'
    state = read_json(store.root / path, {'planner_version': 1, 'committed_inputs': {}})
    if state.get('planner_version') != 1:
        raise ValueError('Unsupported accounting block seed plan')
    known = {task['id']: task for task in tasks}
    proposals = {}
    inputs = dict(state['committed_inputs'])
    missing = dict(state.get('inputs_without_native_block', {}))
    for task in list(tasks):
        if task['protocol'] != 'v2' or task['entity'] not in ('positionChanges', 'tradeActions', 'accountingAddressEvents'):
            continue
        cp = read_json(store.root / store.checkpoint_path(task), {})
        for page in cp.get('pages', []):
            for part in page.get('parquet_parts', []):
                relative = part['path']
                if relative in inputs:
                    if inputs[relative] != part['sha256']:
                        raise ValueError('Accounting seed input changed')
                    continue
                file = store.root / relative
                if digest(file.read_bytes()) != part['sha256']:
                    raise ValueError('Accounting seed Parquet hash mismatch')
                parquet = pq.ParquetFile(file)
                columns = [name for name in ('block','blockNumber','block_number','source_block_number') if name in parquet.schema_arrow.names]
                absent = 0
                for batch in parquet.iter_batches(batch_size=8192, columns=columns):
                    rows = batch.to_pylist()
                    absent += sum(not any(row.get(k) is not None for k in columns) for row in rows)
                    for child in block_tasks(store.config, rows):
                        proposals[child['id']] = child
                if absent:
                    missing[relative] = {'rows':absent,'reason':'No native block supplied; indexed trade actions need native event or transaction corroboration'}
                inputs[relative] = part['sha256']
    added = 0
    for task_id, task in sorted(proposals.items()):
        if task_id in known:
            if task_query_signature(known[task_id]) != task_query_signature(task):
                raise ValueError('Accounting seed task ID collision')
            continue
        store.append('manifests/related-tasks.jsonl', task)
        known[task_id] = task
        tasks.append(task)
        added += 1
    # Only mark input pages after every dependency is durable. Replays dedup IDs.
    store.save(path, {'planner_version': 1, 'committed_inputs': inputs,
        'inputs_without_native_block':missing,
        'seeded_at_utc': utcnow(), 'newly_journalled_tasks': added})
    return tasks


def create_inventory(store, versions):
    tasks = load_tasks(store)
    known = {t['id'] for t in tasks}
    for version in versions:
        module = importlib.import_module('gmx_local_charts' if version == 'shared' else 'gmx_local_' + version)
        if version == 'v2':
            fresh = module.initial_tasks(store.config, store.root / 'manifests/schemas/v2-preflight')
        else:
            fresh = module.initial_tasks(store.config)
        for task in fresh:
            if task['id'] not in known:
                tasks.append(task)
                known.add(task['id'])
    if 'v2' in versions:
        from gmx_local_counts import initial_tasks
        from gmx_local_oracles import initial_tasks as oracle_tasks
        from gmx_local_rules import initial_tasks as rule_tasks
        for task in initial_tasks(store.config) + oracle_tasks(store.config) + rule_tasks(store.config):
            if task['id'] not in known:
                tasks.append(task)
                known.add(task['id'])
    extensions = []
    if 'v1' in versions and store.config.get('additional_history_collection', False):
        extensions.append('gmx_local_v1_history')
    if 'v2' in versions and store.config.get('additional_accounting_collection', False):
        extensions.append('gmx_local_v2_accounting')
    if 'v2' in versions and store.config.get('indexed_config_collection', False):
        extensions.append('gmx_local_indexed_rules')
    if store.config.get('direct_rule_history_collection', False):
        extensions.append('gmx_local_rule_history')
        importlib.import_module('gmx_local_rule_history').prepare_reference(store)
    for name in extensions:
        for task in importlib.import_module(name).initial_tasks(store.config):
            if task['protocol'] not in versions:
                continue
            if task['id'] not in known:
                tasks.append(task)
                known.add(task['id'])
    # Preserve the adapters' representative order, while allowing V1/shared
    # representative chunks to precede platform-wide expansion.
    tasks.sort(key=lambda task: (task.get('priority', 20), task.get('start') or 0, task['id']))
    store.save('checkpoints/inventory.json', tasks)
    import gmx_local_v2, gmx_local_v1, gmx_local_oracles, gmx_local_rules
    schema_dir = store.root / 'manifests/schemas/v2-preflight'
    store.save('manifests/sources.json', {
        'recorded_at_utc':utcnow(), 'public_read_only':True, 'provider_spend_usd':0,
        'request_provenance':'manifests/requests.jsonl and exact compressed response envelopes',
        'task_query_inventory':'checkpoints/inventory.json plus manifests/related-tasks.jsonl',
        'v2':gmx_local_v2.describe(schema_dir, store.config),
        'v1':{'vault':gmx_local_v1.VAULT, 'rpc_url':gmx_local_v1.RPC_URL,
              'graph_url':gmx_local_v1.GRAPH_URL,'source_commit':gmx_local_v1.SOURCE_COMMIT,
              'historical_boundaries':gmx_local_v1.HISTORICAL_BOUNDARIES,
              'scope':'candidate Vault contract history plus observed legacy price/funding entities; full router/cash/rule ledger remains separately unresolved'},
        'native_oracles':gmx_local_oracles.describe(store.config),
        'historical_config_writes':gmx_local_rules.describe(store.config),
        'additional_sources':{name:importlib.import_module(name).describe(store.config) for name in extensions},
        'targeted_transaction_evidence':importlib.import_module('gmx_local_transactions').describe(store.config)
            if store.config.get('targeted_transaction_collection', False) else {'enabled':False},
        'erc20_boundary_evidence':importlib.import_module('gmx_local_transfers').describe(store.config)
            if store.config.get('erc20_boundary_collection', False) else {'enabled':False},
        'native_log_exact_block_fallback':{
            'enabled':bool(store.config.get('exact_block_log_fallback_url')),
            'url':store.config.get('exact_block_log_fallback_url'),
            'scope':'configWrites single-block application log-query timeouts only',
            'same_service_pacing_and_backoff':True,
            'header_proof_and_original_filter_preserved':True,
            'complete_rule_history':False},
        'v1_deployment_registry':{
            'enabled':bool(store.config.get('deployment_binding_collection')),
            'bundle_sha256':importlib.import_module('gmx_local_deployment_evidence').BUNDLE_SHA256,
            'scope':'two source-backed creation pairs; third runtime-only registry match',
            'full_historical_binding_verified':False},
        'claim_receipt_recovery':{
            'enabled':bool(store.config.get('claim_receipt_collection')),
            'adapter':'gmx_local_claim_recovery', 'scope':'authenticated ClaimFunding observations in observed cohort',
            'outstanding_high_water_batches':store.config.get('claim_receipt_outstanding_high_water',8),
            'outstanding_low_water_batches':store.config.get('claim_receipt_outstanding_low_water',2),
            'candidate_is_payout':False, 'complete_account_cash_flows':False},
        'price_authority':{'execution':'native GMX events and corroborated receipts',
                           'valuation':'applicable GMX oracle bounds and historical contract rules',
                           'chart_prices_are_execution_prices':False,
                           'external_venue_prices_imported':False},
        'charts':{'scope':'finite responses at native resolutions, no verified backward cursor',
                  'inventory_source':'gmx_local_charts.initial_tasks from hashed handoff request templates'}})
    return seed_accounting_blocks(store, tasks)


def page_normalization_version(task, page=None):
    if task.get('source_module') != 'gmx_local_rules':
        return None
    module = module_for(task)
    version = module.NORMALIZATION_VERSION if page is None else page.get('normalization_version', 1)
    return module.validate_normalization_version(version)


def analysis_rows(task, rows, raw_ref, normalization_version=None):
    module = module_for(task)
    normalizer = getattr(module, 'normalise_row', None)
    if task.get('source_module') == 'gmx_local_rules':
        version = module.NORMALIZATION_VERSION if normalization_version is None else normalization_version
        module.validate_normalization_version(version)
    elif normalization_version is not None:
        raise ValueError('Normalization version is only supported for Config pages')
    result = []
    for index, row in enumerate(rows):
        if task.get('source_module') == 'gmx_local_rules':
            normalized = module.normalize_log(task, row, normalization_version=version)
        else:
            normalized = module.normalize_log(task, row) if task['dialect'] == 'rpc_logs' else normalizer(task, row) if normalizer else dict(row)
        result.append({**normalized, 'chain_id': 42161, 'protocol_version': task['protocol'],
                       'source_entity_id': row['id'],
                       'source_id': f"{task.get('dialect')}:42161:{task['protocol']}:{task['entity']}:{row['id']}",
                       'source_ref': raw_ref, 'source_task_id': task['id'], 'row_index': index,
                       'source_url': task['url'], 'extraction_scope': task.get('scope'),
                       'account_canonical': normalized.get('account_canonical') or (str(normalized['account']).lower() if normalized.get('account') else None)})
    return result


def partitioned_rows(task, normalized):
    """Partition chart responses by actual bar month; ordinary chunks keep their bounds."""
    groups = {}
    for row in normalized:
        stamp = row.get('bar_start_timestamp') if task['dialect'] == 'http_charts' else row.get('timestamp') if task['dialect'] == 'rpc_headers' else None if task['dialect'] == 'rpc_logs' and task.get('start') == 0 else task.get('start')
        instant = datetime.fromtimestamp(stamp, timezone.utc) if stamp is not None else None
        partition = f'year={instant.year:04}/month={instant.month:02}' if instant else 'time=unknown'
        groups.setdefault(partition, []).append(row)
    return groups


def commit_page(store, task, cp, rows, raw_ref, cursor, extra=None):
    raw_hash = digest((store.root / raw_ref).read_bytes())
    normalization_version = page_normalization_version(task)
    part_identity = task['id'] + '\n' + raw_ref
    if normalization_version is not None and normalization_version >= 2:
        part_identity += '\nconfig-normalization=' + str(normalization_version)
    part = digest(part_identity.encode())
    parts = []
    source_task = task
    if task.get('dialect') == 'rpc_headers':
        from gmx_local_header_routes import page_task
        source_task = page_task(store, task, extra or {})
    for partition, normalized in partitioned_rows(task, analysis_rows(source_task, rows, raw_ref, normalization_version)).items():
        table_ref = f"tables/acquisition/{task['table']}/protocol={task['protocol']}/{partition}/{part}.parquet"
        body = parquet_bytes(normalized)
        item = {'path': table_ref, 'sha256': digest(body), 'bytes': len(body), 'rows': len(normalized)}
        store.write_bytes(table_ref, body, immutable=True)
        store.append('manifests/files.jsonl', {'task_id': task['id'], **item, 'source_ref': raw_ref})
        parts.append(item)
    page = {'raw_ref': raw_ref, 'raw_sha256': raw_hash,
            'parquet_ref': parts[0]['path'] if len(parts) == 1 else None,
            'parquet_sha256': parts[0]['sha256'] if len(parts) == 1 else None,
            'parquet_parts': parts,
            'rows': len(rows), 'cursor_before': cp['cursor'], 'cursor_after': cursor,
            'minimum_timestamp': min((int(r[task['time_field']]) for r in rows if r.get(task['time_field']) is not None), default=None) if task.get('time_field') else None,
            'maximum_timestamp': max((int(r[task['time_field']]) for r in rows if r.get(task['time_field']) is not None), default=None) if task.get('time_field') else None}
    page.update(extra or {})
    if normalization_version is not None:
        page['normalization_version'] = normalization_version
    cp['pages'].append(page)
    cp['rows'] += len(rows)
    cp['cursor'] = cursor
    cp['status'] = 'active'
    store.save_checkpoint(task, cp)
    return page


def source_graphql_rows(task, response):
    if 'page' in response.get('data', {}):
        return module_for(task).connection_page(response)['rows']
    return response['data']['rows']


def finish_graphql(store, task, cp, expected, terminal):
    if expected is not None and not (cp['rows'] == cp['count_before'] == expected):
        cp.update(status='validation_failed', error='Before/after indexer counts differ from accepted rows')
    else:
        cp.update(status='complete', complete_indexed_extraction=True, chain_completeness_verified=False,
                  pagination_order='Source id_ASC database collation; not accounting order or Python ordinal order',
                  completed_at_utc=utcnow(), **terminal)
    store.save_checkpoint(task, cp)
    return cp


def run_charts(store, task, enqueue, page_budget=None):
    cp = store.checkpoint(task)
    if cp['status'] == 'available_response_collected':
        return cp, 0
    module = module_for(task)
    if cp.get('task_fingerprint') and cp['task_fingerprint'] != digest(canonical(task).encode()):
        raise ValueError('Task changed since committed checkpoint')
    if cp['pages']:
        envelope = json.loads(gzip.decompress((store.root / cp['pages'][0]['raw_ref']).read_bytes()))
        rows = module.parse(task, json.loads(envelope['body']))
        used = 0
    else:
        response, raw_ref = store.request(task, module.payload(task) if hasattr(module, 'payload') else task.get('payload'), method=task.get('method','GET'))
        rows = module.parse(task, response)
        if task['dialect'] == 'rpc_transactions':
            from gmx_local_recovery import validate_tickets
            validate_tickets(store, task, rows)
        # Header.related_tasks is a native-log planner, not a parsed-header
        # follow-up hook. Only targeted transactions produce bounded children.
        if task['dialect'] == 'rpc_transactions':
            for child in getattr(module, 'related_tasks', lambda *_: [])(task, rows):
                enqueue(child)
        activity_evidence(store, task, rows, enqueue, raw_ref=raw_ref)
        commit_page(store, task, cp, rows, raw_ref, 'bounded_response')
        used = 1
    cp.update(status='available_response_collected', coverage=module.coverage(task, rows),
              complete_requested_coverage=False, completed_at_utc=utcnow())
    store.save_checkpoint(task, cp)
    return cp, used


def activity_evidence(store, task, rows, enqueue, *, raw_ref=None):
    if store.config.get('claim_receipt_collection', False):
        from gmx_local_claim_recovery import observe_page
        observe_page(store, task, rows, raw_ref)
    if not store.config.get('targeted_transaction_collection', False):
        return
    from gmx_local_recovery import activity_tickets, journal_tickets
    journal_tickets(store, activity_tickets(task, rows, store.config), enqueue)


def run_headers(store, task, enqueue, page_budget=None):
    """Reuse authenticated native headers; retain only actual new RPC pages."""
    cp = store.checkpoint(task)
    if (not store.config.get('header_evidence_reuse', False) and not cp.get('header_reuse_plan')
            and not cp.get('header_route')):
        return run_charts(store, task, enqueue, page_budget)
    import gmx_local_header_reuse as reuse
    import gmx_local_header_routes as routes
    if cp.get('status') in ('available_response_collected', 'available_evidence_reused'):
        return cp, 0
    routes.prepare(store, task, cp)
    # A pre-upgrade page already contains its original full response. Finish
    # its original checkpoint without rewriting it into a residual query.
    if cp.get('pages') and not cp.get('header_reuse_plan'):
        result, used = run_charts(store, task, enqueue, page_budget)
        reuse.observe_committed(store, task, result)
        return result, used
    if not cp.get('header_reuse_plan'):
        cp['header_reuse_plan'] = reuse.prepare_plan(store, task)
        store.save_checkpoint(task, cp)
    plan = cp['header_reuse_plan']
    effective = reuse.request_task(task, plan)
    used = 0
    if effective is None:
        if cp.get('pages'):
            raise ValueError('Fully reused header task must have no acquired response page')
        rows = []
    elif cp.get('pages'):
        if len(cp['pages']) != 1:
            raise ValueError('Bounded header task has more than one response page')
        page = cp['pages'][0]
        raw = (store.root / page['raw_ref']).read_bytes()
        if digest(raw) != page['raw_sha256']:
            raise ValueError('Committed header raw checksum differs')
        envelope = json.loads(gzip.decompress(raw))
        rows = reuse.parse_page(store, task, page, envelope)
    else:
        transport = routes.request_task(store, task, effective, cp)
        response, raw_ref = store.request(transport, module_for(task).payload(transport))
        rows = module_for(task).parse(transport, response)
        extra = {'request_blocks': effective['blocks']}
        if cp.get('header_route') is not None:
            extra['header_route'] = cp['header_route']
        commit_page(store, task, cp, rows, raw_ref, 'bounded_response',
                    extra)
        used = 1
    coverage = reuse.coverage(store, task, plan, rows)
    cp.update(status='available_evidence_reused' if effective is None else 'available_response_collected',
              coverage=coverage, complete_requested_coverage=False, completed_at_utc=utcnow())
    store.save_checkpoint(task, cp)
    reuse.observe_committed(store, task, cp)
    return cp, used


def runner_for(task):
    if task['dialect'] == 'indexed_config_logs':
        from gmx_local_indexed_rules_runner import run_indexed
        return run_indexed
    if task['dialect'] == 'rpc_logs':
        return run_logs
    if task['dialect'] == 'explorer_transactions':
        return run_explorer
    if task['dialect'] == 'rpc_headers':
        return run_headers
    if task['dialect'] in ('http_charts', 'squid_counts', 'rpc_transactions'):
        return run_charts
    return run_graphql


def run_explorer(store, task, enqueue, page_budget=None):
    """Checkpoint an exact contract/block listing; a capped parent stays incomplete."""
    module = module_for(task)
    cp = store.checkpoint(task)
    if cp['status'] in ('complete', 'superseded_by_split', 'source_limited'):
        return cp, 0
    if cp.get('task_fingerprint') and cp['task_fingerprint'] != digest(canonical(task).encode()):
        raise ValueError('Task changed since committed checkpoint')
    if 'to_block_exclusive' not in cp:
        from gmx_local_v1 import RPC_URL
        boundary_task = {**task, 'url': RPC_URL, 'service': 'arbitrum-public-rpc', 'dialect': 'rpc_boundary'}
        cp['from_block'] = task['from_block'] if 'from_block' in task else first_block_at(store, boundary_task, task['start'])
        cp['to_block_exclusive'] = task['to_block_exclusive'] if 'to_block_exclusive' in task else first_block_at(store, boundary_task, task['end'])
        store.save_checkpoint(task, cp)
    effective = {**task, 'from_block': cp['from_block'], 'to_block_exclusive': cp['to_block_exclusive']}
    seen_ids = set()
    for page in cp['pages']:
        raw = (store.root / page['raw_ref']).read_bytes()
        if digest(raw) != page['raw_sha256']:
            raise ValueError('Saved explorer page checksum changed')
        env = json.loads(gzip.decompress(raw))
        saved_rows = module.parse(effective, json.loads(env['body']))
        ids = {row['id'] for row in saved_rows}
        if seen_ids.intersection(ids):
            raise ValueError('Explorer source identity repeated across committed pages')
        seen_ids.update(ids)
    count = 0
    while page_budget is None or count < page_budget:
        # Recover a cap/termination observed immediately before a process stop.
        prior = cp['pages'][-1].get('explorer_pagination') if cp['pages'] else None
        if prior and prior['split_required']:
            children = module.split_tasks(effective)
            if not children:
                cp.update(status='source_limited', error='single_block_explorer_cap', complete_chain_history=False)
                store.save_checkpoint(task, cp)
                return cp, count
            for child in children:
                enqueue(child)
            cp.update(status='superseded_by_split', split_children=[child['id'] for child in children],
                      complete_chain_history=False, completed_at_utc=utcnow())
            store.save_checkpoint(task, cp)
            return cp, count
        if prior and prior['complete']:
            cp.update(status='complete', complete_explorer_listing=True, complete_chain_history=False,
                      full_rule_history_complete=False, terminal_successful_short_page=True, completed_at_utc=utcnow())
            store.save_checkpoint(task, cp)
            return cp, count
        cursor = cp['cursor'] or {}
        url = module.query(effective, cursor, task['page_size'])
        request_task = {**effective, 'url': url, 'request_cursor': cursor}
        response, raw_ref = store.request(request_task, None, method='GET')
        rows = module.parse(effective, response)
        pagination = module.validate_page(effective, rows, cursor, task['page_size'])
        ids = {row['id'] for row in rows}
        if seen_ids.intersection(ids):
            raise ValueError('Explorer source identity repeated across pages')
        activity_evidence(store, task, rows, enqueue, raw_ref=raw_ref)
        commit_page(store, task, cp, rows, raw_ref, pagination['next_cursor'],
                    {'explorer_pagination': pagination, 'query_url': url})
        seen_ids.update(ids)
        count += 1
    return cp, count


def run_graphql(store, task, enqueue, page_budget=None):
    cp = store.checkpoint(task)
    if cp['status'] == 'complete':
        return cp, 0
    if cp.get('task_fingerprint') and cp['task_fingerprint'] != digest(canonical(task).encode()):
        raise ValueError('Task changed since committed checkpoint')
    count = 0
    signature = (cp['cursor'],len(cp['pages']),cp['pages'][-1]['raw_sha256'] if cp['pages'] else None)
    with getattr(store, 'state_lock', nullcontext()):
        if not hasattr(store, 'id_page_cache'):
            store.id_page_cache = OrderedDict()
        cached = store.id_page_cache.pop(task['id'], None)
    if cached and cached['signature'] == signature:
        seen_ids, id_bytes = cached['ids'], cached['bytes']
    else:
        seen_ids, id_bytes = set(), 0
        for page in cp['pages']:
            raw = (store.root / page['raw_ref']).read_bytes()
            if digest(raw) != page['raw_sha256']:
                raise ValueError('Previously committed raw page checksum failed')
            saved = json.loads(gzip.decompress(raw))
            prior_rows = source_graphql_rows(task, json.loads(saved['body']))
            for row in prior_rows:
                if row['id'] in seen_ids:
                    raise ValueError('Duplicate ID in previously committed pages')
                seen_ids.add(row['id'])
                id_bytes += len(row['id'].encode()) + 96
    def cache_ids():
        with getattr(store, 'state_lock', nullcontext()):
            if cp['status'] == 'complete':
                store.id_page_cache.pop(task['id'], None)
                return
            store.id_page_cache[task['id']] = {'signature':(cp['cursor'],len(cp['pages']),cp['pages'][-1]['raw_sha256'] if cp['pages'] else None),
                                               'ids':seen_ids, 'bytes':id_bytes}
            while len(store.id_page_cache)>128 or sum(value['bytes'] for value in store.id_page_cache.values())>64*1024*1024:
                store.id_page_cache.popitem(last=False)
    cap_key = page_cap_key(task)
    with getattr(store, 'state_lock', nullcontext()):
        if not hasattr(store, 'entity_page_caps'):
            store.entity_page_caps = read_json(store.root / 'checkpoints/entity-page-caps.json', {})
        page_size = min(cp.get('page_size', task.get('page_size', 500)), store.entity_page_caps.get(cap_key, 500))
    if page_size != cp.get('page_size', task.get('page_size', 500)):
        cp['page_size'] = page_size
        store.save_checkpoint(task, cp)
    module = module_for(task)
    use_connection = (store.config.get('use_squid_connections', False)
        or task['entity'] in store.config.get('squid_connection_entities', [])) and task['dialect'] == 'squid' and not task.get('time_field') and hasattr(module, 'connection_payload')
    terminal_connection = use_connection or (task['entity'] in store.config.get('squid_terminal_connection_entities', [])
        and task['dialect'] == 'squid' and not task.get('time_field') and hasattr(module, 'connection_payload'))
    if use_connection and task['entity'] == 'orders' and task.get('where', {}).get('id_in'):
        # Source IDs are unique; this upper bound is not valid for orderKey_in fees.
        page_size = min(page_size, len(set(task['where']['id_in'])))
    # Revalidate a saved terminal list page, avoiding an expensive empty-tail scan.
    if terminal_connection and cp['pages'] and cp['rows'] == cp.get('count_before'):
        last = cp['pages'][-1]
        response, raw_ref = store.request(task, module.connection_payload(task, last['cursor_before'], max(1, last['rows'])))
        parsed = module.connection_page(response)
        saved = json.loads(gzip.decompress((store.root / last['raw_ref']).read_bytes()))
        if [r['id'] for r in parsed['rows']] != [r['id'] for r in source_graphql_rows(task, json.loads(saved['body']))]:
            raise ValueError('Connection recovery differs from committed terminal page')
        if parsed['has_next']:
            raise ValueError('Connection recovery contradicts terminal row count')
        cp['count_latest'] = parsed['total_original']
        return finish_graphql(store, task, cp, parsed['total_original'], {
            'terminal_connection': True, 'terminal_witness': {'raw_ref': raw_ref,
            'raw_sha256': digest((store.root / raw_ref).read_bytes()), 'revalidated_page': len(cp['pages']) - 1}}), 0
    while page_budget is None or count < page_budget:
        payload = module.connection_payload(task, cp['cursor'], page_size) if use_connection else graphql_payload(task, cp['cursor'], page_size)
        try:
            response, raw_ref = store.request(task, payload)
        except Deferred as exc:
            if exc.splittable and page_size > 1:
                page_size = max(1, page_size // 2)
                cp['page_size'] = page_size
                with getattr(store, 'state_lock', nullcontext()):
                    store.entity_page_caps[cap_key] = min(store.entity_page_caps.get(cap_key, page_size), page_size)
                    store.save('checkpoints/entity-page-caps.json', store.entity_page_caps)
                store.save_checkpoint(task, cp)
                continue
            raise
        data = response.get('data')
        parsed = module.connection_page(response) if use_connection else None
        if not isinstance(data, dict) or not parsed and 'rows' not in data:
            raise Deferred('Successful HTTP response lacks expected GraphQL rows')
        rows = parsed['rows'] if parsed else data['rows']
        ids = validate_page(task, rows, cp['cursor'])
        if seen_ids.intersection(ids):
            raise ValueError('Source ID repeated across pages')
        expected = data.get('count', {}).get('totalCount')
        if task.get('count_field') and expected is None:
            raise Deferred('Declared indexer count was missing; cannot validate extraction')
        if expected is not None:
            expected = int(expected)
            if cp.get('count_before') is None:
                cp['count_before'] = expected
            cp['count_latest'] = expected
        # Relationships are journalled before cursor commit, so crashes cannot lose them.
        if getattr(store, 'collection_policy', None) is not None:
            from gmx_local_scoped_io import scope_dependencies
            scope_dependencies(store, task, rows, raw_ref, enqueue)
            related = []
        else:
            related = getattr(module_for(task), 'related_tasks', lambda *_: [])(task, rows)
        if (store.config.get('additional_accounting_collection', False)
                and task.get('protocol') == 'v2' and task['entity'] in ('positionChanges', 'tradeActions')):
            from gmx_local_v2_accounting import block_tasks
            related = list(related) + block_tasks(store.config, rows)
        for item in related:
            enqueue(item)
        activity_evidence(store, task, rows, enqueue, raw_ref=raw_ref)
        page = commit_page(store, task, cp, rows, raw_ref, ids[-1] if ids else cp['cursor'])
        seen_ids.update(ids)
        id_bytes += sum(len(value.encode())+96 for value in ids)
        cache_ids()
        count += 1
        if not rows or parsed and not parsed['has_next']:
            cp['terminal_connection' if parsed else 'terminal_empty_page'] = True
            if expected is not None and not (cp['rows'] == cp['count_before'] == expected):
                cp['status'] = 'validation_failed'
                cp['error'] = 'Before/after indexer counts differ from accepted rows'
                store.save_checkpoint(task, cp)
                return cp, count
            cp['status'] = 'complete'
            cp['complete_indexed_extraction'] = True
            cp['chain_completeness_verified'] = False
            cp['pagination_order'] = 'Source id_ASC database collation; not accounting order or Python ordinal order'
            cp['completed_at_utc'] = utcnow()
            cache_ids()
            store.save_checkpoint(task, cp)
            return cp, count
    return cp, count


def rpc(store, task, method, params):
    result, ref = store.request(task, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
    if 'result' not in result or result['result'] is None:
        raise Deferred('RPC returned no result for ' + method)
    return result['result'], ref


def first_block_at(store, task, timestamp):
    cache_path = f'checkpoints/blocks/{timestamp}.json'
    saved = read_json(store.root / cache_path)
    if saved:
        return saved['block']
    latest, _ = rpc(store, task, 'eth_blockNumber', [])
    lo, hi = 0, int(latest, 16)
    latest_header, _ = rpc(store, task, 'eth_getBlockByNumber', [hex(hi), False])
    if int(latest_header['timestamp'], 16) < timestamp:
        raise Deferred('Chain head has not reached requested cutoff')
    while lo < hi:
        mid = (lo + hi) // 2
        header, _ = rpc(store, task, 'eth_getBlockByNumber', [hex(mid), False])
        if int(header['timestamp'], 16) < timestamp:
            lo = mid + 1
        else:
            hi = mid
    header, ref = rpc(store, task, 'eth_getBlockByNumber', [hex(lo), False])
    previous, prior_ref = rpc(store, task, 'eth_getBlockByNumber', [hex(lo-1), False]) if lo else (None, None)
    if not (int(header['timestamp'], 16) >= timestamp and (previous is None or int(previous['timestamp'], 16) < timestamp)):
        raise ValueError('Binary search failed first-block boundary check')
    store.save(cache_path, {'timestamp': timestamp, 'block': lo, 'header_ref': ref, 'preceding_header_ref': prior_ref})
    return lo


def run_logs(store, task, enqueue, page_budget=None):
    module = module_for(task)
    cp = store.checkpoint(task)
    if cp['status'] == 'complete':
        return cp, 0
    if cp.get('task_fingerprint') and cp['task_fingerprint'] != digest(canonical(task).encode()):
        raise ValueError('Task changed since committed checkpoint')
    if 'from_block' not in cp:
        cp['from_block'] = task['from_block'] if 'from_block' in task else first_block_at(store, task, task['start'])
        if 'to_block_exclusive' in task:
            if 'from_block' not in task or any(isinstance(task[k], bool) or not isinstance(task[k], int)
                    for k in ('from_block', 'to_block_exclusive')) or not 0 <= task['from_block'] < task['to_block_exclusive']:
                raise ValueError('Explicit native log bounds must be nonnegative integer [from_block,to_block_exclusive)')
            cp['to_block_exclusive'] = task['to_block_exclusive']
        else:
            cp['to_block_exclusive'] = first_block_at(store, task, task['end'])
        cp['next_block'] = cp['from_block']
        cp['span'] = task.get('initial_block_span', 20000)
        store.save_checkpoint(task, cp)
    count = 0
    while cp['next_block'] < cp['to_block_exclusive'] and (page_budget is None or count < page_budget):
        lo = cp['next_block']
        hi = min(lo + cp['span'], cp['to_block_exclusive'])
        query = {'address': task['address'], 'fromBlock': hex(lo), 'toBlock': hex(hi-1)}
        if task.get('topics'):
            query['topics'] = task['topics']
        extra = {}
        try:
            logs, raw_ref = rpc(store, task, 'eth_getLogs', [query])
        except Deferred as exc:
            if exc.splittable and cp['span'] > 1:
                cp['span'] = max(1, cp['span'] // 2)
                store.save_checkpoint(task, cp)
                continue
            recovered = None
            if hi == lo + 1:
                from gmx_local_log_fallback import recover
                recovered = recover(store, task, lo, exc)
            if recovered is None:
                raise
            logs, raw_ref, extra = recovered
        if not isinstance(logs, list):
            raise ValueError('eth_getLogs returned non-list')
        module.validate_logs(task, logs, lo, hi)
        keys = [(x['transactionHash'].lower(), int(x['logIndex'],16)) for x in logs]
        if len(keys) != len(set(keys)) or any(not lo <= int(x['blockNumber'],16) < hi or x.get('removed',False) for x in logs):
            raise ValueError('Log range identity, bounds or removed-log validation failed')
        for log in logs:
            if log['address'].lower() != task['address'].lower():
                raise ValueError('Wrong emitting contract returned')
        # Save native logs losslessly; the version adapter decodes known signatures.
        rows = [{**log, 'id': f"{log['transactionHash'].lower()}:{int(log['logIndex'],16)}"} for log in logs]
        if getattr(store, 'collection_policy', None) is not None:
            from gmx_local_scoped_io import scope_dependencies
            scope_dependencies(store, task, rows, raw_ref, enqueue)
        else:
            from gmx_local_headers import related_tasks
            for child in related_tasks(task, logs):
                enqueue(child)
            for child in getattr(module, 'related_tasks', lambda *_: [])(task, rows):
                enqueue(child)
        activity_evidence(store, task, rows, enqueue, raw_ref=raw_ref)
        cp['next_block'] = hi
        cp['span'] = module.adaptive_span(cp['span'], response_bytes=len(canonical(logs).encode()),
                   row_count=len(logs), maximum=task.get('maximum_block_span',1000000))
        cp.pop('error', None)
        cp.pop('retry_at', None)
        commit_page(store, task, cp, rows, raw_ref, str(hi), {'from_block': lo, 'to_block_exclusive': hi, **extra})
        count += 1
    if cp['next_block'] == cp['to_block_exclusive']:
        cp.update(status='complete', complete_log_range_extraction=True, chain_completeness_verified=False,
                  completed_at_utc=utcnow())
        store.save_checkpoint(task, cp)
    return cp, count


def progress(store, tasks, states, current=None):
    with getattr(store, 'state_lock', nullcontext()):
        return _progress(store, tasks, states, current)


def _progress(store, tasks, states, current=None):
    counts = Counter(cp.get('status','pending') for cp in states.values())
    counts['pending'] += len(tasks) - len(states)
    by_entity = {}
    for task in tasks:
        cp = states.get(task['id'], {})
        key = task['protocol'] + ':' + task['entity']
        item = by_entity.setdefault(key, {'tasks': 0, 'complete': 0, 'responses_collected':0,
                                         'evidence_reused_tasks': 0, 'reused_headers': 0, 'locally_covered_account_rows': 0, 'accepted_rows': 0})
        item['tasks'] += 1
        item['complete'] += cp.get('status') == 'complete'
        item['responses_collected'] += cp.get('status') == 'available_response_collected'
        item['evidence_reused_tasks'] += cp.get('status') == 'available_evidence_reused'
        item['reused_headers'] += cp.get('coverage', {}).get('reused_headers', 0)
        if cp.get('global_accounting_reuse'):
            item['locally_covered_account_rows'] += cp.get('coverage', {}).get('matching_source_rows', 0)
        item['accepted_rows'] += cp.get('rows', 0)
    store.counters()
    result = {'updated_at_utc': utcnow(), 'stage': 'acquisition', 'status': 'running' if current else 'checkpointed',
              'complete_research_dataset': False, 'current_task': current,
              'queue_counts': dict(counts), 'accepted_rows': sum(c.get('rows',0) for c in states.values()),
              'accepted_pages': sum(len(c.get('pages',[])) for c in states.values()),
              'by_entity': by_entity, 'counters': store.stats, 'data_root': str(store.root),
              'dataset_logical_bytes_last_measurement': store.logical_bytes,
              'available_disk_bytes': shutil.disk_usage(store.root).free, 'reserve_bytes': store.reserve,
              'dataset_allowance_bytes': store.allowance, 'provider_spend_usd': 0,
              'notes': 'Accepted rows are entity records, not independent people or eligible training examples. Reference evidence is reported separately.'}
    if hasattr(store, 'active_service_tasks'):
        result['active_service_tasks'] = dict(store.active_service_tasks)
        result['active_service_task_lists'] = dict(getattr(store, 'active_service_task_lists', {}))
        result['maximum_concurrent_services'] = store.config.get('parallel_service_workers', 1)
        result['maximum_concurrent_requests_per_service'] = max([1, *store.config.get('service_concurrency', {}).values()])
        result['service_concurrency_overrides'] = store.config.get('service_concurrency', {})
    if hasattr(store, 'relation_stats'):
        result['relationship_reuse'] = store.relation_stats
        store.save('checkpoints/relation-reuse.json', store.relation_stats)
    if getattr(store, 'collection_policy', None) is not None:
        result['collection_scope'] = store.config['collection_scope']
        result['scope_projection_report'] = '_control/reports/gmx-scope-projection.json'
        result['legacy_progress_snapshot'] = '_control/reports/pre-scope-progress.json'
        result['counts_scope'] = 'Selected GMX acquisition tasks only; legacy acquired evidence remains retained separately'
        store.save('_control/reports/gmx-acquisition-progress.json', result)
    store.save('reports/progress.json', result)
    return result


def run(store, tasks, max_pages=None, max_chunks=None, entities=None, versions=None, retry_deferred=False):
    if store.config.get('collection_scope') == 'gmx_binance_collection_v1':
        from gmx_local_scope import runtime_config
        store.config = runtime_config(store.config)
        from gmx_local_v1_scoped import transition
        store.scope_seed_tasks = [task for task in tasks if task.get('protocol')=='v1' and task.get('source_module')!='gmx_local_v1_scoped']
        tasks = transition(store, tasks)
    if not hasattr(store, 'state_lock'):
        store.state_lock = threading.RLock()
    if store.config.get('targeted_transaction_collection', False):
        from gmx_local_recovery import seed
        tasks = seed(store, tasks)
    automatic_discovery = (not entities and not versions and max_pages is None and max_chunks is None
                           and store.config.get('automatic_account_expansion', True) and not store.offline)
    if automatic_discovery:
        from gmx_local_expand import expand
        expand(store, tasks)
        tasks = load_tasks(store)
        if store.config.get('erc20_boundary_collection', False):
            from gmx_local_transfer_plan import extend
            tasks, _ = extend(store, tasks)
    known = {task['id']: task for task in tasks}
    states = {}
    for task in tasks:
        path = store.root / store.checkpoint_path(task)
        if path.exists():
            states[task['id']] = read_json(path)
    if store.config.get('header_evidence_reuse', False):
        from gmx_local_header_reuse import initialize
        initialize(store, tasks, states)
        if getattr(store, 'collection_policy', None) is not None:
            from gmx_local_scoped_io import seed_retained_headers
            seed_retained_headers(store)
    # Preserve already learned reductions when starting a new date/account query.
    store.entity_page_caps = read_json(store.root / 'checkpoints/entity-page-caps.json', {})
    for task in tasks:
        size = states.get(task['id'], {}).get('page_size')
        if size is not None and size < task.get('page_size', 500):
            key = page_cap_key(task)
            store.entity_page_caps[key] = min(store.entity_page_caps.get(key, size), size)
    store.save('checkpoints/entity-page-caps.json', store.entity_page_caps)
    from gmx_local_relations import Registry, KEY_FILTERS
    relation_registry = Registry(tasks, states)
    store.relation_stats = {'proposal_keys_reused':0, 'batches_suppressed':0, 'residual_batches':0,
                            'meaning':'Operational proposal counts; reused means durably scheduled, not necessarily collected'}
    scope_policy = getattr(store, 'collection_policy', None)
    selected = lambda t: (not entities or t['entity'] in entities) and (not versions or t['protocol'] in versions) and (scope_policy is None or scope_policy.eligible(t))
    from gmx_local_header_routes import initialize as initialize_header_routes, service as header_service
    initialize_header_routes(store)
    queue = WorkQueue((t for t in tasks if selected(t)),
                      representative_batches_before_bulk=store.config.get('representative_batches_before_bulk'),
                      delivery_core_first=store.config.get('delivery_core_first', False),
                      service_key=lambda task: header_service(store, task, states.get(task['id'], {})))
    def enqueue(task, scope_context=None):
        with store.state_lock:
            return enqueue_locked(task, scope_context)
    def enqueue_locked(task, scope_context=None):
        if task['id'] in known:
            if task_query_signature(known[task['id']]) != task_query_signature(task):
                raise ValueError('Related task ID has conflicting payload')
            return
        if scope_policy is not None and scope_context is None and not scope_policy.eligible(task):
            store.append('_control/manifests/gmx-new-scope-deferrals.jsonl', {
                'task_id':task['id'], 'task_query_sha256':digest(task_query_signature(task).encode()),
                'scope_disposition':'deferred_by_revised_scope', 'reason':scope_policy.reason(task),
                'source_completion_claim':False, 'at_utc':utcnow()})
            return
        if task.get('protocol') == 'v2' and task['entity'] in KEY_FILTERS:
            plan = relation_registry.plan(task)
            store.relation_stats['proposal_keys_reused'] += len(plan['covered_keys'])
            if plan['task'] is None:
                store.relation_stats['batches_suppressed'] += 1
                return
            if plan['covered_keys']:
                store.relation_stats['residual_batches'] += 1
            task = plan['task']
            if task['id'] in known:
                # A failed identical query remains an explicit existing gap.
                # Never remove its validation failure merely to count it queued.
                return
        if scope_policy is not None and scope_context is not None:
            from gmx_local_scope import dependency_admission
            from gmx_local_scoped_io import ADMISSIONS, original_dependency
            task = original_dependency(store, task)
            admission = dependency_admission(scope_policy, scope_context['parent'], task,
                scope_context['raw_ref'], scope_context['raw_sha256'], reason=scope_context['reason'], rows=scope_context['rows'])
            store.append(ADMISSIONS, admission)
            scope_policy.register(admission)
        store.append('manifests/related-tasks.jsonl', task)
        known[task['id']] = task
        tasks.append(task)
        if scope_policy is not None:
            existing_checkpoint = read_json(store.root / store.checkpoint_path(task), {})
            if existing_checkpoint:
                states[task['id']] = existing_checkpoint
        relation_registry.register(task, states.get(task['id']))
        # Related records need to be reachable in this run even when the parent filter is active.
        queue.append(task)
        if global_reuse:
            global_reuse.register(task)
    global_reuse = None
    if store.config.get('global_accounting_reuse', False):
        from gmx_local_global_reuse import initialize
        global_reuse = initialize(store, tasks, states)
    claim_recovery = None
    if store.config.get('claim_receipt_collection', False):
        import gmx_local_claim_recovery as claim_recovery
        claim_recovery.initialize(store, tasks)
    if scope_policy is not None:
        from gmx_local_scoped_io import seed_accepted_dependencies
        seed_accepted_dependencies(store, tasks, states, enqueue)
    def auxiliary_due():
        return bool(global_reuse and global_reuse.due(states) or claim_recovery and claim_recovery.due(store, states))
    def refresh_auxiliary():
        if global_reuse:
            global_reuse.refresh(tasks, states, enqueue)
        if claim_recovery:
            claim_recovery.refill(store, tasks, enqueue)
    pages = chunks = 0
    delayed = {}
    retried_this_run = Counter()
    last_report = 0
    activity_signature = lambda: sum(cp.get('rows', 0) for key, cp in states.items()
        if known[key]['entity'] in ('positionChanges','tradeActions','vaultLogs'))
    last_discovery_rows = activity_signature()
    last_discovery_time = time.monotonic()
    def refresh_discovery():
        nonlocal last_discovery_rows, last_discovery_time
        from gmx_local_expand import expand
        result = expand(store, tasks)
        discovered = load_tasks(store)
        if store.config.get('erc20_boundary_collection', False):
            from gmx_local_transfer_plan import extend
            discovered, _ = extend(store, discovered)
        for task in discovered:
            if task['id'] not in known:
                known[task['id']] = task
                tasks.append(task)
                relation_registry.register(task)
                queue.append(task)
                if global_reuse:
                    global_reuse.register(task)
        last_discovery_rows = activity_signature()
        last_discovery_time = time.monotonic()
        print(canonical({'at':utcnow(), 'discovered_accounts':result['canonical_accounts'],
                         'new_account_tasks':result['account_tasks_newly_journalled'],
                         'new_shared_tasks':result['shared_tasks_newly_journalled']}), flush=True)
    def discovery_due(drained=False):
        return automatic_discovery and (drained or time.monotonic() - last_discovery_time >= 900) and (
            activity_signature() != last_discovery_rows and (drained or activity_signature() - last_discovery_rows >= 50000))
    workers = store.config.get('parallel_service_workers', 1)
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 4:
        raise ValueError('parallel_service_workers must be an integer from 1 through 4')
    if workers > 1 and max_pages is None and max_chunks is None and not store.offline:
        from gmx_local_parallel import run_services
        return run_services(store, tasks, states, known, queue, enqueue, relation_registry,
            runner_for=runner_for, refresh_discovery=refresh_discovery, discovery_due=discovery_due,
            snapshot=lambda current: progress(store,tasks,states,current), retry_deferred=retry_deferred, workers=workers,
            auxiliary_due=auxiliary_due, refresh_auxiliary=refresh_auxiliary)
    def ready_serial(candidate):
        if scope_policy is not None and not scope_policy.eligible(candidate):
            return False
        checkpoint = states.get(candidate['id'], {})
        if checkpoint.get('status') in ('complete','available_response_collected','available_evidence_reused','validation_failed','superseded_by_split','source_limited'):
            return False
        if checkpoint.get('status') == 'deferred' and not retry_deferred and not retried_this_run[candidate['id']]:
            return False
        deadline = max(checkpoint.get('retry_at', 0) or 0, store.service_retry_at.get(queue.service(candidate), 0))
        if deadline > time.time():
            delayed[candidate['id']] = (deadline, candidate)
            return False
        return True
    try:
        while True:
            for key in [key for key,(deadline,_) in delayed.items() if deadline <= time.time()]:
                queue.append(delayed.pop(key)[1])
            if automatic_discovery and (not queue and not delayed or time.monotonic() - last_discovery_time >= 900) and (
                activity_signature() != last_discovery_rows and (not queue and not delayed
                    or activity_signature() - last_discovery_rows >= 50000)):
                refresh_discovery()
            if auxiliary_due():
                refresh_auxiliary()
            if not queue and not delayed:
                break
            if max_pages is not None and pages >= max_pages or max_chunks is not None and chunks >= max_chunks:
                break
            if not queue:
                progress(store, tasks, states, 'waiting_for_source_backoff')
                time.sleep(min(15, max(0.1, min(value[0] for value in delayed.values())-time.time())))
                continue
            try:
                task = queue.popleft(eligible=ready_serial, count_dispatch=False)
            except IndexError:
                continue
            if max_pages is not None and pages >= max_pages or max_chunks is not None and chunks >= max_chunks:
                break
            effective_service = queue.service(task)
            store.active_service_tasks = {effective_service: task['id']}
            store.active_service_task_lists = {effective_service: [task['id']]}
            store.save('reports/current-task.json', {'status':'running', 'task_id':task['id'],
                'service':effective_service, 'logical_service':task['service'], 'started_at_utc':utcnow(),
                'active_service_tasks':dict(store.active_service_tasks),
                'active_service_task_lists':dict(store.active_service_task_lists)})
            if time.monotonic() - last_report > 45:
                progress(store, tasks, states, task['id'])
                last_report = time.monotonic()
            try:
                runner = runner_for(task)
                # Yield between page batches so a busy day cannot starve shared tables.
                from gmx_local_queue import dispatch_page_budget
                quantum = dispatch_page_budget(task)
                remaining = min(quantum, max_pages-pages) if max_pages is not None else quantum
                queue.mark_dispatched(task)
                cp, used = runner(store, task, enqueue, remaining)
                pages += used
                states[task['id']] = cp
                relation_registry.register(task, cp)
                if cp['status'] in ('complete', 'available_response_collected', 'available_evidence_reused'):
                    chunks += 1
                elif cp['status'] == 'active':
                    queue.append(task)
            except Deferred as exc:
                previous_pages = len(states.get(task['id'], {}).get('pages', []))
                cp = store.checkpoint(task)
                pages += max(0, len(cp.get('pages', [])) - previous_pages)
                cp.update(status='deferred', error=str(exc), retry_at=exc.retry_at)
                store.save_checkpoint(task, cp)
                states[task['id']] = cp
                relation_registry.register(task, cp)
                if exc.retry_at and retried_this_run[task['id']] < store.config.get('maximum_task_retry_cycles_per_run', 1):
                    retried_this_run[task['id']] += 1
                    delayed[task['id']] = (exc.retry_at, task)
                print('Deferred', task['id'], str(exc)[:240], flush=True)
            except (AssertionError, ValueError, KeyError) as exc:
                previous_pages = len(states.get(task['id'], {}).get('pages', []))
                cp = store.checkpoint(task)
                pages += max(0, len(cp.get('pages', [])) - previous_pages)
                cp.update(status='validation_failed', error=str(exc))
                store.save_checkpoint(task, cp)
                states[task['id']] = cp
                relation_registry.register(task, cp)
                print('Validation gap', task['id'], str(exc)[:240], flush=True)
            if time.monotonic() - last_report > 45:
                result = progress(store, tasks, states, task['id'])
                print(canonical({'at':utcnow(), 'rows':result['accepted_rows'], 'pages':result['accepted_pages'], 'queue':result['queue_counts']}), flush=True)
                last_report = time.monotonic()
    finally:
        if 'task' in locals():
            path = store.root / store.checkpoint_path(task)
            if path.exists():
                states[task['id']] = read_json(path)
        store.active_service_tasks = {}
        store.active_service_task_lists = {}
        progress(store, tasks, states)
        store.save('reports/current-task.json', {'status':'checkpointed','active_service_tasks':{},
            'active_service_task_lists':{},'updated_at_utc':utcnow()})
    return pages, chunks


def verify(store, tasks, *, report_path='reports/offline-verification.json'):
    checked = rows = 0
    indexed_witnesses = indexed_source_rows = 0
    global_reuse_records = []
    indexed_task_lookup = {task['id']: task for task in tasks if task.get('dialect') == 'indexed_config_logs'}
    import pyarrow.parquet as pq
    for task in tasks:
        path = store.root / store.checkpoint_path(task)
        if not path.exists():
            continue
        cp = read_json(path)
        if cp.get('global_accounting_reuse'):
            global_reuse_records.append((task, cp))
            continue
        if task.get('dialect') == 'indexed_config_logs':
            from gmx_local_indexed_rules_runner import verify_checkpoint
            result = verify_checkpoint(store, task, cp, scheduled_tasks=indexed_task_lookup)
            checked += result['pages']; rows += result['rows']
            indexed_witnesses += result['witnesses']
            indexed_source_rows += result.get('retained_source_rows', 0)
            continue
        previous = ''
        seen_ids = set()
        tally = 0
        last_response = None
        new_header_rows = []
        previous_block = cp.get('from_block')
        for page in cp.get('pages', []):
            raw = (store.root / page['raw_ref']).read_bytes()
            assert digest(raw) == page['raw_sha256'], page['raw_ref']
            envelope = json.loads(gzip.decompress(raw))
            assert digest(envelope['body'].encode()) == envelope['body_sha256']
            response = json.loads(envelope['body'])
            last_response = response
            if task['dialect'] == 'rpc_headers' and cp.get('header_reuse_plan'):
                from gmx_local_header_reuse import parse_page
                source_rows = parse_page(store, task, page, envelope)
                new_header_rows.extend(source_rows)
            elif task['dialect'] in ('http_charts','squid_counts','rpc_headers','rpc_transactions'):
                source_rows = module_for(task).parse(task, response)
                if task['dialect'] == 'rpc_transactions':
                    from gmx_local_recovery import validate_tickets
                    validate_tickets(store, task, source_rows)
            elif task['dialect'] == 'explorer_transactions':
                module = module_for(task)
                effective = {**task, 'from_block':cp['from_block'], 'to_block_exclusive':cp['to_block_exclusive']}
                assert page['cursor_before'] == previous, 'Explorer cursor does not continue prior page'
                expected_url = module.query(effective, previous or {}, task['page_size'])
                assert page['query_url'] == envelope['url'] == expected_url, 'Explorer request URL differs from verified bounds/cursor'
                assert envelope['method'] == 'GET' and envelope['request'] is None
                source_rows = module.parse(effective, response)
                pagination = module.validate_page(effective, source_rows, previous or {}, task['page_size'])
                assert pagination == page['explorer_pagination']
                assert page['cursor_after'] == pagination['next_cursor']
                ids = {row['id'] for row in source_rows}
                assert not seen_ids.intersection(ids), 'Explorer repeats source identities across pages'
                seen_ids.update(ids)
                previous = page['cursor_after']
            elif task['dialect'] == 'rpc_logs':
                from gmx_local_log_fallback import verify_page
                native_logs = verify_page(store, task, page, envelope)
                assert page['from_block'] == previous_block, 'Gap or overlap in retained RPC block ranges'
                assert page['cursor_before'] == previous, 'RPC cursor does not continue prior committed page'
                assert page['to_block_exclusive'] > page['from_block']
                assert page['cursor_after'] == str(page['to_block_exclusive'])
                previous_block = page['to_block_exclusive']
                previous = page['cursor_after']
                source_rows = [{**log, 'id': f"{log['transactionHash'].lower()}:{int(log['logIndex'],16)}"} for log in native_logs]
                module_for(task).validate_logs(task, native_logs, page['from_block'], page['to_block_exclusive'])
            else:
                source_rows = source_graphql_rows(task, response)
                ids = validate_page(task, source_rows, previous)
                assert not seen_ids.intersection(ids), 'Source ID repeated across saved pages'
                seen_ids.update(ids)
                previous = ids[-1] if ids else previous
            assert len(source_rows) == page['rows']
            parts = page.get('parquet_parts')
            if parts is None:
                parts = [{'path': page['parquet_ref'], 'sha256': page['parquet_sha256'], 'rows':page['rows']}] if page.get('parquet_ref') else []
            normalization_version = page_normalization_version(task, page)
            source_task = task
            if task.get('dialect') == 'rpc_headers':
                from gmx_local_header_routes import page_task
                source_task = page_task(store, task, page)
            groups = partitioned_rows(task, analysis_rows(source_task, source_rows, page['raw_ref'], normalization_version))
            assert sum(part['rows'] for part in parts) == page['rows']
            assert len(groups) == len(parts)
            for part in parts:
                table_path = store.root / part['path']
                assert digest(table_path.read_bytes()) == part['sha256'], part['path']
                assert pq.read_metadata(table_path).num_rows == part['rows']
                partition = next((key for key in groups if '/' + key + '/' in part['path']), None)
                assert partition is not None
                rebuilt = parquet_bytes(groups[partition])
                assert digest(rebuilt) == part['sha256'], 'Offline Parquet rebuild differs'
            tally += page['rows']
            checked += 1
        assert tally == cp['rows']
        if task['dialect'] == 'rpc_logs' and cp.get('pages'):
            assert previous_block == cp['next_block'] and previous == cp['cursor']
            assert previous_block <= cp['to_block_exclusive']
            if cp.get('status') == 'complete':
                assert previous_block == cp['to_block_exclusive'], 'Complete RPC range is missing its terminal blocks'
        if task['dialect'] == 'explorer_transactions' and cp.get('pages'):
            assert cp['cursor'] == previous
            if cp.get('status') == 'complete':
                assert pagination['complete'] and cp['terminal_successful_short_page']
            if cp.get('status') == 'superseded_by_split':
                assert pagination['split_required']
                expected_children = module.split_tasks(effective)
                assert cp['split_children'] == [child['id'] for child in expected_children]
                task_map = {child['id']: child for child in tasks}
                assert all(child['id'] in task_map and task_query_signature(child) == task_query_signature(task_map[child['id']]) for child in expected_children)
            if cp.get('status') == 'source_limited':
                assert pagination['split_required'] and effective['to_block_exclusive'] == effective['from_block'] + 1
                assert cp.get('error') == 'single_block_explorer_cap'
        if cp.get('status') == 'complete' and task['dialect'] not in ('rpc_logs','http_charts','squid_counts','rpc_headers','rpc_transactions','explorer_transactions'):
            assert cp.get('terminal_empty_page') or cp.get('terminal_connection')
            if cp.get('terminal_connection'):
                witness = cp.get('terminal_witness')
                if witness:
                    raw = (store.root / witness['raw_ref']).read_bytes()
                    assert digest(raw) == witness['raw_sha256']
                    env = json.loads(gzip.decompress(raw))
                    assert digest(env['body'].encode()) == env['body_sha256']
                    response = json.loads(env['body'])
                    old = cp['pages'][witness['revalidated_page']]
                    oldenv = json.loads(gzip.decompress((store.root / old['raw_ref']).read_bytes()))
                    assert [r['id'] for r in source_graphql_rows(task,response)] == [r['id'] for r in source_graphql_rows(task,json.loads(oldenv['body']))]
                else:
                    response = last_response
                parsed = module_for(task).connection_page(response)
                assert not parsed['has_next'] and parsed['total_original'] == tally
            if cp.get('count_before') is not None:
                assert tally == cp['count_before'] == cp['count_latest']
        if task['dialect'] == 'rpc_headers' and cp.get('header_reuse_plan'):
            from gmx_local_header_reuse import verify_checkpoint
            verify_checkpoint(store, task, cp, new_header_rows)
        elif cp.get('status') == 'available_evidence_reused':
            raise ValueError('Reused evidence status requires an authenticated header plan')
        elif cp.get('status') == 'available_response_collected':
            assert len(cp['pages']) == 1
            assert module_for(task).coverage(task, source_rows) == cp['coverage']
        rows += tally
    global_reuse_result = {}
    if global_reuse_records:
        from gmx_local_global_reuse import verify_many
        global_reuse_result = verify_many(store, global_reuse_records, {task['id']:task for task in tasks})
        checked += global_reuse_result['pages']; rows += global_reuse_result['rows']
    result = {'verified_at_utc':utcnow(), 'pages':checked, 'rows':rows, 'network_requests':0}
    if global_reuse_result:
        result['global_accounting_reuse'] = global_reuse_result
    if indexed_task_lookup:
        result.update(indexed_response_witnesses=indexed_witnesses,
                      indexed_retained_source_rows=indexed_source_rows,
                      indexed_source_rows_are_not_unique_across_parent_child_ranges=True)
    store.save(report_path, result)
    print(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, default=Path('/Users/daniel/Datasets/gmx-arbitrum'))
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('inventory')
    p.add_argument('--versions', nargs='+', choices=['v1','v2','shared'], default=['v2','v1','shared'])
    p = sub.add_parser('run')
    p.add_argument('--versions', nargs='+', choices=['v1','v2','shared','chain'])
    p.add_argument('--entities', nargs='+')
    p.add_argument('--max-pages', type=int)
    p.add_argument('--max-chunks', type=int)
    p.add_argument('--retry-deferred', action='store_true')
    p.add_argument('--offline', action='store_true')
    sub.add_parser('verify')
    sub.add_parser('status')
    sub.add_parser('prepare')
    sub.add_parser('report')
    sub.add_parser('expand')
    sub.add_parser('prepare-acquired')
    sub.add_parser('prepare-transfers')
    sub.add_parser('plan-transfers')
    sub.add_parser('estimate')
    sub.add_parser('compact')
    args = parser.parse_args()
    if args.command == 'status':
        print(json.dumps(read_json(args.data_root / 'reports/progress.json'), indent=2))
        return
    store = Store(args.data_root, offline=getattr(args,'offline',False) or args.command in ('verify','prepare','report','expand','prepare-acquired','prepare-transfers','plan-transfers','estimate','compact'))
    with store.lock():
        if args.command == 'inventory':
            tasks = create_inventory(store, args.versions)
            print(json.dumps({'tasks':len(tasks), 'by_entity':dict(Counter(t['protocol']+':'+t['entity'] for t in tasks))},indent=2))
        elif args.command == 'run':
            tasks = load_tasks(store)
            if not tasks:
                raise RuntimeError('Run inventory first')
            run(store, tasks, args.max_pages, args.max_chunks, args.entities, args.versions, args.retry_deferred)
        elif args.command == 'verify':
            verify(store, load_tasks(store))
        elif args.command == 'prepare':
            from gmx_local_prepare import prepare
            store.guard(512 * 1024 * 1024)
            result = prepare(store.root, Path(store.config['reference_root']))
            print(json.dumps({'manifest':'manifests/reference-preparation.json','status':result['status']},indent=2))
            from gmx_local_v1_prepare import prepare_v1_reference
            result = prepare_v1_reference(store.root, Path(store.config['reference_root']))
            print(json.dumps({'manifest':'manifests/reference-v1-preparation.json','parquet_bytes':result['parquet_bytes']},indent=2))
        elif args.command == 'expand':
            from gmx_local_expand import expand
            result = expand(store, load_tasks(store))
            print(json.dumps({key:value for key,value in result.items() if key in (
                'status','canonical_accounts','account_tasks_newly_journalled','shared_tasks_newly_journalled','selection_rule')},indent=2))
        elif args.command == 'prepare-acquired':
            from gmx_local_acquired_prepare import prepare_acquired
            tasks = load_tasks(store)
            result = prepare_acquired(store, tasks)
            print(json.dumps({'manifest':'manifests/acquired-preparation.json','status':result.get('status')},indent=2))
            from gmx_local_v1_acquired_prepare import prepare_v1_acquired
            result = prepare_v1_acquired(store, tasks)
            print(json.dumps({'manifest':'manifests/acquired-v1-preparation.json','status':result.get('status')},indent=2))
        elif args.command == 'prepare-transfers':
            from gmx_local_transfer_prepare import prepare
            result = prepare(store, load_tasks(store))
            print(json.dumps({key:result.get(key) for key in ('status','generation','summary')},indent=2))
        elif args.command == 'plan-transfers':
            from gmx_local_transfer_plan import extend
            _, result = extend(store, load_tasks(store))
            print(json.dumps({key:value for key,value in result.items() if key != 'input_parts'},indent=2))
        elif args.command == 'estimate':
            from gmx_local_estimate import estimate
            result = estimate(store, load_tasks(store))
            print(json.dumps({'report':'reports/v2-activity-estimate.json','status':result.get('status')},indent=2))
        elif args.command == 'compact':
            from gmx_local_compact import compact
            result = compact(store.root, store=store)
            print(json.dumps({key:result.get(key) for key in ('status','generation','manifest_path','input_rows','source_value_versions','unique_source_identities','output_bytes')},indent=2))
        elif args.command == 'report':
            from gmx_local_report import report
            store.guard(512 * 1024 * 1024)
            result = report(store.root, Path(store.config['reference_root']))
            print(json.dumps({key:result.get(key) for key in ('report_started_at_utc','task_status_counts','committed_parquet_parts','overlap_reference_and_acquisition')},indent=2))


if __name__ == '__main__':
    try:
        main()
    except (DiskReserveError, KeyboardInterrupt, CollectionStopped) as exc:
        print('Stopped cleanly with durable checkpoints:', exc, file=sys.stderr)
        raise SystemExit(2)
