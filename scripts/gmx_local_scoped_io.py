"""Stream the retained acquisition ledger into the agreed collection scope."""
from __future__ import annotations
import gzip
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from gmx_local_store import canonical, digest, read_json, utcnow

ADMISSIONS = '_control/manifests/gmx-required-dependencies.jsonl'


def journal_rows(path, store=None, locate=None):
    """Same torn-final-record recovery as the original reader, without a list."""
    path = Path(path)
    if not path.exists():
        return
    valid_end = 0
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
                    break
                store.write_bytes('work/journal-recovery/' + digest((str(path)+str(valid_end)).encode()) + '.bin', line, immutable=True)
                with path.open('r+b') as target:
                    target.truncate(valid_end)
                    target.flush()
                    os.fsync(target.fileno())
                break
            start = valid_end
            valid_end = stream.tell()
            if not line.endswith(b'\n') and store is not None:
                with path.open('ab') as target:
                    target.write(b'\n')
                    target.flush()
                    os.fsync(target.fileno())
                valid_end += 1
                stream.seek(valid_end)
            if locate is not None:
                locate(value, start, len(line))
            yield value


def load_scoped_tasks(store):
    from gmx_local_scope import Policy, project_tasks, dependency_shape
    inventory_path = store.root / 'checkpoints/inventory.json'
    original = read_json(inventory_path, [])
    markets = {}
    for task in original:
        for address, asset in task.get('market_asset_map', {}).items():
            key = address.lower()
            if key in markets and markets[key] != asset:
                raise ValueError('Conflicting retained market identity')
            markets[key] = asset
    policy = Policy(store.config, markets, journal_rows(store.root / ADMISSIONS, store))
    store.collection_policy = policy
    relative = '_control/manifests/gmx-scope-deferrals.jsonl.gz'
    destination = store.root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix('.tmp')
    index_path = store.root / '_control/work/gmx-task-locators.sqlite'
    index_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(index_path, check_same_thread=False)
    db.execute('CREATE TABLE IF NOT EXISTS dependency (id TEXT PRIMARY KEY, offset INTEGER, length INTEGER, body TEXT)')
    db.execute('DELETE FROM dependency')
    def locate(task, offset, length):
        if dependency_shape(task):
            db.execute('INSERT OR REPLACE INTO dependency VALUES (?,?,?,NULL)', (task['id'], offset, length))
    def all_tasks():
        for task in original:
            if dependency_shape(task):
                db.execute('INSERT OR REPLACE INTO dependency VALUES (?,NULL,NULL,?)', (task['id'], canonical(task)))
            yield task
        yield from journal_rows(store.root / 'manifests/related-tasks.jsonl', store, locate)
    print(canonical({'at':utcnow(),'scope_projection':'streaming_retained_task_ledger'}), flush=True)
    with gzip.open(temporary, 'wt', encoding='utf8') as output:
        tasks, report = project_tasks(all_tasks(), policy,
            lambda row: output.write(canonical(row)+'\n'))
    db.commit()
    store.scope_task_locators = db
    os.replace(temporary, destination)
    report.update(at_utc=utcnow(), collection_scope=store.config['collection_scope'],
        deferred_catalog=relative, original_inventory=str(inventory_path.relative_to(store.root)),
        original_journal='manifests/related-tasks.jsonl',
        pre_transition_snapshot=str(store.root / '_control/reports/pre-scope-progress.json'),
        catalogue_meaning='Scope disposition only; terminal acquisition evidence and original checkpoint statuses are preserved')
    store.save('_control/reports/gmx-scope-projection.json', report)
    store.save('_control/manifests/gmx-selected-tasks.json', tasks)
    print(canonical({'at':utcnow(),'scope_projection':'complete',**report}), flush=True)
    return tasks


def original_dependency(store, task):
    """Resolve an excluded old definition without copying its checkpoint."""
    from gmx_local import task_query_signature
    db = getattr(store, 'scope_task_locators', None)
    record = db.execute('SELECT offset,length,body FROM dependency WHERE id=?', (task['id'],)).fetchone() if db else None
    if record is None:
        cp = read_json(store.root / store.checkpoint_path(task), {})
        if cp and cp.get('task_fingerprint') not in (None, digest(canonical(task).encode())):
            raise ValueError('Existing dependency checkpoint has an unresolved original task definition')
        return task
    offset, length, body = record
    if body is None:
        with (store.root / 'manifests/related-tasks.jsonl').open('rb') as source:
            source.seek(offset)
            body = source.read(length)
    original = json.loads(body)
    if original['id'] != task['id'] or task_query_signature(original) != task_query_signature(task):
        raise ValueError('Original dependency differs from required immutable query')
    cp = read_json(store.root / store.checkpoint_path(original), {})
    if cp and cp.get('task_fingerprint') not in (None, digest(canonical(original).encode())):
        raise ValueError('Original dependency definition differs from its existing checkpoint')
    return original


