"""A bounded, source-pinned V1 queue-state capability pilot; no I/O writes/RPC.

The caller owns requests, pacing, failure-body retention and the writer lock.
Expected negative controls remain error evidence, never cache-success bodies.
No request key or cash link is inferred by this module.
"""
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re

import gmx_local_deployment_evidence as deployments
import gmx_local_transactions as native
from gmx_local_rules import hexhash
from gmx_local_store import canonical

ROUTER = '0x3d6ba331e3d9702c5e8a8d254e5d8a285f223aba'
WRAPPER = '0x1a0ad27350cccd6f7f168e052100b4960efdb774'
TARGET = '0x50978236c09e6cd7e0fdaeae6c4ae29d45274fe99c64f74c3443849fd6b56108'
TARGET_BLOCK = 8395952
SOURCE_URL = f'https://sourcify.dev/server/v2/contract/42161/{ROUTER}?fields=all'
REQUEST_SHA = '0b28b65b776b791532d9885ebc732425ff46b9b208e2111c466aadb00f4ed95e'
RESPONSE_SHA = 'ec7b96cd290e4aa72127f3181aa7200c130a6fa7244a6083fff219c17bd8dc4e'
BODY_SHA = '2225c701870a01972a56f9ebde13a903f4ce927f495b341de73da2a02799e32b'
ROUTER_SOURCE_SHA = '5fe758bc2c63d16d71b6c2218e913354a0753d48f2ca142b5bd0199361b5f42e'
MEMBERSHIP_SHA = '7c3e58a4946e2d490b79ce4592ec979ae83740e0bf0af693538eff39cc1e2fbe'
RPC_URL = 'https://arb1.arbitrum.io/rpc'
SERVICE = 'arbitrum-public-rpc'


def sha(body):
    return hashlib.sha256(body).hexdigest()


def _checked(path, expected):
    body = Path(path).read_bytes()
    if sha(body) != expected:
        raise ValueError('Pinned queue evidence checksum differs: ' + str(path))
    return body


def _abis(registry):
    result = {}
    for entry in registry['abi']:
        if entry['type'] != 'function':
            continue
        signature = entry['name'] + '(' + ','.join(item['type'] for item in entry['inputs']) + ')'
        result[signature] = {**entry, 'signature': signature, 'selector': hexhash(signature.encode())[:10]}
    for item in registry['signatures']['function']:
        if result[item['signature']]['selector'] != item['signatureHash4']:
            raise ValueError('Registry ABI selector disagrees with source signature')
    return result


def _registry_summary(registry):
    runtime = registry['runtimeBytecode']
    if (registry['runtimeMatch'] != 'exact_match' or runtime['transformations']
            or runtime['onchainBytecode'] != runtime['recompiledBytecode']):
        raise ValueError('Registry runtime correspondence is not exact')
    sources = []
    for path, value in registry['sources'].items():
        body = value['content'].encode()
        digest = hexhash(body)
        if digest != registry['metadata']['sources'][path]['keccak256']:
            raise ValueError('Registry Solidity source metadata differs')
        sources.append({'path': path, 'sha256': sha(body), 'keccak256': digest})
    return {'address': registry['address'].lower(), 'runtime_sha256': sha(bytes.fromhex(runtime['onchainBytecode'][2:])),
        'runtime_bytes': (len(runtime['onchainBytecode']) - 2) // 2,
        'runtime_match': registry['runtimeMatch'], 'creation_match': registry['creationMatch'],
        'compiler': registry['compilation'], 'sources': sources, 'abi': _abis(registry),
        'proxy_resolution': registry['proxyResolution'], 'native_historical_runtime_verified': False}


