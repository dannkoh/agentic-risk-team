"""Schema/ABI grounded V2 accounting tasks; no transport or destination writes.

Native observations are evidence, not a reconstructed custody balance or a proof
that this EventEmitter and these implementations apply to every historical era.
"""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

import gmx_local_v2 as v2
from gmx_local_cohort import account_batches
from gmx_local_oracles import EMITTER, RPC_URL
from gmx_local_rules import hexhash
from gmx_local_v1 import adaptive_span, validate_logs as validate_native_logs

MODULE = 'gmx_local_v2_accounting'
START = '2023-07-01T00:00:00Z'
GRAPH_SPECS = {
    'claimActions': ('ClaimAction', 'charges_and_claims', 'timestamp'),
    'multichainFundingSendEvents': ('MultichainFundingSendEvent', 'cash_movements', 'timestamp'),
    'multichainSamechainFundingEvents': ('MultichainSamechainFundingEvent', 'cash_movements', 'timestamp'),
    'multichainFundingReceiveEvents': ('MultichainFundingReceiveEvent', 'cash_movements', None),
}
SOURCE_FILES = (
    '.local/gmx-audit/v2/evidence/reused-EventEmitter.sol',
    '.local/gmx-audit/v2/evidence/reused-EventUtils.sol',
    '.local/gmx-audit/v2/decode.py',
    '.local/gmx-audit/v2/receipts.json',
    '.local/gmx-audit/v2/decoded-events.json',
    '.local/gmx-recovery/accounts/btc-crosschain-funding-sends.json',
    '.local/gmx-recovery/accounts/btc-crosschain-funding-receives.json',
    '.local/gmx-recovery/rules-charges/eth2023-market-utils.sol',
)
LIMITATIONS = [
    'candidate_EventEmitter_only_deployment_and_controller_regimes_unverified',
    'address_topic_match_is_not_automatically_a_custody_flow_or_account_role',
    'source_log_values_and_native_order_do_not_reconstruct_complete_account_cash',
    'initial_balances_and_silent_direct_storage_writes_remain_unresolved',
    'observed_state_updates_require_regime_formulas_before_hypothetical_valuation',
    'block_association_does_not_allocate_unkeyed_keeper_fees_between_orders',
    'native_ETH_and_ERC20_custody_movements_outside_EventEmitter_not_collected_here',
    'current_indexed_receive_status_is_not_historical_public_availability',
]
MARKET_EVENTS = (
    'FundingFeeAmountPerSizeUpdated', 'ClaimableFundingAmountPerSizeUpdated',
    'CumulativeBorrowingFactorUpdated', 'PoolAmountUpdated',
    'SwapImpactPoolAmountUpdated', 'PositionImpactPoolAmountUpdated',
    'PositionImpactPoolDistributed', 'OpenInterestUpdated',
    'OpenInterestInTokensUpdated', 'CollateralSumUpdated', 'Funding', 'Borrowing',
    'TotalPendingImpactAmountUpdated', 'LentPositionImpactPoolAmountUpdated',
)
VIRTUAL_EVENTS = ('VirtualSwapInventoryUpdated', 'VirtualPositionInventoryUpdated')
BLOCK_EVENTS = (
    'OrderExecuted', 'PositionFeesCollected', 'PositionFeesInfo',
    'KeeperExecutionFee', 'InsolventClose', 'SwapFeesCollected',
)
BLOCK_BUCKET_SPAN = 10000


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _schema_path(config):
    return v2._resolve(Path(config['data_root']) / 'manifests/schemas/v2-preflight',
                       'schema.json.gz', config.get('v2_schema_path'))


def _address_topic(address):
    if not isinstance(address, str) or not re.fullmatch(r'0x[0-9a-fA-F]{40}', address):
        raise ValueError('Expected an exact native 20-byte address')
    return '0x' + address[2:].lower().rjust(64, '0')


# These canonical tuples are exactly EventUtils.EventLogData in the retained ABI.
_TUPLE = '(' + ','.join('((string,' + t + ')[],(string,' + t + '[])[])'
                        for t in ('address', 'uint256', 'int256', 'bool', 'bytes32', 'bytes', 'string')) + ')'
