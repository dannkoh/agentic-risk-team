"""Revised GMX/Binance acquisition scope; pure planning, no source or disk I/O.

Original task/response/checkpoint definitions are never edited by this module.
The caller owns a single writer, durable admission records, and scope catalogues.
"""
from copy import deepcopy
from collections import Counter
import hashlib,json,re

SCOPE='gmx_binance_collection_v1'
DEFERRED='deferred_by_revised_scope'
TERMINAL={'complete','available_response_collected','available_evidence_reused','superseded_by_split'}
STOP_FLAGS=('automatic_account_expansion','additional_history_collection','additional_accounting_collection',
    'indexed_config_collection','direct_rule_history_collection','claim_receipt_collection',
    'targeted_transaction_collection','erc20_boundary_collection','deployment_binding_collection',
    'global_accounting_reuse')
QUERY_KEYS=('protocol','entity','url','dialect','root_field','fields','where','order_by','time_field','start','end',
    'from_block','to_block_exclusive','address','topics','method','payload','specifications','blocks','rpc_method',
    'evidence_kind','transaction_hashes','pagination_record_cap','setters')
DEPENDENCY_REASONS={'executed_change_order_link','position_event_timestamp','meaningful_ordering_gap'}
ADDRESS=re.compile(r'0x[0-9a-fA-F]{40}')
SHA=re.compile(r'[0-9a-f]{64}')


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'))
def fingerprint(value):return hashlib.sha256(canonical(value).encode()).hexdigest()
def enabled(config):return config.get('collection_scope')==SCOPE


def runtime_config(config):
    """A copied configuration; original config and immutable task contexts stay put."""
    result=deepcopy(config)
    if enabled(result):
        result.update({name:False for name in STOP_FLAGS})
        # The old core includes oracles/rates/rules. Existing task priorities
        # remain sufficient after this scope projection removes that backlog.
        result['delivery_core_first']=False
    return result


class Policy:
    def __init__(self,config,market_assets,admissions=()):
        self.enabled=enabled(config)
        self.market_assets={}
        for address,asset in market_assets.items():
            if not isinstance(address,str) or not ADDRESS.fullmatch(address):raise ValueError('Invalid market address')
            key=address.lower()
            if key in self.market_assets and self.market_assets[key]!=asset:raise ValueError('Conflicting market mapping')
            self.market_assets[key]=asset
        self.end=_epoch(config['followup_end_exclusive_utc']) if self.enabled else None
        self.admissions={}
        for admission in admissions:self.register(admission)

    def register(self,admission):
        """Caller registers only AFTER writing this exact selection proof durably."""
        required=('task_id','task_fingerprint','parent_task_id','parent_task_fingerprint','raw_ref','raw_sha256','reason')
        if not all(isinstance(admission.get(k),str) and admission[k] for k in required):raise ValueError('Incomplete dependency admission')
        if (not SHA.fullmatch(admission['task_fingerprint']) or not SHA.fullmatch(admission['parent_task_fingerprint'])
                or not SHA.fullmatch(admission['raw_sha256']) or admission['reason'] not in DEPENDENCY_REASONS):
            raise ValueError('Invalid dependency admission proof')
        previous=self.admissions.get(admission['task_id'])
        if previous and previous['task_fingerprint']!=admission['task_fingerprint']:raise ValueError('Changed admitted task')
        self.admissions[admission['task_id']]=dict(admission)

    def reason(self,task):
        if not self.enabled:return None
        if self.primary(task):return None
        proof=self.admissions.get(task.get('id'))
        if proof and proof.get('reason')=='executed_change_order_link':
            return 'optional_order_snapshots_deferred_existing_execution_links_preserved'
        if proof and proof['task_fingerprint']==fingerprint(task) and dependency_shape(task):return None
        if task.get('entity') in ('blockHeaders','transactions','transactionReceipts','orders'):
            return 'selective_dependency_requires_durable_source_admission'
        if task.get('entity') in ('positionChanges','tradeActions'):
            return 'all_market_or_account_expansion_superseded_by_direct_btc_eth_slices'
        return 'outside_revised_account_activity_acquisition'

    def eligible(self,task):return self.reason(task)is None

    def primary(self,task):
        if not self.enabled:return False
        import gmx_local_v1 as v1
        import gmx_local_v2 as v2
        if task.get('chain_id',42161)!=42161 or type(task.get('chain_id',42161))is not int:return False
        lo,hi=task.get('start'),task.get('end')
        if type(lo)is not int or type(hi)is not int or not 0<=lo<hi<=self.end:return False
        if task.get('source_module')=='gmx_local_v1_scoped':
            from gmx_local_v1_scoped import TOPICS
            return (task.get('protocol')=='v1' and task.get('entity')=='vaultLogs' and task.get('dialect')=='rpc_logs'
                and task.get('address','').lower()==v1.VAULT and task.get('url')==v1.RPC_URL
                and task.get('topics')==[TOPICS] and type(task.get('from_block'))is int
                and type(task.get('to_block_exclusive'))is int and 0<=task['from_block']<task['to_block_exclusive'])
        if (task.get('protocol')=='v1' and task.get('entity')=='vaultLogs' and task.get('dialect')=='rpc_logs'
                and task.get('address','').lower()==v1.VAULT and task.get('url')==v1.RPC_URL
                and task.get('source_module') in (None,'gmx_local_v1') and not task.get('topics')):
            return True  # index token/account are unindexed; preserve the shared Vault query.
        entity=task.get('entity');field={'positionChanges':'market_in','tradeActions':'marketAddress_in'}.get(entity)
        if (not field or task.get('protocol')!='v2' or task.get('dialect')!='squid'
                or task.get('source_module') not in (None,'gmx_local_v2')
                or task.get('url')!=v2.ENDPOINT or task.get('service')!=v2.SERVICE
                or task.get('root_field')!=entity or task.get('count_field')!=entity+'Connection'
                or task.get('order_by')!='id_ASC' or task.get('time_field')!='timestamp'):
            return False
        where=task.get('where') or {};markets=where.get(field)
        if (set(where)!={field,'timestamp_gte','timestamp_lt'} or where['timestamp_gte']!=lo or where['timestamp_lt']!=hi
                or not isinstance(markets,list) or not markets):return False
        return all(isinstance(m,str) and self.market_assets.get(m.lower()) in ('BTC','ETH') for m in markets)


