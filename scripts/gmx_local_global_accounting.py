"""Shared Squid accounting history and exact local account-scope reuse.

No transport, checkpoint mutation, implicit task completion or automatic initial
inventory. A completed global source is authenticated once into a caller-owned
bounded DuckDB connection; thousands of account scopes become local lookups.
"""
from copy import deepcopy
from pathlib import Path
import gzip,json,re

import gmx_local_v2_accounting as accounting
import gmx_local_v2 as v2
from gmx_local_store import canonical,digest,graphql_payload,parquet_bytes,validate_page

ENTITIES=('claimActions','multichainFundingSendEvents','multichainSamechainFundingEvents')
MODULE='gmx_local_global_accounting'
ADDRESS=re.compile(r'0x[0-9a-fA-F]{40}')


def global_tasks(config, intervals=None):
    """Explicit root opt-in: 3 queries per original month, no account fanout."""
    result=[]
    for lo,hi in accounting._periods(config) if intervals is None else intervals:
        if type(lo)is not int or type(hi)is not int or not 0<=lo<hi:
            raise ValueError('Exact nonempty timestamp bounds required')
        for entity in ENTITIES:
            task=accounting._graph_task(config,entity,{},lo,hi)
            task.update(source_module=MODULE,scope='global_accounting_history',priority=30,
                shared_across_accounts=True,cohort_filter_is_local=True,
                full_account_cash_reconstructed=False)
            result.append(task)
    return result


# Preserve existing raw/BigInt normalization and source identity. Related receive
# queries are planned only after local cohort membership filtering below.
normalise_row=accounting.normalise_row
connection_payload=v2.connection_payload
connection_page=v2.connection_page

def related_tasks(task,rows):return []


def cohort_related_tasks(task,rows,canonical_accounts):
    canonical_accounts=list(canonical_accounts)
    if any(not isinstance(a,str) or not ADDRESS.fullmatch(a) for a in canonical_accounts):
        raise ValueError('Cohort contains an invalid canonical address')
    accounts={address.lower() for address in canonical_accounts}
    selected=[row for row in rows if isinstance(row.get('account'),str) and row['account'].lower() in accounts]
    return accounting.related_tasks(task,selected)


