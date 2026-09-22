"""Reuse committed native headers without synthesizing an RPC response.

Only actual header pages enter the bounded index. A fixed plan separately names
original source proofs and the residual RPC batch. The caller durably saves the
plan before requesting, commits only newly returned rows, and verifies the union.
"""
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
import gzip
import json
from pathlib import Path
import threading

import gmx_local_headers as headers
from gmx_local_store import canonical, digest, parquet_bytes, read_json, utcnow
from gmx_local_transactions import _hash, _quantity

VERSION = 1
SOURCE_PREFIX = 'manifests/header-reuse/sources/'
SUMMARY = 'manifests/header-reuse/index-summary.json'
MAX_BATCH = 20
DEFAULT_MAX_ENTRIES = 250000
PAGE_CACHE_SIZE = 8
VERIFICATION_CACHE_SIZE = 4096
TERMINAL = {'available_response_collected', 'available_evidence_reused'}


@dataclass
class Index:
    maximum: int
    members: dict = field(default_factory=dict)
    heights: dict = field(default_factory=dict)
    conflicts: set = field(default_factory=set)
    verified: OrderedDict = field(default_factory=OrderedDict)
    rows_cache: OrderedDict = field(default_factory=OrderedDict)
    source_pages: set = field(default_factory=set)
    capacity_skipped: int = 0
    lock: object = field(default_factory=threading.RLock)


def _state(store):
    chain = store.config.get('chain_id', 42161)
    if type(chain) is not int or chain != 42161:
        raise ValueError('Header reuse requires Arbitrum chain_id 42161')
    if not hasattr(store, 'header_reuse_index'):
        maximum = store.config.get('header_reuse_maximum_index_entries', DEFAULT_MAX_ENTRIES)
        if type(maximum) is not int or not 1 <= maximum <= 1000000:
            raise ValueError('Header reuse index bound must be 1..1000000 entries')
        store.header_reuse_index = Index(maximum)
    return store.header_reuse_index


def _blocks(values):
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_BATCH:
        raise ValueError('Expected 1..20 declared native header blocks')
    result, seen = [], set()
    for item in values:
        if not isinstance(item, dict) or type(item.get('number')) is not int or item['number'] < 0:
            raise ValueError('Header block number must be an exact nonnegative integer')
        value = {'number': item['number'], 'hash': _hash(item.get('hash'))}
        if value['number'] in seen:
            raise ValueError('Repeated or conflicting height within header batch')
        seen.add(value['number'])
        result.append(value)
    return result


def _scope(task):
    if 'chain_id' in task and (type(task['chain_id']) is not int or task['chain_id'] != 42161):
        raise ValueError('Header task declares a different chain_id')
    if (task.get('dialect') != 'rpc_headers' or task.get('protocol') != 'chain'
            or task.get('source_module') != 'gmx_local_headers'
            or task.get('entity') != 'blockHeaders' or task.get('method', 'POST') != 'POST'
            or not isinstance(task.get('url'), str) or not isinstance(task.get('service'), str)):
        raise ValueError('Expected source-qualified native header task')
    return digest(canonical({'chain': 42161, 'url': task['url'], 'service': task['service']}).encode())


def _path(store, relative):
    if not isinstance(relative, str) or Path(relative).is_absolute():
        raise ValueError('Expected relative retained evidence path')
    root = store.root.resolve()
    path = root / relative
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError('Retained header evidence escapes data root')
    return path


def _checked(path, checksum):
    raw = path.read_bytes()
    if not isinstance(checksum, str) or digest(raw) != checksum:
        raise ValueError('Retained header evidence checksum mismatch: ' + str(path))
    return raw


def _envelope(store, task, page):
    path = _path(store, page['raw_ref'])
    maximum = task.get('max_response_bytes', 1048576)
    if type(maximum) is not int or maximum < 1:
        raise ValueError('Header response limit must be a positive integer')
    maximum = min(maximum, 1048576)
    if path.stat().st_size > maximum * 3 + 65536:
        raise ValueError('Retained header envelope exceeds bound')
    raw = _checked(path, page['raw_sha256'])
    with gzip.open(path, 'rb') as stream:
        body = stream.read(maximum * 3 + 65537)
    if len(body) > maximum * 3 + 65536:
        raise ValueError('Retained header decompressed envelope exceeds bound')
    return json.loads(body)


