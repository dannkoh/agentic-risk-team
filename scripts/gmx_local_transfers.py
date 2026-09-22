"""Explicit GMX boundary ERC20 log observations, without wallet-wide discovery.

All exports are pure: the caller authenticates/journals anchor evidence, owns RPC
requests, and joins verified headers and accounting roles separately. No implicit
token list, account list, contract list or initial balance is supplied here.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re

from gmx_local_v1 import RPC_URL, adaptive_span

CHAIN_ID = 42161
TRANSFER_TOPIC = '0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'
ZERO = '0x' + '0' * 40
MODULE = 'gmx_local_transfers'
DIRECTIONS = ('account_to_counterparty', 'counterparty_to_account')
LIMITATIONS = [
    'explicit_observed_GMX_boundary_anchors_not_wallet_or_full_account_transfer_history',
    'token_and_counterparty_roles_are_candidates_not_historical_deployment_proofs',
    'account_topic_membership_not_order_allocation_or_cash_reconciliation',
    'internal_custody_legs_and_native_ETH_delivery_require_separate_evidence',
    'mint_burn_self_and_zero_amount_observations_not_automatic_cash_inflows_or_outflows',
    'initial_wallet_escrow_and_custody_balances_unknown',
    'decimals_prices_and_historical_token_regimes_not_inferred_from_Transfer_logs',
    'queried_range_completion_not_complete_account_equity_or_chain_completeness',
]


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def _hex(value, size):
    if not isinstance(value, str) or not re.fullmatch('0x[0-9a-fA-F]{' + str(2 * size) + '}', value):
        raise ValueError('Expected exact hexadecimal address/hash')
    return value.lower()


def _number(value):
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r'(?:[0-9]+|0x[0-9a-fA-F]+)', value):
        return int(value, 16 if value.startswith('0x') else 10)
    raise ValueError('Expected exact nonnegative integer')


def _quantity(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)', value):
        raise ValueError('Expected canonical native RPC quantity')
    return int(value, 16)


def _topic_address(value):
    word = _hex(value, 32)
    if word[2:26] != '0' * 24:
        raise ValueError('Transfer address has nonzero ABI padding')
    return '0x' + word[-40:]


def _address_topic(value):
    return '0x' + '0' * 24 + _hex(value, 20)[2:]


def describe(config=None):
    return {'adapter': MODULE, 'chain_id': CHAIN_ID,
            'event_signature': 'Transfer(address,address,uint256)', 'topic0': TRANSFER_TOPIC,
            'topics_count': 3, 'data_bytes': 32, 'erc721_four_topic_events_excluded': True,
            'planning': 'two exact directions for caller-supplied evidenced token/account/GMX-counterparty anchors',
            'anchor_evidence_authenticated_by': 'caller_before_durable_anchor_journal',
            'frozen_block_config': 'frozen_end_block_exclusive',
            'default_scope': 'observed_activity_erc20_boundary_windows',
            'full_account_cash_flows': False, 'quality_limitations': list(LIMITATIONS)}


def canonical_anchor(config, value):
    """Validate caller-supplied evidence structure; do not invent/authenticate facts."""
    if config.get('chain_id', CHAIN_ID) != CHAIN_ID:
        raise ValueError('Only evidenced Arbitrum One boundaries are supported')
    end = int(datetime.fromisoformat(config['followup_end_exclusive_utc'].replace('Z', '+00:00')).timestamp())
    upper = _number(config['frozen_end_block_exclusive'])
    protocol = value.get('protocol')
    if protocol not in ('v1', 'v2'):
        raise ValueError('Explicit V1/V2 protocol is required')
    anchor = {key: _hex(value[key], 20) for key in ('token', 'counterparty')}
    if 'account' in value and 'accounts' in value:
        raise ValueError('Use singular account or accounts list, not both')
    accounts = value.get('accounts') if 'accounts' in value else [value['account']]
    if not isinstance(accounts, list) or not 1 <= len(accounts) <= 100:
        raise ValueError('Account batch must contain 1 through 100 explicit addresses')
    anchor['accounts'] = sorted({_hex(account, 20) for account in accounts})
    if ZERO in (anchor['token'], anchor['counterparty']) or ZERO in anchor['accounts']:
        # Mint/burn evidence is decoded from scoped receipts. The zero address is
        # not a GMX counterparty for a wallet-wide mint/burn search.
        raise ValueError('Boundary query requires nonzero token/account/GMX counterparty')
    anchor.update(protocol=protocol, **{key: _number(value[key]) for key in ('from_block', 'to_block_exclusive', 'start', 'end')})
    if not 0 <= anchor['from_block'] < anchor['to_block_exclusive'] <= upper:
        raise ValueError('Boundary exceeds verified frozen block interval')
    if not 0 <= anchor['start'] < anchor['end'] <= end:
        raise ValueError('Boundary exceeds frozen date interval')
    refs = value.get('evidence_refs')
    if not isinstance(refs, list) or not refs:
        raise ValueError('Explicit retained evidence references are required')
    unique = {}
    for original in refs:
        if (not isinstance(original, dict) or not isinstance(original.get('source_ref'), str)
                or not original['source_ref'] or not isinstance(original.get('source_sha256'), str)
                or not re.fullmatch(r'[0-9a-fA-F]{64}', original['source_sha256'])):
            raise ValueError('Evidence reference needs source_ref and SHA256')
        ref = dict(original); ref['source_sha256'] = ref['source_sha256'].lower()
        unique[_json(ref)] = ref
    anchor.update(evidence_refs=[unique[key] for key in sorted(unique)],
                  account_role=value.get('account_role', 'observed_GMX_account_candidate'),
                  counterparty_role=value.get('counterparty_role', 'observed_GMX_counterparty_candidate'))
    # Additional role evidence is journalled by the caller, not silently dropped.
    for key in ('source_id', 'source_task_id', 'interval_evidence', 'token_metadata'):
        if key in value: anchor[key] = value[key]
    anchor['id'] = 'transfer-anchor:' + hashlib.sha256(_json(anchor).encode()).hexdigest()
    return anchor


def _query_key(task):
    return _json({key: task.get(key) for key in ('protocol', 'url', 'address', 'topics', 'start', 'end', 'from_block', 'to_block_exclusive')})


def tasks(config, anchors, scheduled_tasks=()):
    """Caller journals every canonical anchor before deduplicating immutable tasks.

    OR batching is limited to <=100 accounts sharing exactly one token,
    counterparty and interval; it cannot introduce counterpart cross-pairs.
    Query-identical later anchors stay in the caller's
    provenance journal; previously scheduled task dictionaries remain unchanged.
    """
    known = {_query_key(task) for task in scheduled_tasks
             if task.get('source_module') == MODULE and task.get('dialect') == 'rpc_logs'
             and task.get('status') not in ('validation_failed', 'source_limited')}
    initial = _number(config.get('transfer_initial_block_span', 10000))
    maximum = _number(config.get('transfer_maximum_block_span', 1000000))
    if not 1 <= initial <= maximum <= 1000000:
        raise ValueError('Transfer log span must be between 1 and 1000000 blocks')
    groups = {}
    canonical = sorted((canonical_anchor(config, original) for original in anchors), key=_json)
    for anchor in canonical:
        account_topics = [_address_topic(account) for account in anchor['accounts']]
        account_topic = account_topics[0] if len(account_topics) == 1 else account_topics
        counterparty_topic = _address_topic(anchor['counterparty'])
        for direction, sender_topic, receiver_topic in (
                ('account_to_counterparty', account_topic, counterparty_topic),
                ('counterparty_to_account', counterparty_topic, account_topic)):
            task = {'protocol': anchor['protocol'], 'entity': 'erc20BoundaryTransfers', 'table': 'erc20_transfer_observations',
                    'source_module': MODULE, 'chain_id': CHAIN_ID, 'service': 'arbitrum-public-rpc',
                    'url': RPC_URL, 'dialect': 'rpc_logs', 'address': anchor['token'],
                    'accounts': anchor['accounts'], 'counterparty': anchor['counterparty'], 'direction': direction,
                    'topics': [TRANSFER_TOPIC, sender_topic, receiver_topic],
                    'start': anchor['start'], 'end': anchor['end'], 'time_field': None,
                    'from_block': anchor['from_block'], 'to_block_exclusive': anchor['to_block_exclusive'],
                    'frozen_end_block_exclusive': _number(config['frozen_end_block_exclusive']),
                    'initial_block_span': initial, 'maximum_block_span': maximum,
                    'priority': 33, 'scope': 'observed_activity_erc20_boundary_windows',
                    'order_by': 'blockNumber,transactionIndex,logIndex',
                    'historical_deployment_applicability_verified': False,
                    'complete_account_cash_flows': False, 'quality_limitations': list(LIMITATIONS)}
            key = _query_key(task)
            if key in known: continue
            if key not in groups:
                task['id'] = anchor['protocol'] + ':erc20BoundaryTransfers:' + hashlib.sha256(key.encode()).hexdigest()[:24]
                task['boundary_anchors'] = []
                groups[key] = task
            occurrence = {'anchor_id': anchor['id'], 'accounts': anchor['accounts'], 'counterparty': anchor['counterparty'],
                          'direction': direction, 'account_role': anchor['account_role'],
                          'counterparty_role': anchor['counterparty_role'], 'evidence_refs': anchor['evidence_refs']}
            if occurrence not in groups[key]['boundary_anchors']:
                groups[key]['boundary_anchors'].append(occurrence)
    result = []
    for task in groups.values():
        task['boundary_anchors'].sort(key=_json)
        result.append(task)
    return sorted(result, key=lambda task: task['id'])


def decode_transfer(log, *, protocol=None):
    """Decode physical ERC20 evidence; unrelated/721 logs return None.

    Removed observations are retained by this pure decoder for provenance. Live
    accepted-range validation separately requires removed explicitly False.
    """
    if not isinstance(log, dict): raise ValueError('Native log is not an object')
    topics = log.get('topics')
    if not isinstance(topics, list) or not topics or str(topics[0]).lower() != TRANSFER_TOPIC:
        return None
    if len(topics) == 4: return None  # ERC721 has the same signature, indexed tokenId.
    if len(topics) != 3: raise ValueError('ERC20 Transfer requires exactly three topics')
    token = _hex(log['address'], 20); sender = _topic_address(topics[1]); receiver = _topic_address(topics[2])
    amount = str(int(_hex(log['data'], 32), 16))
    tx = _hex(log['transactionHash'], 32); block_hash = _hex(log['blockHash'], 32)
    block = _quantity(log['blockNumber']); tx_index = _quantity(log['transactionIndex']); index = _quantity(log['logIndex'])
    removed = log.get('removed')
    if removed is not None and not isinstance(removed, bool): raise ValueError('Malformed removed flag')
    if protocol not in (None, 'v1', 'v2'): raise ValueError('Invalid protocol hint')
    identity = f'{CHAIN_ID}:{tx}:{index}'
    return {'id': f'{tx}:{index}', 'native_log_identity': identity, 'native_source_id': identity,
            'chain_id': CHAIN_ID, 'protocol_hint': protocol, 'event_name': 'Transfer',
            'token': token, 'sender': sender, 'receiver': receiver, 'amount_raw': amount,
            'block_number': block, 'block_hash': block_hash, 'transaction_hash': tx,
            'transaction_index': tx_index, 'log_index': index, 'removed': removed,
            'removed_flag_available': 'removed' in log, 'timestamp': None,
            'block_timestamp': None, 'timestamp_status': 'pending_verified_header_join',
            'native_order_available': True, 'canonical_header_verified': False,
            'source_raw_json': _json(log), 'is_mint': sender == ZERO, 'is_burn': receiver == ZERO,
            'is_self_transfer': sender == receiver, 'is_zero_amount': amount == '0',
            'token_decimals': None, 'amount_units': 'raw_erc20_token_units',
            'account_attribution_verified': False, 'cash_boundary_classification_verified': False,
            'receipt_success_verified': False, 'settlement_complete': False,
            'native_eth_delivery_verified': False, 'historical_deployment_applicability_verified': False,
            'complete_account_cash_flows': False, 'initial_balances_known': False}


def validate_logs(task, logs, start, end):
    if not isinstance(logs, list): raise ValueError('Expected native log array')
    lo = _number(start); hi = _number(end)
    if not _number(task['from_block']) <= lo < hi <= _number(task['to_block_exclusive']):
        raise ValueError('Requested subrange exceeds anchored bounds')
    if hi > _number(task['frozen_end_block_exclusive']):
        raise ValueError('Requested subrange exceeds frozen end block')
    address = _hex(task['address'], 20); wanted = task.get('topics')
    if not isinstance(wanted, list) or len(wanted) != 3 or wanted[0] != TRANSFER_TOPIC:
        raise ValueError('Transfer task must have exact signature/from/to topics')
    if isinstance(wanted[1], list) and isinstance(wanted[2], list):
        raise ValueError('Both endpoints cannot be OR lists')
    allowed = []
    for wanted_topic in wanted[1:]:
        values = wanted_topic if isinstance(wanted_topic, list) else [wanted_topic]
        if not 1 <= len(values) <= 100: raise ValueError('Invalid bounded account topic list')
        allowed.append({_address_topic(_topic_address(value)) for value in values})
    seen = set(); block_hashes = {}; tx_locations = {}
    for log in logs:
        row = decode_transfer(log)
        if row is None or row['removed'] is not False:
            raise ValueError('Expected nonremoved ERC20 Transfer observation')
        if (row['token'] != address or log['topics'][1].lower() not in allowed[0]
                or log['topics'][2].lower() not in allowed[1]):
            raise ValueError('Transfer does not match exact token/from/to filter')
        if not lo <= row['block_number'] < hi:
            raise ValueError('Transfer outside requested block interval')
        if row['native_log_identity'] in seen: raise ValueError('Duplicate native transfer identity')
        seen.add(row['native_log_identity'])
        if block_hashes.setdefault(row['block_number'], row['block_hash']) != row['block_hash']:
            raise ValueError('Conflicting block hashes in one Transfer response')
        location = (row['block_number'], row['block_hash'], row['transaction_index'])
        if tx_locations.setdefault(row['transaction_hash'], location) != location:
            raise ValueError('Conflicting transaction order in one Transfer response')


def normalize_log(task, log):
    row = decode_transfer(log, protocol=task.get('protocol'))
    if row is None: raise ValueError('Not an ERC20 Transfer')
    anchors = task.get('boundary_anchors', [])
    matches = []
    for item in anchors:
        account = row['sender'] if item['direction'] == 'account_to_counterparty' else row['receiver']
        counterparty = row['receiver'] if item['direction'] == 'account_to_counterparty' else row['sender']
        if account in item['accounts'] and counterparty == item['counterparty']:
            matches.append({key: item[key] for key in ('anchor_id', 'counterparty', 'direction', 'account_role', 'counterparty_role')})
            matches[-1]['candidate_account'] = account
    accounts = sorted({item['candidate_account'] for item in matches})
    row.update(candidate_account_addresses=accounts, candidate_accounts=accounts,
               account_canonical=accounts[0] if len(accounts) == 1 else None,
               candidate_counterparty_addresses=sorted({item['counterparty'] for item in matches}),
               candidate_boundary_directions=sorted({item['direction'] for item in matches}),
               anchor_ids=sorted({item['anchor_id'] for item in matches}),
               candidate_roles_json=_json(matches),
               full_requested_account_history=False)
    return row


normalise_row = normalize_log
