"""Targeted V2 OraclePriceUpdate logs from one evidenced EventEmitter contract.

This offline adapter describes finite public RPC requests and decodes the retained
EventLog1 ABI. The runner owns transport, raw persistence, range subdivision and
hash-verified header collection. Covering this contract does not establish every
historical deployment, oracle provider, or full intra-block risk price path.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from gmx_local_charts import _epoch, _tokens, requirements, TOKEN_SOURCE
from gmx_local_v1 import adaptive_span, validate_logs as _validate_native_logs

CHAIN_ID = 42161
RPC_URL = 'https://arb1.arbitrum.io/rpc'
EMITTER = '0xc8ee91a54287db53897056e12d9819156d3822fb'
EVENT_LOG1 = '0x137a44067c8961cd7e1d876f4754a5a3a75989b4552f1843fc69c3b372def160'
ORACLE_NAME_HASH = '0x41c7b30afab659d385f1996d0addfa6e647694862e72378d0b43773f556cbeb2'
SOURCE_FILES = (
    '.local/gmx-audit/v2/evidence/reused-EventEmitter.sol',
    '.local/gmx-audit/v2/evidence/reused-EventUtils.sol',
    '.local/gmx-audit/v2/decode.py',
    '.local/gmx-recovery/market-paths/btc-eth-full-01-504321969-504421968.request.json',
    TOKEN_SOURCE,
)
REPRESENTATIVE_DAYS = ('2023-07-13', '2023-08-08', '2024-04-12',
                       '2024-08-05', '2025-01-24', '2026-09-12')
LIMITATIONS = [
    'candidate_contract_only_not_all_historical_oracle_deployments',
    'contract_deployment_and_historical_implementation_applicability_unverified',
    'token_metadata_from_retained_official_reference_not_historical_registry',
    'native_log_block_time_requires_hash_verified_header_join',
    'source_price_timestamp_is_not_public_offchain_availability',
    'observations_are_transaction_updates_not_continuous_minute_path',
    'unobserved_required_tokens_and_future_account_dependencies_need_expansion',
]


def _address(value):
    if not isinstance(value, str) or not value.startswith('0x') or len(value) != 42:
        raise ValueError('Expected a 20-byte token address')
    int(value[2:], 16)
    return value.lower()


def token_inventory(config):
    """Official token metadata plus exact account-history requirements, no ticker joins."""
    needed = requirements(config)
    tokens = {token['address'].lower(): token for group in needed['symbols'].values() for token in group}
    reference = Path(config['reference_root'])
    metadata = _tokens(reference)
    unresolved = list(needed['unresolved'])
    for address in config.get('oracle_token_addresses', []):
        key = _address(address)
        tokens[key] = dict(metadata.get(key, {'address': key, 'symbol': None,
            'token_decimals': None, 'historical_token_regime_verified': False}),
            required_by=['expanded_account_dependency'])
        if key not in metadata:
            unresolved.append({'token_address': key, 'reason': 'raw_observation_only_unknown_price_scale'})
    return {'tokens': {key: tokens[key] for key in sorted(tokens)}, 'unresolved': unresolved}


def describe(config):
    reference = Path(config['reference_root'])
    sources = [{'path': str(reference / relative),
                'sha256': hashlib.sha256((reference / relative).read_bytes()).hexdigest()}
               for relative in SOURCE_FILES]
    template = json.loads((reference / SOURCE_FILES[3]).read_text())
    query = template['payload'][0]['params'][0]
    if template['url'] != RPC_URL or query['address'].lower() != EMITTER or query['topics'][1] != ORACLE_NAME_HASH:
        raise ValueError('Retained oracle request does not match adapter constants')
    return {'adapter': 'gmx_local_oracles', 'sources': sources,
        'requested_contract': EMITTER, 'requested_event_name': 'OraclePriceUpdate',
        'known_event_signature': EVENT_LOG1, 'event_name_topic': ORACLE_NAME_HASH,
        'deployment_interval': None, 'historical_deployment_applicability_verified': False,
        'requested_interval_start': '2023-07-01T00:00:00Z',
        'interval_start_semantics': 'plausible_V2_search_bound_not_verified_deployment_date',
        'coverage_termination': 'every_contiguous_requested_block_range_accepted',
        'full_oracle_history_complete': False, 'quality_limitations': LIMITATIONS,
        'token_inventory': token_inventory(config),
        'uncollected_essential_sources': [
            {'source': 'other_historical_EventEmitter_or_oracle_contracts', 'status': 'unverified_inventory'},
            {'source': 'historical_DataStore_risk_configuration', 'status': 'full_history_uncollected',
             'retained_selected_evidence': '.local/gmx-recovery/rules-charges/rule-observations.csv'},
            {'source': 'oracle_provider_configuration_and_timestamp_regimes', 'status': 'uncollected'},
            {'source': 'continuous_independent_oracle_publication_stream', 'status': 'not_exposed_by_this_log_filter'},
        ]}


def initial_tasks(config, *, token_addresses_only=None):
    """Plan the default token inventory or an explicit exact-address subset.

    The optional subset includes addresses absent from current metadata, retaining
    their raw prices with unknown scales. It never changes the caller's config or
    the default task inventory. Account expansion uses one token per new query so
    growing discovery cannot alter previously scheduled token filters.
    """
    if int(config.get('chain_id', CHAIN_ID)) != CHAIN_ID:
        raise ValueError('Oracle adapter supports Arbitrum One only')
    selected = None if token_addresses_only is None else sorted({_address(value) for value in token_addresses_only})
    if selected == []:
        return []
    source_config = config if selected is None else {
        **config, 'oracle_token_addresses': sorted({_address(value) for value in config.get('oracle_token_addresses', [])} | set(selected))}
    info = describe(source_config)
    study_start = _epoch(config['study_start_utc'])
    study_end = _epoch(config['study_end_exclusive_utc'])
    end = _epoch(config['followup_end_exclusive_utc'])
    if not study_start < study_end <= end:
        raise ValueError('Invalid frozen study/followup boundaries')
    start = _epoch('2023-07-01T00:00:00Z')
    if end <= start:
        return []
    tokens = info['token_inventory']['tokens']
    if selected is not None:
        tokens = {key: tokens[key] for key in selected}
    if not tokens:
        raise ValueError('No verified oracle token requirements')
    token_hash = hashlib.sha256(json.dumps(sorted(tokens), separators=(',', ':')).encode()).hexdigest()[:16]
    cutpoints = {start, end}
    cursor = start
    while cursor < end:
        date = datetime.fromtimestamp(cursor, timezone.utc)
        year, month = (date.year + 1, 1) if date.month == 12 else (date.year, date.month + 1)
        cursor = int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp())
        if cursor < end:
            cutpoints.add(cursor)
    representatives = {_epoch(day + 'T00:00:00Z') for day in REPRESENTATIVE_DAYS}
    for point in [study_start, study_end] + [p for day in representatives for p in (day, day + 86400)]:
        if start < point < end:
            cutpoints.add(point)
    points = sorted(cutpoints)
    tasks = []
    for lo, hi in zip(points, points[1:]):
        task = {'id': f'v2:oraclePriceUpdates:{token_hash}:{lo}:{hi}',
            'protocol': 'v2', 'source_module': 'gmx_local_oracles', 'chain_id': CHAIN_ID,
            'entity': 'oraclePriceUpdates', 'table': 'oracle_observations',
            'service': 'arbitrum-public-rpc', 'url': RPC_URL, 'dialect': 'rpc_logs',
            'address': EMITTER, 'topics': [None, ORACLE_NAME_HASH, ['0x' + key[2:].rjust(64, '0') for key in tokens]],
            'start': lo, 'end': hi, 'time_field': 'timestamp', 'order_by': 'native-log-order',
            'scope': 'candidate_contract_followup' if lo >= study_end else 'candidate_contract_prehistory' if lo < study_start else 'candidate_contract_study',
            'priority': 12 if lo in representatives and hi == lo + 86400 else 32,
            'initial_block_span': int(config.get('v2_oracle_initial_block_span', 1000)),
            'maximum_block_span': int(config.get('v2_oracle_maximum_block_span', 100000)),
            'target_response_bytes': 2_000_000, 'tokens': tokens,
            'source_evidence': info['sources'], 'quality_limitations': LIMITATIONS,
            'historical_deployment_applicability_verified': False, 'full_oracle_history_complete': False}
        if not 1 <= task['initial_block_span'] <= task['maximum_block_span']:
            raise ValueError('Invalid oracle RPC block spans')
        tasks.append(task)
    return sorted(tasks, key=lambda task: (task['priority'], task['start'], task['id']))


def log_request(task, start, span, end):
    if not 0 <= start < end or span < 1:
        raise ValueError('Invalid exclusive RPC block range')
    return {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getLogs', 'params': [{
        'address': task['address'], 'fromBlock': hex(start), 'toBlock': hex(min(start + span, end) - 1),
        'topics': task['topics']}]}


def validate_logs(task, logs, start, end):
    _validate_native_logs(task, logs, start, end)
    allowed = {token.lower() for token in task['topics'][2]}
    for log in logs:
        topics = log['topics']
        if len(topics) < 3 or topics[1].lower() != ORACLE_NAME_HASH or topics[2].lower() not in allowed:
            raise ValueError('Oracle event-name or token topic differs from query')
        if topics[0].lower() == EVENT_LOG1:
            event = decode_event(log)
            if event['name'] != 'OraclePriceUpdate' or event['items'].get('token', '').lower() != '0x' + topics[2][-40:].lower():
                raise ValueError('Oracle indexed token or event name disagrees with ABI data')
            for name in ('minPrice', 'maxPrice'):
                value = event['items'].get(name)
                if not isinstance(value, str) or not value.isdecimal() or int(value) >= 1 << 256:
                    raise ValueError('Oracle price must be an exact uint256 string')


def decode_event(log):
    """Decode EventUtils tuples using the retained Solidity and validated audit decoder.

    EventLog1's two indexed arguments are absent from ABI data, leaving the same
    address/string/EventLogData tuple as EventLog. Reject invalid offset/lengths;
    preserve both scalar and array source fields, including later extra fields.
    """
    if log['topics'][0].lower() != EVENT_LOG1 or len(log['topics']) != 3:
        raise ValueError('Unsupported EventEmitter ABI signature')
    data = bytes.fromhex(log['data'][2:])
    def word(position):
        if position < 0 or position % 32 or position + 32 > len(data):
            raise ValueError('ABI word offset exceeds event data')
        return int.from_bytes(data[position:position + 32], 'big')
    def dynamic(position):
        size = word(position)
        if size > len(data) or position + 32 + size > len(data):
            raise ValueError('ABI dynamic length exceeds event data')
        return data[position + 32:position + 32 + size]
    def scalar(kind, position):
        number = word(position)
        if kind == 'address':
            if number >= 1 << 160:
                raise ValueError('ABI address has nonzero padding')
            return '0x' + data[position + 12:position + 32].hex()
        if kind == 'uint':
            return str(number)
        if kind == 'int':
            return str(number - (1 << 256) if number >= 1 << 255 else number)
        if kind == 'bool':
            if number not in (0, 1):
                raise ValueError('Invalid ABI bool')
            return bool(number)
        if kind == 'bytes32':
            return '0x' + data[position:position + 32].hex()
        raise ValueError('Unknown scalar ABI type')
    name = dynamic(word(32)).decode('utf-8')
    event_data = word(64)
    result = {'name': name, 'msgSender': scalar('address', 0), 'items': {}, 'arrayItems': {}}
    for index, kind in enumerate(('address', 'uint', 'int', 'bool', 'bytes32', 'bytes', 'string')):
        group = event_data + word(event_data + 32 * index)
        for is_array in (False, True):
            array = group + word(group + 32 * int(is_array))
            count = word(array)
            if count > 512:
                raise ValueError('ABI item count exceeds bounded decoder')
            for i in range(count):
                pair = array + 32 + word(array + 32 + 32 * i)
                key = dynamic(pair + word(pair)).decode('utf-8')
                target = result['arrayItems' if is_array else 'items']
                if key in target:
                    raise ValueError('Duplicate ABI event item key')
                def value(base, position):
                    if kind in ('bytes', 'string'):
                        raw = dynamic(base + word(position))
                        return '0x' + raw.hex() if kind == 'bytes' else raw.decode('utf-8')
                    return scalar(kind, position)
                if is_array:
                    values = pair + word(pair + 32)
                    length = word(values)
                    if length > 512:
                        raise ValueError('ABI array length exceeds bounded decoder')
                    target[key] = [value(values + 32, values + 32 + 32 * j) for j in range(length)]
                else:
                    target[key] = value(pair, pair + 32)
    return result


def _scaled_uint(raw, decimals):
    """Decimal placement with strings, avoiding decimal-context or float rounding."""
    if not isinstance(raw, str) or not raw.isdecimal() or not 0 <= decimals <= 30:
        raise ValueError('Expected exact raw price and known GMX scale')
    digits = raw.lstrip('0') or '0'
    if decimals == 0:
        return digits
    digits = digits.rjust(decimals + 1, '0')
    return (digits[:-decimals] + '.' + digits[-decimals:]).rstrip('0').rstrip('.')


def normalize_log(task, log):
    token = '0x' + log['topics'][2][-40:].lower()
    metadata = task.get('tokens', {}).get(token, {})
    decimals = metadata.get('token_decimals')
    known = log['topics'][0].lower() == EVENT_LOG1
    event = decode_event(log) if known else None
    items = event['items'] if event else {}
    minimum, maximum = items.get('minPrice'), items.get('maxPrice')
    scale = 30 - decimals if isinstance(decimals, int) and not isinstance(decimals, bool) and 0 <= decimals <= 30 else None
    block = int(log['blockNumber'], 16)
    result = dict(log)
    # Shared Parquet native-order columns are integer typed. Preserve the RPC
    # spelling separately; blockTimestamp remains an unjoined source claim.
    for field in ('blockNumber', 'transactionIndex', 'logIndex', 'blockTimestamp'):
        value = result.get(field)
        if isinstance(value, str) and value.startswith('0x'):
            result[field + '_hex'] = value
            result[field] = int(value, 16)
    result.update(chain_id=CHAIN_ID, protocol='v2', source_entity='oraclePriceUpdates',
        event_name=event['name'] if event else None, known_abi_signature=known,
        decode_status='decoded_known_EventLog1' if known else 'unknown_signature_raw_retained',
        token=token, token_decimals=decimals, asset=metadata.get('symbol'),
        min_price_raw=minimum, max_price_raw=maximum, price_decimals=scale,
        min_price_usd=_scaled_uint(minimum, scale) if minimum is not None and scale is not None else None,
        max_price_usd=_scaled_uint(maximum, scale) if maximum is not None and scale is not None else None,
        price_raw_unit='USD_30_decimals_per_smallest_token_unit',
        prices_order_valid=int(minimum) <= int(maximum) if minimum is not None and maximum is not None else None,
        event_fields_raw_json=json.dumps(items, sort_keys=True, separators=(',', ':')),
        event_array_fields_raw_json=json.dumps(event['arrayItems'], sort_keys=True, separators=(',', ':')) if event else None,
        msg_sender=event['msgSender'] if event else None, is_price_feed=items.get('isPriceFeed'),
        source_price_timestamp_raw=items.get('timestamp'),
        source_price_timestamp_unit='seconds_if_supported_by_event_regime',
        timestamp=None, block_timestamp=None, public_available_at=None,
        timestamp_status='pending_hash_verified_block_header_join',
        public_offchain_availability_known=False,
        block_number=block, onchain_observation_block=block,
        block_hash=log['blockHash'].lower(), transaction_hash=log['transactionHash'].lower(),
        transaction_index=int(log['transactionIndex'], 16), log_index=int(log['logIndex'], 16),
        native_log_order_available=True, native_source_id=f"42161:{log['transactionHash'].lower()}:{int(log['logIndex'], 16)}",
        emitter=log['address'].lower(), historical_deployment_applicability_verified=False,
        historical_token_regime_verified=False, complete_oracle_history=False,
        observation_resolution='irregular_transaction_emitted_min_max',
        eligible_continuous_risk_price_path=False)
    return result


def self_check(config):
    """Reproduce frozen audited prices exactly; headers are checked, never injected."""
    reference = Path(config['reference_root'])
    directory = reference / '.local/gmx-recovery/market-paths'
    logs = json.loads((directory / 'oracle-raw-deduplicated.json').read_text())['logs']
    expected = json.loads((directory / 'oracle-observations.json').read_text())
    headers = json.loads((directory / 'headers.json').read_text())
    by_id = {(row['transaction_hash'], row['log_index']): row for row in expected}
    tokens = _tokens(reference)
    task = {'address': EMITTER, 'tokens': tokens, 'topics': [None, ORACLE_NAME_HASH,
            sorted({log['topics'][2].lower() for log in logs})]}
    validate_logs(task, logs, min(int(log['blockNumber'], 16) for log in logs),
                  max(int(log['blockNumber'], 16) for log in logs) + 1)
    comparisons = ('token', 'token_decimals', 'min_price_raw', 'max_price_raw',
                   'min_price_usd', 'max_price_usd', 'onchain_observation_block',
                   'transaction_index', 'log_index', 'transaction_hash', 'block_hash')
    for log in logs:
        row = normalize_log(task, log)
        prior = by_id[(row['transaction_hash'], row['log_index'])]
        for field in comparisons:
            if row[field] != prior[field]:
                raise ValueError(f'Frozen oracle mismatch: {field}')
        if json.loads(row['event_fields_raw_json']) != prior['event_fields_raw']:
            raise ValueError('Frozen raw ABI field mismatch')
        if row['source_price_timestamp_raw'] != (str(prior['source_price_timestamp']) if prior['source_price_timestamp'] is not None else None):
            raise ValueError('Frozen source timestamp mismatch')
        header = headers[str(row['block_number'])]
        if header['hash'].lower() != row['block_hash'] or int(header['timestamp'], 16) != prior['block_timestamp']:
            raise ValueError('Frozen oracle header identity or time mismatch')
        if row['timestamp'] is not None or row['block_timestamp'] is not None:
            raise ValueError('Oracle adapter invented an unjoined timestamp')
    for damaged in ({**logs[0], 'data': logs[0]['data'][:-64]},
                    {**logs[0], 'topics': [*logs[0]['topics'][:2], '0x' + '0' * 64]}):
        try:
            validate_logs(task, [damaged], 0, 1 << 64)
        except ValueError:
            pass
        else:
            raise ValueError('Malformed oracle example was accepted')
    if _scaled_uint(str((1 << 256) - 1), 30).replace('.', '') != str((1 << 256) - 1):
        raise ValueError('uint256 precision was lost')
    tasks = sorted(initial_tasks(config), key=lambda task: task['start'])
    if any(a['end'] != b['start'] for a, b in zip(tasks, tasks[1:])):
        raise ValueError('Oracle candidate interval has a gap or overlap')
    return {'frozen_logs_verified': len(logs), 'price_and_native_identity_fields_exact': True,
            'header_times_verified_separately': len(logs), 'malformed_examples_rejected': 2,
            'candidate_contract_tasks': len(tasks), 'requested_tokens': len(tasks[0]['tokens']),
            'timestamps_left_unknown_until_header_join': True, 'full_oracle_history_complete': False}