def _epoch(value):
    from gmx_local_v2 import _epoch as parse
    return parse(value)


def dependency_shape(task):
    """Only small source-key or native-order queries can receive admission."""
    import gmx_local_v2 as v2
    if task.get('entity')=='orders' and task.get('protocol')=='v2' and task.get('dialect')=='squid':
        keys=(task.get('where')or{}).get('id_in')
        return (task.get('url')==v2.ENDPOINT and task.get('source_module') in (None,'gmx_local_v2')
            and task.get('root_field')=='orders' and task.get('count_field')=='ordersConnection'
            and task.get('order_by')=='id_ASC' and task.get('start')is None and task.get('end')is None
            and set(task.get('where')or{})=={'id_in'} and isinstance(keys,list) and 0<len(keys)<=100
            and all(isinstance(k,str) and k for k in keys))
    if task.get('source_module')=='gmx_local_headers' and task.get('dialect')=='rpc_headers':
        return isinstance(task.get('blocks'),list) and 0<len(task['blocks'])<=20
    if task.get('source_module')=='gmx_local_transactions' and task.get('dialect')=='rpc_transactions':
        return isinstance(task.get('transaction_hashes'),list) and 0<len(task['transaction_hashes'])<=20
    return False


def select_execution_rows(policy,task,rows):
    """Followup selection only; never filter the raw committed source page."""
    if not policy.primary(task) or task.get('protocol')!='v2':return []
    field='market' if task['entity']=='positionChanges' else 'marketAddress'
    return [row for row in rows if isinstance(row.get(field),str)
        and policy.market_assets.get(row[field].lower()) in ('BTC','ETH')
        and type(row.get('timestamp'))is int and task['start']<=row['timestamp']<task['end']
        and (task['entity']=='positionChanges' or row.get('eventName')=='OrderExecuted')]


def source_dependencies(policy,task,rows):
    """Fresh required links only; no fees/swaps/claims/pool/receipt-per-action fanout."""
    if not policy.primary(task):return []
    if task['protocol']=='v2':
        # The two primary entities retain executed action/state and order keys.
        # Mutable order snapshots are collected only for a demonstrated field or
        # ordering gap, not automatically for every executed action.
        return []
    import gmx_local_v1 as v1
    from gmx_local_v1_scoped import normalize_log
    from gmx_local_headers import related_tasks
    selected=[]
    for raw in rows:
        decoded=normalize_log(task,raw)
        if decoded.get('abi_status')!='matched-retained-historical-signature':continue
        # Key-only updates cannot yet be assigned to an index token; their
        # timestamps remain required until joined. Pool/price/cash logs don't.
        if (decoded.get('event_name') in v1.POSITION_EVENTS and
                (decoded.get('decision_asset') in ('BTC','ETH') or 'indexToken' not in decoded)):
            selected.append(raw)
    return related_tasks(task,selected)


