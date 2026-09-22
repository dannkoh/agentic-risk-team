"""Bounded configuration-write observations at one evidenced V2 EventEmitter.

No network or writes occur here. The shared runner retrieves contiguous RPC log
ranges and block headers. This captures the five evidenced Config setter event
names, not silent DataStore writes, every controller or a complete rule regime.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from gmx_local_charts import _epoch
from gmx_local_oracles import EMITTER, EVENT_LOG1, RPC_URL, decode_event
from gmx_local_v1 import adaptive_span, validate_logs as _validate_native_logs

EVENT_VALUE_TYPES = {'SetUint': 'uint256', 'SetInt': 'int256', 'SetBool': 'bool',
                     'SetAddress': 'address', 'SetBytes32': 'bytes32'}
NORMALIZATION_VERSION = 2
REFERENCE_DIRECTORY = '.local/gmx-recovery/rules-charges'
SOURCE_FILES = (
    REFERENCE_DIRECTORY + '/eth2023-config.sol',
    REFERENCE_DIRECTORY + '/config.sol',
    REFERENCE_DIRECTORY + '/keys.sol',
    '.local/gmx-audit/v2/evidence/reused-EventEmitter.sol',
    '.local/gmx-audit/v2/evidence/reused-EventUtils.sol',
    REFERENCE_DIRECTORY + '/keccak.py',
    REFERENCE_DIRECTORY + '/evidence/006-early-setting-history.request.json',
    '.local/gmx-audit/v2/datastore-deployment.json',
)
LIMITATIONS = [
    'one_candidate_EventEmitter_contract_not_all_historical_deployments',
    'silent_direct_DataStore_and_other_controller_writes_not_collected',
    'writer_to_DataStore_and_deployed_implementation_linkage_unverified',
    'specialized_oracle_provider_and_other_named_configuration_events_not_collected',
    'all_market_and_global_configuration_writes_retained_not_all_decision_applicable',
    'value_units_and_data_ABI_depend_on_parameter_key_and_regime',
    'observed_write_does_not_prove_an_unchanged_setting_until_next_observation',
    'empty_data_storage_key_differs_between_retained_historical_and_current_sources',
]

# Keccak-256 copied from the retained helper; checked against saved RPC vectors.
"""Small Keccak-256 implementation; outputs checked against saved RPC hashes."""
RC = [0x1,0x8082,0x800000000000808a,0x8000000080008000,0x808b,0x80000001,0x8000000080008081,0x8000000000008009,0x8a,0x88,0x80008009,0x8000000a,0x8000808b,0x800000000000008b,0x8000000000008089,0x8000000000008003,0x8000000000008002,0x8000000000000080,0x800a,0x800000008000000a,0x8000000080008081,0x8000000000008080,0x80000001,0x8000000080008008]
ROT = [[0,36,3,41,18],[1,44,10,45,2],[62,6,43,15,61],[28,55,25,21,56],[27,20,39,8,14]]
MASK=(1<<64)-1
def rol(v,n):return ((v<<n)|(v>>(64-n)))&MASK if n else v
def keccak_digest(raw):
    data=bytearray(raw);padding=136-len(data)%136
    data.extend(b'\x81' if padding==1 else b'\x01'+b'\0'*(padding-2)+b'\x80');a=[0]*25
    for offset in range(0,len(data),136):
        for i in range(17):a[i]^=int.from_bytes(data[offset+8*i:offset+8*i+8],'little')
        for rc in RC:
            c=[a[x]^a[x+5]^a[x+10]^a[x+15]^a[x+20] for x in range(5)]
            d=[c[(x-1)%5]^rol(c[(x+1)%5],1) for x in range(5)]
            for x in range(5):
                for y in range(5):a[x+5*y]^=d[x]
            b=[0]*25
            for x in range(5):
                for y in range(5):b[y+5*((2*x+3*y)%5)]=rol(a[x+5*y],ROT[x][y])
            for x in range(5):
                for y in range(5):a[x+5*y]=b[x+5*y]^((~b[(x+1)%5+5*y])&b[(x+2)%5+5*y])
            a[0]^=rc
    return b''.join(x.to_bytes(8,'little') for x in a)[:32]
def hexhash(raw):return '0x'+keccak_digest(raw).hex()
def abi_string(s):
    b=s.encode();return (32).to_bytes(32,'big')+len(b).to_bytes(32,'big')+b+b'\0'*((-len(b))%32)


EVENT_TOPICS = {name: hexhash(name.encode()) for name in EVENT_VALUE_TYPES}


def describe(config):
    reference = Path(config['reference_root'])
    historical = (reference / SOURCE_FILES[0]).read_text()
    recent = (reference / SOURCE_FILES[1]).read_text()
    for name in EVENT_VALUE_TYPES:
        pattern = r'eventEmitter\.emitEventLog1\(\s*"' + name + r'",\s*baseKey,\s*eventData\s*\)'
        if not re.search(pattern, historical) or not re.search(pattern, recent):
            raise ValueError('Retained configuration event proof missing: ' + name)
    template = json.loads((reference / SOURCE_FILES[6]).read_text())
    query = template['payload'][0]['params'][0]
    if template['url'] != RPC_URL or query['address'].lower() != EMITTER or query['topics'][1] != EVENT_TOPICS['SetUint']:
        raise ValueError('Retained SetUint request disagrees with emitter/topic derivation')
    if hexhash(b'') != '0xc5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470':
        raise ValueError('Keccak empty input vector mismatch')
    names = {}
    source = (reference / SOURCE_FILES[2]).read_text()
    for name, literal in re.findall(r'bytes32\s+public\s+constant\s+(\w+)\s*=\s*keccak256\(abi\.encode\("([^"\n]+)"\)\)', source):
        names[hexhash(abi_string(literal))] = name
    deployment = json.loads((reference / SOURCE_FILES[7]).read_text())
    return {'adapter': 'gmx_local_rules', 'candidate_contract': EMITTER,
        'event_topics': EVENT_TOPICS, 'known_event_signature': EVENT_LOG1,
        'source_evidence': [{'path': str(reference / relative),
                             'sha256': hashlib.sha256((reference / relative).read_bytes()).hexdigest()}
                            for relative in SOURCE_FILES],
        'base_key_names_from_retained_reference': names,
        'reference_DataStore_address': deployment['address'],
        'reference_DataStore_address_is_historically_bound_to_every_observed_writer': False,
        'reference_DataStore_setter_events_in_ABI': [item['name'] for item in deployment['abi'] if item['type'] == 'event'],
        'historical_empty_data_key_formula': 'keccak256(baseKey || data)',
        'recent_empty_data_key_formula': 'data.length == 0 ? baseKey : keccak256(baseKey || data)',
        'empty_data_regime_resolved': False, 'complete_historical_rule_inventory': False,
        'quality_limitations': LIMITATIONS}


def initial_tasks(config):
    if int(config.get('chain_id', 42161)) != 42161:
        raise ValueError('Rules adapter supports Arbitrum One only')
    description = describe(config)
    start = _epoch('2023-07-01T00:00:00Z')
    study_start = _epoch(config['study_start_utc'])
    study_end = _epoch(config['study_end_exclusive_utc'])
    end = _epoch(config['followup_end_exclusive_utc'])
    if not study_start < study_end <= end:
        raise ValueError('Invalid frozen rule acquisition boundaries')
    points = {start, end}
    cursor = start
    while cursor < end:
        date = datetime.fromtimestamp(cursor, timezone.utc)
        year, month = (date.year + 1, 1) if date.month == 12 else (date.year, date.month + 1)
        cursor = int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp())
        if cursor < end:
            points.add(cursor)
    for boundary in (study_start, study_end):
        if start < boundary < end:
            points.add(boundary)
    if start >= end:
        return []
    tasks = []
    ordered = sorted(points)
    for lo, hi in zip(ordered, ordered[1:]):
        task = {'id': f'v2:configWrites:setters:{lo}:{hi}', 'protocol': 'v2',
            'source_module': 'gmx_local_rules', 'entity': 'configWrites', 'table': 'risk_parameters',
            'chain_id': 42161, 'service': 'arbitrum-public-rpc', 'url': RPC_URL, 'dialect': 'rpc_logs',
            'address': EMITTER, 'topics': [None, list(EVENT_TOPICS.values())],
            'start': lo, 'end': hi, 'time_field': 'timestamp', 'order_by': 'native-log-order',
            'scope': 'candidate_config_contract_followup' if lo >= study_end else 'candidate_config_contract_study',
            'priority': 13 if datetime.fromtimestamp(lo, timezone.utc).strftime('%Y-%m') in ('2023-07', '2024-03', '2026-09') else 33,
            'initial_block_span': int(config.get('v2_rules_initial_block_span', 1000)),
            'maximum_block_span': int(config.get('v2_rules_maximum_block_span', 100000)),
            'target_response_bytes': 2_000_000,
            'source_evidence': description['source_evidence'],
            'base_key_names': description['base_key_names_from_retained_reference'],
            'quality_limitations': LIMITATIONS,
            'historical_deployment_applicability_verified': False,
            'complete_historical_rule_inventory': False}
        if not 1 <= task['initial_block_span'] <= task['maximum_block_span']:
            raise ValueError('Invalid rule RPC block-span configuration')
        tasks.append(task)
    return sorted(tasks, key=lambda task: (task['priority'], task['start']))


def log_request(task, start, span, end):
    if not 0 <= start < end or span < 1:
        raise ValueError('Invalid exclusive configuration log range')
    return {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_getLogs', 'params': [{
        'address': task['address'], 'fromBlock': hex(start), 'toBlock': hex(min(start + span, end) - 1),
        'topics': task['topics']}]}


def _hex(value, size=None):
    if not isinstance(value, str) or not value.startswith('0x') or len(value) % 2:
        raise ValueError('Expected exact hexadecimal configuration data')
    decoded = bytes.fromhex(value[2:])
    if size is not None and len(decoded) != size:
        raise ValueError('Wrong byte length in configuration event')
    return decoded


def _validate_value(event):
    items, name = event['items'], event['name']
    _hex(items.get('baseKey'), 32)
    _hex(items.get('data'))
    value = items.get('value')
    value_type = EVENT_VALUE_TYPES[name]
    if value_type in ('uint256', 'int256'):
        if not isinstance(value, str) or not re.fullmatch(r'-?[0-9]+', value):
            raise ValueError('Integer configuration value lost exact source precision')
        number = int(value)
        if value_type == 'uint256' and not 0 <= number < 1 << 256 or value_type == 'int256' and not -(1 << 255) <= number < 1 << 255:
            raise ValueError('Configuration value exceeds declared integer type')
    elif value_type == 'bool':
        if not isinstance(value, bool):
            raise ValueError('Configuration bool must remain a bool')
    else:
        _hex(value, 20 if value_type == 'address' else 32)


def validate_logs(task, logs, start, end):
    _validate_native_logs(task, logs, start, end)
    allowed = set(task['topics'][1])
    for log in logs:
        if len(log['topics']) < 2 or log['topics'][1].lower() not in allowed:
            raise ValueError('Configuration event name topic differs from query')
        if log['topics'][0].lower() == EVENT_LOG1:
            event = decode_event(log)
            if event['name'] not in EVENT_VALUE_TYPES or EVENT_TOPICS[event['name']] != log['topics'][1].lower():
                raise ValueError('Configuration ABI event name and indexed name disagree')
            _validate_value(event)
            if event['items']['baseKey'].lower() != log['topics'][2].lower():
                raise ValueError('Configuration indexed baseKey disagrees with event data')


def validate_normalization_version(version):
    if type(version) is not int or version not in (1, 2):
        raise ValueError('Unsupported Config normalization version')
    return version


def normalize_log(task, log, normalization_version=NORMALIZATION_VERSION):
    validate_normalization_version(normalization_version)
    known = log['topics'][0].lower() == EVENT_LOG1
    event = decode_event(log) if known else None
    if event:
        _validate_value(event)
    items = event['items'] if event else {}
    base_key = items.get('baseKey')
    data = items.get('data')
    concatenated = hexhash(_hex(base_key, 32) + _hex(data)) if event else None
    modern = base_key if data == '0x' else concatenated
    unambiguous = concatenated == modern if event else False
    value = items.get('value')
    raw_value = ('true' if value else 'false') if isinstance(value, bool) else value
    boolean_value = value if isinstance(value, bool) else None
    block = int(log['blockNumber'], 16)
    result = dict(log)
    # Shared Parquet native-order columns are integer typed. Keep the RPC
    # spellings separately while retaining the original compressed source log.
    for field in ('blockNumber', 'transactionIndex', 'logIndex', 'blockTimestamp'):
        value = result.get(field)
        if isinstance(value, str) and value.startswith('0x'):
            result[field + '_hex'] = value
            result[field] = int(value, 16)
    result.update(chain_id=42161, protocol='v2', source_entity='configWrites',
        event_name=event['name'] if event else None, known_abi_signature=known,
        decode_status='decoded_known_Config_setter_EventLog1' if known else 'unknown_signature_raw_retained',
        base_key=base_key, base_key_name=task.get('base_key_names', {}).get(base_key),
        base_key_name_is_historical_regime_proof=False,
        key_data_raw=data, value_raw=raw_value,
        value_type=EVENT_VALUE_TYPES[event['name']] if event else None,
        # Version 1 accidentally used the last native-field loop value here.
        # Preserve that exact representation only for replay of old pages.
        value_bool=boolean_value if normalization_version == 2 else value if isinstance(value, bool) else None,
        value_unit='parameter_specific_raw_configuration_value', value_scale=None,
        storage_key=concatenated if unambiguous else None,
        historical_concat_storage_key_candidate=concatenated,
        current_getFullKey_storage_key_candidate=modern,
        storage_key_derivation_agrees_across_retained_sources=unambiguous,
        writer_contract=event['msgSender'] if event else None,
        writer_DataStore_linkage_verified=False,
        event_fields_raw_json=json.dumps(items, sort_keys=True, separators=(',', ':')),
        event_array_fields_raw_json=json.dumps(event['arrayItems'], sort_keys=True, separators=(',', ':')) if event else None,
        block_number=block, block_hash=log['blockHash'].lower(),
        transaction_hash=log['transactionHash'].lower(),
        transaction_index=int(log['transactionIndex'], 16), log_index=int(log['logIndex'], 16),
        native_source_id=f"42161:{log['transactionHash'].lower()}:{int(log['logIndex'], 16)}",
        observed_write_event=bool(event), observed_write_block=block if event else None,
        effective_onchain_write_block=block if event else None,
        effective_interval_end_block=None, effective_rule_interval_verified=False,
        timestamp=None, block_timestamp=None, public_available_at=None,
        timestamp_status='pending_hash_verified_block_header_join',
        native_log_order_available=True, emitter=log['address'].lower(),
        historical_deployment_applicability_verified=False,
        full_rule_state_at_decision_verified=False, complete_historical_rule_inventory=False)
    return result


def self_check(config):
    reference = Path(config['reference_root']) / REFERENCE_DIRECTORY
    transactions = json.loads((reference / 'setting-transaction-corroboration.json').read_text())
    expected = json.loads((reference / 'corroborated-config-events.json').read_text())
    expected = {(event['ref']['transactionHash'], event['ref']['logIndex']): event for event in expected}
    task = initial_tasks(config)[0]
    logs = []
    for transaction in transactions.values():
        receipt = transaction['receipt_response']['result']
        if receipt['status'] != '0x1':
            raise ValueError('Retained configuration receipt did not succeed')
        for log in receipt['logs']:
            if log['address'].lower() != EMITTER or log['topics'][1] not in EVENT_TOPICS.values():
                continue
            if log['blockHash'] != receipt['blockHash'] or log['transactionHash'] != receipt['transactionHash']:
                raise ValueError('Configuration native log and receipt identities differ')
            logs.append(log)
    validate_logs(task, logs, 0, 1 << 64)
    ambiguous = 0
    for log in logs:
        row = normalize_log(task, log)
        prior = expected[(row['transaction_hash'], row['log_index'])]
        if json.loads(row['event_fields_raw_json']) != prior['items'] or row['event_name'] != prior['name']:
            raise ValueError('Retained configuration values differ from audited decoder')
        if row['block_hash'] != prior['ref']['blockHash'] or row['block_number'] != prior['ref']['block']:
            raise ValueError('Retained configuration native block identity differs')
        if row['timestamp'] is not None or row['effective_rule_interval_verified']:
            raise ValueError('Invented configuration timestamp or rule interval')
        ambiguous += row['storage_key'] is None
    if len(logs) != len(expected):
        raise ValueError('Retained configuration event inventory differs')
    tasks = sorted(initial_tasks(config), key=lambda task: task['start'])
    if any(left['end'] != right['start'] for left, right in zip(tasks, tasks[1:])):
        raise ValueError('Rule task inventory has a gap or overlap')
    return {'receipt_confirmed_SetUint_events_verified': len(logs),
            'receipts_verified': len(transactions), 'native_fields_and_values_exact': True,
            'event_name_topics_verified_against_Keccak_and_SetUint_receipts': True,
            'other_setter_layouts_supported_by_both_retained_Config_sources': sorted(set(EVENT_VALUE_TYPES) - {'SetUint'}),
            'other_setter_live_examples_present_in_frozen_sample': False,
            'empty_data_storage_keys_left_ambiguous': ambiguous, 'candidate_contract_tasks': len(tasks),
            'timestamps_left_unknown_until_header_join': True, 'complete_historical_rule_inventory': False}
