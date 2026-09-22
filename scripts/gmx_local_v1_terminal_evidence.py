"""Bounded offline V1 terminal calldata/gap inventory, without inferred key links.

The actual targeted calls inspected so far use unverified outer-call layouts.
This records evidence and exact missing corroboration. It never promotes an end
index, event ordering, time proximity or a calldata candidate to a request link.
Call prepare(store,tasks) under the caller's destination lock; no network is used.
"""
from collections import Counter, defaultdict
from types import SimpleNamespace
import argparse
import fcntl
import os
import shutil
import gzip
import json
from pathlib import Path

import gmx_local_transactions as transactions
import gmx_local_v1_history as history
from gmx_local_store import canonical
from gmx_local_transfer_prepare import checked, file_hash, sha

POINTER = 'manifests/v1-terminal-calldata-evidence.json'
TICKET_JOURNAL = 'manifests/transaction-evidence-tickets.jsonl'
LIMITATIONS = [
    'diagnostic_snapshot_of_acquired_targeted_transactions_not_complete_request_history',
    'terminal_event_ids_are_ticket_references_not_a_successful_request_key_join',
    'outer_nonrouter_call_layout_and_historical_callee_implementation_unverified',
    'batch_end_index_not_request_key_queue_contents_require_separate_proof',
    'event_order_account_similarity_and_time_proximity_never_supply_missing_keys',
    'receipt_success_terminal_membership_and_historical_runtime_not_inferred_from_calldata',
    'no_refund_native_delivery_account_equity_or_request_time_training_eligibility_claim',
]


def source_semantics():
    bundle = history.source_bundle()
    router = next(source for source in bundle['sources'] if source['path'] == 'contracts/core/PositionRouter.sol')
    feed = next(source for source in bundle['sources'] if source['path'] == 'contracts/oracle/FastPriceFeed.sol')
    # These are statements about pinned repository code, not deployed instances.
    required = ['bytes32 key = increasePositionRequestKeys[index];',
                'bytes32 key = decreasePositionRequestKeys[index];',
                'if (!_wasExecuted) { break; }', 'try this.cancelIncreasePosition(key, _executionFeeReceiver)']
    if not all(fragment in router['body'] for fragment in required):
        raise ValueError('Pinned PositionRouter queue semantics no longer match')
    return {'source_bundle_sha256': history.BUNDLE_SHA256,
        'router_source_sha256': router['sha256'], 'router_source_url': router['url'],
        'fast_feed_source_sha256': feed['sha256'], 'fast_feed_source_url': feed['url'],
        'repository_queue_semantics': 'array membership plus start/end pointers; execution may stop or fall back to cancellation',
        'observed_outer_callee_layouts_verified': False,
        'required_next_evidence': ['versioned callee ABI/runtime for each observed outer contract/selector',
            'if batching: complete request creation/queue state and execute/cancel/removal replay, or exact successful internal-call evidence',
            'exact matching native terminal event/receipt before any request-key linkage'],
        'historical_runtime_applicability_verified': False}


def _journal(root, tolerate_incomplete_tail=False):
    path = Path(root) / TICKET_JOURNAL
    if not path.exists():
        return [], None, 0
    body = path.read_bytes()
    omitted = 0
    if body and not body.endswith(b'\n'):
        if not tolerate_incomplete_tail:
            raise ValueError('Finish/recover the terminal evidence ticket journal before preparation')
        boundary = body.rfind(b'\n') + 1
        omitted = len(body) - boundary
        body = body[:boundary]
    rows = [transactions.ticket(json.loads(line)) for line in body.splitlines() if line.strip()]
    return rows, sha(body), omitted


