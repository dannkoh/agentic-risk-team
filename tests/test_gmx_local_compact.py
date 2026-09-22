"""Offline compaction preserves source values, provenance and old publication."""
import fcntl
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_compact as compact
from gmx_local_store import Store


class Compaction(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'checkpoints/chunks').mkdir(parents=True)
        (self.root / 'config.json').write_text(json.dumps({'data_root': str(self.root),
            'minimum_free_bytes': 0, 'reserve_disk_fraction': 0, 'maximum_dataset_bytes': 1024**4,
            'duckdb_prepare_max_temp_bytes': 1024**2}))
        self.tasks = []
        blocked = patch.object(socket.socket, 'connect', side_effect=AssertionError('No network allowed'))
        blocked.start()
        self.addCleanup(blocked.stop)

    def add(self, name, table, *, entity='positionChanges', address=''):
        task = {'id': name, 'protocol': 'v2', 'entity': entity,
                'url': 'https://source.example/graphql', 'address': address, 'dialect': 'squid'}
        self.tasks.append(task)
        relative = 'tables/acquisition/source/' + name + '.parquet'
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, path, compression='zstd')
        raw = 'raw/' + name + '.jsonl.gz'
        (self.root / raw).parent.mkdir(exist_ok=True)
        (self.root / raw).write_bytes(b'retained raw ' + name.encode())
        part = {'path': relative, 'sha256': compact.file_hash(path), 'rows': table.num_rows}
        page = {'parquet_parts': [part], 'parquet_ref': relative, 'parquet_sha256': part['sha256'],
                'rows': table.num_rows, 'raw_ref': raw, 'raw_sha256': compact.file_hash(self.root / raw)}
        (self.root / ('checkpoints/chunks/' + compact.digest(name.encode()) + '.json')).write_text(json.dumps({'status': 'complete', 'pages': [page]}))
        (self.root / 'checkpoints/inventory.json').write_text(json.dumps(self.tasks))
        return relative

    def rows(self, table, kind):
        return [row for part in table[kind] for row in pq.ParquetFile(self.root / part['path']).read().to_pylist()]

    def test_heterogeneous_null_uint_and_conflicting_versions_are_retained(self):
        huge = str(2**256 - 1)
        first = pa.table({'source_id': ['squid:42161:v2:positionChanges:x'], 'size': [huge],
                          'optional': pa.array([None], type=pa.null()), 'mixed': pa.array([2**63 + 3], type=pa.uint64()),
                          'nested': pa.array([['a', 'b']], type=pa.list_(pa.string())),
                          'source_ref': ['raw/a.jsonl.gz'], 'row_index': [0]})
        second = pa.table({'source_id': ['squid:42161:v2:positionChanges:x'] * 2,
                           'size': [huge, '7'], 'optional': [None, None],
                           'mixed': [str(2**63 + 3)] * 2, 'nested': ['["a","b"]'] * 2,
                           'new_null': pa.array([None, None], type=pa.null()),
                           'source_ref': ['raw/b.jsonl.gz'] * 2, 'row_index': [0, 1]})
        originals = [self.add('a', first), self.add('b', second)]
        before = {p: compact.file_hash(self.root / p) for p in originals}
        result = compact.compact(self.root)
        table, = result['tables']
        self.assertEqual(table['input_files'], 2)  # legacy and parts references aren't summed twice
        self.assertEqual((result['input_rows'], result['unique_source_identities'], result['source_value_versions']), (3, 1, 2))
        self.assertEqual(table['identities_with_conflicting_versions'], 1)
        records = self.rows(table, 'records')
        self.assertEqual({r['size'] for r in records}, {huge, '7'})
        self.assertTrue(all(r['mixed'] == str(2**63 + 3) and r['optional'] is None and r['new_null'] is None for r in records))
        self.assertTrue(all(r['analysis_source_value_variant_count'] == 2 for r in records))
        self.assertEqual(sorted(r['analysis_occurrence_count'] for r in records), [1, 2])
        provenance = self.rows(table, 'provenance')
        self.assertEqual(len(provenance), 3)
        self.assertEqual({r['analysis_raw_ref'] for r in provenance}, {'raw/a.jsonl.gz', 'raw/b.jsonl.gz'})
        self.assertTrue(all(len(r['analysis_raw_sha256']) == 64 for r in provenance))
        self.assertEqual(before, {p: compact.file_hash(self.root / p) for p in originals})
        self.assertEqual(result, compact.compact(self.root))

    def test_source_endpoint_contract_and_entity_qualify_identity(self):
        row = pa.table({'source_id': ['same'], 'amount': [str(2**255)]})
        self.add('a', row, address='0xcontracta')
        self.add('b', row, address='0xcontractb')
        self.add('c', row, entity='tradeActions')
        result = compact.compact(self.root)
        self.assertEqual(result['unique_source_identities'], 3)
        self.assertEqual(result['source_value_versions'], 3)

    def test_failed_publication_preserves_old_pointer_and_resumes_verified_generation(self):
        self.add('a', pa.table({'source_id': ['a'], 'amount': ['1']}))
        initial = compact.compact(self.root)
        original_pointer = (self.root / compact.POINTER).read_bytes()
        self.add('b', pa.table({'source_id': ['b'], 'amount': ['2']}))
        store = Store(self.root, offline=True)
        save = store.save
        def fail_pointer(path, value):
            if path == compact.POINTER:
                raise RuntimeError('Simulated failure before pointer publication')
            return save(path, value)
        with patch.object(store, 'save', side_effect=fail_pointer):
            with self.assertRaisesRegex(RuntimeError, 'Simulated failure'):
                compact.compact(self.root, store=store)
        self.assertEqual(original_pointer, (self.root / compact.POINTER).read_bytes())
        parts_before = {str(p): compact.file_hash(p) for p in (self.root / 'analysis').rglob('*.parquet')}
        final = compact.compact(self.root)
        self.assertNotEqual(initial['generation'], final['generation'])
        self.assertEqual(final['input_rows'], 2)
        self.assertEqual(parts_before, {str(p): compact.file_hash(p) for p in (self.root / 'analysis').rglob('*.parquet')})

    def test_mid_table_failure_resumes_without_overwriting_original_pages(self):
        self.add('a', pa.table({'source_id': ['a'], 'amount': ['1']}))
        store = Store(self.root, offline=True)
        original = store.write_bytes
        failed = False
        def write(path, body, **kwargs):
            nonlocal failed
            if '/provenance/' in path and not failed:
                failed = True
                raise RuntimeError('Interrupted provenance output')
            return original(path, body, **kwargs)
        with patch.object(store, 'write_bytes', side_effect=write):
            with self.assertRaisesRegex(RuntimeError, 'Interrupted provenance'):
                compact.compact(self.root, store=store)
        self.assertFalse((self.root / compact.POINTER).exists())
        self.assertEqual(compact.compact(self.root)['input_rows'], 1)

    def test_hash_mismatch_and_active_writer_reject_before_publication(self):
        relative = self.add('a', pa.table({'source_id': ['a']}))
        with (self.root / '.collector.lock').open('a+') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(RuntimeError, 'destination lock is held'):
                compact.compact(self.root)
        with (self.root / relative).open('ab') as stream:
            stream.write(b'bad')
        with self.assertRaisesRegex(ValueError, 'Parquet hash mismatch'):
            compact.compact(self.root)
        self.assertFalse((self.root / compact.POINTER).exists())


if __name__ == '__main__':
    unittest.main()
