"""Pure indexed Config planning/interpretation, staged outside production.

The GET controller has a 1000-record cap and no proved cursor. Every saturated
range must split; a saturated single block stays unresolved. These are indexer
observations, never substitutes for native block/receipt or state proofs.
"""
from copy import deepcopy
from pathlib import Path
import json
import re
import sys
from urllib.parse import urlencode

from gmx_local_store import canonical, digest
from gmx_local_oracles import decode_event
import gmx_local_rules as rules

BASE = 'https://arbitrum.blockscout.com/api'
SERVICE = 'arbitrum-blockscout'
CAP = 1000
VERSION = 1
EVENT_NAMES = tuple(rules.EVENT_VALUE_TYPES)


def _block(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError('Block bound must be a nonnegative exact integer')
    return value


def _quantity(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)', value) or len(value) > 66:
        raise ValueError('Expected exact source hexadecimal quantity')
    return int(value, 16)


def _hex(value, size=None):
    if not isinstance(value, str) or not re.fullmatch(r'0x(?:[0-9a-fA-F]{2})*', value):
        raise ValueError('Expected original hexadecimal bytes')
    if size is not None and len(value) != 2 + size * 2:
        raise ValueError('Wrong hash/address byte length')
    return value.lower()


def _bounds(task):
    lo, hi = _block(task['from_block']), _block(task['to_block_exclusive'])
    if lo >= hi:
        raise ValueError('Expected nonempty [from_block,to_block_exclusive)')
    if (task.get('chain_id') != 42161 or type(task.get('chain_id')) is not int
            or task['address'] != rules.EMITTER or task['event_name'] not in EVENT_NAMES
            or task['topic1'] != rules.EVENT_TOPICS[task['event_name']] or task.get('planner_version') != VERSION
            or type(task.get('planner_version')) is not int):
        raise ValueError('Task differs from supported candidate contract/event scope')
    if 'id' in task and task['id'] != _identity(task):
        raise ValueError('Task identity differs from its immutable query fields')
    return lo, hi


def _identity(task):
    return 'v2:indexedConfigWrites:' + digest(canonical({k: task[k] for k in (
        'chain_id', 'address', 'event_name', 'topic1', 'from_block', 'to_block_exclusive', 'planner_version')}).encode())[:32]


def tasks(from_block, to_block_exclusive, *, event_names=EVENT_NAMES):
    """Explicit frozen block ranges only; no deployment or timestamp inference."""
    if not event_names or len(set(event_names)) != len(event_names) or any(x not in EVENT_NAMES for x in event_names):
        raise ValueError('Specify a unique nonempty subset of the five Config names')
    result = []
    for name in event_names:
        task = {'protocol': 'v2', 'chain_id': 42161, 'entity': 'indexedConfigWrites',
                'table': 'indexed_risk_parameter_observations', 'dialect': 'indexed_config_logs',
                'source_module': 'gmx_local_indexed_rules', 'planner_version': VERSION,
                'service': SERVICE, 'method': 'GET', 'address': rules.EMITTER,
                'event_name': name, 'topic1': rules.EVENT_TOPICS[name],
                'from_block': from_block, 'to_block_exclusive': to_block_exclusive,
                'source_record_cap': CAP, 'scope': 'candidate_contract_indexed_Config_events',
                'historical_deployment_applicability_verified': False}
        _bounds(task); task['id'] = _identity(task); task['url'] = query(task)
        result.append(task)
    return result


def query(task):
    lo, hi = _bounds(task)
    return BASE + '?' + urlencode({'module': 'logs', 'action': 'getLogs',
        'fromBlock': lo, 'toBlock': hi - 1, 'address': task['address'], 'topic1': task['topic1']})


def split_tasks(task):
    """Parent evidence remains retained; child coverage cannot inherit its cap."""
    lo, hi = _bounds(task)
    if hi - lo == 1:
        return []
    mid = (lo + hi) // 2
    children = []
    for left, right in ((lo, mid), (mid, hi)):
        child = deepcopy(task)
        child.update(from_block=left, to_block_exclusive=right)
        child['id'] = _identity(child); child['url'] = query(child)
        children.append(child)
    return children


def projection(row):
    if not isinstance(row, dict) or not isinstance(row.get('topics'), list) or not 2 <= len(row['topics']) <= 4:
        raise ValueError('Malformed indexed log/topic list')
    topics = list(row['topics'])
    while topics and topics[-1] is None:
        topics.pop()
    if len(topics) < 2 or any(x is None for x in topics):
        raise ValueError('Only trailing null topic padding is supported')
    return {'address': _hex(row['address'], 20), 'topics': [_hex(x, 32) for x in topics],
            'data': _hex(row['data']), 'block_number': _quantity(row['blockNumber']),
            'transaction_hash': _hex(row['transactionHash'], 32),
            'transaction_index': _quantity(row['transactionIndex']), 'log_index': _quantity(row['logIndex'])}


def parse(task, response):
    lo, hi = _bounds(task)
    if not isinstance(response, dict):
        raise ValueError('Indexer response must be an object')
    if response.get('status') == '0' and response.get('message') == 'No logs found' and response.get('result') == []:
        raw_rows = []
    elif response.get('status') == '1' and response.get('message') == 'OK' and isinstance(response.get('result'), list):
        raw_rows = response['result']
    else:
        raise ValueError('Indexer application error, incomplete indexing or unknown empty response')
    if len(raw_rows) > CAP:
        raise ValueError('Indexer response exceeds documented cap')
    result, ids, tx_anchors, block_positions, block_hashes = [], set(), {}, {}, {}
    previous = None
    for raw in raw_rows:
        p = projection(raw)
        order = (p['block_number'], p['log_index'])
        identity = '42161:' + p['transaction_hash'] + ':' + str(p['log_index'])
        if identity in ids or previous is not None and order <= previous:
            raise ValueError('Repeated physical-identity candidate or non-increasing source order')
        if not lo <= p['block_number'] < hi or p['address'] != task['address'] or p['topics'][1] != task['topic1']:
            raise ValueError('Indexed log outside requested contract/name/block filter')
        anchor = (p['block_number'], p['transaction_index'])
        if (p['transaction_hash'] in tx_anchors and tx_anchors[p['transaction_hash']] != anchor
                or anchor in block_positions and block_positions[anchor] != p['transaction_hash']):
            raise ValueError('Indexed transaction/block-position claims conflict')
        tx_anchors[p['transaction_hash']] = anchor; block_positions[anchor] = p['transaction_hash']
        if 'removed' in raw and raw['removed'] is not False:
            raise ValueError('Explicit removed field must be false')
        if 'blockHash' in raw:
            value = _hex(raw['blockHash'], 32)
            if p['block_number'] in block_hashes and block_hashes[p['block_number']] != value:
                raise ValueError('Indexed source supplies contradictory block hashes')
            block_hashes[p['block_number']] = value
        for key in ('timeStamp', 'gasPrice', 'gasUsed'):
            if key in raw:
                _quantity(raw[key])
        # Reuse only the data/topics ABI decoder, never the native normalizer
        # that requires a real native blockHash and would assert native order.
        event = None
        if p['topics'][0] == rules.EVENT_LOG1:
            event = decode_event({'topics': p['topics'], 'data': p['data']})
            if event['name'] != task['event_name'] or len(p['topics']) != 3:
                raise ValueError('Known EventLog1 name differs from indexed topic')
            rules._validate_value(event)
            if event['items']['baseKey'].lower() != p['topics'][2]:
                raise ValueError('Indexed baseKey differs from decoded data')
        ids.add(identity); previous = order
        result.append({'id': identity, 'source_projection': p, 'source_raw': deepcopy(raw), 'decoded_event': event})
    return result


def response_validation_error(task, payload, parsed):
    try:
        if payload is not None:
            raise ValueError('This is a GET route without payload')
        parse(task, parsed)
    except (ValueError, KeyError, TypeError) as exc:
        return str(exc)
    return None


def outcome(task, rows):
    """Called only after parse. Durable child enqueue precedes parent supersession."""
    lo, hi = _bounds(task)
    if len(rows) > CAP:
        raise ValueError('Unvalidated response exceeds source cap')
    saturated = len(rows) == CAP
    children = split_tasks(task) if saturated and hi - lo > 1 else []
    return {'status': 'superseded_by_split_required' if children else 'source_limited' if saturated
                         else 'available_indexed_range_response',
            'source_query_exhausted_below_cap': not saturated,
            'source_reported_empty': not rows, 'split_required': bool(children), 'children': children,
            'single_block_saturation': saturated and hi - lo == 1,
            'gap': 'indexed_Config_single_block_1000_cap_without_cursor' if saturated and hi - lo == 1 else None,
            'native_range_complete': False, 'indexer_historical_completeness_verified': False,
            'full_rule_history_complete': False}


def normalise_row(task, row):
    event, p, raw = row['decoded_event'], row['source_projection'], row['source_raw']
    items = event['items'] if event else {}
    value = items.get('value')
    return {'source_id': 'blockscout:indexedConfig:' + row['id'], 'native_identity_candidate': row['id'],
            'chain_id': 42161, 'protocol': 'v2', 'source_entity': 'indexedConfigWrites',
            'source_block_number': p['block_number'], 'source_transaction_hash': p['transaction_hash'],
            'source_transaction_index': p['transaction_index'], 'source_log_index': p['log_index'],
            'source_address': p['address'], 'source_topics_json': canonical(p['topics']), 'source_data_hex': p['data'],
            'source_raw_json': canonical(raw), 'source_url': query(task),
            'indexed_block_hash': raw.get('blockHash'), 'indexed_removed': raw.get('removed'),
            'indexed_timestamp_raw': raw.get('timeStamp'), 'timestamp': None,
            'native_header_timestamp_verified': False, 'native_log_order_verified': False,
            'comparison_to_authenticated_native_log_verified': False,
            'requested_event_name': task['event_name'], 'decoded_event_name': event['name'] if event else None,
            'decode_status': 'known_Config_EventLog1' if event else 'unknown_topic0_raw_retained',
            'event_fields_json': canonical(items) if event else None,
            'event_array_fields_json': canonical(event['arrayItems']) if event else None,
            'base_key': items.get('baseKey'), 'key_data_raw': items.get('data'),
            'value_raw': ('true' if value else 'false') if type(value) is bool else value,
            'value_bool': value if type(value) is bool else None,
            'value_type': rules.EVENT_VALUE_TYPES[task['event_name']] if event else None,
            'value_unit': 'parameter_specific_raw_configuration_value',
            'reported_writer_contract': event['msgSender'] if event else None,
            'writer_to_DataStore_verified': False, 'effective_state_write_verified': False,
            'effective_interval_verified': False, 'historical_deployment_applicability_verified': False}


def describe(config=None):
    return {'source': BASE, 'candidate_emitter': rules.EMITTER, 'event_names': list(EVENT_NAMES),
            'requests_per_unsplit_range': 5, 'record_cap_per_name': CAP,
            'cursor_supported': False, 'range_bounds': 'explicit integer [from_block,to_block_exclusive)',
            'unknown_topic0': 'retain all matched name-topic rows; decode only verified EventLog1 shape',
            'integration': 'Explicit indexed_config_collection opt-in and exact indexed_config_ranges only.',
            'provenance': 'Caller persists original GET and raw result before parsed rows/child journal/checkpoint.',
            'completeness': 'Uncapped endpoint response is not proof all historical logs or silent setting writes exist.',
            'full_rule_history_complete': False}


def initial_tasks(config):
    """Explicit opt-in only; no inferred deployment, date bounds or new requests."""
    if not config.get('indexed_config_collection', False):
        return []
    configured = config.get('indexed_config_ranges', [])
    if not isinstance(configured, list):
        raise ValueError('indexed_config_ranges must be an explicit list')
    from gmx_local_indexed_rules_runner import plan_tasks
    result, known = [], set()
    for row in configured:
        if not isinstance(row, dict) or set(row) - {'from_block', 'to_block_exclusive', 'event_names'}:
            raise ValueError('Unknown indexed Config range configuration field')
        for task in plan_tasks(row['from_block'], row['to_block_exclusive'],
                               event_names=row.get('event_names', EVENT_NAMES)):
            if task['id'] not in known:
                result.append(task); known.add(task['id'])
    return result
