"""Durable public-read cache and bounded local storage for the GMX collection.

The original gmx_download.PublicReader request fingerprint and raw-body checksum
convention is extended here with compressed evidence, persistent cursors, retry
deferral and a disk reserve. Importing this module never performs network reads.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import wraps
import fcntl
import base64
import gzip
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import socket
import threading
import time
import urllib.error
import urllib.request


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def read_json(path, default=None):
    return json.loads(Path(path).read_text()) if Path(path).exists() else default


def response_validation_error(task, payload, parsed):
    """Reject unusable successful-HTTP bodies before publishing a cache entry.

    These are transport-shape checks for the known adapters. Native identity,
    ordering, interval and accounting checks remain with their source adapter.
    GET chart payloads deliberately have no assumed row schema here.
    """
    if isinstance(parsed, dict) and (parsed.get('errors') or parsed.get('error')):
        return canonical(parsed.get('errors') or parsed.get('error'))
    def invalid(message):
        return 'Invalid expected response: ' + message
    def count(value):
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    is_rpc_batch = isinstance(payload, list) and payload and all(
        isinstance(item, dict) and item.get('jsonrpc') == '2.0' for item in payload)
    if is_rpc_batch:
        if not isinstance(parsed, list) or len(parsed) != len(payload):
            return invalid('JSON-RPC batch lacks one reply per request')
        expected = [item.get('id') for item in payload]
        observed = []
        for reply in parsed:
            if not isinstance(reply, dict):
                return invalid('JSON-RPC batch contains a non-object reply')
            if reply.get('error'):
                return 'JSON-RPC batch error: ' + canonical(reply['error'])
            if reply.get('result') is None:
                return invalid('JSON-RPC batch contains a missing or null result')
            observed.append(reply.get('id'))
            if task.get('dialect') == 'rpc_headers' and not isinstance(reply['result'], dict):
                return invalid('JSON-RPC header batch contains a non-object header')
        if len({canonical(value) for value in observed}) != len(observed) or sorted(map(canonical, observed)) != sorted(map(canonical, expected)):
            return invalid('JSON-RPC batch reply IDs differ from requested IDs')
    elif isinstance(payload, dict) and payload.get('jsonrpc') == '2.0':
        if not isinstance(parsed, dict) or parsed.get('result') is None:
            return invalid('JSON-RPC reply has a missing or null result')
        if parsed.get('id') != payload.get('id'):
            return invalid('JSON-RPC reply ID differs from requested ID')
        if payload.get('method') == 'eth_getLogs' and not isinstance(parsed['result'], list):
            return invalid('eth_getLogs result is not a list')
    dialect = task.get('dialect')
    if dialect == 'indexed_config_logs':
        from gmx_local_indexed_rules_runner import response_validation_error as indexed_error
        return indexed_error(task, payload, parsed)
    if dialect in ('rpc_transactions', 'explorer_transactions'):
        import importlib
        name = 'gmx_local_transactions' if dialect == 'rpc_transactions' else 'gmx_local_rule_history'
        issue = importlib.import_module(name).response_validation_error(task, payload, parsed)
        if issue:
            return invalid(issue)
    if dialect in ('graph', 'squid', 'squid_counts'):
        data = parsed.get('data') if isinstance(parsed, dict) else None
        if not isinstance(data, dict):
            return invalid('GraphQL data object is missing')
        if dialect == 'squid_counts':
            aliases = ['c' + str(index) for index, _ in enumerate(task.get('specifications', []))]
            for alias in aliases:
                value = data.get(alias)
                if not isinstance(value, dict) or not count(value.get('totalCount')):
                    return invalid('GraphQL count observation is missing or invalid: ' + alias)
        else:
            connection = isinstance(payload, dict) and str(payload.get('query', '')).lstrip().startswith('{page:')
            if connection:
                page = data.get('page')
                if not isinstance(page, dict) or not isinstance(page.get('edges'), list):
                    return invalid('GraphQL connection page/edges are missing')
                if any(not isinstance(edge, dict) or not isinstance(edge.get('node'), dict) for edge in page['edges']):
                    return invalid('GraphQL connection contains an invalid node')
                info = page.get('pageInfo')
                if not isinstance(info, dict) or not isinstance(info.get('hasNextPage'), bool) or not count(page.get('totalCount')):
                    return invalid('GraphQL connection termination/count metadata are missing')
                rows = [edge['node'] for edge in page['edges']]
            else:
                rows = data.get('rows')
                if not isinstance(rows, list):
                    return invalid('GraphQL rows list is missing')
            if any(not isinstance(row, dict) or not isinstance(row.get('id'), str) for row in rows):
                return invalid('GraphQL entity rows lack string source IDs')
            if task.get('count_field'):
                value = data.get('count')
                if not isinstance(value, dict) or not count(value.get('totalCount')):
                    return invalid('GraphQL declared totalCount is missing or invalid')
    return None


def read_journal(path, store=None):
    if store is not None:
        with store.state_lock:
            return _read_journal(path, store)
    return _read_journal(path)


def _read_journal(path, store=None):
    """Recover only a torn final record, preserving its bytes before truncation."""
    path = Path(path)
    if not path.exists():
        return []
    values, valid_end = [], 0
    with path.open('rb') as stream:
        while True:
            line = stream.readline()
            if not line:
                break
            try:
                value = json.loads(line)
            except (ValueError, UnicodeError):
                if stream.read(1):
                    raise ValueError('Invalid interior journal record: ' + str(path))
                if store is None:
                    break  # Concurrent read-only snapshots can omit an unfinished tail.
                tail = line
                store.write_bytes('work/journal-recovery/' + digest((str(path)+str(valid_end)).encode()) + '.bin', tail, immutable=True)
                with path.open('r+b') as target:
                    target.truncate(valid_end)
                    target.flush()
                    os.fsync(target.fileno())
                break
            values.append(value)
            valid_end = stream.tell()
            if not line.endswith(b'\n') and store is not None:
                with path.open('ab') as target:
                    target.write(b'\n')
                    target.flush()
                    os.fsync(target.fileno())
    return values


def disk_usage(root):
    # Files, including raw, generated tables, reference inputs, environment and spill.
    logical = allocated = 0
    for parent, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not Path(parent, d).is_symlink()]
        for name in files:
            path = Path(parent, name)
            if not path.is_symlink():
                st = path.stat()
                logical += st.st_size
                allocated += getattr(st, 'st_blocks', (st.st_size + 511) // 512) * 512
    return logical, allocated


class Deferred(RuntimeError):
    def __init__(self, reason, retry_at=None, splittable=False):
        super().__init__(reason)
        self.retry_at, self.splittable = retry_at, splittable


class DiskReserveError(RuntimeError):
    pass


class CollectionStopped(RuntimeError):
    """Cooperative stop before a new request; accepted evidence remains durable."""


def synchronized(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self.state_lock:
            return method(self, *args, **kwargs)
    return wrapped


class Store:
    def __init__(self, root, offline=False):
        self.state_lock = threading.RLock()
        self.stop_requested = threading.Event()
        self._service_locks = {}
        self._service_admission_locks = {}
        self._service_request_users = {}
        self._service_concurrency = {}
        self.concurrent_service_admission_version = 1
        self._cache_locks = {}
        self._reservations = {}
        self._local = threading.local()
        self.root = Path(root).resolve()
        self.config = read_json(self.root / 'config.json')
        if not self.config or Path(self.config['data_root']).resolve() != self.root:
            raise ValueError('Expected existing frozen config.json for this destination')
        self.disk_usage_refresh_seconds = self.config.get('disk_usage_refresh_seconds', 60)
        if type(self.disk_usage_refresh_seconds) is not int or not 60 <= self.disk_usage_refresh_seconds <= 3600:
            raise ValueError('disk_usage_refresh_seconds must be an integer from 60 through 3600')
        # Explicit overrides are bounded independently of the legacy global rate.
        for name in ('service_concurrency', 'requests_per_second_by_service'):
            values = self.config.get(name, {})
            if not isinstance(values, dict):
                raise ValueError(name + ' must be a mapping')
            for service, value in values.items():
                if not isinstance(service, str) or not service or type(value) is not int or value not in (1, 2):
                    raise ValueError(name + ' requires named services with integer values one or two')
        self._service_concurrency.update(self.config.get('service_concurrency', {}))
        self.offline = offline
        self.logical_bytes, self.allocated_bytes = disk_usage(self.root)
        volume = shutil.disk_usage(self.root)
        self.reserve = max(self.config['minimum_free_bytes'], int(volume.total * self.config['reserve_disk_fraction']))
        self.allowance = min(self.config['maximum_dataset_bytes'], self.logical_bytes + volume.free - self.reserve)
        self.last_measure = time.monotonic()
        self.last_service_start = {}
        self.stats = read_json(self.root / 'checkpoints/counters.json', {})
        for key in ('attempts', 'successful_requests', 'failed_attempts', 'transferred_bytes', 'cache_hits', 'active_seconds'):
            self.stats.setdefault(key, 0)
        self.service_retry_at = read_json(self.root / 'checkpoints/services.json', {})
        self.rejected_cache = {row['raw_ref']: row for row in read_journal(self.root / 'manifests/rejected-cache.jsonl')}
        self.started = time.monotonic()
        self.previous_active_seconds = self.stats['active_seconds']
        self.guard(0)

    @contextmanager
    def lock(self):
        with (self.root / '.collector.lock').open('a+') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError('Another collector or preparation process holds the destination lock') from exc
            self.reconcile_requests()
            with self.state_lock:
                self.rejected_cache = {row['raw_ref']: row for row in read_journal(self.root / 'manifests/rejected-cache.jsonl', self)}
            yield

    @synchronized
    def reconcile_requests(self):
        journal = read_journal(self.root / 'manifests/requests.jsonl', self)
        started, finished = {}, {}
        for record in journal:
            identifier = record.get('attempt_id')
            if identifier is None:
                continue
            (finished if record.get('event') == 'finished' else started)[identifier] = record
        for identifier, record in started.items():
            if identifier in finished:
                continue
            expected = record.get('expected_raw_ref')
            candidates = [self.root / expected] if expected else list((self.root / 'raw').rglob(record['request_fingerprint'] + '.jsonl.gz'))
            candidates.extend((self.root / 'raw/errors').glob(f"{record['request_fingerprint']}-{identifier:09}.jsonl.gz"))
            for path in candidates:
                if not path.exists():
                    continue
                raw = path.read_bytes()
                envelope = json.loads(gzip.decompress(raw))
                if envelope.get('attempt_id') != identifier:
                    continue
                result = {'event':'finished','attempt_id':identifier,'request_fingerprint':record['request_fingerprint'],
                          'raw_ref':str(path.relative_to(self.root)), 'success':envelope['success'],
                          'status':envelope['status'], 'response_bytes':envelope['response_bytes'],
                          'stored_bytes':len(raw),'body_sha256':envelope['body_sha256'],'raw_sha256':digest(raw),
                          'elapsed_seconds':envelope['elapsed_seconds'],'error':envelope.get('error'),
                          'recovered_after_interruption':True}
                self.append('manifests/requests.jsonl', result)
                finished[identifier] = result
                break
        if started or finished:
            self.stats['attempts'] = max([self.stats['attempts']] + list(started) + list(finished))
            self.stats['successful_requests'] = sum(bool(x['success']) for x in finished.values())
            self.stats['failed_attempts'] = sum(not x['success'] for x in finished.values())
            self.stats['transferred_bytes'] = sum(x.get('response_bytes',0) for x in finished.values())
            self.stats['interrupted_attempts_without_durable_response'] = len(set(started)-set(finished))
            self.counters()

    def _current_reservation(self):
        stack = getattr(self._local, 'reservations', [])
        return stack[-1] if stack else None

    @contextmanager
    def reserve_capacity(self, additional):
        """Reserve future disk use while another service is also in flight."""
        token = object()
        with self.state_lock:
            # A new reservation adds to all earlier reservations, including any
            # nested reservation belonging to this same thread.
            self._guard(additional, credit_current=False)
            self._reservations[token] = additional
            if not hasattr(self._local, 'reservations'):
                self._local.reservations = []
            self._local.reservations.append(token)
        try:
            yield
        finally:
            with self.state_lock:
                self._local.reservations.pop()
                self._reservations.pop(token)

    def _consume_reservation(self, growth):
        token = self._current_reservation()
        if token in self._reservations:
            self._reservations[token] = max(0, self._reservations[token] - max(0, growth))

    @synchronized
    def guard(self, additional):
        self._guard(additional, credit_current=True)

    def _guard(self, additional, credit_current):
        if not isinstance(additional, int) or isinstance(additional, bool) or additional < 0:
            raise ValueError('Capacity checks require nonnegative integer bytes')
        reserved = sum(self._reservations.values())
        own = self._reservations.get(self._current_reservation(), 0) if credit_current else 0
        additional = reserved + max(0, additional - own)
        volume = shutil.disk_usage(self.root)
        if time.monotonic() - self.last_measure >= self.disk_usage_refresh_seconds:
            self.logical_bytes, self.allocated_bytes = disk_usage(self.root)
            self.last_measure = time.monotonic()
        if volume.free - additional < self.reserve:
            raise DiskReserveError('Free space reserve would be crossed; accepted pages are retained')
        if self.logical_bytes + additional > self.allowance:
            raise DiskReserveError('Dataset allowance would be crossed; accepted pages are retained')

    @synchronized
    def write_bytes(self, relative, body, immutable=False):
        target = self.root / relative
        if not target.resolve().is_relative_to(self.root):
            raise ValueError('Output escapes data root')
        if immutable and target.exists():
            if target.read_bytes() != body:
                raise ValueError('Refusing to replace immutable evidence: ' + str(relative))
            return str(relative)
        # Reserve full temporary size, including replacement overlap.
        self.guard(len(body) + 8192)
        target.parent.mkdir(parents=True, exist_ok=True)
        old_bytes = target.stat().st_size if target.exists() else 0
        temporary = target.with_name(target.name + '.tmp')
        with temporary.open('wb') as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        self.logical_bytes += len(body) - old_bytes
        self._consume_reservation(len(body) - old_bytes)
        return str(relative)

    @synchronized
    def save(self, relative, value):
        return self.write_bytes(relative, (json.dumps(value, indent=2, sort_keys=True) + '\n').encode())

    @synchronized
    def append(self, relative, value):
        body = (canonical(value) + '\n').encode()
        self.guard(len(body) + 4096)
        target = self.root / relative
        if not target.resolve().is_relative_to(self.root):
            raise ValueError('Output escapes data root')
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('ab') as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        self.logical_bytes += len(body)
        self._consume_reservation(len(body))

    @synchronized
    def counters(self):
        self.stats['active_seconds'] = self.previous_active_seconds + time.monotonic() - self.started
        self.save('checkpoints/counters.json', self.stats)

    def checkpoint_path(self, task):
        return 'checkpoints/chunks/' + digest(task['id'].encode()) + '.json'

    @synchronized
    def checkpoint(self, task):
        cp = read_json(self.root / self.checkpoint_path(task), {'task_id': task['id'], 'status': 'pending', 'cursor': '', 'rows': 0, 'pages': []})
        if cp.get('pages'):
            last = cp['pages'][-1]
            target = self.root / last['raw_ref']
            if not target.exists() or digest(target.read_bytes()) != last['raw_sha256']:
                raise ValueError('Last committed raw page failed checksum: ' + task['id'])
        return cp

    @synchronized
    def save_checkpoint(self, task, cp):
        cp['updated_at_utc'] = utcnow()
        cp['task_fingerprint'] = digest(canonical(task).encode())
        self.save(self.checkpoint_path(task), cp)

    def raw_folder(self, task):
        if task.get('start') is None:
            return f"raw/{task.get('protocol','shared')}/{task['entity']}/time=unknown"
        instant = datetime.fromtimestamp(task['start'], timezone.utc)
        return f"raw/{task.get('protocol','shared')}/{task['entity']}/year={instant.year:04}/month={instant.month:02}"

    def _check_stop(self):
        if self.stop_requested.is_set():
            raise CollectionStopped('Collection stop requested; retained responses are checkpointed')

    def _wait_or_stop(self, delay):
        self._check_stop()
        if delay > 0 and self.stop_requested.wait(delay):
            raise CollectionStopped('Collection stopped during pacing or retry backoff')
        self._check_stop()

    def set_service_concurrency(self, service, concurrency):
        """Drained-only, in-memory benchmark control; normal service default is one."""
        if not isinstance(service, str) or not service or type(concurrency) is not int or concurrency not in (1, 2):
            raise ValueError('Service concurrency must be one or two')
        with self.state_lock:
            if self._service_request_users.get(service, 0):
                raise RuntimeError('Drain service requests before changing concurrency')
            self._service_concurrency[service] = concurrency
            self._service_locks[service] = threading.BoundedSemaphore(concurrency)

    def _raise_service_cooldown(self, service):
        with self.state_lock:
            deadline = self.service_retry_at.get(service, 0)
        if deadline > time.time():
            raise Deferred('Service is waiting for its Retry-After/backoff deadline', deadline)

    def _publish_service_cooldown(self, service, deadline):
        with self.state_lock:
            deadline = max(deadline, self.service_retry_at.get(service, 0))
            self.service_retry_at[service] = deadline
            self.save('checkpoints/services.json', self.service_retry_at)
        return deadline

    @contextmanager
    def _service_admission(self, service):
        with self.state_lock:
            gate = self._service_admission_locks.setdefault(service, threading.Lock())
        with gate:
            self._raise_service_cooldown(service)
            with self.state_lock:
                rate = self.config.get('requests_per_second_by_service', {}).get(service, self.config['initial_requests_per_second_per_service'])
                if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 < rate <= 1000:
                    raise ValueError('Invalid service request-start rate')
                delay = max(0, 1 / rate - (time.monotonic() - self.last_service_start.get(service, 0)))
            self._wait_or_stop(delay)
            self._raise_service_cooldown(service)
            yield

    def request(self, task, payload, method='POST'):
        """Bounded service concurrency with separate shared request-start pacing."""
        self._check_stop()
        fingerprint = digest(canonical({'url': task['url'], 'method': method, 'payload': payload}).encode())
        cache_key = self.raw_folder(task) + '/' + fingerprint
        with self.state_lock:
            service_lock = self._service_locks.setdefault(task['service'], threading.BoundedSemaphore(self._service_concurrency.get(task['service'], 1)))
            self._service_request_users[task['service']] = self._service_request_users.get(task['service'], 0) + 1
            cache_lock, users = self._cache_locks.get(cache_key, (threading.Lock(), 0))
            self._cache_locks[cache_key] = (cache_lock, users + 1)
        try:
            # The cache lock additionally protects identical physical cache paths
            # if callers label the same endpoint with different service names.
            with service_lock, cache_lock:
                self._check_stop()
                return self._request(task, payload, method)
        finally:
            with self.state_lock:
                self._service_request_users[task['service']] -= 1
                _, users = self._cache_locks[cache_key]
                if users == 1:
                    del self._cache_locks[cache_key]
                else:
                    self._cache_locks[cache_key] = (cache_lock, users - 1)

    def _request(self, task, payload, method):
        service, url = task['service'], task['url']
        fingerprint = digest(canonical({'url': url, 'method': method, 'payload': payload}).encode())
        raw_ref = f'{self.raw_folder(task)}/{fingerprint}.jsonl.gz'
        target = self.root / raw_ref
        visited = set()
        while target.exists():
            if raw_ref in visited:
                raise ValueError('Rejected cache replacement chain has a cycle')
            visited.add(raw_ref)
            raw_body = target.read_bytes()
            envelope = json.loads(gzip.decompress(raw_body))
            original = envelope['body'].encode('utf-8')
            if envelope['request_fingerprint'] != fingerprint or digest(original) != envelope['body_sha256'] or not envelope['success']:
                raise ValueError('Cached evidence fingerprint/checksum failed')
            parsed = json.loads(original)
            rejected = response_validation_error(task, payload, parsed)
            if rejected is None:
                self._check_stop()
                with self.state_lock:
                    self.stats['cache_hits'] += 1
                return parsed, raw_ref
            # Preserve previously accepted but unusable bodies at their immutable
            # path. A rejection journal explains the distinct replacement path.
            replacement = f'{self.raw_folder(task)}/{fingerprint}-after-rejected-{digest(raw_body)}.jsonl.gz'
            record = {'raw_ref': raw_ref, 'raw_sha256': digest(raw_body),
                      'request_fingerprint': fingerprint, 'reason': rejected,
                      'replacement_raw_ref': replacement, 'rejected_at_utc': utcnow(),
                      'original_response_preserved': True}
            with self.state_lock:
                if raw_ref not in self.rejected_cache:
                    self.append('manifests/rejected-cache.jsonl', record)
                    self.rejected_cache[raw_ref] = record
                elif self.rejected_cache[raw_ref]['replacement_raw_ref'] != replacement:
                    raise ValueError('Cached rejection points to another response generation')
            raw_ref = replacement
            target = self.root / raw_ref
        self._check_stop()
        if self.offline:
            raise Deferred('Offline cache missing for request ' + fingerprint)
        with self.state_lock:
            retry_at = self.service_retry_at.get(service, 0)
        if retry_at > time.time():
            raise Deferred('Service is waiting for its Retry-After/backoff deadline', retry_at)
        request_body = canonical(payload).encode() if method == 'POST' else None
        maximum = task.get('max_response_bytes', 16 * 1024 * 1024)
        last_reason = None
        family = task['service'] + ':' + task['entity']
        attempt_limits = [self.config.get('maximum_request_attempts', 4),
                          self.config.get('maximum_request_attempts_by_query_family', {}).get(family, 4)]
        if any(isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4 for value in attempt_limits):
            raise ValueError('maximum_request_attempts must be an integer from 1 through 4')
        attempts = min(attempt_limits)
        for attempt in range(attempts):
            parsed, evidence, transient, splittable, retry_seconds, last_reason = self._perform_attempt(
                task, payload, method, request_body, fingerprint, raw_ref, maximum)
            if evidence['success']:
                return parsed, raw_ref
            if retry_seconds is not None:
                retry_at = time.time() + retry_seconds
                retry_at = self._publish_service_cooldown(service, retry_at)
                self._check_stop()
                raise Deferred(last_reason, retry_at, splittable)
            if not transient or attempt == attempts - 1 or splittable:
                retry_at = time.time()+300 if transient else None
                task_timeout = (evidence.get('transport_timeout') is True and evidence['status'] is None
                    and family in self.config.get('task_scoped_transport_timeout_families', []))
                if retry_at and evidence['status'] in (None, 429, 500, 502, 503, 504) and not task_timeout:
                    retry_at = self._publish_service_cooldown(service, retry_at)
                self._check_stop()
                raise Deferred(last_reason, retry_at, splittable)
            self._wait_or_stop(min(30, 2 ** (attempt + 1) + random.uniform(0, 1)))
        raise Deferred(last_reason)

    def _perform_attempt(self, task, payload, method, request_body, fingerprint, raw_ref, maximum):
        self._check_stop()
        service, url = task['service'], task['url']
        parsed = last_reason = None
        with self.reserve_capacity(maximum * 2 + 1024 * 1024):
            with self._service_admission(service):
                with self.state_lock:
                    self._raise_service_cooldown(service)
                    self.stats['attempts'] += 1
                    attempt_id = self.stats['attempts']
                    started = time.monotonic()
                    evidence = {'request_fingerprint': fingerprint, 'url': url, 'method': method, 'request': payload,
                                'service': service, 'attempt_id': attempt_id, 'started_at_utc': utcnow(),
                                'success': False, 'status': None, 'body': '', 'truncated': False, 'expected_raw_ref':raw_ref}
                    self.append('manifests/requests.jsonl', {'event': 'started', **{k:v for k,v in evidence.items() if k != 'body'}})
                    self.counters()
                req = urllib.request.Request(url, data=request_body, method=method, headers={
                    'Content-Type': 'application/json', 'Accept': 'application/json',
                    'User-Agent': 'gmx-local-research-collector/1.0 (public read-only; contact repository dannkoh/agentic-risk-team)'})
                self._check_stop()
                with self.state_lock:
                    self.last_service_start[service] = time.monotonic()
            # Admission is released immediately before the bounded transport;
            # bodies may overlap while request starts remain service-paced.
            transient = False
            splittable = False
            retry_seconds = None
            body = b''
            try:
                evidence['transport_started_at_utc'] = utcnow()
                try:
                    response = urllib.request.urlopen(req, timeout=45)
                except urllib.error.HTTPError as exc:
                    response = exc
                with response:
                    evidence['status'] = response.status
                    retry_value = response.headers.get('Retry-After')
                    if retry_value:
                        try:
                            retry_seconds = float(retry_value)
                        except ValueError:
                            try:
                                retry_seconds = max(0, parsedate_to_datetime(retry_value).timestamp() - time.time())
                            except (TypeError, ValueError, OverflowError):
                                retry_seconds = 300
                        if not math.isfinite(retry_seconds) or retry_seconds < 0:
                            retry_seconds = 300
                    if retry_seconds is not None and evidence['status'] in (429, 500, 502, 503, 504):
                        self._publish_service_cooldown(service, time.time() + retry_seconds)
                    elif evidence['status'] == 429:
                        retry_seconds = 300
                        self._publish_service_cooldown(service, time.time() + retry_seconds)
                    # Bounded in-memory chunk, not an unbounded annual download.
                    body = response.read(maximum + 1)
                evidence['transport_finished_at_utc'] = utcnow()
                try:
                    evidence['body'] = body.decode('utf-8', errors='strict')
                except UnicodeError:
                    evidence['body_base64'] = base64.b64encode(body).decode('ascii')
                    raise
                evidence['truncated'] = len(body) > maximum
                if evidence['truncated']:
                    splittable = True
                    raise ValueError('Response exceeds bounded chunk size')
                if evidence['status'] != 200:
                    transient = evidence['status'] in (429, 500, 502, 503, 504)
                    raise ValueError('HTTP ' + str(evidence['status']))
                parsed = json.loads(body)
                message = response_validation_error(task, payload, parsed)
                if message is not None:
                    if task.get('dialect') == 'indexed_config_logs':
                        from gmx_local_indexed_rules_runner import RATE_LIMIT_PREFIX
                        if message.startswith(RATE_LIMIT_PREFIX):
                            # Blockscout may report application throttling with HTTP200.
                            # End this attempt and persist the shared cooldown before retry.
                            retry_seconds = max(retry_seconds or 0, 300)
                    low = message.lower()
                    splittable = any(word in low for word in ('too many', 'block range', 'response size', 'size limit', 'limit exceeded', 'exceeds limit', 'query returned more'))
                    # A node's explicit log-query timeout is a range failure:
                    # retrying identical bounds cannot exercise the driver's
                    # bounded halving. Transport timeouts and generic overload
                    # errors retain their existing retry/cooldown behavior.
                    rpc_error = parsed.get('error') if isinstance(parsed, dict) else None
                    if (isinstance(payload, dict) and payload.get('method') == 'eth_getLogs'
                            and isinstance(rpc_error, dict)
                            and str(rpc_error.get('message', '')).strip().lower()
                            in ('log query timed out', 'log query timeout')):
                        splittable = True
                    # Arbitrum can reject a large log range with this native
                    # byte-limit error instead of returning a large HTTP body.
                    # Let the existing driver halve the range; a failed range
                    # still never advances its committed cursor.
                    if (isinstance(payload, dict) and payload.get('method') == 'eth_getLogs'
                            and isinstance(rpc_error, dict) and rpc_error.get('code') == -32000
                            and re.fullmatch(r'logs matched by query exceeds data byte limit of [1-9][0-9]*',
                                             str(rpc_error.get('message', '')).strip().lower())):
                        splittable = True
                    transient = message.startswith('Invalid expected response:') or any(word in low for word in ('timeout', 'timed out', 'temporar', 'rate limit'))
                    raise ValueError(message)
                evidence['success'] = True
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
                last_reason = str(exc)
                transient = True
                evidence['transport_timeout'] = isinstance(exc, (socket.timeout, TimeoutError)) or isinstance(getattr(exc, 'reason', None), (socket.timeout, TimeoutError))
            except http.client.HTTPException as exc:
                body = getattr(exc, 'partial', b'')
                evidence['body_base64'] = base64.b64encode(body).decode('ascii')
                last_reason = str(exc)
                transient = True
            except (ValueError, UnicodeError) as exc:
                last_reason = str(exc)
            evidence.setdefault('transport_finished_at_utc', utcnow())
            evidence.update(body_sha256=digest(body), response_bytes=len(body), elapsed_seconds=time.monotonic()-started)
            if not evidence['success']:
                evidence['error'] = last_reason
            compressed = gzip.compress((canonical(evidence) + '\n').encode(), mtime=0)
            output = raw_ref if evidence['success'] else f"raw/errors/{fingerprint}-{attempt_id:09}.jsonl.gz"
            with self.state_lock:
                self.stats['transferred_bytes'] += len(body)
                self.stats['successful_requests' if evidence['success'] else 'failed_attempts'] += 1
                self.write_bytes(output, compressed, immutable=True)
                self.append('manifests/requests.jsonl', {'event': 'finished', 'attempt_id': attempt_id,
                    'request_fingerprint': fingerprint, 'raw_ref': output, 'success': evidence['success'],
                    'status': evidence['status'], 'response_bytes': len(body), 'stored_bytes': len(compressed),
                    'body_sha256': digest(body), 'raw_sha256': digest(compressed), 'elapsed_seconds': evidence['elapsed_seconds'],
                    'error': evidence.get('error')})
                self.counters()
        return parsed, evidence, transient, splittable, retry_seconds, last_reason


def gql(value):
    if isinstance(value, dict):
        if set(value) == {'__enum__'}:
            token = value['__enum__']
            if not token.replace('_', '').isalnum():
                raise ValueError('Invalid GraphQL enum')
            return token
        return '{' + ','.join(k + ':' + gql(v) for k,v in sorted(value.items())) + '}'
    if isinstance(value, (list, tuple)):
        return '[' + ','.join(gql(v) for v in value) + ']'
    return canonical(value)


def graphql_payload(task, cursor, page_size=None):
    where = dict(task.get('where', {}))
    for field in task.get('enum_fields', []):
        if field in where and not isinstance(where[field], dict):
            where[field] = {'__enum__': where[field]}
    if cursor:
        where['id_gt'] = cursor
    size = page_size or task.get('page_size', 500)
    if task['dialect'] == 'squid':
        args = f"limit:{size},orderBy:{task.get('order_by','id_ASC')},where:{gql(where)}"
    else:
        args = f"first:{size},orderBy:{task.get('order_by','id')},orderDirection:asc,where:{gql(where)}"
    query = '{rows:' + task['root_field'] + '(' + args + '){' + ' '.join(task['fields']) + '}'
    if task.get('count_field'):
        query += ' count:' + task['count_field'] + '(orderBy:id_ASC,first:1,where:' + gql(task.get('where', {})) + '){totalCount}'
    return {'query': query + '}'}


def validate_page(task, rows, cursor):
    if not isinstance(rows, list):
        raise ValueError('Expected a list of entity records')
    ids = [row['id'] for row in rows]
    # The service uses database collation (mixed-case addresses do not follow
    # Python ordinal comparison). Retain the source order and exact cursor;
    # the runner checks uniqueness across all pages and before/after counts.
    if len(set(ids)) != len(ids) or cursor and cursor in ids:
        raise ValueError('ID cursor failed to advance uniquely in source order')
    field = task.get('time_field')
    if field:
        for row in rows:
            if row.get(field) is None or not task['start'] <= int(row[field]) < task['end']:
                raise ValueError('Returned record falls outside frozen [start,end) query bounds')
    return ids


def parquet_bytes(rows):
    """Flat typed analysis rows; arbitrary monetary integers stay lossless strings."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    keys = sorted({key for row in rows for key in row})
    integer_keys = {'chain_id', 'timestamp', 'block', 'blockNumber', 'blockTimestamp', 'snapshotTimestamp',
                    'log_index', 'transaction_index', 'row_index', 'start', 'end', 'timeKey', 'transactionIndex', 'logIndex'}
    columns = {}
    for key in keys:
        values = [row.get(key) for row in rows]
        nonnull = [v for v in values if v is not None]
        if key in integer_keys:
            columns[key] = pa.array([None if v is None else int(v) for v in values], type=pa.int64())
        elif nonnull and all(isinstance(v, bool) for v in nonnull):
            columns[key] = pa.array(values, type=pa.bool_())
        else:
            columns[key] = pa.array([None if v is None else canonical(v) if isinstance(v, (dict,list)) else str(v) for v in values], type=pa.string())
    table = pa.table(columns)
    buffer = pa.BufferOutputStream()
    pq.write_table(table, buffer, compression='zstd', use_dictionary=True)
    return buffer.getvalue().to_pybytes()