def _parse(task, blocks, envelope):
    effective = {**task, 'blocks': _blocks(blocks)}
    payload = headers.payload(effective)
    expected = digest(canonical({'url': task['url'], 'method': 'POST', 'payload': payload}).encode())
    if (not isinstance(envelope, dict) or envelope.get('success') is not True
            or envelope.get('status') != 200 or envelope.get('truncated') is not False
            or envelope.get('url') != task['url'] or envelope.get('service') != task['service']
            or envelope.get('method') != 'POST' or envelope.get('request') != payload
            or envelope.get('request_fingerprint') != expected):
        raise ValueError('Original header request/response provenance differs')
    body = envelope.get('body')
    if not isinstance(body, str) or digest(body.encode()) != envelope.get('body_sha256') or len(body.encode()) != envelope.get('response_bytes'):
        raise ValueError('Original native header body checksum/size differs')
    response = json.loads(body)
    rows = headers.parse(effective, response)
    native = {item['id']: item['result'] for item in response}
    for index, row in enumerate(rows, 1):
        value = native[index]
        for name in ('hash', 'parentHash'):
            _hash(value.get(name))
        for name in ('number', 'timestamp'):
            _quantity(value.get(name))
        if not isinstance(value.get('transactions'), list):
            raise ValueError('Native header transaction hash array missing')
        for tx in value['transactions']:
            _hash(tx)
        if row['block_number'] != effective['blocks'][index - 1]['number']:
            raise ValueError('Native header number differs')
    return rows


def _validate_plan(task, plan):
    _scope(task)
    requested = _blocks(task['blocks'])
    if (not isinstance(plan, dict) or plan.get('version') != VERSION
            or plan.get('task_id') != task['id']
            or plan.get('task_fingerprint') != digest(canonical(task).encode())
            or plan.get('requested_blocks') != requested
            or plan.get('plan_id') != digest(canonical({k: v for k, v in plan.items() if k != 'plan_id'}).encode())):
        raise ValueError('Header reuse plan identity/fingerprint differs')
    reused = plan.get('reused')
    if not isinstance(reused, list) or len(reused) > len(requested):
        raise ValueError('Malformed header reuse membership')
    for item in reused:
        if not isinstance(item, dict) or type(item.get('number')) is not int or item['number'] < 0:
            raise ValueError('Malformed reused header block number')
        _hash(item.get('hash'))
        if not isinstance(item.get('source_ref'), str) or not isinstance(item.get('source_sha256'), str):
            raise ValueError('Malformed reused header source descriptor')
    pairs = [(item.get('number'), item.get('hash')) for item in reused]
    if len(set(pairs)) != len(pairs):
        raise ValueError('Duplicate header reuse membership')
    wanted = {(item['number'], item['hash']) for item in requested}
    if not set(pairs) <= wanted:
        raise ValueError('Reused header is outside requested number/hash membership')
    residual = [item for item in requested if (item['number'], item['hash']) not in set(pairs)]
    if plan.get('request_blocks') != residual:
        raise ValueError('Header reuse residual overlaps or omits declared membership')
    return requested


def request_task(task, plan):
    _validate_plan(task, plan)
    return {**task, 'blocks': deepcopy(plan['request_blocks'])} if plan['request_blocks'] else None


def parse_page(store, task, page, envelope):
    _scope(task)
    blocks = _blocks(page.get('request_blocks', task['blocks']))
    requested = _blocks(task['blocks'])
    if not all(block in requested for block in blocks):
        raise ValueError('Actual header page exceeds original task membership')
    cp = read_json(_path(store, store.checkpoint_path(task)), {})
    if cp.get('header_reuse_plan') is not None:
        _validate_plan(task, cp['header_reuse_plan'])
        if blocks != cp['header_reuse_plan']['request_blocks']:
            raise ValueError('Actual header request differs from fixed residual plan')
    from gmx_local_header_routes import page_task
    return _parse(page_task(store, task, page), blocks, envelope)


def _descriptor(store, task, page):
    return {'version': VERSION, 'source_task': deepcopy(task),
        'source_task_fingerprint': digest(canonical(task).encode()),
        'source_checkpoint_ref': store.checkpoint_path(task), 'source_page': deepcopy(page)}


