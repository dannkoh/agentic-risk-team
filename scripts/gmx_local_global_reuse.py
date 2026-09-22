"""Drained-scheduler reuse of authenticated global accounting intervals.

Only original global response pages create acquisition rows. A narrow task keeps
its original task and checkpoint pages; an immutable local mapping precedes its
available_evidence_reused status. This module performs no source requests.
"""
from collections import defaultdict, OrderedDict
from copy import deepcopy
from pathlib import Path
from contextlib import contextmanager
import gzip,json,shutil,tempfile

import gmx_local_global_accounting as source
from gmx_local_store import canonical,digest,read_json,utcnow,CollectionStopped

KEY='global_accounting_reuse'
VERSION=1
TERMINAL={'complete','available_response_collected','available_evidence_reused','validation_failed','source_limited','superseded_by_split'}


def fingerprint(value):return digest(canonical(value).encode())
def is_global(task):return task.get('source_module')==source.MODULE and task.get('entity') in source.ENTITIES

def is_account(task):
    return (task.get('protocol')=='v2' and task.get('dialect')=='squid' and task.get('entity') in source.ENTITIES
            and 'account_in' in task.get('where',{}))


def _pending(task):
    return {'task_id':task['id'],'task_fingerprint':fingerprint(task),'status':'pending','cursor':'','rows':0,'pages':[]}


def _immutable(store,kind,value):
    body=gzip.compress(canonical(value).encode(),mtime=0);sha=digest(body)
    ref=f'manifests/global-accounting-reuse/{kind}-{sha}.json.gz'
    store.write_bytes(ref,body,immutable=True)
    return {'ref':ref,'sha256':sha}


def _load(root,reference):
    return json.loads(gzip.decompress(source._read(root,reference['ref'],reference['sha256'])))


def compact_mapping(mapping):
    # Account lists and SQL parameters are determined by the immutable task.
    # Avoid repeating three 100-address arrays in every reuse checkpoint proof.
    redundant={'account_filter_exact_spellings','account_canonical_members','local_table','sql_predicate','sql_parameters'}
    return {key:value for key,value in mapping.items() if key not in redundant}


def coverage(mapping):
    return {'mode':'authenticated_global_interval_local_account_filter',
            'matching_source_rows':mapping['matching_source_rows'],
            'previously_acquired_account_rows':mapping['verified_prior_rows'],
            'newly_collected_rows':0,'requested_account_query_locally_covered':True,
            'global_task_id':mapping['global_task_id'],'global_proof_id':mapping['proof_id'],
            'native_history_complete':False,'full_account_cash_reconstructed':False,
            'followup_tasks_mean':'durably scheduled source queries; not necessarily acquired or delivered cash'}


@contextmanager
def connection(store):
    """One bounded connection only while workers are drained; no persistent DB."""
    import duckdb
    config=store.config;memory=config.get('global_accounting_reuse_memory_bytes',1024**3)
    requested=config.get('global_accounting_reuse_spill_bytes',2*1024**3)
    if type(memory)is not int or not 0<memory<=4*1024**3 or type(requested)is not int or requested<=0:
        raise ValueError('Invalid bounded global accounting query resources')
    volume=shutil.disk_usage(store.root)
    reserve=max(getattr(store,'reserve',0),config.get('minimum_free_bytes',0),int(volume.total*config.get('reserve_disk_fraction',.2)))
    allowance=getattr(store,'allowance',config.get('maximum_dataset_bytes',volume.total))
    cap=min(requested,volume.free-reserve-64*1024**2,allowance-getattr(store,'logical_bytes',0)-64*1024**2)
    if cap<=0:raise ValueError('Global accounting reuse cannot preserve disk reserve')
    if hasattr(store,'guard'):store.guard(cap+64*1024**2)
    scratch=Path(store.root)/'work';scratch.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='duckdb-global-reuse-',dir=scratch) as directory:
        con=duckdb.connect()
        try:
            con.execute("SET memory_limit='"+str(memory)+"B'")
            con.execute('SET threads=1')
            con.execute("SET temp_directory='"+directory.replace("'","''")+"'")
            con.execute("SET max_temp_directory_size='"+str(cap)+"B'")
            yield con
        finally:con.close()


def _children(con,handle,task):
    if task['entity']!='multichainFundingSendEvents':return
    query=source.cohort_query(handle,sorted({a.lower() for a in task['where']['account_in']}))
    cursor=con.execute(query['sql']+' AND timestamp>=? AND timestamp<? ORDER BY id',
                       [*query['parameters'],task['start'],task['end']])
    while True:
        batch=cursor.fetchmany(100)
        if not batch:break
        # table columns are id/account/canonical/timestamp/source_json
        for child in source.cohort_related_tasks(handle['task'],[json.loads(row[4]) for row in batch],
                                                 sorted({a.lower() for a in task['where']['account_in']})):
            yield child


