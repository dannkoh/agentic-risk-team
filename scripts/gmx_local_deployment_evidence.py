"""Bounded source-backed deployment corroboration; no network or publication.

Native input requests and source files must be authenticated by the caller.
This checks their native contents against the pinned registry evidence, without
claiming a canonical header, historical runtime continuity, or request-key link.
"""
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re

import gmx_local_transactions as transactions
from gmx_local_rules import hexhash

BUNDLE_PATH = Path(__file__).parent / 'data/gmx_local_v1_deployment_sources.json.gz'
BUNDLE_SHA256 = '9562ce8a6daacdfa689a0665506626e6ada9e09bef4adc6b8965d1bbf88e3f2c'
KINDS = ('transaction', 'receipt')


def _sha(body):
    return hashlib.sha256(body).hexdigest()


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def source_bundle():
    """Verify the package, original request/response association and derivations."""
    body = BUNDLE_PATH.read_bytes()
    if _sha(body) != BUNDLE_SHA256:
        raise ValueError('Deployment source bundle checksum mismatch')
    package = json.loads(gzip.decompress(body))
    files = {}
    for item in package['files']:
        raw = base64.b64decode(item['content_base64'], validate=True)
        if item['name'] in files or _sha(raw) != item['sha256']:
            raise ValueError('Deployment embedded evidence checksum or identity mismatch')
        files[item['name']] = raw
    report = json.loads(files['bindings.json'])
    records = {row['address']: row for row in report['records']}
    if len(records) != 3 or len(report['native_crosscheck_candidates']) != 2:
        raise ValueError('Deployment source membership differs')
    registries = {}
    for address, row in records.items():
        metadata = json.loads(files[address + '.metadata.json'])
        compressed = files[row['response_ref']]
        raw = gzip.decompress(compressed)
        expected_url = f'https://sourcify.dev/server/v2/contract/42161/{address}?fields=all'
        if (metadata['status'] != 200 or metadata['request']['method'] != 'GET'
                or metadata['request']['url'] != expected_url
                or _sha(_json(metadata['request']).encode()) != metadata['request_sha256']
                or _sha(compressed) != metadata['response_file_sha256']
                or _sha(raw) != metadata['body_sha256']
                or metadata['body_bytes'] != len(raw)
                or row['response_sha256'] != metadata['response_file_sha256']
                or row['response_body_sha256'] != metadata['body_sha256']):
            raise ValueError('Deployment registry request/response association differs')
        registry = json.loads(raw)
        runtime = registry['runtimeBytecode']
        if (str(registry['chainId']) != '42161' or registry['address'].lower() != address
                or registry['runtimeMatch'] != 'exact_match' or runtime['transformations'] != []
                or runtime['onchainBytecode'] != runtime['recompiledBytecode']):
            raise ValueError('Deployment runtime verification record differs')
        for path, source in registry['sources'].items():
            if hexhash(source['content'].encode()) != registry['metadata']['sources'][path]['keccak256']:
                raise ValueError('Deployment source metadata hash differs')
        registries[address] = registry
    for candidate in report['native_crosscheck_candidates']:
        address = candidate['expected_receipt_contract_address']
        registry = registries[address]
        creation = registry['creationBytecode']
        arguments = creation['transformationValues']['constructorArguments']
        inputs = next(item['inputs'] for item in registry['abi'] if item['type'] == 'constructor')
        data = bytes.fromhex(arguments[2:])
        if len(data) != 32 * len(inputs):
            raise ValueError('Deployment constructor length differs')
        decoded = {}
        for index, entry in enumerate(inputs):
            word = data[index*32:(index+1)*32]
            if entry['type'] == 'address':
                if any(word[:12]):
                    raise ValueError('Deployment constructor address is noncanonical')
                decoded[entry['name']] = '0x' + word[12:].hex()
            elif entry['type'] == 'uint256':
                decoded[entry['name']] = str(int.from_bytes(word, 'big'))
            else:
                raise ValueError('Unsupported deployment constructor type')
        deployment = registry['deployment']
        if (registry['creationMatch'] != 'exact_match'
                or creation['transformations'] != [{'type': 'insert', 'offset': (len(creation['recompiledBytecode'])-2)//2,
                                                    'reason': 'constructorArguments'}]
                or creation['onchainBytecode'] != creation['recompiledBytecode'] + arguments[2:]
                or candidate['expected_creation_input'] != creation['onchainBytecode']
                or candidate['expected_creation_input_sha256'] != _sha(bytes.fromhex(creation['onchainBytecode'][2:]))
                or candidate['expected_constructor_arguments'] != arguments
                or candidate['expected_constructor_position_router'] != decoded['_positionRouter']
                or candidate['transaction_hash'] != deployment['transactionHash'].lower()
                or candidate['expected_block_number'] != int(deployment['blockNumber'])
                or candidate['expected_transaction_index'] != int(deployment['transactionIndex'])
                or candidate['expected_deployer'] != deployment['deployer'].lower()):
            raise ValueError('Deployment candidate differs from registry creation evidence')
    return report


def tickets():
    """Four reason tickets for two deployments; the existing adapter batches them."""
    return [transactions.ticket({'reason': 'deployment_binding_' + kind,
        'transaction_hash': row['transaction_hash'], 'expected_block_number': row['expected_block_number'],
        'source_id': '42161:deployment:' + row['expected_receipt_contract_address'],
        'source_ref': 'scripts/data/gmx_local_v1_deployment_sources.json.gz',
        'source_sha256': BUNDLE_SHA256, 'registry_response_ref': row['source_response_ref'],
        'registry_response_sha256': row['source_response_file_sha256']})
        for row in source_bundle()['native_crosscheck_candidates'] for kind in KINDS]


