from copy import deepcopy
from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_local_queue import WorkQueue,delivery_core,delivery_priority

def task(id,*,protocol='v2',entity='positionChanges',scope='decision_market_study',service='rpc',priority=30,**kw):
    return dict(id=id,protocol=protocol,entity=entity,scope=scope,service=service,priority=priority,**kw)

class Tests(unittest.TestCase):
    def test_core_before_enrichment_with_real_dispatch_fairness_and_immutable_tasks(self):
        core=[task('core'+str(i)) for i in range(6)]
        enrichment=[task('header',protocol='chain',entity='blockHeaders',scope='headers',priority=15,dialect='rpc_headers'),
                    task('receipt',protocol='shared',entity='transactionEvidence',scope='receipt',priority=14,dialect='rpc_transactions')]
        tasks=enrichment+core;old=deepcopy(tasks);queue=WorkQueue(tasks,delivery_core_first=True)
        order=[queue.popleft()['id'] for _ in range(8)]
        self.assertEqual(order[:3],['core0','core1','header'])
        self.assertEqual(order[3:6],['core2','core3','receipt'])
        self.assertEqual(tasks,old)
    def test_core_classification_includes_requested_inputs_not_account_histories(self):
        core=[task('vault',protocol='v1',entity='vaultLogs',scope='study'),
              task('legacy',protocol='v1',entity='fastPrices',scope='study',asset='BTC'),
              task('shared',scope='shared_historical_rate_or_oi_snapshots'),
              task('global',scope='global_accounting_history',source_module='gmx_local_global_accounting'),
              task('rules',scope='candidate',source_module='gmx_local_indexed_rules'),
              task('oracle',scope='candidate',source_module='gmx_local_oracles')]
        self.assertTrue(all(delivery_core(t) for t in core))
        self.assertFalse(delivery_core(task('cohort',scope='cohort_full_history_study',priority=15)))
        self.assertFalse(delivery_core(task('otherasset',protocol='v1',entity='fastPrices',scope='study',asset='DOGE')))
    def test_default_order_and_priorities_remain_unchanged(self):
        header=task('header',protocol='chain',entity='blockHeaders',scope='headers',priority=15,dialect='rpc_headers')
        primary=task('core',priority=30)
        self.assertEqual(WorkQueue([primary,header]).popleft()['id'],'header')
        self.assertEqual(delivery_priority(primary),30)
        self.assertEqual(delivery_priority(primary,True),12)
    def test_completed_or_deferred_skips_do_not_consume_core_allowance(self):
        values=[task('old'+str(i)) for i in range(50)]+[task('core'+str(i)) for i in range(3)]+[task('enrich',scope='cohort',priority=15)]
        queue=WorkQueue(values,delivery_core_first=True)
        def eligible(t):return not t['id'].startswith('old')
        first=queue.popleft(eligible=eligible,count_dispatch=False)
        self.assertEqual(queue.representative_batches,{})
        queue.mark_dispatched(first);second=queue.popleft(eligible=eligible)
        third=queue.popleft(eligible=eligible)
        self.assertTrue(first['id'].startswith('core'));self.assertTrue(second['id'].startswith('core'))
        self.assertEqual(third['id'],'enrich')
    def test_cooldown_exclusion_does_not_block_another_service_or_count_dispatch(self):
        queue=WorkQueue([task('core'),task('other',service='other',scope='cohort',priority=15)],delivery_core_first=True)
        picked=queue.popleft({'rpc'},count_dispatch=False)
        self.assertEqual(picked['id'],'other');self.assertEqual(queue.representative_batches,{})
        self.assertEqual(queue.popleft()['id'],'core')
    def test_urgent_tasks_remain_urgent_and_invalid_config_rejected(self):
        urgent=task('bootstrap',scope='reference',priority=1)
        self.assertEqual(WorkQueue([task('core'),urgent],delivery_core_first=True).popleft()['id'],'bootstrap')
        with self.assertRaises(ValueError):WorkQueue([],delivery_core_first='true')
    def test_enrichment_still_runs_when_core_is_absent_or_exhausted(self):
        values=[task('enrich'+str(i),scope='cohort',priority=15) for i in range(3)]
        queue=WorkQueue(values,delivery_core_first=True)
        self.assertEqual([queue.popleft()['id'] for _ in values],[t['id'] for t in values])

if __name__=='__main__':unittest.main()