def source_evidence(directory):
    """Read exact retained registry bodies, validating source/runtime/ABI links."""
    directory = Path(directory)
    metadata = json.loads(_checked(directory / 'router-sourcify.request.json', REQUEST_SHA))
    compressed = _checked(directory / 'router-sourcify.response.json.gz', RESPONSE_SHA)
    body = gzip.decompress(compressed)
    if (metadata['method'] != 'GET' or metadata['url'] != SOURCE_URL or metadata['final_url'] != SOURCE_URL
            or metadata['status'] != 200 or metadata['truncated'] or metadata['body_sha256'] != BODY_SHA
            or metadata['response_sha256'] != RESPONSE_SHA or sha(body) != BODY_SHA
            or len(body) != metadata['body_bytes']):
        raise ValueError('Router registry request/response binding differs')
    registry = json.loads(body)
    if str(registry['chainId']) != '42161' or registry['address'].lower() != ROUTER:
        raise ValueError('Foreign router deployment record')
    router = _registry_summary(registry)
    if sha(registry['sources']['contracts/core/PositionRouter.sol']['content'].encode()) != ROUTER_SOURCE_SHA:
        raise ValueError('Exact deployed router source differs')
    creation = registry['creationBytecode']
    args = creation['transformationValues']['constructorArguments']
    if (registry['creationMatch'] != 'exact_match'
            or creation['onchainBytecode'] != creation['recompiledBytecode'] + args[2:]
            or creation['transformations'] != [{'type': 'insert', 'offset': (len(creation['recompiledBytecode']) - 2) // 2,
                                               'reason': 'constructorArguments'}]):
        raise ValueError('Exact constructor insertion does not reconstruct creation input')
    ctor = next(a for a in registry['abi'] if a['type'] == 'constructor')
    constructor = decode_outputs(ctor['inputs'], args)
    # Reuse the already pinned/validated three-wrapper package; no new fetch.
    deployment_report = deployments.source_bundle()
    package = json.loads(gzip.decompress(deployments.BUNDLE_PATH.read_bytes()))
    files = {item['name']: base64.b64decode(item['content_base64']) for item in package['files']}
    record = next(row for row in deployment_report['records'] if row['address'] == WRAPPER)
    wrapper_registry = json.loads(gzip.decompress(files[record['response_ref']]))
    wrapper = _registry_summary(wrapper_registry)
    router.update(deployment=registry['deployment'], constructor=constructor,
        creation_input_sha256=sha(bytes.fromhex(creation['onchainBytecode'][2:])),
        source_request_ref=str(directory / 'router-sourcify.request.json'), source_request_sha256=REQUEST_SHA,
        source_response_ref=str(directory / 'router-sourcify.response.json.gz'), source_response_sha256=RESPONSE_SHA,
        source_response_body_sha256=BODY_SHA)
    return {'router': router, 'wrapper': wrapper, 'wrapper_source_bundle_sha256': deployments.BUNDLE_SHA256,
        'local_solidity_compilation_performed': False, 'native_router_creation_corroborated': False,
        'runtime_or_queue_state_collected_by_this_helper': False}


def decode_outputs(outputs, result):
    """Exact static ABI outputs; uint256 values stay decimal strings."""
    native._bytes(result)
    data = bytes.fromhex(result[2:])
    if len(data) != 32 * len(outputs):
        raise ValueError('ABI output is not the exact expected word count')
    values = {}
    for index, entry in enumerate(outputs):
        word = data[index * 32:(index + 1) * 32]
        kind = entry['type']
        if kind == 'uint256': value = str(int.from_bytes(word, 'big'))
        elif kind == 'address':
            if any(word[:12]): raise ValueError('Noncanonical ABI address')
            value = '0x' + word[12:].hex()
        elif kind == 'bool':
            number = int.from_bytes(word, 'big')
            if number not in (0, 1): raise ValueError('Noncanonical ABI boolean')
            value = bool(number)
        elif kind == 'bytes32': value = '0x' + word.hex()
        else: raise ValueError('Unsupported bounded ABI output ' + kind)
        values[entry.get('name') or str(index)] = value
    return values


