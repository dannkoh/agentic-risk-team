"""V1 request/configuration events at evidenced candidate contract addresses.

No networking or writes. Scan every log at each candidate, starting at block zero
rather than inventing deployment dates. Known historical/current event signatures
are decoded independently; unknown signatures remain intact. Source listings and
matching ABI signatures do not establish deployed bytecode or complete regimes.
"""
from __future__ import annotations

from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path

from gmx_local_rules import hexhash
from gmx_local_v1 import RPC_URL, _bounds, _months, _scope, adaptive_span
from gmx_local_v1 import validate_logs as validate_native_logs

BUNDLE_PATH = Path(__file__).with_name('data') / 'gmx_local_v1_history_sources.json.gz'
BUNDLE_SHA256 = 'c4238263e190ee44e38d9f7592f84364c661cc7d6d400d7338533d91ab2d63b2'
CONTRACTS = (
    ('0x3d6ba331e3d9702c5e8a8d254e5d8a285f223aba', 'PositionRouter', 'historical_interface_and_subgraph'),
    ('0xb87a436b93ffe9d75c5cfa7bacfff96430b09868', 'PositionRouter', 'recent_official_interface'),
    ('0x09f77e8a13de9a35a7231028187e9fd5db8a2acb', 'OrderBook', 'historical_interface_and_subgraph'),
    ('0x73fe72c9caa0faf0e488570d5898984783e728df', 'FastPriceFeed', 'historical_official_subgraph'),
)
LIMITATIONS = [
    'candidate_contract_list_not_complete_historical_deployment_inventory',
    'repository_revision_or_indexer_start_block_is_not_a_deployment_boundary',
    'event_signature_match_not_historical_deployed_bytecode_verification',
    'PositionRouter_terminal_events_omit_request_key_and_index_require_calldata_join',
    'cancellation_event_does_not_prove_cash_or_native_refund_amount_receiver',
    'silent_Vault_and_other_controller_configuration_writes_not_recovered_by_these_logs',
    'emitted_configuration_observation_not_full_historical_rule_state',
    'unknown_event_signatures_and_decoding_failures_retained_without_inference',
    'all_candidate_accounts_and_tokens_retained_no_outcome_selection',
]


def _sha(body):
    return hashlib.sha256(body).hexdigest()


@lru_cache(maxsize=1)
def source_bundle():
    compressed = BUNDLE_PATH.read_bytes()
    if _sha(compressed) != BUNDLE_SHA256:
        raise ValueError('V1 history source bundle checksum mismatch')
    bundle = json.loads(gzip.decompress(compressed))
    source_hashes = set()
    for source in bundle['sources']:
        if _sha(source['body'].encode()) != source['sha256']:
            raise ValueError('V1 history official source checksum mismatch')
        source_hashes.add(source['sha256'])
    for layout in bundle['layouts']:
        event = layout['event']
        signature = event['name'] + '(' + ','.join(item['type'] for item in event['inputs']) + ')'
        if (layout['signature'] != signature or hexhash(signature.encode()) != layout['topic']
                or layout['source_sha256'] not in source_hashes):
            raise ValueError('V1 history event signature/source mismatch')
    return bundle


@lru_cache(maxsize=1)
def _layouts():
    return {(item['family'], item['topic']): item for item in source_bundle()['layouts']}


def deployment_metadata():
    """Evidenced candidates, with unknown deployment/effective bounds explicit."""
    bundle = source_bundle()
    records = []
    for address, family, evidence_kind in CONTRACTS:
        sources = []
        for source in bundle['sources']:
            text = source['body']
            if source['path'] == 'src/config/Addresses.js':
                text = text.split('42161: {', 1)[1].split('\n  },', 1)[0]
            elif source['path'] == 'sdk/src/configs/contracts.ts':
                text = text.split('[ARBITRUM]: {', 1)[1].split('\n  },', 1)[0]
            elif not source['path'].endswith('subgraph.yaml'):
                continue
            if address in text.lower():
                sources.append({key: source[key] for key in ('url', 'commit', 'path', 'sha256')})
        if not sources:
            raise ValueError('Candidate lacks official Arbitrum address evidence')
        fixtures = [item for item in bundle['receipt_fixtures'] if item['log']['address'].lower() == address]
        records.append({'address': address, 'contract_family': family, 'chain_id': 42161,
            'address_evidence_kind': evidence_kind, 'address_sources': sources,
            'retained_receipt_fixture_count': len(fixtures),
            'source_bundle_sha256': BUNDLE_SHA256, 'deployment_block': None,
            'historical_effective_from_block': None, 'historical_effective_to_block': None,
            'historical_bytecode_verified': False, 'complete_historical_deployment_inventory': False})
    return records


