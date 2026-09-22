"""Exact native block tasks and crash-safe discovery of their dependencies."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as collector
from gmx_local_store import Store


class LogBoundsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        (self.root / 'config.json').write_text(json.dumps({'data_root': str(self.root), 'minimum_free_bytes': 0,
            'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 100_000_000}))
        self.store = Store(self.root, offline=True)
        self.task = {'id': 'exact-v1-block', 'entity': 'vaultLogs', 'protocol': 'v1',
            'dialect': 'rpc_logs', 'table': 'v1_vault_events', 'service': 'rpc',
            'url': 'https://example.invalid', 'address': '0x489ee077994b6658eafa855c308275ead8097c4a',
            'from_block': 100, 'to_block_exclusive': 101, 'start': None, 'end': None,
            'initial_block_span': 1000}

    def tearDown(self):
        self.directory.cleanup()

    def test_exact_block_does_not_query_time_bound_or_advance_after_failed_dependency(self):
        raw = 'raw/fixture.jsonl.gz'
        self.store.write_bytes(raw, b'fixture', immutable=True)
        requests = []
        def rpc(store, task, method, params):
            requests.append(params[0]); return [], raw
        with patch.object(collector, 'first_block_at', side_effect=AssertionError('Unexpected boundary request')), \
                patch.object(collector, 'rpc', side_effect=rpc), \
                patch('gmx_local_v1.related_tasks', create=True, return_value=[{'id': 'child'}]):
            with self.assertRaisesRegex(RuntimeError, 'Journal unavailable'):
                collector.run_logs(self.store, self.task,
                    lambda child: (_ for _ in ()).throw(RuntimeError('Journal unavailable')))
            self.assertEqual(self.store.checkpoint(self.task)['next_block'], 100)
            self.assertEqual(self.store.checkpoint(self.task)['pages'], [])
            queued = []
            cp, count = collector.run_logs(self.store, self.task, queued.append)
        self.assertEqual(queued, [{'id': 'child'}])
        self.assertEqual(cp['next_block'], 101)
        self.assertEqual(cp['status'], 'complete')
        self.assertEqual(count, 1)
        self.assertEqual(requests[0]['fromBlock'], '0x64')
        self.assertEqual(requests[0]['toBlock'], '0x64')

    def test_invalid_explicit_bounds_are_rejected_before_rpc(self):
        for start, end in [(100,100), (100,99), (-1,100), (True,100), (100,'101')]:
            task = {**self.task, 'id': f'invalid-{start}-{end}', 'from_block': start,
                    'to_block_exclusive': end}
            with patch.object(collector, 'rpc', side_effect=AssertionError('Unexpected network')):
                with self.assertRaises(ValueError):
                    collector.run_logs(self.store, task, lambda child: None)


if __name__ == '__main__':
    unittest.main()
