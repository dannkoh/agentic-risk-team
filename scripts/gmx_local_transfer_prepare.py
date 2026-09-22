"""Incremental offline ERC20 evidence from selected original/committed receipts.

Call prepare(store, tasks) inside the caller's exclusive destination lock. Raw
sources stay intact. Immutable delta generations preserve physical log versions
and source occurrences separately; the pointer manifest is published last. This
is receipt-contained token evidence, not complete account cash or native delivery.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import shutil

import gmx_local_transactions as transactions
from gmx_local_retained_transactions import _rpc_ids
from gmx_local_acquired_prepare import spill_cap_bytes
from gmx_local_store import canonical, disk_usage, parquet_bytes

POINTER = 'manifests/transfer-evidence-preparation.json'
REFERENCE_SOURCES = (
    ('.local/gmx-audit/v1/evidence/request-ledger.json',
     '7fc33c0b3741a05c38ed2132b968553d30c4a43bc11b61f9c1098e53a1423d31', None, 'v1'),
    ('.local/gmx-audit/v2/evidence/013-cohort-receipts-0.request.json', '03f36802b628639a46f5293beaf9cd7ea1dbe11b37cc9ed984246b60e479899f', '86af8a62071e863ee751c8dd471b63b9ede7af4a5957680b37b956771f5f4bf1', 'v2'),
    ('.local/gmx-audit/v2/evidence/014-cohort-receipts-10.request.json', '0cd159ed928e309615ae880bd3dbae1d1879ab6cdd6672ab3506ae6beb729c60', '5184f4de88cb2937470657df7e07ffaf93c6faa049e30578d50222758d5aa20e', 'v2'),
    ('.local/gmx-audit/v2/evidence/015-cohort-receipts-20.request.json', '7e280590c1cd5d64fcec3fe99103400fc0d9243ebe4d5df40cdbc04ab1f0035e', '41cae4bfdb96b676a3bfe262d331eecb860d01b247d16235c8dad34cad50d0e1', 'v2'),
    ('.local/gmx-audit/v2/evidence/029-claim-receipts.request.json', '8f41db06cec49948b80f64fefcdf947d2ee501df8573568080c6f233c95a0db0', 'b94083133a4d6e996615e108742262683a8780dc8f9d72b8bcc6c7c0d599e1fd', 'v2'),
    ('.local/gmx-audit/v2/evidence/042-prior-oracle-header-receipt.request.json', 'b01abb55255ff140cdc6b7239746d0df15db0d4d3f934f839a3ababaef7807e2', '2beee010f3a968e9bc6e985fff0d9064a03975cc652afeeab05cd20742cce405', 'v2'),
    ('.local/gmx-audit/v2/evidence/054-cohort-receipts-20.request.json', 'a54abc1e886c4f516cdb20d8dfe0ececc5d921ba5c4b65de2f87432ea1ec1301', '4d6a8a79905ededf6ecd3e0460ba619e3bff6d49af50903237ac2c3c984e7aef', 'v2'),
    ('.local/gmx-audit/v2/evidence/055-cohort-receipts-30.request.json', '4057a42b8b68079ad31494a8b8a559ce5a1ac04a8a2dfb84317e485fed1212f2', '114523b38a49123a96dd31319900e116ace0976cfde8453cddd8b9757ca3367f', 'v2'),
)
LIMITATIONS = [
    'selected_receipt_inventory_not_full_population_or_complete_GMX_cash_ledger',
    'all_ERC20_logs_in_selected_receipts_retained_not_only_previously_interpreted_collateral_subset',
    'token_movement_not_automatically_attributed_to_a_position_or_wallet_account',
    'custody_credit_burn_and_WETH_withdrawal_do_not_prove_native_recipient_delivery',
    'receipt_success_not_equity_or_full_settlement_reconciliation',
    'timestamp_unknown_until_separate_number_and_hash_verified_header_join',
    'conflicting_physical_versions_require_current_conflict_table_join_no_winner_selected',
    'native_ETH_internal_delivery_not_recovered_by_ERC20_Transfer_logs',
]


def sha(body):
    return hashlib.sha256(body).hexdigest()


def file_hash(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def inside(root, relative):
    path = (Path(root) / relative).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError('Transfer source/output path escapes its declared root')
    return path


def checked(root, relative, expected):
    path = inside(root, relative)
    if not expected or file_hash(path) != expected:
        raise ValueError('Transfer source checksum mismatch: ' + str(relative))
    return path


def _reference_inputs(config):
    root = Path(config['reference_root']).resolve()
    inputs, gaps = [], []
    for relative, expected_request_sha, pinned_response_sha, protocol in REFERENCE_SOURCES:
        path = root / relative
        if not path.exists():
            gaps.append({'kind': 'missing_known_reference_request', 'source_ref': relative})
            continue
        checked(root, relative, expected_request_sha)
        source = json.loads(path.read_text())
        entries = source if isinstance(source, list) else [source]
        for index, entry in enumerate(entries):
            calls = entry.get('payload') if isinstance(entry, dict) else None
            if not isinstance(calls, list) or not any(call.get('method') == 'eth_getTransactionReceipt' for call in calls):
                continue
            if not (entry.get('complete') is True or entry.get('outcome') == 'complete'):
                gaps.append({'kind': 'incomplete_retained_receipt_request', 'source_ref': relative, 'entry': index})
                continue
            if entry.get('url') != transactions.RPC_URL or entry.get('status', entry.get('http_status')) != 200 or entry.get('truncated'):
                raise ValueError('Invalid retained receipt HTTP provenance')
            _rpc_ids(calls)
            if entry.get('binding') and sha(canonical({'url': entry['url'], 'payload': calls}).encode()) != entry['binding']:
                raise ValueError('Retained receipt request payload binding differs')
            filename = entry.get('response_file')
            if not isinstance(filename, str) or Path(filename).name != filename:
                raise ValueError('Invalid retained receipt response filename')
            response_ref = str((Path(relative).parent / filename))
            response_sha = pinned_response_sha or entry.get('response_sha256') or entry.get('sha256')
            response = checked(root, response_ref, response_sha)
            expected_bytes = entry.get('bytes', entry.get('bytes_read'))
            if expected_bytes is not None and response.stat().st_size != expected_bytes:
                raise ValueError('Retained receipt response byte count differs')
            inputs.append({'kind': 'reference_receipts', 'source_root': str(root), 'protocol': protocol,
                'request_ref': relative, 'request_sha256': expected_request_sha,
                'request_entry_index': index if isinstance(source, list) else None,
                'raw_ref': response_ref, 'raw_sha256': response_sha, 'payload': calls,
                'source_url': entry['url']})
    return inputs, gaps


def _acquired_inputs(store, tasks):
    import pyarrow.parquet as pq
    inputs = []
    for task in tasks:
        if task.get('source_module') != 'gmx_local_transactions' or task.get('evidence_kind') != 'receipt':
            continue
        cp_path = store.root / store.checkpoint_path(task)
        if not cp_path.exists():
            continue
        checkpoint = json.loads(cp_path.read_text())
        if checkpoint.get('task_fingerprint') != sha(canonical(task).encode()):
            raise ValueError('Committed receipt task fingerprint differs')
        for page in checkpoint.get('pages', []):
            checked(store.root, page['raw_ref'], page.get('raw_sha256'))
            parts = page.get('parquet_parts') or ([{'path': page['parquet_ref'], 'sha256': page.get('parquet_sha256'), 'rows': page['rows']}] if page.get('parquet_ref') else [])
            if sum(part['rows'] for part in parts) != page['rows']:
                raise ValueError('Committed receipt multipart row counts differ')
            for part in parts:
                path = checked(store.root, part['path'], part.get('sha256'))
                if pq.ParquetFile(path).metadata.num_rows != part['rows']:
                    raise ValueError('Committed receipt Parquet row count differs')
            inputs.append({'kind': 'acquired_receipts', 'source_root': str(store.root),
                'protocol': task['protocol'], 'task_id': task['id'], 'task': task,
                'raw_ref': page['raw_ref'], 'raw_sha256': page['raw_sha256'], 'parts': parts,
                'row_count': page['rows'], 'payload': transactions.payload(task), 'source_url': task['url']})
    return inputs


def inputs(store, tasks):
    reference, gaps = _reference_inputs(store.config)
    result = {}
    for item in reference + _acquired_inputs(store, tasks):
        identity = sha(canonical(item).encode())
        result[identity] = {'id': identity, **item}
    return sorted(result.values(), key=lambda item: item['id']), gaps


def receipts(item):
    """Yield validated native receipt plus source response position, never summaries."""
    import pyarrow.parquet as pq
    path = checked(item['source_root'], item['raw_ref'], item['raw_sha256'])
    if item['kind'] == 'acquired_receipts':
        envelope = json.loads(gzip.decompress(path.read_bytes()))
        expected_fingerprint = sha(canonical({'url': item['source_url'], 'method': 'POST', 'payload': item['payload']}).encode())
        if (envelope.get('success') is not True or envelope.get('status') != 200 or envelope.get('truncated')
                or envelope.get('request') != item['payload'] or envelope.get('url') != item['source_url']
                or envelope.get('method') != 'POST' or envelope.get('request_fingerprint') != expected_fingerprint):
            raise ValueError('Committed receipt raw request binding differs')
        body = envelope['body'].encode()
        if sha(body) != envelope.get('body_sha256') or len(body) != envelope.get('response_bytes'):
            raise ValueError('Committed receipt inner response checksum/size differs')
        response = json.loads(body)
        parsed = transactions.parse(item['task'], response)
        if len(parsed) != item['row_count']:
            raise ValueError('Committed receipt response row count differs')
        stored = []
        for part in item['parts']:
            stored.extend(pq.ParquetFile(checked(item['source_root'], part['path'], part['sha256'])).read(use_threads=False).to_pylist())
        native_by_hash = {row['transactionHash'].lower(): {key: val for key, val in row.items() if key != 'id'} for row in parsed}
        seen = set()
        for row in stored:
            native = json.loads(row['source_raw_json'])
            tx = native['transactionHash'].lower()
            if tx in seen or tx not in native_by_hash or native != native_by_hash[tx]:
                raise ValueError('Committed receipt Parquet differs from original native result')
            if (row.get('source_ref') != item['raw_ref'] or row.get('source_task_id') != item['task_id']
                    or row.get('transaction_hash') != tx or row.get('block_hash') != native['blockHash'].lower()
                    or int(row['block_number']) != int(native['blockNumber'], 16)):
                raise ValueError('Committed receipt Parquet provenance/native identity differs')
            seen.add(tx)
        if seen != set(native_by_hash):
            raise ValueError('Committed receipt Parquet membership differs from response')
    else:
        response = json.loads(path.read_text())
    calls = item['payload']
    if set(_rpc_ids(response)) != set(_rpc_ids(calls)):
        raise ValueError('Retained receipt reply IDs differ from original request')
    mapping = {call['id']: call for call in calls}
    for index, reply in enumerate(response):
        call = mapping[reply['id']]
        if call['method'] != 'eth_getTransactionReceipt':
            continue
        if len(call.get('params', [])) != 1:
            raise ValueError('Invalid retained receipt method/hash parameters')
        tx = transactions._hash(call['params'][0])
        task = {'evidence_kind': 'receipt', 'rpc_method': transactions.METHODS['receipt'],
                'transaction_hashes': [tx], 'evidence_tickets': []}
        error = transactions.response_validation_error(task, transactions.payload(task), [{**reply, 'id': 1}])
        if error:
            raise ValueError(error)
        yield reply['result'], index, reply['id']


def _variant(row):
    # Provider-only fields such as blockTimestamp do not make a physical conflict.
    keys = ('native_log_identity', 'token', 'sender', 'receiver', 'amount_raw', 'block_hash',
            'block_number', 'transaction_hash', 'transaction_index', 'log_index', 'removed')
    return sha(canonical({key: row.get(key) for key in keys}).encode())


def _extract(item, decoder):
    variants, occurrences, gaps, counts = {}, [], [], Counter()
    for receipt, receipt_index, rpc_id in receipts(item):
        counts['receipt_occurrences'] += 1
        counts['successful_receipt_occurrences' if receipt['status'] == '0x1' else 'failed_receipt_occurrences'] += 1
        for log_position, log in enumerate(receipt['logs']):
            counts['receipt_log_occurrences'] += 1
            provenance = {'input_id': item['id'], 'source_kind': item['kind'], 'source_protocol': item['protocol'],
                'source_root': item['source_root'], 'source_ref': item['raw_ref'], 'source_sha256': item['raw_sha256'],
                'source_request_ref': item.get('request_ref'), 'source_request_sha256': item.get('request_sha256'),
                'source_request_entry_index': item.get('request_entry_index'), 'source_task_id': item.get('task_id'),
                'source_response_index': receipt_index, 'source_rpc_id': rpc_id, 'source_log_position': log_position,
                'source_parquet_parts_json': canonical(item.get('parts', [])),
                'receipt_status_raw': receipt['status'], 'receipt_success': receipt['status'] == '0x1',
                'log_observation_sha256': sha(canonical(log).encode())}
            try:
                row = decoder(log, protocol=item['protocol'] if item['protocol'] in ('v1', 'v2') else None)
            except ValueError as exc:
                counts['undecodable_transfer_log_occurrences'] += 1
                gaps.append({**provenance, 'reason': 'matching_transfer_decode_gap', 'error': str(exc),
                    'transaction_hash': receipt['transactionHash'].lower(), 'source_raw_json': canonical(log)})
                continue
            if row is None:
                continue
            counts['erc20_transfer_occurrences'] += 1
            physical = row['native_log_identity']
            variant = _variant(row)
            role = 'mint_candidate' if row['is_mint'] else 'burn_candidate' if row['is_burn'] else 'self_transfer_candidate' if row['is_self_transfer'] else 'unclassified_token_movement'
            variants[(physical, variant)] = {**row, 'physical_identity': physical, 'physical_variant_sha256': variant,
                'role_candidate': role, 'account_assignment_verified': False, 'wallet_cash_delivery_verified': False,
                'native_delivery_verified': False, 'complete_account_cash_flows': False,
                'identity_conflict_status': 'consult_current_generation_conflict_table'}
            occurrence = {**provenance, 'physical_identity': physical, 'physical_variant_sha256': variant,
                'transaction_hash': row['transaction_hash'], 'block_hash': row['block_hash'],
                'block_number': row['block_number'], 'transaction_index': row['transaction_index'], 'log_index': row['log_index']}
            occurrence['occurrence_id'] = sha(canonical(occurrence).encode())
            occurrences.append(occurrence)
    return variants, occurrences, gaps, counts


def _literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def _write(store, generation, table, index, rows):
    if not rows:
        return None
    import pyarrow as pa
    import pyarrow.parquet as pq
    keys = sorted({key for row in rows for key in row})
    normalized = [{key: row.get(key) for key in keys} for row in rows]
    columns = {}
    for key in keys:
        values = [row[key] for row in normalized]
        columns[key] = pa.array(values, type=pa.string()) if all(value is None for value in values) else pa.array(values)
    sink = pa.BufferOutputStream()
    pq.write_table(pa.table(columns), sink, compression='zstd', use_dictionary=True)
    body = sink.getvalue().to_pybytes()
    relative = f'derived/transfer_evidence/generations/{generation}/{table}/{index:06d}.parquet'
    store.write_bytes(relative, body, immutable=True)
    if file_hash(inside(store.root, relative)) != sha(body):
        raise ValueError('Transfer output verification failed')
    import pyarrow.parquet as pq
    path = inside(store.root, relative)
    if pq.ParquetFile(path).read(use_threads=False).to_pylist() != normalized:
        raise ValueError('Transfer output Parquet round trip differs')
    return {'path': relative, 'sha256': sha(body), 'bytes': len(body), 'rows': len(rows), 'table': table}


def prepare(store, tasks):
    """Incremental snapshot under caller's destination lock, with manifest last."""
    import duckdb
    import pyarrow as pa
    import gmx_local_transfers as transfers

    with store.state_lock:
        store.guard(32 * 1024 * 1024)
        source_inputs, source_gaps = inputs(store, tasks)
        implementation = {'prepare_sha256': file_hash(__file__), 'decoder_sha256': file_hash(transfers.__file__),
                          'receipt_adapter_sha256': file_hash(transactions.__file__)}
        previous_path = store.root / POINTER
        previous = json.loads(previous_path.read_text()) if previous_path.exists() else {}
        if previous:
            snapshot = checked(store.root, previous['generation_manifest_ref'], previous['generation_manifest_sha256'])
            expected = {key: value for key, value in previous.items() if key not in ('generation_manifest_ref', 'generation_manifest_sha256')}
            if json.loads(snapshot.read_text()) != expected:
                raise ValueError('Transfer manifest pointer differs from immutable generation')
        for part in previous.get('files', []):
            checked(store.root, part['path'], part['sha256'])
        same_code = previous.get('implementation') == implementation
        old_ids = set(previous.get('processed_input_ids', [])) if same_code else set()
        current_ids = {item['id'] for item in source_inputs}
        if same_code and not old_ids <= current_ids:
            raise ValueError('Previously prepared receipt source disappeared or changed')
        fresh = [item for item in source_inputs if item['id'] not in old_ids]
        if previous and same_code and not fresh and previous.get('source_gaps') == source_gaps:
            return previous
        generation = sha(canonical({'implementation': implementation, 'parent': previous.get('generation') if same_code else None,
                                     'inputs': sorted(current_ids), 'source_gaps': source_gaps}).encode())[:24]
        previous_files = [part for part in previous.get('files', []) if part['table'] != 'conflicts'] if same_code else []
        files = list(previous_files)
        counts = Counter(previous.get('source_counts', {})) if same_code else Counter()
        config = dict(store.config)
        original_allowance = store.allowance
        config['maximum_dataset_bytes'] = min(config['maximum_dataset_bytes'], original_allowance)
        config['duckdb_prepare_max_temp_bytes'] = min(config.get('duckdb_prepare_max_temp_bytes', 1024**3), 1024**3)
        spill_limit = spill_cap_bytes(config, shutil.disk_usage(store.root), disk_usage(store.root)[0])
        spill = store.root / 'work' / 'duckdb-transfer-prepare'
        spill.mkdir(parents=True, exist_ok=True)
        store.allowance = original_allowance - spill_limit
        try:
            with closing(duckdb.connect()) as connection:
                connection.execute('SET memory_limit=' + _literal(config.get('duckdb_transfer_memory_limit', '512MB')))
                connection.execute('SET temp_directory=' + _literal(spill))
                connection.execute('SET max_temp_directory_size=' + _literal(str(spill_limit) + 'B'))
                connection.execute('CREATE TABLE physical_index(physical_identity VARCHAR, physical_variant_sha256 VARCHAR)')
                old_variants = [str(inside(store.root, p['path'])) for p in previous_files if p['table'] == 'transfers']
                if old_variants:
                    connection.execute('INSERT INTO physical_index SELECT physical_identity,physical_variant_sha256 FROM read_parquet([' + ','.join(map(_literal, old_variants)) + '],hive_partitioning=false,union_by_name=true)')
                for index, item in enumerate(fresh):
                    variants, occurrences, gaps, source_counts = _extract(item, transfers.decode_transfer)
                    counts.update(source_counts)
                    counts.update({item['protocol'] + '_' + key: value for key, value in source_counts.items()})
                    counts[item['protocol'] + '_receipt_source_inputs'] += 1
                    if variants:
                        keys = [{'physical_identity': key[0], 'physical_variant_sha256': key[1]} for key in variants]
                        connection.register('new_keys', pa.Table.from_pylist(keys))
                        unseen = connection.execute('SELECT * FROM new_keys EXCEPT SELECT * FROM physical_index').fetchall()
                        rows = [variants[key] for key in unseen]
                        rows.sort(key=lambda r: (r['block_number'], r['transaction_index'], r['log_index'], r['physical_variant_sha256']))
                        part = _write(store, generation, 'transfers', index, rows)
                        if part: files.append(part)
                        connection.execute('INSERT INTO physical_index SELECT * FROM new_keys EXCEPT SELECT * FROM physical_index')
                        connection.unregister('new_keys')
                    for table, rows in [('occurrences', occurrences), ('decode_gaps', gaps)]:
                        part = _write(store, generation, table, index, rows)
                        if part: files.append(part)
                conflicts = [{'physical_identity': identity, 'variant_count': number, 'variant_hashes_json': canonical(versions),
                              'resolution': 'unresolved_no_version_selected'}
                    for identity, number, versions in connection.execute('SELECT physical_identity,count(*),list(physical_variant_sha256 ORDER BY physical_variant_sha256) FROM physical_index GROUP BY physical_identity HAVING count(*)>1 ORDER BY physical_identity').fetchall()]
                part = _write(store, generation, 'conflicts', 0, conflicts)
                if part: files.append(part)
                variant_count, physical_count = connection.execute('SELECT count(*),count(DISTINCT physical_identity) FROM physical_index').fetchone()
                summary = {'physical_transfer_identities': physical_count, 'physical_transfer_versions': variant_count,
                    'conflicting_physical_identities': len(conflicts),
                    'source_occurrences': sum(p['rows'] for p in files if p['table'] == 'occurrences'),
                    'undecodable_transfer_occurrences': sum(p['rows'] for p in files if p['table'] == 'decode_gaps'),
                    'new_source_inputs': len(fresh), 'total_source_inputs': len(source_inputs),
                    'wallet_cash_deliveries_verified': 0, 'native_deliveries_verified': 0}
        finally:
            store.allowance = original_allowance
        result = {'status': 'partial_receipt_transfer_evidence_prepared', 'generation': generation,
            'parent_generation': previous.get('generation') if same_code else None,
            'implementation': implementation, 'processed_input_ids': sorted(current_ids),
            'inputs': source_inputs, 'source_gaps': source_gaps, 'source_counts': dict(counts),
            'summary': summary, 'files': files, 'network_requests': 0,
            'incremental_generations': True, 'complete_account_cash_flows': False,
            'native_delivery_complete': False, 'limitations': LIMITATIONS}
        generation_manifest = f'derived/transfer_evidence/generations/{generation}/manifest.json'
        store.write_bytes(generation_manifest, (canonical(result) + '\n').encode(), immutable=True)
        store.save(POINTER, {**result, 'generation_manifest_ref': generation_manifest,
                            'generation_manifest_sha256': file_hash(store.root / generation_manifest)})
        return {**result, 'generation_manifest_ref': generation_manifest,
                'generation_manifest_sha256': file_hash(store.root / generation_manifest)}