def classify(task, native, tickets, task_registry=None):
    """Describe candidate evidence only. This function never proves a key link."""
    tx = transactions._hash(native['hash'])
    transactions._validate_result(task, native, tx)
    selected = [transactions.ticket(item) for item in tickets
                if item.get('reason') == 'v1_terminal_request_key' and item.get('transaction_hash', '').lower() == tx]
    if not selected:
        return None
    transactions.validate_ticket_rows(selected, task, [native])
    decoded = transactions.decode_calldata(native)
    destination = (native.get('to') or '').lower() or None
    if destination not in transactions.ROUTERS:
        reason = 'outer_nonrouter_call_layout_unverified'
    elif decoded['calldata_decode_status'] == 'keeper_batch_end_index_not_request_key':
        reason = 'batch_queue_membership_unresolved'
    elif decoded['calldata_decode_status'] == 'direct_request_key':
        reason = 'direct_key_candidate_needs_native_terminal_and_receipt_corroboration'
    else:
        reason = 'router_calldata_layout_unresolved'
    registry = task_registry or {}
    emitters = set()
    for item in selected:
        origin = registry.get(item.get('source_task_id'), {})
        if origin.get('source_module') == 'gmx_local_v1_history' and origin.get('contract_family') == 'PositionRouter':
            emitters.add(origin['address'].lower())
    fixtures = [item for item in history.source_bundle()['receipt_fixtures']
                if item['family'] == 'PositionRouter' and item['expected_event_name'] in transactions.TERMINALS
                and item['receipt_transaction_hash'].lower() == tx]
    for fixture in fixtures:
        emitters.add(fixture['log']['address'].lower())
    raw = {key: value for key, value in native.items() if key != 'id'}
    return {'transaction_hash': tx, 'chain_id': 42161, 'native_transaction_id': '42161:transaction:' + tx,
        'block_hash': native['blockHash'].lower(), 'block_number': int(native['blockNumber'], 16),
        'transaction_index': int(native['transactionIndex'], 16), 'timestamp': None,
        'sender': native['from'].lower(), 'outer_destination': destination, 'selector': decoded['selector'],
        'input_raw': native['input'], 'value_wei_raw': str(int(native['value'], 16)),
        'source_raw_json': canonical(raw), 'native_response_sha256': sha(canonical(raw).encode()),
        'calldata_decode_status': decoded['calldata_decode_status'], 'identity_gap': reason,
        'candidate_request_key': decoded['request_key'], 'candidate_batch_end_index_raw': decoded['batch_end_index_raw'],
        'linked_request_key': None, 'request_identity_link_verified': False,
        'native_terminal_event_corroborated': False, 'successful_receipt_corroborated': False,
        'ticket_transaction_anchors_consistent': True,
        'terminal_event_source_ids_json': canonical(sorted({item['source_id'] for item in selected if item.get('source_id')})),
        'terminal_source_task_ids_json': canonical(sorted({item['source_task_id'] for item in selected if item.get('source_task_id')})),
        'terminal_emitter_candidates_json': canonical(sorted(emitters)),
        'terminal_evidence_tickets_json': canonical(sorted(selected, key=lambda item: item['id'])),
        'retained_terminal_fixture_refs_json': canonical([{'event_name': item['expected_event_name'],
             'source_ref': item['reference_path'], 'source_sha256': item['reference_sha256'],
             'native_log_id': f"42161:{tx}:{int(item['log']['logIndex'],16)}"} for item in fixtures]),
        'historical_runtime_applicability_verified': False, 'canonical_header_verified': False,
        'native_refund_verified': False, 'complete_account_cash_flows': False}