def _authenticate(store, descriptor):
    if descriptor.get('version') != VERSION:
        raise ValueError('Unknown header source descriptor version')
    task, page = descriptor['source_task'], descriptor['source_page']
    _scope(task)
    _blocks(task['blocks'])
    fingerprint = digest(canonical(task).encode())
    if descriptor.get('source_task_fingerprint') != fingerprint or descriptor.get('source_checkpoint_ref') != store.checkpoint_path(task):
        raise ValueError('Original header source task fingerprint differs')
    cp = read_json(_path(store, descriptor['source_checkpoint_ref']), {})
    if cp.get('task_fingerprint') != fingerprint or cp.get('status') in ('validation_failed', 'source_limited'):
        raise ValueError('Header source is not an authenticated accepted checkpoint')
    if not any(canonical(saved) == canonical(page) for saved in cp.get('pages', [])):
        raise ValueError('Header source page is not durably committed')
    rows = parse_page(store, task, page, _envelope(store, task, page))
    if len(rows) != page.get('rows'):
        raise ValueError('Committed header page row count differs')
    parts = page.get('parquet_parts')
    if parts is None:
        parts = [{'path': page['parquet_ref'], 'sha256': page['parquet_sha256'], 'rows': page['rows']}] if page.get('parquet_ref') else []
    from gmx_local import analysis_rows, partitioned_rows
    from gmx_local_header_routes import page_task
    groups = partitioned_rows(task, analysis_rows(page_task(store, task, page), rows, page['raw_ref']))
    if len(groups) != len(parts) or sum(part['rows'] for part in parts) != len(rows):
        raise ValueError('Committed header part inventory differs')
    matched = set()
    for part in parts:
        body = _checked(_path(store, part['path']), part['sha256'])
        partition = next((key for key in groups if '/' + key + '/' in part['path']), None)
        if partition is None or partition in matched or len(groups[partition]) != part['rows']:
            raise ValueError('Committed header partition membership differs')
        if parquet_bytes(groups[partition]) != body:
            raise ValueError('Header Parquet differs from original native result replay')
        matched.add(partition)
    return rows


def _signature(store, descriptor, source_ref):
    page = descriptor['source_page']
    refs = [source_ref, descriptor['source_checkpoint_ref'], page['raw_ref']]
    refs.extend(part['path'] for part in page.get('parquet_parts', []))
    if page.get('parquet_ref'):
        refs.append(page['parquet_ref'])
    result = []
    for ref in sorted(set(refs)):
        st = _path(store, ref).stat()
        result.append((ref, st.st_size, st.st_mtime_ns, st.st_ino))
    return tuple(result)


def _cache(state, ref, rows):
    state.rows_cache[ref] = rows
    state.rows_cache.move_to_end(ref)
    while len(state.rows_cache) > PAGE_CACHE_SIZE:
        state.rows_cache.popitem(last=False)


def _remember_verified(state, ref, signature):
    state.verified[ref] = signature
    state.verified.move_to_end(ref)
    while len(state.verified) > VERIFICATION_CACHE_SIZE:
        state.verified.popitem(last=False)


def _load_source(store, entry):
    state = _state(store)
    ref = entry['source_ref']
    if not ref.startswith(SOURCE_PREFIX) or not ref.endswith('.json'):
        raise ValueError('Unexpected header source descriptor location')
    path = _path(store, ref)
    if path.stat().st_size > 128 * 1024:
        raise ValueError('Header source descriptor exceeds bound')
    body = _checked(path, entry['source_sha256'])
    descriptor = json.loads(body)
    signature = _signature(store, descriptor, ref)
    if state.verified.get(ref) != signature:
        rows = _authenticate(store, descriptor)
        _remember_verified(state, ref, signature)
        _cache(state, ref, rows)
    elif ref not in state.rows_cache:
        rows = parse_page(store, descriptor['source_task'], descriptor['source_page'],
                          _envelope(store, descriptor['source_task'], descriptor['source_page']))
        _cache(state, ref, rows)
    else:
        state.rows_cache.move_to_end(ref)
    return descriptor, state.rows_cache[ref]


