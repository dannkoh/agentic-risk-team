#!/usr/bin/env python3
"""Offline analysis copies of committed acquisition pages; originals stay intact.

Call compact(root) with the collector stopped, or compact(root, store=store)
inside the caller's existing destination lock. No network or acquisition journal
writes occur. A manifest pointer is published only after every output verifies.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
import fcntl
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit, urlunsplit

from gmx_local_acquired_prepare import spill_cap_bytes
from gmx_local_report import read_journal
from gmx_local_store import Store, disk_usage

POINTER = 'manifests/analysis-compaction.json'
PROVENANCE = {'source_ref', 'source_reference', 'source_task_id', 'source_url',
              'source_query_url', 'row_index', 'source_row_index', 'extraction_scope',
              'source_scope', 'source_snapshot_timestamp_seconds'}
PREFIX = 'analysis_'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def digest(body):
    return hashlib.sha256(body).hexdigest()


def file_hash(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def lit(value):
    return "'" + str(value).replace("'", "''") + "'"


def ident(value):
    return '"' + value.replace('"', '""') + '"'


def inside(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path.is_symlink():
        raise ValueError('Source/output path escapes destination: ' + str(relative))
    return path


def namespace(task):
    url = urlsplit(task.get('url', ''))
    endpoint = urlunsplit((url.scheme, url.netloc, url.path, '', ''))
    # Native chain identities survive provider changes; the contract is required
    # in their namespace. Indexed IDs are qualified by their source endpoint.
    if task.get('dialect', '').startswith('rpc_'):
        endpoint = ''
    return canonical([task.get('chain_id', 42161), task['protocol'], task['entity'],
                      endpoint, canonical(sorted(str(a).lower() for a in task['address'])) if isinstance(task.get('address'), list) else str(task.get('address', '')).lower(), task.get('source_family', '')])


def snapshot(root):
    """Pin only committed parts, not uncommitted files found by directory glob."""
    inventory = root / 'checkpoints/inventory.json'
    tasks = json.loads(inventory.read_text()) if inventory.exists() else []
    related, incomplete = read_journal(root / 'manifests/related-tasks.jsonl')
    if incomplete:
        raise RuntimeError('Incomplete related-task journal; recover collector before compaction')
    tasks = {row['id']: row for row in tasks + related}
    files, raw_files = {}, {}
    for task_id, task in sorted(tasks.items()):
        checkpoint = root / ('checkpoints/chunks/' + digest(task_id.encode()) + '.json')
        cp = json.loads(checkpoint.read_text()) if checkpoint.exists() else {}
        for page in cp.get('pages', []):
            parts = page.get('parquet_parts') or ([{'path': page['parquet_ref'], 'rows': page['rows'],
                       'sha256': page.get('parquet_sha256')}] if page.get('parquet_ref') else [])
            for part in parts:
                if not part.get('sha256') or not page.get('raw_sha256') or not page.get('raw_ref'):
                    raise ValueError('Committed page lacks required Parquet/raw hashes: ' + task_id)
                relative = part['path']
                if not relative.startswith('tables/acquisition/'):
                    raise ValueError('Compaction accepts acquisition source tables only')
                row = {'path': relative, 'sha256': part['sha256'], 'rows': part['rows'],
                       'raw_ref': page['raw_ref'], 'raw_sha256': page['raw_sha256'],
                       'task_id': task_id, 'protocol': task['protocol'], 'entity': task['entity'],
                       'source_namespace': namespace(task), 'source_url': task.get('url'),
                       'query_status_at_snapshot': cp.get('status', 'pending')}
                if relative in files and files[relative] != row:
                    raise ValueError('One committed Parquet file has conflicting provenance: ' + relative)
                files[relative] = row
                if row['raw_ref'] in raw_files and raw_files[row['raw_ref']] != row['raw_sha256']:
                    raise ValueError('Conflicting raw hash: ' + row['raw_ref'])
                raw_files[row['raw_ref']] = row['raw_sha256']
    for relative, expected in raw_files.items():
        if file_hash(inside(root, relative)) != expected:
            raise ValueError('Raw hash mismatch: ' + relative)
    import pyarrow.parquet as pq
    for row in files.values():
        path = inside(root, row['path'])
        if file_hash(path) != row['sha256']:
            raise ValueError('Parquet hash mismatch: ' + row['path'])
        if pq.ParquetFile(path).metadata.num_rows != row['rows']:
            raise ValueError('Committed row count mismatch: ' + row['path'])
        row['bytes'] = path.stat().st_size
    return sorted(files.values(), key=lambda item: item['path'])


@contextmanager
def destination_lock(root):
    # Do not call Store.lock(): its request-journal recovery changes acquisition
    # accounting. Compaction needs the same flock, without those mutations.
    with (root / '.collector.lock').open('a+') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('Stop collection before offline compaction; destination lock is held') from exc
        yield


def source_view(connection, root, files):
    """Unify explicit types before UNION, avoiding int/float precision coercion."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    groups, types, source_schemas = defaultdict(list), defaultdict(set), {}
    for row in files:
        schema = pq.ParquetFile(root / row['path']).schema_arrow
        if any(name.startswith(PREFIX) or name in {'filename', 'file_row_number'} for name in schema.names):
            raise ValueError('Source uses reserved compaction column names')
        signature = tuple((field.name, str(field.type)) for field in schema)
        groups[signature].append(str(root / row['path']))
        source_schemas[row['path']] = {field.name: str(field.type) for field in schema}
        for field in schema:
            if not pa.types.is_null(field.type):
                types[field.name].add(str(field.type))
            else:
                types[field.name]  # retain fields which are null in every file
    targets = {}
    descriptions = {}
    for signature, paths in groups.items():
        source = 'read_parquet(' + lit(paths[0]) + ',hive_partitioning=false)'
        descriptions[signature] = dict((row[0], row[1]) for row in connection.execute('DESCRIBE SELECT * FROM ' + source).fetchall())
    for field, observed in sorted(types.items()):
        if len(observed) != 1 or any(t.startswith(('list<', 'large_list<', 'struct<', 'map<')) for t in observed):
            targets[field] = 'VARCHAR'
        else:
            targets[field] = next(desc[field] for sig, desc in descriptions.items() if field in desc and dict(sig)[field] != 'null')
    selects = []
    for signature, paths in sorted(groups.items()):
        existing = dict(signature)
        columns = []
        for name, target in targets.items():
            if name not in existing or existing[name] == 'null':
                expression = 'CAST(NULL AS ' + target + ')'
            elif existing[name].startswith(('list<', 'large_list<', 'struct<', 'map<')):
                expression = 'to_json(' + ident(name) + ')::VARCHAR'
            else:
                expression = 'CAST(' + ident(name) + ' AS ' + target + ')'
            columns.append(expression + ' AS ' + ident(name))
        source = 'read_parquet([' + ','.join(lit(path) for path in sorted(paths)) + '],hive_partitioning=false,filename=true,file_row_number=true)'
        selects.append('SELECT ' + ','.join(columns) + ',filename,file_row_number FROM ' + source)
    connection.execute('CREATE TEMP VIEW source_rows AS ' + ' UNION ALL '.join(selects))
    meta = pa.Table.from_pylist([{**row, 'filename': str(root / row['path'])} for row in files])
    connection.register('input_files', meta)
    choices = [ident(name) + '::VARCHAR' for name in ('source_identity', 'source_id', 'source_entity_id', 'id') if name in targets]
    if not choices:
        raise ValueError('Source has no retained identity field')
    identity = 'coalesce(' + ','.join(choices + ['NULL']) + ')'
    payload = [name for name in targets if name not in PROVENANCE]
    payload_json = 'to_json(struct_pack(' + ','.join(ident(name) + ':=' + 's.' + ident(name) for name in payload) + '))::VARCHAR'
    connection.execute('CREATE TEMP VIEW observations AS SELECT s.*,m.source_namespace analysis_source_namespace,'
        "m.source_namespace || ':' || regexp_replace(" + identity + ",'^(squid|graph|rpc_logs):','') analysis_source_identity,"
        'sha256(' + payload_json + ') analysis_payload_sha256,m.path analysis_input_path,'
        'm.sha256 analysis_input_sha256,m.raw_ref analysis_raw_ref,m.raw_sha256 analysis_raw_sha256,'
        'm.task_id analysis_task_id,m.source_url analysis_request_url FROM source_rows s JOIN input_files m USING(filename)')
    if connection.execute('SELECT count(*) FROM observations WHERE analysis_source_identity IS NULL OR ' + identity + "='' ").fetchone()[0]:
        raise ValueError('Missing source identity; no synthetic record key is fabricated')
    return targets, payload, source_schemas


