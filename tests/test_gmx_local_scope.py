from copy import deepcopy
from pathlib import Path
import sys,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
REPO=ROOT.parents[1]/'agentic-risk-team'
sys.path[:0]=[str(ROOT),str(REPO/'scripts')]
import gmx_local_scope as scope
import gmx_local_v1 as v1
import gmx_local_v2 as v2

BTC='0x'+'1'*40;ETH='0x'+'2'*40;OTHER='0x'+'3'*40
class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.config={'collection_scope':scope.SCOPE,'study_start_utc':'2021-09-13T00:00:00Z',
            'study_end_exclusive_utc':'2026-09-13T00:00:00Z','followup_end_exclusive_utc':'2026-09-14T00:00:00Z'}
        self.policy=scope.Policy(self.config,{BTC:'BTC',ETH:'ETH',OTHER:'SOL'})
        self.task={'id':'primary','protocol':'v2','entity':'positionChanges','url':v2.ENDPOINT,'service':v2.SERVICE,
            'dialect':'squid','root_field':'positionChanges','count_field':'positionChangesConnection','order_by':'id_ASC',
            'time_field':'timestamp','start':10,'end':20,'where':{'timestamp_gte':10,'timestamp_lt':20,'market_in':[BTC]}}
    def test_disabled_configuration_keeps_original_behavior_and_input_unchanged(self):
        old=dict(self.config,collection_scope=None,automatic_account_expansion=True)
        self.assertEqual(scope.runtime_config(old),old)
        self.assertTrue(scope.Policy(old,{}).eligible({'id':'anything'}))
    def test_revised_runtime_disables_old_expansion_without_mutating_config(self):
        config=dict(self.config,**{name:True for name in scope.STOP_FLAGS});before=deepcopy(config)
        revised=scope.runtime_config(config)
        self.assertTrue(all(revised[name]is False for name in scope.STOP_FLAGS));self.assertEqual(config,before)
    def test_direct_activity_uses_actual_market_predicate_not_asset_label(self):
        self.assertTrue(self.policy.eligible(self.task))
        for change in ({'where':{'account_in':['x'],'timestamp_gte':10,'timestamp_lt':20}},
            {'where':{'market_in':[OTHER],'timestamp_gte':10,'timestamp_lt':20},'asset':'BTC'},
            {'where':{'market_in':[BTC,OTHER],'timestamp_gte':10,'timestamp_lt':20}},
            {'source_module':'gmx_local_global_accounting'}, {'end':20.1}, {'chain_id':True}):
            self.assertFalse(self.policy.eligible(dict(self.task,**change)),change)
        action=dict(self.task,entity='tradeActions',root_field='tradeActions',count_field='tradeActionsConnection',
            where={'marketAddress_in':[ETH],'timestamp_gte':10,'timestamp_lt':20})
        self.assertTrue(self.policy.eligible(action))
    def test_shared_vault_scope_including_prehistory_kept_but_router_not(self):
        task=v1.chain_tasks(self.config)[0];self.assertEqual(task['from_block'],0)
        self.assertTrue(self.policy.eligible(task))
        for change in ({'address':OTHER},{'entity':'orderBookLogs'},{'source_module':'gmx_local_v1_history'}):
            self.assertFalse(self.policy.eligible(dict(task,**change)))
    def test_legacy_prices_rates_claims_and_unadmitted_enrichment_deferred(self):
        for entity in ('chainlinkPrices','prices','fundingRateSnapshots','claimActions','configWrites','marketAccountingUpdates',
            'blockHeaders','orders','transactionReceipts','positionFeesEntities'):
            self.assertFalse(self.policy.eligible(dict(self.task,entity=entity)))
    def test_projection_checks_excluded_duplicates_and_last_task_definition(self):
        bad={'id':'old','protocol':'v2','entity':'claimActions','where':{'account_in':['a']}}
        last=dict(self.task,priority=999);records=[]
        selected,result=scope.project_tasks(iter([self.task,bad,last,dict(bad)]),self.policy,records.append)
        self.assertEqual(selected,[last]);self.assertEqual(result['duplicate_definitions_checked'],2)
        self.assertEqual(records[0]['scope_disposition'],scope.DEFERRED)
        self.assertEqual(records[0]['prior_status'],'not_loaded');self.assertFalse(records[0]['source_completion_claim'])
        changed=dict(bad,where={'account_in':['b']})
        with self.assertRaisesRegex(ValueError,'collision'):scope.project_tasks(iter([bad,changed]),self.policy,lambda _:None)
    def test_catalogue_preserves_completed_source_status(self):
        records=[];excluded={'id':'complete-old','entity':'claimActions'}
        _,result=scope.project_tasks([excluded],self.policy,records.append,lambda _: 'complete')
        self.assertEqual(records[0]['prior_status'],'complete');self.assertTrue(records[0]['checkpoint_unchanged'])
        self.assertFalse(result['original_inventory_and_checkpoints_changed'])
    def test_checkpoint_transition_preserves_all_pages_and_never_upgrades_completion(self):
        cp={'task_id':self.task['id'],'task_fingerprint':scope.fingerprint(self.task),'status':'active','rows':2,
            'pages':[{'raw_ref':'raw/one.gz'}],'cursor':'x','next_block':123,'error':'retained'}
        old=deepcopy(cp);new=scope.checkpoint_transition(self.task,cp,'excluded','2026-09-15T00:00:00Z')
        self.assertEqual(cp,old);self.assertEqual(new['pages'],old['pages']);self.assertEqual(new['rows'],2)
        self.assertEqual(new['status'],scope.DEFERRED);self.assertEqual(new['revised_scope']['prior_status'],'active')
        self.assertEqual(scope.checkpoint_transition(self.task,new,'different','later'),new)
        for status in scope.TERMINAL:
            complete=dict(cp,status=status)
            self.assertEqual(scope.checkpoint_transition(self.task,complete,'excluded','now'),complete)
    def test_execution_selection_does_not_spawn_for_cancelled_or_unrelated_markets(self):
        task=dict(self.task,entity='tradeActions',root_field='tradeActions',count_field='tradeActionsConnection',
            where={'marketAddress_in':[BTC],'timestamp_gte':10,'timestamp_lt':20})
        rows=[{'marketAddress':BTC,'timestamp':12,'eventName':name} for name in ('OrderExecuted','OrderCreated','OrderCancelled')]
        rows+=[{'marketAddress':OTHER,'timestamp':12,'eventName':'OrderExecuted'}]
        self.assertEqual(scope.select_execution_rows(self.policy,task,rows),rows[:1])
        self.assertEqual(len(rows),4)
    def child(self):
        return {'id':'order-child','protocol':'v2','entity':'orders','dialect':'squid','url':v2.ENDPOINT,
            'root_field':'orders','count_field':'ordersConnection','order_by':'id_ASC','start':None,'end':None,'where':{'id_in':['k']}}
    def test_source_admission_is_durable_external_and_fingerprint_bound(self):
        child=self.child();rows=[{'market':BTC,'timestamp':12,'orderKey':'k'}]
        with patch.object(v2,'related_tasks',return_value=[child,{'entity':'positionFeesEntities'}]):
            self.assertEqual(scope.source_dependencies(self.policy,self.task,rows),[])
            proof=scope.dependency_admission(self.policy,self.task,child,'raw/page.gz','a'*64,
                reason='executed_change_order_link',rows=rows)
        self.assertFalse(self.policy.eligible(child));self.policy.register(proof);self.assertFalse(self.policy.eligible(child))
        self.assertIn('optional_order_snapshots',self.policy.reason(child))
        self.assertFalse(self.policy.eligible(dict(child,priority=50)))
        with self.assertRaises(ValueError):scope.dependency_admission(self.policy,self.task,child,'raw/page.gz','a'*64,reason='executed_change_order_link')
    def test_header_selection_retains_key_only_updates_without_all_pool_headers(self):
        task=v1.chain_tasks(self.config)[0]
        rows=[{'i':i} for i in range(4)]
        decoded=[{'event_name':'IncreasePosition','decision_asset':'BTC','indexToken':'btc'},
            {'event_name':'IncreasePosition','decision_asset':'SOL','indexToken':'sol'},
            {'event_name':'UpdatePosition'}, {'event_name':'UpdateFundingRate'}]
        for row in decoded:row['abi_status']='matched-retained-historical-signature'
        with patch('gmx_local_v1_scoped.normalize_log',side_effect=decoded),patch('gmx_local_headers.related_tasks',return_value=[]) as planner:
            self.assertEqual(scope.source_dependencies(self.policy,task,rows),[])
            self.assertEqual(planner.call_args.args[1],[rows[0],rows[2]])
    def test_retained_alternate_update_has_required_timestamp_dependency(self):
        from gmx_local_v1_scoped import UPDATE_POSITION_WITH_MARK_TOPIC
        task=v1.chain_tasks(self.config)[0]
        row={'address':v1.VAULT,'transactionHash':'0x'+'1'*64,'blockHash':'0x'+'2'*64,
            'blockNumber':'0x64','transactionIndex':'0x2','logIndex':'0x3','removed':False,
            'topics':[UPDATE_POSITION_WITH_MARK_TOPIC],'data':'0x'+'0'*512}
        children=scope.source_dependencies(self.policy,task,[row])
        self.assertEqual(len(children),1)
        self.assertEqual(children[0]['blocks'],[{'number':100,'hash':'0x'+'2'*64}])
        proof=scope.dependency_admission(self.policy,task,children[0],'raw/page.gz','a'*64,
            reason='position_event_timestamp',rows=[row])
        self.assertEqual(proof['reason'],'position_event_timestamp')
    def test_missing_ordering_provenance_cannot_admit_receipt(self):
        task={'id':'r','source_module':'gmx_local_transactions','dialect':'rpc_transactions','transaction_hashes':['0x'+'a'*64]}
        with self.assertRaises(ValueError):scope.dependency_admission(self.policy,self.task,task,'raw/a.gz','a'*64,reason='meaningful_ordering_gap')
        proof=scope.dependency_admission(self.policy,self.task,task,'raw/a.gz','a'*64,reason='meaningful_ordering_gap',gap_id='tie:position:1')
        self.assertEqual(proof['ordering_gap_id'],'tie:position:1')

if __name__=='__main__':unittest.main()
