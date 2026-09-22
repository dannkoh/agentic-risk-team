"""Durable targeted-evidence reasons, independent of immutable RPC batches."""
import gzip
import json

from gmx_local_store import canonical, digest, parquet_bytes, read_json, read_journal, utcnow
import gmx_local_transactions as transactions

JOURNAL = 'manifests/transaction-evidence-tickets.jsonl'


def deployment_tickets(store):
    """Retain the pinned registry originals before their native evidence reasons."""
    if not store.config.get('deployment_binding_collection', False):
        return []
    import gmx_local_deployment_evidence as deployment
    proposals = deployment.tickets()  # Verifies the package and original sources.
    ref = 'work/source-bundles/v1-deployments-' + deployment.BUNDLE_SHA256 + '.json.gz'
    body = deployment.BUNDLE_PATH.read_bytes()
    if digest(body) != deployment.BUNDLE_SHA256:
        raise ValueError('Deployment bundle changed after validation')
    store.write_bytes(ref, body, immutable=True)
    return [transactions.ticket({**item, 'source_ref': ref}) for item in proposals]


def initialize(store, tasks):
    store.transaction_assignments = [task for task in tasks if task.get('dialect') == 'rpc_transactions']
    store.transaction_assignment_by_pair = {(task['evidence_kind'], tx):task
        for task in store.transaction_assignments for tx in task['transaction_hashes']}
    store.transaction_tickets = {item['id']: item for item in read_journal(store.root / JOURNAL, store)}
    store.transaction_reference_matches = {}


def prepare_retained(store, proposals):
    """Reuse only request-bound, checksum-verified native reference responses."""
    from gmx_local_retained_transactions import matches
    entries = matches(store.config, proposals)
    outputs = []
    for entry in entries:
        key = (entry['evidence_kind'], entry['transaction_hash'])
        selected = [item for item in proposals if (item['evidence_kind'], item['transaction_hash']) == key]
        task = transactions.tasks(store.config, selected)[0]
        transactions.validate_ticket_rows(selected, task, [entry['result']])
        row = {**transactions.normalise_row(task, entry['result']),
               'origin':'frozen_native_transaction_reference',
               'source_request_ref':entry['source_request_ref'], 'source_response_ref':entry['source_response_ref'],
               'source_request_sha256':entry['source_request_sha256'], 'source_response_sha256':entry['source_response_sha256']}
        body = parquet_bytes([row])
        ref = f'tables/reference/transaction_evidence/{key[0]}/{key[1]}.parquet'
        store.write_bytes(ref, body, immutable=True)
        outputs.append({'path':ref, 'sha256':digest(body), 'rows':1, 'bytes':len(body),
                        **{k:v for k,v in entry.items() if k != 'result'}})
        store.transaction_reference_matches[key] = entry
        # This is only an in-memory assignment for the planner, never a fake
        # completed acquisition task or a cache response labelled newly fetched.
        store.transaction_assignments.append(task)
        store.transaction_assignment_by_pair[key] = task
    store.save('manifests/reference-transaction-evidence.json', {'outputs':outputs,
        'matched_method_hash_pairs':len(outputs), 'network_requests':0,
        'complete_cash_or_rule_history':False})


def journal_tickets(store, proposals, enqueue):
    """Reasons precede task assignment, and task assignment precedes parent cursor."""
    if not proposals:
        return
    with store.state_lock:
        if not hasattr(store, 'transaction_assignments'):
            raise ValueError('Targeted evidence registry was not initialized')
        normalized = [transactions.ticket(item) for item in proposals]
        for item in normalized:
            if item['id'] not in store.transaction_tickets:
                store.append(JOURNAL, item)
                store.transaction_tickets[item['id']] = item
        assigned_for_page = {store.transaction_assignment_by_pair[key]['id']:store.transaction_assignment_by_pair[key]
            for item in normalized if (key := (item['evidence_kind'], item['transaction_hash'])) in store.transaction_assignment_by_pair}
        # Seed may replay every reason in the journal. Index once, instead of
        # rescanning the full journal for each <=20-hash assigned batch. Keep
        # positions so original ordering/duplicates and overlapping reference
        # versus acquired batch memberships retain their validation semantics.
        by_pair = {}
        for index,item in enumerate(normalized):
            by_pair.setdefault((item['evidence_kind'],item['transaction_hash']),[]).append((index,item))
        for assigned in assigned_for_page.values():
            selected = [item for _,item in sorted(
                (entry for tx in set(assigned['transaction_hashes'])
                 for entry in by_pair.get((assigned['evidence_kind'],tx),[])), key=lambda entry:entry[0])]
            if not selected:
                continue
            reference_rows = [store.transaction_reference_matches[(item['evidence_kind'], item['transaction_hash'])]['result']
                              for item in selected if (item['evidence_kind'], item['transaction_hash']) in store.transaction_reference_matches]
            if reference_rows:
                unique = {row.get('hash') or row.get('transactionHash'):row for row in reference_rows}
                reference_tickets = [item for item in selected if item['transaction_hash'] in unique]
                transactions.validate_ticket_rows(reference_tickets, assigned, list(unique.values()))
            cp = read_json(store.root / store.checkpoint_path(assigned), {})
            if cp.get('pages'):
                page = cp['pages'][0]
                body = (store.root / page['raw_ref']).read_bytes()
                if digest(body) != page['raw_sha256']:
                    raise ValueError('Assigned transaction response checksum changed')
                env = json.loads(gzip.decompress(body))
                if digest(env['body'].encode()) != env['body_sha256']:
                    raise ValueError('Assigned transaction response body checksum changed')
                transactions.validate_ticket_rows(selected, assigned, transactions.parse(assigned, json.loads(env['body'])))
        for task in transactions.tasks(store.config, normalized, assigned_for_page.values()):
            enqueue(task)
            store.transaction_assignments.append(task)
            for tx in task['transaction_hashes']:
                store.transaction_assignment_by_pair[(task['evidence_kind'], tx)] = task