def load_anchor(data_root):
    """Authenticate the existing selected header; no new header request here."""
    root = Path(data_root)
    path = root / 'reports/v1-queue-receipt-membership-1931.json'
    membership = json.loads(_checked(path, MEMBERSHIP_SHA))
    proof = membership['header_proof']
    ref = (root / proof['source_ref']).resolve()
    if not ref.is_relative_to(root.resolve()) or proof.get('request_authenticated') is not True:
        raise ValueError('Header proof is not within its authenticated source root')
    envelope = json.loads(gzip.decompress(_checked(ref, proof['source_sha256'])))
    payload = envelope['request']
    inner = envelope['body'].encode()
    if (envelope['url'] != RPC_URL or envelope['service'] != SERVICE or envelope['method'] != 'POST'
            or envelope['status'] != 200 or envelope['success'] is not True or envelope['truncated']
            or sha(inner) != envelope['body_sha256'] or len(inner) != envelope['response_bytes']
            or envelope['request_fingerprint'] != sha(canonical({'url': RPC_URL, 'method': 'POST', 'payload': payload}).encode())):
        raise ValueError('Selected header request/response envelope differs')
    response = json.loads(inner)
    requested = {row['id']: row for row in payload}
    returned = {row['id']: row for row in response}
    if (len(requested) != len(payload) or len(returned) != len(response) or requested.keys() != returned.keys()
            or any(type(row['id']) is not int or row['jsonrpc'] != '2.0' or 'error' in row for row in response)):
        raise ValueError('Selected header response identities differ')
    request = next(row for row in payload if row['method'] == 'eth_getBlockByNumber'
                   and row['params'] == [hex(TARGET_BLOCK), False])
    header = returned[request['id']]['result']
    if (membership['transaction_hash'] != TARGET or membership['transaction_index'] != 0
            or membership['selected_header_hash_and_transaction_membership_verified'] is not True
            or membership['successful_receipt'] is not True
            or native._quantity(header['number']) != TARGET_BLOCK or header['hash'].lower() != membership['block_hash']
            or header['transactions'][0].lower() != TARGET):
        raise ValueError('Selected block/hash/transaction membership differs')
    return {'target_transaction_hash': TARGET, 'target_block_number': TARGET_BLOCK,
        'target_block_hash': header['hash'].lower(), 'target_transaction_index': 0,
        'parent_block_number': TARGET_BLOCK - 1, 'parent_block_hash': native._hash(header['parentHash']),
        'target_timestamp': native._quantity(header['timestamp']),
        'target_l1_block_number': native._quantity(header['l1BlockNumber']) if header.get('l1BlockNumber') else None,
        'target_header_state_root': header.get('stateRoot'),
        'membership_report_ref': str(path), 'membership_report_sha256': MEMBERSHIP_SHA,
        'header_proof': proof, 'header_rpc_id': request['id'],
        'header_native_sha256': sha(canonical(header).encode()), 'independent_consensus_verified': False}