ABI_SIGNATURES = {hexhash(('EventLog' + suffix + '(address,string,string,' +
                         'bytes32,' * count + _TUPLE + ')').encode()): count + 2
                  for suffix, count in (('', 0), ('1', 1), ('2', 2))}


def decode_event(log):
    """Decode all three retained EventEmitter ABIs without changing raw topics."""
    topics = log.get('topics', [])
    if not topics or ABI_SIGNATURES.get(topics[0].lower()) != len(topics):
        raise ValueError('Unsupported EventEmitter ABI signature/topic count')
    data = bytes.fromhex(log['data'][2:])
    def word(p):
        if p < 0 or p % 32 or p + 32 > len(data):
            raise ValueError('ABI word exceeds data')
        return int.from_bytes(data[p:p + 32], 'big')
    def dynamic(p):
        size = word(p)
        if p + 32 + size > len(data):
            raise ValueError('ABI dynamic length exceeds data')
        return data[p + 32:p + 32 + size]
    def scalar(kind, p):
        n = word(p)
        if kind == 'address':
            if n >= 1 << 160: raise ValueError('Nonzero address padding')
            return '0x' + data[p + 12:p + 32].hex()
        if kind == 'uint': return str(n)
        if kind == 'int': return str(n - (1 << 256) if n >= 1 << 255 else n)
        if kind == 'bool':
            if n not in (0, 1): raise ValueError('Invalid ABI bool')
            return bool(n)
        return '0x' + data[p:p + 32].hex()
    name = dynamic(word(32)).decode('utf-8')
    if hexhash(name.encode()) != topics[1].lower():
        raise ValueError('Event-name topic disagrees with decoded name')
    result = {'name': name, 'msgSender': scalar('address', 0), 'items': {}, 'arrayItems': {}}
    ed = word(64)
    for index, kind in enumerate(('address', 'uint', 'int', 'bool', 'bytes32', 'bytes', 'string')):
        group = ed + word(ed + 32 * index)
        for is_array in (False, True):
            array = group + word(group + 32 * int(is_array))
            size = word(array)
            if size > 512: raise ValueError('ABI item count exceeds bound')
            for i in range(size):
                pair = array + 32 + word(array + 32 + 32 * i)
                key = dynamic(pair + word(pair)).decode('utf-8')
                target = result['arrayItems' if is_array else 'items']
                if key in target: raise ValueError('Duplicate ABI item key')
                def value(base, p):
                    if kind in ('bytes', 'string'):
                        raw = dynamic(base + word(p))
                        return '0x' + raw.hex() if kind == 'bytes' else raw.decode('utf-8')
                    return scalar(kind, p)
                if is_array:
                    values = pair + word(pair + 32)
                    length = word(values)
                    if length > 512: raise ValueError('ABI value count exceeds bound')
                    target[key] = [value(values + 32, values + 32 + 32 * j) for j in range(length)]
                else:
                    target[key] = value(pair, pair + 32)
    return result


@lru_cache(maxsize=4)
def _evidence(reference_root):
    root = Path(reference_root)
    sources = [{'path': str(root / rel), 'sha256': hashlib.sha256((root / rel).read_bytes()).hexdigest()}
               for rel in SOURCE_FILES]
    emitter = (root / SOURCE_FILES[0]).read_text()
    if any('event EventLog' + suffix + '(' not in emitter for suffix in ('', '1', '2')):
        raise ValueError('Retained EventEmitter ABI declarations missing')
    logs = [log for receipt in json.loads((root / SOURCE_FILES[3]).read_text())
            for log in receipt['logs'] if log['address'].lower() == EMITTER]
    expected = {(x['ref']['transactionHash'].lower(), x['ref']['logIndex']): x
                for x in json.loads((root / SOURCE_FILES[4]).read_text())}
    catalog = {}
    for log in logs:
        event = decode_event(log)
        prior = expected.get((log['transactionHash'].lower(), int(log['logIndex'], 16)))
        if prior and any(event[k] != prior[k] for k in ('name', 'items', 'arrayItems')):
            raise ValueError('Native decoder differs from retained independent audit')
        item = catalog.setdefault(event['name'], {'observed_logs': 0, 'topic_counts': set()})
        item['observed_logs'] += 1
        item['topic_counts'].add(len(log['topics']))
        if event['name'] in MARKET_EVENTS:
            if _address_topic(event['items']['market']) != log['topics'][2].lower():
                raise ValueError('Market filter topic not corroborated')
    for name in MARKET_EVENTS + VIRTUAL_EVENTS + BLOCK_EVENTS:
        if name not in catalog:
            raise ValueError('Named event lacks retained native proof: ' + name)
    for item in catalog.values(): item['topic_counts'] = sorted(item['topic_counts'])
    sends = json.loads((root / SOURCE_FILES[5]).read_text())['rows']
    receives = json.loads((root / SOURCE_FILES[6]).read_text())['data']['rows']
    if {x['id'] for x in sends} != {x['id'] for x in receives}:
        raise ValueError('Retained funding send/receive ID relation disagrees')
    return {'sources': sources, 'events': catalog, 'native_logs_verified': len(logs),
            'funding_receive_join_ids_verified': len(receives)}