def _scheduled(child,tasks):
    current=tasks.get(child['id'])
    from gmx_local import task_query_signature
    if (current is None or task_query_signature(current)!=task_query_signature(child)
            or any(current.get(k)!=child.get(k) for k in ('scalar_types','count_field','service'))):
        raise ValueError('Cohort funding receive follow-up is not durably scheduled unchanged')
    return {'task_id':current['id'],'task_fingerprint':fingerprint(current)}


class ScopeReuse:
    """Small task-reference index; no whole journal scan on a scheduler tick.

    register() runs under the driver's existing state lock. refresh() runs only
    after all source workers drain. Pending scopes with no completed superset do
    not make due() spin. Each refresh loads one global interval at a time.
    """
    def __init__(self,store,tasks,states):
        self.store=store;self.globals={};self.by_interval=defaultdict(dict)
        self.generation=0;self.last_signature=None;self.checked_reused=set()
        self.last_result={};self.states=states
        for task in tasks:self.register(task)

    def register(self,task):
        if is_global(task):
            if task['id'] not in self.globals:self.globals[task['id']]=task;self.generation+=1
        elif is_account(task):
            key=(task['entity'],task.get('start'),task.get('end'))
            if task['id'] not in self.by_interval[key]:self.by_interval[key][task['id']]=task;self.generation+=1

    def _signature(self,states):
        complete=tuple(sorted(key for key in self.globals if states.get(key,{}).get('status')=='complete'))
        return (self.generation,complete)

    def due(self,states):
        if not self.globals:return False
        signature=self._signature(states)
        return bool(signature[1] and signature!=self.last_signature)

    def refresh(self,tasks,states,enqueue):
        if not self.due(states):return self.last_result
        signature=self._signature(states);lookup={task['id']:task for task in tasks}
        result={'updated_at_utc':utcnow(),'mapped_tasks':0,'locally_covered_rows':0,'existing_mappings_verified':0,
                'ineligible_tasks':0,'global_failures':[],'new_acquisition_rows':0}
        with connection(self.store) as con:
            for gid in signature[1]:
                if getattr(self.store,'stop_requested',None) and self.store.stop_requested.is_set():
                    raise CollectionStopped('Stopped before global accounting mapping batch')
                task=self.globals[gid]
                candidates=[item for (entity,lo,hi),group in self.by_interval.items()
                    if entity==task['entity'] and type(lo)is int and type(hi)is int and task['start']<=lo<hi<=task['end']
                    for item in group.values() if (states.get(item['id'],{}).get('status','pending') not in TERMINAL
                        or KEY in states.get(item['id'],{}) and item['id'] not in self.checked_reused
                            and states[item['id']].get('coverage',{}).get('global_task_id')==gid)]
                if not candidates:continue
                cp=deepcopy(states[gid])
                try:handle=source.load_complete_global(con,self.store.root,task,cp)
                except (ValueError,KeyError,AssertionError) as exc:
                    if any(KEY in states.get(item['id'],{}) for item in candidates):raise
                    result['global_failures'].append({'task_id':gid,'error':str(exc)});continue
                try:
                    proof=_immutable(self.store,'global',{'version':VERSION,'task':task,'checkpoint':cp,'proof_id':handle['proof_id']})
                    batch=[];evidence_cache={}
                    def flush():
                        if not batch:return
                        if getattr(self.store,'stop_requested',None) and self.store.stop_requested.is_set():
                            raise CollectionStopped('Stopped before global accounting checkpoint batch')
                        reference=_immutable(self.store,'mappings',{'version':VERSION,'global_source':proof,'mappings':batch})
                        # Immutable mapping and receive journals are durable before any terminal CP.
                        for index,entry in enumerate(batch):
                            account_task=lookup[entry['mapping']['account_task_id']]
                            saved=deepcopy(entry['prior_checkpoint'])
                            saved.update(status='available_evidence_reused',coverage=coverage(entry['mapping']))
                            saved[KEY]={**reference,'index':index,'version':VERSION}
                            self.store.save_checkpoint(account_task,saved);states[account_task['id']]=saved
                            self.checked_reused.add(account_task['id'])
                            result['mapped_tasks']+=1;result['locally_covered_rows']+=entry['mapping']['matching_source_rows']
                        batch.clear()
                    for account_task in candidates:
                        existing=states.get(account_task['id'])
                        if existing and KEY in existing:
                            verify_checkpoint(self.store,account_task,existing,lookup,con=con,handle=handle,evidence_cache=evidence_cache)
                            self.checked_reused.add(account_task['id']);result['existing_mappings_verified']+=1;continue
                        prior=deepcopy(existing or _pending(account_task))
                        prior.setdefault('task_fingerprint',fingerprint(account_task))
                        mapped=source.account_mapping(con,self.store.root,handle,account_task,prior)
                        if not mapped['eligible']:result['ineligible_tasks']+=1;continue
                        children=[]
                        for child in _children(con,handle,account_task):
                            enqueue(child)
                            # Driver appends durable new tasks to this shared list before returning.
                            if child['id'] not in lookup:
                                lookup[child['id']]=next((t for t in reversed(tasks) if t['id']==child['id']),None)
                            children.append(_scheduled(child,lookup))
                        batch.append({'mapping':compact_mapping(mapped),'prior_checkpoint':prior,'followups':children})
                        if len(batch)>=500:flush()
                    flush()
                finally:con.execute(f'DROP TABLE "{handle["table"]}"')
        self.last_signature=signature;self.last_result=result
        self.store.save('reports/global-accounting-reuse.json',result)
        return result


