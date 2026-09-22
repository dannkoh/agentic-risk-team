"""Config boolean correction preserves legacy raw-to-Parquet replay."""
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local as driver
import gmx_local_rules as rules
from gmx_local_store import Store
from test_gmx_local_log_fallback_driver import Response


class ConfigVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'config.json').write_text(json.dumps({
            'data_root': str(self.root), 'chain_id': 42161,
            'minimum_free_bytes': 0, 'reserve_disk_fraction': 0,
            'maximum_dataset_bytes': 1024**3,
            'initial_requests_per_second_per_service': 1000}))
        self.store = Store(self.root)
        fixture = Path(__file__).resolve().parents[1] / 'scripts/data/gmx_local_config_bool_fixture.json.gz'
        self.log = json.loads(gzip.decompress(fixture.read_bytes()))['log']
        block = int(self.log['blockNumber'], 16)
        self.task = {'id': 'retained-config-boolean', 'protocol': 'v2', 'source_module': 'gmx_local_rules',
            'entity': 'configWrites', 'table': 'risk_parameters', 'dialect': 'rpc_logs',
            'service': 'arbitrum-public-rpc', 'url': rules.RPC_URL, 'address': rules.EMITTER,
            'topics': [None, list(rules.EVENT_TOPICS.values())], 'start': 0, 'end': 2000000000,
            'from_block': block, 'to_block_exclusive': block+1, 'initial_block_span': 1,
            'maximum_block_span': 1, 'time_field': None}

    def acquire(self):
        with self.store.lock(), patch('urllib.request.urlopen', return_value=Response([self.log])):
            return driver.run_logs(self.store, self.task, lambda _: None)[0]

    def verify_offline(self):
        restarted = Store(self.root, offline=True)
        with restarted.lock(), patch('urllib.request.urlopen', side_effect=AssertionError('Offline network')):
            return driver.verify(restarted, [self.task])

    def typed_value(self, cp):
        import pyarrow.parquet as pq
        return pq.ParquetFile(self.root / cp['pages'][0]['parquet_parts'][0]['path']).read(
            columns=['value_bool', 'value_raw']).to_pylist()[0]

    def test_new_page_preserves_native_boolean_and_replays_after_restart(self):
        cp = self.acquire()
        self.assertEqual(cp['pages'][0]['normalization_version'], 2)
        self.assertEqual(self.typed_value(cp), {'value_bool': True, 'value_raw': 'true'})
        self.assertEqual(self.verify_offline()['rows'], 1)

    def test_page_without_version_replays_original_null_column_byte_for_byte(self):
        with patch.object(rules, 'NORMALIZATION_VERSION', 1):
            cp = self.acquire()
        cp['pages'][0].pop('normalization_version')
        with self.store.lock():
            self.store.save_checkpoint(self.task, cp)
        original = {p: p.read_bytes() for folder in ('raw', 'tables')
                    for p in (self.root / folder).rglob('*') if p.is_file()}
        self.assertEqual(self.typed_value(cp), {'value_bool': None, 'value_raw': 'true'})
        self.assertEqual(self.verify_offline()['rows'], 1)
        self.assertEqual(original, {p: p.read_bytes() for p in original})
        cp['pages'][0]['normalization_version'] = 2
        with self.store.lock():
            self.store.save_checkpoint(self.task, cp)
        with self.assertRaisesRegex(AssertionError, 'Parquet rebuild differs'):
            self.verify_offline()

    def test_legacy_orphan_part_survives_corrected_offline_retry_after_crash(self):
        """A persisted v1 part without its checkpoint must not block a v2 retry."""
        original_write = self.store.write_bytes

        def crash_after_part(relative, body, **kwargs):
            result = original_write(relative, body, **kwargs)
            if str(relative).startswith('tables/acquisition/'):
                raise RuntimeError('Crash after legacy part persistence')
            return result

        with patch.object(rules, 'NORMALIZATION_VERSION', 1), \
                patch.object(self.store, 'write_bytes', side_effect=crash_after_part):
            with self.assertRaisesRegex(RuntimeError, 'Crash after legacy part persistence'):
                self.acquire()
        self.assertEqual(self.store.checkpoint(self.task)['pages'], [])
        original = {p: p.read_bytes() for folder in ('raw', 'tables')
                    for p in (self.root / folder).rglob('*') if p.is_file()}
        old_parts = {p for p in original if p.suffix == '.parquet'}
        self.assertEqual(len(old_parts), 1)
        self.store = Store(self.root, offline=True)
        with self.store.lock(), patch('urllib.request.urlopen', side_effect=AssertionError('Offline network')):
            cp = driver.run_logs(self.store, self.task, lambda _: None)[0]
        self.assertEqual(len(cp['pages']), 1)
        self.assertEqual(cp['pages'][0]['normalization_version'], 2)
        self.assertEqual(self.typed_value(cp), {'value_bool': True, 'value_raw': 'true'})
        self.assertEqual(original, {p: p.read_bytes() for p in original})
        new_parts = {self.root / p['path'] for p in cp['pages'][0]['parquet_parts']}
        self.assertFalse(old_parts & new_parts)
        self.assertEqual(len(list((self.root / 'raw').rglob('*.jsonl.gz'))), 1)
        self.assertEqual(self.verify_offline()['rows'], 1)

    def test_explicit_null_page_version_is_not_current_or_absent_version(self):
        cp = self.acquire()
        cp['pages'][0]['normalization_version'] = None
        with self.store.lock():
            self.store.save_checkpoint(self.task, cp)
        with self.assertRaisesRegex(ValueError, 'Unsupported Config normalization version'):
            self.verify_offline()

    def test_empty_page_rejects_unknown_version_and_boolean_metadata(self):
        with self.store.lock(), patch('urllib.request.urlopen', return_value=Response([])):
            cp = driver.run_logs(self.store, self.task, lambda _: None)[0]
        self.assertEqual(cp['pages'][0]['rows'], 0)
        self.assertEqual(self.verify_offline()['rows'], 0)
        for version in (999, True):
            with self.subTest(normalization_version=version):
                cp['pages'][0]['normalization_version'] = version
                with self.store.lock():
                    self.store.save_checkpoint(self.task, cp)
                with self.assertRaisesRegex(ValueError, 'Unsupported Config normalization version'):
                    self.verify_offline()


if __name__ == '__main__':
    unittest.main()