def output_parts(store, connection, sql, directory, target_size_bytes):
    """Stream row groups into bounded compressed buffers, then guarded writes."""
    import pyarrow.parquet as pq
    reader = connection.execute(sql).to_arrow_reader(batch_size=8192)
    buffer, writer, rows, parts = None, None, 0, []
    def flush():
        nonlocal buffer, writer, rows
        if writer is None:
            return
        writer.close()
        body = buffer.getvalue()
        relative = directory + '/part-' + str(len(parts)).zfill(6) + '.parquet'
        store.write_bytes(relative, body, immutable=True)
        parts.append({'path': relative, 'rows': rows, 'bytes': len(body), 'sha256': digest(body)})
        buffer, writer, rows = None, None, 0
    try:
        for batch in reader:
            if writer is None:
                buffer = io.BytesIO()
                writer = pq.ParquetWriter(buffer, batch.schema, compression='zstd', version='2.6', write_statistics=True)
            writer.write_batch(batch, row_group_size=8192)
            rows += batch.num_rows
            if buffer.tell() >= target_size_bytes:
                flush()
        flush()
    finally:
        if writer is not None:
            writer.close()
    return parts


def verified_parts(root, parts):
    import pyarrow.parquet as pq
    for part in parts:
        path = inside(root, part['path'])
        if file_hash(path) != part['sha256'] or pq.ParquetFile(path).metadata.num_rows != part['rows']:
            raise ValueError('Compact output verification failed: ' + part['path'])


