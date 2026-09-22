"""Indexed Config runner; no import-time work or implicit inventory.

The owning collector holds its destination writer lock and supplies an enqueue
callback that durably journals a child before returning. Store alone handles
network requests, pacing, retry and disk bounds. Verification never requests or
writes. Saturated responses are witnesses, not duplicated accepted table rows.
"""
from copy import deepcopy
from pathlib import Path
import gzip
import json
import sys

import gmx_local_indexed_rules as adapter
import gmx_local as driver
import gmx_local_store as storage
from gmx_local_store import canonical, digest, parquet_bytes, utcnow

DIALECT = 'indexed_config_logs'
VERSION = 1
MAX_BYTES = 8 * 1024 * 1024
TERMINAL = frozenset({'available_response_collected', 'superseded_by_split', 'source_limited'})
ERROR_CONTROL = {'status': '0', 'message': 'NOTOK', 'result': 'rate limit'}
RATE_LIMIT_PREFIX = 'Invalid expected response: Indexed Config source rate limit'


def plan_tasks(lo, hi, *, event_names=adapter.EVENT_NAMES):
    return [{**task, 'priority': 30, 'max_response_bytes': MAX_BYTES,
             'start': None, 'end': None, 'time_field': None}
            for task in adapter.tasks(lo, hi, event_names=event_names)]


def response_validation_error(task, payload, response):
    """Add this branch to Store.response_validation_error before enabling."""
    try:
        validate_task(task)
        if (payload is None and isinstance(response, dict) and response.get('status') == '0'
                and response.get('message') == 'NOTOK' and isinstance(response.get('result'), str)
                and 'rate limit' in response['result'].lower()):
            return RATE_LIMIT_PREFIX + '; original response retained'
        issue = adapter.response_validation_error(task, payload, response)
    except (ValueError, KeyError, TypeError) as exc:
        issue = str(exc)
    return 'Invalid expected response: ' + issue if issue else None


def validate_task(task):
    expected_url = adapter.query(task)
    if (task.get('url') != expected_url or task.get('dialect') != DIALECT
            or task.get('source_module') != 'gmx_local_indexed_rules'
            or task.get('service') != adapter.SERVICE or task.get('method') != 'GET'
            or task.get('protocol') != 'v2' or task.get('entity') != 'indexedConfigWrites'
            or task.get('table') != 'indexed_risk_parameter_observations'
            or task.get('payload') is not None or task.get('start') is not None or task.get('end') is not None
            or task.get('time_field') is not None or task.get('source_record_cap') != adapter.CAP
            or type(task.get('max_response_bytes')) is not int
            or not 1 <= task['max_response_bytes'] <= MAX_BYTES):
        raise ValueError('Indexed Config task routing, bounds or response limit differs')
    return expected_url


def _version(value):
    if type(value) is not int or value != VERSION:
        raise ValueError('Unsupported indexed Config evidence/normalization version')


def _file(store, ref, sha=None):
    if not isinstance(ref, str):
        raise ValueError('Missing indexed Config proof reference')
    path = (store.root / ref).resolve()
    if not path.is_relative_to(store.root.resolve()):
        raise ValueError('Indexed Config proof escapes destination root')
    raw = path.read_bytes()
    if sha is not None and digest(raw) != sha:
        raise ValueError('Indexed Config original file checksum differs')
    return raw


def read_response(store, task, ref, sha=None):
    """Authenticate original GET, body and exact response shape; no cache call."""
    url = validate_task(task)
    raw = _file(store, ref, sha)
    if len(raw) > 2 * task['max_response_bytes'] + 65536:
        raise ValueError('Compressed indexed evidence exceeds its bounded envelope')
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        encoded = stream.read(2 * task['max_response_bytes'] + 65537)
    if len(encoded) > 2 * task['max_response_bytes'] + 65536:
        raise ValueError('Indexed evidence decompression limit exceeded')
    env = json.loads(encoded)
    body = env.get('body')
    fingerprint = digest(canonical({'url': url, 'method': 'GET', 'payload': None}).encode())
    if (not isinstance(body, str) or env.get('url') != url or env.get('method') != 'GET'
            or 'request' not in env or env['request'] is not None or env.get('service') != adapter.SERVICE
            or env.get('request_fingerprint') != fingerprint or env.get('success') is not True
            or type(env.get('status')) is not int or env['status'] != 200
            or env.get('truncated') is not False or env.get('error')):
        raise ValueError('Original indexed request/HTTP binding differs')
    encoded_body = body.encode()
    if (type(env.get('response_bytes')) is not int or env['response_bytes'] != len(encoded_body)
            or len(encoded_body) > task['max_response_bytes'] or digest(encoded_body) != env.get('body_sha256')):
        raise ValueError('Original indexed response checksum/size differs')
    response = json.loads(body)
    rows = adapter.parse(task, response)
    return response, rows, {'raw_ref': ref, 'raw_sha256': digest(raw), 'raw_bytes': len(raw),
        'query_url': url, 'request_fingerprint': fingerprint, 'body_sha256': digest(encoded_body),
        'response_bytes': len(encoded_body), 'source_rows': len(rows),
        'from_block': task['from_block'], 'to_block_exclusive': task['to_block_exclusive'],
        'event_name': task['event_name'], 'indexed_evidence_version': VERSION,
        'outcome': adapter.outcome(task, rows)}


