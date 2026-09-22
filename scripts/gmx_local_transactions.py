"""Targeted immutable transaction/receipt evidence, never a receipt per position.

Pure planners/decoders: the single writer journals every ticket, freezes assigned
batches and passes prior tasks to avoid replaying already requested method/hash
pairs. A successful bounded response closes only that evidence request. It does
not prove settlement, historical configuration completeness or canonicality.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import re

from gmx_local_v1 import RPC_URL
from gmx_local_v1_history import BUNDLE_SHA256, CONTRACTS, source_bundle
from gmx_local_rules import hexhash

CHAIN_ID = 42161
METHODS = {'transaction': 'eth_getTransactionByHash', 'receipt': 'eth_getTransactionReceipt'}
REASONS = {
    'v1_terminal_request_key': 'transaction',
    'v1_queue_execution_receipt': 'receipt',
    'v1_lifecycle_settlement_receipt': 'receipt',
    'refund_missing_receipt': 'receipt',
    'claim_missing_receipt': 'receipt',
    'custody_missing_receipt': 'receipt',
    'settlement_evidence_conflict': 'receipt',
    'setting_write_confirmation': 'receipt',
    'setting_writer_calldata': 'transaction',
    'deployment_binding_transaction': 'transaction',
    'deployment_binding_receipt': 'receipt',
}
ROUTERS = {address for address, family, _ in CONTRACTS if family == 'PositionRouter'}
TERMINALS = {'ExecuteIncreasePosition', 'ExecuteDecreasePosition',
             'CancelIncreasePosition', 'CancelDecreasePosition'}
LIMITATIONS = [
    'targeted_evidence_tickets_not_full_transaction_or_account_cash_inventory',
    'hash_and_block_consistency_not_independent_canonical_header_verification',
    'receipt_success_not_proof_of_account_payment_or_configuration_value',
    'keeper_batch_end_index_not_individual_request_key',
    'wrapper_calls_and_internal_native_transfers_require_separate_evidence',
    'gas_payer_not_necessarily_position_account_no_per_account_gas_allocation',
    'null_or_pending_result_is_unresolved_not_proof_of_absence',
]


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{64}', value):
        raise ValueError('Invalid transaction/block hash')
    return value.lower()


def _address(value, nullable=False):
    if nullable and value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{40}', value):
        raise ValueError('Invalid native address')
    return value.lower()


def _quantity(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)', value):
        raise ValueError('Invalid native hexadecimal quantity')
    return int(value, 16)


def _number(value):
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return _quantity(value)


def _bytes(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x(?:[0-9a-fA-F]{2})*', value):
        raise ValueError('Invalid native byte string')
    return value


def ticket(value):
    """Canonical reason record; caller journals even when its fetch is assigned."""
    result = dict(value)
    result.pop('id', None)
    reason = result.get('reason')
    if reason not in REASONS:
        raise ValueError('Unsupported targeted transaction reason: ' + str(reason))
    kind = result.setdefault('evidence_kind', REASONS[reason])
    if kind != REASONS[reason]:
        raise ValueError('Reason requires ' + REASONS[reason] + ' evidence')
    result['transaction_hash'] = _hash(result['transaction_hash'])
    if result.get('expected_block_hash') is not None:
        result['expected_block_hash'] = _hash(result['expected_block_hash'])
    if result.get('expected_block_number') is not None:
        result['expected_block_number'] = _number(result['expected_block_number'])
    if result.get('expected_to') is not None:
        result['expected_to'] = _address(result['expected_to'])
    result['id'] = 'transaction-ticket:' + hashlib.sha256(_json(result).encode()).hexdigest()
    return result


def tasks(config, tickets, scheduled_tasks=()):
    """New frozen <=20-hash batches; prior assignments suppress network replay.

    Journal input tickets separately before calling: new reasons for an assigned
    hash must survive without changing the old task fingerprint. Assignments are
    considered already scheduled even when pending/deferred, not only completed.
    """
    if config.get('chain_id', CHAIN_ID) != CHAIN_ID:
        raise ValueError('Only evidenced Arbitrum One transactions are supported')
    size = config.get('transaction_evidence_batch_size', 20)
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= 20:
        raise ValueError('Transaction evidence batches must contain 1 through 20 hashes')
    known = {(task['evidence_kind'], _hash(tx)) for task in scheduled_tasks
             if task.get('source_module') == 'gmx_local_transactions'
             for tx in task['transaction_hashes']}
    groups = {kind: {} for kind in METHODS}
    for item in tickets:
        item = ticket(item)
        kind, tx = item['evidence_kind'], item['transaction_hash']
        if (kind, tx) not in known:
            groups[kind].setdefault(tx, {})[item['id']] = item
    result = []
    for kind, hashes in groups.items():
        ordered = sorted(hashes)
        for offset in range(0, len(ordered), size):
            members = ordered[offset:offset + size]
            evidence = sorted((item for tx in members for item in hashes[tx].values()), key=lambda t: t['id'])
            # Conflicting anchors are evidence conflicts, never silently ignored.
            for tx in members:
                for key in ('expected_block_hash', 'expected_block_number', 'expected_to'):
                    anchors = {item[key] for item in hashes[tx].values() if item.get(key) is not None}
                    if len(anchors) > 1:
                        raise ValueError('Conflicting transaction ticket anchors: ' + tx + ':' + key)
            identity = hashlib.sha256(_json([CHAIN_ID, kind, members]).encode()).hexdigest()[:32]
            result.append({'id': 'shared:transactionEvidence:' + kind + ':' + identity,
                'protocol': 'shared', 'chain_id': CHAIN_ID, 'source_module': 'gmx_local_transactions',
                'entity': 'transactions' if kind == 'transaction' else 'transactionReceipts',
                'table': 'transaction_evidence' if kind == 'transaction' else 'transaction_receipts',
                'service': 'arbitrum-public-rpc', 'url': RPC_URL, 'dialect': 'rpc_transactions',
                'method': 'POST', 'rpc_method': METHODS[kind], 'evidence_kind': kind,
                'transaction_hashes': members, 'evidence_tickets': evidence,
                'page_size': len(members), 'max_response_bytes': 16 * 1024 * 1024,
                'scope': 'explicit_missing_native_evidence', 'start': None, 'end': None,
                'time_field': None, 'priority': 14, 'source_bundle_sha256': BUNDLE_SHA256,
                'completion_status': 'available_response_collected',
                'quality_limitations': list(LIMITATIONS)})
    return result


def payload(task):
    kind = task['evidence_kind']
    members = task['transaction_hashes']
    if (kind not in METHODS or task['rpc_method'] != METHODS[kind]
            or not 1 <= len(members) <= 20 or len(set(members)) != len(members)):
        raise ValueError('Invalid targeted transaction batch')
    return [{'jsonrpc': '2.0', 'id': index + 1, 'method': METHODS[kind], 'params': [_hash(tx)]}
            for index, tx in enumerate(members)]


def _validate_result(task, result, expected_hash):
    if not isinstance(result, dict):
        raise ValueError('Transaction result is not an object')
    kind = task['evidence_kind']
    if expected_hash not in task['transaction_hashes']:
        raise ValueError('Transaction is outside the declared task membership')
    native_hash = _hash(result.get('hash' if kind == 'transaction' else 'transactionHash'))
    if native_hash != expected_hash:
        raise ValueError('Returned transaction hash differs from requested hash')
    block_hash = _hash(result.get('blockHash'))
    block = _quantity(result.get('blockNumber'))
    index = _quantity(result.get('transactionIndex'))
    _address(result.get('from'))
    target = _address(result.get('to'), nullable=True)
    for field in ('gas', 'gasPrice', 'maxFeePerGas', 'maxPriorityFeePerGas', 'nonce',
                  'value', 'type', 'gasUsed', 'cumulativeGasUsed', 'effectiveGasPrice',
                  'gasUsedForL1', 'l1BlockNumber', 'blobGasUsed', 'blobGasPrice'):
        if field in result and result[field] is not None:
            _quantity(result[field])
    if result.get('chainId') is not None and _quantity(result['chainId']) != CHAIN_ID:
        raise ValueError('Transaction is for a different chain')
    for evidence in task.get('evidence_tickets', []):
        if evidence['transaction_hash'] != expected_hash:
            continue
        for key, actual in [('expected_block_hash', block_hash), ('expected_block_number', block),
                            ('expected_to', target)]:
            if evidence.get(key) is not None and evidence[key] != actual:
                raise ValueError('Returned transaction differs from ticket ' + key)
    if kind == 'transaction':
        _bytes(result.get('input'))
        for field in ('value', 'nonce', 'gas'):
            _quantity(result.get(field))
        return
    if _quantity(result.get('status')) not in (0, 1):
        raise ValueError('Receipt status must explicitly be zero or one')
    for field in ('gasUsed', 'cumulativeGasUsed'):
        _quantity(result.get(field))
    _address(result.get('contractAddress'), nullable=True)
    logs = result.get('logs')
    if not isinstance(logs, list):
        raise ValueError('Receipt logs are missing')
    last = -1
    for log in logs:
        if not isinstance(log, dict) or log.get('removed') is not False:
            raise ValueError('Receipt log removed flag must be explicitly false')
        if (_hash(log.get('transactionHash')) != native_hash or _hash(log.get('blockHash')) != block_hash
                or _quantity(log.get('blockNumber')) != block
                or _quantity(log.get('transactionIndex')) != index):
            raise ValueError('Receipt log identity/block differs from its receipt')
        position = _quantity(log.get('logIndex'))
        if position <= last:
            raise ValueError('Receipt logs are duplicated or out of native order')
        last = position
        _address(log.get('address'))
        _bytes(log.get('data'))
        if not isinstance(log.get('topics'), list) or len(log['topics']) > 4:
            raise ValueError('Receipt log topics are invalid')
        for topic in log['topics']:
            _hash(topic)


def response_validation_error(task, request_payload, parsed):
    """Pure store hook; errors/null/pending/wrong IDs/hashes never become cache success."""
    try:
        expected = payload(task)
        if request_payload != expected:
            raise ValueError('RPC payload differs from declared targeted batch')
        if not isinstance(parsed, list) or len(parsed) != len(expected):
            raise ValueError('Expected exactly one JSON-RPC reply per transaction')
        replies = {}
        for reply in parsed:
            if not isinstance(reply, dict) or reply.get('jsonrpc') != '2.0':
                raise ValueError('Invalid JSON-RPC response envelope')
            ident = reply.get('id')
            if isinstance(ident, bool) or not isinstance(ident, int) or ident in replies:
                raise ValueError('Duplicate or invalid JSON-RPC reply ID')
            if 'error' in reply:
                raise ValueError('JSON-RPC item error: ' + _json(reply['error']))
            if reply.get('result') is None:
                raise ValueError('Missing/null transaction result remains unresolved, not absent')
            replies[ident] = reply['result']
        if set(replies) != {entry['id'] for entry in expected}:
            raise ValueError('JSON-RPC reply IDs differ from requested IDs')
        for entry in expected:
            _validate_result(task, replies[entry['id']], entry['params'][0])
    except (KeyError, TypeError, ValueError) as exc:
        return 'Invalid targeted transaction response: ' + str(exc)
    return None


def validate_ticket_rows(tickets, task, rows):
    """Validate later reason anchors on cached/native or normalized committed rows.

    Only tickets belonging to this task's method/hash membership apply. Missing
    matching rows and conflicting anchors raise, without rewriting the task or
    claiming an old independently verified header exists.
    """
    selected = [ticket(item) for item in tickets]
    selected = [item for item in selected if item['evidence_kind'] == task['evidence_kind']
                and item['transaction_hash'] in task['transaction_hashes']]
    observed = {}
    for row in rows:
        native = json.loads(row['source_raw_json']) if row.get('source_raw_json') else row
        tx = _hash(native.get('hash') if task['evidence_kind'] == 'transaction' else native.get('transactionHash'))
        if tx in observed:
            raise ValueError('Duplicate transaction rows in ticket validation')
        observed[tx] = native
    check_task = {**task, 'evidence_tickets': selected}
    for item in selected:
        tx = item['transaction_hash']
        if tx not in observed:
            raise ValueError('Ticket transaction missing from committed response rows')
        _validate_result(check_task, observed[tx], tx)
    return {'validated_ticket_count': len(selected),
            'validated_transaction_count': len({item['transaction_hash'] for item in selected}),
            'canonical_header_verified': False}


def parse(task, response):
    error = response_validation_error(task, payload(task), response)
    if error:
        raise ValueError(error)
    replies = {reply['id']: reply['result'] for reply in response}
    return [{**replies[entry['id']], 'id': task['evidence_kind'] + ':' + entry['params'][0]}
            for entry in payload(task)]


@lru_cache(maxsize=1)
def _selectors():
    source = next(item for item in source_bundle()['sources'] if item['path'] == 'src/abis/PositionRouter.json')
    abi = json.loads(source['body'])
    if isinstance(abi, dict):
        abi = abi['abi']
    names = {name[0].lower() + name[1:] for name in TERMINALS}
    names.update({'executeIncreasePositions', 'executeDecreasePositions'})
    result = {}
    for entry in abi:
        if entry.get('type') != 'function' or entry['name'] not in names:
            continue
        types = [item['type'] for item in entry['inputs']]
        if types not in (['bytes32', 'address'], ['uint256', 'address']):
            raise ValueError('Retained terminal function ABI changed')
        signature = entry['name'] + '(' + ','.join(types) + ')'
        result[hexhash(signature.encode())[:10]] = (entry['name'], types[0], signature, source['sha256'])
    if len(result) != 6:
        raise ValueError('Retained terminal function ABI incomplete')
    return result


def decode_calldata(row):
    """Only direct calls to evidenced PositionRouter candidates; wrappers unresolved."""
    result = {'selector': row['input'][:10].lower() if len(row['input']) >= 10 else None,
        'function_name': None, 'request_key': None, 'batch_end_index_raw': None,
        'execution_fee_receiver': None, 'calldata_decode_status': 'unrecognized_or_wrapper_call',
        'calldata_source_sha256': None, 'historical_deployment_applicability_verified': False}
    if (row.get('to') or '').lower() not in ROUTERS:
        return result
    layout = _selectors().get(result['selector'])
    if layout is None:
        return result
    name, kind, signature, sha = layout
    result.update(function_name=name, function_signature=signature, calldata_source_sha256=sha)
    try:
        data = bytes.fromhex(row['input'][10:])
        if len(data) != 64 or any(data[32:44]):
            raise ValueError('Noncanonical terminal calldata length or receiver')
        result['execution_fee_receiver'] = '0x' + data[44:64].hex()
        if kind == 'bytes32':
            result.update(request_key='0x' + data[:32].hex(), calldata_decode_status='direct_request_key')
        else:
            result.update(batch_end_index_raw=str(int.from_bytes(data[:32], 'big')),
                          calldata_decode_status='keeper_batch_end_index_not_request_key')
    except ValueError as exc:
        result.update(calldata_decode_status='known_selector_decode_gap', calldata_decode_error=str(exc))
    return result


def normalise_row(task, row):
    kind = task['evidence_kind']
    tx = _hash(row['hash' if kind == 'transaction' else 'transactionHash'])
    _validate_result(task, row, tx)
    raw = {key: value for key, value in row.items() if key != 'id'}
    result = {'id': kind + ':' + tx, 'source_id': f'{CHAIN_ID}:{kind}:{tx}',
        'native_source_id': f'{CHAIN_ID}:{kind}:{tx}', 'chain_id': CHAIN_ID,
        'evidence_kind': kind, 'transaction_hash': tx,
        'block_hash': row['blockHash'].lower(), 'block_number': _quantity(row['blockNumber']),
        'transaction_index': _quantity(row['transactionIndex']),
        'sender': row['from'].lower(), 'recipient': (row.get('to') or '').lower() or None,
        'source_raw_json': _json(raw), 'timestamp': None,
        'timestamp_status': 'pending_hash_verified_block_header_join',
        'native_identity_consistent': True, 'canonical_header_verified': False,
        'receipt_status_raw': row.get('status'),
        'receipt_success': _quantity(row['status']) == 1 if kind == 'receipt' else None,
        'complete_account_cash_flows': False, 'settlement_complete': False,
        'native_refund_verified': False, 'full_historical_rule_state_verified': False,
        'evidence_tickets_json': _json([item for item in task.get('evidence_tickets', [])
                                      if item['transaction_hash'] == tx])}
    for native, name in [('value', 'value_wei_raw'), ('gas', 'gas_limit_raw'), ('nonce', 'nonce_raw'),
                         ('gasPrice', 'gas_price_wei_raw'), ('gasUsed', 'gas_used_raw'),
                         ('effectiveGasPrice', 'effective_gas_price_wei_raw'),
                         ('gasUsedForL1', 'gas_used_for_l1_raw'), ('maxFeePerGas', 'max_fee_per_gas_wei_raw'),
                         ('maxPriorityFeePerGas', 'max_priority_fee_per_gas_wei_raw')]:
        result[name] = str(_quantity(row[native])) if row.get(native) is not None else None
    if kind == 'transaction':
        result.update(input_raw=row['input'], **decode_calldata(row))
    else:
        result.update(logs_raw_json=_json(row['logs']), receipt_log_count=len(row['logs']),
            receipt_log_native_ids=[f"{CHAIN_ID}:{tx}:{_quantity(log['logIndex'])}" for log in row['logs']],
            receipt_log_emitter_addresses=sorted({log['address'].lower() for log in row['logs']}))
    return result


normalize_row = normalise_row


def coverage(task, rows):
    observed = sorted({_hash(row.get('hash') or row.get('transactionHash') or row.get('transaction_hash')) for row in rows})
    return {'task_id': task['id'], 'status': 'available_response_collected',
        'evidence_kind': task['evidence_kind'], 'requested_hash_count': len(task['transaction_hashes']),
        'observed_hash_count': len(observed), 'requested_hashes': task['transaction_hashes'],
        'observed_hashes': observed, 'targeted_evidence_response_complete': observed == sorted(task['transaction_hashes']),
        'complete_account_cash_flows': False, 'full_historical_rule_state_verified': False,
        'quality_limitations': list(LIMITATIONS)}


def related_activity_tickets(task, rows, config):
    """Only scoped key gaps and explicit missing-receipt flags, no generic V2 fanout."""
    found = {}
    for native in rows:
        row = native
        is_history = task.get('source_module') == 'gmx_local_v1_history'
        if is_history and 'event_name' not in row:
            from gmx_local_v1_history import normalise_row as normalise_history
            row = normalise_history(task, native)
        tx = row.get('transaction_hash') or row.get('transactionHash')
        if not tx:
            continue
        base = {'transaction_hash': tx, 'source_id': row.get('native_source_id') or row.get('source_id') or row.get('id'),
                'source_task_id': task.get('id')}
        if row.get('source_ref'):
            base['source_ref'] = row['source_ref']
        for field, target in [('block_hash', 'expected_block_hash'), ('block_number', 'expected_block_number')]:
            if row.get(field) is not None:
                base[target] = row[field]
        if (is_history and task.get('contract_family') == 'PositionRouter'
                and task.get('address', '').lower() in ROUTERS and row.get('event_name') in TERMINALS
                and row.get('request_identity_status') == 'requires_transaction_calldata_join'):
            item = ticket({**base, 'reason': 'v1_terminal_request_key'})
            found[item['id']] = item
        for flag, reason in [('refund_receipt_missing', 'refund_missing_receipt'),
                             ('claim_receipt_missing', 'claim_missing_receipt'),
                             ('custody_receipt_missing', 'custody_missing_receipt')]:
            # A missing/false settlement flag alone is not a receipt request.
            if row.get(flag) is True and row.get('receipt_evidence_available') is not True:
                item = ticket({**base, 'reason': reason})
                found[item['id']] = item
    return sorted(found.values(), key=lambda item: item['id'])


def related_activity_tasks(task, rows, config, scheduled_tasks=()):
    return tasks(config, related_activity_tickets(task, rows, config), scheduled_tasks)


def related_tasks(task, rows):
    """Exact number/hash header dependencies only; never automatic receipts."""
    from gmx_local_headers import related_tasks as header_tasks
    native = []
    for row in rows:
        value = json.loads(row['source_raw_json']) if row.get('source_raw_json') else row
        tx = _hash(value.get('hash') if task['evidence_kind'] == 'transaction' else value.get('transactionHash'))
        _validate_result(task, value, tx)
        native.append({'blockNumber': value['blockNumber'], 'blockHash': value['blockHash']})
    return header_tasks(task, native)


def retained_tickets(config):
    """Seed only actual terminal-key gaps in retained hash-checked receipt fixtures.

    Their receipts already exist, so this emits calldata tickets only. The caller
    should satisfy tickets from retained transaction evidence before scheduling.
    """
    result = {}
    for fixture in source_bundle()['receipt_fixtures']:
        if fixture['family'] != 'PositionRouter' or fixture['expected_event_name'] not in TERMINALS:
            continue
        log = fixture['log']
        item = ticket({'transaction_hash': log['transactionHash'], 'reason': 'v1_terminal_request_key',
            'expected_block_number': log['blockNumber'], 'expected_block_hash': log['blockHash'],
            'source_id': f"{CHAIN_ID}:{log['transactionHash'].lower()}:{_quantity(log['logIndex'])}",
            'source_ref': 'gmx_local_v1_history_sources.json.gz#receipt_fixtures',
            'source_bundle_sha256': BUNDLE_SHA256,
            'retained_receipt_reference': fixture['reference_path'],
            'retained_receipt_sha256': fixture['reference_sha256']})
        result[item['id']] = item
    return sorted(result.values(), key=lambda item: item['id'])


def describe(config=None):
    return {'adapter': 'gmx_local_transactions', 'chain_id': CHAIN_ID,
        'maximum_transactions_per_batch': 20, 'methods': METHODS,
        'position_router_candidates': sorted(ROUTERS), 'source_bundle_sha256': BUNDLE_SHA256,
        'ticket_reasons': REASONS, 'ticket_journal_required_separately_from_frozen_tasks': True,
        'complete_account_cash_flows': False, 'quality_limitations': list(LIMITATIONS)}