def _page(store, task, page):
    import pyarrow.parquet as pq
    raw = checked(store.root, page['raw_ref'], page.get('raw_sha256'))
    envelope = json.loads(gzip.decompress(raw.read_bytes()))
    payload = transactions.payload(task)
    fingerprint = sha(canonical({'url': task['url'], 'method': 'POST', 'payload': payload}).encode())
    if (envelope.get('success') is not True or envelope.get('status') != 200 or envelope.get('truncated')
            or envelope.get('url') != task['url'] or envelope.get('method') != 'POST'
            or envelope.get('request') != payload or envelope.get('request_fingerprint') != fingerprint):
        raise ValueError('Targeted terminal transaction request binding differs')
    body = envelope['body'].encode()
    if sha(body) != envelope.get('body_sha256') or len(body) != envelope.get('response_bytes'):
        raise ValueError('Targeted terminal transaction inner body differs')
    rows = transactions.parse(task, json.loads(body))
    parts = page.get('parquet_parts') or ([{'path': page['parquet_ref'], 'sha256': page.get('parquet_sha256'), 'rows': page['rows']}] if page.get('parquet_ref') else [])
    if len(rows) != page['rows'] or sum(part['rows'] for part in parts) != page['rows']:
        raise ValueError('Targeted terminal transaction committed row counts differ')
    expected = {row['hash'].lower(): {key: value for key, value in row.items() if key != 'id'} for row in rows}
    seen = set()
    for part in parts:
        path = checked(store.root, part['path'], part.get('sha256'))
        table = pq.ParquetFile(path)
        if table.metadata.num_rows != part['rows']:
            raise ValueError('Targeted terminal transaction Parquet count differs')
        for row in table.read(use_threads=False).to_pylist():
            native = json.loads(row['source_raw_json'])
            tx = native['hash'].lower()
            if tx in seen or tx not in expected or native != expected[tx]:
                raise ValueError('Terminal transaction Parquet native result differs')
            if (row.get('source_ref') != page['raw_ref'] or row.get('source_task_id') != task['id']
                    or row.get('transaction_hash') != tx or row.get('block_hash') != native['blockHash'].lower()
                    or int(row['block_number']) != int(native['blockNumber'], 16)):
                raise ValueError('Terminal transaction Parquet provenance differs')
            seen.add(tx)
    if seen != set(expected):
        raise ValueError('Terminal transaction Parquet membership differs')
    return rows, parts


def inventory(store, tasks):
    """Read-only bounded snapshot; writes occur only in prepare after validation."""
    limit = store.config.get('v1_terminal_evidence_maximum_pages', 512)
    if type(limit) is not int or not 1 <= limit <= 4096:
        raise ValueError('Terminal evidence snapshot page limit must be 1 through 4096')
    tasks = list(tasks)
    task_registry = {task['id']: task for task in tasks}
    tickets, journal_sha, ticket_tail_bytes = _journal(store.root, getattr(store, 'read_only_snapshot', False))
    tickets += [item for task in tasks for item in task.get('evidence_tickets', [])]
    selected = {transactions.ticket(item)['id']: transactions.ticket(item) for item in tickets
                if item.get('reason') == 'v1_terminal_request_key'}
    by_tx = defaultdict(list)
    for item in selected.values():
        by_tx[item['transaction_hash']].append(item)
    target_hashes = set(by_tx)
    pages = []
    for task in tasks:
        if task.get('source_module') != 'gmx_local_transactions' or task.get('evidence_kind') != 'transaction':
            continue
        if not set(task['transaction_hashes']) & target_hashes:
            continue
        path = store.root / store.checkpoint_path(task)
        cp = json.loads(path.read_text()) if path.exists() else {}
        if cp.get('pages') and cp.get('task_fingerprint') != sha(canonical(task).encode()):
            raise ValueError('Terminal transaction task fingerprint changed')
        for page in cp.get('pages', []):
            pages.append((task, page))
    pages.sort(key=lambda pair: (pair[0]['id'], pair[1]['raw_ref']))
    rows, occurrences, sources = {}, [], []
    for task, page in pages[:limit]:
        native_rows, parts = _page(store, task, page)
        sources.append({'task_id': task['id'], 'task_sha256': sha(canonical(task).encode()),
            'raw_ref': page['raw_ref'], 'raw_sha256': page['raw_sha256'], 'parquet_parts': parts})
        for index, native in enumerate(native_rows):
            row = classify(task, native, by_tx.get(native['hash'].lower(), []), task_registry)
            if row is None:
                continue
            key = (row['transaction_hash'], row['native_response_sha256'])
            rows[key] = row
            occurrences.append({'transaction_hash': key[0], 'native_response_sha256': key[1],
                'source_ref': page['raw_ref'], 'source_sha256': page['raw_sha256'], 'source_task_id': task['id'],
                'source_parsed_row_index': index, 'source_rpc_id': index + 1,
                'parquet_parts_json': canonical(parts)})
    values = sorted(rows.values(), key=lambda row: (row['block_number'], row['transaction_index'], row['transaction_hash'], row['native_response_sha256']))
    observed = {row['transaction_hash'] for row in values}
    counts = Counter(row['identity_gap'] for row in values)
    callee_counts = Counter((row['outer_destination'], row['selector'], row['identity_gap']) for row in values)
    return {'rows': values, 'occurrences': occurrences,
        'callee_groups': [{'outer_destination': key[0], 'selector': key[1], 'identity_gap': key[2], 'native_response_versions': value}
                          for key, value in sorted(callee_counts.items(), key=lambda item: str(item[0]))],
        'summary': {'terminal_reason_tickets': len(selected), 'ticketed_transaction_hashes': len(by_tx),
            'observed_transaction_hashes': len(observed), 'native_transaction_response_versions': len(values),
            'source_occurrences': len(occurrences), 'linked_request_keys': 0,
            'eligible_committed_pages': len(pages), 'examined_committed_pages': min(len(pages), limit),
            'omitted_committed_pages_due_to_cap': max(0, len(pages)-limit),
            'ticketed_hashes_not_observed_in_snapshot': len(set(by_tx)-observed), 'identity_gap_counts': dict(counts),
            'omitted_incomplete_ticket_journal_tail_bytes': ticket_tail_bytes},
        'sources': sources, 'source_root': str(store.root), 'ticket_journal_sha256': journal_sha, 'maximum_pages': limit,
        'source_semantics': source_semantics(), 'limitations': LIMITATIONS}


