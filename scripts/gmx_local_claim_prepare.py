"""Offline, incremental direct funding-claim evidence in a separate output tree.

``prepare(source_store, tasks, output_root)`` reads authenticated selected receipt
inputs and committed ClaimFunding pages. It never calls Store writes or network
methods. Source transactions remain in their original files. Immutable Parquet
deltas preserve source occurrences separately from physical links; a current
conflict table must be joined before using any link. Missing-receipt proposals
are bounded evidence tickets, not scheduled work or an account cash ledger.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import fcntl
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

import gmx_local_claim_delivery as delivery
import gmx_local_transfer_prepare as sources
import gmx_local_transactions as transactions
from gmx_local_store import canonical, graphql_payload, parquet_bytes, validate_page

POINTER = 'manifests/claim-delivery-preparation.json'
COHORT = 'manifests/cohort-discovery.json'
VERSION = 1
LIMITATIONS = list(delivery.LIMITATIONS) + [
    'selected_receipts_not_full_population_or_full_claim_history',
    'current_receipt_conflicts_must_be_joined_before_using_immutable_links',
    'receipt_version_conflicts_are_conservatively_unresolved_without_a_winner',
    'ClaimFunding_indexed_actions_are_receipt_candidates_not_delivery_proof',
    'candidate_accounts_are_observed_cohort_members_not_verified_training_eligibility',
    'scheduled_or_failed_receipts_are_not_resubmitted_automatically',
    'candidate_limit_does_not_mean_remaining_claim_receipts_are_complete',
    'source_timestamps_do_not_supply_native_block_or_finality_proof',
]
sha = sources.sha


class OutputGuard:
    """Bound this separate preparation, including abandoned immutable generations.

    Count output once under its lock; reserve the maximum ephemeral SQLite main
    and temp databases for the run. Recheck actual free space before every output
    write and input, so simultaneous collection cannot silently eat the reserve.
    """
    def __init__(self, root, config):
        self.root = root
        volume = shutil.disk_usage(root)
        fraction = config.get('reserve_disk_fraction', 0.2)
        if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not 0 <= fraction < 1:
            raise ValueError('Invalid output disk reserve fraction')
        minimum = config.get('minimum_free_bytes', 0)
        self.maximum = min(config.get('claim_prepare_max_output_bytes', 2 * 1024**3),
                           config.get('maximum_dataset_bytes', 2 * 1024**3))
        self.scratch = config.get('claim_prepare_max_temp_bytes', 512 * 1024**2)
        for name, value in [('minimum_free_bytes', minimum), ('maximum_output_bytes', self.maximum),
                            ('claim_prepare_max_temp_bytes', self.scratch)]:
            if type(value) is not int or value < (0 if name == 'minimum_free_bytes' else 8192):
                raise ValueError('Invalid ' + name)
        self.reserve = max(minimum, int(volume.total * fraction))
        self.used = sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
        self.check(0)

    def check(self, additional):
        if self.used + self.scratch + additional > self.maximum:
            raise RuntimeError('Claim preparation output and scratch allowance exceeded')
        if shutil.disk_usage(self.root).free - self.scratch - additional < self.reserve:
            raise RuntimeError('Claim preparation would cross the configured free-space reserve')

    def metadata(self):
        return {'maximum_output_and_scratch_bytes': self.maximum,
                'maximum_sqlite_main_and_temp_bytes': self.scratch, 'minimum_free_bytes_reserved': self.reserve}


def _parts(page):
    return page.get('parquet_parts') or ([{'path': page['parquet_ref'],
        'sha256': page.get('parquet_sha256'), 'rows': page['rows']}]
        if page.get('parquet_ref') else [])


def _claim_inputs(store, tasks):
    """Snapshot committed pages; active checkpoint tails are deliberately ignored."""
    import pyarrow.parquet as pq
    result = {}
    for task in tasks:
        if (task.get('protocol') != 'v2' or task.get('entity') != 'claimActions'
                or task.get('dialect') != 'squid'):
            continue
        path = sources.inside(store.root, store.checkpoint_path(task))
        if not path.exists():
            continue
        cp = json.loads(path.read_text())
        if cp.get('task_fingerprint') != sha(canonical(task).encode()):
            raise ValueError('Claim action task fingerprint differs')
        for page in cp.get('pages', []):
            sources.checked(store.root, page['raw_ref'], page.get('raw_sha256'))
            parts = _parts(page)
            if sum(p['rows'] for p in parts) != page['rows']:
                raise ValueError('Claim action multipart row count differs')
            for part in parts:
                source = sources.checked(store.root, part['path'], part.get('sha256'))
                if pq.ParquetFile(source).metadata.num_rows != part['rows']:
                    raise ValueError('Claim action Parquet row count differs')
            item = {'kind': 'acquired_claim_actions', 'source_root': str(store.root),
                'task': task, 'task_id': task['id'], 'protocol': 'v2',
                'raw_ref': page['raw_ref'], 'raw_sha256': page['raw_sha256'],
                'cursor_before': page.get('cursor_before'), 'parts': parts,
                'row_count': page['rows'], 'source_url': task['url']}
            identity = sha(canonical(item).encode())
            result[identity] = {'id': identity, **item}
    return sorted(result.values(), key=lambda item: item['id'])


def _claim_rows(item):
    """Bind source rows to the actual query, response and committed normalization."""
    from gmx_local import analysis_rows, partitioned_rows
    path = sources.checked(item['source_root'], item['raw_ref'], item['raw_sha256'])
    envelope = json.loads(gzip.decompress(path.read_bytes()))
    task = item['task']
    query = envelope.get('request', {}).get('query', '')
    match = re.match(r'^\{rows:' + re.escape(task['root_field']) + r'\(limit:([1-9][0-9]*),', query)
    if not match or not 1 <= int(match[1]) <= task.get('page_size', 500):
        raise ValueError('Claim action query page size or root differs')
    payload = graphql_payload(task, item['cursor_before'], int(match[1]))
    fingerprint = sha(canonical({'url': task['url'], 'method': 'POST', 'payload': payload}).encode())
    if (envelope.get('success') is not True or envelope.get('status') != 200
            or envelope.get('truncated') or envelope.get('request') != payload
            or envelope.get('url') != task['url'] or envelope.get('method') != 'POST'
            or envelope.get('request_fingerprint') != fingerprint):
        raise ValueError('Claim action original request binding differs')
    body = envelope['body'].encode()
    if sha(body) != envelope.get('body_sha256') or len(body) != envelope.get('response_bytes'):
        raise ValueError('Claim action response checksum or byte count differs')
    response = json.loads(body)
    if response.get('errors') or not isinstance(response.get('data'), dict):
        raise ValueError('Claim action response has GraphQL errors')
    rows = response['data'].get('rows')
    validate_page(task, rows, item['cursor_before'])
    if len(rows) != item['row_count'] or len(rows) > int(match[1]):
        raise ValueError('Claim action response row count differs')
    normalized = analysis_rows(task, rows, item['raw_ref'])
    expected = sorted(sha(parquet_bytes(part)) for part in partitioned_rows(task, normalized).values())
    if expected != sorted(part['sha256'] for part in item['parts']):
        raise ValueError('Claim action Parquet differs from authenticated source normalization')
    for native, row in zip(rows, normalized):
        if native.get('eventName') != 'ClaimFunding':
            continue
        tx = transactions._hash(native.get('transactionHash'))
        account = transactions._address(native.get('account'))
        stamp = native.get('timestamp')
        if isinstance(stamp, bool) or not re.fullmatch(r'0|[1-9][0-9]*', str(stamp)):
            raise ValueError('ClaimFunding timestamp is not an exact integer')
        result = {'transaction_hash': tx, 'account_canonical': account,
            'source_timestamp_seconds': str(stamp), 'event_name': 'ClaimFunding',
            'source_id': row['source_id'], 'source_entity_id': native['id'],
            'source_url': task['url'], 'source_ref': item['raw_ref'],
            'source_sha256': item['raw_sha256'], 'source_task_id': task['id'],
            'source_row_index': row['row_index'], 'input_id': item['id'],
            'source_parquet_parts_json': canonical(item['parts']),
            'native_block_anchor_verified': False,
            'expected_block_hash': None, 'expected_block_number': None}
        # Retain only explicit indexed native anchors. No timestamp-to-block guess.
        hashes = {transactions._hash(native[k]) for k in ('blockHash', 'block_hash') if native.get(k) is not None}
        numbers = set()
        for key in ('block', 'blockNumber', 'block_number', 'source_block_number'):
            if native.get(key) is not None:
                value = native[key]
                if isinstance(value, bool):
                    raise ValueError('ClaimFunding block cannot be boolean')
                if isinstance(value, str) and re.fullmatch(r'0|[1-9][0-9]*', value):
                    value = int(value)
                numbers.add(transactions._number(value))
        if len(hashes) > 1 or len(numbers) > 1:
            raise ValueError('ClaimFunding source block anchors conflict')
        result['expected_block_hash'] = next(iter(hashes), None)
        result['expected_block_number'] = next(iter(numbers), None)
        result['observation_id'] = sha(canonical(result).encode())
        yield result


def _cohort(store):
    path = sources.inside(store.root, COHORT)
    if not path.exists():
        return None
    body = path.read_bytes()
    manifest = json.loads(body)
    item = manifest.get('accounts_table')
    if not item:
        return None
    sources.checked(store.root, item['path'], item['sha256'])
    return {'manifest_ref': COHORT, 'manifest_sha256': sha(body),
            'accounts_table': item, 'status': manifest.get('status'),
            'selection_rule': manifest.get('selection_rule')}


def _receipt_variant(receipt):
    log_keys = ('address', 'topics', 'data', 'blockHash', 'blockNumber',
                'transactionHash', 'transactionIndex', 'logIndex', 'removed')
    native = {key: receipt.get(key) for key in
        ('transactionHash', 'blockHash', 'blockNumber', 'transactionIndex', 'status')}
    native['logs'] = [{key: log.get(key) for key in log_keys} for log in receipt['logs']]
    # Native hex spelling is case-insensitive; provider-only fields are excluded.
    def lower(value):
        if isinstance(value, str) and value.startswith('0x'): return value.lower()
        if isinstance(value, list): return [lower(v) for v in value]
        if isinstance(value, dict): return {k: lower(v) for k, v in value.items()}
        return value
    tx = receipt['transactionHash'].lower()
    variant = sha(canonical(lower(native)).encode())
    return {'receipt_identity': '42161:receipt:' + tx, 'receipt_variant_sha256': variant,
        'variant_id': sha((tx + ':' + variant).encode()), 'transaction_hash': tx,
        'block_hash': receipt['blockHash'].lower(), 'block_number': int(receipt['blockNumber'], 16),
        'transaction_index': int(receipt['transactionIndex'], 16), 'receipt_status_raw': receipt['status']}


def _receipt_rows(item):
    for receipt, index, rpc_id in sources.receipts(item):
        variant = _receipt_variant(receipt)
        yield 'receipt_variants', variant['variant_id'], variant
        provenance = {'chain_id': 42161, 'input_id': item['id'], 'source_kind': item['kind'],
            'source_protocol': item['protocol'], 'source_root': item['source_root'],
            'source_ref': item['raw_ref'], 'source_sha256': item['raw_sha256'],
            'source_request_ref': item.get('request_ref'), 'source_request_sha256': item.get('request_sha256'),
            'source_request_entry_index': item.get('request_entry_index'), 'source_task_id': item.get('task_id'),
            'source_response_index': index, 'source_rpc_id': rpc_id,
            'source_parquet_parts_json': canonical(item.get('parts', []))}
        occurrence = {**variant, 'provenance_json': canonical(provenance)}
        occurrence['occurrence_id'] = sha(canonical(occurrence).encode())
        yield 'receipt_occurrences', occurrence['occurrence_id'], occurrence
        try:
            matched = delivery.match_receipt(receipt, provenance)
        except ValueError as exc:
            matched = {'links': [], 'occurrences': [], 'unresolved': [{
                'reason': 'failed_receipt_no_delivery_classification' if receipt['status'] != '0x1'
                          else 'native_claim_decode_or_validation_gap', 'detail': str(exc)}]}
        for link in matched['links']:
            # Keep source-independent link IDs; conflict validity is generation-dependent.
            row = {**link, 'receipt_identity': variant['receipt_identity'],
                'identity_conflict_status': 'consult_current_generation_conflict_table'}
            yield 'links', link['link_id'], row
        for occurrence in matched['occurrences']:
            row = {key: value for key, value in occurrence.items() if key != 'source'}
            row.update(provenance_json=canonical(occurrence['source']),
                       transaction_hash=variant['transaction_hash'],
                       receipt_variant_sha256=variant['receipt_variant_sha256'])
            yield 'occurrences', row['occurrence_id'], row
        for table in ('designated_receiver_links', 'zero_claim_observations'):
            key = 'link_id' if table == 'designated_receiver_links' else 'observation_id'
            for observation in matched.get(table, []):
                row = {**observation, 'receipt_identity': variant['receipt_identity'],
                    'identity_conflict_status': 'consult_current_generation_conflict_table'}
                yield table, row[key], row
        for table in ('designated_receiver_occurrences', 'zero_claim_occurrences'):
            for occurrence in matched.get(table, []):
                row = {key:value for key,value in occurrence.items() if key != 'source'}
                row.update(provenance_json=canonical(occurrence['source']),
                    transaction_hash=variant['transaction_hash'],
                    receipt_variant_sha256=variant['receipt_variant_sha256'])
                yield table, row['occurrence_id'], row
        for gap in matched['unresolved']:
            row = {**gap, 'transaction_hash': variant['transaction_hash'],
                'receipt_identity': variant['receipt_identity'],
                'receipt_variant_sha256': variant['receipt_variant_sha256'],
                'provenance_json': canonical(provenance)}
            if 'candidate_transfer_ids' in row:
                row['candidate_transfer_ids_json'] = canonical(row.pop('candidate_transfer_ids'))
            row['gap_id'] = sha(canonical(row).encode())
            yield 'gaps', row['gap_id'], row


def _atomic(root, relative, body, *, immutable=False, guard=None):
    path = sources.inside(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    if immutable and path.exists():
        if path.read_bytes() != body:
            raise ValueError('Immutable claim output differs')
        return
    previous_size = path.stat().st_size if path.exists() else 0
    if guard: guard.check(len(body))  # Atomic replacement temporarily needs both copies.
    fd, name = tempfile.mkstemp(prefix='.claim-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(body); stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
        if guard: guard.used += len(body) - previous_size
        directory = os.open(path.parent, os.O_RDONLY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        if os.path.exists(name): os.unlink(name)


def _write(root, generation, table, index, rows, guard=None):
    if not rows: return None
    import pyarrow as pa
    import pyarrow.parquet as pq
    keys = sorted({key for row in rows for key in row})
    normalized = [{key: row.get(key) for key in keys} for row in rows]
    columns = {key: pa.array([r[key] for r in normalized], type=pa.string())
               if all(r[key] is None for r in normalized) else pa.array([r[key] for r in normalized]) for key in keys}
    sink = pa.BufferOutputStream()
    pq.write_table(pa.table(columns), sink, compression='zstd', use_dictionary=True)
    body = sink.getvalue().to_pybytes()
    relative = f'generations/{generation}/{table}/{index:06d}.parquet'
    _atomic(root, relative, body, immutable=True, guard=guard)
    path = sources.checked(root, relative, sha(body))
    if pq.ParquetFile(path).read(use_threads=False).to_pylist() != normalized:
        raise ValueError('Claim preparation Parquet round trip differs')
    return {'path': relative, 'sha256': sha(body), 'rows': len(rows), 'bytes': len(body), 'table': table}


def _load_previous(root):
    pointer = sources.inside(root, POINTER)
    if not pointer.exists(): return {}
    previous = json.loads(pointer.read_text())
    snapshot = sources.checked(root, previous['generation_manifest_ref'], previous['generation_manifest_sha256'])
    expected = {k: v for k, v in previous.items() if k not in ('generation_manifest_ref', 'generation_manifest_sha256')}
    if json.loads(snapshot.read_text()) != expected:
        raise ValueError('Claim pointer differs from immutable generation')
    for part in previous['files']: sources.checked(root, part['path'], part['sha256'])
    return previous


def _insert(db, table, key, row):
    return db.execute('INSERT OR IGNORE INTO records VALUES(?,?,?,?)',
        (table, key, row.get('transaction_hash'), canonical(row))).rowcount == 1


KEYS = {'receipt_variants': 'variant_id', 'receipt_occurrences': 'occurrence_id',
        'links': 'link_id', 'occurrences': 'occurrence_id', 'gaps': 'gap_id',
        'designated_receiver_links': 'link_id', 'designated_receiver_occurrences': 'occurrence_id',
        'zero_claim_observations': 'observation_id', 'zero_claim_occurrences': 'occurrence_id',
        'claim_actions': 'observation_id'}


def _candidates(db, limit, cohort):
    counts = Counter()
    # Per-transaction ordering is stable, independent of input/page arrival order.
    db.execute('CREATE TABLE eligible(tx TEXT, stamp INTEGER, observation TEXT, data TEXT)')
    db.execute('CREATE INDEX eligible_order ON eligible(stamp,tx,observation)')
    db.execute('CREATE INDEX eligible_tx ON eligible(tx)')
    for tx, data in db.execute("SELECT tx,data FROM records WHERE kind='claim_actions'"):
        row = json.loads(data)
        counts['claim_action_observations'] += 1
        if not db.execute('SELECT 1 FROM cohort WHERE account=?', (row['account_canonical'],)).fetchone(): continue
        counts['cohort_claim_action_observations'] += 1
        if db.execute("SELECT 1 FROM records WHERE kind='receipt_variants' AND tx=? LIMIT 1", (tx,)).fetchone(): continue
        if db.execute('SELECT 1 FROM scheduled WHERE tx=?', (tx,)).fetchone(): continue
        db.execute('INSERT INTO eligible VALUES(?,?,?,?)', (tx, int(row['source_timestamp_seconds']), row['observation_id'], data))
    counts['missing_unscheduled_receipt_transactions'] = db.execute('SELECT count(DISTINCT tx) FROM eligible').fetchone()[0]
    tickets, conflicts = [], []
    for tx, _ in db.execute('SELECT tx,min(stamp) FROM eligible GROUP BY tx ORDER BY min(stamp),tx'):
        if len(tickets) >= limit: break
        data = db.execute('SELECT data FROM eligible WHERE tx=? ORDER BY stamp,observation LIMIT 1', (tx,)).fetchone()[0]
        row = json.loads(data)
        # Reject incompatible explicit anchors across duplicate action observations.
        hashes, blocks = set(), set()
        anchor_proofs = {}
        observations = db.execute('SELECT count(*) FROM eligible WHERE tx=?', (tx,)).fetchone()[0]
        for (other_data,) in db.execute("SELECT data FROM records WHERE kind='claim_actions' AND tx=? ORDER BY key", (tx,)):
            other = json.loads(other_data)
            if other['expected_block_hash'] is not None: hashes.add(other['expected_block_hash'])
            if other['expected_block_number'] is not None: blocks.add(other['expected_block_number'])
            for field in ('expected_block_hash', 'expected_block_number'):
                if other[field] is not None:
                    anchor_proofs.setdefault((field, str(other[field])), {key: other[key] for key in
                        ('observation_id', 'source_id', 'source_ref', 'source_sha256', 'source_row_index',
                         'source_task_id', 'source_parquet_parts_json', 'expected_block_hash', 'expected_block_number')})
        if len(hashes) > 1 or len(blocks) > 1:
            counts['examined_conflicting_candidate_transactions'] += 1
            conflicts.append({'transaction_hash': tx, 'reason': 'indexed_native_anchor_conflict_no_ticket',
                'block_hashes_json': canonical(sorted(hashes)), 'block_numbers_json': canonical(sorted(blocks)),
                'anchor_proofs_json': canonical(list(anchor_proofs.values())),
                'complete_account_cash_flows': False})
            continue
        ticket = {**row, 'reason': 'claim_missing_receipt', 'evidence_kind': 'receipt',
            'expected_block_hash': next(iter(hashes), None), 'expected_block_number': next(iter(blocks), None),
            'anchor_proofs_json': canonical(list(anchor_proofs.values())),
            'cohort_proof_json': canonical(cohort), 'cohort_observation_count': observations,
            'candidate_only': True, 'scheduled': False, 'receipt_delivery_proven': False}
        ticket['ticket_id'] = sha(canonical(ticket).encode())
        tickets.append(transactions.ticket(ticket))
    counts['proposed_receipt_transactions'] = len(tickets)
    return tickets, conflicts, dict(counts)


def prepare(source_store, tasks, output_root, *, max_missing_receipts=20):
    """Publish an offline generation outside both source roots; never schedule.

    Inputs are checkpoint snapshots plus immutable source hashes. New source
    pages alone are decoded on subsequent runs. A bounded SQLite disk index is
    rebuilt from compact prior deltas, avoiding an in-memory full receipt list.
    Cohort growth re-filters compact authenticated actions without re-fetching or
    re-decoding historical receipts. The caller supplies a read-only task snapshot.
    """
    if (isinstance(max_missing_receipts, bool) or not isinstance(max_missing_receipts, int)
            or not 0 <= max_missing_receipts <= 20):
        raise ValueError('Missing receipt proposal limit must be an integer from 0 to 20')
    if type(source_store.config.get('chain_id', 42161)) is not int or source_store.config.get('chain_id', 42161) != 42161:
        raise ValueError('Claim preparation supports Arbitrum chain 42161 only')
    root = Path(output_root).resolve()
    for source in (source_store.root, source_store.config['reference_root']):
        if root.is_relative_to(Path(source).resolve()):
            raise ValueError('Claim output must be separate from dataset and reference roots')
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.preparation.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _prepare(source_store, list(tasks), root, max_missing_receipts)


def _prepare(store, tasks, root, limit):
    import pyarrow.parquet as pq
    guard = OutputGuard(root, store.config)
    receipt_inputs, source_gaps = sources.inputs(store, tasks)
    claim_inputs = _claim_inputs(store, tasks)
    all_inputs = sorted(receipt_inputs + claim_inputs, key=lambda item: item['id'])
    cohort = _cohort(store)
    if cohort is None: source_gaps.append({'kind': 'cohort_accounts_table_unavailable_no_receipt_candidates'})
    scheduled = sorted({transactions._hash(tx) for task in tasks
        if task.get('source_module') == 'gmx_local_transactions' and task.get('evidence_kind') == 'receipt'
        for tx in task.get('transaction_hashes', [])})
    from gmx_local import __file__ as driver_file
    import gmx_local_v2 as v2
    import gmx_local_v2_accounting as accounting
    import gmx_local_transfers as transfers
    implementation = {name: sources.file_hash(path) for name, path in {
        'preparer': __file__, 'delivery': delivery.__file__, 'receipt_authentication': sources.__file__,
        'receipt_adapter': transactions.__file__, 'transfer_decoder': transfers.__file__,
        'v2_normalizer': v2.__file__, 'accounting_decoder': accounting.__file__, 'driver': driver_file}.items()}
    previous = _load_previous(root)
    same_code = previous.get('implementation') == implementation
    current = {i['id'] for i in all_inputs}
    old_ids = set(previous.get('processed_input_ids', [])) if same_code else set()
    if same_code and not old_ids <= current:
        raise ValueError('Previously prepared source disappeared or changed')
    fresh = [i for i in all_inputs if i['id'] not in old_ids]
    plan = {'cohort': cohort, 'scheduled_receipt_hashes_sha256': sha(canonical(scheduled).encode()),
            'scheduled_receipt_hash_count': len(scheduled), 'max_missing_receipts': limit}
    if same_code and not fresh and previous.get('candidate_plan') == plan and previous.get('source_gaps') == source_gaps:
        return previous
    generation = sha(canonical({'version': VERSION, 'implementation': implementation,
        'parent': previous.get('generation') if same_code else None,
        'inputs': sorted(current), 'source_gaps': source_gaps, 'candidate_plan': plan}).encode())[:24]
    files = [p for p in previous.get('files', []) if p['table'] in KEYS] if same_code else []
    counts = Counter(previous.get('source_counts', {})) if same_code else Counter()
    with tempfile.TemporaryDirectory(prefix='.claim-index-', dir=root) as scratch, closing(sqlite3.connect(Path(scratch) / 'index.sqlite')) as db:
        # Pure rebuildable index: no rollback journal; separately cap main/temp.
        page_cap = max(1, guard.scratch // (2 * 4096))
        db.execute('PRAGMA page_size=4096')
        db.execute('PRAGMA journal_mode=OFF')
        db.execute('PRAGMA max_page_count=' + str(page_cap))
        db.execute('PRAGMA cache_size=-16384')
        db.execute('PRAGMA temp_store=FILE')
        db.execute('PRAGMA temp.page_size=4096')
        db.execute('PRAGMA temp.max_page_count=' + str(page_cap))
        db.execute('CREATE TABLE records(kind TEXT,key TEXT,tx TEXT,data TEXT,PRIMARY KEY(kind,key))')
        db.execute('CREATE INDEX records_tx ON records(kind,tx)')
        db.execute('CREATE TABLE cohort(account TEXT PRIMARY KEY)')
        db.execute('CREATE TABLE scheduled(tx TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO scheduled VALUES(?)', ((tx,) for tx in scheduled))
        if cohort:
            item = cohort['accounts_table']
            source = sources.checked(store.root, item['path'], item['sha256'])
            parquet = pq.ParquetFile(source)
            if parquet.metadata.num_rows != item['rows']: raise ValueError('Cohort table row count differs')
            for batch in parquet.iter_batches(batch_size=4096, columns=['account_canonical']):
                for row in batch.to_pylist():
                    account = transactions._address(row['account_canonical'])
                    if account != row['account_canonical']: raise ValueError('Cohort account is not canonical')
                    db.execute('INSERT OR IGNORE INTO cohort VALUES(?)', (account,))
        for part in files:
            for batch in pq.ParquetFile(root / part['path']).iter_batches(batch_size=2048):
                for row in batch.to_pylist():
                    if not _insert(db, part['table'], row[KEYS[part['table']]], row):
                        raise ValueError('Duplicate physical key in prior immutable claim deltas')
        for index, item in enumerate(fresh):
            guard.check(0)
            pending = {}
            produced = (('claim_actions', row['observation_id'], row) for row in _claim_rows(item)) if item['kind'] == 'acquired_claim_actions' else _receipt_rows(item)
            for table, key, row in produced:
                counts[table + '_observations'] += 1
                if _insert(db, table, key, row): pending.setdefault(table, []).append(row)
            for table, rows in sorted(pending.items()):
                # An input is a bounded original request/page, never one receipt per position.
                for offset in range(0, len(rows), 1000):
                    part = _write(root, generation, table, index * 10000 + offset // 1000, rows[offset:offset+1000], guard)
                    if part: files.append(part)
        conflicts = []
        for tx, number in db.execute("SELECT tx,count(*) FROM records WHERE kind='receipt_variants' GROUP BY tx HAVING count(*)>1 ORDER BY tx"):
            hashes = sorted(json.loads(r[0])['receipt_variant_sha256'] for r in db.execute("SELECT data FROM records WHERE kind='receipt_variants' AND tx=?", (tx,)))
            conflicts.append({'receipt_identity': '42161:receipt:' + tx, 'transaction_hash': tx,
                'variant_count': number, 'variant_hashes_json': canonical(hashes),
                'resolution': 'unresolved_no_version_selected', 'all_link_versions_eligible': False})
        tickets, candidate_conflicts, candidate_counts = _candidates(db, limit, cohort)
        for table, rows in [('conflicts', conflicts), ('missing_receipt_candidates', tickets), ('candidate_conflicts', candidate_conflicts)]:
            part = _write(root, generation, table, 0, rows, guard)
            if part: files.append(part)
        totals = dict(db.execute('SELECT kind,count(*) FROM records GROUP BY kind'))
        eligible_links = db.execute("SELECT count(*) FROM records l WHERE l.kind='links' AND (SELECT count(*) FROM records r WHERE r.kind='receipt_variants' AND r.tx=l.tx)=1").fetchone()[0]
        eligible_designated = db.execute("SELECT count(*) FROM records l WHERE l.kind='designated_receiver_links' AND (SELECT count(*) FROM records r WHERE r.kind='receipt_variants' AND r.tx=l.tx)=1").fetchone()[0]
        eligible_zero = db.execute("SELECT count(*) FROM records l WHERE l.kind='zero_claim_observations' AND (SELECT count(*) FROM records r WHERE r.kind='receipt_variants' AND r.tx=l.tx)=1").fetchone()[0]
        summary = {**totals, **candidate_counts, 'receipt_transactions': db.execute("SELECT count(DISTINCT tx) FROM records WHERE kind='receipt_variants'").fetchone()[0],
            'conflicting_receipt_transactions': len(conflicts), 'eligible_direct_recipient_links': eligible_links,
            'eligible_designated_receiver_links': eligible_designated,
            'unconflicted_zero_claim_observations': eligible_zero,
            'new_source_inputs': len(fresh), 'total_source_inputs': len(all_inputs),
            'complete_wallet_cash_deliveries': 0, 'native_deliveries_verified': 0}
    result = {'status': 'partial_direct_funding_claim_recipient_evidence', 'version': VERSION,
        'generation': generation, 'parent_generation': previous.get('generation') if same_code else None,
        'implementation': implementation, 'processed_input_ids': sorted(current),
        'inputs': all_inputs, 'source_gaps': source_gaps, 'source_counts': dict(counts),
        'candidate_plan': plan, 'missing_receipt_candidates': tickets, 'summary': summary,
        'disk_guard': guard.metadata(),
        'files': files, 'network_requests': 0, 'incremental_generations': True,
        'complete_account_cash_flows': False, 'candidate_tasks_scheduled': False,
        'limitations': LIMITATIONS}
    relative = f'generations/{generation}/manifest.json'
    _atomic(root, relative, (canonical(result) + '\n').encode(), immutable=True, guard=guard)
    final = {**result, 'generation_manifest_ref': relative,
        'generation_manifest_sha256': sources.file_hash(root / relative)}
    _atomic(root, POINTER, (canonical(final) + '\n').encode(), guard=guard)
    return final


def readonly_snapshot(data_root):
    """Read published task records, ignoring only an unfinished final journal line.

    This deliberately does not use Store or read_journal, whose recovery paths
    can write. Each source checkpoint is snapshotted later; only accepted pages
    from that snapshot enter the generation. No collector lock is acquired.
    """
    from types import SimpleNamespace
    from gmx_local import task_query_signature
    root = Path(data_root).resolve()
    config = json.loads((root / 'config.json').read_text())
    inventory = json.loads((root / 'checkpoints/inventory.json').read_text())
    mapping = {}
    def accept(task):
        if task['id'] in mapping and task_query_signature(mapping[task['id']]) != task_query_signature(task):
            raise ValueError('Read-only task snapshot has a query identity collision')
        mapping[task['id']] = task
    for task in inventory: accept(task)
    path = root / 'manifests/related-tasks.jsonl'
    if path.exists():
        with path.open('rb') as stream:
            # Freeze a byte boundary so continued appends do not extend this run.
            remaining = os.fstat(stream.fileno()).st_size
            while remaining:
                line = stream.readline(remaining)
                remaining -= len(line)
                if not line.endswith(b'\n'):
                    if remaining: raise ValueError('Task journal contains an incomplete interior record')
                    break
                if line.strip(): accept(json.loads(line))
    store = SimpleNamespace(root=root, config=config,
        checkpoint_path=lambda task: 'checkpoints/chunks/' + sha(task['id'].encode()) + '.json')
    return store, list(mapping.values())


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', required=True)
    parser.add_argument('--output-root', required=True)
    parser.add_argument('--max-missing-receipts', type=int, default=20)
    args = parser.parse_args()
    store, tasks = readonly_snapshot(args.data_root)
    result = prepare(store, tasks, args.output_root, max_missing_receipts=args.max_missing_receipts)
    print(canonical({'generation': result['generation'], 'summary': result['summary'],
        'manifest': str(Path(args.output_root).resolve() / result['generation_manifest_ref']),
        'generation_manifest_sha256': result['generation_manifest_sha256'], 'network_requests': 0}))


if __name__ == '__main__': main()