def corroborate(native_rows_by_kind, provenance_by_kind):
    """Compare authenticated native rows; return missing/conflicting evidence.

    Rows are {kind: [raw native or source_raw_json rows]}. Provenance is
    {kind: {lowercase transaction hash: {source_ref, source_sha256,
    request_authenticated: True, ...}}}. The caller authenticates original RPC
    request/response bindings; this function checks contents and preserves refs.
    """
    source = source_bundle()
    expected = {row['transaction_hash']: row for row in source['native_crosscheck_candidates']}
    observed, errors, unmatched = {}, [], []
    for kind in KINDS:
        for index, row in enumerate(native_rows_by_kind.get(kind, [])):
            try:
                native = json.loads(row['source_raw_json']) if row.get('source_raw_json') else dict(row)
                native.pop('id', None)
                tx = transactions._hash(native.get('hash' if kind == 'transaction' else 'transactionHash'))
            except (TypeError, AttributeError, KeyError, ValueError) as exc:
                errors.append({'kind': kind, 'row_index': index, 'error': str(exc)})
                continue
            if tx not in expected:
                unmatched.append({'kind': kind, 'transaction_hash': tx, 'row_index': index})
                continue
            observed.setdefault((kind, tx), []).append(native)
    output = []
    for tx, candidate in expected.items():
        missing, conflicts, accepted, provenance = [], [], {}, {}
        for kind in KINDS:
            rows = observed.get((kind, tx), [])
            if not rows:
                missing.append(kind)
                continue
            if len(rows) != 1:
                conflicts.append(kind + ':duplicate_native_rows')
                continue
            native = rows[0]
            try:
                ref = provenance_by_kind.get(kind, {}).get(tx)
                if (not isinstance(ref, dict) or ref.get('request_authenticated') is not True
                        or not isinstance(ref.get('source_ref'), str) or not ref['source_ref']
                        or not re.fullmatch(r'[0-9a-f]{64}', ref.get('source_sha256', ''))):
                    raise ValueError('authenticated_source_provenance_missing')
                provenance[kind] = dict(ref)
                transactions._validate_result({'evidence_kind': kind, 'transaction_hashes': [tx]}, native, tx)
                if 'to' not in native or native['to'] is not None:
                    raise ValueError('top_level_creation_to_must_be_explicit_null')
                for field, actual in [('block_number', int(native['blockNumber'], 16)),
                                      ('transaction_index', int(native['transactionIndex'], 16)),
                                      ('deployer', native['from'].lower())]:
                    if actual != candidate['expected_' + field]:
                        raise ValueError('expected_' + field + '_mismatch')
                if kind == 'transaction' and native['input'].lower() != candidate['expected_creation_input'].lower():
                    raise ValueError('creation_input_mismatch')
                if kind == 'receipt':
                    if int(native['status'], 16) != 1:
                        raise ValueError('creation_receipt_not_successful')
                    if (native.get('contractAddress') or '').lower() != candidate['expected_receipt_contract_address']:
                        raise ValueError('created_contract_address_mismatch')
                accepted[kind] = native
            except (KeyError, TypeError, ValueError) as exc:
                conflicts.append(kind + ':' + str(exc))
        if len(accepted) == 2 and accepted['transaction']['blockHash'].lower() != accepted['receipt']['blockHash'].lower():
            conflicts.append('transaction_receipt_block_hash_mismatch')
        verified = not missing and not conflicts
        output.append({'transaction_hash': tx, 'contract_address': candidate['expected_receipt_contract_address'],
            'status': 'native_creation_corroborated' if verified else ('conflicting_evidence' if conflicts else 'missing_evidence'),
            'missing_evidence_kinds': missing, 'conflicts': conflicts, 'native_creation_evidence_corroborated': verified,
            'constructor_router_corroborated_against_registry': verified,
            'constructor_position_router': candidate['expected_constructor_position_router'],
            'block_number': candidate['expected_block_number'], 'transaction_index': candidate['expected_transaction_index'],
            'block_hash': accepted['transaction']['blockHash'].lower() if verified else None,
            'native_result_sha256_by_kind': {kind: _sha(_json(row).encode()) for kind, row in accepted.items()},
            'observed_native_result_sha256_by_kind': {kind: [_sha(_json(row).encode()) for row in observed.get((kind, tx), [])]
                                                       for kind in KINDS},
            'source_provenance_by_kind': provenance, 'source_bundle_sha256': BUNDLE_SHA256,
            'registry_response_ref': candidate['source_response_ref'],
            'registry_response_sha256': candidate['source_response_file_sha256'],
            'canonical_header_verified': False, 'native_runtime_verified': False,
            'full_historical_binding_verified': False, 'request_identity_link_verified': False,
            'cash_delivery_verified': False})
    corroborated = sum(row['native_creation_evidence_corroborated'] for row in output)
    return {'status': 'targeted_creation_pairs_corroborated' if corroborated == len(expected) and not errors and not unmatched
            else 'partial_deployment_corroboration', 'records': output,
        'summary': {'deployment_candidates': len(expected), 'corroborated_pairs': corroborated,
                    'conflicting_pairs': sum(bool(row['conflicts']) for row in output),
                    'missing_pairs': sum(bool(row['missing_evidence_kinds']) for row in output),
                    'unmatched_native_rows': len(unmatched), 'invalid_native_rows': len(errors)},
        'unmatched_native_rows': unmatched, 'invalid_native_rows': errors,
        'runtime_only_registry_addresses': [row['address'] for row in source['records'] if row['creation_match'] is None],
        'source_bundle_sha256': BUNDLE_SHA256, 'canonical_header_verified': False,
        'native_runtime_verified': False, 'full_historical_binding_verified': False,
        'request_identity_link_verified': False, 'cash_delivery_verified': False}