def _write(store, generation, table, index, rows):
    import pyarrow as pa
    import pyarrow.parquet as pq
    keys = sorted({key for row in rows for key in row})
    expected = [{key: row.get(key) for key in keys} for row in rows]
    columns = {}
    for key in keys:
        values = [row[key] for row in expected]
        columns[key] = pa.array(values, type=pa.string()) if all(value is None for value in values) else pa.array(values)
    output = pa.BufferOutputStream()
    pq.write_table(pa.table(columns), output, compression='zstd', use_dictionary=True)
    body = output.getvalue().to_pybytes()
    relative = f'derived/v1_terminal_evidence/generations/{generation}/{table}/{index:06d}.parquet'
    store.write_bytes(relative, body, immutable=True)
    path = checked(store.root, relative, sha(body))
    if pq.ParquetFile(path).read(use_threads=False).to_pylist() != expected:
        raise ValueError('Terminal evidence Parquet round trip differs')
    return {'path': relative, 'sha256': sha(body), 'rows': len(rows), 'bytes': len(body), 'table': table}


def _publish(store, result):
    implementation = {'implementation_sha256': file_hash(__file__),
        'transaction_adapter_sha256': file_hash(transactions.__file__), 'history_adapter_sha256': file_hash(history.__file__)}
    fingerprint = {**implementation, 'source_root': result['source_root'], 'sources': result['sources'],
                   'journal_sha256': result['ticket_journal_sha256'], 'maximum_pages': result['maximum_pages'],
                   'source_semantics': result['source_semantics'], 'task_snapshot': result.get('task_snapshot')}
    generation = sha(canonical(fingerprint).encode())[:24]
    result = dict(result)
    native_rows = [{key: value for key, value in row.items() if key not in ('input_raw', 'source_raw_json')}
                   for row in result.pop('rows')]
    files = []
    for table, values in [('v1_terminal_calldata', native_rows),
                          ('v1_terminal_calldata_occurrences', result.pop('occurrences')),
                          ('v1_terminal_callee_gaps', result.pop('callee_groups'))]:
        for index in range(0, len(values), 1000):
            part = _write(store, generation, table, index//1000, values[index:index+1000])
            if part: files.append(part)
    manifest = {'status': 'partial_v1_terminal_calldata_gap_inventory', 'generation': generation,
        'files': files, **result, **implementation, 'network_requests': 0,
        'native_payload_storage': 'Original immutable raw responses; occurrence source refs, SHA-256 and RPC IDs locate exact native payloads. Full calldata and source JSON are not duplicated here.',
        'request_identity_links_complete': False, 'native_cash_or_refunds_reconciled': False}
    relative = f'derived/v1_terminal_evidence/generations/{generation}/manifest.json'
    store.write_bytes(relative, (canonical(manifest)+'\n').encode(), immutable=True)
    store.save(POINTER, {**manifest, 'generation_manifest_ref': relative,
                        'generation_manifest_sha256': file_hash(store.root/relative)})
    return manifest


def prepare(store, tasks):
    """Publish inside the caller's existing destination lock, when desired."""
    with store.state_lock:
        store.guard(32 * 1024 * 1024)
        return _publish(store, inventory(store, tasks))


class _Output:
    """Separate diagnostic output only; never opens the collection lock or cache."""
    def __init__(self, root, config, maximum_bytes):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.maximum_bytes = maximum_bytes
        self.stored = sum(path.stat().st_size for path in self.root.rglob('*') if path.is_file())

    def guard(self, amount):
        volume = shutil.disk_usage(self.root)
        reserve = max(self.config.get('minimum_free_bytes', 0), int(volume.total * self.config.get('reserve_disk_fraction', 0)))
        if self.stored + amount > self.maximum_bytes or volume.free - amount < reserve:
            raise RuntimeError('Diagnostic output would cross its byte allowance or disk reserve')

    def write_bytes(self, relative, body, immutable=False):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root): raise ValueError('Diagnostic output path escapes output root')
        if path.exists() and immutable:
            if path.read_bytes() != body: raise ValueError('Immutable diagnostic output differs')
            return
        self.guard(len(body) + 8192)
        old = path.stat().st_size if path.exists() else 0
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + '.tmp')
        with temporary.open('wb') as stream:
            stream.write(body); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try: os.fsync(directory)
        finally: os.close(directory)
        self.stored += len(body) - old

    def save(self, relative, value):
        self.write_bytes(relative, (canonical(value)+'\n').encode())