def dependency_admission(policy,parent,child,raw_ref,raw_sha256,*,reason,rows=None,gap_id=None):
    """Caller supplies an already validated source page / ordering-gap decision.

    This records scope provenance, not a substitute for raw checksum replay.
    Normally child is produced by source_dependencies; explicit ordering-gap
    proposals may use the existing targeted transaction adapter instead.
    """
    if not policy.primary(parent) or not dependency_shape(child):raise ValueError('Not a required-source dependency')
    if reason in ('executed_change_order_link','position_event_timestamp'):
        if rows is None:raise ValueError('Required dependency must bind original validated rows')
        proposals=source_dependencies(policy,parent,rows)
        if reason=='executed_change_order_link':
            from gmx_local_v2 import related_tasks
            wanted=set((child.get('where')or{}).get('id_in',[]))
            selected=[row for row in select_execution_rows(policy,parent,rows) if row.get('orderKey') in wanted]
            proposals=[candidate for candidate in related_tasks(parent,selected) if candidate['entity']=='orders']
        # Preserve an existing task's descriptive context while proving that
        # its exact immutable query was generated by these selected rows.
        query = lambda item: fingerprint({key:item.get(key) for key in QUERY_KEYS})
        if not any(query(proposed)==query(child) for proposed in proposals):
            raise ValueError('Dependency is not generated by selected original source rows')
    elif reason=='meaningful_ordering_gap':
        if not isinstance(gap_id,str) or not gap_id:raise ValueError('Targeted ordering evidence needs an explicit gap identifier')
    record={'task_id':child['id'],'task_fingerprint':fingerprint(child),
        'parent_task_id':parent['id'],'parent_task_fingerprint':fingerprint(parent),
        'raw_ref':raw_ref,'raw_sha256':raw_sha256,'reason':reason,'collection_scope':SCOPE,
        'source_scope_complete':False,'requires_original_source_replay':True}
    if gap_id is not None:record['ordering_gap_id']=gap_id
    # Validate without prematurely changing the caller's durable admissions.
    check=Policy({'collection_scope':None},{})
    check.register(record)
    return record


def checkpoint_transition(task,checkpoint,reason,at_utc):
    """Optional caller-written CP projection; terminal source evidence is unchanged."""
    cp=deepcopy(checkpoint)
    if cp.get('status') in TERMINAL or cp.get('status')==DEFERRED:return cp
    if cp.get('task_id') not in (None,task['id']):raise ValueError('Checkpoint task differs')
    if cp.get('task_fingerprint') not in (None,fingerprint(task)):raise ValueError('Checkpoint immutable task differs')
    old=cp.get('status','pending')
    cp.update(task_id=task['id'],task_fingerprint=fingerprint(task),status=DEFERRED)
    cp['revised_scope']={'scope':SCOPE,'reason':reason,'prior_status':old,'at_utc':at_utc,
        'source_completion_changed':False}
    return cp


def project_tasks(tasks,policy,emit_deferred,checkpoint_status=None):
    """One iterable pass; selected task bodies and compact duplicate hashes only.

    Caller streams inventory then journal with existing valid-tail semantics.
    Duplicate query changes raise even for excluded tasks. Last definition wins,
    matching load_tasks. No CP files are inspected unless a callback is supplied.
    The catalogue's disposition is NOT the existing checkpoint's source status.
    """
    selected={};seen={};reasons={};occurrences=0;duplicates=0
    for task in tasks:
        if not isinstance(task,dict) or not isinstance(task.get('id'),str) or not task['id']:raise ValueError('Invalid task definition')
        ident=task['id'];sig=fingerprint({key:task.get(key) for key in QUERY_KEYS});occurrences+=1
        if ident in seen:
            duplicates+=1
            if seen[ident]!=sig:raise ValueError('Task ID collision with different query: '+ident)
        seen[ident]=sig
        reason=policy.reason(task)
        if reason is None:selected[ident]=task;reasons.pop(ident,None)
        else:selected.pop(ident,None);reasons[ident]=reason
    counts=Counter()
    for ident,reason in reasons.items():
        status=checkpoint_status(ident) if checkpoint_status else None
        record={'task_id':ident,'task_query_sha256':seen[ident],'scope_disposition':DEFERRED,
            'reason':reason,'collection_scope':SCOPE,'prior_status':status if status is not None else 'not_loaded',
            'checkpoint_unchanged':True,'source_completion_claim':False}
        emit_deferred(record);counts[reason]+=1
    return list(selected.values()),{'input_task_occurrences':occurrences,'unique_original_tasks':len(seen),
        'duplicate_definitions_checked':duplicates,'selected_tasks':len(selected),'excluded_task_definitions':len(reasons),
        'excluded_by_reason':dict(counts),'excluded_source_status_not_inferred':True,
        'original_inventory_and_checkpoints_changed':False,'network_requests':0}