def compact(data_root, *, store=None, target_size_bytes=128 * 1024**2):
    """Publish an immutable compact snapshot; supplied Store implies held lock."""
    root = Path(data_root).resolve()
    if type(target_size_bytes) is not int or not 64 * 1024**2 <= target_size_bytes <= 256 * 1024**2:
        raise ValueError('target_size_bytes must be an integer from 64 MiB through 256 MiB')
    if store is None:
        with destination_lock(root):
            return compact(root, store=Store(root, offline=True), target_size_bytes=target_size_bytes)
    if Path(store.root).resolve() != root:
        raise ValueError('Store belongs to another destination')
    import duckdb
    import pyarrow
    inputs = snapshot(root)
    specification = {'format_version': 1, 'implementation_sha256': file_hash(Path(__file__)),
                     'duckdb_version': duckdb.__version__, 'pyarrow_version': pyarrow.__version__,
                     'target_size_bytes': target_size_bytes, 'inputs': inputs}
    generation = digest(canonical(specification).encode())[:24]
    prefix = 'analysis/generation=' + generation
    manifest_path = prefix + '/manifest.json'
    existing = root / manifest_path
    if existing.exists():
        result = json.loads(existing.read_text())
        for table in result['tables']:
            verified_parts(root, table['records'] + table['provenance'])
        store.save(POINTER, result)
        return result
    measured = disk_usage(root)[0]
    cap = spill_cap_bytes(store.config, shutil.disk_usage(root), measured)
    original_allowance = store.allowance
    # Reserve the full spill allowance for the session, including output writes.
    store.allowance = min(original_allowance, store.config['maximum_dataset_bytes']) - cap
    store.logical_bytes = measured
    connection = None
    spill = root / 'work' / ('duckdb-compact-' + generation)
    try:
        connection = duckdb.connect()
        spill.mkdir(parents=True, exist_ok=True)
        connection.execute("SET memory_limit='4GB'")
        connection.execute('SET threads=2')
        connection.execute('SET temp_directory=' + lit(spill))
        connection.execute('SET max_temp_directory_size=' + lit(str(cap) + 'B'))
        grouped = defaultdict(list)
        for row in inputs:
            grouped[(row['protocol'], row['entity'])].append(row)
        tables = []
        for (protocol, entity), files in sorted(grouped.items()):
            if not re.fullmatch(r'[A-Za-z0-9_]+', protocol + entity):
                raise ValueError('Unsafe protocol/entity output name')
            directory = prefix + '/protocol=' + protocol + '/entity=' + entity
            checkpoint = root / (directory + '/table-manifest.json')
            if checkpoint.exists():
                table = json.loads(checkpoint.read_text())
                verified_parts(root, table['records'] + table['provenance'])
                tables.append(table)
                continue
            targets, payload, schemas = source_view(connection, root, files)
            count = connection.execute('SELECT count(*),count(DISTINCT analysis_source_identity) FROM observations').fetchone()
            if count[0] != sum(row['rows'] for row in files):
                raise ValueError('Input occurrence accounting mismatch')
            selected = ','.join(ident(name) for name in payload)
            connection.execute('CREATE TEMP VIEW record_versions AS SELECT ' + selected + ',analysis_source_namespace,analysis_source_identity,analysis_payload_sha256,'
                'count(*) OVER(PARTITION BY analysis_source_identity,analysis_payload_sha256) analysis_occurrence_count '
                'FROM observations QUALIFY row_number() OVER(PARTITION BY analysis_source_identity,analysis_payload_sha256 ORDER BY filename,file_row_number)=1')
            # Sorting improves time/account scans; it does not assert causal/native order.
            order = []
            time_field = next((name for name in ('timestamp', 'bar_start_timestamp', 'source_timestamp_seconds') if name in payload), None)
            account_field = next((name for name in ('account_canonical', 'account') if name in payload), None)
            if time_field:
                order.append('TRY_CAST(' + ident(time_field) + ' AS BIGINT) NULLS LAST')
            if account_field:
                order.append(ident(account_field) + ' NULLS LAST')
            order += ['analysis_source_identity', 'analysis_payload_sha256']
            records_sql = 'SELECT *,count(*) OVER(PARTITION BY analysis_source_identity) analysis_source_value_variant_count FROM record_versions ORDER BY ' + ','.join(order)
            records = output_parts(store, connection, records_sql, directory + '/records', target_size_bytes)
            provenance_names = [name for name in targets if name in PROVENANCE]
            provenance_sql = 'SELECT analysis_source_identity,analysis_payload_sha256,analysis_input_path,analysis_input_sha256,analysis_raw_ref,analysis_raw_sha256,analysis_task_id,analysis_request_url,file_row_number analysis_input_row_number' + ''.join(',' + ident(name) for name in provenance_names) + ' FROM observations ORDER BY analysis_source_identity,analysis_payload_sha256,analysis_input_path,file_row_number'
            provenance = output_parts(store, connection, provenance_sql, directory + '/provenance', target_size_bytes)
            conflict_count = connection.execute('SELECT count(*) FROM (SELECT analysis_source_identity FROM record_versions GROUP BY 1 HAVING count(*)>1)').fetchone()[0]
            if sum(part['rows'] for part in provenance) != count[0]:
                raise ValueError('Output provenance occurrence accounting mismatch')
            verified_parts(root, records + provenance)
            table = {'protocol': protocol, 'entity': entity, 'input_files': len(files), 'input_rows': count[0],
                     'unique_source_identities': count[1], 'source_value_versions': sum(p['rows'] for p in records),
                     'identities_with_conflicting_versions': conflict_count, 'records': records, 'provenance': provenance,
                     'input_schemas': schemas, 'output_source_column_types': targets, 'storage_sort_expressions': order,
                     'schema_policy': 'Missing/null columns stay null; incompatible scalar types become exact VARCHAR; nested values become JSON VARCHAR. Original types and bytes remain in input pages.'}
            store.write_bytes(directory + '/table-manifest.json', (canonical(table) + '\n').encode(), immutable=True)
            tables.append(table)
            for view in ('record_versions', 'observations', 'source_rows'):
                connection.execute('DROP VIEW ' + view)
            connection.unregister('input_files')
        result = {'status': 'complete_committed_acquisition_analysis_snapshot', 'generation': generation,
                  'manifest_path': manifest_path, 'specification': specification, 'tables': tables,
                  'input_rows': sum(t['input_rows'] for t in tables),
                  'source_value_versions': sum(t['source_value_versions'] for t in tables),
                  'unique_source_identities': sum(t['unique_source_identities'] for t in tables),
                  'output_bytes': sum(p['bytes'] for t in tables for p in t['records'] + t['provenance']),
                  'scope': 'Acquisition sources only; reference and derived tables remain separate. No eligibility upgrade or feature/outcome join.',
                  'deduplication': 'One record per source-qualified identity and complete payload hash. Conflicting versions retained; never select latest by file order.',
                  'raw_and_source_pages_preserved': True,
                  'file_sizing': '128 MiB default target after complete 8192-row groups; small entities and final parts remain smaller.',
                  'sort_order': 'Available source timestamp, account, qualified identity and payload hash; storage order asserts no native execution order.',
                  'recovery': 'Immutable table manifests permit verified reuse; failed publication leaves prior pointer intact.'}
        store.write_bytes(manifest_path, (canonical(result) + '\n').encode(), immutable=True)
        store.save(POINTER, result)
        return result
    finally:
        if connection is not None:
            connection.close()
        store.allowance = original_allowance
        store.logical_bytes, store.allocated_bytes = disk_usage(root)
        if spill.exists() and not any(spill.iterdir()):
            spill.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', required=True, type=Path)
    args = parser.parse_args()
    result = compact(args.data_root)
    print(json.dumps({key: result[key] for key in ('status', 'generation', 'input_rows', 'source_value_versions', 'output_bytes')}, indent=2))


if __name__ == '__main__':
    main()