def snapshot_to(data_root, output_dir, *, maximum_pages=512, maximum_output_bytes=256*1024**2):
    """Pin committed source descriptors, then write only outside the live dataset."""
    data_root, output_dir = Path(data_root).resolve(), Path(output_dir).resolve()
    if output_dir.is_relative_to(data_root):
        raise ValueError('Read-only snapshot output must be outside the live dataset')
    if type(maximum_output_bytes) is not int or maximum_output_bytes <= 0:
        raise ValueError('Diagnostic output allowance must be positive bytes')
    config_bytes = (data_root/'config.json').read_bytes()
    config = json.loads(config_bytes)
    config = {**config, 'v1_terminal_evidence_maximum_pages': maximum_pages}
    task_files = []
    tasks = []
    for relative in ('checkpoints/inventory.json', 'manifests/related-tasks.jsonl'):
        path = data_root / relative
        if not path.exists(): continue
        body = path.read_bytes(); omitted = 0
        if relative.endswith('.jsonl'):
            if body and not body.endswith(b'\n'):
                boundary = body.rfind(b'\n')+1; omitted = len(body)-boundary; body = body[:boundary]
            rows = [json.loads(line) for line in body.splitlines() if line.strip()]
        else: rows = json.loads(body)
        tasks.extend(rows)
        task_files.append({'source_ref': relative, 'complete_prefix_sha256': sha(body), 'omitted_incomplete_tail_bytes': omitted})
    registry = {}
    for task in tasks:
        if task['id'] in registry and registry[task['id']] != task:
            raise ValueError('Conflicting task versions in source snapshot')
        registry[task['id']] = task
    reader = SimpleNamespace(root=data_root, config=config, read_only_snapshot=True,
        checkpoint_path=lambda task: 'checkpoints/chunks/'+sha(task['id'].encode())+'.json')
    # inventory pins page hashes/parts from checkpoint snapshots before reading
    # their immutable raw files; later newly committed pages are simply outside it.
    result = inventory(reader, list(registry.values()))
    result['task_snapshot'] = {'config_sha256': sha(config_bytes), 'files': task_files,
                               'read_only_live_dataset': True, 'collector_pause_required': False}
    writer = _Output(output_dir, config, maximum_output_bytes)
    with (output_dir/'.terminal-evidence-output.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _publish(writer, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--maximum-pages', type=int, default=512)
    parser.add_argument('--maximum-output-bytes', type=int, default=256*1024**2)
    args = parser.parse_args()
    result = snapshot_to(args.data_root, args.output_dir, maximum_pages=args.maximum_pages,
                         maximum_output_bytes=args.maximum_output_bytes)
    print(json.dumps({'status': result['status'], 'generation': result['generation'],
                      'manifest': str(Path(args.output_dir).resolve()/POINTER),
                      'summary': result['summary']}, indent=2))


if __name__ == '__main__': main()