def describe(config=None):
    return {'adapter': 'gmx_local_v1_history', 'candidates': deployment_metadata(),
        'source_bundle': str(BUNDLE_PATH), 'source_bundle_sha256': BUNDLE_SHA256,
        'supported_event_signatures': len(_layouts()),
        'configuration_scope': 'emitted PositionRouter/BasePositionManager and OrderBook settings/initialization',
        'complete_historical_rules': False, 'complete_account_cash_flows': False,
        'gaps': [
            {'component': 'VaultPriceFeed', 'address': None,
             'state': 'historical_candidate_address_and_deployment_linkage_unverified',
             'event_recovery_limit': 'retained_official_VaultPriceFeed_source_setters_emit_no_events',
             'next_requirement': 'verified_historical_writer_transactions_or_state_and_deployment_links'},
            {'component': 'FastPriceFeed', 'address': '0x73fe72c9caa0faf0e488570d5898984783e728df',
             'state': 'native_logs_queued_candidate_historical_ABI_only_declares_SetPrice',
             'event_recovery_limit': 'price_observation_is_not_configuration_or_active_oracle_selection',
             'next_requirement': 'complete_successor_feed_and_silent_setter_writer_inventory'},
        ],
        'quality_limitations': LIMITATIONS}


def initial_tasks(config):
    study_start, study_end, followup = _bounds(config)
    intervals = [(0, study_start)] + list(_months(study_start, followup, (study_end,)))
    initial = config.get('v1_history_initial_block_span', 1000)
    maximum = config.get('v1_history_maximum_block_span', 1_000_000)
    if (not isinstance(initial, int) or isinstance(initial, bool)
            or not isinstance(maximum, int) or isinstance(maximum, bool)
            or not 1 <= initial <= maximum):
        raise ValueError('Invalid V1 history block-span configuration')
    tasks = []
    for contract in deployment_metadata():
        address, family = contract['address'], contract['contract_family']
        for start, end in intervals:
            entity = {'PositionRouter': 'positionRouterLogs', 'OrderBook': 'orderBookLogs',
                      'FastPriceFeed': 'fastPriceFeedLogs'}[family]
            task = {'id': f'v1:requestHistory:{address}:{start}:{end}',
                'protocol': 'v1', 'chain_id': 42161, 'source_module': 'gmx_local_v1_history',
                'entity': entity,
                'table': 'v1_feed_events' if family == 'FastPriceFeed' else 'v1_request_events',
                'service': 'arbitrum-public-rpc', 'url': RPC_URL,
                'dialect': 'rpc_logs', 'address': address, 'contract_family': family,
                'start': start, 'end': end, 'time_field': 'timestamp',
                'order_by': 'native-log-order', 'scope': _scope(start, study_start, study_end),
                'priority': 14 if start == 0 or start >= study_end else 32,
                'initial_block_span': initial, 'maximum_block_span': maximum,
                'target_response_bytes': 2_000_000, 'max_response_bytes': 16 * 1024 * 1024,
                'account_scope': 'all_candidate_contract_accounts_and_tokens',
                'source_bundle_sha256': BUNDLE_SHA256,
                'address_source_sha256': [source['sha256'] for source in contract['address_sources']],
                'deployment_block': None, 'historical_deployment_applicability_verified': False,
                'complete_historical_rule_inventory': False, 'quality_limitations': list(LIMITATIONS)}
            if start == 0:
                task['from_block'] = 0
            tasks.append(task)
    return sorted(tasks, key=lambda task: (task['priority'], task['start'], task['address']))


