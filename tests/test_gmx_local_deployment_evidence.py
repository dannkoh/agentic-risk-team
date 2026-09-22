"""Real pinned registry records; all native transaction/receipt fixtures are synthetic.

Synthetic native responses exercise corroboration rules only. They are not
claimed to be fetched chain evidence or written into the acquired dataset.
"""
from copy import deepcopy
import base64
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_deployment_evidence as deployment
import gmx_local_transactions as transactions


class DeploymentEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = deployment.source_bundle()

    def synthetic_native(self):
        rows = {'transaction': [], 'receipt': []}
        provenance = {'transaction': {}, 'receipt': {}}
        for index, candidate in enumerate(self.registry['native_crosscheck_candidates']):
            tx = candidate['transaction_hash']
            # These headers, gas values and signatures are deliberately synthetic.
            shared = {'blockHash': '0x' + f'{index+1:02x}'*32,
                'blockNumber': hex(candidate['expected_block_number']),
                'transactionIndex': hex(candidate['expected_transaction_index']),
                'from': candidate['expected_deployer'], 'to': None}
            rows['transaction'].append({**shared, 'hash': tx, 'input': candidate['expected_creation_input'],
                'chainId': hex(42161), 'gas': '0xffffff', 'nonce': hex(index), 'value': '0x0'})
            rows['receipt'].append({**shared, 'transactionHash': tx, 'status': '0x1',
                'contractAddress': candidate['expected_receipt_contract_address'],
                'gasUsed': '0x1', 'cumulativeGasUsed': '0x1', 'logs': []})
            for kind in deployment.KINDS:
                provenance[kind][tx] = {'source_ref': 'synthetic-test-only/' + kind + '.json.gz',
                    'source_sha256': 'aa'*32, 'request_authenticated': True, 'fixture_origin': 'synthetic'}
        return rows, provenance

    def test_real_pinned_registry_constructor_router_and_four_tickets(self):
        records = self.registry['records']
        self.assertEqual(len(records), 3)
        self.assertTrue(all(row['runtime_match'] == 'exact_match' for row in records))
        unknown = next(row for row in records if row['address'].startswith('0x11d'))
        self.assertIsNone(unknown['constructor_position_router'])
        self.assertIsNone(unknown['creation_match'])
        candidates = self.registry['native_crosscheck_candidates']
        self.assertEqual({row['expected_block_number'] for row in candidates}, {8391919, 21031308})
        self.assertEqual({row['expected_constructor_position_router'] for row in candidates},
                         {'0x3d6ba331e3d9702c5e8a8d254e5d8a285f223aba'})
        tickets = deployment.tickets()
        self.assertEqual(len(tickets), 4)
        self.assertEqual(len({item['id'] for item in tickets}), 4)
        tasks = transactions.tasks({'chain_id': 42161}, tickets)
        self.assertEqual(len(tasks), 2)
        self.assertTrue(all(len(task['transaction_hashes']) == 2 for task in tasks))

    def test_synthetic_success_preserves_provenance_and_does_not_prove_history(self):
        rows, provenance = self.synthetic_native()
        result = deployment.corroborate(rows, provenance)
        self.assertEqual(result['status'], 'targeted_creation_pairs_corroborated')
        self.assertEqual(result['summary']['corroborated_pairs'], 2)
        self.assertFalse(result['canonical_header_verified'])
        self.assertFalse(result['native_runtime_verified'])
        self.assertFalse(result['full_historical_binding_verified'])
        self.assertFalse(result['cash_delivery_verified'])
        for row in result['records']:
            self.assertTrue(row['native_creation_evidence_corroborated'])
            self.assertEqual(row['source_provenance_by_kind']['receipt'], provenance['receipt'][row['transaction_hash']])
        normalized = {kind: [{'source_raw_json': json.dumps(row)} for row in members] for kind, members in rows.items()}
        self.assertEqual(deployment.corroborate(normalized, provenance), result)

    def test_wrong_creation_input_contract_block_deployer_status_and_order(self):
        mutations = [('transaction', 'input', '0x00'), ('receipt', 'contractAddress', '0x'+'ff'*20),
            ('transaction', 'blockNumber', '0x1'), ('receipt', 'transactionIndex', '0x1'),
            ('transaction', 'from', '0x'+'ee'*20), ('receipt', 'status', '0x0'),
            ('receipt', 'blockHash', '0x'+'dd'*32), ('receipt', 'to', '0x'+'cc'*20)]
        for kind, key, value in mutations:
            with self.subTest(kind=kind, key=key):
                rows, provenance = self.synthetic_native()
                rows[kind][0][key] = value
                result = deployment.corroborate(rows, provenance)
                self.assertEqual(result['summary']['corroborated_pairs'], 1)
                self.assertEqual(result['summary']['conflicting_pairs'], 1)
                conflict = next(row for row in result['records'] if row['conflicts'])
                self.assertFalse(conflict['native_creation_evidence_corroborated'])
                self.assertTrue(conflict['observed_native_result_sha256_by_kind'][kind])

    def test_missing_pending_unmatched_duplicate_and_provenance_are_explicit(self):
        rows, provenance = self.synthetic_native()
        rows['receipt'] = []
        result = deployment.corroborate(rows, provenance)
        self.assertEqual(result['summary']['missing_pairs'], 2)
        self.assertEqual(result['summary']['corroborated_pairs'], 0)
        rows, provenance = self.synthetic_native()
        rows['receipt'][0]['transactionHash'] = '0x'+'ff'*32
        rows['transaction'].append(None)
        result = deployment.corroborate(rows, provenance)
        self.assertEqual(result['summary']['unmatched_native_rows'], 1)
        self.assertEqual(result['summary']['invalid_native_rows'], 1)
        rows, provenance = self.synthetic_native()
        rows['transaction'].append(deepcopy(rows['transaction'][0]))
        result = deployment.corroborate(rows, provenance)
        self.assertEqual(result['summary']['conflicting_pairs'], 1)
        rows, provenance = self.synthetic_native()
        provenance['receipt'].clear()
        self.assertEqual(deployment.corroborate(rows, provenance)['summary']['corroborated_pairs'], 0)
        rows, provenance = self.synthetic_native()
        del rows['transaction'][0]['to']
        self.assertEqual(deployment.corroborate(rows, provenance)['summary']['conflicting_pairs'], 1)

    def test_tampered_bundle_and_embedded_checksums_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'bundle.gz'
            path.write_bytes(b'invalid')
            with patch.object(deployment, 'BUNDLE_PATH', path):
                with self.assertRaisesRegex(ValueError, 'checksum'): deployment.source_bundle()
            package = json.loads(gzip.decompress(deployment.BUNDLE_PATH.read_bytes()))
            package['files'][0]['sha256'] = '00'*32
            body = gzip.compress(json.dumps(package).encode())
            path.write_bytes(body)
            with patch.object(deployment, 'BUNDLE_PATH', path), patch.object(deployment, 'BUNDLE_SHA256', deployment._sha(body)):
                with self.assertRaisesRegex(ValueError, 'checksum'): deployment.source_bundle()

    def test_rehashed_wrong_chain_lookup_still_fails_request_association(self):
        package = json.loads(gzip.decompress(deployment.BUNDLE_PATH.read_bytes()))
        item = next(row for row in package['files'] if row['name'].endswith('.metadata.json'))
        metadata = json.loads(base64.b64decode(item['content_base64']))
        metadata['request']['url'] = metadata['request']['url'].replace('/42161/', '/1/')
        metadata['request_sha256'] = deployment._sha(deployment._json(metadata['request']).encode())
        raw = json.dumps(metadata).encode()
        item['content_base64'] = base64.b64encode(raw).decode()
        item['sha256'] = deployment._sha(raw)
        body = gzip.compress(json.dumps(package).encode())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'bundle.gz'
            path.write_bytes(body)
            with patch.object(deployment, 'BUNDLE_PATH', path), patch.object(deployment, 'BUNDLE_SHA256', deployment._sha(body)):
                with self.assertRaisesRegex(ValueError, 'association'): deployment.source_bundle()


if __name__ == '__main__':
    unittest.main()