def observe_committed(store, task, cp):
    """Index only hash-authenticated actual pages after their CP is durable."""
    if task.get('dialect') != 'rpc_headers' or cp.get('status') in ('validation_failed', 'source_limited'):
        return
    state, scope = _state(store), _scope(task)
    with state.lock:
        for page in cp.get('pages', []):
            descriptor = _descriptor(store, task, page)
            body = (canonical(descriptor) + '\n').encode()
            checksum = digest(body)
            ref = SOURCE_PREFIX + checksum + '.json'
            if ref in state.source_pages:
                continue
            requested = _blocks(page.get('request_blocks', task['blocks']))
            if (len(state.members) >= state.maximum
                    and not any((scope, item['number']) in state.heights for item in requested)):
                state.capacity_skipped += len(requested)
                continue
            rows = _authenticate(store, descriptor)
            additions = []
            for rpc_id, row in enumerate(rows, 1):
                number, block_hash = row['block_number'], row['block_hash']
                key, height = (scope, number, block_hash), (scope, number)
                previous_hash = state.heights.get(height)
                if previous_hash is not None and previous_hash != block_hash:
                    state.conflicts.add(height)
                entry = {'number': number, 'hash': block_hash, 'source_ref': ref,
                    'source_sha256': checksum, 'source_rpc_id': rpc_id,
                    'source_result_sha256': digest(row['header_json'].encode())}
                if key in state.members:
                    if state.members[key]['source_result_sha256'] != entry['source_result_sha256']:
                        state.conflicts.add(height)
                    continue
                if len(state.members) + len(additions) >= state.maximum:
                    state.capacity_skipped += 1
                    continue
                additions.append((key, height, entry))
            # Do not retain page metadata for duplicate-only or capacity-skipped
            # sources. Native verification above remains bounded to one page.
            if additions:
                store.write_bytes(ref, body, immutable=True)
                _remember_verified(state, ref, _signature(store, descriptor, ref))
                _cache(state, ref, rows)
                state.source_pages.add(ref)
                for key, height, entry in additions:
                    state.members[key] = entry
                    state.heights.setdefault(height, entry['hash'])


def initialize(store, tasks, states=None):
    """Single startup scan of supplied tasks; no request-journal rescans."""
    if hasattr(store, 'header_reuse_index'):
        del store.header_reuse_index
    state = _state(store)
    header_tasks = [task for task in tasks if task.get('dialect') == 'rpc_headers']
    pending, excluded_failed = [], 0
    for task in header_tasks:
        cp = states.get(task['id'], {}) if states is not None else read_json(_path(store, store.checkpoint_path(task)), {})
        observe_committed(store, task, cp)
        if cp.get('status', 'pending') in ('pending', 'active', 'deferred') and not cp.get('pages'):
            pending.append(task)
        excluded_failed += cp.get('status') in ('validation_failed', 'source_limited')
    full = mixed = references = pending_refs = 0
    for task in pending:
        scope = _scope(task)
        blocks = _blocks(task['blocks'])
        count = sum((scope, item['number'], item['hash']) in state.members
                    and (scope, item['number']) not in state.conflicts for item in blocks)
        pending_refs += len(blocks)
        references += count
        full += count == len(blocks)
        mixed += 0 < count < len(blocks)
    summary = {'version': VERSION, 'at': utcnow(), 'accepted_header_locators': len(state.members),
        'authenticated_actual_source_pages': len(state.source_pages), 'maximum_index_entries': state.maximum,
        'capacity_skipped_headers': state.capacity_skipped, 'conflicting_source_heights': len(state.conflicts),
        'excluded_failed_or_source_limited_batches': excluded_failed,
        'pending_no_page_batches': len(pending), 'pending_block_references': pending_refs,
        'currently_reusable_pending_references': references, 'fully_reusable_pending_batches': full,
        'mixed_pending_batches': mixed, 'whole_batch_request_opportunities': full,
        'request_savings_scope': 'Potential avoided batch dispatches; exact-batch cache hits already avoid HTTP. Mixed reuse reduces RPC items, not the number of batch HTTP requests.',
        'cached_native_pages_maximum': PAGE_CACHE_SIZE,
        'verification_metadata_pages_maximum': VERIFICATION_CACHE_SIZE,
        'indexed_source_page_metadata_maximum': state.maximum,
        'network_requests': 0,
        'complete_historical_header_coverage': False}
    store.save(SUMMARY, summary)
    return summary


