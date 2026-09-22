"""Pure registry of already scheduled V2 relationship-key queries.

The caller rebuilds this registry from durable task definitions and checkpoint
states. Plan first, durably journal the residual task, then register it. Planning
never reserves keys, performs I/O or treats a failed query as coverage. Source
spelling is exact: canonical account/hex display identity is not SQL collation.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json

KEY_FILTERS = {'orders': 'id_in', 'positionFeesEntities': 'orderKey_in',
               'swapInfos': 'orderKey_in', 'swapFeesInfos': 'transactionHash_in'}


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def task_id(task):
    """Same query-only identity used by gmx_local_v2._task; no schema I/O."""
    query = {'where': task['where'], 'fields': task['fields'], 'url': task['url']}
    return 'v2:' + task['entity'] + ':' + hashlib.sha256(_canonical(query).encode()).hexdigest()[:24]


def _specification(task):
    entity = task.get('entity')
    field = KEY_FILTERS.get(entity)
    if task.get('protocol') != 'v2' or task.get('dialect') != 'squid' or not field:
        return None
    where = task.get('where', {})
    if field not in where:
        return None
    keys = where.get(field)
    if not isinstance(keys, list) or not keys or any(not isinstance(key, str) or not key for key in keys):
        raise ValueError('Relationship query needs a nonempty exact string key list')
    if task.get('root_field') != entity or task.get('order_by') != 'id_ASC':
        raise ValueError('Relationship registry requires the declared V2 entity and stable ID order')
    fields = task.get('fields')
    if not isinstance(fields, list) or 'id' not in fields or any(not isinstance(value, str) for value in fields):
        raise ValueError('Relationship source fields must include id')
    # Equality of every non-key predicate prevents a narrower earlier request
    # from suppressing a broader query that happens to share the same order key.
    domain = _canonical({'url': task['url'], 'protocol': task['protocol'], 'dialect': task['dialect'],
                         'entity': entity, 'key_filter': field, 'root_field': task['root_field'],
                         'other_where': {key: value for key, value in where.items() if key != field}})
    selected = frozenset(fields)
    return domain, selected, tuple(sorted(set(keys))), field


def _recoverable(checkpoint):
    checkpoint = checkpoint or {}
    status = checkpoint.get('status', 'pending')
    if checkpoint.get('recoverable') is False:
        return False
    if status == 'deferred':
        # A future/past retry deadline or explicit recoverability is evidence of
        # resumable work. Permanent HTTP/schema errors must not suppress recovery.
        return checkpoint.get('retry_at') is not None or checkpoint.get('recoverable') is True
    return status in ('pending', 'active', 'complete')


class Registry:
    """Key reference counts keep overlapping completed batches independently valid.

    One dictionary entry per unique key replaces a large set of task IDs per key.
    Removing a failed task decrements only its keys; another recoverable task can
    still cover an overlap. Definitions store compact query metadata rather than
    copying the repeated task context and source-field lists.
    """
    def __init__(self, tasks=(), checkpoints=None):
        self._groups = {}
        self._records = {}
        checkpoints = checkpoints or {}
        for task in tasks:
            self.register(task, checkpoints.get(task['id']))

    def _activate(self, record, active):
        if record['active'] == active:
            return
        group = self._groups.setdefault(record['domain'], {}).setdefault(record['fields'], {})
        for key in record['keys']:
            count = group.get(key, 0) + (1 if active else -1)
            if count < 0:
                raise ValueError('Relationship registry reference count underflow')
            if count:
                group[key] = count
            else:
                group.pop(key, None)
        record['active'] = active

    def register(self, task, checkpoint=None):
        """Call only after this exact task is durable, or when rebuilding saved work."""
        spec = _specification(task)
        if spec is None:
            return False
        if task.get('id') != task_id(task):
            raise ValueError('Relationship task ID disagrees with its query')
        domain, fields, keys, key_filter = spec
        existing = self._records.get(task['id'])
        if existing is not None:
            if (existing['domain'], existing['fields'], existing['keys']) != (domain, fields, keys):
                raise ValueError('Relationship task ID collision')
            self._activate(existing, _recoverable(checkpoint))
            return True
        record = {'domain': domain, 'fields': fields, 'keys': keys, 'key_filter': key_filter,
                  'active': False}
        self._records[task['id']] = record
        self._activate(record, _recoverable(checkpoint))
        return True

    def set_state(self, task_identifier, checkpoint):
        """Invalidate failed work or reactivate an explicitly recoverable retry."""
        record = self._records[task_identifier]
        self._activate(record, _recoverable(checkpoint))

    def plan(self, child):
        """Return a residual task and diagnostic key split, without reserving it."""
        spec = _specification(child)
        if spec is None:
            raise ValueError('Not a supported V2 relationship task')
        if child.get('id') != task_id(child):
            raise ValueError('Proposed relationship task ID disagrees with its query')
        domain, fields, keys, key_filter = spec
        compatible = [counts for selected, counts in self._groups.get(domain, {}).items()
                      if fields <= selected]
        covered = [key for key in keys if any(counts.get(key, 0) for counts in compatible)]
        uncovered = [key for key in keys if not any(counts.get(key, 0) for counts in compatible)]
        residual = None
        if uncovered:
            residual = deepcopy(child)
            residual['where'][key_filter] = uncovered
            residual['id'] = task_id(residual)
        return {'task': residual, 'new_keys': uncovered, 'covered_keys': covered,
                'original_task_id': child['id'], 'key_filter': key_filter,
                'covered_means': 'same_query_predicates_and_fields_in_recoverable_durably_scheduled_tasks',
                'source_query_key_comparison': 'exact_string_membership'}

    def residual(self, child):
        return self.plan(child)['task']

    def summary(self):
        return {'registered_tasks': len(self._records),
                'recoverable_registered_tasks': sum(record['active'] for record in self._records.values()),
                'distinct_query_domains': len(self._groups),
                'unique_keys_per_field_selection_sum': sum(len(counts) for selections in self._groups.values() for counts in selections.values()),
                'network_requests': 0, 'persistent_writes': 0}
