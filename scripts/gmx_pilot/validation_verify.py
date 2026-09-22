"""Independent, bounded verification of saved accounting runs; no engine imports.

Every listed input/output is authenticated and all rows receive relational and
approximate numerical checks. Exact Decimal ledger checks are a deterministic
bounded sample, explicitly distinguished from whole-output checks in the report.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import shutil
import time

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

D = Decimal
TOL = D('1e-18')
TABLES = ('source_records', 'source_instructions', 'execution_journal',
          'simulated_fills', 'account_snapshots', 'scenario_summary',
          'position_summary', 'combined_positions')


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def scoped(root, name):
    root = Path(root).resolve()
    path = (root / name).resolve()
    if path != root and root not in path.parents:
        raise ValueError(f'Path outside expected root: {name}')
    return path


def authenticate(root, entry):
    path = scoped(root, entry['path'])
    actual = digest(path)
    if actual != entry['sha256']:
        raise ValueError(f'Checksum mismatch: {path}')
    result = dict(path=str(path), sha256=actual, bytes=path.stat().st_size)
    if 'bytes' in entry and result['bytes'] != entry['bytes']:
        raise ValueError(f'Byte count mismatch: {path}')
    if path.suffix == '.parquet':
        result['rows'] = pq.ParquetFile(path).metadata.num_rows
        if 'rows' in entry and result['rows'] != entry['rows']:
            raise ValueError(f'Row count mismatch: {path}')
    return result


def close(actual, expected, field):
    error = abs(D(str(actual)) - D(str(expected)))
    if not error.is_finite() or error > TOL:
        raise ValueError(f'Decimal mismatch {field}: {actual} != {expected}')
    return error


def check_decimal(row, rates):
    """Independent accounting algebra, not a call back into the replay engine."""
    with localcontext() as context:
        context.prec = 90
        errors = []
        def ck(field, value):
            errors.append(close(row[field], value, field))
        def n(field):
            return D(str(row.get(field) or '0'))
        ck('cash', n('capital') + n('realised') + n('funding') - n('commission'))
        ck('equity', n('cash') + n('unrealised'))
        ck('gross', sum((n(a+'_'+s+'_notional') for a in ('btc', 'eth') for s in ('long', 'short')), D(0)))
        ck('initial_margin', n('gross') * D(rates['initial']))
        ck('maintenance_margin', n('gross') * D(rates['maintenance']))
        ck('available_margin', n('equity') - n('initial_margin'))
        ck('maintenance_headroom', n('equity') - n('maintenance_margin'))
        if row.get('leverage') is not None:
            ck('leverage', n('gross') / n('equity'))
        elif n('equity') > 0:
            raise ValueError('Missing leverage with positive equity')
        event, status = row.get('event_type'), row.get('status')
        if event == 'funding':
            ck('funding_delta', -n('quantity_before') * n('funding_valuation_price') * n('funding_rate'))
            ck('quantity_after', n('quantity_before'))
            ck('commission_delta', 0)
        if event in ('instruction', 'forced_exit', 'intervention'):
            if status in ('accepted', 'filled'):
                ck('commission_delta', n('executed_notional') * D('.0005'))
                ck('quantity_after', n('quantity_before') + n('quantity_delta'))
                ck('executed_notional', abs(n('quantity_delta')) * n('fill_price'))
                if status == 'accepted':
                    ck('executed_notional', n('requested_notional'))
                    ck('realised_delta', 0)
                    ck('entry_after', (abs(n('quantity_before')) * n('entry_before') + n('requested_notional')) / abs(n('quantity_after')))
                    ck('candidate_equity', n('equity'))
                    ck('candidate_initial_margin', n('initial_margin'))
                    if n('equity') + TOL < n('initial_margin'):
                        raise ValueError('Accepted increase fails admission')
                else:
                    ck('realised_delta', -n('quantity_delta') * (n('fill_price') - n('entry_before')))
                    ck('quantity_after', n('quantity_before') * (1 - n('source_fraction')))
                    ck('entry_after', n('entry_before') if n('quantity_after') else 0)
            elif status in ('noop', 'rejected'):
                for field in ('commission_delta', 'realised_delta', 'funding_delta'):
                    ck(field, 0)
                ck('quantity_after', n('quantity_before'))
                ck('entry_after', n('entry_before'))
                if status == 'rejected':
                    ck('candidate_equity', n('equity') - n('requested_notional') * D('.0005'))
                    ck('candidate_initial_margin', (n('gross') + n('requested_notional')) * D(rates['initial']))
                    if row.get('reason') == 'insufficient_initial_margin_after_commission' and n('candidate_equity') >= n('candidate_initial_margin'):
                        raise ValueError('Margin rejection contradicts candidate state')
        return str(max(errors, default=D(0)))


def _json(path):
    return json.loads(Path(path).read_text())


def verify(dataset_root, run_dir, output_dir, *, samples_per_class=32,
           reserve_bytes=399043633152):
    started = time.monotonic()
    root, run, out = map(lambda p: Path(p).resolve(), (dataset_root, run_dir, output_dir))
    if root == out or root in out.parents or run == out:
        raise ValueError('Verification writes must be separate from dataset and run root')
    if type(samples_per_class) is not int or not 1 <= samples_per_class <= 128:
        raise ValueError('Sample bound must be 1..128 per class')
    out.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(out).free - reserve_bytes < 16 * 1024**3:
        raise ValueError('Insufficient free space above reserve for bounded spill')
    manifest, config = _json(run/'run-manifest.json'), _json(run/'config.json')
    if manifest.get('status') != 'complete':
        raise ValueError('Require a completed immutable run')
    if digest(run/'config.json') != manifest['config_sha256']:
        raise ValueError('Run config hash mismatch')
    initial_run_hash = digest(run/'run-manifest.json')
    inputs = []
    raw_inputs = {}
    for family in ('source', 'market'):
        entries = _json(run/f'{family}-inputs.json')
        seen = set()
        for entry in entries:
            path = scoped(root, entry['path'])
            if path in seen:
                raise ValueError(f'Duplicate {family} input path')
            seen.add(path)
            inputs.append(dict(authenticate(root, entry), family=family,
                               original_hash_verified_marker=entry.get('hash_verified')))
        raw_inputs[family] = entries
    account_pin = config.get('account_manifest_sha256', manifest.get('source_manifest_sha256'))
    inputs.append(dict(authenticate(root, dict(path='_control/manifests/account-preparation.json', sha256=account_pin)), family='account_manifest'))
    account_inventory = _json(root/'_control/manifests/account-preparation.json')
    canonical_source = {(str(scoped(root, f['path'])), f['sha256']) for f in account_inventory['files']}
    for f in raw_inputs['source']:
        if str(f['path']).endswith('.parquet') and (str(scoped(root, f['path'])), f['sha256']) not in canonical_source:
            raise ValueError('Source input absent from pinned account-generation inventory')
    output_pins, table_paths = [], {}
    for table in TABLES:
        entries = manifest.get('tables', {}).get(table)
        if entries is None:
            direct = run/(table+'.parquet')
            entries = [dict(path=direct.name, sha256=digest(direct))] if direct.exists() else []
        paths = []
        for entry in entries:
            info = authenticate(run, entry)
            paths.append(info['path']); output_pins.append(dict(info, table=table))
        if len(set(paths)) != len(paths):
            raise ValueError('Duplicate output part')
        table_paths[table] = paths
    con = duckdb.connect()
    con.execute("SET memory_limit='16GB'"); con.execute('SET threads=8')
    spill = out/'spill'; spill.mkdir(exist_ok=True)
    con.execute('SET temp_directory=?', [str(spill)])
    con.execute("SET max_temp_directory_size='16GiB'")
    counts, checks, samples = {}, [], []
    def check(name, sql, expected=0):
        value = con.execute(sql).fetchone()[0]
        checks.append(dict(check=name, result=value, expected=expected))
        if value != expected:
            raise ValueError(f'{name}: {value}, expected {expected}')
    try:
        for table, paths in table_paths.items():
            if not paths:
                raise ValueError('Missing output table '+table)
            con.read_parquet(paths, union_by_name=True, hive_partitioning=False).create_view(table)
            counts[table] = con.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
            expected = manifest.get('rows', {}).get(table)
            if expected is not None and expected != counts[table]:
                raise ValueError('Manifest row count mismatch '+table)
        segments = _json(run/'segments.json')
        con.register('segments', pa.Table.from_pylist(segments))
        check('source identities unique per window', 'SELECT count(*) FROM (SELECT window_id,source_id,count(*) n FROM source_records GROUP BY ALL HAVING n<>1)')
        check('instructions unique per window', 'SELECT count(*) FROM (SELECT window_id,source_id,count(*) n FROM source_instructions GROUP BY ALL HAVING n<>1)')
        check('instructions reference exact eligible noncontext source', "SELECT count(*) FROM source_instructions i LEFT JOIN source_records s ON i.window_id=s.window_id AND i.source_id=s.source_id AND i.payload_sha256=s.payload_sha256 WHERE s.source_id IS NULL OR NOT s.eligible OR s.kind='context'")
        check('strict next minute', 'SELECT count(*) FROM source_instructions WHERE decision_time_ms<>(source_time_ms//60000+1)*60000')
        check('no fills at or after segment censor', 'SELECT count(*) FROM execution_journal j JOIN segments s USING(window_id) WHERE j.time_ms>=s.effective_end_ms')
        check('no resumed instruction after source censor', "SELECT count(*) FROM source_instructions i JOIN segments s USING(window_id) WHERE i.fill_eligible<>(i.decision_time_ms<s.effective_end_ms)")
        check('journal instructions follow immutable source', "SELECT count(*) FROM execution_journal j LEFT JOIN source_instructions i ON j.window_id=i.window_id AND j.source_id=i.source_id WHERE j.event_type='instruction' AND (i.source_id IS NULL OR NOT i.fill_eligible OR j.time_ms<>i.decision_time_ms OR j.kind<>i.kind OR j.source_size_before_raw<>i.pre_size_raw OR j.source_size_after_raw<>i.post_size_raw)")
        check('one journal decision per eligible source and scenario', "SELECT count(*) FROM (SELECT j.window_id,j.scenario_id,j.source_id,count(*) n FROM execution_journal j WHERE event_type='instruction' GROUP BY ALL HAVING n<>1)")
        check('all eligible decisions reached for each scenario', "SELECT count(*) FROM scenario_summary q WHERE (SELECT count(*) FROM execution_journal j WHERE j.window_id=q.window_id AND j.scenario_id=q.scenario_id AND j.event_type='instruction')<>(SELECT count(*) FROM source_instructions i WHERE i.window_id=q.window_id AND i.fill_eligible)")
        check('funding identity unique per held leg', "SELECT count(*) FROM (SELECT window_id,scenario_id,leg_id,source_id,count(*) n FROM execution_journal WHERE event_type='funding' GROUP BY ALL HAVING n<>1)")
        check('journal event sequence contiguous', 'SELECT count(*) FROM (SELECT window_id,scenario_id,min(event_sequence) lo,max(event_sequence) hi,count(*) n,count(DISTINCT event_sequence) d FROM execution_journal GROUP BY ALL HAVING lo<>0 OR hi<>n-1 OR d<>n)')
        check('journal clock monotone', 'SELECT count(*) FROM (SELECT time_ms,lag(time_ms) OVER(PARTITION BY window_id,scenario_id ORDER BY event_sequence) previous_time FROM execution_journal) WHERE time_ms<previous_time')
        check('fill equality to accepted/filled journal', "SELECT count(*) FROM ((SELECT window_id,scenario_id,event_sequence,quantity_delta,commission_delta,fill_price FROM simulated_fills EXCEPT ALL SELECT window_id,scenario_id,event_sequence,quantity_delta,commission_delta,fill_price FROM execution_journal WHERE status IN ('accepted','filled')) UNION ALL (SELECT window_id,scenario_id,event_sequence,quantity_delta,commission_delta,fill_price FROM execution_journal WHERE status IN ('accepted','filled') EXCEPT ALL SELECT window_id,scenario_id,event_sequence,quantity_delta,commission_delta,fill_price FROM simulated_fills))")
        for field, predicate in [('admissions', "event_type='instruction' AND status='accepted'"), ('rejections', "event_type='instruction' AND status='rejected'"), ('noops', "event_type='instruction' AND status='noop'"), ('executions', "status IN ('accepted','filled')"), ('funding_postings', "event_type='funding'")]:
            check('summary '+field, f'SELECT count(*) FROM scenario_summary s WHERE s.{field}<>(SELECT count(*) FROM execution_journal j WHERE j.window_id=s.window_id AND j.scenario_id=s.scenario_id AND {predicate})')
        prepared = [str(scoped(root, f['path'])) for f in raw_inputs['source'] if f.get('table') in ('vault_events', 'position_changes')]
        con.read_parquet(prepared, union_by_name=True, hive_partitioning=False).create_view('prepared')
        check('all primary IDs/payloads present in authenticated prepared input', 'SELECT count(*) FROM source_records s WHERE NOT EXISTS(SELECT 1 FROM prepared p WHERE p.source_identity=s.source_id AND p.payload_sha256=s.payload_sha256)')
        check('all requested BTC/ETH primary source actions retained including after censor', "SELECT count(*) FROM prepared p JOIN segments s ON p.account=s.account AND p.timestamp_seconds*1000>=s.start_ms AND p.timestamp_seconds*1000<s.requested_end_ms WHERE p.asset IN ('BTC','ETH') AND (p.protocol='v2' OR p.event_name IN ('IncreasePosition','DecreasePosition','LiquidatePosition')) AND NOT EXISTS(SELECT 1 FROM source_records r WHERE r.window_id=s.window_id AND r.source_id=p.source_identity AND r.payload_sha256=p.payload_sha256)")
        candles = [str(scoped(root, f['path'])) for f in raw_inputs['market'] if str(f['path']).startswith('market_data/tables/candles/')]
        funding = [str(scoped(root, f['path'])) for f in raw_inputs['market'] if str(f['path']).startswith('funding_and_fees/funding/tables/')]
        con.read_parquet(candles, union_by_name=True, hive_partitioning=False).create_view('candles')
        con.read_parquet(funding, union_by_name=True, hive_partitioning=False).create_view('funding_events')
        check('canonical candle identities unique', 'SELECT count(*) FROM (SELECT symbol,open_time_ms,count(*) n FROM candles GROUP BY ALL HAVING n<>1)')
        check('canonical funding identities unique', 'SELECT count(*) FROM (SELECT symbol,settlement_time_ms,count(*) n FROM funding_events GROUP BY ALL HAVING n<>1)')
        check('full minute input coverage for all requested windows and preceding minute', "SELECT count(*) FROM segments s CROSS JOIN (VALUES ('BTCUSDT'),('ETHUSDT')) a(symbol) WHERE (SELECT count(*) FROM candles c WHERE c.symbol=a.symbol AND c.open_time_ms>=s.start_ms-60000 AND c.open_time_ms<s.requested_end_ms)<>(s.requested_end_ms-s.start_ms+59999)//60000+1")
        check('all ordinary fills use exact canonical next-minute opening quote', "SELECT count(*) FROM simulated_fills f LEFT JOIN candles c ON c.symbol=f.asset||'USDT' AND c.open_time_ms=f.time_ms WHERE f.event_type='instruction' AND (c.source_id IS NULL OR f.fill_candle_source_id<>c.source_id OR CAST(f.fill_price AS DECIMAL(38,18))<>CAST(c.open_raw AS DECIMAL(38,18)))")
        check('instruction trailing context is latest completed candle', "SELECT count(*) FROM execution_journal j LEFT JOIN candles c ON c.symbol=j.asset||'USDT' AND c.open_time_ms=j.time_ms-60000 WHERE j.event_type='instruction' AND (c.source_id IS NULL OR j.latest_completed_at_ms<>c.completed_at_ms OR c.completed_at_ms>j.time_ms OR CAST(j.trailing_close AS DECIMAL(38,18))<>CAST(c.close_raw AS DECIMAL(38,18)))")
        check('all funding postings bind a canonical event and latest completed valuation', "SELECT count(*) FROM execution_journal j LEFT JOIN funding_events f ON f.symbol=j.asset||'USDT' AND f.settlement_time_ms=j.time_ms AND j.source_id=f.source_id||':'||CAST(f.settlement_time_ms AS VARCHAR) LEFT JOIN candles c ON c.symbol=j.asset||'USDT' AND c.open_time_ms=(j.time_ms//60000)*60000-60000 WHERE j.event_type='funding' AND (f.source_id IS NULL OR c.source_id IS NULL OR CAST(j.funding_rate AS DECIMAL(38,18))<>CAST(f.funding_rate_raw AS DECIMAL(38,18)) OR CAST(j.funding_valuation_price AS DECIMAL(38,18))<>CAST(c.close_raw AS DECIMAL(38,18)))")
        check('simulated increase preserves source USD notional', "SELECT count(*) FROM execution_journal j JOIN source_instructions i ON j.window_id=i.window_id AND j.source_id=i.source_id WHERE j.event_type='instruction' AND j.kind='increase' AND CAST(j.requested_notional AS DECIMAL(38,18))<>CAST(i.notional AS DECIMAL(38,18))")
        # A whole-table floating screen is not described as exact Decimal replay.
        for table in ('account_snapshots', 'execution_journal', 'scenario_summary'):
            required = ('capital','cash','realised','funding','commission','equity','unrealised','gross','initial_margin','maintenance_margin','available_margin','maintenance_headroom')
            check(table+' required finite money fields', f"SELECT count(*) FROM {table} WHERE "+' OR '.join(f'{f} IS NULL OR NOT isfinite(CAST({f} AS DOUBLE))' for f in required))
            for label, expression, reference in [
                ('cash', 'CAST(capital AS DOUBLE)+CAST(realised AS DOUBLE)+CAST(funding AS DOUBLE)-CAST(commission AS DOUBLE)', 'cash'),
                ('equity', 'CAST(cash AS DOUBLE)+CAST(unrealised AS DOUBLE)', 'equity'),
                ('initial headroom', 'CAST(equity AS DOUBLE)-CAST(initial_margin AS DOUBLE)', 'available_margin'),
                ('maintenance headroom', 'CAST(equity AS DOUBLE)-CAST(maintenance_margin AS DOUBLE)', 'maintenance_headroom')]:
                check(table+' approximate '+label, f'SELECT count(*) FROM {table} WHERE NOT isfinite(CAST({reference} AS DOUBLE)) OR abs(CAST({reference} AS DOUBLE)-({expression}))>1e-8+1e-12*greatest(abs(CAST({reference} AS DOUBLE)),abs({expression}),1)')
        query = '''SELECT * EXCLUDE(sample_rank) FROM (SELECT *,row_number() OVER(
          PARTITION BY event_type,status,regime,capital ORDER BY md5(window_id||':'||scenario_id||':'||CAST(event_sequence AS VARCHAR))) sample_rank
          FROM execution_journal) WHERE sample_rank<=?'''
        cursor = con.execute(query, [samples_per_class]); names = [x[0] for x in cursor.description]
        for values in cursor.fetchall():
            row = dict(zip(names, values)); error = check_decimal(row, config['regimes'][row['regime']])
            samples.append(dict(window_id=row['window_id'], scenario_id=row['scenario_id'],
                event_sequence=row['event_sequence'], event_type=row['event_type'], status=row.get('status'),
                source_id=row.get('source_id'), maximum_decimal_error=error))
        outcomes = con.execute('SELECT event_type,status,reason,count(*) FROM execution_journal GROUP BY ALL ORDER BY 1,2,3').fetchall()
        censored = [s for s in segments if s.get('censor_reasons')]
        complications = _json(run/'complications.json')
        for group in complications:
            found = con.execute('SELECT source_id,eligible,slot,asset,protocol FROM source_records WHERE window_id=? AND block IS NOT DISTINCT FROM ?', [group['window_id'],group['block']]).fetchall()
            if set(group['source_ids']) != {r[0] for r in found}:
                raise ValueError('Ordering group omits another account-wide source observation')
            if not group['resolved']:
                segment = next(s for s in censored if s['window_id']==group['window_id'])
                if any(r[1] for r in found) or segment['effective_end_ms'] != group['source_time_ms']:
                    raise ValueError('Unresolved account-wide group was not fully censored')
            group['distinct_slots'] = len({r[2] for r in found})
            group['assets'] = sorted({r[3] for r in found})
            group['protocols'] = sorted({r[4] for r in found})
    finally:
        con.close()
    if digest(run/'run-manifest.json') != initial_run_hash:
        raise ValueError('Run manifest changed during verification')
    report = dict(status='passed', verified_at_utc=datetime.now(timezone.utc).isoformat(),
        run=str(run), run_manifest_sha256=initial_run_hash,
        input_files=inputs, output_parts=output_pins, table_rows=counts, all_row_checks=checks,
        exact_decimal_samples=samples, sampled_classes='first N per event_type/status/regime/capital ordered by deterministic MD5 of window/scenario/event identity',
        numerical_scope='All-row DOUBLE identity screens: absolute1e-8 plus relative1e-12; canonical price/rate joins use DECIMAL(38,18); independent Decimal90 sample tolerance1e-18. Neither is a second full economic replay.',
        funding_coverage_scope='Authenticated canonical source events only; no inference of missing-event absence or an invariant eight-hour funding schedule.',
        outcomes=[dict(event_type=a,status=b,reason=c,rows=d) for a,b,c,d in outcomes],
        censored_segments=censored, account_wide_ordering_groups=complications, resources=dict(duckdb_memory='16GB', threads=8, max_spill='16GiB', reserve_bytes=reserve_bytes),
        elapsed_seconds=time.monotonic()-started, network_calls=0, acquisition_writes=0)
    (out/'verification.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-root', type=Path, required=True)
    p.add_argument('--run', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--samples-per-class', type=int, default=32)
    p.add_argument('--reserve-bytes', type=int, default=399043633152)
    a = p.parse_args()
    r = verify(a.data_root, a.run, a.output, samples_per_class=a.samples_per_class, reserve_bytes=a.reserve_bytes)
    print(json.dumps({k:r[k] for k in ('status','table_rows','elapsed_seconds')}))