def describe(config):
    if config.get('chain_id', 42161) != 42161:
        raise ValueError('Accounting adapter supports Arbitrum One only')
    return {**deepcopy(_evidence(str(Path(config['reference_root']).resolve()))),
            'schema_path': str(_schema_path(config)), 'limitations': LIMITATIONS,
            'full_account_cash_reconstructed': False, 'full_historical_deployment_coverage': False,
            'address_queries': 'Both custom topic positions at the candidate EventEmitter; address role is decoded, not presumed',
            'order_frozen_note': 'Generic address-topic retrieval retains this if emitted there; no retained named-event sample certifies its coverage',
            'block_supplements': {'events': BLOCK_EVENTS, 'fixed_bucket_blocks': BLOCK_BUCKET_SPAN,
                'reason': 'These named events lack an indexed trading-account address; other account events use batched address queries',
                'source_scope': 'known_EventEmitter_named_events_only_no_receipt_per_row'}}


def _periods(config):
    start, stop = v2._epoch(START), v2._epoch(config['followup_end_exclusive_utc'])
    a, b = v2._epoch(config['study_start_utc']), v2._epoch(config['study_end_exclusive_utc'])
    if not a < b <= stop: raise ValueError('Invalid frozen accounting interval')
    for lo, hi in v2._periods(start, stop, monthly=True):
        points = sorted({lo, hi, *[x for x in (a, b) if lo < x < hi]})
        yield from zip(points, points[1:])


def _graph_task(config, entity, where, lo=None, hi=None):
    path = _schema_path(config)
    types = v2._schema(str(path))
    typename, table, time_field = GRAPH_SPECS[entity]
    roots = {f['name'] for f in types['Query']['fields']}
    fields = [f['name'] for f in types[typename]['fields'] if v2._leaf(f['type'])['kind'] in ('SCALAR', 'ENUM')]
    where = deepcopy(where)
    if time_field:
        if lo is None or hi is None or lo >= hi: raise ValueError('Timed accounting query must be bounded')
        where.update({time_field + '_gte': lo, time_field + '_lt': hi})
    filters = {f['name'] for f in types[typename + 'WhereInput']['inputFields']}
    if entity not in roots or entity + 'Connection' not in roots or not set(where) | {'id_gt'} <= filters:
        raise ValueError('Accounting query is unsupported by retained schema')
    task = {'protocol': 'v2', 'source_module': MODULE, 'entity': entity, 'table': table,
            'service': v2.SERVICE, 'url': v2.ENDPOINT, 'dialect': 'squid', 'root_field': entity,
            'count_field': entity + 'Connection', 'fields': fields, 'where': where,
            'order_by': 'id_ASC', 'page_size': 500, 'time_field': time_field,
            'start': lo, 'end': hi, 'asset': None, 'scope': 'cohort_accounting_history' if time_field else 'related_current_funding_receive_record',
            'priority': 16, 'schema_path': str(path),
            'scalar_types': {f['name']: v2._leaf(f['type'])['name'] for f in types[typename]['fields'] if f['name'] in fields},
            'study_end': v2._epoch(config['study_end_exclusive_utc']),
            'followup_end': v2._epoch(config['followup_end_exclusive_utc']),
            'accounting_config': {k: config[k] for k in ('data_root', 'reference_root', 'study_start_utc', 'study_end_exclusive_utc', 'followup_end_exclusive_utc')},
            'quality_limitations': LIMITATIONS}
    if config.get('v2_schema_path'): task['accounting_config']['v2_schema_path'] = config['v2_schema_path']
    task['id'] = 'v2:' + entity + ':' + v2._digest({'where': where, 'fields': fields, 'url': v2.ENDPOINT})
    return task


