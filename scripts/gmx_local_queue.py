"""Finish representative intervals while yielding fairly among their inputs."""
from collections import deque
from datetime import datetime, timezone

ACCOUNTING_MODULE = 'gmx_local_v2_accounting'
PILOT_SCOPES = {'bounded_extension_live_pilot', 'bounded_accounting_pilot', 'accounting_pilot'}


def is_claim_receipt(task):
    evidence = task.get('evidence_tickets')
    return (task.get('source_module') == 'gmx_local_transactions'
            and task.get('dialect') == 'rpc_transactions'
            and task.get('evidence_kind') == 'receipt'
            and isinstance(evidence, list) and bool(evidence)
            and all(item.get('reason') == 'claim_missing_receipt' for item in evidence))


def dispatch_page_budget(task):
    # A settings page may require multiple range splits and an exact-block
    # fallback. Yield after one accepted page without changing its query.
    return 1 if (task.get('source_module') == 'gmx_local_rules'
                 and task.get('entity') == 'configWrites'
                 and task.get('dialect') == 'rpc_logs') else 8


def bulk_family(task):
    if is_claim_receipt(task):
        return 'claims'
    if (task.get('source_module') == 'gmx_local_rules'
            and task.get('entity') == 'configWrites' and task.get('dialect') == 'rpc_logs'):
        return 'configuration'
    return 'accounting' if task.get('source_module') == ACCOUNTING_MODULE else 'ordinary'


def _bounded_pilot(task):
    if task.get('scope') not in PILOT_SCOPES:
        return False
    integer = lambda value: isinstance(value, int) and not isinstance(value, bool)
    if task.get('dialect') == 'rpc_logs':
        lo, hi = task.get('from_block'), task.get('to_block_exclusive')
        return integer(lo) and integer(hi) and 0 <= lo < hi <= lo + 1000
    lo, hi = task.get('start'), task.get('end')
    return integer(lo) and integer(hi) and 0 <= lo < hi <= lo + 86400


def _linked_funding_receive(task):
    where = task.get('where') or {}
    keys = where.get('id_in')
    return (task.get('entity') == 'multichainFundingReceiveEvents'
            and task.get('dialect') == 'squid' and task.get('time_field') is None
            and set(where) == {'id_in'} and isinstance(keys, list) and 0 < len(keys) <= 100)


def priority(task):
    if is_claim_receipt(task) and task.get('priority', 14) > 2:
        return max(30, task.get('priority', 14))
    if task.get('source_module') == ACCOUNTING_MODULE:
        declared = task.get('priority', 16)
        if _bounded_pilot(task) or _linked_funding_receive(task):
            return declared
        # Monthly histories and shared block buckets are bulk work even when an
        # earlier adapter assigned every interval a representative priority.
        return max(30, declared)
    if 'priority' in task:
        return task['priority']
    if task.get('protocol') == 'v1':
        if task.get('from_block') == 0:
            return 12
        start = task.get('start')
        month = datetime.fromtimestamp(start, timezone.utc).strftime('%Y-%m') if start else ''
        if month in ('2021-09', '2026-09'):
            return 12
    return 30



def delivery_core(task):
    """Acquisition inputs for the first usable slice; no completeness claim."""
    protocol,entity,scope=task.get('protocol'),task.get('entity'),(task.get('scope') or '')
    if protocol=='v1' and (entity=='vaultLogs' or (entity in ('chainlinkPrices','fastPrices','fundingRates') and task.get('asset') in ('BTC','ETH'))):
        return True
    if protocol=='v2' and (scope.startswith('decision_market_') or scope in (
            'shared_v2_price_snapshots','shared_historical_rate_or_oi_snapshots')):
        return True
    return task.get('source_module') in ('gmx_local_global_accounting','gmx_local_oracles',
        'gmx_local_rules','gmx_local_indexed_rules','gmx_local_rule_history','gmx_local_charts')


def delivery_priority(task,enabled=False):
    value=priority(task)
    if not enabled or value<=2:return value
    return min(12,value) if delivery_core(task) else max(30,value)


def representative_family(task):
    """A fixed set of scheduling families, independent of task population size."""
    if task.get('source_module') == 'gmx_local_rules' and task.get('entity') == 'configWrites':
        return 'configuration'
    if task.get('dialect') == 'rpc_headers':
        return 'headers'
    if task.get('dialect') == 'rpc_transactions':
        return 'transactions'
    return 'other'


