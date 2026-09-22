from pathlib import Path
import copy,gzip,json,sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_collection_delivery as m

class Tests(unittest.TestCase):
 def task(self,dialect='squid'):
  return {'id':'required-task','protocol':'v2' if dialect=='squid' else 'v1','entity':'positionChanges' if dialect=='squid' else 'vaultLogs','dialect':dialect,'start':10,'end':20}
 def cp(self,t):
  return {'task_id':t['id'],'task_fingerprint':m.sha(m.canonical(t).encode()),'status':'complete','rows':1,'cursor':'a',
   'complete_indexed_extraction':True,'terminal_empty_page':True,'count_before':1,'count_latest':1,
   'pages':[{'cursor_before':'','cursor_after':'a','rows':1},{'cursor_before':'a','cursor_after':'a','rows':0}]}
 def test_indexed_terminal_needs_original_count_empty_tail_and_identity(self):
  t=self.task();cp=self.cp(t);self.assertTrue(m.source_terminal(t,cp)[0])
  for field,value in [('status','deferred'),('count_latest',2),('terminal_empty_page',False),('task_fingerprint','wrong')]:
   bad=copy.deepcopy(cp);bad[field]=value;self.assertFalse(m.source_terminal(t,bad)[0])
  cp['error']='stale old timeout';self.assertTrue(m.source_terminal(t,cp)[0])
  cp['pages'][0]['rows']=True;self.assertFalse(m.source_terminal(t,cp)[0])
 def test_native_contiguous_range_and_end_not_header_response_terminal(self):
  t=self.task('rpc_logs');cp={'task_id':t['id'],'task_fingerprint':m.sha(m.canonical(t).encode()),'status':'complete','rows':3,
   'from_block':100,'next_block':200,'to_block_exclusive':200,'complete_log_range_extraction':True,
   'pages':[{'from_block':100,'to_block_exclusive':150,'rows':1},{'from_block':150,'to_block_exclusive':200,'rows':2}]}
  self.assertTrue(m.source_terminal(t,cp)[0]);cp['pages'][1]['from_block']=151;self.assertFalse(m.source_terminal(t,cp)[0])
  cp['pages'][1]['from_block']=150;cp['status']='available_response_collected';self.assertFalse(m.source_terminal(t,cp)[0])
 def test_missing_inventory_scope_cannot_be_complete(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);t=self.task();p=r/'_control/manifests/gmx-selected-tasks.json';p.parent.mkdir(parents=True);p.write_text(json.dumps([t,{'id':'header','protocol':'chain','entity':'blockHeaders'},{'id':'order','protocol':'v2','entity':'orders'}]))
   cp=r/m.cp_path(t['id']);cp.parent.mkdir(parents=True);cp.write_text(json.dumps(self.cp(t)))
   result,rows=m.selected_snapshot(r)
   self.assertEqual(result['accepted_terminal_tasks'],1);self.assertFalse(result['all_selected_extraction_complete'])
   self.assertEqual(result['selected_tasks'],1);self.assertEqual(result['non_primary_definitions_excluded_from_logical_denominator'],2)
   self.assertEqual(rows[0]['requested_end_exclusive_seconds'],20)
 def test_dependency_partial_line_ignored_and_method_status_separate(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);p=r/'_control/manifests/gmx-required-dependencies.jsonl';p.parent.mkdir(parents=True)
   row={'task_id':'h','task_fingerprint':'fp','reason':'needed_header'};line=(m.canonical(row)+'\n').encode();p.write_bytes(line+b'{"unfinished"')
   q=r/m.cp_path('h');q.parent.mkdir(parents=True);q.write_text(json.dumps({'task_id':'h','task_fingerprint':'fp','status':'available_response_collected'}))
   result=m.dependency_snapshot(r);self.assertEqual(result['admitted_dependencies'],1);self.assertEqual(result['terminal_evidence_checkpoints'],0)
   self.assertEqual(result['terminal_verification_results'],{'task_definition_missing_or_changed':1})
   self.assertEqual(result['journal_prefix_bytes'],len(line));self.assertEqual(result['journal_prefix_sha256'],m.sha(line))
 def test_real_bounded_join_is_preceding_and_keeps_conflicting_versions(self):
  import pyarrow as pa,pyarrow.parquet as pq
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);p=r/'account.parquet';rows=[]
   for payload in ('v1','v2'):
    rows.append({'protocol':'v2','account':'0xabc','asset':'BTC','source_identity':'same','payload_sha256':payload,
     'timestamp_seconds':1631491260,'native_order_available':False,'size_delta_usd_raw':str(2**255),'fee_classification':'informational'})
   pq.write_table(pa.Table.from_pylist(rows),p)
   from gmx_binance_collect import file_sha
   account={'files':[{'path':'account.parquet','sha256':file_sha(p),'bytes':p.stat().st_size,'rows':2,'table':'position_changes','year':'2021','month':'09'}]}
   directory=r/'_control/reports';directory.mkdir(parents=True)
   (directory/'binance-views.sql').write_text("CREATE VIEW candles AS SELECT 'BTCUSDT' symbol,1631491200000::BIGINT open_time_ms,1631491260000::BIGINT completed_at_ms,'1' open_raw,'2' high_raw,'1' low_raw,'2' close_raw,'0' base_volume_raw,'c1' source_id UNION ALL SELECT 'BTCUSDT',1631491260000,1631491320000,'2','9','2','9','0','future'; CREATE VIEW funding AS SELECT 'BTCUSDT' symbol,1631491200000::BIGINT settlement_time_ms,'0' funding_rate_raw,'8' funding_interval_hours_raw;")
   with patch.object(m,'write',side_effect=lambda root,name,body:{'path':name,'sha256':m.sha(body),'bytes':len(body)}):result,outputs=m.examples(r,account)
   self.assertEqual(result['join_rows'],2);self.assertEqual(result['join_missing_candles'],0)
   self.assertTrue(result['binance_prices_are_not_observed_gmx_execution_prices'])
 def test_v1_retained_prefix_and_filtered_suffix_count_once_and_both_required(self):
  from gmx_local_v1_scoped import suffix_task
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();parent=self.task('rpc_logs')
   cp={'task_id':parent['id'],'task_fingerprint':m.sha(m.canonical(parent).encode()),'status':'active','rows':1,
       'from_block':100,'next_block':150,'to_block_exclusive':200,'span':25,
       'pages':[{'from_block':100,'to_block_exclusive':150,'rows':1}]}
   child=suffix_task(parent,cp)
   cc={'task_id':child['id'],'task_fingerprint':m.sha(m.canonical(child).encode()),'status':'complete','rows':2,
       'from_block':150,'next_block':200,'to_block_exclusive':200,'complete_log_range_extraction':True,
       'pages':[{'from_block':150,'to_block_exclusive':200,'rows':2}]}
   record={'original_task_fingerprint':m.sha(m.canonical(parent).encode()),'original_checkpoint_sha256':m.sha(m.canonical(cp).encode()),
       'retained_prefix_from_block':100,'retained_prefix_to_block_exclusive':150,'retained_prefix_pages':1,'retained_prefix_rows':1,
       'remaining_task_id':child['id'],'remaining_from_block':150,'remaining_to_block_exclusive':200}
   items={m.cp_path(parent['id']):cp,m.cp_path(child['id']):cc,'_control/manifests/gmx-selected-tasks.json':[parent,child],
       '_control/manifests/gmx-dispatch-tasks.json':[child],'_control/manifests/v1-position-suffixes.json':{'parents':{parent['id']:record}}}
   for ref,value in items.items():
    p=root/ref;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,indent=2))
   result,rows=m.selected_snapshot(root)
   self.assertEqual(result['selected_tasks'],1);self.assertEqual(result['accepted_terminal_tasks'],1)
   self.assertEqual(rows[0]['source_row_occurrences'],3);self.assertEqual(rows[0]['original_source_status'],'active')
   self.assertFalse(result['v1_composite_intervals'][0]['full_original_all_event_query_complete'])
   cc['status']='deferred';(root/m.cp_path(child['id'])).write_text(json.dumps(cc))
   self.assertEqual(m.selected_snapshot(root)[0]['accepted_terminal_tasks'],0)
   cp['rows']=2;(root/m.cp_path(parent['id'])).write_text(json.dumps(cp))
   with self.assertRaisesRegex(ValueError,'frozen suffix plan'):m.selected_snapshot(root)
 def test_blanket_order_admissions_are_retired_without_claiming_downloaded(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();p=root/'_control/manifests/gmx-required-dependencies.jsonl';p.parent.mkdir(parents=True)
   p.write_text(m.canonical({'task_id':'order','task_fingerprint':'fp','reason':'executed_change_order_link'})+'\n')
   r=m.dependency_snapshot(root)
   self.assertEqual(r['admitted_dependencies'],0);self.assertEqual(r['blanket_order_links_deferred_by_revised_scope'],1)
   self.assertEqual(r['deferred_order_link_source_statuses_preserved'],{'absent':1})
 def test_relationship_families_group_before_join_preserving_versions_nulls_and_multimatches(self):
  import pyarrow as pa,pyarrow.parquet as pq
  from gmx_binance_collect import file_sha
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();files=[]
   groups={'position_changes':[('p','v1','key'),('p','v2','key'),('p-null','v1',None)],
       'trade_actions':[('a1','v1','key'),('a2','v1','key')],
       'orders':[('o1','v1','key'),('o1','v2','key')],
       'position_fees':[('info','v1','key'),('collected','v1','key'),('credit','v1','key')]}
   for table,items in groups.items():
    p=root/(table+'.parquet');rows=[{'source_namespace':'indexer','source_identity':sid,'payload_sha256':version,'order_key':key,'account':'a'} for sid,version,key in items]
    pq.write_table(pa.Table.from_pylist(rows),p);files.append({'path':p.name,'table':table,'protocol':'v2','rows':len(rows),'bytes':p.stat().st_size,'sha256':file_sha(p)})
   with patch.object(m,'write',side_effect=lambda root,name,body:{'path':name,'sha256':m.sha(body),'bytes':len(body)}):r,_=m.relationships(root,{'files':files})
   self.assertEqual(r['position_source_value_versions_before'],3);self.assertEqual(r['rows_after_grouped_left_join'],3)
   self.assertEqual(r['null_order_keys'],1);self.assertEqual(r['position_source_identities'],2)
   self.assertEqual(r['families']['position_fees']['position_versions_with_multiple_matching_source_identities'],2)
   self.assertEqual(r['families']['orders']['position_versions_with_multiple_matching_source_identities'],0)
   self.assertEqual(r['families']['orders']['position_versions_with_multiple_matching_value_versions'],2)
   self.assertTrue(r['no_amounts_summed'])
 def test_terminal_header_authenticates_raw_membership_not_status_alone(self):
  from test_gmx_local_header_reuse import make_store,make_task,commit_headers
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();store=make_store(root);task=make_task([1,2]);cp,_,raw=commit_headers(store,task)
   selected=root/'_control/manifests/gmx-selected-tasks.json';selected.parent.mkdir(parents=True)
   selected.write_text(m.canonical([task]));journal=selected.with_name('gmx-required-dependencies.jsonl')
   journal.write_text(m.canonical({'task_id':task['id'],'task_fingerprint':m.sha(m.canonical(task).encode()),'reason':'position_event_timestamp'})+'\n')
   self.assertEqual(m.dependency_snapshot(root)['terminal_evidence_checkpoints'],1)
   (root/raw).write_bytes(b'changed raw')
   r=m.dependency_snapshot(root);self.assertEqual(r['terminal_evidence_checkpoints'],0)
   self.assertTrue(any(k.startswith('terminal_header_evidence_invalid:') for k in r['terminal_verification_results']))
 def test_terminal_connection_replays_last_ids_original_count_and_false_hasnext(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();t=self.task();cp=self.cp(t);cp['pages']=cp['pages'][:1];cp.pop('terminal_empty_page');cp['terminal_connection']=True
   def save(name,response):
    body=m.canonical(response);raw=gzip.compress(m.canonical({'success':True,'status':200,'body':body,'body_sha256':m.sha(body.encode())}).encode())
    (root/name).write_bytes(raw);return {'raw_ref':name,'raw_sha256':m.sha(raw)}
   cp['pages'][0].update(save('last.gz',{'data':{'rows':[{'id':'a'}]}}))
   response={'data':{'page':{'edges':[{'node':{'id':'a'},'cursor':'c'}],'pageInfo':{'hasNextPage':False,'endCursor':'c'},'totalCount':1},'count':{'totalCount':1}}}
   cp['terminal_witness']={**save('witness.gz',response),'revalidated_page':0}
   self.assertTrue(m.source_terminal(t,cp,root)[0])
   response['data']['page']['edges'][0]['node']['id']='different';cp['terminal_witness'].update(save('witness.gz',response))
   self.assertFalse(m.source_terminal(t,cp,root)[0])
   response['data']['page']['edges'][0]['node']['id']='a';response['data']['count']['totalCount']=2;cp['terminal_witness'].update(save('witness.gz',response))
   self.assertFalse(m.source_terminal(t,cp,root)[0])
 def test_pending_admitted_header_blocks_core_but_untimed_ancillary_does_not(self):
  selected={'all_selected_extraction_complete':True,'accepted_terminal_tasks':4699,'selected_tasks':4699,'status_counts':{'complete':4699}}
  account={'generation':'fixture','canonical_source_records':1,'monthly_coverage':[{'record_type':'orders','records':1,'timestamp_known':0,'native_order_available':0}]}
  baseline={'all_required_source_intervals_collected':True,'all_candle_minutes_present':True,'groups':[]}
  integrity={'complete_source_scopes':272,'required_source_scopes':272,'funding_potential_missing_event_intervals':0}
  def fixture_read(root,ref,*args,**kwargs):
   value=baseline if ref.endswith('binance-progress.json') else integrity if ref.endswith('binance-integrity.json') else None
   return value,None
  with tempfile.TemporaryDirectory() as d,patch.object(m,'selected_snapshot',return_value=(selected,[])),patch.object(m,'account_manifest',return_value=(account,{})),patch.object(m,'read',side_effect=fixture_read),patch.object(m,'write',side_effect=lambda root,name,body:{'path':name,'bytes':len(body),'sha256':m.sha(body)}),patch.object(m,'examples',return_value=({'status':'bounded_account_and_market_examples_executed'},[])),patch.object(m,'relationships',return_value=({},[])):
   for terminal,expected in [(0,False),(1,True)]:
    with patch.object(m,'dependency_snapshot',return_value={'admitted_dependencies':1,'terminal_evidence_checkpoints':terminal,'status_counts':{'pending':1-terminal}}):
     result=m.assemble(Path(d));self.assertEqual(result['source_acquisition_complete'],expected)
     self.assertEqual(result['account_preparation']['timestamp_unknown_records'],1)
     self.assertEqual(result['account_preparation']['activity_timestamp_unknown_records'],0)
     self.assertTrue(result['preparation_verified'])
if __name__=='__main__':unittest.main()