def initial_plan(source_directory, anchor):
    source = source_evidence(source_directory)
    if (anchor['target_transaction_hash'] != TARGET or anchor['target_block_number'] != TARGET_BLOCK
            or anchor['target_transaction_index'] != 0 or anchor['parent_block_number'] != TARGET_BLOCK - 1):
        raise ValueError('This bounded pilot is only for the selected first transaction')
    block = {'blockHash': native._hash(anchor['parent_block_hash']), 'requireCanonical': True}
    negative_hash = '0x' + format(int(block['blockHash'], 16) ^ 1, '064x')
    negative = {'blockHash': negative_hash, 'requireCanonical': True}
    items = []
    def add(name, method, params, kind, **extra):
        item = {'name': name, 'service': SERVICE, 'url': RPC_URL, 'method': 'POST',
            'payload': {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params},
            'kind': kind, 'maximum_attempts': 1, 'maximum_response_bytes': 1024 * 1024,
            'stop_remaining_on_shared_429_or_cooldown': True, **extra}
        item['id'] = 'probe:v1Queue:' + sha(canonical(item).encode())
        items.append(item)
    add('parent_header', 'eth_getBlockByHash', [block['blockHash'], False], 'parent_header',
        expected_number=anchor['parent_block_number'], expected_hash=block['blockHash'],
        maximum_timestamp=anchor['target_timestamp'])
    for role, address in [('router', ROUTER), ('wrapper', WRAPPER)]:
        add(role + '_runtime', 'eth_getCode', [address, block], 'runtime',
            expected_runtime_sha256=source[role]['runtime_sha256'], expected_runtime_bytes=source[role]['runtime_bytes'])
    for name, role, address, signature in [('queue_bounds', 'router', ROUTER, 'getRequestQueueLengths()'),
            ('wrapper_router', 'wrapper', WRAPPER, 'positionRouter()'),
            ('price_event_callback', 'wrapper', WRAPPER, 'fastPriceEvents()')]:
        abi = source[role]['abi'][signature]
        add(name, 'eth_call', [{'to': address, 'data': abi['selector']}, block], 'call', abi=abi)
    add('call_unknown_hash_control', 'eth_call', [{'to': ROUTER, 'data': source['router']['abi']['getRequestQueueLengths()']['selector']}, negative],
        'unknown_hash_control', expected_rpc_error_not_success=True)
    add('code_unknown_hash_control', 'eth_getCode', [ROUTER, negative], 'unknown_hash_control', expected_rpc_error_not_success=True)
    if len(items) != 8: raise ValueError('Initial queue pilot exceeded eight items')
    return {'status': 'bounded_native_capability_pilot_ready', 'anchor': anchor, 'source_evidence': source,
        'items': items, 'maximum_initial_rpc_items': 8, 'maximum_attempts_per_item': 1,
        'negative_hash_claim': 'One-bit-mutated parent hash is a control candidate; only an explicit provider not-found response establishes rejection.',
        'negative_control_raw_is_cache_success': False, 'automatic_numeric_fallback': False,
        'linked_request_keys': 0, 'native_state_verified': False,
        'limitations': ['Registry correspondence is not a local recompile or native historical state proof.',
            'EIP-1898 capability is checked per method and endpoint, not assumed from object syntax.',
            'Queue bounds do not prove slot contents, request keys or execution effects.',
            'Parent-block state may differ at the internal batch call if price-event callbacks mutate state.',
            'Arbitrum native L2 number and EVM/L1 block context remain separate.',
            'No wallet cash, native ETH or independent consensus proof.']}


def validate_response(item, request_payload, response, provenance):
    """Validate one authenticated reply, including retained negative errors."""
    if (request_payload != item['payload'] or provenance.get('request_authenticated') is not True
            or not provenance.get('source_ref') or not re.fullmatch('[0-9a-f]{64}', provenance.get('source_sha256', ''))):
        raise ValueError('Native probe request or provenance is not authenticated')
    if (not isinstance(response, dict) or response.get('jsonrpc') != '2.0'
            or type(response.get('id')) is not int or response['id'] != request_payload['id']):
        raise ValueError('Native probe response identity differs')
    result = {'name': item['name'], 'item_id': item['id'], 'source_provenance': dict(provenance),
        'response_sha256': sha(canonical(response).encode()), 'request_key_link_verified': False}
    if item['kind'] == 'unknown_hash_control':
        error = response.get('error')
        if not isinstance(error, dict) or 'result' in response:
            raise ValueError('Unknown-hash control did not return an explicit RPC error')
        message = str(error.get('message', '')).lower()
        if (type(error.get('code')) is not int or error['code'] not in (-32000, -32001)
                or not any(text in message for text in ('header not found', 'block not found', 'unknown block', 'could not find block'))):
            raise ValueError('Error does not establish unknown-block rejection')
        return {**result, 'status': 'provider_unknown_hash_rejection_verified', 'rpc_error': error,
                'cache_success': False}
    if 'error' in response or response.get('result') is None:
        raise ValueError('Missing, null or error result remains unresolved')
    value = response['result']
    if item['kind'] == 'parent_header':
        if (not isinstance(value, dict) or native._hash(value['hash']) != item['expected_hash']
                or native._quantity(value['number']) != item['expected_number']
                or native._quantity(value['timestamp']) > item['maximum_timestamp']):
            raise ValueError('Parent native header does not match selected parent')
        result['header'] = value
    elif item['kind'] == 'runtime':
        code = bytes.fromhex(native._bytes(value)[2:])
        if len(code) != item['expected_runtime_bytes'] or sha(code) != item['expected_runtime_sha256']:
            raise ValueError('Historical runtime does not match pinned registry bytecode')
        result.update(runtime_sha256=sha(code), runtime_bytes=len(code))
    else:
        decoded = decode_outputs(item['abi']['outputs'], value)
        if item['name'] == 'wrapper_router' and decoded['0'] != ROUTER:
            raise ValueError('Historical wrapper router binding differs')
        if item['name'] == 'queue_bounds':
            names = ('increase_start', 'increase_length', 'decrease_start', 'decrease_length')
            decoded = {name: decoded[str(i)] for i, name in enumerate(names)}
            # The verified admin setter can move starts beyond array length.
            # Preserve that legitimate state; it simply cannot use our fast path.
            result['queue_starts_beyond_lengths'] = [direction for direction in ('increase', 'decrease')
                if int(decoded[direction + '_start']) > int(decoded[direction + '_length'])]
        result['decoded'] = decoded
    return {**result, 'status': 'authenticated_expected_result'}