def _native_task(config, entity, topics, lo, hi, *, exact_block=None, table='accounting_native_events'):
    info = _evidence(str(Path(config['reference_root']).resolve()))
    task = {'protocol': 'v2', 'source_module': MODULE, 'chain_id': 42161,
            'entity': entity, 'table': table, 'service': 'arbitrum-public-rpc', 'url': RPC_URL,
            'dialect': 'rpc_logs', 'address': EMITTER, 'topics': topics,
            'start': lo, 'end': hi, 'time_field': 'timestamp', 'order_by': 'native-log-order',
            'scope': 'candidate_emitter_accounting' if exact_block is None else 'observed_gmx_action_block_accounting_not_order_allocated',
            'priority': 17 if exact_block is None else 14,
            'initial_block_span': 1000, 'maximum_block_span': 100000, 'target_response_bytes': 2_000_000,
            'source_evidence': info['sources'][:5], 'quality_limitations': LIMITATIONS,
            'historical_deployment_applicability_verified': False,
            'accounting_config': {k: config[k] for k in ('data_root', 'reference_root', 'study_start_utc', 'study_end_exclusive_utc', 'followup_end_exclusive_utc')}}
    if exact_block is not None:
        if isinstance(exact_block, bool) or not isinstance(exact_block, int) or exact_block < 0:
            raise ValueError('Native exact-block task requires nonnegative integer')
        task.update(from_block=exact_block, to_block_exclusive=exact_block + 1)
    task['id'] = 'v2:' + entity + ':' + v2._digest({k: task.get(k) for k in ('url', 'address', 'topics', 'start', 'end', 'from_block', 'to_block_exclusive')})
    return task


def account_tasks(config, accounts):
    """Use the caller's durable address batches; never exclude concurrent markets."""
    describe(config)
    result = []
    for batch in account_batches(accounts):
        native_topics = sorted({_address_topic(x) for x in batch['account_in']})
        for lo, hi in _periods(config):
            for entity in ('claimActions', 'multichainFundingSendEvents', 'multichainSamechainFundingEvents'):
                result.append(_graph_task(config, entity, {'account_in': batch['account_in']}, lo, hi))
            # ABI proves both topic positions exist. No assumed event-name list
            # can silently omit a newer refund or frozen-order event.
            result.append(_native_task(config, 'accountingAddressEvents', [list(ABI_SIGNATURES), None, native_topics], lo, hi))
            result.append(_native_task(config, 'accountingAddressEvents', [list(ABI_SIGNATURES), None, None, native_topics], lo, hi))
    return result


def market_tasks(config, market_addresses):
    markets = sorted({x for x in market_addresses})
    for market in markets: _address_topic(market)
    result = []
    for offset in range(0, len(markets), 100):
        topics = [list(ABI_SIGNATURES), [hexhash(n.encode()) for n in MARKET_EVENTS],
                  sorted({_address_topic(m) for m in markets[offset:offset + 100]})]
        for lo, hi in _periods(config):
            result.append(_native_task(config, 'marketAccountingUpdates', topics, lo, hi, table='market_state'))
    return result


