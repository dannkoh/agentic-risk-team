from copy import deepcopy
from pathlib import Path
from contextlib import contextmanager
import gzip,json,sys,tempfile,threading,unittest
from unittest.mock import patch

HERE=Path(__file__).resolve();WORK=HERE.parents[2]
sys.path[:0]=[str(HERE.parents[1]/'scripts'),str(WORK/'agentic-risk-team/scripts'),str(HERE.parent)]
import gmx_local_global_reuse as module
import gmx_local_global_accounting as source
import gmx_local as driver
from gmx_local_store import canonical,digest,read_json
import test_gmx_local_global_accounting as fixtures
from test_gmx_local_global_accounting import A,B,AA

class Tests(unittest.TestCase):
    row=fixtures.Tests.row;checkpoint=fixtures.Tests.checkpoint;narrow=fixtures.Tests.narrow
    def setUp(self):
        fixtures.Tests.setUp(self)
        self.config.update(global_accounting_reuse=True,global_accounting_reuse_memory_bytes=128*1024**2,
                           global_accounting_reuse_spill_bytes=16*1024**2,automatic_account_expansion=False)
        self.store.config=self.config;self.store.offline=True;self.store.state_lock=threading.RLock()
        self.store.checkpoint_path=lambda task:'cp/'+digest(task['id'].encode())+'.json'
        self.store.checkpoint=lambda task:read_json(self.root/self.store.checkpoint_path(task),module._pending(task))
        self.store.save=lambda ref,value:self.store.write_bytes(ref,canonical(value).encode())
        self.store.guard=lambda additional:None
        self.tasks=[];self.states={};self.journal=[]
    def tearDown(self):fixtures.Tests.tearDown(self)
    def prepare(self,rows=None,complete=True):
        cp=self.checkpoint(self.task,[[self.row('a'),self.row('b',B)] if rows is None else rows,[]],complete=complete)
        self.tasks=[self.task];self.states={self.task['id']:cp};return cp
    def add(self,task,cp=None):
        self.tasks.append(task)
        if cp:self.states[task['id']]=cp
    def enqueue(self,task):
        if task['id'] not in {t['id'] for t in self.tasks}:
            self.store.append('tasks.jsonl',task);self.journal.append(deepcopy(task));self.tasks.append(task)
    def coordinator(self):return module.initialize(self.store,self.tasks,self.states)
    def verify(self):return driver.verify(self.store,self.tasks,report_path='verify.json')
    def test_no_global_fast_path_performs_no_connection_or_writes(self):
        with patch.object(module,'connection',side_effect=AssertionError('Opened DuckDB')):
            self.assertIsNone(module.initialize(self.store,[self.narrow([A])],{}))
        self.assertFalse((self.root/'manifests').exists())
    def test_complete_global_suppresses_pending_task_preserving_original_and_offline_verifies(self):
        self.prepare();task=self.narrow([A]);self.add(task);old=deepcopy(task)
        reuse=self.coordinator();result=reuse.refresh(self.tasks,self.states,self.enqueue)
        cp=self.states[task['id']]
        self.assertEqual(result['mapped_tasks'],1);self.assertEqual(cp['status'],'available_evidence_reused')
        self.assertEqual(cp['rows'],0);self.assertEqual(cp['pages'],[]);self.assertEqual(task,old)
        self.assertEqual(cp['coverage']['matching_source_rows'],1);self.assertFalse(reuse.due(self.states))
        checked=self.verify();self.assertEqual(checked['rows'],2);self.assertEqual(checked['pages'],2)
        self.assertEqual(checked['global_accounting_reuse']['reused_account_tasks'],1)
    def test_global_partial_then_completion_triggers_once_without_false_complete(self):
        cp=self.prepare(complete=False);task=self.narrow([A]);self.add(task)
        reuse=self.coordinator();self.assertFalse(reuse.due(self.states))
        self.assertEqual(reuse.refresh(self.tasks,self.states,self.enqueue),{})
        cp.update(status='complete',terminal_empty_page=True)
        self.assertTrue(reuse.due(self.states));reuse.refresh(self.tasks,self.states,self.enqueue)
        self.assertFalse(reuse.due(self.states));self.assertEqual(self.states[task['id']]['status'],'available_evidence_reused')
    def test_declared_complete_missing_terminal_or_changed_count_does_not_suppress(self):
        for change in ('terminal_empty_page','count_latest'):
            cp=self.prepare();task=self.narrow([A]);self.add(task)
            cp[change]=False if change=='terminal_empty_page' else 999
            reuse=self.coordinator();result=reuse.refresh(self.tasks,self.states,self.enqueue)
            self.assertEqual(result['mapped_tasks'],0);self.assertEqual(len(result['global_failures']),1)
            self.assertNotIn(task['id'],self.states);self.assertFalse(reuse.due(self.states))
    def test_partial_narrow_pages_preserved_and_conflicting_rows_remain_eligible(self):
        self.prepare();good=self.narrow([A]);bad=self.narrow([A,AA])
        goodcp=self.checkpoint(good,[[self.row('a')]],complete=False,count=1)
        badcp=self.checkpoint(bad,[[self.row('a',amount='9')]],complete=False,count=1)
        self.add(good,goodcp);self.add(bad,badcp);old=deepcopy(goodcp);badold=deepcopy(badcp)
        result=self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        saved=self.states[good['id']]
        self.assertEqual(saved['pages'],old['pages']);self.assertEqual(saved['rows'],1)
        self.assertEqual(self.states[bad['id']],badold);self.assertEqual(result['mapped_tasks'],1)
        self.assertEqual(result['ineligible_tasks'],1)
        checked=self.verify();self.assertEqual(checked['rows'],4) # original records only; mapping adds none
    def test_mapping_durable_before_terminal_checkpoint_and_crash_replay(self):
        self.prepare();task=self.narrow([A]);self.add(task)
        save=self.store.save_checkpoint
        def crash(t,cp):
            if module.KEY in cp:
                self.assertTrue((self.root/cp[module.KEY]['ref']).exists())
                raise RuntimeError('power loss before terminal CP')
            save(t,cp)
        self.store.save_checkpoint=crash
        with self.assertRaisesRegex(RuntimeError,'power loss'):self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        self.assertNotIn(task['id'],self.states)
        self.store.save_checkpoint=save;self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        self.verify();self.assertEqual(len(list((self.root/'manifests/global-accounting-reuse').glob('mappings-*'))),1)
    def test_restart_reauthenticates_existing_mapping_and_rejects_corrupt_source(self):
        globalcp=self.prepare();task=self.narrow([A]);self.add(task)
        self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        result=self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        self.assertEqual(result['existing_mappings_verified'],1);self.assertEqual(result['mapped_tasks'],0)
        raw=self.root/globalcp['pages'][0]['raw_ref'];raw.write_bytes(b'corrupt')
        with self.assertRaises(ValueError):self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        with self.assertRaises((AssertionError,ValueError)):self.verify()
    def test_followups_are_journalled_before_mapping_and_future_cohort_gets_its_receive(self):
        self.task=source.global_tasks(self.config,[(10,20)])[1];self.prepare()
        first=self.narrow([A]);self.add(first);reuse=self.coordinator()
        save=self.store.save_checkpoint
        def guarded(task,cp):
            if module.KEY in cp:self.assertGreater(len(self.journal),0)
            save(task,cp)
        self.store.save_checkpoint=guarded
        reuse.refresh(self.tasks,self.states,self.enqueue)
        self.assertEqual(len(self.journal),1);self.assertEqual(self.journal[0]['where']['id_in'],['a'])
        future=self.narrow([B]);self.add(future);reuse.register(future)
        self.assertTrue(reuse.due(self.states));reuse.refresh(self.tasks,self.states,self.enqueue)
        self.assertEqual(len(self.journal),2);self.assertEqual(self.journal[1]['where']['id_in'],['b'])
        self.verify();self.assertFalse(reuse.due(self.states))
        missing=[t for t in self.tasks if t['id']!=self.journal[0]['id']]
        with self.assertRaisesRegex(ValueError,'follow-up'):
            module.verify_many(self.store,[(first,self.states[first['id']])],{t['id']:t for t in missing})
    def test_followup_enqueue_failure_never_sets_reused_checkpoint(self):
        self.task=source.global_tasks(self.config,[(10,20)])[1];self.prepare();task=self.narrow([A]);self.add(task)
        def fail(task):raise RuntimeError('journal fsync failed')
        with self.assertRaisesRegex(RuntimeError,'fsync'):self.coordinator().refresh(self.tasks,self.states,fail)
        self.assertNotIn(task['id'],self.states)
    def test_tampered_mapping_version_coverage_and_prior_evidence_fail_offline(self):
        self.prepare();task=self.narrow([A]);self.add(task);self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        original=deepcopy(self.states[task['id']])
        for change in ('version','coverage','rows'):
            cp=deepcopy(original)
            if change=='version':cp[module.KEY]['version']=True
            if change=='coverage':cp['coverage']['matching_source_rows']=900
            if change=='rows':cp['rows']=1
            with self.assertRaises(ValueError,msg=change):module.verify_checkpoint(self.store,task,cp,{t['id']:t for t in self.tasks})
    def test_rehashed_false_mapping_is_not_treated_as_source_evidence(self):
        self.prepare();task=self.narrow([A]);self.add(task);self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        cp=deepcopy(self.states[task['id']]);batch=module._load(self.root,cp[module.KEY])
        batch['mappings'][0]['mapping']['matching_source_rows']=900
        ref=module._immutable(self.store,'mappings',batch)
        cp[module.KEY]={**ref,'index':0,'version':1};cp['coverage']['matching_source_rows']=900
        with self.assertRaisesRegex(ValueError,'mapping changed'):
            module.verify_checkpoint(self.store,task,cp,{t['id']:t for t in self.tasks})

    def test_actual_serial_scheduler_never_dispatches_locally_covered_account_task(self):
        self.prepare();task=self.narrow([A]);self.add(task)
        self.store.service_retry_at={}
        with patch.object(driver,'runner_for',side_effect=AssertionError('Unnecessary source dispatch')),patch.object(driver,'progress',return_value={}):
            pages,chunks=driver.run(self.store,self.tasks)
        self.assertEqual((pages,chunks),(0,0))
        cp=self.store.checkpoint(task)
        self.assertEqual(cp['status'],'available_evidence_reused')
        self.assertEqual(cp['rows'],0)
        self.verify()

    def test_completed_or_failed_account_task_not_rewritten(self):
        self.prepare();first=self.narrow([A]);second=self.narrow([B])
        complete=self.checkpoint(first,[[self.row('a')],[]],count=1)
        failed=module._pending(second);failed['status']='validation_failed'
        self.add(first,complete);self.add(second,failed);old=deepcopy(self.states)
        self.coordinator().refresh(self.tasks,self.states,self.enqueue)
        self.assertEqual(self.states,old)

if __name__=='__main__':unittest.main()