def activity_tickets(task, rows, config):
    tickets = transactions.related_activity_tickets(task, rows, config)
    if task.get('source_module') == 'gmx_local_rule_history':
        from gmx_local_rule_history import transaction_tickets
        tickets += transaction_tickets(task, rows, config)
    return tickets


def seed(store, tasks):
    """Replay unfinished ticket assignment and pages acquired before this adapter."""
    initialize(store, tasks)
    known = {task['id']: task for task in tasks}
    def enqueue(task):
        if task['id'] in known:
            if canonical(known[task['id']]) != canonical(task):
                raise ValueError('Targeted evidence task collision')
            return
        store.append('manifests/related-tasks.jsonl', task)
        tasks.append(task)
        known[task['id']] = task
    # A crash can persist reasons before their corresponding tasks.
    proposals = list(store.transaction_tickets.values()) + transactions.retained_tickets(store.config)
    proposals += deployment_tickets(store)
    reference_rules = read_json(store.root / 'manifests/reference-rule-history.json', {})
    proposals += [transactions.ticket(item) for item in reference_rules.get('receipt_tickets', [])]
    if proposals:
        prepare_retained(store, proposals)
    journal_tickets(store, proposals, enqueue)
    state_path = 'checkpoints/transaction-evidence-seed.json'
    state = read_json(store.root / state_path, {'version': 1, 'raw_inputs': {}})
    if state.get('version') != 1:
        raise ValueError('Unsupported transaction evidence seed version')
    seen = dict(state['raw_inputs'])
    from gmx_local import module_for, source_graphql_rows
    for task in list(tasks):
        if task.get('source_module') not in ('gmx_local_v1_history', 'gmx_local_rule_history', 'gmx_local_v2_accounting'):
            continue
        cp = read_json(store.root / store.checkpoint_path(task), {})
        for page in cp.get('pages', []):
            ref = page['raw_ref']
            if ref in seen:
                if seen[ref] != page['raw_sha256']:
                    raise ValueError('Targeted evidence seed input changed')
                continue
            body = (store.root / ref).read_bytes()
            if digest(body) != page['raw_sha256']:
                raise ValueError('Targeted evidence seed raw hash mismatch')
            env = json.loads(gzip.decompress(body))
            if digest(env['body'].encode()) != env['body_sha256']:
                raise ValueError('Targeted evidence seed response hash mismatch')
            response = json.loads(env['body'])
            if task['dialect'] == 'rpc_logs':
                rows = [{**row, 'id': f"{row['transactionHash'].lower()}:{int(row['logIndex'],16)}"} for row in response['result']]
            elif task['dialect'] == 'explorer_transactions':
                rows = module_for(task).parse(task, response)
            else:
                rows = source_graphql_rows(task, response)
            journal_tickets(store, activity_tickets(task, rows, store.config), enqueue)
            seen[ref] = page['raw_sha256']
    store.save(state_path, {'version': 1, 'raw_inputs': seen, 'seeded_at_utc': utcnow(),
                           'tickets': len(store.transaction_tickets), 'assigned_batches': len(store.transaction_assignments)})
    return tasks


def validate_tickets(store, task, rows):
    if task.get('dialect') != 'rpc_transactions':
        return
    tickets = list(store.transaction_tickets.values()) if hasattr(store, 'transaction_tickets') else read_journal(store.root / JOURNAL)
    transactions.validate_ticket_rows(tickets, task, rows)