def _witness(store, task, witness):
    if not isinstance(witness, dict):
        raise ValueError('Missing indexed response witness')
    _version(witness.get('indexed_evidence_version'))
    _, rows, expected = read_response(store, task, witness['raw_ref'], witness['raw_sha256'])
    if canonical(expected) != canonical(witness):
        raise ValueError('Saved indexed response witness differs from original replay')
    return rows


def _split_manifest(task, witness):
    children = adapter.split_tasks(task)
    body = {'version': VERSION, 'parent_task_id': task['id'],
        'parent_task_fingerprint': digest(canonical(task).encode()),
        'saturated_raw_ref': witness['raw_ref'], 'saturated_raw_sha256': witness['raw_sha256'],
        'children': children}
    ref = 'manifests/indexed-config-splits/' + digest(canonical(body).encode()) + '.json'
    return ref, (canonical(body) + '\n').encode(), children


def parse_page(store, task, page, envelope=None):
    _version(page.get('indexed_normalization_version'))
    _, rows, witness = read_response(store, task, page['raw_ref'], page['raw_sha256'])
    if envelope is not None:
        original = json.loads(gzip.decompress(_file(store, page['raw_ref'], page['raw_sha256'])))
        if canonical(envelope) != canonical(original):
            raise ValueError('Caller envelope differs from original indexed raw')
    if (len(rows) >= adapter.CAP or page.get('rows') != len(rows)
            or page.get('cursor_before') != '' or page.get('cursor_after') != 'bounded_indexed_response'
            or page.get('indexed_response_witness') != witness):
        raise ValueError('Indexed leaf page differs from its bounded response')
    return rows


def _parts(store, task, page, rows):
    expected_parts = []
    identity = digest((task['id'] + '\n' + page['raw_ref']).encode())
    groups = driver.partitioned_rows(task, driver.analysis_rows(task, rows, page['raw_ref']))
    for partition, normalized in groups.items():
        ref = f"tables/acquisition/{task['table']}/protocol={task['protocol']}/{partition}/{identity}.parquet"
        encoded = parquet_bytes(normalized)
        expected_parts.append({'path': ref, 'sha256': digest(encoded), 'bytes': len(encoded), 'rows': len(normalized)})
        if _file(store, ref, digest(encoded)) != encoded:
            raise ValueError('Indexed Parquet differs from exact raw replay')
    if expected_parts != page.get('parquet_parts'):
        raise ValueError('Indexed Parquet partition inventory differs')
    if (page.get('parquet_ref') != (expected_parts[0]['path'] if len(expected_parts) == 1 else None)
            or page.get('parquet_sha256') != (expected_parts[0]['sha256'] if len(expected_parts) == 1 else None)):
        raise ValueError('Indexed primary Parquet reference differs')


