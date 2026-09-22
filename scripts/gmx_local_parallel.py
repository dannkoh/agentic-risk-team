"""Bounded tasks per service; one shared, locked destination writer.

The driver owns query identities, enqueue durability, conversion and validation.
Default capacity is one; explicit per-service overrides never exceed two.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import time


def run_services(store, tasks, states, known, queue, enqueue, registry, *,
                 runner_for, refresh_discovery, discovery_due, snapshot,
                 retry_deferred=False, workers=4, auxiliary_due=None, refresh_auxiliary=None):
    from gmx_local_store import Deferred, CollectionStopped, read_json, utcnow, canonical
    from gmx_local_queue import dispatch_page_budget
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= 4:
        raise ValueError('parallel_service_workers must be an integer from 1 through 4')
    capacities = store.config.get('service_concurrency', {})
    if not isinstance(capacities, dict) or any(not isinstance(service, str) or not service or type(value) is not int or value not in (1, 2) for service, value in capacities.items()):
        raise ValueError('service_concurrency requires named services with values one or two')
    # Requests are drained here; keep transport semaphores and scheduler aligned.
    for service, capacity in capacities.items():
        store.set_service_concurrency(service, capacity)
    state_lock = store.state_lock
    running, delayed = {}, {}
    retried = Counter()
    pages = chunks = 0
    last_report = 0
    store.active_service_tasks = {}
    store.active_service_task_lists = {}
    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='gmx-source')

    def eligible(task):
        policy = getattr(store, 'collection_policy', None)
        if policy is not None and not policy.eligible(task):
            return False
        cp = states.get(task['id'], {})
        if cp.get('status') in ('complete', 'available_response_collected', 'available_evidence_reused', 'validation_failed', 'superseded_by_split', 'source_limited'):
            return False
        if cp.get('status') == 'deferred' and not retry_deferred and not retried[task['id']]:
            return False
        if cp.get('retry_at', 0) and cp['retry_at'] > time.time():
            delayed[task['id']] = (cp['retry_at'], task)
            return False
        return True

    def save_activity():
        lists = {}
        for task in running.values():
            lists.setdefault(queue.service(task), []).append(task['id'])
        active = {service: ids[0] for service, ids in lists.items()}
        with state_lock:
            if lists == getattr(save_activity, 'previous', None):
                return
            save_activity.previous = {service: list(ids) for service, ids in lists.items()}
            # Retain the first-task compatibility map, expose all workers separately.
            store.active_service_tasks = active
            store.active_service_task_lists = lists
            store.save('reports/current-task.json', {'status':'running',
                'active_service_tasks':active, 'active_service_task_lists':lists, 'updated_at_utc':utcnow(),
                'maximum_concurrent_services':workers, 'maximum_concurrent_tasks':workers,
                'concurrent_requests_per_service':max([1, *capacities.values()]),
                'service_concurrency_overrides':capacities})

    def accept(future, task):
        nonlocal pages, chunks
        before_pages = len(states.get(task['id'], {}).get('pages', []))
        try:
            cp, used = future.result()
            with state_lock:
                pages += used
                states[task['id']] = cp
                registry.register(task, cp)
                if cp['status'] in ('complete', 'available_response_collected', 'available_evidence_reused'):
                    chunks += 1
                elif cp['status'] == 'active' and not store.stop_requested.is_set():
                    queue.append(task)
        except Deferred as exc:
            with state_lock:
                cp = store.checkpoint(task)
                pages += max(0, len(cp.get('pages', [])) - before_pages)
                cp.update(status='deferred', error=str(exc), retry_at=exc.retry_at)
                store.save_checkpoint(task, cp)
                states[task['id']] = cp
                registry.register(task, cp)
                if exc.retry_at and retried[task['id']] < store.config.get('maximum_task_retry_cycles_per_run', 1):
                    retried[task['id']] += 1
                    delayed[task['id']] = (exc.retry_at, task)
            print('Deferred', task['id'], str(exc)[:240], flush=True)
        except (AssertionError, ValueError, KeyError) as exc:
            with state_lock:
                cp = store.checkpoint(task)
                pages += max(0, len(cp.get('pages', [])) - before_pages)
                cp.update(status='validation_failed', error=str(exc))
                store.save_checkpoint(task, cp)
                states[task['id']] = cp
                registry.register(task, cp)
            print('Validation gap', task['id'], str(exc)[:240], flush=True)
        except CollectionStopped:
            if not store.stop_requested.is_set():
                raise
            with state_lock:
                cp = store.checkpoint(task)
                pages += max(0, len(cp.get('pages', [])) - before_pages)
                states[task['id']] = cp
        except BaseException:
            # A fatal worker error can follow earlier committed pages in its
            # batch. Keep the final snapshot aligned with those durable pages.
            with state_lock:
                path = store.root / store.checkpoint_path(task)
                if path.exists():
                    states[task['id']] = read_json(path)
            raise

    try:
        while True:
            if store.stop_requested.is_set():
                raise CollectionStopped('Collection stopped at durable page boundaries')
            with state_lock:
                now = time.time()
                for key in [key for key, (deadline, _) in delayed.items() if deadline <= now]:
                    queue.append(delayed.pop(key)[1])
                expand_due = discovery_due(not queue and not delayed and not running)
                refill_due = bool(auxiliary_due and auxiliary_due())
            # Discovery scans and journals only when every worker has drained.
            if expand_due and not running:
                refresh_discovery()
                expand_due = False
                refill_due = bool(auxiliary_due and auxiliary_due())
            # Candidate authentication and durable refill run only after every
            # source worker has drained, outside the short shared state lock.
            if refill_due and not running:
                refresh_auxiliary()
                refill_due = False
            with state_lock:
                drained = not queue and not delayed and not running
            if drained:
                break
            if not expand_due and not refill_due:
                with state_lock:
                    active_counts = Counter(queue.service(task) for task in running.values())
                    busy = {service for service, count in active_counts.items() if count >= capacities.get(service, 1)}
                    cooldowns = {service for service, deadline in store.service_retry_at.items() if deadline > time.time()}
                    while len(running) < workers:
                        try:
                            task = queue.popleft(busy | cooldowns, eligible=eligible, count_dispatch=False)
                        except IndexError:
                            break
                        future = executor.submit(runner_for(task), store, task, enqueue, dispatch_page_budget(task))
                        queue.mark_dispatched(task)
                        running[future] = task
                        effective_service = queue.service(task)
                        active_counts[effective_service] += 1
                        if active_counts[effective_service] >= capacities.get(effective_service, 1):
                            busy.add(effective_service)
                save_activity()
            if time.monotonic() - last_report > 45:
                with state_lock:
                    result = snapshot(next(iter(store.active_service_tasks.values()), 'waiting_for_source_backoff'))
                print(canonical({'at':utcnow(), 'rows':result['accepted_rows'], 'pages':result['accepted_pages'],
                    'queue':result['queue_counts'], 'active_services':store.active_service_tasks,
                    'active_service_task_lists':store.active_service_task_lists}), flush=True)
                last_report = time.monotonic()
            if running:
                done, _ = wait(running, timeout=1, return_when=FIRST_COMPLETED)
                for future in done:
                    task = running.pop(future)
                    accept(future, task)
                if done:
                    save_activity()
            else:
                with state_lock:
                    deadlines = [deadline for deadline, _ in delayed.values()]
                    deadlines += [deadline for service, deadline in store.service_retry_at.items()
                                  if service in queue.services() and deadline > time.time()]
                store.stop_requested.wait(min(1, max(0.05, min(deadlines)-time.time())) if deadlines else 0.05)
    finally:
        # SIGINT or a fatal error stops future requests, while started bounded
        # requests can preserve their responses and commit the accepted page.
        if running:
            store.stop_requested.set()
            print('Stopping requests; draining source workers to durable checkpoints.', flush=True)
        executor.shutdown(wait=True, cancel_futures=True)
        for future, task in list(running.items()):
            if not future.cancelled():
                try:
                    accept(future, task)
                except Exception as exc:
                    print('Worker stopped:', task['id'], str(exc)[:200], flush=True)
            with state_lock:
                path = store.root / store.checkpoint_path(task)
                if path.exists():
                    states[task['id']] = read_json(path)
        store.active_service_tasks = {}
        store.active_service_task_lists = {}
        snapshot(None)
        store.save('reports/current-task.json', {'status':'checkpointed', 'active_service_tasks':{}, 'active_service_task_lists':{},
                                               'updated_at_utc':utcnow()})
    return pages, chunks
