import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import pyarrow as pa
import pyarrow.parquet as pq
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_collection_prepare as m

BTC='0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f';ETH='0x82af49447d8a07e3bd95bd0d56f35241523fbab1'
ACCOUNT='0x'+'1'*40;MARKET='0x'+'2'*40;TX='0x'+'3'*64;BLOCK='0x'+'4'*64
CONFIG={'minimum_free_bytes':0,'reserve_disk_fraction':0}

class PreparationTests(unittest.TestCase):
 def fixture(self,root):
  files=[]
  def part(entity,protocol,rows,label):
   path=f'old/{label}.parquet';p=root/path;p.parent.mkdir(exist_ok=True)
   pq.write_table(pa.Table.from_pylist(rows),p,compression='zstd')
   files.append({'path':path,'sha256':m.file_sha(p),'rows':len(rows),'bytes':p.stat().st_size,
    'protocol':protocol,'entity':entity,'table':m.ENTITIES[(protocol,entity)],
    'raw_ref':f'raw/{protocol}/{entity}/year=2021/month=10/{label}.gz','raw_sha256':'a'*64,
    'task_id':label,'source_url':'https://example.test/indexer','query_status_at_snapshot':'active',
    'schema':[(f.name,str(f.type)) for f in pq.ParquetFile(p).schema_arrow]})
  native={'account':ACCOUNT,'indexToken':BTC,'collateralToken':ETH,'isLong':False,'key':'key1',
    'transactionHash':TX,'blockHash':BLOCK,'blockNumber':123,'transactionIndex':0,'logIndex':1,
    'event_name':'IncreasePosition','sizeDelta':str(2**255),'fee':'0','timestamp':None,'data_raw':'0x00','topics_raw':'[]'}
  other={**native,'logIndex':2,'event_name':'UpdatePosition','account':None,'indexToken':None,'collateralToken':None,'isLong':None,'sizeDelta':None,'size':'77'}
  fee={**native,'logIndex':0,'event_name':'CollectMarginFees','account':None,'indexToken':None,'key':None,'fee':None,'feeUsd':'9','feeTokens':'2'}
  part('vaultLogs','v1',[native,other,fee],'vault-a');part('vaultLogs','v1',[native,other,fee],'vault-b')
  part('positionRouterLogs','v1',[{**native,'logIndex':5,'event_name':'CreateIncreasePosition','request_identity':'v1:contract:increase:account:7','path':'[\"token\"]'}],'request')
  part('blockHeaders','chain',[{'block_number':'123','block_hash':BLOCK,'timestamp':1633046420,'header_matches_event_block_hash':True}],'header')
  change={'id':'change1','account':ACCOUNT,'market':MARKET,'positionKey':'pos1','orderKey':'ord1','type':'increase',
   'sizeDeltaUsd':str(2**256-1),'sizeInUsd':'55','timestamp':1633046440,'block':124,'feesAmount':'0','isLong':True}
  part('positionChanges','v2',[change,{**change,'id':'change2','orderKey':'ord2','sizeInUsd':'0','type':'decrease'}],'changes')
  part('positionChanges','v2',[{**change,'sizeInUsd':'56'}],'changed-version')
  part('orders','v2',[{'id':'ord1','account':ACCOUNT,'marketAddress':MARKET,'status':'Executed','order_key':'ord1','executionFee':'123','timestamp':None}],'orders')
  part('positionFeesEntities','v2',[{'id':'fee1','trader':ACCOUNT,'marketAddress':MARKET,'eventName':'PositionFeesInfo','positionFeeAmount':'0'},
      {'id':'fee2','trader':ACCOUNT,'marketAddress':MARKET,'eventName':'PositionFeesCollected','positionFeeAmount':'123'}],'fees')
  part('claimActions','v2',[{'id':'claim1','account':ACCOUNT,'eventName':'ClaimFunding','timestamp':1633046450,
     'marketAddresses':json.dumps([MARKET]),'amounts':'["9"]'}],'claims')
  cat={'files':files,'market_mapping':[{'id':MARKET,'asset':'BTC'}],'mapping_sources':{},'cutoff_utc':'2026-09-15T00:00:00Z','checkpoints':[]}
  ref='_control/manifests/test-catalogue.json.gz';p=root/ref;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(gzip.compress(m.canonical(cat).encode()))
  return cat,ref
 def run_fixture(self,root):
  cat,ref=self.fixture(root);return m.prepare_catalogue(root,CONFIG,cat,ref)
 def records(self,root,result,table):
  return [row for f in result['files'] if f['table']==table for row in pq.ParquetFile(root/f['path']).read().to_pylist()]
 def test_native_dedup_key_mapping_null_time_and_integer_exactness(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);r=self.run_fixture(root);rows=self.records(root,r,'vault_events')
   self.assertEqual(len(rows),3)
   state=next(x for x in rows if x['event_name']=='UpdatePosition')
   self.assertEqual((state['account'],state['asset'],state['is_long']),(ACCOUNT,'BTC',False))
   self.assertEqual(state['timestamp_seconds'],1633046420)
   fee=next(x for x in rows if x['event_name']=='CollectMarginFees')
   self.assertIsNone(fee['account']);self.assertEqual(fee['asset_scope'],'same_transaction_fee_context_unallocated')
   self.assertEqual(fee['fee_classification'],'collected')
   action=next(x for x in rows if x['event_name']=='IncreasePosition');self.assertEqual(action['size_delta_usd_raw'],str(2**255))
   request=self.records(root,r,'request_events')[0];self.assertIsNone(request['order_key']);self.assertEqual(request['request_identity'],'v1:contract:increase:account:7')
   orders=self.records(root,r,'orders');self.assertIsNone(orders[0]['timestamp_seconds']);self.assertFalse(orders[0]['native_order_available'])
   self.assertIsNone(orders[0]['carry_in_state'])
 def test_versions_zero_missing_and_no_closed_winner_selection(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);r=self.run_fixture(root);rows=self.records(root,r,'position_changes')
   self.assertEqual(len(rows),3);self.assertEqual(r['conflicting_source_identities'],1)
   self.assertEqual({x['source_size_usd_raw'] for x in rows},{'0','55','56'})
   self.assertTrue(all(x['size_delta_usd_raw']==str(2**256-1) for x in rows))
   fees=self.records(root,r,'observed_fees/position_fees');self.assertEqual({x['fee_classification'] for x in fees},{'collected','informational'})
   info=next(x for x in fees if x['fee_classification']=='informational');self.assertEqual(json.loads(info['fee_fields_json'])['positionFeeAmount'],'0')
   self.assertEqual(len(self.records(root,r,'claims')),1)
 def test_replay_generation_is_identical_and_detects_corrupt_publication(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cat,ref=self.fixture(root);a=m.prepare_catalogue(root,CONFIG,cat,ref);b=m.prepare_catalogue(root,CONFIG,cat,ref)
   self.assertEqual(a,b)
   p=root/a['files'][0]['path'];p.write_bytes(b'bad')
   with self.assertRaisesRegex(ValueError,'Prior output'):m.prepare_catalogue(root,CONFIG,cat,ref)
 def test_rebuild_separate_destination_same_logical_values(self):
  with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory() as b:
   ra,rb=Path(a),Path(b);x=self.run_fixture(ra);y=self.run_fixture(rb)
   self.assertEqual([(f['table'],f['sha256'],f['rows']) for f in x['files']],[(f['table'],f['sha256'],f['rows']) for f in y['files']])
 def test_legacy_epoch_archive_bucket_is_unknown_event_time(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cat,ref=self.fixture(root)
   cat['files']=[f for f in cat['files'] if f['table']!='headers']
   for f in cat['files']:
    if f['protocol']=='v1':f['raw_ref']=f['raw_ref'].replace('year=2021/month=10','year=1970/month=01')
   r=m.prepare_catalogue(root,CONFIG,cat,ref)
   rows=self.records(root,r,'vault_events')
   self.assertTrue(rows)
   self.assertTrue(all(x['timestamp_seconds'] is None and x['partition_year']=='unknown' and x['partition_month']=='unknown' for x in rows))
 def test_claim_arrays_do_not_multiply_rows_or_inherit_unrelated_transaction_asset(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cat,ref=self.fixture(root);eth_market='0x'+'8'*40
   cat['market_mapping'].append({'id':eth_market,'asset':'ETH'})
   f=next(x for x in cat['files'] if x['entity']=='orders');p=root/f['path']
   orders=pq.ParquetFile(p).read().to_pylist();orders[0].update(marketAddress=eth_market,transactionHash=TX)
   pq.write_table(pa.Table.from_pylist(orders),p);f['sha256']=m.file_sha(p);f['schema']=[(x.name,str(x.type)) for x in pq.ParquetFile(p).schema_arrow]
   f=next(x for x in cat['files'] if x['entity']=='claimActions');p=root/f['path']
   rows=pq.ParquetFile(p).read().to_pylist();rows[0]['marketAddresses']=json.dumps([MARKET,MARKET,'0x'+'9'*40]);rows[0]['transactionHash']=TX
   rows.append({**rows[0],'id':'claim2','marketAddresses':json.dumps([MARKET,eth_market,MARKET,'0x'+'9'*40])})
   pq.write_table(pa.Table.from_pylist(rows),p);f['sha256']=m.file_sha(p);f['rows']=2;f['schema']=[(x.name,str(x.type)) for x in pq.ParquetFile(p).schema_arrow]
   r=m.prepare_catalogue(root,CONFIG,cat,ref);claims=self.records(root,r,'claims')
   self.assertEqual(len(claims),2)
   self.assertEqual({x['source_entity_id']:x['asset'] for x in claims},{'claim1':'BTC','claim2':'BTC|ETH'})
 def test_actual_mapping_changes_generation(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cat,ref=self.fixture(root);a=m.prepare_catalogue(root,CONFIG,cat,ref)
   cat['market_mapping'][0]['asset']='ETH';b=m.prepare_catalogue(root,CONFIG,cat,ref)
   self.assertNotEqual(a['generation'],b['generation'])
   self.assertEqual({x['asset'] for x in self.records(root,b,'position_changes')},{'ETH'})
 def test_stage_rejects_tampered_database_and_foreign_catalogue(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cat,ref=self.fixture(root);d=root/'_control/work/stage';d.mkdir(parents=True);db=d/'working.duckdb';db.write_bytes(b'fixture')
   stage={'producer_implementation_sha256':m.MAPPED_STAGE_COMPATIBLE_PRODUCER,'stage':'mapped','directory':'_control/work/stage','catalogue_sha256':m.file_sha(root/ref),'database_sha256':m.file_sha(db)}
   s=root/'_control/stage.json';s.write_text(json.dumps(stage));self.assertEqual(m.validate_stage(root,ref,'_control/stage.json'),stage)
   with self.assertRaisesRegex(ValueError,'In-memory catalogue'):m.validate_stage(root,ref,'_control/stage.json',{**cat,'market_mapping':[]})
   wal=d/'working.duckdb.wal';wal.write_bytes(b'unpinned delta')
   with self.assertRaisesRegex(ValueError,'WAL'):m.validate_stage(root,ref,'_control/stage.json')
   wal.unlink()
   db.write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'database checksum'):m.validate_stage(root,ref,'_control/stage.json')
   stage['catalogue_sha256']='0'*64;s.write_text(json.dumps(stage))
   with self.assertRaisesRegex(ValueError,'catalogue'):m.validate_stage(root,ref,'_control/stage.json')
 def test_resume_with_persisted_macro_rebuilds_identical_outputs(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cat,ref=self.fixture(root);first=m.prepare_catalogue(root,CONFIG,cat,ref)
   directory='_control/work/account-'+first['generation'];db=root/directory/'working.duckdb'
   stage={'stage':'mapped','directory':directory,'source_generation':first['generation'],
    'producer_implementation_sha256':m.MAPPED_STAGE_COMPATIBLE_FINAL_PRODUCER,
    'catalogue_sha256':m.file_sha(root/ref),'database_sha256':m.file_sha(db)}
   stage_ref=directory+'/mapped-stage.json';(root/stage_ref).write_text(json.dumps(stage))
   with mock.patch.object(m,'VERSION',m.VERSION+1):
    resumed=m.prepare_catalogue(root,CONFIG,cat,ref,resume_stage=stage_ref)
   self.assertEqual([(f['table'],f['sha256'],f['rows']) for f in first['files']],
                    [(f['table'],f['sha256'],f['rows']) for f in resumed['files']])
   self.assertEqual(first['canonical_source_records'],resumed['canonical_source_records'])
 def test_bad_native_identity_rejected(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);cat,ref=self.fixture(root);f=cat['files'][0];p=root/f['path'];rows=pq.read_table(p).to_pylist();rows[0]['logIndex']=None;pq.write_table(pa.Table.from_pylist(rows),p)
   f['sha256']=m.file_sha(p)
   with self.assertRaisesRegex(ValueError,'Native identity'):m.prepare_catalogue(root,CONFIG,cat,ref)
 def test_raw_rejection_does_not_turn_error_into_missing_activity(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'raw.gz';body=json.dumps({'jsonrpc':'2.0','id':1,'error':{'code':-32000,'message':'missing trie node'}})
   env={'success':True,'body':body,'body_sha256':m.sha(body.encode()),'truncated':False}
   p.write_bytes(gzip.compress(json.dumps(env).encode()))
   with self.assertRaisesRegex(ValueError,'source error'):m.validate_raw(p,m.file_sha(p))
 def test_fee_categories_no_cash_upgrade(self):
  self.assertEqual(m.classify('PositionFeesInfo','position_fees'),'informational')
  self.assertEqual(m.classify('ExecutionFeeRefund','native_events'),'credit')
  self.assertEqual(m.classify('ClaimFunding','claims'),'claim')
  self.assertEqual(m.classify('Unrecognized','native_events'),'unresolved')
class ScratchCleanupTests(unittest.TestCase):
 def fixture(self,root,resumed=False):
  generation='a'*24;source='b'*24 if resumed else generation
  work=root/('_control/work/account-'+source);work.mkdir(parents=True)
  (work/'working.duckdb').write_bytes(b'database');(work/'working.duckdb.wal').write_bytes(b'wal')
  (work/'spill').mkdir();(work/'spill/temp.bin').write_bytes(b'spill')
  (work/'producer.py').write_text('preserved source')
  result={'generation':generation,'manifest_path':'_control/manifests/account-generations/'+generation+'.json','resumed_stage':None}
  if resumed:
   result['resumed_stage']=str((work/'mapped-stage.json').relative_to(root))
   (work/'mapped-stage.json').write_text(json.dumps({'stage':'mapped','source_generation':source,'directory':str(work.relative_to(root))}))
  for ref in (result['manifest_path'],'_control/manifests/account-preparation.json'):
   p=root/ref;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(result))
  return work,result
 def test_success_removes_only_owned_scratch_and_preserves_evidence(self):
  for resumed in (False,True):
   with self.subTest(resumed=resumed),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();work,result=self.fixture(root,resumed)
    report=m.cleanup_successful_scratch(root,result,CONFIG)
    self.assertEqual(report['removed_bytes'],16)
    self.assertFalse((work/'working.duckdb').exists());self.assertFalse((work/'working.duckdb.wal').exists());self.assertFalse((work/'spill').exists())
    self.assertTrue((work/'producer.py').exists());self.assertTrue((root/result['manifest_path']).exists())
    if resumed:self.assertTrue((work/'mapped-stage.json').exists())
    self.assertEqual(m.cleanup_successful_scratch(root,result,CONFIG),report)
 def test_failed_preparation_never_calls_cleanup(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();work,result=self.fixture(root)
   (root/'config.json').write_text(json.dumps(CONFIG))
   with mock.patch.object(sys,'argv',['prepare',str(root)]),mock.patch.object(m,'snapshot',return_value=({},'catalogue')),mock.patch.object(m,'prepare_catalogue',side_effect=RuntimeError('SQL failed')),mock.patch.object(m,'cleanup_successful_scratch') as clean:
    with self.assertRaisesRegex(RuntimeError,'SQL failed'):m.main()
    clean.assert_not_called()
   self.assertEqual((work/'working.duckdb').read_bytes(),b'database')
 def test_missing_publication_preserves_scratch(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();work,result=self.fixture(root)
   (root/'_control/manifests/account-preparation.json').write_text('{}')
   with self.assertRaisesRegex(ValueError,'publication'):m.cleanup_successful_scratch(root,result,CONFIG)
   self.assertTrue((work/'working.duckdb').exists());self.assertTrue((work/'spill/temp.bin').exists())
 def test_foreign_stage_and_symlink_targets_preserve_all_scratch(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();work,result=self.fixture(root,True)
   stage=root/result['resumed_stage'];d=json.loads(stage.read_text());d['directory']='raw';stage.write_text(json.dumps(d))
   with self.assertRaisesRegex(ValueError,'Foreign'):m.cleanup_successful_scratch(root,result,CONFIG)
   self.assertTrue((work/'working.duckdb').exists())
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();work,result=self.fixture(root)
   target=root/'raw-original';target.write_bytes(b'original');(work/'working.duckdb.wal').unlink();(work/'working.duckdb.wal').symlink_to(target)
   with self.assertRaisesRegex(ValueError,'symlink'):m.cleanup_successful_scratch(root,result,CONFIG)
   self.assertEqual(target.read_bytes(),b'original');self.assertTrue((work/'working.duckdb').exists())

if __name__=='__main__':unittest.main()
