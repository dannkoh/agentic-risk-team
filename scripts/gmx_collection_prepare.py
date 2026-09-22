#!/usr/bin/env python3
"""Offline BTC/ETH account events and observed GMX fees from committed pages.

No requests, acquisition writes, lifecycle replay, inferred cash or indicators.
The legacy raw/page catalogue remains authoritative. New generations are immutable;
only account-preparation.json is a replaceable, manifest-last pointer. A dedicated
lock permits acquisition to resume after the immutable input catalogue is frozen.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
import threading

VERSION = 1
MAPPED_STAGE_COMPATIBLE_PRODUCER = "0b077c95c3d995e49dbcd4628d95be3c5b1837c3ac51ed8eb3938740375d15e5"
MAPPED_STAGE_COMPATIBLE_FINAL_PRODUCER = "027fb34364b0d422bc9afe70834c049f16b3d61ae19c1d22970c633689f12a71"
ENTITIES = {
    ('v1', 'vaultLogs'): 'vault_events',
    ('v1', 'positionRouterLogs'): 'request_events', ('v1', 'orderBookLogs'): 'request_events',
    ('v2', 'positionChanges'): 'position_changes', ('v2', 'tradeActions'): 'trade_actions',
    ('v2', 'orders'): 'orders', ('v2', 'positionFeesEntities'): 'position_fees',
    ('v2', 'swapFeesInfos'): 'swap_fees', ('v2', 'claimActions'): 'claims',
    ('v2', 'accountingActionBlockEvents'): 'native_events',
    ('v2', 'accountingAddressEvents'): 'native_events',
    ('v2', 'marketAccountingUpdates'): 'native_events',
    ('chain', 'blockHeaders'): 'headers',
}
V1_ASSETS = {'0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f':'BTC',
             '0x82af49447d8a07e3bd95bd0d56f35241523fbab1':'ETH'}
POSITION_EVENTS = ('IncreasePosition','DecreasePosition','UpdatePosition','ClosePosition','LiquidatePosition','UpdatePnl')
# Source-derived metadata is not an economic observation version. All decoded
# fields and native payload words remain in the version fingerprint.
PROVENANCE = {'source_ref','source_reference','source_task_id','source_url','source_query_url',
 'row_index','source_row_index','extraction_scope','source_scope','scope','source_snapshot_timestamp_seconds',
 'source_entity','source_entity_id','source_id','source_identity','decision_asset','account_canonical',
 'market_canonical','protocol_version','protocol','is_btc_eth_event','table_role','native_source_id',
 'id','historical_publication_timestamp','timestamp_status','public_available_at'}
RAW_ONLY = {'data','data_raw','topics','topics_raw','header_json'}
FEE_FIELDS = ('fee','feeUsd','feeTokens','feesAmount','positionFeeAmount','liquidationFeeAmount',
 'borrowingFeeAmount','fundingFeeAmount','swapFeeUsd','feeReceiverAmount','feeUsdForPool',
 'totalRebateAmount','traderDiscountAmount','affiliateRewardAmount','executionFee','executionFeeAmount',
 'refundFeeAmount','uiFeeAmount','event_borrowingFeeAmount_raw','event_fundingFeeAmount_raw',
 'event_executionFeeAmount_raw','event_refundFeeAmount_raw','event_uiFeeAmount_raw')
LIMITS = {'lifecycle_reconstruction':False,'complete_real_account':False,'cash_reconciliation':False,
          'historical_fee_schedule_reconstructed':False,'full_population_complete':False,
          'source_id_order_is_native_order':False,'public_release_times_known':False}


def canonical(value): return json.dumps(value, sort_keys=True, separators=(',', ':'))
def sha(body): return hashlib.sha256(body).hexdigest()
def file_sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024), b''): h.update(block)
    return h.hexdigest()
def lit(value): return "'"+str(value).replace("'","''")+"'"
def ident(value): return '"'+value.replace('"','""')+'"'
def now(): return datetime.now(timezone.utc).isoformat()
def inside(root, relative):
    p=(root/relative).resolve(); p.relative_to(root.resolve()); return p

def guard(root, config):
    usage=shutil.disk_usage(root)
    reserve=max(config.get('minimum_free_bytes',200_000_000_000), int(usage.total*config.get('reserve_disk_fraction',.2)))
    if usage.free-reserve < 1024**3: raise RuntimeError('Preparation would breach the existing disk reserve')
    return usage.free-reserve

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def write_bytes(root, relative, body, config, replace=False):
    guard(root,config); p=inside(root,relative); p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists() and not replace:
        if file_sha(p)!=sha(body): raise ValueError('Immutable output already differs: '+relative)
        return
    tmp=p.with_name(p.name+'.tmp-'+str(os.getpid()))
    with tmp.open('xb') as f: f.write(body); f.flush(); os.fsync(f.fileno())
    if p.exists() and not replace: tmp.unlink(); raise ValueError('Concurrent output publication')
    os.replace(tmp,p);sync_dir(p.parent)

def write_json(root,relative,value,config,replace=False):
    write_bytes(root,relative,(json.dumps(value,indent=2,sort_keys=True)+'\n').encode(),config,replace)

@contextmanager
def preparation_lock(root):
    p=root/'_control';p.mkdir(exist_ok=True)
    with (p/'.account-preparation.lock').open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def validate_raw(path, expected):
    if file_sha(path)!=expected: raise ValueError('Raw checksum mismatch: '+str(path))
    with gzip.open(path,'rt') as f: env=json.load(f)
    body=env.get('body')
    if env.get('success') is not True or env.get('truncated') or not isinstance(body,str) or sha(body.encode())!=env.get('body_sha256'):
        raise ValueError('Invalid committed raw success envelope')
    parsed=json.loads(body)
    if isinstance(parsed,list):
        if any(not isinstance(x,dict) or 'error' in x or x.get('result') is None for x in parsed):
            raise ValueError('Invalid committed RPC batch')
    elif isinstance(parsed,dict):
        if 'error' in parsed or parsed.get('errors'): raise ValueError('Committed response contains source error')
        if 'jsonrpc' in parsed and parsed.get('result') is None: raise ValueError('Null committed RPC result')
    else: raise ValueError('Unexpected source response structure')
    expected_request=sha(canonical({'url':env['url'],'method':env['method'],'payload':env.get('request')}).encode())
    if env.get('request_fingerprint')!=expected_request: raise ValueError('Raw request fingerprint differs')
    return {'request_fingerprint':env['request_fingerprint'],'method':env['method'],'source_url':env['url'],
            'request':env.get('request'), 'response_body_sha256':env['body_sha256'],
            'source_fetched_at':env.get('started_at_utc')}


def snapshot(root,config):
    """One bounded files-ledger pass; checkpoint membership decides commitment.

    Acquisition may add records after this cutoff. Checkpoint bytes are copied to
    this generation's catalogue and never re-read during preparation.
    """
    import pyarrow.parquet as pq
    ledger=root/'manifests/files.jsonl';limit=ledger.stat().st_size; tasks=set(); h=hashlib.sha256()
    with ledger.open('rb') as f:
        remaining=limit
        while remaining:
            line=f.readline(remaining);remaining-=len(line);h.update(line)
            if not line.endswith(b'\n'): raise ValueError('Files catalogue cutoff has an incomplete line')
            row=json.loads(line); bits=row.get('source_ref','').split('/')
            if len(bits)>=3 and tuple(bits[1:3]) in ENTITIES: tasks.add(row['task_id'])
    files={};checkpoints=[];raw_meta={}; cp_copies={}
    for tid in sorted(tasks):
        relative='checkpoints/chunks/'+sha(tid.encode())+'.json';p=root/relative
        if not p.exists(): continue
        body=p.read_bytes();cp=json.loads(body)
        if cp.get('task_id')!=tid: raise ValueError('Checkpoint identity differs')
        cp_sha=sha(body);cp_copies[cp_sha]=body
        pages=[]
        for number,page in enumerate(cp.get('pages',[])):
            bits=page.get('raw_ref','').split('/')
            if len(bits)<3 or tuple(bits[1:3]) not in ENTITIES: continue
            protocol,entity=bits[1:3]; rawref=page['raw_ref']; rawsha=page['raw_sha256']
            if rawref not in raw_meta:
                raw_meta[rawref]={'sha256':rawsha,**validate_raw(inside(root,rawref),rawsha)}
            elif raw_meta[rawref]['sha256']!=rawsha: raise ValueError('Raw source hash conflict')
            parts=page.get('parquet_parts') or ([{'path':page['parquet_ref'],'rows':page['rows'],'sha256':page['parquet_sha256']}] if page.get('parquet_ref') else [])
            if sum(x['rows'] for x in parts)!=page['rows']: raise ValueError('Committed part row total differs')
            for part in parts:
                source=inside(root,part['path'])
                if file_sha(source)!=part['sha256']: raise ValueError('Parquet checksum mismatch: '+part['path'])
                q=pq.ParquetFile(source)
                if q.metadata.num_rows!=part['rows']: raise ValueError('Parquet row count differs')
                item={**part,'bytes':source.stat().st_size,'protocol':protocol,'entity':entity,
                      'table':ENTITIES[(protocol,entity)],'raw_ref':rawref,'raw_sha256':rawsha,
                      'task_id':tid,'checkpoint_ref':relative,'checkpoint_sha256':cp_sha,
                      'page_index':number,'query_status_at_snapshot':cp.get('status'),
                      'source_url':raw_meta[rawref]['source_url'],
                      'schema':[(x.name,str(x.type)) for x in q.schema_arrow]}
                if part['path'] in files and files[part['path']]!=item: raise ValueError('Conflicting part attribution')
                files[part['path']]=item
            pages.append({k:v for k,v in page.items() if k not in {'parquet_parts'}})
        checkpoints.append({'task_id':tid,'original_path':relative,'sha256':cp_sha,
                            'status':cp.get('status'),'rows':cp.get('rows'),'pages':len(pages),
                            'complete_indexed_extraction':cp.get('complete_indexed_extraction',False),
                            'complete_requested_coverage':cp.get('complete_requested_coverage',False),
                            'next_block':cp.get('next_block'),'from_block':cp.get('from_block'),
                            'to_block_exclusive':cp.get('to_block_exclusive')})
    from gmx_local_v2 import market_definitions
    mappings=market_definitions(config,root/'manifests/schemas/v2-preflight')
    mapping_sources={p:file_sha(Path(p)) for m in mappings for p in m['source_references']}
    result={'version':VERSION,'cutoff_utc':now(),'files_ledger_prefix_bytes':limit,'files_ledger_prefix_sha256':h.hexdigest(),
            'files':sorted(files.values(),key=lambda x:x['path']),'raw_sources':raw_meta,
            'checkpoints':checkpoints,'market_mapping':mappings,'mapping_sources':mapping_sources,
            'implementation_sha256':file_sha(Path(__file__))}
    sid=sha(canonical(result).encode())[:24]; directory='_control/manifests/account-inputs/'+sid
    for checksum,body in cp_copies.items():
        write_bytes(root,directory+'/checkpoints/'+checksum+'.json.gz',gzip.compress(body,mtime=0),config)
    result['checkpoint_copy_directory']=directory+'/checkpoints'
    write_bytes(root,directory+'/catalogue.json.gz',gzip.compress(canonical(result).encode(),mtime=0),config)
    print(json.dumps({'phase':'snapshot_pinned','catalogue':directory+'/catalogue.json.gz',
                      'parts':len(files),'rows':sum(x['rows'] for x in files.values())}),flush=True)
    return result,directory+'/catalogue.json.gz'


def source_table(conn,root,files,name):
    """Normalize each physical schema before UNION, never coerce uints to floats."""
    groups=defaultdict(list);all_fields=set()
    for f in files:
        signature=tuple(tuple(x) for x in f['schema']);groups[signature].append(str(root/f['path']))
        all_fields.update(x[0] for x in signature)
    fields=sorted(all_fields)
    statements=[]
    for signature,paths in sorted(groups.items()):
        types=dict(signature);expr=[]
        for field in fields:
            if field not in types or types[field]=='null': v='NULL::VARCHAR'
            elif types[field].startswith(('list<','large_list<','struct<','map<')):v='to_json('+ident(field)+')::VARCHAR'
            else:v='CAST('+ident(field)+' AS VARCHAR)'
            expr.append(v+' AS '+ident(field))
        src='read_parquet(['+','.join(map(lit,sorted(paths)))+'],hive_partitioning=false,filename=true,file_row_number=true)'
        statements.append('SELECT '+','.join(expr)+',filename,file_row_number FROM '+src)
    conn.execute('CREATE TEMP VIEW '+name+' AS '+' UNION ALL '.join(statements))
    return fields


def co(fields,*names,dtype='VARCHAR'):
    values=['s.'+ident(n) for n in names if n in fields]
    return 'TRY_CAST(coalesce('+','.join(values+['NULL'])+') AS '+dtype+')'

def make_base(conn,root,files,name,protocol,table):
    fields=source_table(conn,root,files,'src')
    def c(*names,dtype='VARCHAR'):return co(fields,*names,dtype=dtype)
    def ce(field,*names):
        original=c(*names)
        return 'coalesce('+original+",json_extract_string(s.event_fields_raw_json,'$."+field+"'))" if 'event_fields_raw_json' in fields else original
    native=table in ('vault_events','request_events','native_events')
    tx='lower('+c('transactionHash','transaction_hash')+')'; bn=c('blockNumber','block_number','block','source_block_number',dtype='BIGINT')
    li=c('logIndex','log_index',dtype='BIGINT');ti=c('transactionIndex','transaction_index',dtype='BIGINT')
    source_id=('concat(\'42161:\','+tx+",':',"+li+')') if native else lit('42161:v2:')+'|| m.entity || \':\' || '+c('source_entity_id','id')
    market='lower('+c('market','marketAddress','market_canonical')+')'
    version_fields=[f for f in fields if f not in PROVENANCE]
    decoded=[f for f in version_fields if f not in RAW_ONLY]
    payload='to_json(struct_pack('+','.join(ident(f)+':=s.'+ident(f) for f in version_fields)+'))::VARCHAR'
    stored='to_json(struct_pack('+','.join(ident(f)+':=s.'+ident(f) for f in decoded)+'))::VARCHAR'
    fee=[f for f in FEE_FIELDS if f in fields]
    fees='to_json(struct_pack('+','.join(ident(f)+':=s.'+ident(f) for f in fee)+'))::VARCHAR' if fee else "'{}'"
    # Native RPC identities share a namespace across query scopes/providers. An
    # indexed identity stays qualified by exact endpoint and entity.
    namespace=lit('chain:42161:native-log') if native else "'indexer:' || m.source_url"
    expr={
      'protocol':lit(protocol),'record_type':lit(table),'source_identity':source_id,'source_namespace':namespace,
      'native_log_identity':source_id if native else 'NULL::VARCHAR',
      'source_entity':"m.entity",'source_entity_id':c('source_entity_id','id'),
      'event_name':c('event_name','eventName','type','status'),
      'account_source':c('account','trader'),'account': 'lower('+c('account','trader','account_canonical')+')',
      'market':market,'index_token':'lower('+c('indexToken')+')',
      'collateral_token':'lower('+c('collateralToken','collateralTokenAddress','initialCollateralTokenAddress','token')+')',
      'position_key':c('position_key','positionKey','key') if table!='request_events' else 'NULL::VARCHAR',
      'order_key':c('order_key','orderKey','request_identity'),'is_long':c('isLong',dtype='BOOLEAN'),
      'block_number':bn,'block_hash':'lower('+c('blockHash','block_hash')+')',
      'transaction_hash':tx,'transaction_index':ti,'log_index':li,
      'source_timestamp_seconds':c('timestamp','source_timestamp_seconds',dtype='BIGINT'),
      'source_size_usd_raw':c('size','sizeInUsd','positionSizeInUsd','event_sizeInUsd_raw'),
      'size_delta_usd_raw':ce('sizeDeltaUsd','sizeDelta','sizeDeltaUsd'),
      'source_size_tokens_raw':c('sizeInTokens','positionSizeInTokens','event_sizeInTokens_raw'),
      'size_delta_tokens_raw':ce('sizeDeltaInTokens','sizeDeltaInTokens'),
      'collateral_amount_raw':c('collateral','collateralAmount','event_collateralAmount_raw'),
      'collateral_delta_raw':c('collateralDelta','collateralDeltaAmount','initialCollateralDeltaAmount'),
      'execution_price_raw':ce('executionPrice','price','executionPrice','markPrice'),
      'source_realised_pnl_raw':ce('basePnlUsd','realisedPnl','basePnlUsd','pnlUsd'),
      'source_pnl_delta_raw':ce('basePnlUsd','delta','basePnlUsd','pnlUsd'),'source_pnl_has_profit':c('hasProfit',dtype='BOOLEAN'),
      'source_values_json':stored,'fee_fields_json':fees,'payload_sha256':'sha256('+payload+')',
      'event_fields_raw_json':c('event_fields_raw_json'),
      'claim_market_addresses_json':c('marketAddresses'),
      'source_part':'m.path','source_part_sha256':'m.sha256','source_raw_ref':'m.raw_ref',
      'source_raw_sha256':'m.raw_sha256','source_task_id':'m.task_id','source_row_index':'s.file_row_number',
      'source_query_status':'m.query_status_at_snapshot',
      'source_query_year':"CASE WHEN regexp_extract(m.raw_ref,'year=([0-9]{4})',1) BETWEEN '2021' AND '2026' THEN regexp_extract(m.raw_ref,'year=([0-9]{4})',1) END",
      'source_query_month':"CASE WHEN regexp_extract(m.raw_ref,'year=([0-9]{4})',1) BETWEEN '2021' AND '2026' THEN nullif(regexp_extract(m.raw_ref,'month=([0-9]{2})',1),'') END"}
    conn.execute('CREATE TABLE '+name+' AS SELECT '+','.join(v+' AS '+ident(k) for k,v in expr.items())+' FROM src s JOIN input_files m ON s.filename=m.filename'+((' WHERE event_name IN ('+','.join(map(lit,POSITION_EVENTS+('CollectMarginFees','CollectSwapFees')))+')') if table=='vault_events' else ''))
    if native and conn.execute('SELECT count(*) FROM '+name+' WHERE transaction_hash IS NULL OR log_index IS NULL OR block_number IS NULL OR block_hash IS NULL OR transaction_index IS NULL').fetchone()[0]:
        raise ValueError('Native identity/order is missing; cannot deduplicate exactly')
    if conn.execute('SELECT count(*) FROM '+name+" WHERE source_identity IS NULL OR source_identity='' ").fetchone()[0]: raise ValueError('Missing source identity')
    conn.execute('DROP VIEW src')


def classify(event,record_type):
    """Classification of an observation, never permission to sum across sources."""
    if event in ('CollectMarginFees','CollectSwapFees','PositionFeesCollected','SwapFeesCollected','KeeperExecutionFee'):
        return 'collected'
    if event in ('PositionFeesInfo',):return 'informational'
    if event in ('ExecutionFeeRefund','ClaimableFundingUpdated','ClaimableCollateralUpdated','AffiliateRewardUpdated',
                 'ClaimableFeeAmountUpdated','ClaimableUiFeeAmountUpdated'):return 'credit'
    if record_type=='claims' or event in ('FundingFeesClaimed','CollateralClaimed'):return 'claim'
    if record_type in ('trade_actions','position_changes','orders','request_events') or event in ('IncreasePosition','DecreasePosition'):
        return 'informational'
    return 'unresolved'


def enrich(conn, resume_mapped=False):
    if not resume_mapped:
        conn.execute("CREATE TABLE key_map AS SELECT position_key,min(account) account,min(index_token) index_token,min(collateral_token) collateral_token,min(is_long) is_long FROM base WHERE protocol='v1' AND record_type='vault_events' AND position_key IS NOT NULL AND index_token IS NOT NULL GROUP BY position_key HAVING count(DISTINCT concat_ws('|',account,index_token,collateral_token,is_long))=1")
        conn.execute("CREATE TABLE enriched0 AS SELECT b.* EXCLUDE(account,index_token,collateral_token,is_long),coalesce(b.account,k.account) account,coalesce(b.index_token,k.index_token) index_token,coalesce(b.collateral_token,k.collateral_token) collateral_token,coalesce(b.is_long,k.is_long) is_long, CASE WHEN b.index_token IS NULL AND k.index_token IS NOT NULL THEN 'unique_observed_position_key_mapping' ELSE 'source_direct_or_unresolved' END identity_mapping_basis FROM base b LEFT JOIN key_map k ON b.protocol='v1' AND b.record_type='vault_events' AND b.position_key=k.position_key")
        conn.execute("CREATE TABLE mapped AS SELECT b.*,coalesce(v.asset,m.asset) asset, coalesce(b.source_timestamp_seconds,h.timestamp) timestamp_seconds, CASE WHEN b.source_timestamp_seconds IS NOT NULL THEN 'source_timestamp_seconds' WHEN h.timestamp IS NOT NULL THEN 'exact_block_number_hash_header_join' ELSE 'unknown' END timestamp_basis,h.source_raw_ref header_source_ref,h.source_raw_sha256 header_source_sha256 FROM enriched0 b LEFT JOIN v1_assets v ON b.protocol='v1' AND b.index_token=v.token LEFT JOIN market_map m ON b.protocol='v2' AND b.market=m.market LEFT JOIN headers h ON b.block_number=h.block_number AND b.block_hash=h.block_hash")
    print(json.dumps({'phase':'mapped_stage_ready','rows':conn.execute('SELECT count(*) FROM mapped').fetchone()[0],'resumed':resume_mapped}),flush=True)
    # Same-transaction context is not an allocation of a fee to an account/order.
    conn.execute("DROP TABLE IF EXISTS tx_assets")
    conn.execute("CREATE TABLE tx_assets AS SELECT protocol,transaction_hash,string_agg(DISTINCT asset,'|' ORDER BY asset) asset FROM mapped WHERE asset IS NOT NULL AND transaction_hash IS NOT NULL GROUP BY protocol,transaction_hash")
    for name in ('selected','ready','records','versions','claim_asset_map'):
        conn.execute('DROP TABLE IF EXISTS '+name)
    conn.execute("CREATE TABLE claim_asset_map AS SELECT b.claim_market_addresses_json,string_agg(DISTINCT m.asset,'|' ORDER BY m.asset) asset FROM (SELECT DISTINCT claim_market_addresses_json FROM mapped WHERE record_type='claims' AND claim_market_addresses_json IS NOT NULL) b CROSS JOIN json_each(b.claim_market_addresses_json) j JOIN market_map m ON lower(j.value::VARCHAR::JSON::VARCHAR)=to_json(m.market)::VARCHAR GROUP BY b.claim_market_addresses_json")
    print(json.dumps({'phase':'narrow_claim_map_ready','keys':conn.execute('SELECT count(*) FROM claim_asset_map').fetchone()[0]}),flush=True)
    conn.execute("CREATE TABLE selected AS SELECT b.* EXCLUDE(asset,order_key),CASE WHEN b.record_type='request_events' THEN NULL ELSE b.order_key END order_key,CASE WHEN b.record_type='request_events' THEN b.order_key ELSE NULL END request_identity,coalesce(b.asset,c.asset,t.asset) asset, CASE WHEN b.asset IS NOT NULL THEN 'direct_index_or_market' WHEN c.asset IS NOT NULL THEN 'claim_contains_selected_market_original_arrays_retained' ELSE 'same_transaction_fee_context_unallocated' END asset_scope FROM mapped b LEFT JOIN tx_assets t ON b.protocol=t.protocol AND b.transaction_hash=t.transaction_hash LEFT JOIN claim_asset_map c ON b.record_type='claims' AND b.claim_market_addresses_json=c.claim_market_addresses_json WHERE b.asset IS NOT NULL OR c.asset IS NOT NULL OR (t.asset IS NOT NULL AND b.event_name IN ('CollectMarginFees','CollectSwapFees','PositionFeesCollected','PositionFeesInfo','SwapFeesCollected','KeeperExecutionFee','ExecutionFeeRefund')) ")
    print(json.dumps({'phase':'btc_eth_occurrences_selected','rows':conn.execute('SELECT count(*) FROM selected').fetchone()[0]}),flush=True)
    conn.execute("CREATE OR REPLACE MACRO observation_class(e,r) AS CASE WHEN e IN ('CollectMarginFees','CollectSwapFees','PositionFeesCollected','SwapFeesCollected','KeeperExecutionFee') THEN 'collected' WHEN e='PositionFeesInfo' THEN 'informational' WHEN e IN ('ExecutionFeeRefund','ClaimableFundingUpdated','ClaimableCollateralUpdated','AffiliateRewardUpdated','ClaimableFeeAmountUpdated','ClaimableUiFeeAmountUpdated') THEN 'credit' WHEN r='claims' OR e IN ('FundingFeesClaimed','CollateralClaimed') THEN 'claim' WHEN r IN ('trade_actions','position_changes','orders','request_events') OR e IN ('IncreasePosition','DecreasePosition') THEN 'informational' ELSE 'unresolved' END")
    conn.execute("CREATE TABLE ready AS SELECT *, observation_class(event_name,record_type) fee_classification, CASE WHEN native_log_identity IS NOT NULL AND transaction_index IS NOT NULL AND log_index IS NOT NULL THEN true ELSE false END native_order_available, NULL::VARCHAR carry_in_state, 'not_replayed; retained emitted state only' carry_in_status, NULL::BIGINT public_available_at, CASE WHEN timestamp_seconds IS NOT NULL THEN strftime(to_timestamp(timestamp_seconds),'%Y') ELSE coalesce(source_query_year,'unknown') END partition_year,CASE WHEN timestamp_seconds IS NOT NULL THEN strftime(to_timestamp(timestamp_seconds),'%m') ELSE coalesce(source_query_month,'unknown') END partition_month,CASE WHEN timestamp_seconds IS NOT NULL THEN 'event_timestamp' WHEN source_query_year IS NOT NULL THEN 'raw_archive_month_event_time_unknown' ELSE 'unknown' END partition_basis,CASE WHEN protocol='v1' AND event_name IN ('ClosePosition','LiquidatePosition') THEN 'terminal_event_stored_state; do_not_treat_size_as_postclose' WHEN record_type='vault_events' AND event_name='UpdatePosition' THEN 'emitted_position_state' ELSE 'source_field_semantics; no_derived_before_state' END state_interpretation, CASE WHEN timestamp_seconds<1631491200 THEN 'prehistory' WHEN timestamp_seconds<1789257600 THEN 'study' WHEN timestamp_seconds<1789344000 THEN 'followup' WHEN timestamp_seconds IS NULL THEN 'unknown_event_time' ELSE 'outside_followup' END temporal_scope FROM selected")
    print(json.dumps({'phase':'time_and_state_labels_ready','rows':conn.execute('SELECT count(*) FROM ready').fetchone()[0]}),flush=True)
    # Canonical choice is deterministic storage/provenance only. All observations
    # and conflicting values are independently preserved in the occurrence table.
    conn.execute("CREATE TABLE records AS SELECT * EXCLUDE(rn) FROM (SELECT *,row_number() OVER(PARTITION BY source_namespace,source_identity,payload_sha256 ORDER BY source_part,source_row_index) rn FROM ready) WHERE rn=1 ORDER BY protocol,record_type,partition_year,partition_month")
    conn.execute("CREATE TABLE versions AS SELECT source_namespace,source_identity,count(*) value_versions FROM records GROUP BY source_namespace,source_identity")


def output_query(conn,root,config,query,directory):
    import pyarrow.parquet as pq
    directory=inside(root,directory);directory.mkdir(parents=True,exist_ok=True)
    temporary=directory/('writing-'+str(os.getpid())+'.parquet')
    writer=None;count=0
    try:
        for batch in conn.execute(query).to_arrow_reader(batch_size=32768):
            guard(root,config)
            if writer is None:writer=pq.ParquetWriter(temporary,batch.schema,compression='zstd',version='2.6')
            writer.write_batch(batch,row_group_size=32768);count+=batch.num_rows
        if writer is None:return None
        writer.close();writer=None
        with temporary.open('rb') as f:os.fsync(f.fileno())
        checksum=file_sha(temporary);target=directory/(checksum+'.parquet')
        if target.exists():
            if file_sha(target)!=checksum:raise ValueError('Existing content addressed part corrupt')
            temporary.unlink()
        else:os.replace(temporary,target);sync_dir(directory)
        if pq.ParquetFile(target).metadata.num_rows!=count:raise ValueError('Output Parquet roundtrip count differs')
        return {'path':str(target.relative_to(root)),'sha256':checksum,'rows':count,'bytes':target.stat().st_size}
    finally:
        if writer:writer.close()
        if temporary.exists():temporary.unlink()


def dependency_hashes():
    directory=Path(__file__).resolve().parent
    return {name:file_sha(directory/(name+'.py')) for name in ('gmx_local_v1','gmx_local_v1_scoped','gmx_local_v2') if (directory/(name+'.py')).exists()}


def validate_stage(root,catalogue_ref,relative,catalogue=None):
    """Accept only an explicitly pinned local mapped stage, never infer success."""
    root=Path(root).resolve()
    stage=json.loads(inside(root,relative).read_text())
    if catalogue is not None:
        with gzip.open(inside(root,catalogue_ref),'rt') as source: pinned=json.load(source)
        if canonical(catalogue)!=canonical(pinned):
            raise ValueError('In-memory catalogue differs from pinned stage input')
    if stage.get('stage')!='mapped' or stage.get('catalogue_sha256')!=file_sha(root/catalogue_ref):
        raise ValueError('Stage input catalogue or phase differs')
    if stage.get('producer_implementation_sha256') not in {MAPPED_STAGE_COMPATIBLE_PRODUCER,MAPPED_STAGE_COMPATIBLE_FINAL_PRODUCER,file_sha(Path(__file__))}:
        raise ValueError('Stage producer algorithm is not compatible')
    directory=inside(root,stage['directory'])
    directory.relative_to(root/'_control/work')
    wal=directory/'working.duckdb.wal'
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Unpinned nonempty stage WAL requires explicit checkpoint and repinning')
    if file_sha(directory/'working.duckdb')!=stage.get('database_sha256'):
        raise ValueError('Stage database checksum differs')
    return stage


def disk_monitor(conn,root,config):
    """Interrupt SQL before main-database growth or another writer uses reserve."""
    stopped=threading.Event(); failures=[]
    def watch():
        while not stopped.wait(.25):
            try:
                if guard(root,config)<2*1024**3:raise RuntimeError('Preparation disk headroom exhausted')
            except Exception as exc:
                failures.append(str(exc));conn.interrupt();return
    thread=threading.Thread(target=watch,name='account-preparation-disk-guard',daemon=True)
    thread.start()
    return stopped,thread,failures


def prepare_catalogue(root,config,catalogue,catalogue_ref,work_dir=None,resume_stage=None):
    import duckdb
    import pyarrow as pa
    root=Path(root).resolve();start=time.monotonic(); guard(root,config)
    decoder_dependencies=dependency_hashes()
    spec={'catalogue_semantic_sha256':sha(canonical(catalogue).encode()),'decoder_dependencies':decoder_dependencies,'market_mapping':catalogue['market_mapping'],'version':VERSION,'inputs':[(f['path'],f['sha256']) for f in catalogue['files']],
          'mapping_sources':catalogue['mapping_sources'],'implementation_sha256':file_sha(Path(__file__))}
    generation=sha(canonical(spec).encode())[:24]
    manifest_ref='_control/manifests/account-generations/'+generation+'.json'
    if (root/manifest_ref).exists():
        result=json.loads((root/manifest_ref).read_text())
        for part in result['files']:
            if file_sha(root/part['path'])!=part['sha256']:raise ValueError('Prior output checksum differs')
        write_json(root,'_control/manifests/account-preparation.json',result,config,replace=True);return result
    if resume_stage:
        stage=validate_stage(root,catalogue_ref,resume_stage,catalogue)
        work=root/stage['directory']
    else:
        work=Path(work_dir) if work_dir else root/'_control/work'/('account-'+generation)
    work.mkdir(parents=True,exist_ok=True); db=work/'working.duckdb'
    if db.exists() and not resume_stage:db.unlink()  # isolated scratch only; published files are immutable
    conn=duckdb.connect(str(db));conn.execute("SET memory_limit='32GB'");conn.execute('SET threads=8');conn.execute('SET preserve_insertion_order=false')
    conn.execute("SET temp_directory="+lit(str(work/'spill')))
    spill_cap=min(128*1024**3,guard(root,config)-2*1024**3)
    if spill_cap<=0: raise RuntimeError('No bounded spill capacity after output headroom')
    conn.execute("SET max_temp_directory_size="+lit(str(spill_cap)+'B'))
    stopped,monitor,resource_failures=disk_monitor(conn,root,config)
    files=catalogue['files'];groups=defaultdict(list)
    for item in files:groups[(item['protocol'],item['table'])].append(item)
    try:
        if not resume_stage:
            meta=pa.Table.from_pylist([{**f,'filename':str(root/f['path'])} for f in files])
            conn.register('input_files',meta)
        conn.register('v1_assets',pa.Table.from_pylist([{'token':t,'asset':a} for t,a in V1_ASSETS.items()]))
        maps=[{'market':m['id'].lower(),'asset':m['asset']} for m in catalogue['market_mapping'] if m['asset'] in ('BTC','ETH')]
        conn.register('market_map',pa.Table.from_pylist(maps))
        if not resume_stage:
            headerfiles=groups.pop(('chain','headers'),[])
            if headerfiles:
                fields=source_table(conn,root,headerfiles,'header_source')
                conn.execute('CREATE TABLE headers AS SELECT '+co(fields,'block_number',dtype='BIGINT')+' block_number,lower('+co(fields,'block_hash')+') block_hash,'+co(fields,'timestamp',dtype='BIGINT')+" AS timestamp,min(m.raw_ref) source_raw_ref,arg_min(m.raw_sha256,m.raw_ref) source_raw_sha256 FROM header_source s JOIN input_files m ON s.filename=m.filename WHERE "+co(fields,'header_matches_event_block_hash',dtype='BOOLEAN')+' IS TRUE GROUP BY ALL')
                bad=conn.execute('SELECT count(*) FROM (SELECT block_number,block_hash FROM headers GROUP BY ALL HAVING count(DISTINCT timestamp)>1)').fetchone()[0]
                if bad:raise ValueError('Conflicting header timestamps')
                conn.execute('DROP VIEW header_source')
            else:conn.execute('CREATE TABLE headers(block_number BIGINT,block_hash VARCHAR,timestamp BIGINT,source_raw_ref VARCHAR,source_raw_sha256 VARCHAR)')
            names=[]
            for i,((protocol,table),parts) in enumerate(sorted(groups.items())):
                name='b'+str(i); make_base(conn,root,parts,name,protocol,table);names.append(name)
                print(json.dumps({'phase':'source_projected','protocol':protocol,'table':table,'rows':sum(p['rows'] for p in parts)}),flush=True)
            if not names:raise ValueError('No account input records')
            conn.execute('CREATE VIEW base AS '+' UNION ALL '.join('SELECT * FROM '+n for n in names))
        enrich(conn,resume_mapped=bool(resume_stage))
        print(json.dumps({'phase':'selected','rows':conn.execute('SELECT count(*) FROM records').fetchone()[0]}),flush=True)
        output=[];reports=[]
        partitions=conn.execute('SELECT protocol,record_type,partition_year,partition_month,count(*) FROM records GROUP BY ALL ORDER BY ALL').fetchall()
        # Occurrences remain separate from distinct source records, preventing a
        # duplicate query from becoming a second activity or fee observation.
        for protocol,table,year,month,count in partitions:
            pred='r.protocol='+lit(protocol)+' AND r.record_type='+lit(table)+' AND r.partition_year='+lit(year)+' AND r.partition_month='+lit(month)
            query='SELECT r.*,v.value_versions FROM records r JOIN versions v USING(source_namespace,source_identity) WHERE '+pred+' ORDER BY timestamp_seconds NULLS LAST,block_number NULLS LAST,transaction_index NULLS LAST,log_index NULLS LAST,source_namespace,source_identity,payload_sha256'
            directory='account_activity/tables/'+table+'/protocol='+protocol+'/year='+year+'/month='+month
            part=output_query(conn,root,config,query,directory)
            if part:
                output.append({**part,'table':table,'protocol':protocol,'year':year,'month':month})
                print(json.dumps({'phase':'account_partition_written','table':table,'protocol':protocol,'year':year,'month':month,'rows':part['rows']}),flush=True)
            # Fee event evidence and amounts embedded in required account rows.
            # Informational duplicates are labelled and never summed here.
            feecond="(r.record_type IN ('position_fees','swap_fees','claims') OR r.event_name IN ('CollectMarginFees','CollectSwapFees','PositionFeesCollected','PositionFeesInfo','SwapFeesCollected','KeeperExecutionFee','ExecutionFeeRefund','FundingFeesClaimed','CollateralClaimed','ClaimableFundingUpdated','ClaimableCollateralUpdated','AffiliateRewardUpdated','ClaimableFeeAmountUpdated','ClaimableUiFeeAmountUpdated') OR EXISTS(SELECT 1 FROM json_each(r.fee_fields_json) j WHERE j.value::VARCHAR<>'null'))"
            fq='SELECT r.*,v.value_versions,\'observation_only; do_not_sum_across_source_entities_or_charge_components\' aggregation_limit FROM records r JOIN versions v USING(source_namespace,source_identity) WHERE '+pred+' AND '+feecond+' ORDER BY source_namespace,source_identity,payload_sha256'
            fp=output_query(conn,root,config,fq,'funding_and_fees/observed_gmx_fees/tables/'+table+'/protocol='+protocol+'/year='+year+'/month='+month)
            if fp:output.append({**fp,'table':'observed_fees/'+table,'protocol':protocol,'year':year,'month':month})
        occ=output_query(conn,root,config,'SELECT source_namespace,source_identity,payload_sha256,source_part,source_part_sha256,source_raw_ref,source_raw_sha256,source_task_id,source_row_index,source_query_status FROM ready ORDER BY source_namespace,source_identity,payload_sha256,source_part,source_row_index','_control/manifests/account-occurrences/'+generation)
        if occ:output.append({**occ,'table':'source_occurrences'})
        monthly=[dict(zip(['protocol','record_type','year','month','asset','records','accounts','timestamp_known','native_order_available','min_timestamp','max_timestamp'],x)) for x in conn.execute('SELECT protocol,record_type,partition_year,partition_month,asset,count(*),count(DISTINCT account),count(timestamp_seconds),count(*) FILTER(WHERE native_order_available),min(timestamp_seconds),max(timestamp_seconds) FROM records GROUP BY ALL ORDER BY ALL').fetchall()]
        accounts=[dict(zip(['protocol','asset','accounts','source_records'],x)) for x in conn.execute('SELECT protocol,asset,count(DISTINCT account),count(*) FROM records GROUP BY ALL ORDER BY ALL').fetchall()]
        fees=[dict(zip(['protocol','record_type','event_name','classification','records'],x)) for x in conn.execute('SELECT protocol,record_type,event_name,fee_classification,count(*) FROM records r WHERE '+feecond+' GROUP BY ALL ORDER BY ALL').fetchall()]
        joins=conn.execute("SELECT count(DISTINCT p.source_identity),count(DISTINCT p.source_identity) FILTER(WHERE o.order_key IS NOT NULL) FROM records p LEFT JOIN (SELECT DISTINCT order_key FROM records WHERE protocol='v2' AND record_type='orders') o USING(order_key) WHERE p.protocol='v2' AND p.record_type='position_changes'").fetchone()
        summary={'status':'partial_committed_account_snapshot_prepared','generation':generation,'manifest_path':manifest_ref,
                 'prepared_at_utc':now(),'decoder_dependencies':decoder_dependencies,'resumed_stage':resume_stage,'resources':{'duckdb_memory_limit':'32GB','threads':8,'spill_cap_bytes':spill_cap},'catalogue_ref':catalogue_ref,'catalogue_sha256':file_sha(root/catalogue_ref),
                 'input_cutoff_utc':catalogue['cutoff_utc'],'input_parts':len(files),'input_rows':sum(f['rows'] for f in files),
                 'canonical_source_records':conn.execute('SELECT count(*) FROM records').fetchone()[0],
                 'selected_source_occurrences':conn.execute('SELECT count(*) FROM ready').fetchone()[0],
                 'conflicting_source_identities':conn.execute('SELECT count(*) FROM versions WHERE value_versions>1').fetchone()[0],
                 'distinct_accounts':conn.execute('SELECT count(DISTINCT account) FROM records').fetchone()[0],
                 'excluded_or_unclassified_source_rows':sum(f['rows'] for f in files if f['protocol']!='chain')-conn.execute('SELECT count(*) FROM selected').fetchone()[0],
                 'projected_non_btc_eth_or_unclassified_rows':conn.execute('SELECT count(*) FROM base').fetchone()[0]-conn.execute('SELECT count(*) FROM selected').fetchone()[0],
                 'accounts_by_protocol_asset':accounts,'monthly_coverage':monthly,'fee_classification':fees,
                 'relationship_check':{'v2_position_change_identities':joins[0],'with_observed_order_key_record':joins[1],
                    'does_not_prove_one_execution_per_order':True},
                 'files':output,'source_query_checkpoints':catalogue['checkpoints'],'limits':LIMITS,
                 'units':{'raw_integer_values':'decimal strings; no float conversion','v1_usd_and_execution_price':'1e30 contract raw values',
                          'v2_usd_size':'1e30 raw USD; price and token amount scaling requires token-specific metadata',
                          'collateral':'V1 Vault collateral/collateralDelta USD 1e30; V2 token amounts in token smallest units',
                          'fees':'field/event dependent; raw source names and values retained; no total calculated',
                          'fee_component_classes':{'totalRebateAmount':'credit; not a second charge','traderDiscountAmount':'discount credit; not a second charge','affiliateRewardAmount':'affiliate reward; not automatically trader cost','feeUsdForPool':'pool fee allocation; not additive to gross fee components','executionFee':'request budget when on an order; not proof of net paid execution cost'},
                          'time':'Unix seconds; missing timestamps NULL; provider blockTimestamp extension not substituted'},
                 'elapsed_seconds':round(time.monotonic()-start,3),'implementation_sha256':file_sha(Path(__file__))}
        write_json(root,manifest_ref,summary,config)
        write_json(root,'_control/manifests/account-preparation.json',summary,config,replace=True)
        write_json(root,'_control/reports/account-inventory.json',summary,config,replace=True)
        return summary
    finally:
        stopped.set();monitor.join(timeout=1)
        conn.close()


def cleanup_successful_scratch(root, result, config):
    """Retire only this CLI run's scratch after immutable publication succeeds.

    Caller holds preparation_lock; prepare_catalogue has closed DuckDB. Failed
    preparations never call this function. Small stage evidence stays in place.
    """
    root=Path(root).resolve();generation=result.get('generation','')
    if not re.fullmatch(r'[0-9a-f]{24}',generation):raise ValueError('Invalid scratch generation')
    manifest_ref='_control/manifests/account-generations/'+generation+'.json'
    if result.get('manifest_path')!=manifest_ref:raise ValueError('Foreign publication path')
    for ref in (manifest_ref,'_control/manifests/account-preparation.json'):
        if json.loads(inside(root,ref).read_text())!=result:raise ValueError('Successful publication is not current')
    directory='_control/work/account-'+generation
    if result.get('resumed_stage'):
        ref=result['resumed_stage'];stage_path=inside(root,ref)
        if stage_path.stat().st_size>1024*1024:raise ValueError('Oversized scratch descriptor')
        stage=json.loads(stage_path.read_text());source_generation=stage.get('source_generation','')
        if not re.fullmatch(r'[0-9a-f]{24}',source_generation):raise ValueError('Foreign resumed scratch generation')
        directory='_control/work/account-'+source_generation
        if (ref!=directory+'/mapped-stage.json' or stage.get('directory')!=directory
                or stage.get('stage')!='mapped'):raise ValueError('Foreign resumed scratch path')
    work=root/directory
    if work.resolve()!=work or not work.is_dir():raise ValueError('Foreign or missing scratch directory')
    retired_ref=directory+'/scratch-retired.json';retired=root/retired_ref
    if retired.exists():
        previous=json.loads(retired.read_text())
        if previous.get('generation')!=generation:raise ValueError('Scratch already retired for another generation')
        return previous
    targets=[work/'working.duckdb',work/'working.duckdb.wal',work/'spill'];removed=[]
    # Validate every target before deleting any: never follow a substituted path.
    for path in targets:
        if path.is_symlink():raise ValueError('Foreign scratch symlink')
        if path.exists():
            if path.name=='spill':
                if not path.is_dir():raise ValueError('Scratch spill is not a directory')
                members=list(path.rglob('*'))
                if any(p.is_symlink() for p in members):raise ValueError('Foreign spill symlink')
                size=sum(p.stat().st_size for p in members if p.is_file())
            else:
                if not path.is_file():raise ValueError('Scratch database is not a file')
                size=path.stat().st_size
            removed.append({'path':str(path.relative_to(root)),'bytes':size})
    for path in targets:
        if path.is_dir():shutil.rmtree(path)
        elif path.exists():path.unlink()
    sync_dir(work)
    report={'status':'owned_scratch_retired_after_successful_parquet_publication',
            'generation':generation,'at_utc':now(),'manifest_path':manifest_ref,
            'manifest_sha256':file_sha(root/manifest_ref),'removed':removed,
            'removed_bytes':sum(x['bytes'] for x in removed),
            'stage_descriptors_and_source_evidence_preserved':True}
    write_json(root,retired_ref,report,config)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('data_root',type=Path)
    p.add_argument('--catalogue',help='Reuse a pinned catalogue relative to data root')
    p.add_argument('--snapshot-only',action='store_true');p.add_argument('--resume-stage',help='Checksum-pinned mapped stage descriptor relative to root');args=p.parse_args();root=args.data_root.resolve()
    config=json.loads((root/'config.json').read_text())
    with preparation_lock(root):
        if args.catalogue:
            ref=args.catalogue
            with gzip.open(inside(root,ref),'rt') as f:cat=json.load(f)
            for item in cat['files']:
                if file_sha(root/item['path'])!=item['sha256']:raise ValueError('Pinned input changed')
        else:cat,ref=snapshot(root,config)
        if not args.snapshot_only:
            result=prepare_catalogue(root,config,cat,ref,resume_stage=args.resume_stage)
            cleanup_successful_scratch(root,result,config)
            print(json.dumps({k:result[k] for k in ('status','manifest_path','canonical_source_records','distinct_accounts','elapsed_seconds')}),flush=True)
if __name__=='__main__':main()