def scope_dependencies(store, parent, rows, raw_ref, enqueue):
    """Journal only the required links selected from this validated raw page."""
    from gmx_local_scope import source_dependencies
    policy = getattr(store, 'collection_policy', None)
    if policy is None:
        raise ValueError('Revised scope policy was not initialized')
    children = source_dependencies(policy, parent, rows)
    if not children:
        return
    raw_sha256 = digest((store.root / raw_ref).read_bytes())
    reason = 'executed_change_order_link' if parent['protocol'] == 'v2' else 'position_event_timestamp'
    context = {'parent':parent, 'raw_ref':raw_ref, 'raw_sha256':raw_sha256, 'reason':reason, 'rows':rows}
    by_block = {}
    if parent['protocol'] == 'v1':
        for row in rows:
            by_block.setdefault(int(row['blockNumber'],16),[]).append(row)
    for child in children:
        selected_context = context
        if parent['protocol'] == 'v1':
            selected_context = {**context,'rows':[row for block in child['blocks'] for row in by_block[block['number']]]}
        enqueue(child, scope_context=selected_context)


def seed_accepted_dependencies(store, tasks, states, enqueue):
    """Recover required links on already committed pages without redownloading."""
    from gmx_local import source_graphql_rows
    # Historical UpdatePosition has an additional source-backed signature.
    # Revisit retained prefixes once with the widened decoder; old seed markers
    # stay as evidence and cannot conceal its required timestamp dependencies.
    path = '_control/checkpoints/gmx-required-link-seed-v2.json'
    saved = read_json(store.root / path, {'raw_pages':{}})
    seen = saved['raw_pages']
    added = 0
    candidates = {task['id']:task for task in [*tasks,*getattr(store,'scope_seed_tasks',[])]}
    for task in candidates.values():
        if task.get('protocol') != 'v1' or not store.collection_policy.primary(task):
            continue
        checkpoint = states.get(task['id'])
        if checkpoint is None:
            checkpoint = read_json(store.root / store.checkpoint_path(task), {})
        for page in checkpoint.get('pages', []):
            key = task['id']+'|'+page['raw_ref']
            if key in seen:
                if seen[key] != page['raw_sha256']:
                    raise ValueError('Previously seeded source page changed')
                continue
            raw = (store.root / page['raw_ref']).read_bytes()
            if digest(raw) != page['raw_sha256']:
                raise ValueError('Required-link seed raw checksum mismatch')
            envelope = json.loads(gzip.decompress(raw))
            if not envelope.get('success') or digest(envelope['body'].encode()) != envelope['body_sha256']:
                raise ValueError('Required-link seed source response invalid')
            response = json.loads(envelope['body'])
            rows = response['result'] if task['protocol'] == 'v1' else source_graphql_rows(task,response)
            scope_dependencies(store, task, rows, page['raw_ref'], enqueue)
            seen[key] = page['raw_sha256']
            added += 1
            if added % 250 == 0:
                store.save(path, {'raw_pages':seen,'updated_at_utc':utcnow(),'complete_for_selected_snapshot':False})
                print(canonical({'at':utcnow(),'required_links_seeded_pages':added}),flush=True)
    store.save(path, {'raw_pages':seen,'updated_at_utc':utcnow(),'complete_for_selected_snapshot':True})
    print(canonical({'at':utcnow(),'required_link_seed_complete':True,'newly_seeded_pages':added}),flush=True)


def seed_retained_headers(store):
    """Reuse legacy accepted headers while their acquisition tasks stay deferred."""
    import gmx_local_header_reuse as reuse
    seen = set()
    for path in sorted((store.root / reuse.SOURCE_PREFIX).glob('*.json')):
        body = path.read_bytes()
        if digest(body) != path.stem:
            raise ValueError('Retained header descriptor checksum mismatch')
        descriptor = json.loads(body)
        task = descriptor['source_task']
        if task['id'] in seen:
            continue
        cp = read_json(store.root / store.checkpoint_path(task), {})
        if cp.get('status') in ('validation_failed', 'source_limited'):
            continue
        reuse.observe_committed(store, task, cp)
        seen.add(task['id'])
    report = {'at_utc':utcnow(),'legacy_header_tasks_considered':len(seen),
        'accepted_header_locators':len(store.header_reuse_index.members),
        'network_requests':0,'legacy_tasks_enqueued':0}
    store.save('_control/reports/retained-header-reuse.json', report)
    print(canonical(report),flush=True)
