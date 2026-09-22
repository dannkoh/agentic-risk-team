"""Pure, narrow FundingFeesClaimed / ERC20 receipt corroboration.

The caller verifies the original request/response hashes before supplying native
receipts and provenance. This module never acquires data or publishes manifests.
It proves a token transfer to an explicit account address, not wallet ownership,
position-level earnings, initial balances, native ETH or complete cash history.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import json
import re

import gmx_local_transactions as transactions
from gmx_local_transfers import decode_transfer, ZERO
from gmx_local_v2_accounting import ABI_SIGNATURES, EMITTER, decode_event, hexhash

RULE_VERSION = 'direct-funding-claim-recipient-v1'
OBSERVATION_RULE_VERSION = 'funding-claim-designated-receiver-and-zero-v1'
CLAIM_NAME = 'FundingFeesClaimed'
CLAIM_TOPIC = hexhash(CLAIM_NAME.encode())
LIMITATIONS = [
    'only_FundingFeesClaimed_with_unique_same_receipt_direct_ERC20_match',
    'source_response_integrity_and_request_binding_must_be_verified_by_caller',
    'receipt_chain_scope_is_caller_supplied_not_independent_chain_finality_proof',
    'account_address_recipient_not_beneficial_control_or_personal_wealth',
    'not_position_earnings_allocation_or_additional_income_when_claimable_already_counted',
    'not_initial_balances_complete_cash_native_ETH_or_deployment_history',
    'custody_credits_internal_routing_refunds_and_other_claim_types_not_classified',
    'designated_receiver_transfer_is_not_account_receipt_ownership_or_custody_role',
    'zero_claim_event_does_not_establish_zero_lifetime_claims_or_cash_balance',
]


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _sha(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _address(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{40}', value):
        raise ValueError('Claim field is not an exact address')
    return value.lower()


def _additional_observations(receipt, claims, transfers, provenance, chain_id):
    """Supplement direct-account results; never relabel their original gaps."""
    tx = receipt['transactionHash'].lower()
    candidates = []
    uses = Counter()
    for log, fields, amount in claims:
        matches = [(row, raw) for row, raw in transfers
            if row['token'] == fields['token'] and row['sender'] == fields['market']
            and row['receiver'] == fields['receiver'] and row['amount_raw'] == amount]
        preceding = (amount != '0' and len(matches) == 1
                     and matches[0][0]['log_index'] < int(log['logIndex'], 16))
        # Include direct-account and designated-receiver claims in this guard.
        if preceding: uses[matches[0][0]['native_log_identity']] += 1
        candidates.append((log, fields, amount, matches, preceding))
    result = {key: [] for key in ('designated_receiver_links', 'designated_receiver_occurrences',
                                 'zero_claim_observations', 'zero_claim_occurrences')}
    for log, fields, amount, matches, preceding in candidates:
        base = {'rule_version': OBSERVATION_RULE_VERSION, 'chain_id': chain_id, 'protocol': 'v2',
            'transaction_hash': tx, 'block_hash': receipt['blockHash'].lower(),
            'block_number': int(receipt['blockNumber'], 16),
            'transaction_index': int(receipt['transactionIndex'], 16),
            'claim_log_index': int(log['logIndex'], 16),
            'claim_native_identity': f'{chain_id}:{tx}:{int(log["logIndex"],16)}',
            'event_emitter': EMITTER, 'event_name': CLAIM_NAME, **fields, 'amount_raw': amount,
            'receipt_success': True,
            'native_claim_account_receiver_association_verified': True,
            'receiver_equals_account': fields['receiver'] == fields['account'],
            'account_address_receipt_verified': False, 'account_cash_flow_verified': False,
            'beneficial_control_verified': False, 'custody_relationship_verified': False,
            'position_allocation_verified': False, 'native_eth_delivery_verified': False,
            'canonical_header_verified': False, 'complete_account_cash_flows': False,
            'initial_balance_verified': False, 'timestamp': None, 'token_decimals': None}
        if amount == '0':
            row = {**base, 'evidence_class': 'native_zero_funding_claim_observation',
                'zero_claim_amount_verified': True, 'positive_token_delivery_verified': False}
            row['observation_id'] = _sha(row)
            result['zero_claim_observations'].append(row)
            occurrence = {'observation_id': row['observation_id'], 'source': deepcopy(provenance),
                'claim_log_sha256': _sha(log), 'native_receipt_sha256': _sha(receipt)}
            occurrence['occurrence_id'] = _sha(occurrence)
            result['zero_claim_occurrences'].append(occurrence)
        elif (fields['account'] != fields['receiver'] and ZERO not in fields.values()
              and fields['market'] not in (fields['account'], fields['receiver']) and preceding
              and uses[matches[0][0]['native_log_identity']] == 1):
            transfer, raw = matches[0]
            row = {**base, 'evidence_class': 'funding_claim_transfer_to_explicit_designated_receiver',
                'transfer_native_identity': transfer['native_log_identity'],
                'transfer_log_index': transfer['log_index'],
                'designated_receiver_token_transfer_verified': True,
                'native_amount_token_sender_receiver_match_verified': True,
                'transfer_before_claim_event_verified': True, 'positive_token_delivery_verified': True}
            row['link_id'] = _sha(row)
            result['designated_receiver_links'].append(row)
            occurrence = {'link_id': row['link_id'], 'source': deepcopy(provenance),
                'claim_log_sha256': _sha(log), 'transfer_log_sha256': _sha(raw),
                'native_receipt_sha256': _sha(receipt)}
            occurrence['occurrence_id'] = _sha(occurrence)
            result['designated_receiver_occurrences'].append(occurrence)
    return result


def match_receipt(receipt, provenance, *, chain_id=42161):
    """Return separate links, provenance occurrences and unresolved claim events.

    Invalid native evidence raises ValueError. Valid but absent, routed, zero,
    out-of-order or ambiguous matches remain unresolved; they never become zero
    payouts. No source paths are opened and neither argument is mutated.
    """
    if isinstance(chain_id, bool) or not isinstance(chain_id, int) or chain_id != 42161:
        raise ValueError('Only explicitly scoped Arbitrum receipts are supported')
    if (not isinstance(provenance, dict) or not isinstance(provenance.get('source_ref'), str)
            or not provenance['source_ref'] or not isinstance(provenance.get('source_sha256'), str)
            or not re.fullmatch(r'[0-9a-f]{64}', provenance['source_sha256'])):
        raise ValueError('Original source reference and SHA256 are required')
    if provenance.get('chain_id', chain_id) != chain_id:
        raise ValueError('Source provenance chain differs')
    if not isinstance(receipt, dict):
        raise ValueError('Expected one native receipt')
    tx = transactions._hash(receipt.get('transactionHash'))
    task = {'evidence_kind': 'receipt', 'rpc_method': 'eth_getTransactionReceipt',
            'transaction_hashes': [tx], 'evidence_tickets': []}
    error = transactions.response_validation_error(task, transactions.payload(task),
                [{'jsonrpc': '2.0', 'id': 1, 'result': receipt}])
    if error:
        raise ValueError(error)
    if receipt['status'] != '0x1':
        raise ValueError('Direct claim delivery requires an explicitly successful receipt')

    transfers, claims = [], []
    for log in receipt['logs']:
        transfer = decode_transfer(log, protocol='v2')
        if transfer is not None:
            transfers.append((transfer, log))
        if log['address'].lower() != EMITTER:
            continue
        topics = log['topics']
        is_claim_topic = len(topics) > 1 and topics[1].lower() == CLAIM_TOPIC
        if not topics or topics[0].lower() not in ABI_SIGNATURES:
            if is_claim_topic:
                raise ValueError('Claim uses an unsupported EventEmitter ABI')
            continue
        event = decode_event(log)  # Includes event-name topic validation.
        if event['name'] != CLAIM_NAME:
            continue
        fields = event['items']
        required = ('market', 'token', 'account', 'receiver', 'amount')
        if any(key not in fields for key in required):
            raise ValueError('Funding claim lacks required native fields')
        addresses = {key: _address(fields[key]) for key in required[:-1]}
        amount = fields['amount']
        if (not isinstance(amount, str) or not re.fullmatch(r'0|[1-9][0-9]*', amount)
                or int(amount) >= 1 << 256):
            raise ValueError('Claim amount is not an exact uint256')
        if len(topics) != 3 or topics[2].lower() != '0x' + addresses['account'][2:].rjust(64, '0'):
            raise ValueError('Claim account differs from its indexed account topic')
        claims.append((log, addresses, amount))

    pending, unresolved = [], []
    for log, fields, amount in claims:
        event_id = f'{chain_id}:{tx}:{int(log["logIndex"], 16)}'
        reason = None
        if fields['account'] != fields['receiver']:
            reason = 'receiver_differs_from_account'
        elif ZERO in fields.values() or fields['market'] == fields['account']:
            reason = 'not_a_direct_external_account_token_transfer'
        elif amount == '0':
            reason = 'zero_claim_observation_not_positive_delivery'
        matches = [(row, raw) for row, raw in transfers
                   if row['token'] == fields['token'] and row['sender'] == fields['market']
                   and row['receiver'] == fields['receiver'] and row['amount_raw'] == amount]
        if reason is None:
            if not matches:
                reason = 'matching_transfer_not_present_in_receipt'
            elif len(matches) != 1:
                reason = 'multiple_matching_transfer_logs'
            elif matches[0][0]['log_index'] >= int(log['logIndex'], 16):
                reason = 'transfer_not_before_claim_event'
        if reason:
            unresolved.append({'event_native_identity': event_id, 'reason': reason,
                               'candidate_transfer_ids': [row['native_log_identity'] for row, _ in matches]})
        else:
            pending.append((log, fields, amount, event_id, *matches[0]))

    # A single physical movement cannot satisfy two independently emitted claims.
    uses = Counter(row['native_log_identity'] for _, _, _, _, row, _ in pending)
    links, occurrences = [], []
    for event_log, fields, amount, event_id, transfer, transfer_log in pending:
        transfer_id = transfer['native_log_identity']
        if uses[transfer_id] != 1:
            unresolved.append({'event_native_identity': event_id,
                'reason': 'transfer_matches_multiple_claim_events', 'candidate_transfer_ids': [transfer_id]})
            continue
        link = {'rule_version': RULE_VERSION, 'chain_id': chain_id, 'protocol': 'v2',
            'transaction_hash': tx, 'block_hash': receipt['blockHash'].lower(),
            'block_number': int(receipt['blockNumber'], 16),
            'transaction_index': int(receipt['transactionIndex'], 16),
            'claim_log_index': int(event_log['logIndex'], 16), 'transfer_log_index': transfer['log_index'],
            'claim_native_identity': event_id, 'transfer_native_identity': transfer_id,
            'event_emitter': EMITTER, 'event_name': CLAIM_NAME, **fields, 'amount_raw': amount,
            'evidence_class': 'direct_funding_claim_token_receipt_at_account_address',
            'direct_token_receipt_verified': True, 'receipt_success': True,
            'beneficial_control_verified': False, 'position_allocation_verified': False,
            'native_eth_delivery_verified': False, 'canonical_header_verified': False,
            'complete_account_cash_flows': False, 'initial_balance_verified': False,
            'timestamp': None, 'token_decimals': None}
        link['link_id'] = _sha(link)
        links.append(link)
        occurrence = {'link_id': link['link_id'], 'source': deepcopy(provenance),
            'claim_log_sha256': _sha(event_log), 'transfer_log_sha256': _sha(transfer_log),
            'native_receipt_sha256': _sha(receipt)}
        occurrence['occurrence_id'] = _sha(occurrence)
        occurrences.append(occurrence)
    return {'rule_version': RULE_VERSION, 'transaction_hash': tx,
        'receipt_source_provenance': deepcopy(provenance),
        'funding_claim_events': len(claims), 'links': links, 'occurrences': occurrences,
        'unresolved': unresolved, 'limitations': list(LIMITATIONS), 'network_requests': 0,
        **_additional_observations(receipt, claims, transfers, provenance, chain_id),
        'complete_account_cash_flows': False}
