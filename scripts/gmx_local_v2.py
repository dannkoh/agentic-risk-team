#!/usr/bin/env python3
"""Declarative GMX V2 extraction and lossless normalization; no network transport.

The caller owns durable paging, count checks, request pacing, disk limits and raw
commit/normalization transactions. Tasks retain original case for source filters.
ID keysets are extraction cursors, never an accounting order or a chain log ID.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import re

from gmx_download import FIELDS as TRADE_ACTION_FIELDS

ENDPOINT = 'https://gmx.squids.live/gmx-synthetics-arbitrum:prod/api/graphql'
SERVICE = 'gmx-squid'
UTC = timezone.utc
# Verified index identities, not collateral tickers. The BTC synthetic token and
# WBTC collateral are distinct; some historical mappings may index WBTC itself.
INDEX_ASSETS = {
    '0x47904963fc8b2340414262125af798b9655e58cd': 'BTC',
    '0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f': 'BTC',
    '0x82af49447d8a07e3bd95bd0d56f35241523fbab1': 'ETH',
}
# These are observed indexer bounds, not asserted contract deployment dates.
FIRST_ACTIVITY_DAY = '2023-07-13T00:00:00Z'
FIRST_MARKET_HISTORY_DAY = '2023-07-04T00:00:00Z'
REPRESENTATIVE_DAYS = ('2023-07-13', '2023-08-08', '2024-04-12',
                       '2024-08-05', '2025-01-24', '2026-09-12')
SPECS = {
    'tradeActions': ('TradeAction', 'orders', 'timestamp'),
    'positionChanges': ('PositionChange', 'position_events', 'timestamp'),
    'orders': ('Order', 'orders', None),
    'positionFeesEntities': ('PositionFeesEntity', 'charges_and_claims', None),
    'claimActions': ('ClaimAction', 'charges_and_claims', 'timestamp'),
    'swapInfos': ('SwapInfo', 'cash_movements', None),
    'swapFeesInfos': ('SwapFeesInfo', 'charges_and_claims', None),
    'prices': ('Price', 'oracle_observations', 'snapshotTimestamp'),
    'fundingRateSnapshots': ('FundingRateSnapshot', 'market_state', 'snapshotTimestamp'),
    'borrowingRateSnapshots': ('BorrowingRateSnapshot', 'market_state', 'snapshotTimestamp'),
    'fundingBalanceOiSnapshots': ('FundingBalanceOiSnapshot', 'market_state', 'snapshotTimestamp'),
    'markets': ('Market', 'market_definitions', None),
    'marketInfos': ('MarketInfo', 'market_state', None),
    'onChainSettings': ('OnChainSetting', 'risk_parameters', None),
}


def _read_json(path):
    path = Path(path)
    with (gzip.open(path, 'rt') if path.suffix == '.gz' else path.open()) as stream:
        return json.load(stream)


def _resolve(schema_dir, filename, override=None):
    if override:
        path = Path(override).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        return path
    directory = Path(schema_dir).expanduser().resolve()
    names = [filename, 'v2-' + filename]
    for name in names:
        path = directory / name
        if path.is_file():
            return path
    candidates = [p for name in names for p in directory.rglob(name)]
    if len(candidates) != 1:
        raise ValueError(f'Expected one V2 {filename} under {directory}; found {len(candidates)}')
    return candidates[0]


@lru_cache(maxsize=8)
def _schema(path):
    data = _read_json(path)
    if data.get('errors'):
        raise ValueError('Saved V2 schema contains GraphQL errors')
    schema = data.get('data', data).get('__schema')
    if not schema or not schema.get('types'):
        raise ValueError('A full saved V2 introspection schema is required')
    return {item['name']: item for item in schema['types']}


def _leaf(type_ref):
    while type_ref.get('ofType'):
        type_ref = type_ref['ofType']
    return type_ref


def _selected_fields(types, entity):
    typename = SPECS[entity][0]
    if typename not in types:
        raise ValueError(f'V2 schema has no {typename}')
    fields = [f['name'] for f in types[typename]['fields']
              if _leaf(f['type'])['kind'] in ('SCALAR', 'ENUM')]
    if entity == 'tradeActions':
        fields = [f for f in TRADE_ACTION_FIELDS if f in fields] + [
            f for f in fields if f not in TRADE_ACTION_FIELDS]
    if 'id' not in fields:
        raise ValueError(f'V2 {entity} has no source ID')
    return fields


def _epoch(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Configuration timestamps must have an explicit UTC offset')
    if parsed.utcoffset() != timedelta(0):
        raise ValueError('Configuration dates must be UTC')
    return int(parsed.timestamp())


def _iso(value):
    return datetime.fromtimestamp(value, UTC).isoformat().replace('+00:00', 'Z')


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:24]


def _periods(start, end, monthly=False):
    while start < end:
        date = datetime.fromtimestamp(start, UTC)
        if monthly:
            following = datetime(date.year + (date.month == 12),
                                 date.month % 12 + 1, 1, tzinfo=UTC)
        else:
            following = datetime(date.year, date.month, date.day, tzinfo=UTC) + timedelta(days=1)
        stop = min(end, int(following.timestamp()))
        yield start, stop
        start = stop


def market_definitions(config, schema_dir):
    """Union the saved full indexed mapping with optional verified older mappings.

    Listing status is deliberately ignored. Conflicting index/collateral mappings
    fail planning instead of silently assigning the current mapping to history.
    Extra mappings must be explicitly supplied in config.v2_historical_market_paths.
    """
    primary = _resolve(schema_dir, 'market-status.response.json.gz',
                       config.get('v2_market_mapping_path'))
    paths = [primary] + [Path(x).expanduser().resolve()
                         for x in config.get('v2_historical_market_paths', [])]
    merged = {}
    for path in paths:
        data = _read_json(path)
        if isinstance(data, dict):
            if data.get('errors'):
                raise ValueError(f'Market evidence has errors: {path}')
            data = data.get('data', data).get('markets')
        if not isinstance(data, list):
            raise ValueError(f'No market list in {path}')
        for raw in data:
            row = {
                'id': raw.get('id', raw.get('marketTokenAddress')),
                'indexToken': raw.get('indexToken', raw.get('indexTokenAddress')),
                'longToken': raw.get('longToken', raw.get('longTokenAddress')),
                'shortToken': raw.get('shortToken', raw.get('shortTokenAddress')),
            }
            if not all(isinstance(v, str) and re.fullmatch(r'0x[0-9a-fA-F]{40}', v)
                       for v in row.values()):
                raise ValueError(f'Malformed market mapping in {path}: {row}')
            key = row['id'].lower()
            if key in merged:
                prior = merged[key]
                if any(prior[f].lower() != row[f].lower() for f in row):
                    raise ValueError(f'Historical market mapping conflict for {row["id"]}')
                prior['source_references'].append(str(path))
            else:
                merged[key] = {**row, 'source_references': [str(path)],
                               'asset': INDEX_ASSETS.get(row['indexToken'].lower()),
                               'active_interval_verified': False}
    rows = sorted(merged.values(), key=lambda row: row['id'])
    for asset in config.get('decision_assets', ['BTC', 'ETH']):
        if asset not in ('BTC', 'ETH'):
            raise ValueError(f'Unsupported decision-asset identity: {asset}')
        if not any(row['asset'] == asset for row in rows):
            raise ValueError(f'No verified index-token market mapping for {asset}')
    return rows


def _task(schema_path, entity, where, *, start=None, end=None, scope,
          asset=None, priority=30, page_size=500, context=None):
    types = _schema(str(schema_path))
    typename, table, time_field = SPECS[entity]
    selected = _selected_fields(types, entity)
    where = deepcopy(where)
    if time_field is not None and start is not None:
        if end is None or start >= end:
            raise ValueError('Time-bounded tasks need start < end')
        where[time_field + '_gte'] = start
        where[time_field + '_lt'] = end
    elif time_field is not None:
        raise ValueError(f'Unbounded history task prohibited: {entity}')
    task = {
        'protocol': 'v2', 'entity': entity, 'table': table, 'service': SERVICE,
        'url': ENDPOINT, 'dialect': 'squid', 'root_field': entity,
        'fields': selected, 'where': where, 'order_by': 'id_ASC',
        'page_size': page_size, 'time_field': time_field,
        'start': start, 'end': end, 'scope': scope, 'asset': asset,
        'priority': priority, 'count_field': entity + 'Connection',
        'schema_path': str(schema_path),
        'scalar_types': {f['name']: _leaf(f['type']).get('name')
                         for f in types[typename]['fields'] if f['name'] in selected},
        'native_order_verified': False,
    }
    if context:
        task.update(context)
    # No parent/page ID in this key: identical deterministic key batches can be
    # reused when tradeActions and positionChanges discover the same orders.
    task['id'] = 'v2:' + entity + ':' + _digest({
        'where': where, 'fields': selected, 'url': ENDPOINT})
    validate_task(task, schema_path)
    return task


def validate_task(task, schema_dir):
    """Reject incompatible filters/fields against the saved live schema."""
    path = Path(schema_dir)
    if path.is_dir():
        path = _resolve(path, 'schema.json.gz')
    types = _schema(str(path))
    entity = task['root_field']
    typename = SPECS[entity][0]
    root_names = {f['name'] for f in types['Query']['fields']}
    if entity not in root_names or task['count_field'] not in root_names:
        raise ValueError(f'Query/count root missing for {entity}')
    available = {f['name'] for f in types[typename]['fields']}
    if not set(task['fields']) <= available:
        raise ValueError(f'Unknown fields for {entity}: {set(task["fields"]) - available}')
    filters = {f['name'] for f in types[typename + 'WhereInput']['inputFields']}
    if 'id_gt' not in filters or not set(task['where']) <= filters:
        raise ValueError(f'Unsupported ID cursor/filter for {entity}')
    sorts = {v['name'] for v in types[typename + 'OrderByInput']['enumValues']}
    if task['order_by'] not in sorts:
        raise ValueError(f'Unsupported sort for {entity}')
    if task['time_field'] is None:
        if task['start'] is not None or task['end'] is not None:
            raise ValueError('Untimed source rows must not be assigned artificial chunk times')
    else:
        field = task['time_field']
        if task['where'].get(field + '_gte') != task['start'] or task['where'].get(field + '_lt') != task['end']:
            raise ValueError('Fixed inclusive/exclusive chunk bounds are inconsistent')
    if not 1 <= task['page_size'] <= 500:
        raise ValueError('V2 page size must be between 1 and 500')


def initial_tasks(config, schema_dir):
    """Plan full BTC/ETH indexed extraction with deterministic representative order.

    Shared prices retain native snapshot cadence. Rates and OI snapshots are
    historical indexer calculations, not actual charged amounts. Tasks do not
    silently imply full historical rule, cash or account-state eligibility.
    """
    if config.get('chain_id', 42161) != 42161:
        raise ValueError('This source module covers Arbitrum chain ID 42161 only')
    start = _epoch(config['study_start_utc'])
    study_end = _epoch(config['study_end_exclusive_utc'])
    end = _epoch(config['followup_end_exclusive_utc'])
    if not start < study_end <= end:
        raise ValueError('Study/follow-up boundaries are inconsistent')
    if any(value % 86400 for value in (start, study_end, end)):
        raise ValueError('Study and frozen follow-up boundaries must be complete UTC days')
    schema_path = _resolve(schema_dir, 'schema.json.gz', config.get('v2_schema_path'))
    mapping = market_definitions(config, schema_dir)
    assets = config.get('decision_assets', ['BTC', 'ETH'])
    relevant = [row for row in mapping if row['asset'] in assets]
    markets = {asset: sorted(row['id'] for row in relevant if row['asset'] == asset)
               for asset in assets}
    market_assets = {row['id'].lower(): row['asset'] for row in relevant}
    token_assets = dict(INDEX_ASSETS)
    common = {'market_asset_map': market_assets, 'token_asset_map': token_assets,
              'study_start': start, 'study_end': study_end, 'followup_end': end}
    tasks = [_task(schema_path, 'markets', {}, scope='indexed_market_mapping_snapshot',
                   priority=0, context=common)]
    for asset in assets:
        tasks.append(_task(schema_path, 'marketInfos', {'marketTokenAddress_in': markets[asset]},
                           scope='current_market_state_reference', asset=asset, priority=1,
                           context=common))
    activity_start = max(start, _epoch(FIRST_ACTIVITY_DAY))
    shared_start = max(start, _epoch(FIRST_MARKET_HISTORY_DAY))
    representative_months = {d[:7] for d in REPRESENTATIVE_DAYS}
    for first, last in _periods(activity_start, end):
        day = _iso(first)[:10]
        representative = day in REPRESENTATIVE_DAYS
        phase = 'followup' if first >= study_end else 'study'
        for asset in assets:
            for entity, filter_field in [('positionChanges', 'market_in'),
                                          ('tradeActions', 'marketAddress_in')]:
                tasks.append(_task(schema_path, entity, {filter_field: markets[asset]},
                    start=first, end=last, scope='decision_market_' + phase,
                    asset=asset, priority=10 if representative else 30,
                    context={**common, 'representative_chunk': representative}))
    tokens = sorted({row[field] for row in relevant
                     for field in ('indexToken', 'longToken', 'shortToken')})
    all_markets = sorted({row['id'] for row in relevant})
    for first, last in _periods(shared_start, end, monthly=True):
        representative = _iso(first)[:7] in representative_months
        priority = 11 if representative else 31
        tasks.append(_task(schema_path, 'prices', {
            'token_in': tokens, 'type_eq': {'__enum__': 'v2'}, 'isSnapshot_eq': True},
            start=first, end=last, scope='shared_v2_price_snapshots', priority=priority,
            context={**common, 'price_interpretation': 'indexed_snapshot_not_native_oracle_event',
                     'cadence': 'measure_returned_snapshots_per_token_and_period',
                     'publication_time_known': False}))
        tasks.append(_task(schema_path, 'claimActions', {'marketAddresses_containsAny': all_markets},
            start=first, end=last, scope='claims_touching_decision_markets',
            priority=priority, context=common))
        for asset in assets:
            for entity, field in [('fundingRateSnapshots', 'marketAddress_in'),
                                  ('fundingBalanceOiSnapshots', 'marketAddress_in'),
                                  ('borrowingRateSnapshots', 'address_in')]:
                where = {field: markets[asset]}
                if entity == 'borrowingRateSnapshots':
                    where['entityType_eq'] = {'__enum__': 'Market'}
                tasks.append(_task(schema_path, entity, where, start=first, end=last,
                    scope='shared_historical_rate_or_oi_snapshots', asset=asset,
                    priority=priority, context=common))
    # Priority strata then deterministic dates ensure early, stressed and recent
    # chunks are measured before automatically continuing the complete inventory.
    return sorted(tasks, key=lambda task: (task['priority'], task['start'] or 0,
                                           task['entity'], task['asset'] or '', task['id']))


def related_tasks(task, rows):
    """Recover order-key records, then transaction-scoped fees for observed swaps.

    Related source entities have no timestamp. A task's complete payload depends
    on its query and frozen context, never the parent page that discovered it.
    Overlapping batches can contain the same source entity: consumers must dedup
    by (chain_id, source entity, source ID), not assume every file adds new money.
    """
    entity = task['entity']
    if entity not in ('tradeActions', 'positionChanges', 'swapInfos') or not rows:
        return []
    context = {key: task[key] for key in ('market_asset_map', 'token_asset_map',
               'study_start', 'study_end', 'followup_end') if key in task}
    context['time_interpretation'] = 'untimed_source_record_join_via_stable_identifiers'
    if entity == 'swapInfos':
        keys = sorted({row['transactionHash'] for row in rows if row.get('transactionHash')})
        outputs = [('swapFeesInfos', 'transactionHash_in')]
        scope = 'related_swap_transaction_fees_not_allocated_to_orders'
    else:
        keys = sorted({row['orderKey'] for row in rows if row.get('orderKey')})
        outputs = [('orders', 'id_in'), ('positionFeesEntities', 'orderKey_in'),
                   ('swapInfos', 'orderKey_in')]
        scope = 'related_order_key_records'
    result = []
    for offset in range(0, len(keys), 100):
        batch = keys[offset:offset + 100]
        for target, field in outputs:
            result.append(_task(task['schema_path'], target, {field: batch},
                scope=scope, asset=None, priority=15, context=context))
    return result


def normalise_row(task, row):
    """Preserve source columns and add joins/provenance without invented state.

    No dollar/price/rate float conversion occurs here. BigInt payloads must be
    exact decimal strings (or Python ints from an exact decoder); null stays null.
    Actual log identity, timestamp-less record time and publication time remain
    unknown until separately corroborated. Raw source account case is retained.
    """
    if not isinstance(row, dict) or not isinstance(row.get('id'), str):
        raise ValueError('V2 row must have a source ID string')
    out = deepcopy(row)
    for field, scalar in task.get('scalar_types', {}).items():
        value = out.get(field)
        if scalar == 'BigInt' and value is not None:
            if isinstance(value, bool) or not isinstance(value, (str, int)) or not re.fullmatch(r'-?[0-9]+', str(value)):
                raise ValueError(f'Non-exact BigInt value in {field}: {value!r}')
            out[field] = str(value)
    if task['time_field']:
        value = row.get(task['time_field'])
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f'Missing integer {task["time_field"]} in {task["entity"]}')
        if not task['start'] <= value < task['end']:
            raise ValueError('V2 source row falls outside its fixed chunk bounds')
    account = row.get('account', row.get('trader'))
    market = row.get('market', row.get('marketAddress', row.get('marketTokenAddress')))
    if task['entity'] == 'borrowingRateSnapshots':
        market = row.get('address')
    if task['entity'] == 'markets':
        market = row['id']
    asset = task.get('market_asset_map', {}).get((market or '').lower())
    if task['entity'] == 'prices':
        asset = task.get('token_asset_map', {}).get(row.get('token', '').lower())
    timestamp = row.get('timestamp')
    snapshot = row.get('snapshotTimestamp')
    source_timestamp = timestamp if isinstance(timestamp, int) else None
    source_snapshot = snapshot if isinstance(snapshot, int) else None
    source_ref = f'{ENDPOINT}#{task["entity"]}/{row["id"]}'
    out.update({
        'chain_id': 42161, 'protocol_version': 'v2',
        'source_entity': task['entity'], 'source_entity_id': row['id'],
        'source_reference': source_ref,
        'source_identity': f'42161:v2:{task["entity"]}:{row["id"]}',
        'source_task_id': task['id'], 'source_scope': task['scope'],
        'account_canonical': account.lower() if isinstance(account, str) else None,
        'market_canonical': market.lower() if isinstance(market, str) else None,
        'decision_asset': asset, 'order_key': row.get('orderKey', row['id'] if task['entity'] == 'orders' else None),
        'position_key': row.get('positionKey'),
        'source_timestamp_seconds': source_timestamp,
        'source_timestamp_utc': _iso(source_timestamp) if source_timestamp is not None else None,
        'source_snapshot_timestamp_seconds': source_snapshot,
        'source_block_number': row.get('block', row.get('blockNumber')),
        'transaction_index': None, 'log_index': None,
        'native_order_verified': False, 'historical_publication_timestamp': None,
    })
    if task['entity'] == 'prices':
        if row.get('isSnapshot') is not True or row.get('type') != 'v2':
            raise ValueError('Historical V2 price task returned an unexpected price kind')
        out.update({'price_interpretation': 'indexed_snapshot_not_native_oracle_event',
                    'price_scale_status': 'requires_token_decimals_and_source_semantics',
                    'snapshot_observation_age_seconds': source_snapshot - source_timestamp
                        if source_snapshot is not None and source_timestamp is not None else None})
    if task['entity'] in ('marketInfos', 'onChainSettings', 'markets'):
        out['historical_effective_interval_verified'] = False
        out['state_interpretation'] = 'reference_snapshot_no_historical_effective_time'
    if task['entity'] == 'positionFeesEntities':
        out['charge_interpretation'] = ('reported_collected_fee' if row.get('type') == 'PositionFeesCollected'
                                        else 'position_fee_info_not_automatically_collected')
    if task['entity'] == 'swapInfos':
        out['movement_interpretation'] = 'internal_swap_not_external_capital_flow'
    if task['entity'] == 'swapFeesInfos':
        out['charge_interpretation'] = 'transaction_scope_swap_fee_not_allocated_to_order'
    if task['entity'] == 'claimActions':
        out['claim_interpretation'] = 'claim_or_settlement_action_not_earned_funding_delta'
    return out


def retained_mapping_audit(config, schema_dir):
    """Cross-check the extraction mapping against retained official and audit lists.

    This returns a separate gap manifest and does not mutate planned query filters
    or committed normalizers. Any new mapping requires an explicit inventory update.
    """
    primary = market_definitions(config, schema_dir)
    if not config.get('reference_root'):
        return {'status': 'retained_reference_root_not_configured',
                'historical_market_inventory_complete': False}
    reference = Path(config['reference_root'])
    names = (
        '.local/gmx-access-clarification/markets/01-gmx-api-markets.response',
        '.local/gmx-audit/v2/evidence/021-market-token-identities.response',
        '.local/gmx-audit/v2/evidence/060-market-token-identities.response',
        '.local/gmx-recovery/accounts/evidence/088-all-position-market-identities.response',
        '.local/gmx-recovery/accounts/evidence/120-earlier-market-identities.response',
    )
    available = [reference / name for name in names if (reference / name).is_file()]
    extended = {**config, 'v2_historical_market_paths': list(dict.fromkeys(
        list(config.get('v2_historical_market_paths', [])) + [str(path) for path in available]))}
    union = market_definitions(extended, schema_dir)
    known = {row['id'].lower() for row in primary}
    from gmx_local_charts import _tokens
    token_metadata = _tokens(reference)
    identity_checks = []
    for token, asset in INDEX_ASSETS.items():
        official = token_metadata.get(token)
        identity_checks.append({'token_address': token, 'decision_asset': asset,
            'official_symbol': official.get('symbol') if official else None,
            'official_token_decimals': official.get('token_decimals') if official else None,
            'identity_matches_official_reference': bool(official and official['symbol'] == asset),
            'historical_token_regime_verified': False})
    omissions = [row for row in union if row['id'].lower() not in known]
    return {'status': 'retained_sources_cross_checked', 'indexed_mapping_markets': len(primary),
        'retained_union_markets': len(union),
        'retained_mapping_sources': [{'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
                                    for path in available],
        'missing_retained_sources': [str(reference / name) for name in names if not (reference / name).exists()],
        'decision_index_identity_checks': identity_checks,
        'decision_market_definitions': [row for row in union if row['asset'] in ('BTC', 'ETH')],
        'retained_markets_absent_from_planned_mapping': omissions,
        'decision_markets_absent_from_planned_mapping': [row for row in omissions if row['asset'] in ('BTC', 'ETH')],
        'historical_market_inventory_complete': False, 'active_intervals_verified': False,
        'limitations': ['The union includes delisted definitions but does not establish every historical deployment.',
                        'Current listing, leverage tiers and token metadata have no inferred historical effective dates.']}


def describe(schema_dir, config=None):
    """Return machine-readable scope, available columns and remaining boundaries."""
    config = config or {}
    path = _resolve(schema_dir, 'schema.json.gz', config.get('v2_schema_path'))
    types = _schema(str(path))
    return {
        'source': ENDPOINT, 'schema_path': str(path), 'protocol': 'v2',
        'chain_id': 42161, 'observed_first_activity_day': FIRST_ACTIVITY_DAY,
        'observed_first_market_history_day': FIRST_MARKET_HISTORY_DAY,
        'entities': {entity: {'type': spec[0], 'table': spec[1], 'time_field': spec[2],
                              'fields': _selected_fields(types, entity)}
                     for entity, spec in SPECS.items() if spec[0] in types},
        'market_definitions': market_definitions(config, schema_dir),
        'retained_mapping_audit': retained_mapping_audit(config, schema_dir),
        'source_semantics': {
            'orders': {'interpretation': 'mutable_latest_indexed_order_record',
                       'historical_creation_state_verified': False,
                       'timestamp': None, 'updatedAtBlock_is_creation_block': False,
                       'required_join': 'tradeActions_orderKey_and_native_order_events',
                       'leakage_rule': 'Do not expose final status, execution fields or later updates as creation-time features.'},
            'positionFeesEntities': {'interpretation': 'typed_fee_observations_not_all_collected',
                                     'timestamp': None, 'missing_related_rows_mean_zero_fee': False},
            'tradeActions': {'interpretation': 'indexed_order_action_events',
                             'complete_native_action_sequence_verified': False},
            'positionChanges': {'interpretation': 'executed_position_changes_with_state_checkpoints',
                                'full_account_equity_or_cash_balance': False},
        },
        'remaining_source_specifications': [
            {'source': 'native_OraclePriceUpdate', 'adapter': 'gmx_local_oracles',
             'adapter_scope': 'one_candidate_EventEmitter_contract_and_required_token_topics',
             'complete_historical_deployment_applicability': False,
             'collection_status': 'inspect_durable_oraclePriceUpdates_checkpoints'},
            {'source': 'historical_risk_parameters', 'adapter': 'gmx_local_rules',
             'adapter_scope': 'candidate_EventEmitter_SetUint_SetInt_SetBool_SetAddress_SetBytes32_logs',
             'collection_status': 'inspect_durable_configWrites_checkpoints',
             'retained_evidence': '.local/gmx-recovery/rules-charges/rule-observations.csv',
             'retained_scope': 'selected_observations_with_unresolved_controller_and_implementation_coverage',
             'full_historical_rule_collection_status': 'incomplete_deployment_controller_initial_state_and_key_mapping'},
            {'source': 'oracle_provider_and_contract_regimes', 'adapter': None,
             'full_historical_collection_status': 'uncollected'},
            {'source': 'full_account_lifecycle_and_cash_settlement',
             'collection_status': 'separate_account_expansion_and_receipt_reconciliation',
             'initial_zero_balance_assumed': False},
        ],
        'limitations': [
            'Indexed query completion is not proof of complete chain indexing.',
            'Early tradeActions can omit executions present in positionChanges.',
            'Orders and fee records have no native timestamp; join by order keys.',
            'Some related fee rows are absent; absence is not a zero charge.',
            'Price snapshots have measured sparse cadence, not continuous oracle history.',
            'Hourly rate snapshots are not actual historical position charges.',
            'MarketInfo and OnChainSetting are current state, not historical rule series.',
            'Native log order, deployment intervals, cost checkpoints and cash reconciliation remain separate evidence.',
            'Initial extraction is a BTC/ETH market inventory; complete account portfolios require account expansion.',
        ],
    }


def connection_payload(task, cursor='', page_size=None):
    """Stable ID keysets with explicit connection termination and original count.

    This does not switch to opaque offset cursors: each subsequent query retains
    the original filters and adds id_gt for the last accepted source ID. The
    connection's native cursor is retained only as corroborating pagination data.
    For an already accepted final list page, call with that page's cursor_before,
    compare its node IDs with the durable page and record hasNextPage=False; do
    not commit those records twice or request the known-empty tail again.
    """
    from gmx_local_store import gql
    types = _schema(task['schema_path'])
    name = task['count_field']
    root = next((f for f in types['Query']['fields'] if f['name'] == name), None)
    if root is None or not {'where', 'orderBy', 'first'} <= {a['name'] for a in root.get('args', [])}:
        raise ValueError('Saved schema does not expose the required connection arguments')
    connection = types[_leaf(root['type'])['name']]
    fields = {f['name']: f for f in connection['fields']}
    if not {'edges', 'pageInfo', 'totalCount'} <= fields.keys():
        raise ValueError('Saved connection schema lacks explicit termination/count fields')
    edge_fields = {f['name'] for f in types[_leaf(fields['edges']['type'])['name']]['fields']}
    info_fields = {f['name'] for f in types[_leaf(fields['pageInfo']['type'])['name']]['fields']}
    if not {'node', 'cursor'} <= edge_fields or not {'hasNextPage', 'endCursor'} <= info_fields:
        raise ValueError('Saved schema lacks node/native-cursor termination metadata')
    size = task.get('page_size', 500) if page_size is None else page_size
    if not isinstance(size, int) or isinstance(size, bool) or not 1 <= size <= 500:
        raise ValueError('Connection page size must be an integer from 1 through 500')
    where = deepcopy(task['where'])
    if cursor:
        where['id_gt'] = cursor
    query = ('{page:' + name + '(orderBy:id_ASC,first:' + str(size) + ',where:' + gql(where) + ')'
             '{edges{node{' + ' '.join(task['fields']) + '} cursor}'
             ' pageInfo{hasNextPage endCursor} totalCount}'
             ' count:' + name + '(orderBy:id_ASC,first:1,where:' + gql(task['where']) + '){totalCount}}')
    return {'query': query}


def connection_page(response):
    """Validate and unpack explicit connection metadata without assuming collation.

    Caller must additionally enforce fixed time bounds, no repeated accepted IDs,
    unchanged original count and accepted_total == original count on termination.
    has_next False plus these checks replaces an empty terminal-page request.
    """
    if not isinstance(response, dict) or response.get('errors') or response.get('error'):
        raise ValueError('Connection response failed or contains GraphQL errors')
    data = response.get('data')
    if not isinstance(data, dict) or not isinstance(data.get('page'), dict):
        raise ValueError('Expected connection page object')
    page = data['page']
    edges = page.get('edges')
    info = page.get('pageInfo')
    if not isinstance(edges, list) or not isinstance(info, dict):
        raise ValueError('Connection edges/pageInfo are missing')
    remaining = page.get('totalCount')
    count_object = data.get('count')
    original = count_object.get('totalCount') if isinstance(count_object, dict) else None
    if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in (remaining, original)):
        raise ValueError('Connection requires nonnegative exact original and remaining counts')
    has_next = info.get('hasNextPage')
    end_cursor = info.get('endCursor')
    if not isinstance(has_next, bool) or not isinstance(end_cursor, str):
        raise ValueError('Connection requires explicit hasNextPage and native endCursor')
    rows, native_cursors = [], []
    for edge in edges:
        if not isinstance(edge, dict) or not isinstance(edge.get('node'), dict):
            raise ValueError('Malformed connection edge/node')
        node = edge['node']
        if not isinstance(node.get('id'), str) or not isinstance(edge.get('cursor'), str):
            raise ValueError('Connection node ID and native cursor must be strings')
        rows.append(node)
        native_cursors.append(edge['cursor'])
    if len({row['id'] for row in rows}) != len(rows):
        raise ValueError('Connection repeats source IDs within the page')
    if original < remaining or remaining < len(rows):
        raise ValueError('Connection counts contradict the returned page')
    if has_next != (remaining > len(rows)) or (has_next and not rows):
        raise ValueError('Connection termination contradicts remaining count or made no progress')
    if rows and native_cursors[-1] != end_cursor:
        raise ValueError('Connection end cursor differs from the final edge cursor')
    return {'rows': rows, 'total_remaining': remaining, 'total_original': original,
            'has_next': has_next, 'end_cursor': end_cursor,
            'native_cursors': native_cursors,
            'termination_rule': 'hasNextPage_false_and_counts_agree'}