class WorkQueue:
    """Three finite tiers, round-robin page batches within each tier.

    Representatives rotate among four input families per service, then FIFO
    within a family. This bounds family-level delay when a dependency backlog
    grows. The existing representative/bulk allowance counts submitted batches,
    not records. Tasks remain unchanged, preserving durable query fingerprints.
    """
    def __init__(self, tasks=(), representative_batches_before_bulk=None, *, delivery_core_first=False, service_key=None):
        self.service_key = service_key or (lambda task: task.get('service', ''))
        if type(delivery_core_first)is not bool:
            raise ValueError('delivery_core_first must be a boolean')
        self.delivery_core_first=delivery_core_first
        if delivery_core_first and representative_batches_before_bulk is None:
            representative_batches_before_bulk=2
        if representative_batches_before_bulk is not None and (isinstance(representative_batches_before_bulk, bool)
                or not isinstance(representative_batches_before_bulk, int) or representative_batches_before_bulk < 1):
            raise ValueError('Representative batch limit must be a positive integer')
        self.representative_limit = representative_batches_before_bulk
        self.representative_batches = {}
        self.tiers = [{}, {}, {}]
        self.representative_last_dispatch = {}
        self.dispatch_sequence = 0
        self.bulk_accounting = {}
        self.bulk_claims = {}
        self.bulk_configuration = {}
        self.last_bulk_group = {}
        self.sequence = 0
        for task in sorted(tasks, key=lambda t: (delivery_priority(t,self.delivery_core_first), t.get('start') or 0, t['id'])):
            self.append(task)

    def append(self, task):
        value = delivery_priority(task,self.delivery_core_first)
        index = 0 if value <= 2 else 1 if value < 20 else 2
        tier = ({'accounting': self.bulk_accounting, 'claims': self.bulk_claims,
                 'configuration': self.bulk_configuration}.get(bulk_family(task), self.tiers[index])
                if index == 2 else self.tiers[index])
        self.sequence += 1
        service = self.service(task)
        if index == 1:
            tier = tier.setdefault(service, {})
            tier.setdefault(representative_family(task), deque()).append((self.sequence, task))
        else:
            tier.setdefault(service, deque()).append((self.sequence, task))

    def mark_dispatched(self, task):
        """Count one submitted page batch, including a batch that later fails."""
        value = delivery_priority(task,self.delivery_core_first)
        service = self.service(task)
        if 2 < value < 20:
            self.representative_batches[service] = self.representative_batches.get(service, 0) + 1
            self.dispatch_sequence += 1
            self.representative_last_dispatch[(service, representative_family(task))] = self.dispatch_sequence
        elif value >= 20:
            self.last_bulk_group[service] = bulk_family(task)
            self.representative_batches[service] = 0

    def service(self, task):
        return self.service_key(task)

    def popleft(self, excluded_services=(), *, eligible=None, count_dispatch=True):
        """Select ready work without letting discarded entries affect fairness.

        ``eligible`` may discard terminal entries or move future work into the
        caller's delayed queue. It runs on each service/tier head before we
        decide whether ready bulk competes with representatives. Returning
        False removes that entry; the caller owns any later requeue.

        By default a pop counts as dispatch for simple synchronous consumers.
        Schedulers can set ``count_dispatch=False`` and call ``mark_dispatched``
        only after actually submitting the selected task.
        """
        if eligible is not None:
            for _, items in self._queues():
                while items and not eligible(items[0][1]):
                    items.popleft()

        ready = [(items[0][0], service, items) for service, items in self.tiers[0].items()
                 if items and service not in excluded_services]
        if ready:
            _, _, items = min(ready, key=lambda item: item[:2])
            task = items.popleft()[1]
            if count_dispatch:
                self.mark_dispatched(task)
            return task

        ready = []
        for service, families in self.tiers[1].items():
            if service in excluded_services or (self.representative_limit is not None
                    and self.representative_batches.get(service, 0) >= self.representative_limit
                    and (self.tiers[2].get(service) or self.bulk_accounting.get(service)
                         or self.bulk_claims.get(service) or self.bulk_configuration.get(service))):
                continue
            candidates = [(self.representative_last_dispatch.get((service, family), 0), items[0][0], items)
                          for family, items in families.items() if items]
            if candidates:
                # Least recently dispatched ready family; initial ties retain
                # the original priority/start/id order through head sequence.
                _, sequence, items = min(candidates, key=lambda item: item[:2])
                ready.append((sequence, service, items))
        if ready:
            _, _, items = min(ready, key=lambda item: item[:2])
            task = items.popleft()[1]
            if count_dispatch:
                self.mark_dispatched(task)
            return task
        # Rotate ordinary history, dated settings, accounting and claim batches. Each
        # group gets turns without multiplying the service's request capacity.
        ready = []
        groups = ('ordinary', 'configuration', 'accounting', 'claims')
        for service in (self.tiers[2].keys() | self.bulk_configuration.keys()
                        | self.bulk_accounting.keys() | self.bulk_claims.keys()):
            if service in excluded_services:
                continue
            last = self.last_bulk_group.get(service)
            start = groups.index(last) + 1 if last in groups else 0
            families = {'ordinary': self.tiers[2].get(service), 'accounting': self.bulk_accounting.get(service),
                        'claims': self.bulk_claims.get(service), 'configuration': self.bulk_configuration.get(service)}
            for offset in range(len(groups)):
                group = groups[(start + offset) % len(groups)]
                items = families[group]
                if items:
                    ready.append((items[0][0], service, group, items))
                    break
        if ready:
            _, service, group, items = min(ready, key=lambda item: (item[0], item[1]))
            task = items.popleft()[1]
            if count_dispatch:
                self.mark_dispatched(task)
            return task
        raise IndexError('Empty work queue')

    def __bool__(self):
        return any(items for _, items in self._queues())

    def services(self):
        return {service for service, items in self._queues() if items}

    def _queues(self):
        for tier in (self.tiers[0], self.tiers[2], self.bulk_accounting, self.bulk_claims, self.bulk_configuration):
            yield from tier.items()
        for service, families in self.tiers[1].items():
            for items in families.values():
                yield service, items
