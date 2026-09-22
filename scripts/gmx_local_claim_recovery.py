"""Bounded automatic receipt recovery for authenticated cohort ClaimFunding.

The caller holds the destination writer lock. initialize/refill run while source
workers are drained; observe_page runs before the parent checkpoint and writes
only a hint. A hint is not candidate evidence until the committed raw request,
response and Parquet agree. All writes use the caller's guarded Store; this
module has no transport, process, timer or collector-lock ownership.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import inspect
import json
from pathlib import Path

import gmx_local_claim_prepare as preparation
import gmx_local_transfer_prepare as sources
import gmx_local_transactions as transactions
from gmx_local_queue import is_claim_receipt
from gmx_local_store import canonical, digest, read_json, read_journal, utcnow

VERSION = 1
INDEX = 'manifests/claim-recovery-inputs-v1.jsonl'
HINTS = 'manifests/claim-recovery-pending-pages-v1.jsonl'
CONFLICTS = 'manifests/claim-recovery-conflicts-v1.jsonl'
PROGRESS = 'checkpoints/claim-recovery-v1.json'
TERMINAL = {'complete', 'available_response_collected', 'validation_failed',
            'superseded_by_split', 'source_limited'}


def enabled(store):
    return store.config.get('claim_receipt_collection', False) is True


def _claim_task(task):
    return task.get('protocol') == 'v2' and task.get('entity') == 'claimActions' and task.get('dialect') == 'squid'


def _receipt_task(task):
    return task.get('source_module') == 'gmx_local_transactions' and task.get('evidence_kind') == 'receipt'


def _signature(path):
    try:
        stat = path.stat()
        return stat.st_ino, stat.st_size, stat.st_mtime_ns
    except FileNotFoundError:
        return None


def _bounds(config):
    high = config.get('claim_receipt_outstanding_high_water', 8)
    low = config.get('claim_receipt_outstanding_low_water', 2)
    if type(high) is not int or not 1 <= high <= 64 or type(low) is not int or not 0 <= low < high:
        raise ValueError('Claim receipt water marks require 1<=high<=64 and 0<=low<high')
    size = config.get('transaction_evidence_batch_size', 20)
    if type(size) is not int or not 1 <= size <= 20:
        raise ValueError('Claim receipt batch size must be 1 through 20')
    return high, low, size


@dataclass
class State:
    entries: dict = field(default_factory=dict)
    input_rows_digest: dict = field(default_factory=dict)
    by_tx: dict = field(default_factory=lambda: defaultdict(dict))
    claim_tasks: dict = field(default_factory=dict)
    receipt_tasks: dict = field(default_factory=dict)
    assigned_claim_tasks: dict = field(default_factory=dict)
    receipt_inputs: set = field(default_factory=set)
    receipts: dict = field(default_factory=lambda: defaultdict(set))
    hints: dict = field(default_factory=dict)
    conflicts: set = field(default_factory=set)
    dirty_claims: set = field(default_factory=set)
    dirty_receipts: set = field(default_factory=set)
    accounts: set = field(default_factory=set)
    cohort_proof: dict | None = None
    cohort_signature: tuple | None = None
    dirty: bool = True
    has_unscheduled: bool = True
    has_anchor_updates: bool = False
    status_signature: tuple = ()
    task_count: int = 0
    index_bytes: int = 0
    source_gaps: list = field(default_factory=list)
    last_report: dict = field(default_factory=dict)


def _state(store):
    state = getattr(store, 'claim_recovery', None)
    if state is None:
        raise ValueError('Claim recovery must be initialized after targeted evidence recovery')
    return state


def _binding():
    # CLI/report-only edits to the preparation module do not invalidate an index.
    return digest((inspect.getsource(preparation._claim_rows) +
                   inspect.getsource(preparation._claim_inputs)).encode())


def _adopt(state, tasks):
    # The driver appends immutable tasks; no full task walk on every refill/tick.
    if len(tasks) < state.task_count:
        raise ValueError('Claim recovery task snapshot shrank')
    for task in tasks[state.task_count:]:
        if _claim_task(task): state.claim_tasks[task['id']] = task
        if _receipt_task(task): state.receipt_tasks[task['id']] = task
        if is_claim_receipt(task): state.assigned_claim_tasks[task['id']] = task
    state.task_count = len(tasks)


def _add_rows(store, state, entry, rows):
    maximum = store.config.get('claim_recovery_max_index_bytes', 256 * 1024**2)
    if type(maximum) is not int or maximum <= 0:
        raise ValueError('claim_recovery_max_index_bytes must be a positive integer')
    for row in rows:
        if row['observation_id'] in state.by_tx[row['transaction_hash']]: continue
        # A conservative overhead allowance bounds this deliberately small index.
        growth = 4 * len(canonical(row).encode()) + 512
        if state.index_bytes + growth > maximum:
            raise RuntimeError('Claim recovery compact index memory allowance reached')
        state.by_tx[row['transaction_hash']][row['observation_id']] = row
        state.index_bytes += growth
    state.entries[entry['input']['id']] = entry
    state.input_rows_digest[entry['input']['id']] = digest(canonical(rows).encode())


def _compact(rows):
    import pyarrow as pa
    import pyarrow.parquet as pq
    keys = sorted({key for row in rows for key in row})
    columns = {key: pa.array([r.get(key) for r in rows], type=pa.string())
        if all(r.get(key) is None for r in rows) else pa.array([r.get(key) for r in rows]) for key in keys}
    stream = pa.BufferOutputStream()
    pq.write_table(pa.table(columns), stream, compression='zstd', use_dictionary=True)
    return stream.getvalue().to_pybytes()


def _scan_claims(store, state, tasks, *, full=False):
    items = preparation._claim_inputs(store, tasks)
    if full and not set(state.entries) <= {item['id'] for item in items}:
        raise ValueError('Previously indexed claim source disappeared or changed')
    for item in items:
        if item['id'] in state.entries:
            if full:
                # A rehashed compact file/journal is not its own source proof.
                # Restart binds every reused compact row back to native raw,
                # exact request and committed acquisition Parquet again.
                expected = list(preparation._claim_rows(item))
                if (state.entries[item['id']]['input'] != item or
                        digest(canonical(expected).encode()) != state.input_rows_digest[item['id']]):
                    raise ValueError('Compact claim index differs from authenticated original source')
            continue
        rows = list(preparation._claim_rows(item))
        part = None
        if rows:
            body = _compact(rows)
            relative = f'tables/discovery/claim_recovery/v1/{item["id"]}.parquet'
            store.write_bytes(relative, body, immutable=True)
            part = {'path': relative, 'sha256': digest(body), 'rows': len(rows), 'bytes': len(body)}
        entry = {'version': VERSION, 'decoder_binding': _binding(), 'input': item, 'part': part,
                 'claim_observations': len(rows)}
        # The immutable compact source precedes its completed-input marker.
        store.append(INDEX, entry)
        _add_rows(store, state, entry, rows)


def _scan_receipts(store, state, tasks, *, reference=False):
    if reference:
        items, state.source_gaps = sources.inputs(store, tasks)
    else:
        items = sources._acquired_inputs(store, tasks)
        items = [{'id': digest(canonical(item).encode()), **item} for item in items]
    for item in items:
        if item['id'] in state.receipt_inputs: continue
        for receipt, _, _ in sources.receipts(item):
            state.receipts[receipt['transactionHash'].lower()].add((receipt['blockHash'].lower(),
                int(receipt['blockNumber'], 16), receipt['status']))
        state.receipt_inputs.add(item['id'])


def _cohort(store, state):
    import pyarrow.parquet as pq
    proof = preparation._cohort(store)
    accounts = set()
    if proof:
        item = proof['accounts_table']
        path = sources.checked(store.root, item['path'], item['sha256'])
        table = pq.ParquetFile(path)
        if table.metadata.num_rows != item['rows']: raise ValueError('Claim cohort row count differs')
        for batch in table.iter_batches(batch_size=4096, columns=['account_canonical']):
            for row in batch.to_pylist():
                account = transactions._address(row['account_canonical'])
                if account != row['account_canonical']: raise ValueError('Claim cohort account is not canonical')
                accounts.add(account)
    state.accounts, state.cohort_proof = accounts, proof
    state.cohort_signature = _signature(store.root / preparation.COHORT)


def initialize(store, tasks):
    """Versioned backfill of both legacy and account-filtered committed claims."""
    if not enabled(store): return {'enabled': False}
    if not store.config.get('targeted_transaction_collection', False):
        raise ValueError('Claim recovery requires targeted_transaction_collection')
    if not hasattr(store, 'transaction_assignment_by_pair'):
        raise ValueError('Initialize ordinary targeted recovery before claim recovery')
    _bounds(store.config)
    import pyarrow.parquet as pq
    state = State()
    binding = _binding()
    for entry in read_journal(store.root / INDEX, store):
        if entry.get('version') != VERSION or entry.get('decoder_binding') != binding:
            raise ValueError('Claim compact index needs an explicit decoder-version migration')
        key = entry['input']['id']
        if key in state.entries:
            if state.entries[key] != entry: raise ValueError('Conflicting claim source index entries')
            continue
        part = entry['part']
        rows = []
        if part:
            path = sources.checked(store.root, part['path'], part['sha256'])
            table = pq.ParquetFile(path)
            if table.metadata.num_rows != part['rows']: raise ValueError('Compact claim row count differs')
            rows = table.read(use_threads=False).to_pylist()
        if len(rows) != entry['claim_observations']: raise ValueError('Compact claim input count differs')
        _add_rows(store, state, entry, rows)
    for hint in read_journal(store.root / HINTS, store): state.hints[hint['id']] = hint
    state.conflicts = {row['id'] for row in read_journal(store.root / CONFLICTS, store)}
    _adopt(state, tasks)
    _scan_claims(store, state, list(state.claim_tasks.values()), full=True)
    _scan_receipts(store, state, list(state.receipt_tasks.values()), reference=True)
    _cohort(store, state)
    store.claim_recovery = state
    return {'enabled': True, 'version': VERSION, 'indexed_inputs': len(state.entries),
            'indexed_claim_transactions': len(state.by_tx), 'cohort_accounts': len(state.accounts)}


def observe_page(store, task, rows, raw_ref):
    """Before cursor commit, record only a source hint; it cannot schedule cash."""
    if not enabled(store): return False
    state = _state(store)
    if _receipt_task(task):
        with store.state_lock:
            state.receipt_tasks[task['id']] = task
            state.dirty_receipts.add(task['id'])
            if is_claim_receipt(task): state.assigned_claim_tasks[task['id']] = task
        return False
    if not _claim_task(task) or not any(row.get('eventName') == 'ClaimFunding' for row in rows):
        return False
    path = sources.inside(store.root, raw_ref)
    hint = {'version': VERSION, 'task_id': task['id'], 'task_fingerprint': digest(canonical(task).encode()),
            'raw_ref': raw_ref, 'raw_sha256': sources.file_hash(path)}
    hint['id'] = digest(canonical(hint).encode())
    with store.state_lock:
        if hint['id'] not in state.hints:
            store.append(HINTS, hint)
            state.hints[hint['id']] = hint
        state.claim_tasks[task['id']] = task
        state.dirty_claims.add(task['id'])
        state.dirty = True
    return True


def _outstanding(state, states):
    return [key for key in state.assigned_claim_tasks if states.get(key, {}).get('status') not in TERMINAL]


def _status_signature(state, states):
    return tuple(sorted((key, states.get(key, {}).get('status'),
                         states.get(key, {}).get('retry_at')) for key in state.assigned_claim_tasks))


def due(store, states):
    """Cheap scheduler predicate: no task scan, source parsing or writes."""
    if not enabled(store): return False
    state = _state(store)
    _, low, _ = _bounds(store.config)
    return (state.dirty or state.has_anchor_updates
            or state.status_signature != _status_signature(state, states)
            or state.cohort_signature != _signature(store.root / preparation.COHORT)
            or state.has_unscheduled and len(_outstanding(state, states)) <= low)


def _conflict(store, state, kind, tx, evidence):
    row = {'version': VERSION, 'kind': kind, 'transaction_hash': tx, 'evidence': evidence,
            'resolution': 'unresolved_no_new_receipt_assignment', 'delivery_proven': False}
    row['id'] = digest(canonical(row).encode())
    if row['id'] not in state.conflicts:
        store.append(CONFLICTS, row)
        state.conflicts.add(row['id'])


def _candidate(store, state, tx, assigned_anchors):
    observations = list(state.by_tx[tx].values())
    qualifying = [row for row in observations if row['account_canonical'] in state.accounts]
    if not qualifying: return None
    hashes, blocks, proofs = set(), set(), []
    for row in sorted(observations, key=lambda r: r['observation_id']):
        if row['expected_block_hash'] is not None: hashes.add(row['expected_block_hash'])
        if row['expected_block_number'] is not None: blocks.add(row['expected_block_number'])
        if row['expected_block_hash'] is not None or row['expected_block_number'] is not None:
            proofs.append({key: row[key] for key in ('observation_id', 'source_ref', 'source_sha256',
                'source_row_index', 'expected_block_hash', 'expected_block_number')})
    for ticket in assigned_anchors.get(tx, []):
        if ticket.get('expected_block_hash') is not None: hashes.add(ticket['expected_block_hash'])
        if ticket.get('expected_block_number') is not None: blocks.add(ticket['expected_block_number'])
    if len(hashes) > 1 or len(blocks) > 1:
        _conflict(store, state, 'indexed_claim_anchor_conflict', tx,
            {'hashes': sorted(hashes), 'blocks': sorted(blocks), 'claim_proofs': proofs,
             'assigned_ticket_ids': sorted(t['id'] for t in assigned_anchors.get(tx, []))})
        return None
    native = state.receipts.get(tx, set())
    if len(native) > 1 or native and (hashes and next(iter(hashes)) != next(iter(native))[0]
                                    or blocks and next(iter(blocks)) != next(iter(native))[1]):
        _conflict(store, state, 'claim_or_native_receipt_anchor_conflict', tx,
            {'hashes': sorted(hashes), 'blocks': sorted(blocks), 'claim_proofs': proofs,
             'receipt_anchors': sorted(native)})
        return None
    selected = min(qualifying, key=lambda r: (int(r['source_timestamp_seconds']), r['source_id'], r['observation_id']))
    entry = state.entries[selected['input_id']]
    return transactions.ticket({**selected, 'reason': 'claim_missing_receipt', 'evidence_kind': 'receipt',
        'expected_block_hash': next(iter(hashes), None), 'expected_block_number': next(iter(blocks), None),
        'anchor_proofs_json': canonical(proofs), 'cohort_proof_json': canonical(state.cohort_proof),
        'compact_observation_part_json': canonical(entry['part']),
        'claim_recovery_version': VERSION, 'candidate_only': True, 'receipt_delivery_proven': False,
        'cohort_membership_is_training_eligibility': False})


def refill(store, tasks, enqueue):
    """Drained-worker refill: authenticate committed inputs, then bounded enqueue.

    Every canonical reason is durable before immutable <=20-hash RPC assignment.
    Existing assignments (including deferred/failed ones) never become new fetch
    tasks. Completed/failed batches release the outstanding queue budget; deferred
    batches retain it as backpressure. All native requests remain in the driver.
    """
    if not enabled(store): return {'enabled': False}
    state = _state(store)
    high, low, size = _bounds(store.config)
    _adopt(state, tasks)
    _scan_claims(store, state, [state.claim_tasks[key] for key in sorted(state.dirty_claims)])
    state.dirty_claims.clear()
    _scan_receipts(store, state, [state.receipt_tasks[key] for key in sorted(state.dirty_receipts)])
    state.dirty_receipts.clear()
    if state.cohort_signature != _signature(store.root / preparation.COHORT): _cohort(store, state)
    # Read only cached receipt task checkpoints, never the entire task inventory.
    states = {key: read_json(store.root / store.checkpoint_path(task), {})
              for key, task in state.assigned_claim_tasks.items()}
    outstanding = _outstanding(state, states)
    capacity = (high - len(outstanding)) * size if len(outstanding) <= low else 0
    assigned = set(store.transaction_assignment_by_pair)
    anchors = defaultdict(list)
    for ticket in store.transaction_tickets.values():
        if ticket['evidence_kind'] == 'receipt' and (ticket.get('expected_block_hash') is not None
                                                    or ticket.get('expected_block_number') is not None):
            anchors[ticket['transaction_hash']].append(ticket)
    candidates, updates, missing, material_updates = [], [], 0, 0
    ordered = sorted(state.by_tx, key=lambda tx: (
        min(int(row['source_timestamp_seconds']) for row in state.by_tx[tx].values()), tx))
    for tx in ordered:
        ticket = _candidate(store, state, tx, anchors)
        if ticket is None: continue
        if ('receipt', tx) in assigned:
            # Assignment may predate this exact native anchor. Retain stronger
            # reasons so the later receipt validator actually checks them; a
            # cohort-proof-only change is not a new material reason.
            stronger = any(ticket.get(field) is not None and
                not any(old.get(field) == ticket[field] for old in anchors.get(tx, []))
                for field in ('expected_block_hash', 'expected_block_number'))
            if stronger:
                material_updates += 1
                if len(updates) < high * size: updates.append(ticket)
            continue
        if tx in state.receipts: continue
        missing += 1
        if len(candidates) < capacity: candidates.append(ticket)
    new_tasks = []
    def register(task):
        enqueue(task)
        if is_claim_receipt(task):
            state.assigned_claim_tasks[task['id']] = task
            state.receipt_tasks[task['id']] = task
            new_tasks.append(task)
    if candidates or updates:
        from gmx_local_recovery import journal_tickets
        journal_tickets(store, updates + candidates, register)
    state.dirty = False
    state.has_unscheduled = missing > len(candidates)
    state.has_anchor_updates = material_updates > len(updates)
    deferred = {key: {'retry_at': states[key].get('retry_at'), 'error': states[key].get('error')}
                for key in outstanding if states.get(key, {}).get('status') == 'deferred'}
    # Only outstanding batches need per-tick checks; assignments remain in the
    # shared registry forever and still suppress duplicate fetches.
    for key in list(state.assigned_claim_tasks):
        if states.get(key, {}).get('status') in TERMINAL: del state.assigned_claim_tasks[key]
    state.status_signature = _status_signature(state, states)
    accepted_raw = {entry['input']['raw_ref'] for entry in state.entries.values()}
    report = {'enabled': True, 'version': VERSION, 'updated_at_utc': utcnow(),
        'status': 'waiting_for_assigned_receipt_retries' if deferred and len(deferred) == len(outstanding) and state.has_unscheduled
                  else 'bounded_receipt_recovery_active' if state.has_unscheduled or outstanding or new_tasks
                  else 'observed_candidate_backlog_assigned_or_covered',
        'indexed_inputs': len(state.entries),
        'indexed_claim_transactions': len(state.by_tx), 'cohort_accounts': len(state.accounts),
        'compact_index_estimated_memory_bytes': state.index_bytes,
        'unscheduled_missing_receipts_before_refill': missing,
        'unscheduled_missing_receipts_after_refill': max(0, missing - len(candidates)),
        'new_reason_tickets': len(candidates) + len(updates), 'new_missing_receipt_tickets': len(candidates),
        'new_material_anchor_tickets': len(updates), 'pending_material_anchor_updates': max(0, material_updates - len(updates)),
        'new_receipt_batches': len(new_tasks),
        'outstanding_receipt_batches': len(outstanding) + len(new_tasks),
        'high_water_batches': high, 'low_water_batches': low,
        'deferred_assigned_claim_batches': deferred,
        'backpressure_policy': 'deferred assignments retain outstanding slots; no automatic gap relabelling or duplicate requests',
        'deferred_without_deadline_limitation': 'all outstanding slots deferred without retry_at can hold the remaining backlog until existing tasks retry or operator intervention',
        'uncommitted_source_hints': sum(h['raw_ref'] not in accepted_raw for h in state.hints.values()),
        'conflict_observations': len(state.conflicts), 'source_gaps': state.source_gaps,
        'cohort_proof': state.cohort_proof, 'network_requests_by_planner': 0,
        'candidate_is_payout': False, 'complete_account_cash_flows': False,
        'limitations': ['ClaimFunding only; no settlement/refund/payment inference',
            'observed cohort membership not ownership or training eligibility',
            'retained/acquired/assigned receipt hashes excluded without claiming delivery',
            'failed/deferred assignments remain explicit existing work or gaps']}
    store.save(PROGRESS, report)  # Never mark assignment progress before enqueue.
    state.last_report = report
    return report
