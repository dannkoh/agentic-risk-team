"""Exact receipt-backed claim attribution; no network or destination writes."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_claim_delivery as claims
from gmx_local_transfers import TRANSFER_TOPIC
from gmx_local_store import parquet_bytes

ACCOUNT, MARKET, TOKEN = ['0x' + byte * 20 for byte in ('aa', 'bb', 'cc')]
PROVENANCE = {'source_ref': 'fixture/request.response', 'source_sha256': 'a' * 64}
REFERENCE = Path('/Users/daniel/Datasets/gmx-arbitrum/work/reference-handoff-2026-09-14/agentic-risk-team-handoff/.local/gmx-audit/v2')


def word(n):
    return n.to_bytes(32, 'big')


def string(value):
    raw = value.encode()
    return word(len(raw)) + raw + bytes(-len(raw) % 32)


def tuple_of(parts):
    head, tail = [], b''
    for dynamic, value in parts:
        head.append(word(32 * len(parts) + len(tail)) if dynamic else value)
        if dynamic:
            tail += value
    return b''.join(head) + tail


def array_of(parts):
    return word(len(parts)) + tuple_of([(True, part) for part in parts])


def event_data(amount, receiver, name='FundingFeesClaimed'):
    groups = []
    for i in range(7):
        pairs = ([(key, word(int(value, 16))) for key, value in
                  [('market', MARKET), ('token', TOKEN), ('account', ACCOUNT), ('receiver', receiver)]] if i == 0
                 else [('amount', word(amount))] if i == 1 else [])
        items = array_of([tuple_of([(True, string(key)), (False, value)]) for key, value in pairs])
        groups.append(tuple_of([(True, items), (True, array_of([]))]))
    return '0x' + tuple_of([(False, word(1)), (True, string(name)),
                           (True, tuple_of([(True, group) for group in groups]))]).hex()


def receipt(amount=123, receiver=ACCOUNT):
    base = {'blockHash': '0x' + '11' * 32, 'transactionHash': '0x' + '22' * 32,
            'blockNumber': '0x10', 'transactionIndex': '0x2', 'removed': False}
    topic = lambda address: '0x' + address[2:].rjust(64, '0')
    transfer = {**base, 'address': TOKEN, 'topics': [TRANSFER_TOPIC, topic(MARKET), topic(receiver)],
                'data': '0x' + word(amount).hex(), 'logIndex': '0x3'}
    claim = {**base, 'address': claims.EMITTER,
             'topics': [next(key for key, count in claims.ABI_SIGNATURES.items() if count == 3),
                        claims.CLAIM_TOPIC, topic(ACCOUNT)],
             'data': event_data(amount, receiver), 'logIndex': '0x4'}
    return {key: value for key, value in {**base, 'from': ACCOUNT, 'to': MARKET,
            'gasUsed': '0x100', 'cumulativeGasUsed': '0x200', 'contractAddress': None,
            'status': '0x1', 'logs': [transfer, claim]}.items() if key != 'removed'}


class ClaimDeliveryTests(unittest.TestCase):
    def test_designated_receiver_is_exact_positive_evidence_not_account_cash(self):
        native = receipt((1 << 256)-1, receiver='0x'+'dd'*20)
        before = deepcopy(native)
        result = claims.match_receipt(native, PROVENANCE)
        self.assertEqual(native, before)
        self.assertEqual(result['links'], [])
        self.assertEqual(result['unresolved'][0]['reason'], 'receiver_differs_from_account')
        row = result['designated_receiver_links'][0]
        self.assertEqual(row['amount_raw'], str((1 << 256)-1))
        self.assertTrue(row['native_claim_account_receiver_association_verified'])
        self.assertTrue(row['native_amount_token_sender_receiver_match_verified'])
        for key in ('account_address_receipt_verified','account_cash_flow_verified',
                    'beneficial_control_verified','custody_relationship_verified','complete_account_cash_flows'):
            self.assertFalse(row[key])
        other = claims.match_receipt(native, {**PROVENANCE,'source_ref':'second'})
        self.assertEqual(other['designated_receiver_links'], result['designated_receiver_links'])
        self.assertNotEqual(other['designated_receiver_occurrences'], result['designated_receiver_occurrences'])

    def test_zero_observation_survives_different_receiver_without_positive_delivery(self):
        native = receipt(0, receiver='0x'+'dd'*20)
        native['logs'].pop(0)  # An emitted zero is observable without a token transfer.
        result = claims.match_receipt(native, PROVENANCE)
        self.assertEqual(result['links'], [])
        self.assertEqual(result['designated_receiver_links'], [])
        self.assertEqual(result['unresolved'][0]['reason'], 'receiver_differs_from_account')
        row = result['zero_claim_observations'][0]
        self.assertEqual(row['amount_raw'], '0')
        self.assertTrue(row['zero_claim_amount_verified'])
        self.assertFalse(row['positive_token_delivery_verified'])
        self.assertFalse(row['receiver_equals_account'])

    def test_designated_match_requires_unique_preceding_transfer_and_claim(self):
        examples=[]
        native=receipt(receiver='0x'+'dd'*20);native['logs'].pop(0);examples.append(native)
        native=receipt(receiver='0x'+'dd'*20);extra=deepcopy(native['logs'][0]);extra['logIndex']='0x2';native['logs'].insert(0,extra);examples.append(native)
        native=receipt(receiver='0x'+'dd'*20);extra=deepcopy(native['logs'][1]);extra['logIndex']='0x5';native['logs'].append(extra);examples.append(native)
        native=receipt(receiver='0x'+'dd'*20);native['logs'][0]['logIndex']='0x5';native['logs'].reverse();examples.append(native)
        for native in examples:
            self.assertEqual(claims.match_receipt(native,PROVENANCE)['designated_receiver_links'],[])

    def test_designated_claim_cannot_reuse_a_direct_claim_transfer(self):
        from unittest.mock import patch
        native=receipt();extra=deepcopy(native['logs'][1]);extra['logIndex']='0x5'
        direct_account=ACCOUNT;other='0x'+'dd'*20
        with patch.dict(globals(), {'ACCOUNT':other}):
            extra['data']=event_data(123,direct_account)
        extra['topics'][2]='0x'+other[2:].rjust(64,'0');native['logs'].append(extra)
        result=claims.match_receipt(native,PROVENANCE)
        self.assertEqual(len(result['links']),1)  # Legacy direct-account behavior is preserved.
        self.assertEqual(result['designated_receiver_links'],[])

    def test_native_hex_spelling_changes_provenance_not_observation_identity(self):
        for amount,table in [(123,'designated_receiver_links'),(0,'zero_claim_observations')]:
            native=receipt(amount,receiver='0x'+'dd'*20)
            original=claims.match_receipt(native,PROVENANCE)
            for log in native['logs']:
                log['address']='0x'+log['address'][2:].upper()
                log['topics']=['0x'+t[2:].upper()for t in log['topics']]
                log['data']='0x'+log['data'][2:].upper()
            altered=claims.match_receipt(native,PROVENANCE)
            self.assertEqual(original[table],altered[table])
            occurrence_table='designated_receiver_occurrences' if amount else 'zero_claim_occurrences'
            self.assertNotEqual(original[occurrence_table],altered[occurrence_table])

    def test_exact_uint256_and_separate_provenance_preserve_inputs(self):
        native = receipt((1 << 256) - 1)
        before = deepcopy(native)
        result = claims.match_receipt(native, PROVENANCE)
        self.assertEqual(native, before)
        self.assertEqual(len(result['links']), 1)
        row = result['links'][0]
        self.assertEqual(row['amount_raw'], str((1 << 256) - 1))
        self.assertTrue(row['direct_token_receipt_verified'])
        for field in ('beneficial_control_verified', 'position_allocation_verified',
                      'native_eth_delivery_verified', 'canonical_header_verified', 'complete_account_cash_flows'):
            self.assertFalse(row[field])
        changed = claims.match_receipt(native, {**PROVENANCE, 'source_ref': 'second/receipt.response'})
        self.assertEqual(changed['links'], result['links'])
        self.assertNotEqual(changed['occurrences'], result['occurrences'])
        import pyarrow.parquet as pq
        restored = pq.ParquetFile(io.BytesIO(parquet_bytes(result['links']))).read().to_pylist()
        self.assertEqual(restored[0]['amount_raw'], row['amount_raw'])

    def test_failed_wrong_chain_and_mismatched_native_identity_rejected(self):
        mutations = [lambda r: r.update(status='0x0'), lambda r: r.update(chainId='0x1'),
                     lambda r: r['logs'][0].update(blockHash='0x' + '33' * 32),
                     lambda r: r['logs'][0].update(transactionHash='0x' + '33' * 32),
                     lambda r: r['logs'][0].update(transactionIndex='0x3'),
                     lambda r: r['logs'][0].update(blockNumber='0x11'),
                     lambda r: r['logs'][0].update(removed=True),
                     lambda r: r['logs'].reverse()]
        for mutate in mutations:
            r = receipt(); mutate(r)
            with self.assertRaises(ValueError): claims.match_receipt(r, PROVENANCE)
        for chain in (1, True, 42161.0):
            with self.subTest(chain=chain), self.assertRaises(ValueError):
                claims.match_receipt(receipt(), PROVENANCE, chain_id=chain)

    def test_topic_name_account_and_event_abi_are_validated(self):
        for index, value in [(0, '0x' + '44' * 32), (1, '0x' + '55' * 32), (2, '0x' + '66' * 32)]:
            r = receipt(); r['logs'][1]['topics'][index] = value
            with self.assertRaises(ValueError): claims.match_receipt(r, PROVENANCE)
        r = receipt(); r['logs'][1]['address'] = '0x' + '99' * 20
        self.assertEqual(claims.match_receipt(r, PROVENANCE)['links'], [])

    def test_ambiguous_transfer_or_reused_transfer_never_proves_delivery(self):
        r = receipt(); extra = deepcopy(r['logs'][0]); extra['logIndex'] = '0x2'; r['logs'].insert(0, extra)
        result = claims.match_receipt(r, PROVENANCE)
        self.assertEqual(result['links'], [])
        self.assertEqual(result['unresolved'][0]['reason'], 'multiple_matching_transfer_logs')
        r = receipt(); extra = deepcopy(r['logs'][1]); extra['logIndex'] = '0x5'; r['logs'].append(extra)
        result = claims.match_receipt(r, PROVENANCE)
        self.assertEqual(result['links'], [])
        self.assertEqual([u['reason'] for u in result['unresolved']], ['transfer_matches_multiple_claim_events'] * 2)

    def test_routing_absence_zero_and_wrong_order_stay_unresolved(self):
        examples = []
        r = receipt(receiver='0x' + 'dd' * 20); examples.append((r, 'receiver_differs_from_account'))
        r = receipt(); r['logs'].pop(0); examples.append((r, 'matching_transfer_not_present_in_receipt'))
        examples.append((receipt(0), 'zero_claim_observation_not_positive_delivery'))
        r = receipt(); r['logs'][0]['logIndex'] = '0x5'; r['logs'].reverse()
        examples.append((r, 'transfer_not_before_claim_event'))
        for r, reason in examples:
            with self.subTest(reason=reason):
                result = claims.match_receipt(r, PROVENANCE)
                self.assertEqual(result['links'], [])
                self.assertEqual(result['unresolved'][0]['reason'], reason)

    def test_every_transfer_join_field_must_match_exactly(self):
        changes = [('address', '0x' + 'dd' * 20), ('data', '0x' + word(124).hex()),
                   ('sender_topic', '0x' + '00' * 12 + 'dd' * 20),
                   ('receiver_topic', '0x' + '00' * 12 + 'dd' * 20)]
        for field, value in changes:
            with self.subTest(field=field):
                r = receipt()
                if field.endswith('_topic'):
                    r['logs'][0]['topics'][1 if field == 'sender_topic' else 2] = value
                else:
                    r['logs'][0][field] = value
                result = claims.match_receipt(r, PROVENANCE)
                self.assertEqual(result['links'], [])
                self.assertEqual(result['unresolved'][0]['reason'], 'matching_transfer_not_present_in_receipt')

    @unittest.skipUnless((REFERENCE / 'evidence/029-claim-receipts.response').exists(), 'Retained receipt unavailable')
    def test_ten_retained_native_claims_match_and_custody_refund_is_not_classified(self):
        path = REFERENCE / 'evidence/029-claim-receipts.response'
        source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(source_sha, 'b94083133a4d6e996615e108742262683a8780dc8f9d72b8bcc6c7c0d599e1fd')
        native = json.loads(path.read_text())[0]['result']
        result = claims.match_receipt(native, {'source_ref': str(path), 'source_sha256': source_sha})
        self.assertEqual(result['funding_claim_events'], 10)
        self.assertEqual(len(result['links']), 10)
        self.assertEqual(result['unresolved'], [])
        self.assertEqual([(x['transfer_log_index'], x['claim_log_index']) for x in result['links']],
                         [(i, i+1) for i in range(0, 20, 2)])
        path = REFERENCE / 'evidence/054-cohort-receipts-20.response'
        body = path.read_bytes(); source_sha = hashlib.sha256(body).hexdigest()
        self.assertEqual(source_sha, '4d6a8a79905ededf6ecd3e0460ba619e3bff6d49af50903237ac2c3c984e7aef')
        native = json.loads(body)[3]['result']
        self.assertEqual(native['transactionHash'], '0x575d13e4eddda90a86212c9c57d2434aaba74f66c3cf64335f8f57cc34fb3456')
        result = claims.match_receipt(native, {'source_ref': str(path), 'source_sha256': source_sha})
        self.assertEqual(result['links'], [])
        self.assertEqual(result['funding_claim_events'], 0)


if __name__ == '__main__': unittest.main()