def log_request(task, start, span, end):
    if not 0 <= start < end or span < 1:
        raise ValueError('Invalid exclusive V1 request-history range')
    return {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getLogs', 'params': [{
        'address': task['address'], 'fromBlock': hex(start),
        'toBlock': hex(min(start + span, end) - 1)}]}


def _bytes(value):
    if not isinstance(value, str) or not value.startswith('0x') or len(value) % 2:
        raise ValueError('Invalid ABI hexadecimal bytes')
    return bytes.fromhex(value[2:])


def _scalar(kind, word):
    if len(word) != 32:
        raise ValueError('Truncated ABI word')
    number = int.from_bytes(word, 'big')
    if kind == 'address':
        if number >> 160:
            raise ValueError('Noncanonical ABI address')
        return '0x' + word[-20:].hex()
    if kind == 'bool':
        if number not in (0, 1):
            raise ValueError('Noncanonical ABI bool')
        return bool(number)
    if kind == 'bytes32':
        return '0x' + word.hex()
    if kind == 'uint256':
        return str(number)
    if kind == 'int256':
        return str(number - (1 << 256) if number >> 255 else number)
    raise ValueError('Unsupported known ABI scalar ' + kind)


def decode_log(task, log):
    """Lossless scalar/dynamic-array decoder; unknown layouts return None."""
    layout = _layouts().get((task['contract_family'], log['topics'][0].lower()))
    if layout is None:
        return None
    event = layout['event']
    indexed = [item for item in event['inputs'] if item.get('indexed')]
    plain = [item for item in event['inputs'] if not item.get('indexed')]
    if len(log['topics']) != len(indexed) + 1:
        raise ValueError('Known ABI topic count differs')
    body = _bytes(log['data'])
    head = len(plain) * 32
    if len(body) < head or len(body) % 32:
        raise ValueError('Known ABI data head truncated or unaligned')
    fields = {item['name']: _scalar(item['type'], _bytes(topic))
              for item, topic in zip(indexed, log['topics'][1:])}
    regions = [(0, head)] if head else []
    for position, item in enumerate(plain):
        kind = item['type']
        word = body[position * 32:(position + 1) * 32]
        if kind.endswith('[]'):
            offset = int.from_bytes(word, 'big')
            if offset < head or offset % 32 or offset + 32 > len(body):
                raise ValueError('Known ABI dynamic offset outside tail')
            count = int.from_bytes(body[offset:offset + 32], 'big')
            finish = offset + 32 + count * 32
            if finish > len(body):
                raise ValueError('Known ABI dynamic array truncated')
            fields[item['name']] = [_scalar(kind[:-2], body[index:index + 32])
                for index in range(offset + 32, finish, 32)]
            regions.append((offset, finish))
        else:
            fields[item['name']] = _scalar(kind, word)
    cursor = 0
    for start, end in sorted(regions):
        if start != cursor:
            raise ValueError('Known ABI overlapping or unaccounted data')
        cursor = end
    if cursor != len(body):
        raise ValueError('Known ABI trailing data')
    return {'name': event['name'], 'fields': fields,
            'signature': layout['signature'], 'source_sha256': layout['source_sha256']}


def validate_logs(task, logs, start, end):
    validate_native_logs(task, logs, start, end)
    candidates = {(address, family) for address, family, _ in CONTRACTS}
    if (task['address'].lower(), task['contract_family']) not in candidates:
        raise ValueError('V1 history task has an unevidenced contract/family')
    # Raw logs remain usable when an unknown or incompatible layout is returned.
    # normalise_row records a decoding gap instead of dropping the entire range.


def _classification(name):
    if name in ('SetPrice', 'PriceData', 'MaxCumulativeDeltaDiffExceeded'):
        return 'oracle_observation', None
    if name in ('EnableFastPrice', 'DisableFastPrice'):
        return 'oracle_control_observation', None
    if name == 'Initialize':
        return 'initialization', None
    for prefix, action in (('Create', 'create'), ('Update', 'update'),
                           ('Execute', 'execute'), ('Cancel', 'cancel')):
        if name.startswith(prefix) and name.endswith(('Position', 'Order')):
            return 'request', action
    if name.startswith(('Set', 'Update')):
        return 'configuration', None
    if name == 'WithdrawFees':
        return 'fee_withdrawal', None
    return 'context', None


