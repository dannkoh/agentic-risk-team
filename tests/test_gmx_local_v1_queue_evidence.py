import copy
import gzip
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
WORK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(WORK))
import gmx_local_v1_queue_evidence as q
try:
    import v1_queue_probe_2032 as runner
except ModuleNotFoundError as exc:
    if exc.name != 'v1_queue_probe_2032':
        raise
    runner = None
from gmx_local_store import Deferred, canonical

SOURCE = WORK / 'v1-queue-recovery-2032'
PROOF = {'request_authenticated': True, 'source_ref': 'synthetic/raw.gz', 'source_sha256': 'a' * 64}


def encoded(*values):
    return '0x' + ''.join(format(value, '064x') for value in values)


def synthetic_plan():
    """Synthetic native state only; never presented as acquired evidence."""
    parent = '0x' + '1' * 64
    definitions = [('parent_header', 'parent_header'), ('router_runtime', 'runtime'),
        ('wrapper_runtime', 'runtime'), ('queue_bounds', 'call'), ('wrapper_router', 'call'),
        ('price_event_callback', 'call'), ('call_unknown_hash_control', 'unknown_hash_control'),
        ('code_unknown_hash_control', 'unknown_hash_control')]
    items, replies = [], {}
    for name, kind in definitions:
        method = 'eth_getBlockByHash' if kind == 'parent_header' else 'eth_getCode' if kind == 'runtime' or name.startswith('code_') else 'eth_call'
        item = {'id': name, 'name': name, 'kind': kind, 'service': q.SERVICE, 'url': q.RPC_URL,
            'payload': {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': [name]},
            'maximum_response_bytes': 1048576}
        if kind == 'parent_header':
            item.update(expected_hash=parent, expected_number=10, maximum_timestamp=100)
            value = {'hash': parent, 'number': '0xa', 'timestamp': '0x64'}
        elif kind == 'runtime':
            item.update(expected_runtime_sha256=q.sha(bytes.fromhex('6000')), expected_runtime_bytes=2)
            value = '0x6000'
        elif kind == 'call':
            types = ['uint256'] * 4 if name == 'queue_bounds' else ['address']
            item['abi'] = {'outputs': [{'type': typ, 'name': ''} for typ in types]}
            value = encoded(5, 6, 0, 0) if name == 'queue_bounds' else encoded(int(q.ROUTER, 16)) if name == 'wrapper_router' else encoded(0)
        else:
            value = None
        replies[name] = {'jsonrpc': '2.0', 'id': 1, **({'error': {'code': -32000, 'message': 'header not found'}} if kind == 'unknown_hash_control' else {'result': value})}
        items.append(item)
    return {'items': items, 'anchor': {'parent_block_hash': parent},
        'source_evidence': {'router': {'abi': {'increasePositionRequestKeys(uint256)':
            {'selector': '0x04225954', 'outputs': [{'name': '', 'type': 'bytes32'}]}}}}}, replies


class NativeCapabilityTests(unittest.TestCase):
    def test_exact_uint256_shape_and_canonical_scalar_types(self):
        self.assertEqual(q.decode_outputs([{'name': 'value', 'type': 'uint256'}], encoded(2**256 - 1))['value'], str(2**256 - 1))
        for value in ('0x', encoded(1, 2)):
            with self.assertRaises(ValueError): q.decode_outputs([{'type': 'uint256'}], value)
        with self.assertRaises(ValueError): q.decode_outputs([{'type': 'bool'}], encoded(2))
        with self.assertRaises(ValueError): q.decode_outputs([{'type': 'address'}], encoded(2**160))

    def test_unknown_hash_control_requires_specific_error_and_never_cache_success(self):
        plan, responses = synthetic_plan(); item = plan['items'][-1]
        row = q.validate_response(item, item['payload'], responses[item['name']], PROOF)
        self.assertFalse(row['cache_success'])
        for reply in [{'result': '0x'}, {'result': None}, {'error': {'code': -32602, 'message': 'invalid argument'}},
                      {'error': {'code': -32000, 'message': 'log query timed out'}}, {'error': {'code': 429, 'message': 'rate limited'}}]:
            with self.assertRaises(ValueError):
                q.validate_response(item, item['payload'], {'jsonrpc': '2.0', 'id': 1, **reply}, PROOF)

    def test_runtime_and_request_identity_mismatches_rejected(self):
        plan, responses = synthetic_plan(); item = plan['items'][1]
        for reply in [{'jsonrpc': '2.0', 'id': 2, 'result': '0x6000'},
                      {'jsonrpc': '2.0', 'id': 1, 'result': '0x6001'},
                      {'jsonrpc': '2.0', 'id': 1, 'result': None}]:
            with self.assertRaises(ValueError): q.validate_response(item, item['payload'], reply, PROOF)
        with self.assertRaises(ValueError): q.validate_response(item, {}, responses[item['name']], PROOF)

    def test_all_eight_required_before_conditional_slot_and_no_link(self):
        plan, responses = synthetic_plan()
        rows = [q.validate_response(item, item['payload'], responses[item['name']], PROOF) for item in plan['items']]
        self.assertIsNone(q.conditional_slot_item(plan, rows[:-1]))
        self.assertTrue(q.coverage(plan, rows)['single_slot_fast_path_candidate'])
        self.assertEqual(q.coverage(plan, rows)['linked_request_keys'], 0)
        slot = q.conditional_slot_item(plan, rows)
        self.assertEqual(slot['payload']['params'][0]['data'], '0x04225954' + format(5, '064x'))
        changed = copy.deepcopy(rows); changed[3]['decoded']['increase_start'] = '4'
        self.assertIsNone(q.conditional_slot_item(plan, changed))
        changed[3] = q.validate_response(plan['items'][3], plan['items'][3]['payload'],
            {'jsonrpc': '2.0', 'id': 1, 'result': encoded(7, 6, 0, 0)}, PROOF)
        self.assertEqual(changed[3]['queue_starts_beyond_lengths'], ['increase'])
        self.assertIsNone(q.conditional_slot_item(plan, changed))


@unittest.skipUnless((SOURCE / 'router-sourcify.response.json.gz').exists()
    and Path('/Users/daniel/Datasets/gmx-arbitrum/reports/v1-queue-receipt-membership-1931.json').exists(),
    'External pinned workspace source/native-anchor fixtures unavailable')
class PinnedSourceTests(unittest.TestCase):
    def test_real_registry_and_eight_item_plan(self):
        root = Path('/Users/daniel/Datasets/gmx-arbitrum')
        anchor = q.load_anchor(root)
        plan = q.initial_plan(SOURCE, anchor)
        self.assertEqual(len(plan['items']), 8)
        self.assertEqual(anchor['target_l1_block_number'], 14441392)
        self.assertEqual(anchor['parent_block_number'], 8395951)
        self.assertEqual(plan['source_evidence']['router']['runtime_sha256'], 'dc7f86bb9944ffd0b0840be816a487fc4cec69fbb9bce587f5681d461faa25b0')
        bounds = next(row for row in plan['items'] if row['name'] == 'queue_bounds')
        self.assertEqual(len(bounds['abi']['outputs']), 4)
        self.assertEqual(bounds['payload']['params'][0]['data'], '0xf2cea6a5')
        self.assertFalse(plan['native_state_verified'])

    def test_tampered_original_source_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            for name in ('router-sourcify.request.json', 'router-sourcify.response.json.gz'):
                shutil.copyfile(SOURCE / name, dst / name)
            (dst / 'router-sourcify.response.json.gz').write_bytes(b'changed')
            with self.assertRaises(ValueError): q.source_evidence(dst)


@unittest.skipUnless(runner is not None, 'Optional workspace rollout helper unavailable')
class ProbeBoundTests(unittest.TestCase):
    def exercise(self, *, cooldown=False, failure_at=None):
        plan, responses = synthetic_plan()
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        class Store:
            def __init__(self):
                self.root = root; self.config = {'maximum_request_attempts': 4}
                self.service_retry_at = {q.SERVICE: time.time() + 100} if cooldown else {}
                self.calls = []
            def write_bytes(self, ref, body, immutable=False):
                path = self.root / ref; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(body)
            def save(self, ref, value): self.write_bytes(ref, canonical(value).encode())
            def request(self, task, payload):
                self.assert_one_attempt = self.config['maximum_request_attempts'] == 1
                self.calls.append(task['name']); reply = responses[task['name']]
                status = 429 if len(self.calls) == failure_at else 200
                success = status == 200 and 'error' not in reply
                fingerprint = q.sha(canonical({'url': task['url'], 'method': 'POST', 'payload': payload}).encode())
                ref = 'raw/' + str(len(self.calls)) + '.gz'
                body = canonical(reply); env = {'request': payload, 'request_fingerprint': fingerprint,
                    'url': task['url'], 'service': task['service'], 'method': 'POST', 'truncated': False,
                    'body': body, 'body_sha256': q.sha(body.encode()), 'response_bytes': len(body), 'status': status, 'success': success}
                raw = gzip.compress(canonical(env).encode()); self.write_bytes(ref, raw)
                record = {'event': 'finished', 'request_fingerprint': fingerprint, 'status': status,
                    'success': success, 'raw_ref': ref, 'raw_sha256': q.sha(raw)}
                ledger = self.root / 'manifests/requests.jsonl'; ledger.parent.mkdir(parents=True, exist_ok=True)
                with ledger.open('ab') as stream: stream.write(canonical(record).encode() + b'\n')
                if not success: raise Deferred('HTTP 429' if status == 429 else 'header not found')
                return reply, ref
        store = Store()
        with patch.object(runner.queue, 'initial_plan', return_value=plan), patch.object(runner.queue, 'load_anchor', return_value={}), patch.object(runner, 'SOURCE', root / 'empty-source'):
            result = runner.probe(store)
        self.assertEqual(store.config, {'maximum_request_attempts': 4})
        self.assertEqual(result['acquisition_pages_written'], 0)
        return store, result

    def test_expected_negative_failures_retained_with_eight_attempt_cap(self):
        store, result = self.exercise()
        self.assertEqual(len(store.calls), 8); self.assertEqual(result['network_attempts'], 8)
        self.assertTrue(result['coverage']['single_slot_fast_path_candidate'])
        self.assertFalse(result['conditional_slot_requested'])
        self.assertTrue(store.assert_one_attempt)
        self.assertEqual(sum(row.get('expected_error_evidence', False) for row in result['checks']), 2)

    def test_shared_cooldown_and_429_stop_without_fallback(self):
        store, result = self.exercise(cooldown=True); self.assertEqual(store.calls, [])
        self.assertEqual(result['status'], 'deferred_shared_service_cooldown')
        store, result = self.exercise(failure_at=2); self.assertEqual(len(store.calls), 2)
        self.assertEqual(result['status'], 'stopped_on_429_no_alternate_route_attempted')


if __name__ == '__main__': unittest.main()