def initialize(store,tasks,states):
    # No DuckDB import, directory, CP or report write when no global task exists.
    return ScopeReuse(store,tasks,states) if any(is_global(task) for task in tasks) else None


def verify_checkpoint(store,task,cp,scheduled_tasks,*,con=None,handle=None,evidence_cache=None):
    """Replay the frozen global source, prior narrow pages and durable local map."""
    if cp.get('status')!='available_evidence_reused' or KEY not in cp:
        raise ValueError('Missing global accounting reuse checkpoint')
    source._checkpoint(task,cp);ref=cp[KEY]
    if type(ref.get('version'))is not int or ref['version']!=VERSION or type(ref.get('index'))is not int or ref['index']<0:
        raise ValueError('Unsupported global accounting mapping version/index')
    def cached(reference):
        key=(reference['ref'],reference['sha256'])
        if evidence_cache is None:return _load(store.root,reference)
        if key not in evidence_cache:
            evidence_cache[key]=_load(store.root,reference)
            if len(evidence_cache)>16:evidence_cache.pop(next(iter(evidence_cache)))
        return evidence_cache[key]
    batch=cached(ref)
    if type(batch.get('version'))is not int or batch['version']!=VERSION:raise ValueError('Mapping batch version differs')
    entry=batch['mappings'][ref['index']];prior=entry['prior_checkpoint'];mapping=entry['mapping']
    proof=cached(batch['global_source'])
    if type(proof.get('version'))is not int or proof['version']!=VERSION or proof['proof_id']!=fingerprint({'task':proof['task'],'checkpoint':proof['checkpoint']}):
        raise ValueError('Frozen global proof identity differs')
    current_global=scheduled_tasks.get(proof['task']['id'])
    if current_global is None or fingerprint(current_global)!=fingerprint(proof['task']):
        raise ValueError('Global source task not scheduled unchanged')
    expected=deepcopy(prior);expected.update(status='available_evidence_reused',coverage=coverage(mapping));expected[KEY]=ref
    expected.pop('updated_at_utc',None);actual=deepcopy(cp);actual.pop('updated_at_utc',None)
    if actual!=expected:raise ValueError('Reused checkpoint changed original narrow evidence')
    def replay(connection,existing):
        owned=existing is None
        loaded=existing or source.load_complete_global(connection,store.root,proof['task'],proof['checkpoint'])
        try:
            if loaded['proof_id']!=proof['proof_id']:raise ValueError('Loaded global checkpoint differs from frozen proof')
            rebuilt=source.account_mapping(connection,store.root,loaded,task,prior)
            if compact_mapping(rebuilt)!=mapping:raise ValueError('Local account mapping changed or is not eligible')
            children=[_scheduled(child,scheduled_tasks) for child in _children(connection,loaded,task)]
            if children!=entry['followups']:raise ValueError('Funding receive follow-up coverage differs')
            return {'pages':len(prior['pages']),'rows':prior['rows'],'matching_source_rows':mapping['matching_source_rows'],
                    'new_acquisition_rows':0,'network_requests':0,'global_proof_id':proof['proof_id']}
        finally:
            if owned:connection.execute(f'DROP TABLE "{loaded["table"]}"')
    if con is not None:return replay(con,handle)
    with connection(store) as connection_:return replay(connection_,None)


def verify_many(store,records,scheduled_tasks):
    """Bounded offline replay: authenticate each global source once, one at a time."""
    groups=defaultdict(list)
    for task,cp in records:
        groups[cp.get('coverage',{}).get('global_task_id')].append((task,cp))
    result={'pages':0,'rows':0,'reused_account_tasks':0,'locally_covered_source_rows':0,'network_requests':0}
    if not groups:return result
    with connection(store) as con:
        for gid,group in groups.items():
            # Sorting by immutable mapping-batch reference prevents repeated gzip
            # decoding without caching all account mappings in Python memory.
            group.sort(key=lambda pair:(pair[1][KEY]['ref'],pair[1][KEY]['index']))
            first=_load(store.root,group[0][1][KEY]);proof=_load(store.root,first['global_source'])
            if proof['task']['id']!=gid:raise ValueError('Coverage global task hint differs from immutable proof')
            handle=source.load_complete_global(con,store.root,proof['task'],proof['checkpoint'])
            try:
                cache={}
                for task,cp in group:
                    checked=verify_checkpoint(store,task,cp,scheduled_tasks,con=con,handle=handle,evidence_cache=cache)
                    result['pages']+=checked['pages'];result['rows']+=checked['rows']
                    result['reused_account_tasks']+=1
                    result['locally_covered_source_rows']+=checked['matching_source_rows']
            finally:con.execute(f'DROP TABLE "{handle["table"]}"')
    return result