def normalise_row(task, log):
    decoded = None
    error = None
    try:
        decoded = decode_log(task, log)
    except (ValueError, KeyError, IndexError) as exc:
        error = str(exc)
    fields = decoded['fields'] if decoded else {}
    name = decoded['name'] if decoded else None
    category, action = _classification(name) if name else ('unknown', None)
    account = fields.get('account') if category == 'request' else None
    direction = 'increase' if name and 'Increase' in name else 'decrease' if name and 'Decrease' in name else 'swap' if name and 'Swap' in name else None
    # Preserve the misspelled ordexIndex in the official SwapOrder ABI while
    # providing a separately named common order-index field.
    index = fields.get('orderIndex', fields.get('ordexIndex', fields.get('index')))
    key = (f"v1:{task['address'].lower()}:{direction}:{account}:{index}"
           if account is not None and index is not None else None)
    result = dict(log)
    for field in ('blockNumber', 'transactionIndex', 'logIndex', 'blockTimestamp'):
        value = result.get(field)
        if isinstance(value, str) and value.startswith('0x'):
            result[field + '_hex'] = value
            result[field] = int(value, 16)
    result.update(chain_id=42161, protocol='v1', source_entity=task['entity'],
        event_name=name, event_category=category, request_action=action,
        contract_family=task['contract_family'], emitter=task['address'].lower(),
        event_signature=log['topics'][0].lower(), decoded_signature=decoded['signature'] if decoded else None,
        abi_source_sha256=decoded['source_sha256'] if decoded else None,
        decode_status='decoded_known_event_signature' if decoded else 'known_signature_decode_gap' if error else 'unknown_signature_raw_retained',
        decode_error=error, event_fields_raw_json=json.dumps(fields, sort_keys=True, separators=(',', ':')),
        account=account, indexToken=fields.get('indexToken'), collateralToken=fields.get('collateralToken'),
        oracle_token=fields.get('token') if category == 'oracle_observation' else None,
        oracle_price_raw=fields.get('price') if category == 'oracle_observation' else None,
        oracle_price_scale=None, exact_vault_min_max_price_verified=False,
        path=fields.get('path'), isLong=fields.get('isLong'), receiver=fields.get('receiver'),
        request_kind=direction, request_index_raw=index, request_identity=key,
        request_identity_status='contract_account_kind_index' if key else 'requires_transaction_calldata_join' if category == 'request' else 'not_a_request',
        source_reported_request_block_raw=fields.get('blockNumber'),
        source_reported_request_time_raw=fields.get('blockTime'),
        request_is_candidate_observation=action in ('create', 'update'),
        request_is_terminal_observation=action in ('execute', 'cancel'),
        cancellation_is_cash_refund_proof=False, native_refund_verified=False,
        settlement_complete=False, complete_account_equity=False,
        configuration_write_observed=category in ('configuration', 'initialization'),
        full_historical_rule_state_verified=False, historical_deployment_applicability_verified=False,
        timestamp=None, block_timestamp=None, public_available_at=None,
        timestamp_status='pending_hash_verified_block_header_join',
        block_number=int(log['blockNumber'], 16), block_hash=log['blockHash'].lower(),
        transaction_hash=log['transactionHash'].lower(), transaction_index=int(log['transactionIndex'], 16),
        log_index=int(log['logIndex'], 16), native_source_id=f"42161:{log['transactionHash'].lower()}:{int(log['logIndex'], 16)}")
    for field in ('sizeDelta', 'collateralDelta', 'amountIn', 'minOut', 'amountOut',
                  'acceptablePrice', 'triggerPrice', 'triggerRatio', 'triggerAboveThreshold',
                  'executionFee', 'executionPrice', 'purchaseToken', 'purchaseTokenAmount'):
        result[field] = fields.get(field)
    return result


normalize_log = normalise_row
normalize_row = normalise_row
