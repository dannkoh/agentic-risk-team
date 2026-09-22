#!/usr/bin/env python3
"""Assemble the revised collection handoff from compact, atomic source indexes.

Offline only. No collector configuration, process, task or source-data mutation.
"""
from __future__ import annotations
import argparse,csv,fcntl,gzip,hashlib,io,json,os,shutil
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path

EXPECTED={'vaultLogs':63,'positionChanges':2318,'tradeActions':2318}
RESERVE=399043633152

def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'))
def now():return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
def lit(x):return "'"+str(x).replace("'","''")+"'"
def read(root,relative,optional=False):
    root=Path(root).resolve()
    p=(root/relative).resolve()
    if not p.is_relative_to(root):raise ValueError('Input escapes dataset root')
    if optional and not p.exists():return None,None
    body=p.read_bytes();return json.loads(body),{'path':str(p.relative_to(root)),'sha256':sha(body),'bytes':len(body)}
def write(root,name,body):
    directory=root/'_control/reports';directory.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root).free-len(body)<RESERVE:raise RuntimeError('Delivery output would cross disk reserve')
    p=directory/name;t=p.with_name('.'+name+'.'+str(os.getpid())+'.tmp')
    with t.open('wb') as f:f.write(body);f.flush();os.fsync(f.fileno())
    os.replace(t,p)
    fd=os.open(directory,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    return {'path':str(p.relative_to(root)),'bytes':len(body),'sha256':sha(body)}
def cp_path(tid):return 'checkpoints/chunks/'+sha(tid.encode())+'.json'

def connection_terminal(root,cp):
    from gmx_local_v2 import connection_page
    def response(page):
        path=(root/page['raw_ref']).resolve()
        if not path.is_relative_to(root):raise ValueError('Connection proof escapes root')
        raw=path.read_bytes()
        if sha(raw)!=page['raw_sha256']:raise ValueError('Connection proof checksum differs')
        env=json.loads(gzip.decompress(raw));body=env['body']
        if env.get('success') is not True or env.get('status')!=200 or sha(body.encode())!=env.get('body_sha256'):
            raise ValueError('Connection proof response is not authenticated')
        return json.loads(body)
    witness=cp.get('terminal_witness');last=cp['pages'][-1]
    if witness:
        if type(witness.get('revalidated_page'))is not int or witness['revalidated_page']!=len(cp['pages'])-1:raise ValueError('Connection witness does not revalidate final committed page')
        parsed=connection_page(response(witness));old=response(last)
        oldrows=connection_page(old)['rows'] if 'page' in old.get('data',{}) else old['data']['rows']
        if [r['id'] for r in parsed['rows']]!=[r['id'] for r in oldrows]:raise ValueError('Connection witness IDs differ from final page')
    else:parsed=connection_page(response(last))
    if parsed['has_next'] or parsed['total_original']!=cp['rows'] or len(parsed['rows'])!=last['rows']:
        raise ValueError('Connection terminal/count proof differs')
    return True

def source_terminal(task,cp,root=None):
    """Required activity completion comes from exact task and terminal proof.

    Old error text can survive a later success; it never overrides fresh terminal
    flags, nor turns a pending/deferred task into a source failure today.
    """
    if not cp:return False,'missing_checkpoint'
    if cp.get('task_id')!=task['id'] or cp.get('task_fingerprint')!=sha(canonical(task).encode()):return False,'task_identity_mismatch'
    if cp.get('status')!='complete':return False,cp.get('status','unknown')
    pages=cp.get('pages',[])
    if not pages or type(cp.get('rows'))is not int or any(type(p.get('rows'))is not int or p['rows']<0 for p in pages) or sum(p['rows'] for p in pages)!=cp['rows']:
        return False,'terminal_row_inventory_unverified'
    if task.get('dialect')=='rpc_logs':
        if cp.get('complete_log_range_extraction')is not True:return False,'native_terminal_flag_missing'
        start=cp.get('from_block');stop=cp.get('to_block_exclusive');frontier=start
        if type(start)is not int or type(stop)is not int or start>stop:return False,'native_bounds_missing'
        if task.get('from_block') is not None and task['from_block']!=start or task.get('to_block_exclusive') is not None and task['to_block_exclusive']!=stop:
            return False,'native_frozen_task_bounds_differ'
        for page in pages:
            if page.get('from_block')!=frontier or type(page.get('to_block_exclusive'))is not int or page['to_block_exclusive']<=frontier:return False,'native_page_gap'
            frontier=page['to_block_exclusive']
        return (True,'complete_native_requested_range') if frontier==stop and cp.get('next_block')==stop else (False,'native_frontier_incomplete')
    if task.get('dialect')=='squid':
        if cp.get('complete_indexed_extraction')is not True:return False,'indexed_terminal_missing'
        if cp.get('terminal_connection')is True:
            if root is None:return False,'indexed_connection_proof_not_checked'
            try:connection_terminal(root,cp)
            except (ValueError,KeyError,OSError,TypeError) as exc:return False,'indexed_connection_proof_invalid:'+str(exc)
        elif cp.get('terminal_empty_page')is not True or pages[-1].get('rows')!=0:return False,'indexed_terminal_missing'
        if type(cp.get('count_before'))is not int or type(cp.get('count_latest'))is not int or cp['count_before']!=cp['rows'] or cp['count_latest']!=cp['rows']:return False,'indexed_count_mismatch'
        previous=''
        for page in pages:
            if page.get('cursor_before')!=previous:return False,'indexed_cursor_gap'
            previous=page.get('cursor_after')
        if previous!=cp.get('cursor'):return False,'indexed_final_cursor_mismatch'
        return True,'complete_indexed_requested_range'
    return False,'unsupported_activity_terminal'

def v1_suffix_coverage(root,parent,cp,record,dispatch):
    """One logical V1 interval: retained broad prefix plus narrowed suffix."""
    from gmx_local_v1_scoped import suffix_task
    if not cp or cp.get('task_id')!=parent['id'] or cp.get('task_fingerprint')!=sha(canonical(parent).encode()):
        raise ValueError('V1 retained parent identity differs')
    if record.get('original_task_fingerprint')!=sha(canonical(parent).encode()) or record.get('original_checkpoint_sha256')!=sha(canonical(cp).encode()):
        raise ValueError('V1 retained prefix differs from frozen suffix plan')
    expected=suffix_task(parent,cp)
    if expected is None or expected['id']!=record.get('remaining_task_id'):raise ValueError('V1 remaining task derivation differs')
    if type(cp.get('rows'))is not int or any(type(p.get('rows'))is not int for p in cp.get('pages',[])) or sum(p['rows'] for p in cp['pages'])!=cp['rows']:
        raise ValueError('V1 retained prefix row accounting differs')
    values={'retained_prefix_from_block':cp['from_block'],'retained_prefix_to_block_exclusive':cp['next_block'],
        'retained_prefix_rows':cp['rows'],'retained_prefix_pages':len(cp['pages']),
        'remaining_from_block':expected['from_block'],'remaining_to_block_exclusive':expected['to_block_exclusive']}
    if any(record.get(k)!=v for k,v in values.items()):raise ValueError('V1 prefix/suffix range accounting differs')
    if expected['from_block']!=cp['next_block'] or expected['to_block_exclusive']!=cp['to_block_exclusive']:raise ValueError('V1 prefix/suffix has a native range gap')
    child=dispatch.get(expected['id'])
    if child is not None and child!=expected:raise ValueError('V1 dispatched suffix task differs')
    child_cp,pin=read(root,cp_path(expected['id']),True)
    good,reason=source_terminal(expected,child_cp)
    return {'accepted_terminal':good,'reason':'retained_prefix_plus_filtered_position_suffix_complete' if good else reason,
        'remaining_task_id':expected['id'],'remaining_status':child_cp.get('status','unknown') if child_cp else 'absent',
        'remaining_checkpoint':pin,'remaining_rows':child_cp.get('rows',0) if child_cp else 0,
        'remaining_pages':len(child_cp.get('pages',[])) if child_cp else 0,
        'original_source_status':cp['status'],'full_original_all_event_query_complete':False,
        'required_coverage':'original all-event prefix plus known position/observed-margin-fee suffix',**values}

def selected_snapshot(root):
    tasks,pin=read(root,'_control/manifests/gmx-selected-tasks.json');tasks=tasks.get('tasks',[]) if isinstance(tasks,dict) else tasks
    if not isinstance(tasks,list) or len({t['id'] for t in tasks})!=len(tasks):raise ValueError('Selected activity task inventory invalid')
    physical_definitions=len(tasks)
    plan,plan_pin=read(root,'_control/manifests/v1-position-suffixes.json',True)
    dispatch,dispatch_pin=read(root,'_control/manifests/gmx-dispatch-tasks.json',True)
    dispatch={t['id']:t for t in (dispatch or [])}
    def logical_primary(task):
        if task.get('protocol')=='v1':return task.get('entity')=='vaultLogs' and task.get('source_module') in (None,'gmx_local_v1')
        return task.get('protocol')=='v2' and task.get('entity') in ('positionChanges','tradeActions') and task.get('source_module') in (None,'gmx_local_v2') and 'account_in' not in task.get('where',{})
    parents={t['id'] for t in tasks if logical_primary(t)}
    children=[t for t in tasks if t.get('source_module')=='gmx_local_v1_scoped']
    if any(t.get('original_task_id') not in parents for t in children):raise ValueError('Logical V1 parent missing from selected inventory')
    tasks=[t for t in tasks if logical_primary(t)]
    rows=[];parts=Counter();states=Counter();completed=Counter();hashes=hashlib.sha256()
    composites=[]
    for task in tasks:
        cp,proof=read(root,cp_path(task['id']),optional=True)
        if proof:hashes.update(canonical(proof).encode())
        good,reason=source_terminal(task,cp,root);status=cp.get('status','unknown') if cp else 'absent'
        composite=None
        if plan and task['id'] in plan.get('parents',{}):
            composite=v1_suffix_coverage(root,task,cp,plan['parents'][task['id']],dispatch)
            composites.append(dict(original_task_id=task['id'],**composite))
            good,reason=composite['accepted_terminal'],composite['reason'];status=composite['remaining_status']
            if composite['remaining_checkpoint']:hashes.update(canonical(composite['remaining_checkpoint']).encode())
        parts[task['entity']]+=1;states[status]+=1
        if good:completed[task['entity']]+=1
        pages=cp.get('pages',[]) if cp else []
        mins=[p['minimum_timestamp'] for p in pages if p.get('minimum_timestamp') is not None]
        maxs=[p['maximum_timestamp'] for p in pages if p.get('maximum_timestamp') is not None]
        rows.append({'dataset':'account_activity','protocol':task['protocol'],'symbol_or_asset':task.get('asset') or 'all_vault_assets_filtered_locally',
            'entity':task['entity'],'task_id':task['id'],'requested_start_seconds':task.get('start'),
            'requested_end_exclusive_seconds':task.get('end'),'status':status,'accepted_terminal':good,
            'terminal_reason':reason,'source_row_occurrences':(cp.get('rows',0) if cp else 0)+(composite['remaining_rows'] if composite else 0),
            'pages':len(pages)+(composite['remaining_pages'] if composite else 0),
            'returned_first_seconds':min(mins) if mins else None,'returned_last_seconds':max(maxs) if maxs else None,
            'ordering':'native_log_indices' if task['protocol']=='v1' else 'source_ID_order_is_not_native_order',
            'checkpoint_ref':proof['path'] if proof else cp_path(task['id']),'checkpoint_sha256':proof['sha256'] if proof else None,
            'remaining_task_id':composite['remaining_task_id'] if composite else None,
            'remaining_checkpoint_ref':composite['remaining_checkpoint']['path'] if composite and composite['remaining_checkpoint'] else None,
            'original_source_status':composite['original_source_status'] if composite else None})
    exact=dict(parts)==EXPECTED
    return {'inventory':pin,'selected_tasks':len(tasks),'expected_family_counts':EXPECTED,'actual_family_counts':dict(parts),
        'expected_inventory_shape_matches':exact,'status_counts':dict(states),'accepted_terminal_by_entity':dict(completed),
        'accepted_terminal_tasks':sum(completed.values()),'all_selected_extraction_complete':exact and sum(completed.values())==len(tasks),
        'source_row_occurrences':sum(r['source_row_occurrences'] for r in rows),'checkpoint_snapshot_hash':hashes.hexdigest(),
        'suffix_plan':plan_pin,'dispatch_inventory':dispatch_pin,'v1_composite_intervals':composites,
        'additional_suffix_tasks_not_counted_as_logical_queries':len(children),
        'physical_selected_definitions_including_admissions':physical_definitions,
        'non_primary_definitions_excluded_from_logical_denominator':physical_definitions-len(tasks)},rows

def dependency_terminal(root,task,cp,reader):
    """Replay only terminal admitted header evidence through the existing verifier.

    The reader has no request/save/lock methods; it cannot acquire or mutate data.
    """
    if cp.get('status') not in ('complete','available_response_collected','available_evidence_reused'):
        return False,cp.get('status','unknown')
    if task.get('dialect')!='rpc_headers':return source_terminal(task,cp,root)
    from gmx_local_header_reuse import _authenticate,_descriptor,verify_checkpoint
    from gmx_local_headers import coverage
    from gmx_local_store import Deferred
    try:
        if cp.get('status') not in ('available_response_collected','available_evidence_reused'):raise ValueError('Header terminal status differs')
        if len(cp.get('pages',[]))>1:raise ValueError('Header batch has multiple response pages')
        rows=[]
        for page in cp.get('pages',[]):rows.extend(_authenticate(reader,_descriptor(reader,task,page)))
        if cp.get('header_reuse_plan'):
            result=verify_checkpoint(reader,task,cp,rows)
        else:
            if len(cp.get('pages',[]))!=1 or cp.get('rows')!=len(rows):raise ValueError('Header response page/count missing')
            result=coverage(task,rows)
            if cp.get('coverage')!=result:raise ValueError('Header coverage differs from native replay')
        if result.get('all_requested_headers_verified')is not True:raise ValueError('Header membership incomplete')
        return True,'authenticated_terminal_header_evidence'
    except (ValueError,KeyError,OSError,TypeError,AssertionError,Deferred) as exc:
        return False,'terminal_header_evidence_invalid:'+str(exc)

def dependency_snapshot(root):
    p=root/'_control/manifests/gmx-required-dependencies.jsonl'
    if not p.exists():return {'admitted_dependencies':0,'status':'not_yet_present'}
    limit=p.stat().st_size;h=hashlib.sha256();tasks={};reasons=Counter();consumed=0;last_reason={}
    with p.open('rb') as f:
        remaining=limit
        while remaining:
            line=f.readline(remaining);remaining-=len(line)
            if not line.endswith(b'\n'):
                # Concurrent append: report only the complete durable prefix.
                break
            h.update(line);consumed+=len(line)
            row=json.loads(line);tid=row['task_id'];fp=row['task_fingerprint']
            if tid in tasks and tasks[tid]!=fp:raise ValueError('Required dependency fingerprint conflict')
            tasks[tid]=fp;reasons[row.get('reason','unknown')]+=1
            last_reason[tid]=row.get('reason')
    definitions,_=read(root,'_control/manifests/gmx-selected-tasks.json',optional=True)
    definitions=definitions.get('tasks',[]) if isinstance(definitions,dict) else (definitions or [])
    definitions={t['id']:t for t in definitions}
    from types import SimpleNamespace
    reader=SimpleNamespace(root=root.resolve(),config={'chain_id':42161},checkpoint_path=lambda t:cp_path(t['id']))
    states=Counter();terminal=0;retired=Counter();verification=Counter();snapshot=hashlib.sha256()
    for tid,fp in tasks.items():
        cp,pin=read(root,cp_path(tid),optional=True)
        if last_reason[tid]=='executed_change_order_link':
            retired[cp.get('status','unknown') if cp else 'absent']+=1;continue
        if cp is None:states['absent']+=1;continue
        snapshot.update(canonical(pin).encode())
        if cp.get('task_id')!=tid or cp.get('task_fingerprint')!=fp:states['identity_mismatch']+=1;continue
        status=cp.get('status','unknown');states[status]+=1
        task=definitions.get(tid)
        if task is None or sha(canonical(task).encode())!=fp:verification['task_definition_missing_or_changed']+=1;continue
        accepted,reason=dependency_terminal(root,task,cp,reader);verification[reason]+=1
        if accepted:terminal+=1
    return {'journal_prefix_bytes':consumed,'observed_journal_bytes':limit,'journal_prefix_sha256':h.hexdigest(),'admitted_dependencies':len(tasks)-sum(retired.values()),
        'historically_admitted_dependencies':len(tasks),'blanket_order_links_deferred_by_revised_scope':sum(retired.values()),
        'deferred_order_link_source_statuses_preserved':dict(retired),
        'reason_occurrences':dict(reasons),'status_counts':dict(states),'terminal_evidence_checkpoints':terminal,
        'terminal_verification_results':dict(verification),'checkpoint_snapshot_hash':snapshot.hexdigest(),
        'meaning':'Required linked source evidence statuses, not additional activity queries or completed cash reconstruction'}

def account_manifest(root):
    m,pin=read(root,'_control/manifests/account-preparation.json',optional=True)
    if m is None:return None,None
    immutable,immutable_pin=read(root,m['manifest_path'])
    if immutable!=m:raise ValueError('Account preparation pointer differs from immutable manifest')
    for f in m['files']:
        path=(root/f['path']).resolve()
        if not path.is_relative_to(root) or not path.exists() or path.stat().st_size!=f['bytes']:raise ValueError('Prepared account file missing/size differs')
    return m,{'pointer':pin,'immutable':immutable_pin}

def examples(root,account):
    """A small actual sample, not an account × minute materialization."""
    import duckdb
    con=duckdb.connect();con.execute("SET memory_limit='512MB'");con.execute('SET threads=2');con.execute("SET max_temp_directory_size='0B'")
    result={'status':'awaiting_account_preparation','queries':{},'join_rows':0};outputs=[]
    try:
        p=root/'_control/reports/binance-views.sql'
        if not p.exists():return {'status':'awaiting_binance_preparation','queries':{},'join_rows':0},outputs
        con.execute(p.read_text())
        queries={
            'candle':"SELECT symbol,open_time_ms,completed_at_ms,open_raw,high_raw,low_raw,close_raw,base_volume_raw FROM candles WHERE symbol='BTCUSDT' AND open_time_ms>=1631491200000 AND open_time_ms<1631491380000 ORDER BY open_time_ms",
            'funding':"SELECT symbol,settlement_time_ms,funding_rate_raw,funding_interval_hours_raw FROM funding WHERE symbol='BTCUSDT' AND settlement_time_ms>=1631491200000 AND settlement_time_ms<1631577600000 ORDER BY settlement_time_ms"}
        if account:
            choices=[f for f in account['files'] if f['table'] in ('vault_events','position_changes')]
            chosen=None
            for file in sorted(choices,key=lambda f:(f.get('year',''),f.get('month',''),f['table']))[:24]:
                select='SELECT * FROM read_parquet('+lit(root/file['path'])+',hive_partitioning=false)'
                query=select+" WHERE account IS NOT NULL AND asset IN ('BTC','ETH') AND timestamp_seconds>=1627776000 AND timestamp_seconds<1789344000 ORDER BY timestamp_seconds LIMIT 1"
                row=con.execute(query).fetchone()
                if row:
                    names=[c[0] for c in con.description];chosen=(file,dict(zip(names,row)));break
            if chosen:
                file,row=chosen;ref=root/file['path']
                # Verify the one source file actually used by this example.
                from gmx_binance_collect import file_sha
                if file_sha(ref)!=file['sha256']:raise ValueError('Example account Parquet changed')
                base='SELECT protocol,account,asset,source_identity,payload_sha256,timestamp_seconds,native_order_available,size_delta_usd_raw,fee_classification FROM read_parquet('+lit(ref)+',hive_partitioning=false) WHERE account='+lit(row['account'])+" AND asset IN ('BTC','ETH') AND timestamp_seconds>=1627776000 AND timestamp_seconds<1789344000 ORDER BY timestamp_seconds LIMIT 20"
                queries['account']=base
                events=con.execute(base).fetchall();lo=min(r[5] for r in events)*1000;hi=max(r[5] for r in events)*1000
                queries['account_preceding_candle']='WITH selected AS ('+base+'), prices AS (SELECT symbol,open_time_ms,completed_at_ms,close_raw,source_id FROM candles WHERE open_time_ms>='+str(lo-120000)+' AND open_time_ms<='+str(hi)+') SELECT a.protocol,a.account,a.asset,a.source_identity,a.payload_sha256,a.timestamp_seconds,a.native_order_available,p.open_time_ms,p.completed_at_ms,p.close_raw,p.source_id FROM selected a ASOF LEFT JOIN prices p ON (CASE a.asset WHEN \'BTC\' THEN \'BTCUSDT\' ELSE \'ETHUSDT\' END)=p.symbol AND a.timestamp_seconds*1000>=p.completed_at_ms ORDER BY a.timestamp_seconds,a.source_identity'
                result.update(status='bounded_account_and_market_examples_executed',account_source_part=file,account_source_rows=len(events),scope='one prepared account partition; not its complete history')
        for name,sql in queries.items():
            rows=con.execute(sql).fetchall();columns=[c[0] for c in con.description]
            if name=='account_preceding_candle':
                if len(rows)!=result['account_source_rows']:raise ValueError('Account-price join multiplied/dropped source versions')
                if any(r[8] is not None and r[8]>r[5]*1000 for r in rows):raise ValueError('Joined an unfinished candle')
                result['join_rows']=len(rows);result['join_missing_candles']=sum(r[8] is None for r in rows)
                result['binance_prices_are_not_observed_gmx_execution_prices']=True
            text=io.StringIO();writer=csv.writer(text);writer.writerow(columns);writer.writerows(rows)
            outputs.append(write(root,'example-'+name+'.csv',text.getvalue().encode()))
            outputs.append(write(root,'example-'+name+'.sql',sql.encode()))
            result['queries'][name]={'rows':len(rows),'sql_sha256':sha(sql.encode()),'result_sha256':sha(text.getvalue().encode())}
        return result,outputs
    finally:con.close()

def relationships(root,account,limit=100):
    """Bounded exact order-key cardinalities, grouping each side before joining."""
    import duckdb
    if type(limit)is not int or not 0<limit<=500:raise ValueError('Relationship sample must be 1–500 records')
    files=account.get('files',[]) if account else []
    positions=sorted((f for f in files if f['table']=='position_changes' and f.get('protocol')=='v2'),key=lambda x:x['path'])
    if not positions:return {'status':'awaiting_prepared_v2_position_records'},[]
    selected=positions[0];con=duckdb.connect();con.execute("SET memory_limit='512MB'");con.execute('SET threads=2');con.execute("SET max_temp_directory_size='0B'")
    outputs=[];statements=[]
    try:
        from gmx_binance_collect import file_sha
        if file_sha(root/selected['path'])!=selected['sha256']:raise ValueError('Selected relationship source file changed')
        statement='CREATE OR REPLACE TEMP VIEW selected_positions AS SELECT source_namespace,source_identity,payload_sha256,order_key,account FROM read_parquet('+lit(root/selected['path'])+',hive_partitioning=false) ORDER BY source_identity,payload_sha256 LIMIT '+str(limit)+';'
        statements.append(statement);con.execute(statement)
        before=con.execute('SELECT count(*),count(DISTINCT (source_namespace,source_identity)),count(*) FILTER(WHERE order_key IS NULL) FROM selected_positions').fetchone()
        available={};terms=[];joins=[]
        for table in ('trade_actions','orders','position_fees'):
            paths=[str(root/f['path']) for f in files if f['table']==table and f.get('protocol')=='v2'];available[table]=len(paths)
            if paths:
                src='read_parquet(['+','.join(map(lit,paths))+'],union_by_name=true,hive_partitioning=false)'
                statement='CREATE OR REPLACE TEMP TABLE counts_'+table+' AS SELECT order_key,count(DISTINCT (source_namespace,source_identity)) source_identities,count(*) value_versions FROM '+src+' WHERE order_key IN (SELECT order_key FROM selected_positions WHERE order_key IS NOT NULL) GROUP BY order_key;'
            else:statement='CREATE OR REPLACE TEMP TABLE counts_'+table+' (order_key VARCHAR,source_identities BIGINT,value_versions BIGINT);'
            statements.append(statement);con.execute(statement)
            terms.extend(['coalesce('+table+'.source_identities,0) AS '+table+'_source_identities','coalesce('+table+'.value_versions,0) AS '+table+'_value_versions'])
            joins.append('LEFT JOIN counts_'+table+' '+table+' ON p.order_key='+table+'.order_key')
        sql='SELECT p.*,'+','.join(terms)+' FROM selected_positions p '+' '.join(joins)+' ORDER BY p.source_identity,p.payload_sha256;'
        statements.append(sql);rows=con.execute(sql).fetchall();columns=[c[0] for c in con.description]
        if len(rows)!=before[0]:raise ValueError('Grouped relationship join multiplied or dropped position source versions')
        records=[dict(zip(columns,row)) for row in rows]
        families={table:{'prepared_parts':available[table],
            'position_versions_with_no_key':before[2],
            'position_versions_with_no_matching_source_identity':sum(r['order_key'] is not None and r[table+'_source_identities']==0 for r in records),
            'position_versions_with_multiple_matching_source_identities':sum(r[table+'_source_identities']>1 for r in records),
            'position_versions_with_multiple_matching_value_versions':sum(r[table+'_value_versions']>1 for r in records)} for table in available}
        text=io.StringIO();writer=csv.writer(text);writer.writerow(columns);writer.writerows(rows)
        outputs.append(write(root,'example-v2-relationships.csv',text.getvalue().encode()))
        outputs.append(write(root,'example-v2-relationships.sql',('\n'.join(statements)+'\n').encode()))
        result={'status':'bounded_relationship_cardinality_checked','sample_position_part':selected,
            'position_source_value_versions_before':before[0],'position_source_identities':before[1],
            'rows_after_grouped_left_join':len(rows),'null_order_keys':before[2],'families':families,
            'matching_rule':'exact source order-key string; each related family aggregated to one row per key before joining',
            'zero_match_meaning':'no matching record in this prepared snapshot, not proof the event never existed',
            'multiple_match_meaning':'separate source observations/value versions, not automatically separate executions or additive fees',
            'no_amounts_summed':True,'no_lifecycle_or_instruction_group_inferred':True,
            'no_cartesian_source_row_materialization':True,'query_scope':'one position partition, at most '+str(limit)+' source-value records'}
        return result,outputs
    finally:con.close()

def assemble(root):
    root=Path(root).resolve();started=now();selected,coverage=selected_snapshot(root);dependencies=dependency_snapshot(root)
    account,account_pin=account_manifest(root)
    bp,bp_pin=read(root,'_control/reports/binance-progress.json',True)
    bi,bi_pin=read(root,'_control/reports/binance-integrity.json',True)
    projection,projection_pin=read(root,'_control/reports/gmx-scope-projection.json',True)
    runtime,runtime_pin=read(root,'_control/reports/gmx-acquisition-progress.json',True)
    pipeline,pipeline_pin=read(root,'_control/reports/collection-pipeline.json',True)
    finer,finer_pin=read(root,'_control/reports/binance-finer-summary.json',True)
    finer_verification,finer_verification_pin=read(root,'_control/reports/binance-finer-verification.json',True)
    example,example_outputs=examples(root,account)
    relationship,relationship_outputs=relationships(root,account)
    prepared={}
    if account:
        prepared={k:account.get(k) for k in ['generation','prepared_at_utc','input_cutoff_utc','canonical_source_records','selected_source_occurrences','conflicting_source_identities','distinct_accounts','accounts_by_protocol_asset','relationship_check','limits']}
        prepared['manifest']=account_pin
        prepared['timestamp_unknown_records']=sum(r['records']-r['timestamp_known'] for r in account.get('monthly_coverage',[]))
        prepared['activity_timestamp_unknown_records']=sum(r['records']-r['timestamp_known'] for r in account.get('monthly_coverage',[]) if r['record_type'] in ('vault_events','position_changes','trade_actions'))
        prepared['native_order_unavailable_records']=sum(r['records']-r['native_order_available'] for r in account.get('monthly_coverage',[]) if r['record_type'] in ('vault_events','position_changes','trade_actions'))
    baseline=bool(bp and bi and bp.get('all_required_source_intervals_collected') and bp.get('all_candle_minutes_present')
        and bi.get('complete_source_scopes')==bi.get('required_source_scopes')==272 and bi.get('funding_potential_missing_event_intervals')==0)
    # Required ordering gaps remain visible. Source IDs and row order cannot fill
    # them. Neither Binance completion nor extra retired rows count toward GMX.
    ordering=bool(account and prepared['native_order_unavailable_records']==0 and prepared['activity_timestamp_unknown_records']==0)
    dependencies_complete=dependencies.get('admitted_dependencies',0)==dependencies.get('terminal_evidence_checkpoints',0)
    core=bool(selected['all_selected_extraction_complete'] and baseline and dependencies_complete)
    preparation_verified=bool(account and bi and example['status']=='bounded_account_and_market_examples_executed')
    result={'started_at_utc':started,'updated_at_utc':now(),'root':str(root),'collection_scope':'gmx_binance_collection_v1',
        'core_acquisition_complete':core,'gmx_selected_extraction_complete':selected['all_selected_extraction_complete'],
        'source_acquisition_complete':core,'preparation_verified':preparation_verified,
        'required_dependency_evidence_complete':dependencies_complete,
        'binance_required_baseline_complete':baseline,'ordering_and_timestamp_requirements_satisfied':ordering,
        'reconstruction_limitations':{'activity_ordering_unknown_records':prepared.get('native_order_unavailable_records'),
            'activity_timestamp_unknown_records':prepared.get('activity_timestamp_unknown_records'),
            'ancillary_unknown_times_do_not_block_source_delivery':True,'native_order_not_inferred_from_source_ids':True,
            'no_complete_portfolio_lifecycle_or_cash_claim':True},
        'selected_gmx':selected,'required_dependencies':dependencies,'account_preparation':prepared or {'status':'not_yet_published'},
        'binance':{'progress':bp,'integrity':bi,'source_pins':[p for p in (bp_pin,bi_pin) if p]},
        'optional_finer':finer or {'status':'not_yet_published','blocks_baseline_delivery':False},
        'optional_finer_pins':[p for p in (finer_pin,finer_verification_pin) if p],
        'optional_finer_verification':finer_verification,
        'scope_deferrals':projection,'scope_projection_pin':projection_pin,'runtime_snapshot':runtime,'runtime_pin':runtime_pin,
        'finite_pipeline':pipeline,'finite_pipeline_pin':pipeline_pin,
        'runtime_meaning':'Saved driver state only; absence or age does not certify current process liveness',
        'examples':example,'bounded_relationships':relationship,'full_job_eta':None,'no_simulations_indicators_or_training':True,
        'new_source_requests':0,'config_or_collector_mutations':0,
        'evidence_limits':'Checkpoint terminal/count/frontier checks and pinned preparation manifests; this handoff is not a new full raw-source replay'}
    for group in bp.get('groups',[]) if bp else []:
        coverage.append({'dataset':'market_data' if group['stream']=='klines' else 'funding_and_fees/funding','protocol':'binance_usdm',
            'symbol_or_asset':group['symbol'],'entity':group['stream'],'status':'complete' if group['complete_tasks']==group['required_tasks'] else 'partial',
            'accepted_terminal':group['complete_tasks']==group['required_tasks'],'requested_start_seconds':1627776000,'requested_end_exclusive_seconds':1789344000,
            'source_row_occurrences':group['source_rows'],'terminal_reason':'archive/checksum/Parquet and explicit coverage checks; see Binance integrity',
            'ordering':'milliseconds; minute grid or observed funding settlement intervals'})
    fields=['dataset','protocol','symbol_or_asset','entity','task_id','requested_start_seconds','requested_end_exclusive_seconds','status','accepted_terminal','terminal_reason','source_row_occurrences','pages','returned_first_seconds','returned_last_seconds','ordering','checkpoint_ref','checkpoint_sha256','remaining_task_id','remaining_checkpoint_ref','original_source_status']
    text=io.StringIO();writer=csv.DictWriter(text,fieldnames=fields);writer.writeheader();writer.writerows(coverage)
    files=[write(root,'coverage-matrix.csv',text.getvalue().encode())]+example_outputs+relationship_outputs
    active='No revised-scope runtime snapshot is published yet.' if runtime is None else 'Saved driver snapshot: '+str(runtime.get('updated_at_utc',runtime.get('updated_at','unknown date')))+'; status '+str(runtime.get('status','not declared'))+'.'
    summary=f'''# Dataset handoff

Root: `{root}`. Collection scope: GMX BTC/ETH account activity plus shared Binance BTCUSDT/ETHUSDT USD-M perpetual trade candles and funding. This is collection/preparation data, not a completed risk experiment.

| Component | Current result |
|---|---|
| GMX selected extraction | {selected['accepted_terminal_tasks']:,}/{selected['selected_tasks']:,} required source queries have verified terminal checkpoint coverage. |
| Binance required baseline | {'Complete' if baseline else 'Incomplete or verification pending'}; use the separately dated Binance coverage and integrity reports. |
| Prepared account snapshot | {str(prepared.get('generation','Not yet published'))}; {prepared.get('canonical_source_records',0):,} retained distinct source-value records, not executions or training examples. |
| Required ordering/time | {'Satisfied for the prepared record snapshot' if ordering else 'Some ordering/time fields remain unresolved or preparation is pending; do not use source IDs as native order.'} |
| Optional finer prices | Separately reported; they do not block the minute baseline. |

`account_activity/tables/` contains prepared GMX source events. Read only the files listed in the selected account manifest; broad directory globs can include preserved older content-addressed versions. Original GMX raw files stay in their retained legacy locations and are linked through the immutable account manifest and occurrence table. `market_data/` contains shared trade-candle originals and Zstandard Parquet. `funding_and_fees/` separates Binance funding events, observed GMX fee evidence and later assumption references. Nothing is copied per wallet.

`coverage-matrix.csv` lists every selected GMX requested interval and its actual status; empty complete queries are distinguished from absent, active, deferred and failed queries. The logical plan is 63 V1 Vault ranges, 2,318 V2 position queries and 2,318 V2 action queries. Unfinished V1 ranges may continue as a filtered position/margin-fee suffix; completion requires the frozen retained prefix plus the entire new suffix, counted as one logical range. The original all-event checkpoint remains unchanged and is not falsely called complete. Extra legacy rows and replacement task IDs do not enlarge the logical population. Blanket order-snapshot admissions are now deferred; existing source records remain retained.

Execute `binance-views.sql` in DuckDB, then `example-candle.sql` or `example-funding.sql`. If account preparation is present, `example-account.sql` reads one actual prepared account partition and `example-account_preceding_candle.sql` makes a bounded preceding-completed-candle join. Matching CSVs were generated by the executed SQL. They are examples, not a giant account-by-minute table or a complete account portfolio.

When V2 preparation is present, `example-v2-relationships.sql` checks an actual bounded position sample against action, order and fee records. Every related family is grouped by exact order key before the left join; counts before/after must match. Null keys, zero matches and multiple source/value-version matches remain explicit. No fee amounts are summed and no instruction/lifecycle grouping is inferred.

Run `{root}/work/.venv/bin/python scripts/gmx_collection_delivery.py --data-root {root}` from the existing repository to refresh this handoff offline. It reads the compact selected inventory/dependency journal, current atomic checkpoints and published preparation manifests. It does not modify acquisition state or restart the collector. The paths in the SQL require the parent Parquets to remain on this Mac.

See `data-dictionary.md`, `binance-data-dictionary.md`, `operational-handover.md`, `delivery-status.json`, and the preserved `later-agent-notes.md`. Source acquisition complete: **{str(core).lower()}**; preparation verified: **{str(preparation_verified).lower()}**. Completion requires the selected primary queries, Binance baseline and every admitted required dependency to have authenticated terminal evidence. Pending header work keeps acquisition partial. Missing fields after a terminal source response remain explicit reconstruction limitations; universal native ordering or untimed ancillary rows are not new portfolio-reconstruction prerequisites. There is no supported whole-job ETA from mixed source rows.
'''
    dictionary='''# Joint data dictionary

GMX `source_namespace` + `source_identity` identify a provider-qualified indexed record or a chain-native log. `payload_sha256` retains conflicting observed values independently. `source_occurrences` keeps all original page/raw/row references; repeated queries are not repeated money. Several logs can describe one action, and positions/order keys are not assumed to be permanent lifecycle IDs.

For V1 request rows, `request_identity` preserves the retained decoder's contract/account/direction/index composite. It is not an authenticated PositionRouter bytes32 request key and does not resolve missing terminal keys. The canonical `order_key` remains null when the native request key is absent; original decoder values and request-identity status remain in `source_values_json`. V2 `order_key` preserves its source orderKey/order ID. Native log ordering does not certify request-key verification.

Original USD/token integers remain decimal strings. V1 USD size/collateral and contract prices use their source 1e30 values; V2 token and execution-price scales require their token-specific metadata. `source_values_json` and `fee_fields_json` retain source names and exact values. Unknown is null, distinct from an observed zero. Position deltas are preserved instructions/evidence, not newly calculated simulated quantities.

Unix seconds and native block/hash/transaction/log indices remain separate. `native_order_available` describes retained ordering fields, not complete account state. Source ID ordering is not within-block chronology. Missing timestamps stay null; a requested-month partition is not an invented event time. V1 emitted terminal stored size is not relabelled as post-close size. Carry-in/lifecycle fields remain explicitly unreplayed unless a separate prepared observation says otherwise.

A fee row is classified as collected, informational, credit, claim or unresolved. Components and parallel fee events are not summed across sources. Source GMX prices, realised PnL and actual fee evidence remain distinct from later Binance-based simulated prices or costs. Original GMX fees are not automatically added to the later experiment.

Binance USD-M perpetual trade candles share one series per symbol. Opening/closing milliseconds and the exclusive completed-candle boundary are retained. A later data-alignment query uses only `completed_at_ms <= event_time_ms`. That does not prove historical publication latency, turn a candle into an observed GMX execution price, or establish every path within its minute. Funding rates are signed decimal fractions at recorded settlement times; intervals and timestamp jitter remain explicit, and no hypothetical payment is calculated.

Prehistory, study [2021-09-13,2026-09-13) and follow-up [2026-09-13,2026-09-14) are distinct UTC ranges. Missing intervals do not shorten them. Full price coverage does not establish full account coverage. The observed account selection is BTC/ETH-related activity, not each trader's complete portfolio across other assets.

Later-agent intentions: preserve increase USD notional; BTC/ETH share simulated USDT capital; reductions apply to remaining simulated exposure and do nothing when already flat; later increases are fresh gate requests. Capital scenario values, commission, adverse slippage and forced-close assumptions are not fixed here. Collection produces no indicators, portfolio equity, policy labels, training or simulation output. Preserve the separate fee-reference and assumptions-pending notes.
'''
    operations=f'''# Operational handover

Generated {result['updated_at_utc']}. {active}

Finite pipeline status: {pipeline.get('status','unknown') if pipeline else 'not published'}, stage {pipeline.get('current_stage','unknown') if pipeline else 'unknown'}, dated {pipeline.get('updated_at_utc','unknown') if pipeline else 'unknown'}. Read `{root}/_control/reports/collection-pipeline.json` for the current recorded stage/PIDs and `{root}/_control/work/collection-pipeline.log` for its log. The pipeline runs one acquisition pass, then a fresh account preparation and this delivery command. `finished` means those commands ended; only explicit source/preparation flags establish package completion, and unresolved source gaps stay resumable.

The existing hourly heartbeat was paused at this agreed handoff; this finite pipeline is not a recurring automation. This report generator does not inspect or change application automation settings. To resume a finished/stopped pipeline from the existing workspace when needed, use `{root}/work/.venv/bin/python -u /Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx/work/revised-scope-20260915/finish_collection.py`, retaining its existing log. Do not launch a competing writer while its lock is held.

GMX accepted terminal source queries: {selected['accepted_terminal_tasks']}/{selected['selected_tasks']}. Status counts: `{canonical(selected['status_counts'])}`. Required dependency evidence is counted separately: `{canonical(dependencies.get('status_counts',{}))}`. Pending and retryable work remain pending; permanent/source validation gaps are explicit. Old checkpoint error strings can survive successful pages, so they are not treated as a current failure without an actual failed status.

Binance baseline status: {bp.get('status','not published') if bp else 'not published'}, dated {bp.get('updated_at_utc','unknown') if bp else 'unknown'}. Its saved acquisition wall time was {bp.get('wall_seconds_this_run','unknown') if bp else 'unknown'} seconds. Resume its original command only if needed: `scripts/gmx_binance_collect.py --data-root {root} --workers 3`; completed files are checksum-verified and skipped. `--verify` performs read-only hash checks; `--prepare` performs offline interval/SQL/rebuild checks under the same dedicated lock. The GMX process has its own established scope runner; this helper never stops, restarts or changes it.

Free bytes at handoff: {shutil.disk_usage(root).free:,}; retained minimum reserve: {RESERVE:,}. New provider spending remains USD 0. Archive and API writers respect service cooldowns; independent source families can progress while another is deferred. Do not infer remaining hours from mixed funding/log/candle row throughput. Optional finer acquisitions have their own manifest and lock.

Current preparation is a dated immutable snapshot and can lag ongoing acquisition. Refresh account preparation using its documented command, then rerun this delivery helper. Preserve existing raw evidence and prior immutable generations. Required extraction, timestamp/order gaps and bounded identifier relationships belong to collection preparation; full lifecycle policy grouping, capital, PnL, indicators and model training belong to the later agent.
'''
    files.extend([write(root,'dataset-readme.md',summary.encode()),write(root,'data-dictionary.md',dictionary.encode()),write(root,'operational-handover.md',operations.encode())])
    result['written_files']=files
    write(root,'delivery-status.json',(json.dumps(result,sort_keys=True,indent=2)+'\n').encode())
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data-root',required=True);args=p.parse_args();root=Path(args.data_root).resolve()
    control=root/'_control';control.mkdir(exist_ok=True)
    with (control/'.delivery-preparation.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        r=assemble(root);print(json.dumps({k:r[k] for k in ('updated_at_utc','core_acquisition_complete','binance_required_baseline_complete','gmx_selected_extraction_complete')}))
if __name__=='__main__':main()
