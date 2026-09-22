"""Explicit transport routes for unstarted, already admitted native headers.

Logical tasks, admissions and source requirements are unchanged. A route is
persisted before its first request and copied into each actual source page.
Historical replay authenticates that retained approval, not today's settings.
"""
from copy import deepcopy
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from gmx_local_store import canonical, digest, read_json, Deferred

VERSION = 1
ORIGINAL = 'original'
FIELDS = ('name', 'url', 'service', 'maximum_batch_items', 'approval_ref', 'approval_sha256')


def is_header(task):
    return (task.get('protocol') == 'chain' and task.get('source_module') == 'gmx_local_headers'
            and task.get('dialect') == 'rpc_headers' and task.get('entity') == 'blockHeaders')


def _spec(value):
    if not isinstance(value, dict) or set(value) != set(FIELDS):
        raise ValueError('Approved header route fields differ')
    name, url, service = value['name'], value['url'], value['service']
    if not isinstance(name, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', name) or name == ORIGINAL:
        raise ValueError('Invalid approved header route name')
    if not isinstance(service, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', service):
        raise ValueError('Invalid approved header route service')
    if not isinstance(url, str):raise ValueError('Header route URL is missing')
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Header route must be an explicit public HTTPS URL without credentials')
    if type(value['maximum_batch_items']) is not int or not 20 <= value['maximum_batch_items'] <= 100:
        raise ValueError('Header route must be approved for the full 20-item task batch')
    if not isinstance(value['approval_ref'], str) or not value['approval_ref'] or Path(value['approval_ref']).is_absolute():
        raise ValueError('Header route approval must be a retained relative reference')
    if not isinstance(value['approval_sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', value['approval_sha256']):
        raise ValueError('Header route approval checksum is invalid')
    return deepcopy(value)


def _approval(store, spec):
    root = store.root.resolve();path = root / spec['approval_ref']
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError('Header route approval escapes the data root')
    stat = path.stat()
    if stat.st_size > 1024 * 1024:raise ValueError('Header route approval exceeds bounded size')
    signature = (spec['approval_ref'], spec['approval_sha256'], stat.st_size, stat.st_mtime_ns, stat.st_ino)
    cache = getattr(store, '_header_route_approvals', {})
    if signature not in cache:
        body = path.read_bytes()
        if digest(body) != spec['approval_sha256']:
            raise ValueError('Retained header route approval checksum/shape differs')
        proof = json.loads(body)
        if len(cache) >= 16:cache.clear()
        cache[signature] = proof;store._header_route_approvals = cache
    proof = cache[signature]
    if (not isinstance(proof, dict) or proof.get('endpoint') != spec['url']
            or proof.get('provider_service') != spec['service']
            or type(proof.get('chain_id')) is not int or proof['chain_id'] != 42161
            or proof.get('method') != 'eth_getBlockByNumber'
            or type(proof.get('maximum_tested_batch_items')) is not int
            or proof['maximum_tested_batch_items'] < spec['maximum_batch_items']
            or proof.get('all_requested_number_hashes_verified') is not True
            or proof.get('all_response_ids_exact') is not True
            or proof.get('full_native_control_result_equal_to_original') is not True):
        raise ValueError('Header route approval lacks matching bounded native capability proof')
    return proof


def initialize(store):
    configured = store.config.get('approved_header_routes', [])
    shards = store.config.get('header_route_shards', [ORIGINAL])
    if not isinstance(configured, list) or len(configured) > 3:
        raise ValueError('At most three approved header routes are supported')
    registry = {}
    for item in configured:
        spec = _spec(item)
        if spec['name'] in registry or any(x['url'] == spec['url'] or x['service'] == spec['service'] for x in registry.values()):
            raise ValueError('Header route names, URLs and service buckets must be distinct')
        _approval(store, spec);registry[spec['name']] = spec
    if (not isinstance(shards, list) or not 1 <= len(shards) <= 32
            or any(not isinstance(x, str) or x not in {ORIGINAL, *registry} for x in shards)):
        raise ValueError('Header route shards must name original or configured routes')
    if any(x != ORIGINAL for x in shards) and store.config.get('header_evidence_reuse') is not True:
        raise ValueError('Header routing requires header_evidence_reuse')
    store.header_route_registry = registry
    store.header_route_shards = tuple(shards)
    store.header_route_service_cache = {}
    return {'approved_routes': list(registry), 'shards': list(shards), 'task_definitions_changed': False}


def _registry(store):
    if not hasattr(store, 'header_route_registry'):initialize(store)
    return store.header_route_registry


def validate_saved(store, task, route, *, for_request=False):
    if not is_header(task) or not isinstance(route, dict):raise ValueError('Header route requires native header task')
    wanted = {'version', 'task_id', 'task_fingerprint', 'route_id', *FIELDS}
    if (set(route) != wanted or route['version'] != VERSION or type(route['version']) is not int
            or route['task_id'] != task['id'] or route['task_fingerprint'] != digest(canonical(task).encode())
            or route['route_id'] != digest(canonical({k:v for k,v in route.items() if k != 'route_id'}).encode())):
        raise ValueError('Saved header route is not bound to its immutable logical task')
    spec = _spec({k:route[k] for k in FIELDS});proof = _approval(store, spec)
    if proof.get('original_provider') != task.get('url'):
        raise ValueError('Header route control was not compared against this logical source provider')
    if spec['url'] == task.get('url') or spec['service'] == task.get('service'):
        raise ValueError('Independent header route must have a distinct URL and service bucket')
    if for_request and _registry(store).get(spec['name']) != spec:
        raise Deferred('Saved header route is no longer approved; its task remains resumable on that route')
    return route


def select(store, task, cp):
    if not is_header(task):return None
    if cp.get('header_route') is not None:
        return validate_saved(store, task, cp['header_route'])
    # Existing accepted pages, fixed reuse plans and prior attempts keep their
    # original provider. A service failure never triggers route reassignment.
    if (cp.get('pages') or cp.get('header_reuse_plan') is not None
            or cp.get('status', 'pending') != 'pending' or cp.get('error') or cp.get('retry_at')):
        return None
    registry = _registry(store)
    name = store.header_route_shards[int(digest(task['id'].encode()), 16) % len(store.header_route_shards)]
    if name == ORIGINAL:return None
    spec = registry[name]
    route = {'version': VERSION, 'task_id': task['id'], 'task_fingerprint': digest(canonical(task).encode()), **spec}
    route['route_id'] = digest(canonical(route).encode())
    return validate_saved(store, task, route)


def service(store, task, cp):
    if not is_header(task):return task.get('service', '')
    _registry(store)
    route = cp.get('header_route')
    token = (route.get('route_id') if isinstance(route, dict) else None, cp.get('status', 'pending'),
             bool(cp.get('pages')), cp.get('header_reuse_plan') is not None, bool(cp.get('error')), bool(cp.get('retry_at')))
    cache = store.header_route_service_cache
    if task['id'] in cache and cache[task['id']][0] == token:return cache[task['id']][1]
    route = select(store, task, cp)
    result = route['service'] if route else task.get('service', '')
    if len(cache) >= 250000:cache.clear()
    cache[task['id']] = (token, result)
    return result


def prepare(store, task, cp):
    route = select(store, task, cp)
    if route is not None:
        validate_saved(store, task, route)
        if cp.get('header_route') is None:
            if cp.get('task_id') not in (None, task['id']) or cp.get('task_fingerprint') not in (None, digest(canonical(task).encode())):
                raise ValueError('Unstarted header checkpoint identity differs')
            cp['header_route'] = deepcopy(route)
            store.save_checkpoint(task, cp)
    return route


def request_task(store, logical, effective, cp):
    route = cp.get('header_route')
    if route is None:return effective
    validate_saved(store, logical, route, for_request=True)
    if len(effective['blocks']) > route['maximum_batch_items']:
        raise ValueError('Header residual exceeds approved full-batch capacity')
    return {**effective, 'url': route['url'], 'service': route['service']}


def page_task(store, logical, page):
    route = page.get('header_route')
    checkpoint = read_json(store.root / store.checkpoint_path(logical), {})
    saved = checkpoint.get('header_route')
    if route is None:
        if saved is not None:raise ValueError('Routed header source page lacks its persisted transport proof')
        return logical
    validate_saved(store, logical, route)
    if saved != route:raise ValueError('Header page transport differs from the pre-request checkpoint route')
    return {**logical, 'url': route['url'], 'service': route['service']}