def initial_tasks(config, market_addresses=None):
    """Shared state and virtual inventory; callers add cohort market dependencies."""
    describe(config)
    if market_addresses is None:
        mapping = v2.market_definitions(config, Path(config['data_root']) / 'manifests/schemas/v2-preflight')
        market_addresses = [m['id'] for m in mapping if m['asset'] in config.get('decision_assets', ['BTC', 'ETH'])]
    result = market_tasks(config, market_addresses)
    # Virtual inventory is shared across markets. Do not filter to the market
    # that emitted an update and thereby miss another market's shared update.
    for lo, hi in _periods(config):
        result.append(_native_task(config, 'virtualInventoryUpdates',
            [list(ABI_SIGNATURES), [hexhash(n.encode()) for n in VIRTUAL_EVENTS]], lo, hi, table='market_state'))
    return result


def block_tasks(config, rows):
    blocks = set()
    for row in rows:
        raw = next((row[k] for k in ('block', 'blockNumber', 'block_number', 'source_block_number')
                    if row.get(k) is not None), None)
        if raw is None: continue
        if isinstance(raw, str):
            if re.fullmatch(r'0x[0-9a-fA-F]+', raw): raw = int(raw, 16)
            elif re.fullmatch(r'[0-9]+', raw): raw = int(raw)
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
            raise ValueError('Observed action block must be an exact nonnegative integer')
        blocks.add(raw)
    if not blocks:
        return []
    # Fixed global buckets, rather than per-page clusters, make overlap exactly
    # reusable as the population grows. The final bucket must never exceed the
    # frozen end; reuse the driver's already verified timestamp/block boundary.
    end = v2._epoch(config['followup_end_exclusive_utc'])
    path = Path(config['data_root']) / f'checkpoints/blocks/{end}.json'
    if not path.is_file():
        raise ValueError('Prime the frozen followup block boundary before accounting block tasks')
    bound = json.loads(path.read_text())
    upper = bound.get('block')
    if bound.get('timestamp') != end or isinstance(upper, bool) or not isinstance(upper, int) or upper < 0:
        raise ValueError('Invalid frozen followup block boundary')
    if any(block >= upper for block in blocks):
        raise ValueError('Observed activity block is outside frozen followup')
    result = []
    for lo in sorted({block // BLOCK_BUCKET_SPAN * BLOCK_BUCKET_SPAN for block in blocks}):
        task = _native_task(config, 'accountingActionBlockEvents',
            [list(ABI_SIGNATURES), [hexhash(n.encode()) for n in BLOCK_EVENTS]],
            0, end, exact_block=lo)
        task.update(to_block_exclusive=min(lo + BLOCK_BUCKET_SPAN, upper),
            initial_block_span=BLOCK_BUCKET_SPAN, maximum_block_span=BLOCK_BUCKET_SPAN,
            scope='observed_activity_bucket_named_accounting_events_not_order_allocated',
            block_bucket_span=BLOCK_BUCKET_SPAN,
            block_limit_source=str(path), selected_block_membership_is_not_order_allocation=True)
        task['id'] = 'v2:accountingActionBlockEvents:' + v2._digest({k: task.get(k) for k in
            ('url', 'address', 'topics', 'start', 'end', 'from_block', 'to_block_exclusive')})
        result.append(task)
    return result


def activity_related_tasks(task, rows, config):
    return block_tasks(config, rows) if task.get('protocol') == 'v2' and task.get('entity') == 'positionChanges' else []


def related_tasks(task, rows):
    config = task['accounting_config']
    if task['entity'] == 'multichainFundingSendEvents':
        keys = sorted({row['id'] for row in rows})
        return [_graph_task(config, 'multichainFundingReceiveEvents', {'id_in': keys[i:i + 100]})
                for i in range(0, len(keys), 100)]
    if task['entity'] == 'accountingAddressEvents':
        return block_tasks(config, rows)
    return []


def validate_logs(task, logs, start, end):
    validate_native_logs(task, logs, start, end)
    for log in logs:
        for index, wanted in enumerate(task['topics']):
            if wanted is None: continue
            allowed = wanted if isinstance(wanted, list) else [wanted]
            if len(log['topics']) <= index or log['topics'][index].lower() not in {x.lower() for x in allowed}:
                raise ValueError('Accounting log does not match its exact topic filter')
        decode_event(log)


def normalize_log(task, log):
    event = decode_event(log)
    items = event['items']
    result = deepcopy(log)
    for key in ('blockNumber', 'transactionIndex', 'logIndex', 'blockTimestamp'):
        if isinstance(result.get(key), str) and result[key].startswith('0x'):
            result[key + '_hex'] = result[key]
            result[key] = int(result[key], 16)
    name = event['name']
    logical = ('position_events' if name in ('PositionIncrease', 'PositionDecrease') else
               'orders' if name.startswith('Order') else 'market_state' if name in MARKET_EVENTS + VIRTUAL_EVENTS else
               'cash_movements' if name.startswith('MultichainTransfer') else
               'charges_and_claims' if name in ('PositionFeesCollected', 'PositionFeesInfo',
                   'KeeperExecutionFee', 'ExecutionFeeRefund', 'InsolventClose', 'SwapFeesCollected',
                   'ClaimableFundingUpdated', 'FundingFeesClaimed', 'CollateralClaimed',
                   'ClaimableCollateralUpdated', 'AffiliateRewardUpdated', 'ClaimableFeeAmountUpdated',
                   'ClaimableUiFeeAmountUpdated') else 'unclassified_native_event')
    result.update(event_name=name, source_entity=task['entity'],
        event_fields_raw_json=_canonical(items), event_array_fields_raw_json=_canonical(event['arrayItems']),
        event_msg_sender=event['msgSender'], logical_table=logical,
        account=items.get('account', items.get('trader')), receiver=items.get('receiver'),
        account_canonical=(items.get('account', items.get('trader')) or '').lower() or None,
        market=items.get('market'), token=items.get('token', items.get('collateralToken')),
        order_key=items.get('orderKey', items.get('key') if name.startswith('Order') else None),
        position_key=items.get('positionKey'), native_source_id=f"42161:{log['transactionHash'].lower()}:{int(log['logIndex'], 16)}",
        block_number=int(log['blockNumber'], 16), block_hash=log['blockHash'].lower(),
        transaction_hash=log['transactionHash'].lower(), transaction_index=int(log['transactionIndex'], 16),
        log_index=int(log['logIndex'], 16), native_log_order_available=True,
        timestamp=None, block_timestamp=None, timestamp_status='pending_hash_verified_block_header_join',
        historical_deployment_applicability_verified=False, complete_account_cash_reconstructed=False,
        fee_observation_kind='collected' if name in ('PositionFeesCollected', 'SwapFeesCollected') else 'info_not_collected' if name == 'PositionFeesInfo' else None,
        accounting_allocation_verified=False)
    # Stable typed access to raw checkpoints; all uint256/int256 values stay text.
    for key in ('sizeInUsd', 'sizeInTokens', 'collateralAmount', 'borrowingFactor',
                'fundingFeeAmountPerSize', 'longTokenClaimableFundingAmountPerSize',
                'shortTokenClaimableFundingAmountPerSize', 'nextValue', 'value', 'delta',
                'latestFundingFeeAmountPerSize', 'latestLongTokenClaimableFundingAmountPerSize',
                'latestShortTokenClaimableFundingAmountPerSize', 'borrowingFeeAmount',
                'fundingFeeAmount', 'executionFeeAmount', 'refundFeeAmount', 'uiFeeAmount'):
        result['event_' + key + '_raw'] = items.get(key)
    return result


def normalise_row(task, row):
    if task['dialect'] == 'rpc_logs': return normalize_log(task, row)
    result = v2.normalise_row(task, row)
    if task['entity'] == 'claimActions':
        # Exact reuse of existing normalization: uniform source IDs across old
        # market-filtered and new account-filtered claim observations.
        return result
    result.update(movement_kind=row.get('operation'), source_amount_unit='token_smallest_unit',
        complete_account_cash_reconstructed=False, historical_publication_timestamp=None,
        expected_amount_is_received_amount=False)
    if task['entity'] == 'multichainFundingReceiveEvents':
        result.update(source_record_is_mutable_receive_status=True,
            received_before_followup=(row['receivedTimestamp'] < task['followup_end']) if row.get('receivedTimestamp') is not None else None,
            delivered_before_followup=(row['deliveredTimestamp'] < task['followup_end']) if row.get('deliveredTimestamp') is not None else None)
    return result


connection_payload = v2.connection_payload
connection_page = v2.connection_page