def _scope(task,account_query=False):
    if (task.get('protocol')!='v2' or task.get('dialect')!='squid' or task.get('entity') not in ENTITIES
            or task.get('root_field')!=task['entity'] or task.get('count_field')!=task['entity']+'Connection'
            or task.get('time_field')!='timestamp' or task.get('order_by')!='id_ASC'
            or task.get('url')!=v2.ENDPOINT or task.get('service')!=v2.SERVICE):
        raise ValueError('Unsupported accounting source query')
    lo,hi=task.get('start'),task.get('end')
    if type(lo)is not int or type(hi)is not int or not 0<=lo<hi:raise ValueError('Invalid timestamp interval')
    wanted={'timestamp_gte':lo,'timestamp_lt':hi}
    if account_query:
        accounts=task.get('where',{}).get('account_in')
        if not isinstance(accounts,list) or not accounts or any(not isinstance(a,str) or not ADDRESS.fullmatch(a) for a in accounts):
            raise ValueError('Exact nonempty source account spellings required')
        wanted['account_in']=accounts
    if task.get('where')!=wanted:raise ValueError('Additional or changed query predicates cannot be covered')
    fields=task.get('fields')
    if (not isinstance(fields,list) or len(fields)!=len(set(fields)) or not {'id','account','timestamp'}<=set(fields)
            or any(not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',str(field)) for field in fields)):
        raise ValueError('Supported scalar selections must include id/account/timestamp')
    expected='v2:'+task['entity']+':'+v2._digest({'where':task['where'],'fields':fields,'url':task['url']})
    if task.get('id')!=expected:raise ValueError('Task query identity changed')
    return lo,hi


def _read(root,ref,sha=None):
    path=(Path(root)/ref).resolve()
    if not path.is_relative_to(Path(root).resolve()):raise ValueError('Evidence escapes source root')
    raw=path.read_bytes()
    if sha is not None and digest(raw)!=sha:raise ValueError('Evidence checksum differs')
    return raw


def _page(root,task,page):
    """Exact timed list request replay; a successful short page is not terminal."""
    raw=_read(root,page['raw_ref'],page['raw_sha256']);env=json.loads(gzip.decompress(raw))
    query=env.get('request',{}).get('query','')
    size=re.match(r'^\{rows:'+re.escape(task['root_field'])+r'\(limit:([1-9][0-9]*),',query)
    if not size or int(size[1])>task['page_size']:raise ValueError('Unverified original source page limit')
    payload=graphql_payload(task,page['cursor_before'],int(size[1]))
    fp=digest(canonical({'url':task['url'],'method':'POST','payload':payload}).encode())
    body=env.get('body')
    if (env.get('request')!=payload or env.get('url')!=task['url'] or env.get('method')!='POST'
            or env.get('service')!=task['service'] or env.get('request_fingerprint')!=fp
            or env.get('success')is not True or env.get('status')!=200 or env.get('truncated')is not False
            or not isinstance(body,str) or digest(body.encode())!=env.get('body_sha256')
            or len(body.encode())!=env.get('response_bytes')):
        raise ValueError('Source request/body binding differs')
    response=json.loads(body)
    if response.get('errors') or response.get('error'):raise ValueError('Source GraphQL error')
    rows=response['data']['rows'];count=response['data']['count']['totalCount']
    if type(count)is not int or count<0:raise ValueError('Exact declared count required')
    ids=validate_page(task,rows,page['cursor_before'])
    if type(page.get('rows'))is not int or len(rows)!=page['rows'] or page['cursor_after']!=(ids[-1] if ids else page['cursor_before']):
        raise ValueError('Page row/cursor count differs')
    import gmx_local as driver
    groups=driver.partitioned_rows(task,driver.analysis_rows(task,rows,page['raw_ref']))
    parts=page.get('parquet_parts',[])
    if sum(part['rows'] for part in parts)!=len(rows) or len(parts)!=len(groups):raise ValueError('Parquet inventory differs')
    remaining=dict(groups)
    for part in parts:
        partition=next((p for p in remaining if '/'+p+'/' in part['path']),None)
        if partition is None:raise ValueError('Unexpected Parquet partition')
        normalized=remaining.pop(partition);rebuilt=parquet_bytes(normalized)
        if part['rows']!=len(normalized) or digest(rebuilt)!=part['sha256'] or _read(root,part['path'],part['sha256'])!=rebuilt:
            raise ValueError('Raw/Parquet exact row projection differs')
    return rows,count


def _checkpoint(task,cp):
    if (cp.get('task_id')!=task['id'] or cp.get('task_fingerprint')!=digest(canonical(task).encode())
            or not isinstance(cp.get('pages'),list) or type(cp.get('rows'))is not int):
        raise ValueError('Checkpoint immutable task/row inventory differs')


def load_complete_global(con,root,task,cp):
    """Authenticate once; return a small handle, keeping rows in bounded DuckDB.

    Caller supplies a dedicated connection with configured memory/spill limits.
    Returned handle is valid only for this connection and authenticated snapshot.
    """
    _scope(task);_checkpoint(task,cp)
    if (task.get('source_module')!=MODULE or cp.get('status')!='complete'
            or cp.get('terminal_empty_page')is not True or not cp['pages'] or cp['pages'][-1]['rows']!=0
            or type(cp.get('count_before'))is not int or type(cp.get('count_latest'))is not int
            or cp.get('count_before')!=cp['rows'] or cp.get('count_latest')!=cp['rows']):
        raise ValueError('Global interval lacks complete stable-count/empty-tail evidence')
    table='global_accounting_'+digest(task['id'].encode())[:20]
    con.execute(f'CREATE TEMP TABLE "{table}" (id VARCHAR PRIMARY KEY, account VARCHAR, account_canonical VARCHAR, timestamp BIGINT, source_json VARCHAR)')
    previous='';total=0;inputs=[]
    try:
        for page in cp['pages']:
            if page['cursor_before']!=previous:raise ValueError('Global cursor continuity differs')
            rows,count=_page(root,task,page)
            if count!=cp['rows']:raise ValueError('Global source count changed across pages')
            values=[]
            for row in rows:
                account=row.get('account')
                if not isinstance(account,str) or not ADDRESS.fullmatch(account):raise ValueError('Source account is not an exact address')
                if any(field not in row for field in task['fields']):raise ValueError('Selected field missing from source row')
                if not isinstance(row['id'],str) or not row['id']:raise ValueError('Source ID must be a nonempty string')
                values.append((row['id'],account,account.lower(),row['timestamp'],canonical({field:row[field] for field in task['fields']})))
            if values:con.executemany(f'INSERT INTO "{table}" VALUES (?,?,?,?,?)',values)
            previous=page['cursor_after'];total+=len(rows)
            inputs.append({'raw_ref':page['raw_ref'],'raw_sha256':page['raw_sha256'],'parts':page.get('parquet_parts',[])})
        if total!=cp['rows'] or previous!=cp['cursor']:raise ValueError('Global final row/cursor count differs')
        con.execute(f'CREATE INDEX "{table}_account" ON "{table}"(account)')
        counted=con.execute(f'SELECT account,count(*) FROM "{table}" GROUP BY account LIMIT 100001').fetchall()
        account_counts=dict(counted) if len(counted)<=100000 else None
        return {'table':table,'task':deepcopy(task),'rows':total,'account_counts':account_counts,'proof_id':digest(canonical({'task':task,'checkpoint':cp}).encode()),
                'inputs':inputs,'id_dedup_verified':True,'all_selected_fields_verified':True,
                'source_query_complete':True,'native_history_complete':False}
    except BaseException:
        con.execute(f'DROP TABLE "{table}"');raise


def eligibility(global_handle,account_task):
    """Cheap structural gate before any per-account local query or raw read."""
    try:
        _scope(account_task,True);g=global_handle['task'];_scope(g)
        if not all(global_handle.get(k)is True for k in ('source_query_complete','id_dedup_verified','all_selected_fields_verified')):
            raise ValueError('Global data is not authenticated complete')
        if any(account_task.get(k)!=g.get(k) for k in ('entity','url','service','root_field','count_field','order_by','time_field')):
            raise ValueError('Global entity/query interval differs')
        if not g['start']<=account_task['start']<account_task['end']<=g['end']:
            raise ValueError('Global interval does not contain requested history')
        if not set(account_task['fields'])<=set(g['fields']):raise ValueError('Global source lacks selected fields')
        if any(account_task.get('scalar_types',{}).get(f)!=g.get('scalar_types',{}).get(f) for f in account_task['fields']):
            raise ValueError('Global source scalar field types differ')
        return {'eligible':True,'reason':'completed_containing_interval_global_superset','proof_id':global_handle['proof_id']}
    except (ValueError,KeyError,TypeError) as exc:return {'eligible':False,'reason':str(exc)}


def account_mapping(con,root,global_handle,account_task,checkpoint=None):
    """Return an explicit reuse mapping, never fake completion or source rows.

    Any previously acquired narrow-query rows/counts must agree. Empty pending
    queries need no source call; filtering uses exact account_in source spellings.
    """
    check=eligibility(global_handle,account_task)
    if not check['eligible']:return check
    table=global_handle['table'];accounts=sorted(set(account_task['where']['account_in']))
    if not re.fullmatch(r'global_accounting_[0-9a-f]{20}',table):raise ValueError('Invalid local table handle')
    predicate='account IN (SELECT unnest(?::VARCHAR[])) AND timestamp>=? AND timestamp<?'
    parameters=[accounts,account_task['start'],account_task['end']]
    same_interval=all(account_task[k]==global_handle['task'][k] for k in ('start','end'))
    counts=global_handle.get('account_counts') if same_interval else None
    count=(sum(counts.get(account,0) for account in accounts) if counts is not None else
           con.execute(f'SELECT count(*) FROM "{table}" WHERE '+predicate,parameters).fetchone()[0])
    compared=0
    if checkpoint:
        _checkpoint(account_task,checkpoint)
        if checkpoint.get('status')in ('validation_failed','source_limited'):
            return {'eligible':False,'reason':'existing_failed_scope_requires_explicit_review'}
        for key in ('count_before','count_latest'):
            if checkpoint.get(key)is not None and checkpoint[key]!=count:
                return {'eligible':False,'reason':'existing_narrow_count_differs_from_global_filter'}
        previous='';seen=set()
        for page in checkpoint['pages']:
            if page['cursor_before']!=previous:raise ValueError('Narrow cursor continuity differs')
            rows,_=_page(root,account_task,page)
            for row in rows:
                if row['id']in seen:raise ValueError('Repeated acquired narrow source ID')
                saved=con.execute(f'SELECT source_json FROM "{table}" WHERE id=? AND '+predicate,[row['id'],*parameters]).fetchone()
                expected={field:row[field] for field in account_task['fields']}
                if saved is None or {field:json.loads(saved[0])[field] for field in account_task['fields']}!=expected:
                    return {'eligible':False,'reason':'previous_narrow_source_row_conflicts_with_global'}
                seen.add(row['id']);compared+=1
            previous=page['cursor_after']
        if compared!=checkpoint['rows'] or previous!=checkpoint['cursor']:raise ValueError('Narrow checkpoint totals differ')
    return {**check,'account_task_id':account_task['id'],'account_task_fingerprint':digest(canonical(account_task).encode()),
            'global_task_id':global_handle['task']['id'],'matching_source_rows':count,'verified_prior_rows':compared,
            'account_filter_exact_spellings':accounts,'account_canonical_members':sorted({a.lower() for a in accounts}),
            'local_table':table,'sql_predicate':predicate,'sql_parameters':parameters,
            'meaning':'original global source references plus local exact account selection; no synthetic account-query response',
            'requires_durable_mapping_before_queue_skip':True,'native_history_complete':False}


def cohort_query(global_handle,canonical_accounts):
    """Canonical cohort access is separate from exact account-query equivalence."""
    accounts=sorted(set(canonical_accounts))
    if any(not isinstance(a,str) or not ADDRESS.fullmatch(a) or a!=a.lower() for a in accounts):raise ValueError('Canonical lower-case cohort required')
    return {'sql':f'SELECT * FROM "{global_handle["table"]}" WHERE account_canonical IN (SELECT unnest(?::VARCHAR[]))',
            'parameters':[accounts],'source_query_equivalence':'canonical cohort view, not a claimed remote account_in response'}
