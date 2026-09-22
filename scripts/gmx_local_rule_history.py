"""Contract-scoped explorer transaction evidence for otherwise silent rule writes.

Pure planning/decoding, except the explicitly invoked prepare_reference(store).
The caller resolves date boundaries to verified blocks, owns requests/checkpoints,
and journals receipt dependencies before committing each accepted explorer page.
Explorer completeness means this endpoint's direct transaction listing only.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from gmx_local_rules import keccak_digest
from gmx_local_v1 import VAULT, _months

DATASTORE = '0xfd70de6b91282d8017aa4e741e9ae325cab992d8'
BASE_URL = 'https://arbitrum.blockscout.com/api'
RULES = '.local/gmx-recovery/rules-charges/'
TEMPLATE = RULES + 'evidence/029-datastore-setup-transactions-page1.request.json'
DATASTORE_ABI = '.local/gmx-audit/v2/datastore-deployment.json'
VAULT_ABI = '.local/gmx-audit/v1/evidence/vault-indexed-abi.response.json'
VAULT_SOURCE = '.local/gmx-audit/v1/evidence/vault-blockscout-verified-source.response.json'
LIMITATIONS = [
    'direct_transactions_only_internal_controller_calls_and_silent_internal_writes_not_listed',
    'candidate_addresses_only_not_complete_historical_deployment_inventory',
    'retained_ABI_selector_match_does_not_verify_historical_deployed_implementation',
    'explorer_success_claim_requires_matching_native_transaction_and_receipt',
    'observed_successful_call_does_not_prove_initial_state_or_next_write_effective_interval',
    'storage_key_meaning_units_and_market_applicability_require_verified_regime',
    'explorer_timestamp_and_order_require_native_header_transaction_corroboration',
    'pagination_is_endpoint_listing_completeness_not_chain_or_rule_completeness',
]


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _integer(value):
    if isinstance(value, bool):
        raise ValueError('Boolean is not an exact block/index quantity')
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r'(?:[0-9]+|0x[0-9a-fA-F]+)', value):
        return int(value, 16 if value.startswith('0x') else 10)
    raise ValueError('Expected nonnegative exact integer or RPC hexadecimal quantity')


def _hex(value, size):
    if not isinstance(value, str) or not re.fullmatch('0x[0-9a-fA-F]{' + str(size * 2) + '}', value):
        raise ValueError('Malformed native hash/address')
    return value.lower()


def _epoch(value):
    return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())


def _setter_map(abi):
    result = {}
    for item in abi:
        if item.get('type') != 'function' or not item['name'].startswith(('set', 'remove', 'increment', 'decrement', 'applyDelta', 'clearTokenConfig')):
            continue
        if item.get('stateMutability') in ('view', 'pure'):
            continue
        arguments = [{'name': x.get('name') or str(i), 'type': x['type']} for i, x in enumerate(item['inputs'])]
        signature = item['name'] + '(' + ','.join(x['type'] for x in arguments) + ')'
        selector = '0x' + keccak_digest(signature.encode()).hex()[:8]
        if selector in result:
            raise ValueError('Ambiguous retained ABI selector')
        result[selector] = {'name': item['name'], 'signature': signature, 'arguments': arguments}
    return result


def describe(config):
    root = Path(config['reference_root'])
    template = json.loads((root / TEMPLATE).read_text())
    url = urlsplit(template['url']); params = parse_qs(url.query)
    if (url.scheme + '://' + url.netloc + url.path != BASE_URL
            or params.get('module') != ['account'] or params.get('action') != ['txlist']
            or params.get('sort') != ['asc'] or params.get('offset') != ['1000']
            or params.get('page') != ['1'] or params.get('address', [''])[0].lower() != DATASTORE
            or template.get('status') != 200 or not template.get('complete')):
        raise ValueError('Retained successful explorer request template changed')
    raw = root / RULES / 'evidence' / template['response_file']
    if hashlib.sha256(raw.read_bytes()).hexdigest() != template['sha256']:
        raise ValueError('Retained explorer response checksum failed')
    deployment = json.loads((root / DATASTORE_ABI).read_text())
    if deployment['address'].lower() != DATASTORE:
        raise ValueError('Unexpected retained DataStore address')
    vault = json.loads((root / VAULT_SOURCE).read_text())
    vault_abi = json.loads((root / VAULT_ABI).read_text())
    if vault.get('name') != 'Vault' or not vault.get('is_verified'):
        raise ValueError('Retained Vault source not verified')
    # The independently retained indexed ABI and explorer verified source agree.
    if _setter_map(vault['abi']) != _setter_map(vault_abi):
        raise ValueError('Retained Vault setter ABI disagreement')
    files = [TEMPLATE, DATASTORE_ABI, VAULT_ABI, VAULT_SOURCE]
    return {'adapter': 'gmx_local_rule_history', 'service': 'arbitrum-blockscout',
            'source_evidence': [{'path': str(root / p), 'sha256': hashlib.sha256((root / p).read_bytes()).hexdigest()} for p in files],
            'contracts': [{'protocol': 'v2', 'address': DATASTORE, 'contract_kind': 'DataStore', 'setters': _setter_map(deployment['abi'])},
                          {'protocol': 'v1', 'address': VAULT, 'contract_kind': 'Vault', 'setters': _setter_map(vault_abi)}],
            'verified_template_page_size': 1000,
            'pagination_record_cap': 10000,
            'cap_semantics': 'conservative_local_limit_not_a_documented_source_quota',
            'full_rule_history_complete': False, 'quality_limitations': LIMITATIONS}


def _identity(task):
    fields = {k: task.get(k) for k in ('protocol', 'address', 'start', 'end', 'from_block', 'to_block_exclusive')}
    return task['protocol'] + ':directRuleTransactions:' + hashlib.sha256(_json(fields).encode()).hexdigest()[:24]


def initial_tasks(config):
    if config.get('chain_id', 42161) != 42161:
        raise ValueError('Only Arbitrum One is supported')
    desc = describe(config)
    study_start = _epoch(config['study_start_utc']); study_end = _epoch(config['study_end_exclusive_utc'])
    end = _epoch(config['followup_end_exclusive_utc'])
    if not 0 < study_start < study_end <= end:
        raise ValueError('Invalid frozen date interval')
    result = []
    for contract in desc['contracts']:
        start = _epoch('2023-07-01T00:00:00Z') if contract['protocol'] == 'v2' else study_start
        # Candidate deployment time is not established by the first sampled
        # month; keep earlier setup writes reachable for both versions.
        intervals = [(0, start)] + list(_months(start, end, (study_start, study_end)))
        for lo, hi in intervals:
            task = {**contract, 'entity': 'directRuleTransactions', 'table': 'rule_transaction_history',
                    'source_module': 'gmx_local_rule_history', 'chain_id': 42161,
                    'service': desc['service'], 'url': BASE_URL, 'method': 'GET',
                    'dialect': 'explorer_transactions', 'start': lo, 'end': hi,
                    'time_field': 'timeStamp', 'order_by': 'blockNumber,transactionIndex',
                    'page_size': 1000, 'pagination_record_cap': 10000, 'priority': 33,
                    'scope': 'candidate_contract_direct_rule_history',
                    'source_evidence': desc['source_evidence'], 'quality_limitations': LIMITATIONS,
                    'historical_deployment_applicability_verified': False}
            if lo == 0:
                task['from_block'] = 0
            task['id'] = _identity(task)
            result.append(task)
    return result


def _bounds(task):
    lo = _integer(task['from_block']); hi = _integer(task['to_block_exclusive'])
    if lo >= hi:
        raise ValueError('Explorer requires nonempty verified [from_block,to_block_exclusive)')
    return lo, hi


def query(task, cursor=None, page_size=None):
    """Return a GET URL. Resolved block bounds must be passed on a request copy."""
    lo, hi = _bounds(task)
    cursor = cursor or {}; page = _integer(cursor.get('page', 1))
    size = _integer(page_size if page_size is not None else task.get('page_size', 1000))
    cap = _integer(task.get('pagination_record_cap', 10000))
    if not 1 <= size <= 1000 or page < 1 or (page - 1) * size >= cap:
        raise ValueError('Invalid or capped explorer pagination; split block range instead')
    return BASE_URL + '?' + urlencode({'module': 'account', 'action': 'txlist', 'address': _hex(task['address'], 20),
        'startblock': lo, 'endblock': hi - 1, 'sort': 'asc', 'offset': size, 'page': page})


def parse(task, response):
    if not isinstance(response, dict):
        raise ValueError('Explorer response is not an object')
    status, message, result = response.get('status'), response.get('message'), response.get('result')
    if status == '0' and message == 'No transactions found' and result == []:
        return []
    if status != '1' or message != 'OK' or not isinstance(result, list):
        raise ValueError('Explorer error or unrecognized empty result: ' + _json(response)[:350])
    if any(not isinstance(row, dict) for row in result):
        raise ValueError('Explorer transaction row is not an object')
    return [{**row, 'id': _hex(row['hash'], 32)} for row in result]


def response_validation_error(task, payload, parsed):
    """Reject HTTP-200 source errors before the shared request cache accepts them."""
    try:
        parse(task, parsed)
    except (ValueError, KeyError, TypeError) as exc:
        return str(exc)
    return None


def _order(row):
    return (_integer(row['blockNumber']), _integer(row['transactionIndex']))


def validate_page(task, rows, cursor=None, page_size=None):
    lo, hi = _bounds(task); cursor = cursor or {}
    size = _integer(page_size if page_size is not None else task.get('page_size', 1000))
    # Also validates page/cap; size must stay fixed throughout a pagination run.
    query(task, cursor, size)
    if cursor.get('page_size', size) != size:
        raise ValueError('Changing explorer offset mid-pagination skips/repeats rows')
    if _integer(cursor.get('seen_rows', 0)) != (_integer(cursor.get('page', 1)) - 1) * size:
        raise ValueError('Explorer page cursor lacks all preceding full pages')
    if len(rows) > size:
        raise ValueError('Explorer ignored requested offset')
    address = _hex(task['address'], 20); seen = set(); previous = cursor.get('last_order')
    previous = tuple(_integer(x) for x in previous) if previous is not None else None
    if cursor.get('page', 1) != 1 and (previous is None or not cursor.get('last_hash')):
        raise ValueError('Explorer continuation lacks last accepted identity/order')
    for row in rows:
        identity = _hex(row['hash'], 32); order = _order(row)
        _hex(row['blockHash'], 32); _hex(row['from'], 20)
        if row.get('id', identity) != identity or identity in seen or identity == cursor.get('last_hash'):
            raise ValueError('Explorer duplicate/repeated transaction identity')
        seen.add(identity)
        if not lo <= order[0] < hi or previous is not None and order <= previous:
            raise ValueError('Explorer transaction outside requested bounds or strict native order')
        previous = order
        contacts = [row.get('from'), row.get('to'), row.get('contractAddress')]
        if address not in [x.lower() for x in contacts if x]:
            raise ValueError('Explorer returned unrelated contract transaction')
        if not isinstance(row.get('input'), str) or not re.fullmatch(r'0x(?:[0-9a-fA-F]{2})*', row['input']):
            raise ValueError('Malformed transaction input')
        stamp = _integer(row['timeStamp'])
        if not task['start'] <= stamp < task['end']:
            raise ValueError('Explorer timestamp outside verified date interval')
    total = _integer(cursor.get('seen_rows', 0)) + len(rows)
    full = len(rows) == size; capped = total >= _integer(task.get('pagination_record_cap', 10000))
    return {'next_cursor': {'page': _integer(cursor.get('page', 1)) + 1, 'page_size': size,
                            'last_order': list(previous) if previous is not None else None,
                            'last_hash': rows[-1]['id'] if rows else cursor.get('last_hash'), 'seen_rows': total},
            'complete': not full and not capped, 'split_required': capped,
            'terminal_successful_short_page': not full and not capped,
            'complete_chain_history': False,
            'gap': 'single_block_explorer_cap' if capped and hi - lo == 1 else None}


def split_tasks(task):
    """Parent remains incomplete; children replay overlapping evidence by native ID."""
    lo, hi = _bounds(task)
    if hi - lo == 1:
        return []
    mid = (lo + hi) // 2
    result = []
    for a, b in ((lo, mid), (mid, hi)):
        child = {**task, 'from_block': a, 'to_block_exclusive': b}
        child['id'] = _identity(child)
        result.append(child)
    return result


def _abi_word(kind, word):
    value = int.from_bytes(word, 'big')
    if kind == 'uint256': return str(value)
    if kind == 'int256': return str(value - (1 << 256) if value >= (1 << 255) else value)
    if kind == 'bytes32': return '0x' + word.hex()
    if kind == 'bool':
        if value not in (0, 1): raise ValueError('Noncanonical ABI bool')
        return bool(value)
    if kind == 'address':
        if value >= 1 << 160: raise ValueError('Noncanonical ABI address')
        return '0x' + word[-20:].hex()
    raise ValueError('Unsupported retained ABI argument type: ' + kind)


def decode_input(task, row):
    data = row.get('input', '0x'); selector = data[:10].lower()
    spec = task.get('setters', {}).get(selector)
    if row.get('to', '').lower() != task['address'].lower() or spec is None:
        return {'setter_decode_status': 'not_a_known_direct_setter', 'setter_selector': selector, 'setter_signature': None, 'setter_arguments_json': None}
    result = {'setter_selector': selector, 'setter_signature': spec['signature'], 'setter_name': spec['name']}
    try:
        raw = bytes.fromhex(data[10:]); arguments = spec['arguments']; head = 32 * len(arguments)
        if len(raw) < head or len(raw) % 32:
            raise ValueError('Incomplete ABI arguments')
        decoded = {}; extent = head
        for i, arg in enumerate(arguments):
            kind = arg['type']; word = raw[i * 32:(i + 1) * 32]
            if kind in ('string', 'bytes') or kind.endswith('[]'):
                offset = int.from_bytes(word, 'big')
                if offset != extent or offset + 32 > len(raw):
                    raise ValueError('Noncanonical ABI dynamic offset')
                length = int.from_bytes(raw[offset:offset + 32], 'big')
                begin = offset + 32
                if kind.endswith('[]'):
                    end = begin + length * 32
                    if end > len(raw): raise ValueError('Incomplete ABI array')
                    value = [_abi_word(kind[:-2], raw[j:j + 32]) for j in range(begin, end, 32)]
                else:
                    end = begin + ((length + 31) // 32) * 32
                    if end > len(raw) or any(raw[begin + length:end]): raise ValueError('Incomplete/padded ABI bytes')
                    value = '0x' + raw[begin:begin + length].hex()
                extent = end
            else:
                value = _abi_word(kind, word)
            decoded[arg['name']] = value
        if extent != len(raw): raise ValueError('Unexpected trailing ABI input')
        result.update(setter_decode_status='decoded_retained_ABI', setter_arguments_json=_json(decoded))
    except ValueError as exc:
        result.update(setter_decode_status='known_selector_undecoded', setter_arguments_json=None, setter_decode_error=str(exc))
    return result


def normalise_row(task, row):
    result = dict(row)
    # All explorer source values remain in their original fields and raw units.
    result.update(decode_input(task, row))
    result.update(transaction_hash=_hex(row['hash'], 32), block_hash=_hex(row['blockHash'], 32),
                  block_number=_integer(row['blockNumber']), transaction_index=_integer(row['transactionIndex']),
                  source_timestamp=_integer(row['timeStamp']), timestamp=None,
                  native_transaction_id='42161:transaction:' + _hex(row['hash'], 32),
                  explorer_claimed_success=(True if row.get('isError') == '0' and row.get('txreceipt_status') == '1'
                      else False if row.get('isError') == '1' or row.get('txreceipt_status') == '0' else None),
                  native_receipt_verified=False, direct_successful_write_verified=False,
                  native_order_verified=False, historical_implementation_verified=False,
                  effective_rule_interval_verified=False, initial_state_known=False,
                  storage_write_effect_verified=False,
                  write_semantics='native_receipt_success_for_call_matching_retained_setter_ABI_requires_corroboration',
                  argument_units='retained_ABI_raw_values_parameter_specific_units_unresolved')
    return result


def confirm_direct_write(task, row, transaction, receipt):
    """Separate corroboration row; never rewrite previously committed explorer rows."""
    transaction = transaction.get('result', transaction); receipt = receipt.get('result', receipt)
    if not isinstance(transaction, dict) or not isinstance(receipt, dict):
        raise ValueError('Both native transaction and receipt are required')
    identity = _hex(row['hash'], 32); block_hash = _hex(row['blockHash'], 32)
    if (_hex(transaction['hash'], 32) != identity or _hex(receipt['transactionHash'], 32) != identity
            or _hex(transaction['blockHash'], 32) != block_hash or _hex(receipt['blockHash'], 32) != block_hash
            or _order(transaction) != _order(row) or _order(receipt) != _order(row)
            or transaction['input'].lower() != row['input'].lower()
            or transaction.get('to', '').lower() != task['address'].lower()
            or receipt.get('to', '').lower() != task['address'].lower()
            or transaction['from'].lower() != row['from'].lower()
            or receipt['from'].lower() != row['from'].lower()):
        raise ValueError('Native transaction/receipt does not corroborate explorer identity/input/order')
    status = _integer(receipt['status'])
    if status not in (0, 1): raise ValueError('Unexpected receipt status')
    result = normalise_row(task, row)
    result.update(native_receipt_verified=True, native_order_verified=True, receipt_success=status == 1,
                  direct_successful_write_verified=status == 1 and result['setter_decode_status'] == 'decoded_retained_ABI',
                  receipt_log_count=len(receipt.get('logs', [])))
    return result


def receipt_tickets(task, rows):
    tickets = []
    for row in rows:
        decoded = decode_input(task, row)
        if decoded['setter_decode_status'] == 'not_a_known_direct_setter': continue
        if row.get('isError') == '1' or row.get('txreceipt_status') == '0': continue
        for kind in ('transaction', 'receipt'):
            tickets.append({'transaction_hash': _hex(row['hash'], 32),
                'reason': 'setting_writer_calldata' if kind == 'transaction' else 'setting_write_confirmation',
                'evidence_kind': kind, 'source_id': '42161:transaction:' + _hex(row['hash'], 32),
                'expected_block_hash': _hex(row['blockHash'], 32), 'expected_block_number': _integer(row['blockNumber']),
                'expected_to': task['address']})
    return tickets


def transaction_tickets(task, rows, config=None):
    """Root journals reasons durably before method/hash task deduplication."""
    return receipt_tickets(task, rows)


def related_tasks(task, rows, config=None):
    from gmx_local_transactions import tasks
    return tasks(config or {'chain_id': 42161}, receipt_tickets(task, rows))


def prepare_reference(store):
    """Optional under-lock import; source JSON stays at its original hashed path."""
    from gmx_local_store import parquet_bytes
    desc = describe(store.config); root = Path(store.config['reference_root'])
    template = json.loads((root / TEMPLATE).read_text())
    raw_path = root / RULES / 'evidence' / template['response_file']
    params = parse_qs(urlsplit(template['url']).query)
    task = {**desc['contracts'][0], 'start': 0, 'end': _epoch(store.config['followup_end_exclusive_utc']),
            'from_block': int(params['startblock'][0]), 'to_block_exclusive': int(params['endblock'][0]) + 1,
            'page_size': 1000, 'pagination_record_cap': 10000}
    rows = parse(task, json.loads(raw_path.read_text()))
    proof = validate_page(task, rows)
    if not proof['complete'] or len(rows) != 696:
        raise ValueError('Frozen 696-transaction reference evidence changed')
    raw_ref = str(raw_path.relative_to(store.root))
    source_hash = hashlib.sha256(raw_path.read_bytes()).hexdigest()
    normalized = [{**normalise_row(task, row), 'source_ref': raw_ref, 'source_sha256': source_hash,
                   'source_row_index': i, 'origin': 'frozen_rule_transaction_reference'} for i, row in enumerate(rows)]
    corroborations = json.loads((root / RULES / 'setting-transaction-corroboration.json').read_text())
    by_hash = {row['hash'].lower(): row for row in rows}; confirmed = []
    for identity, evidence in corroborations.items():
        if identity not in by_hash: continue
        row = confirm_direct_write(task, by_hash[identity], evidence['transaction_response'], evidence['receipt_response'])
        row.update(origin='frozen_rule_transaction_corroboration', source_ref=str((root / RULES / 'setting-transaction-corroboration.json').relative_to(store.root)),
                   source_sha256=hashlib.sha256((root / RULES / 'setting-transaction-corroboration.json').read_bytes()).hexdigest())
        confirmed.append(row)
    outputs = []
    for entity, values in [('transactions', normalized), ('corroborations', confirmed)]:
        if not values: continue
        body = parquet_bytes(values); ref = 'tables/reference/rule_transaction_history/' + entity + '.parquet'
        store.write_bytes(ref, body, immutable=True)
        outputs.append({'path': ref, 'rows': len(values), 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest()})
    manifest = {'source_ref': raw_ref, 'source_sha256': source_hash, 'outputs': outputs,
                'endpoint_reference_pagination_complete': proof['complete'],
                'full_rule_history_complete': False, 'quality_limitations': LIMITATIONS,
                'receipt_tickets': receipt_tickets(task, rows)}
    store.save('manifests/reference-rule-history.json', manifest)
    return manifest