def coverage(plan, results):
    by_name = {}
    for row in results:
        if row['name'] in by_name: raise ValueError('Duplicate native pilot result')
        by_name[row['name']] = row
    for item in plan['items']:
        if item['name'] in by_name and by_name[item['name']]['item_id'] != item['id']:
            raise ValueError('Pilot result belongs to another request')
    if set(by_name) - {item['name'] for item in plan['items']}:
        raise ValueError('Foreign native pilot result')
    complete = len(by_name) == len(plan['items'])
    call_ok = all(by_name.get(name, {}).get('status') == expected for name, expected in [
        ('queue_bounds', 'authenticated_expected_result'), ('wrapper_router', 'authenticated_expected_result'),
        ('price_event_callback', 'authenticated_expected_result'), ('call_unknown_hash_control', 'provider_unknown_hash_rejection_verified')])
    code_ok = all(by_name.get(name, {}).get('status') == expected for name, expected in [
        ('router_runtime', 'authenticated_expected_result'), ('wrapper_runtime', 'authenticated_expected_result'),
        ('code_unknown_hash_control', 'provider_unknown_hash_rejection_verified')])
    header_ok = by_name.get('parent_header', {}).get('status') == 'authenticated_expected_result'
    ready = complete and call_ok and code_ok and header_ok
    bounds = by_name.get('queue_bounds', {}).get('decoded')
    return {'status': 'bounded_state_capability_corroborated' if ready else 'partial_native_capability_evidence',
        'missing_items': [item['name'] for item in plan['items'] if item['name'] not in by_name],
        'eth_call_blockhash_capability_observed': call_ok, 'eth_getCode_blockhash_capability_observed': code_ok,
        'parent_header_matches_selected_parent': header_ok,
        'historical_runtimes_and_parent_state_corroborated': ready, 'queue_bounds': bounds,
        'single_slot_fast_path_candidate': bool(ready and bounds and bounds['increase_start'] == '5'
            and bounds['increase_length'] == '6' and bounds['decrease_start'] == bounds['decrease_length'] == '0'),
        'price_event_callback': by_name.get('price_event_callback', {}).get('decoded'),
        'linked_request_keys': 0, 'complete_account_cash_flows': False,
        'independent_consensus_verified': False, 'internal_batch_prestate_verified': False}


def conditional_slot_item(plan, results):
    """Only after runtime/capability/bounds proof, request the actual one slot."""
    state = coverage(plan, results)
    if not state['single_slot_fast_path_candidate']:
        return None
    abi = plan['source_evidence']['router']['abi']['increasePositionRequestKeys(uint256)']
    payload = {'jsonrpc': '2.0', 'id': 1, 'method': 'eth_call', 'params': [
        {'to': ROUTER, 'data': abi['selector'] + format(5, '064x')},
        {'blockHash': plan['anchor']['parent_block_hash'], 'requireCanonical': True}]}
    item = {'name': 'conditional_increase_slot_5', 'kind': 'call', 'abi': abi, 'payload': payload,
        'service': SERVICE, 'url': RPC_URL, 'method': 'POST', 'maximum_attempts': 1,
        'maximum_response_bytes': 1048576, 'stop_remaining_on_shared_429_or_cooldown': True,
        'request_key_link_verified': False, 'slot_number_is_not_a_request_key': True}
    item['id'] = 'probe:v1Queue:' + sha(canonical(item).encode())
    return item
