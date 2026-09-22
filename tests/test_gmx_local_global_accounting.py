from copy import deepcopy
from pathlib import Path
import gzip,json,sys,tempfile,unittest
from unittest.mock import patch

WORK=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'scripts'),str(WORK/'agentic-risk-team/scripts')]
import duckdb
import gmx_local_global_accounting as module
import gmx_local_v2_accounting as accounting
import gmx_local as driver
from gmx_local_store import canonical,digest,graphql_payload
A='0x'+'a'*40;B='0x'+'b'*40;AA='0x'+'A'*40

class Files:
    def __init__(self,root):self.root=root
    def write_bytes(self,ref,body,immutable=False):
        path=self.root/ref;path.parent.mkdir(parents=True,exist_ok=True)
        if immutable and path.exists() and path.read_bytes()!=body:raise ValueError('Changed immutable bytes')
        path.write_bytes(body)
    def append(self,ref,value):
        p=self.root/ref;p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('a') as out:out.write(canonical(value)+'\n')
    def save_checkpoint(self,task,cp):
        cp['task_fingerprint']=digest(canonical(task).encode())
        self.write_bytes('cp/'+digest(task['id'].encode())+'.json',canonical(cp).encode())

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.store=Files(self.root)
        types=[{'name':'Query','fields':[{'name':e+s} for e in accounting.GRAPH_SPECS for s in ('','Connection')]}]
        fields=[{'name':f,'type':{'kind':'SCALAR','name':kind}} for f,kind in [('id','ID'),('account','String'),('timestamp','Int'),('amount','BigInt'),('operation','String')]]
        for e,(name,_,_) in accounting.GRAPH_SPECS.items():
            types.append({'name':name,'fields':fields});types.append({'name':name+'WhereInput','inputFields':[{'name':f} for f in ['id_gt','id_in','account_in','timestamp_gte','timestamp_lt']]})
        schema=self.root/'schema.json';schema.write_text(json.dumps({'data':{'__schema':{'types':types}}}))
        self.config={'data_root':str(self.root),'reference_root':str(self.root),'v2_schema_path':str(schema),
                     'study_start_utc':'2021-09-13T00:00:00Z','study_end_exclusive_utc':'2026-09-13T00:00:00Z','followup_end_exclusive_utc':'2026-09-14T00:00:00Z'}
        self.task=module.global_tasks(self.config,[(10,20)])[0]
        self.con=duckdb.connect();self.con.execute("SET memory_limit='128MB'");self.con.execute('SET threads=1')
    def tearDown(self):self.con.close();self.tmp.cleanup()
    def row(self,id,account=A,amount=None):return {'id':id,'account':account,'timestamp':12,'amount':amount or str(2**255+123),'operation':'fixture'}
    def checkpoint(self,task,groups,complete=True,count=None):
        total=sum(len(group) for group in groups);count=total if count is None else count
        cp={'task_id':task['id'],'status':'pending','cursor':'','rows':0,'pages':[]}
        for rows in groups:
            payload=graphql_payload(task,cp['cursor'],task['page_size']);body=canonical({'data':{'rows':rows,'count':{'totalCount':count}}})
            fp=digest(canonical({'url':task['url'],'method':'POST','payload':payload}).encode())
            env={'url':task['url'],'method':'POST','service':task['service'],'request':payload,'request_fingerprint':fp,
                 'body':body,'body_sha256':digest(body.encode()),'response_bytes':len(body.encode()),'status':200,'success':True,'truncated':False}
            ref='raw/'+fp+'.gz';self.store.write_bytes(ref,gzip.compress(canonical(env).encode(),mtime=0))
            driver.commit_page(self.store,task,cp,rows,ref,rows[-1]['id'] if rows else cp['cursor'])
        cp.update(status='complete' if complete else 'active',count_before=count,count_latest=count,terminal_empty_page=complete,
                  complete_indexed_extraction=complete,chain_completeness_verified=False)
        self.store.save_checkpoint(task,cp);return cp
    def narrow(self,accounts,**changes):
        task=accounting._graph_task(self.config,self.task['entity'],{'account_in':accounts},10,20)
        task.update(changes)
        task['id']='v2:'+task['entity']+':'+module.v2._digest({'where':task['where'],'fields':task['fields'],'url':task['url']})
        return task
    def loaded(self,rows=None):
        rows=[self.row('a'),self.row('b',B)] if rows is None else rows
        cp=self.checkpoint(self.task,[rows,[]]);return module.load_complete_global(self.con,self.root,self.task,cp),cp
    def test_plans_three_shared_queries_per_interval_with_same_fields_and_no_account_filter(self):
        tasks=module.global_tasks(self.config,[(10,20),(20,30)])
        self.assertEqual(len(tasks),6);self.assertEqual({t['entity'] for t in tasks},set(module.ENTITIES))
        for task in tasks:
            original=accounting._graph_task(self.config,task['entity'],{},task['start'],task['end'])
            self.assertEqual(task['fields'],original['fields']);self.assertEqual(task['id'],original['id'])
            self.assertNotIn('account_in',task['where']);self.assertEqual(task['priority'],30)
            self.assertEqual(task['source_module'],module.MODULE)
        self.assertEqual(len({t['id'] for t in tasks}),6)
    def test_complete_global_maps_pending_scopes_without_source_or_metadata_mutation(self):
        handle,cp=self.loaded();task=self.narrow([A]);old=deepcopy(task)
        result=module.account_mapping(self.con,self.root,handle,task)
        self.assertTrue(result['eligible']);self.assertEqual(result['matching_source_rows'],1)
        self.assertEqual(result['verified_prior_rows'],0);self.assertEqual(task,old)
        self.assertTrue(result['requires_durable_mapping_before_queue_skip']);self.assertFalse(result['native_history_complete'])
        raw=json.loads(self.con.execute(f'SELECT source_json FROM "{handle["table"]}" WHERE account=?',[A]).fetchone()[0])
        self.assertEqual(raw['amount'],str(2**255+123))
    def test_exact_account_spelling_and_canonical_cohort_are_separate(self):
        handle,_=self.loaded([self.row('a',A),self.row('b',AA)])
        result=module.account_mapping(self.con,self.root,handle,self.narrow([AA]));self.assertEqual(result['matching_source_rows'],1)
        query=module.cohort_query(handle,[A]);self.assertEqual(len(self.con.execute(query['sql'],query['parameters']).fetchall()),2)
    def test_incomplete_count_changed_or_missing_empty_tail_never_replaces_scope(self):
        for change in ['partial','count','tail','fingerprint']:
            cp=self.checkpoint(self.task,[[self.row('a')],[]])
            if change=='partial':cp['status']='active'
            if change=='count':cp['count_latest']=2
            if change=='tail':cp['terminal_empty_page']=False
            if change=='fingerprint':cp['task_fingerprint']='0'*64
            with self.assertRaises(ValueError,msg=change):module.load_complete_global(self.con,self.root,self.task,cp)
    def test_global_duplicate_ids_across_pages_rejected_by_local_unique_key(self):
        cp=self.checkpoint(self.task,[[self.row('a'),self.row('b')],[self.row('a')],[]])
        with self.assertRaises(Exception):module.load_complete_global(self.con,self.root,self.task,cp)
    def test_scope_and_field_coverage_guards(self):
        handle,_=self.loaded()
        for change in ['extra_filter','field','range','type']:
            task=self.narrow([A])
            if change=='extra_filter':task['where']['market_eq']='x'
            if change=='field':task['fields'].append('unavailableField')
            if change=='range':task['start']=9;task['where']['timestamp_gte']=9
            if change=='type':task['scalar_types']['amount']='String'
            task['id']='v2:'+task['entity']+':'+module.v2._digest({'where':task['where'],'fields':task['fields'],'url':task['url']})
            self.assertFalse(module.eligibility(handle,task)['eligible'],change)
    def test_prior_partial_scope_replays_raw_and_parquet_then_checks_exact_global_rows(self):
        handle,_=self.loaded();task=self.narrow([A]);cp=self.checkpoint(task,[[self.row('a')]],complete=False,count=1)
        result=module.account_mapping(self.con,self.root,handle,task,cp)
        self.assertTrue(result['eligible']);self.assertEqual(result['verified_prior_rows'],1)
        conflict=self.narrow([A,AA]);bad=self.checkpoint(conflict,[[self.row('a',amount='9')]],complete=False,count=1)
        result=module.account_mapping(self.con,self.root,handle,conflict,bad)
        self.assertFalse(result['eligible']);self.assertIn('conflicts',result['reason'])
    def test_completed_larger_global_interval_filters_exact_narrow_time_bounds(self):
        later=self.row('b');later['timestamp']=18
        handle,_=self.loaded([self.row('a'),later])
        task=accounting._graph_task(self.config,self.task['entity'],{'account_in':[A]},10,15)
        mapped=module.account_mapping(self.con,self.root,handle,task)
        self.assertTrue(mapped['eligible']);self.assertEqual(mapped['matching_source_rows'],1)
        rows=self.con.execute(f'SELECT id FROM "{handle["table"]}" WHERE '+mapped['sql_predicate'],mapped['sql_parameters']).fetchall()
        self.assertEqual(rows,[('a',)])

    def test_existing_narrow_count_disagreement_and_failed_scope_stay_uncovered(self):
        handle,_=self.loaded();task=self.narrow([A]);cp=self.checkpoint(task,[],complete=False,count=2)
        self.assertFalse(module.account_mapping(self.con,self.root,handle,task,cp)['eligible'])
        cp['count_before']=1;cp['count_latest']=1;cp['status']='validation_failed'
        self.assertFalse(module.account_mapping(self.con,self.root,handle,task,cp)['eligible'])
    def test_global_parquet_or_original_request_tamper_fails_before_mapping(self):
        cp=self.checkpoint(self.task,[[self.row('a')],[]])
        part=self.root/cp['pages'][0]['parquet_parts'][0]['path'];part.write_bytes(b'corrupt')
        with self.assertRaises(ValueError):module.load_complete_global(self.con,self.root,self.task,cp)
    def test_global_send_does_not_spawn_all_account_receives(self):
        task=module.global_tasks(self.config,[(10,20)])[1];rows=[self.row('a',A),self.row('b',B)]
        self.assertEqual(module.related_tasks(task,rows),[])
        related=module.cohort_related_tasks(task,rows,[A])
        self.assertEqual(len(related),1);self.assertEqual(related[0]['where'],{'id_in':['a']})
    def test_restart_authenticates_same_snapshot_and_generates_same_mapping(self):
        handle,cp=self.loaded();task=self.narrow([A]);first=module.account_mapping(self.con,self.root,handle,task)
        self.con.close();self.con=duckdb.connect();self.con.execute("SET memory_limit='128MB'")
        restarted=module.load_complete_global(self.con,self.root,self.task,cp)
        self.assertEqual(first,module.account_mapping(self.con,self.root,restarted,task))
    def test_valid_empty_global_still_requires_original_empty_response(self):
        cp=self.checkpoint(self.task,[[]]);handle=module.load_complete_global(self.con,self.root,self.task,cp)
        self.assertEqual(handle['rows'],0);self.assertEqual(module.account_mapping(self.con,self.root,handle,self.narrow([A]))['matching_source_rows'],0)

if __name__=='__main__':unittest.main()