def prepare_plan(store, task):
    state, scope = _state(store), _scope(task)
    blocks = _blocks(task['blocks'])
    with state.lock:
        reused = []
        for block in blocks:
            if (scope, block['number']) in state.conflicts:
                raise ValueError('Conflicting accepted native headers at requested source/height')
            entry = state.members.get((scope, block['number'], block['hash']))
            if entry is not None:
                _load_source(store, entry)
                reused.append(deepcopy(entry))
        selected = {(entry['number'], entry['hash']) for entry in reused}
        plan = {'version': VERSION, 'task_id': task['id'], 'task_fingerprint': digest(canonical(task).encode()),
            'requested_blocks': blocks, 'reused': reused,
            'request_blocks': [block for block in blocks if (block['number'], block['hash']) not in selected]}
        plan['plan_id'] = digest(canonical(plan).encode())
        _validate_plan(task, plan)
        return plan


def reused_rows(store, task, plan):
    _validate_plan(task, plan)
    state, scope = _state(store), _scope(task)
    result = []
    with state.lock:
        for entry in plan['reused']:
            if (scope, entry['number']) in state.conflicts:
                raise ValueError('Previously planned header now has conflicting accepted source evidence')
            descriptor, rows = _load_source(store, entry)
            if _scope(descriptor['source_task']) != scope:
                raise ValueError('Reused header source URL/service/chain differs')
            rpc_id = entry.get('source_rpc_id')
            if type(rpc_id) is not int or not 1 <= rpc_id <= len(rows):
                raise ValueError('Reused header original RPC identity is invalid')
            row = rows[rpc_id - 1]
            if (row['block_number'], row['block_hash']) != (entry['number'], entry['hash']) or digest(row['header_json'].encode()) != entry.get('source_result_sha256'):
                raise ValueError('Reused original RPC result/number/hash differs')
            result.append(deepcopy(row))
    return result


def coverage(store, task, plan, new_rows):
    requested = _validate_plan(task, plan)
    old_rows = reused_rows(store, task, plan)
    actual = [(row['block_number'], row['block_hash']) for row in new_rows]
    expected = [(block['number'], block['hash']) for block in plan['request_blocks']]
    if actual != expected:
        raise ValueError('Collected native header rows differ from fixed residual membership/order')
    rows = old_rows + list(new_rows)
    if len({(row['block_number'], row['block_hash']) for row in rows}) != len(requested):
        raise ValueError('Header evidence union overlaps or is incomplete')
    return {'status': 'available_evidence_reused' if not new_rows else 'available_response_collected',
        'mode': 'reused_only' if not new_rows else 'collected_and_reused' if old_rows else 'collected_only',
        'requested_blocks': len(requested), 'reused_headers': len(old_rows),
        'newly_collected_headers': len(new_rows), 'verified_headers': len(rows),
        'all_requested_headers_verified': True, 'gaps': [],
        'minimum_timestamp': min(row['timestamp'] for row in rows),
        'maximum_timestamp': max(row['timestamp'] for row in rows)}


def verify_checkpoint(store, task, cp, new_rows):
    plan = cp['header_reuse_plan']
    _validate_plan(task, plan)
    if cp.get('task_fingerprint') != digest(canonical(task).encode()):
        raise ValueError('Header checkpoint immutable task fingerprint differs')
    reused_rows(store, task, plan)
    if len(cp.get('pages', [])) > 1 or len(new_rows) != cp.get('rows', 0):
        raise ValueError('Header bounded-page count or newly collected row tally differs')
    if new_rows or cp.get('status') in TERMINAL:
        result = coverage(store, task, plan, new_rows)
        if cp.get('status') in TERMINAL:
            if cp['status'] != result['status'] or cp.get('coverage') != result:
                raise ValueError('Terminal header evidence coverage differs from exact replay')
        return result
    if cp.get('pages'):
        raise ValueError('Residual header page is empty')
    return {'mode': 'fixed_plan_pending_residual', 'reused_headers': len(plan['reused']),
            'newly_collected_headers': 0, 'requested_blocks': len(task['blocks']),
            'all_requested_headers_verified': False}