def verify_checkpoint(store, task, cp, *, scheduled_tasks=None, require_scheduled_children=True):
    """Read-only full raw/Parquet replay, including zero-page capped witnesses.

    For superseded parents, scheduled_tasks must be a prebuilt mapping of durable
    task IDs to tasks (or a lookup callable). Do not scan a large journal per task.
    Pending/deferred precommit checkpoints may legitimately lack a response.
    """
    validate_task(task)
    if cp.get('task_id') != task['id'] or cp.get('task_fingerprint') != digest(canonical(task).encode()):
        raise ValueError('Indexed checkpoint immutable task fingerprint differs')
    pages = cp.get('pages')
    if not isinstance(pages, list) or len(pages) > 1 or type(cp.get('rows')) is not int or cp['rows'] < 0:
        raise ValueError('Indexed task has invalid page inventory or row count')
    witness = cp.get('indexed_response_witness')
    status = cp.get('status')
    if witness is None:
        if pages or cp['rows'] or cp.get('cursor') != '' or status in TERMINAL:
            raise ValueError('Indexed checkpoint lacks original response proof')
        return {'pages': 0, 'rows': 0, 'witnesses': 0, 'status': status}
    rows = _witness(store, task, witness)
    outcome = adapter.outcome(task, rows)
    if pages:
        parsed = parse_page(store, task, pages[0])
        _parts(store, task, pages[0], parsed)
        if cp['rows'] != len(parsed) or cp.get('cursor') != 'bounded_indexed_response':
            raise ValueError('Indexed leaf checkpoint row/cursor count differs')
    elif cp['rows'] != 0 or cp.get('cursor') != '':
        raise ValueError('Uncommitted/capped response cannot count accepted table rows')
    split = cp.get('indexed_split_plan')
    if split is not None:
        ref, blob, children = _split_manifest(task, witness)
        if not outcome['split_required'] or split != {'path': ref, 'sha256': digest(blob)}:
            raise ValueError('Indexed split plan differs from capped response')
        if _file(store, ref, digest(blob)) != blob:
            raise ValueError('Original indexed child plan differs')
    if status in TERMINAL:
        expected_status = 'superseded_by_split' if outcome['split_required'] else (
            'source_limited' if outcome['single_block_saturation'] else 'available_response_collected')
        if status != expected_status or cp.get('indexed_coverage') != {k:v for k,v in outcome.items() if k != 'children'}:
            raise ValueError('Terminal indexed outcome differs from original response')
        if (cp.get('complete_requested_coverage') is not False or cp.get('complete_chain_history') is not False
                or cp.get('completion_kind') != 'indexed_config_range_response'):
            raise ValueError('Indexed evidence must not assert native/history completion')
        if expected_status == 'available_response_collected' and len(pages) != 1:
            raise ValueError('Uncapped indexed completion requires its actual response page')
        if expected_status != 'available_response_collected' and pages:
            raise ValueError('Capped parent rows cannot duplicate child accepted observations')
        if expected_status == 'superseded_by_split':
            if split is None or cp.get('split_children') != [t['id'] for t in children]:
                raise ValueError('Saturated parent lacks exact child planning proof')
            if require_scheduled_children:
                if scheduled_tasks is None:
                    raise ValueError('Durable child task inventory required for superseded parent verification')
                for child in children:
                    scheduled = scheduled_tasks(child['id']) if callable(scheduled_tasks) else scheduled_tasks.get(child['id'])
                    if scheduled is None or canonical(scheduled) != canonical(child):
                        raise ValueError('Child was not durably scheduled with the exact split query')
    return {'pages': len(pages), 'rows': cp['rows'], 'witnesses': 1,
            'retained_source_rows': len(rows), 'status': status, 'native_history_complete': False}


def run_indexed(store, task, enqueue, page_budget=None):
    """Collect at most one bounded response; never issue a cap-tail query."""
    validate_task(task)
    # Prevent accidental use before Store rejects HTTP200 application errors.
    if storage.response_validation_error(task, None, ERROR_CONTROL) is None:
        raise ValueError('Indexed Config Store validation branch is not integrated')
    cp = deepcopy(store.checkpoint(task))
    if cp.get('task_fingerprint') is None:
        if cp.get('pages') or cp.get('rows') or cp.get('cursor') or cp.get('status') != 'pending':
            raise ValueError('Existing indexed checkpoint lacks its immutable task fingerprint')
        cp['task_fingerprint'] = digest(canonical(task).encode())
    verify_checkpoint(store, task, cp, require_scheduled_children=False)
    if cp.get('status') in TERMINAL or cp.get('status') == 'validation_failed':
        return cp, 0
    if page_budget is not None and page_budget <= 0:
        return cp, 0
    witness = cp.get('indexed_response_witness')
    if witness is None:
        response, ref = store.request(task, None, method='GET')
        retained, rows, witness = read_response(store, task, ref)
        if canonical(response) != canonical(retained):
            raise ValueError('Returned indexed response differs from retained raw')
        # Durable raw exists before this fixed witness or any table row.
        cp.update(indexed_response_witness=witness, status='active')
        store.save_checkpoint(task, cp)
    else:
        rows = _witness(store, task, witness)
    outcome = adapter.outcome(task, rows)
    used = 0
    if outcome['split_required']:
        ref, blob, children = _split_manifest(task, witness)
        store.write_bytes(ref, blob, immutable=True)
        cp['indexed_split_plan'] = {'path': ref, 'sha256': digest(blob)}
        store.save_checkpoint(task, cp)
        # Callback must return only after durable, immutable, deduplicated enqueue.
        for child in children:
            enqueue(child)
        cp.update(status='superseded_by_split', split_children=[t['id'] for t in children])
    elif outcome['single_block_saturation']:
        cp.update(status='source_limited')
    else:
        if not cp['pages']:
            driver.commit_page(store, task, cp, rows, witness['raw_ref'], 'bounded_indexed_response',
                {'indexed_normalization_version': VERSION, 'indexed_response_witness': witness})
            used = 1
        cp.update(status='available_response_collected')
    cp.update(indexed_coverage={k:v for k,v in outcome.items() if k != 'children'},
              complete_requested_coverage=False, complete_chain_history=False,
              completion_kind='indexed_config_range_response', completed_at_utc=utcnow())
    store.save_checkpoint(task, cp)
    return cp, used
