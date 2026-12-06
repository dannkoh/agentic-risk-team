"""Bounded, read-only V1 executed-action adapter for the accounting pilot.

Prepared native actions are instructions; Update/Close/PnL/fees are evidence.
This module neither chooses combined-protocol order nor assigns lifecycle IDs.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import re

PRIMARY = {'IncreasePosition', 'DecreasePosition', 'LiquidatePosition'}
STATE = {'UpdatePosition', 'ClosePosition', 'LiquidatePosition'}
POSITION = PRIMARY | STATE | {'UpdatePnl'}
ADDRESS = re.compile(r'0x[0-9a-f]{40}\Z')
HASH = re.compile(r'0x[0-9a-f]{64}\Z')
MAX_PRIMARY_PER_WINDOW = 2000
MAX_PRIMARY_TOTAL = 20000
MAX_ANCHORS_PER_WINDOW = 1000
MAX_SELECTED_ROWS = 120000
SEMANTICS = {
    'size': 'USD_1e30; Increase/Decrease delta, Update post-size; Close/Liquidate stored pre-delete size',
    'collateral': 'USD_1e30; Update post-balance; Close collateral already reduced to zero; Liquidate earlier stored snapshot',
    'increase_collateral_delta': 'gross USD-valued addition at Vault boundary before combined margin fee, not original wallet funding',
    'decrease_collateral_delta': 'requested USD withdrawal, not total collateral change or wallet proceeds',
    'entry': 'source_values_json.averagePrice is reported source entry basis; execution_price_raw can be markPrice on non-action events',
    'fees': 'Increase fee is combined margin fee; Decrease fee is fee from outgoing distribution and can be zero when retained collateral pays; same-transaction fee observations are not additional charges',
    'ratio': 'post-operation USD size / post-operation stored USD collateral, undefined at zero; not UI-selected leverage or equity leverage',
    'liquidation': 'explicit Liquidate is terminal; Decrease+Close may also be liquidation state2 and does not prove voluntary origin',
}


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _sha(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def _uint(value, field):
    if not isinstance(value, str) or not re.fullmatch(r'0|[1-9][0-9]*', value):
        raise ValueError('missing_or_invalid_' + field)
    return int(value)


def _optional_uint(value):
    try:
        return _uint(value, 'context')
    except ValueError:
        return None


def _usd(value):
    if value is None:
        return None
    with localcontext() as context:
        context.prec = 100
        return format(Decimal(value) / Decimal(10 ** 30), 'f')


def _ratio(size, collateral):
    if size is None or collateral is None or collateral <= 0:
        return None
    with localcontext() as context:
        context.prec = 60
        return format(Decimal(size) / Decimal(collateral), 'f')


def _values(row):
    try:
        value = json.loads(row.get('source_values_json') or '{}')
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _slot(row):
    contract = str(_values(row).get('contract') or '').lower()
    key = str(row.get('position_key') or '').lower()
    if not ADDRESS.fullmatch(contract) or not HASH.fullmatch(key):
        raise ValueError('missing_or_invalid_vault_position_identity')
    return '42161:v1:' + contract + ':' + key


def _native(row):
    numbers = []
    for key in ('block_number', 'transaction_index', 'log_index'):
        value = row.get(key)
        if type(value) is not int or value < 0:
            raise ValueError('missing_or_invalid_native_' + key)
        numbers.append(value)
    tx = str(row.get('transaction_hash') or '').lower()
    if not HASH.fullmatch(tx) or not HASH.fullmatch(str(row.get('block_hash') or '').lower()):
        raise ValueError('missing_native_transaction_or_block_hash')
    if row.get('source_identity') != '42161:' + tx + ':' + str(numbers[2]):
        raise ValueError('native_source_identity_mismatch')
    if row.get('source_namespace') != 'chain:42161:native-log':
        raise ValueError('native_namespace_mismatch')
    if type(row.get('timestamp_seconds')) is not int or row['timestamp_seconds'] < 0:
        raise ValueError('missing_or_invalid_source_timestamp')
    if row.get('asset') not in ('BTC', 'ETH') or type(row.get('is_long')) is not bool:
        raise ValueError('missing_asset_or_direction')
    if not ADDRESS.fullmatch(str(row.get('account') or '').lower()):
        raise ValueError('missing_account')
    return tuple(numbers)


def _order(row):
    # Missing native components are only a stable diagnostic presentation order.
    return tuple(row.get(k) if type(row.get(k)) is int else -1
                 for k in ('block_number', 'transaction_index', 'log_index')) + (str(row.get('source_identity')),)


def _unique(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['source_identity']].append(row)
    selected, conflicts, variants = [], set(), {}
    for identity, values in grouped.items():
        values.sort(key=lambda r: (str(r.get('payload_sha256')), str(r.get('source_part')), r.get('source_row_index') or 0))
        selected.append(values[0])
        versions = {r.get('payload_sha256') for r in values}
        if len(versions) != 1 or any((r.get('value_versions') or 1) > 1 for r in values):
            conflicts.add(identity)
        if len(values) > 1:
            variants[identity] = values
    return sorted(selected, key=_order), conflicts, variants


def _state(row):
    """Return the state effective after a retained state event, not its raw tuple."""
    _native(row)
    slot = _slot(row)
    _uint(row.get('source_size_usd_raw'), 'stored_size')
    collateral = _optional_uint(row.get('collateral_amount_raw'))
    if row['event_name'] in ('ClosePosition', 'LiquidatePosition'):
        return slot, 0, 0
    return slot, int(row['source_size_usd_raw']), collateral


def _record(window, primary, companions, previous, conflicts, variants):
    record = {
        'window_id': window['id'], 'source_id': primary['source_identity'],
        'payload_sha256': primary.get('payload_sha256'), 'account': window['account'],
        'protocol': 'v1', 'asset': primary.get('asset'),
        'side': 1 if primary.get('is_long') is True else -1 if primary.get('is_long') is False else None,
        'slot': None, 'source_time_ms': primary['timestamp_seconds'] * 1000 if type(primary.get('timestamp_seconds')) is int else None,
        'block': primary.get('block_number'), 'tx_index': primary.get('transaction_index'),
        'log_index': primary.get('log_index'), 'block_hash': primary.get('block_hash'),
        'transaction_hash': primary.get('transaction_hash'),
        'pre_size_raw': None, 'post_size_raw': None, 'delta_size_raw': None,
        'kind': 'source_liquidation' if primary['event_name'] == 'LiquidatePosition' else
                'increase' if primary['event_name'] == 'IncreasePosition' else 'decrease',
        'full_close': False, 'valid': True, 'issue': None,
        'source_pre_collateral_raw': None, 'source_post_collateral_raw': None,
        'collateral_unit': 'USD_1e30', 'collateral_token': primary.get('collateral_token'),
        'collateral_usd': None, 'source_ratio': None, 'gross_input_usd': None,
        'source_event_name': primary['event_name'], 'is_primary_source_action': True,
    }
    support = {'primary': primary, 'state': None,
               'pnl_same_transaction_same_key': [r for r in companions if r['event_name'] == 'UpdatePnl' and r.get('position_key') == primary.get('position_key')],
               'fee_context_same_transaction': [r for r in companions if r['event_name'] in ('CollectMarginFees', 'CollectSwapFees')],
               'fee_context_allocation': 'unallocated companion observations; never additional simulated charges',
               'semantics': SEMANTICS, 'previous_state': previous,
               'conflicting_or_duplicate_versions': variants.get(primary['source_identity'], []),
               'pre_collateral_basis': 'unknown', 'post_collateral_basis': 'unknown',
               'source_ratio_basis': 'post-operation stored USD collateral; not user-selected leverage',
               'context_issues': []}
    try:
        _native(primary)
        slot = _slot(primary)
        record['slot'] = slot
        if primary['source_identity'] in conflicts:
            raise ValueError('conflicting_primary_payload_versions')
        before_collateral = previous.get('collateral') if previous else None
        if primary['event_name'] == 'LiquidatePosition':
            before = _uint(primary.get('source_size_usd_raw'), 'liquidation_size')
            if before == 0:
                raise ValueError('zero_size_liquidation')
            before_collateral = _optional_uint(primary.get('collateral_amount_raw'))
            after, delta, after_collateral = 0, before, 0
            support['pre_collateral_basis'] = 'observed pre-liquidation stored collateral'
            support['post_collateral_basis'] = 'derived zero after terminal deletion'
            record['full_close'] = True
        else:
            matches = [r for r in companions if r.get('log_index') == primary['log_index'] + 1
                       and r.get('position_key') == primary['position_key']
                       and r['event_name'] in ('UpdatePosition', 'ClosePosition')]
            if len(matches) != 1:
                raise ValueError('missing_or_ambiguous_following_state_pair')
            state = matches[0]
            support['state'] = state
            support['state_payload_versions'] = variants.get(state['source_identity'], [])
            _native(state)
            if (_slot(state) != slot or state['block_hash'] != primary['block_hash']
                    or state['transaction_hash'] != primary['transaction_hash']
                    or state['block_number'] != primary['block_number']
                    or state['transaction_index'] != primary['transaction_index']
                    or state['timestamp_seconds'] != primary['timestamp_seconds']):
                raise ValueError('state_pair_native_identity_or_time_mismatch')
            if state['source_identity'] in conflicts:
                raise ValueError('conflicting_state_payload_versions')
            stored = _uint(state.get('source_size_usd_raw'), 'state_size')
            delta = _uint(primary.get('size_delta_usd_raw'), 'size_delta')
            after_collateral = _optional_uint(state.get('collateral_amount_raw'))
            support['post_collateral_basis'] = 'observed Update collateral' if state['event_name'] == 'UpdatePosition' else 'derived zero after Close deletion; raw Close fields preserved'
            if primary['event_name'] == 'IncreasePosition':
                if state['event_name'] != 'UpdatePosition' or stored < delta or stored == 0:
                    raise ValueError('invalid_increase_state_equation')
                before, after = stored - delta, stored
                values = _values(primary)
                gross = _optional_uint(primary.get('collateral_delta_raw'))
                fee = _optional_uint(values.get('fee'))
                record['gross_input_usd'] = _usd(gross)
                if after_collateral is not None and gross is not None and fee is not None:
                    inferred = after_collateral - gross + fee
                    if inferred < 0:
                        support['context_issues'].append('negative_inferred_pre_collateral')
                        before_collateral = None
                    elif before_collateral is not None and before_collateral != inferred:
                        support['context_issues'].append('collateral_context_disagrees_with_previous_state')
                        before_collateral = None
                    else:
                        before_collateral = inferred
                        support['pre_collateral_basis'] = 'calculated post collateral minus gross addition plus observed combined Increase fee'
            elif state['event_name'] == 'ClosePosition':
                if delta <= 0 or stored != delta:
                    raise ValueError('close_size_must_equal_decrease_delta')
                before, after, after_collateral = stored, 0, 0
                record['full_close'] = True
            else:
                before, after = stored + delta, stored
                if stored <= 0:
                    raise ValueError('partial_update_has_nonpositive_remaining_size')
            if delta == 0:
                record['kind'] = 'context'
        if previous and previous.get('size') is not None and previous['size'] != before:
            raise ValueError('size_continuity_disagrees_with_previous_state')
        record.update(pre_size_raw=str(before), post_size_raw=str(after), delta_size_raw=str(delta),
                      source_pre_collateral_raw=str(before_collateral) if before_collateral is not None else None,
                      source_post_collateral_raw=str(after_collateral) if after_collateral is not None else None,
                      collateral_usd=_usd(after_collateral), source_ratio=_ratio(after, after_collateral))
        if support['pre_collateral_basis'] == 'unknown' and previous and before_collateral is not None:
            support['pre_collateral_basis'] = 'previous retained same-slot state'
        support['ratio_undefined_reason'] = 'zero_collateral' if after_collateral == 0 else 'unknown_collateral' if after_collateral is None else None
    except (ValueError, KeyError, TypeError) as exc:
        record['valid'], record['issue'] = False, str(exc)
    record['raw_evidence_json'] = _canonical(support)
    return record


def _rows(connection, sql, parameters=()):
    cursor = connection.execute(sql, parameters)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _write_outputs(destination, result):
    import pyarrow as pa
    import pyarrow.parquet as pq
    destination.mkdir(parents=True, exist_ok=False)
    record_schema = pa.schema([
        (key, pa.int64() if key in {'side', 'source_time_ms', 'block', 'tx_index', 'log_index'} else
         pa.bool_() if key in {'full_close', 'valid', 'is_primary_source_action'} else pa.string())
        for key in ('window_id', 'source_id', 'payload_sha256', 'account', 'protocol', 'asset', 'side', 'slot',
                    'source_time_ms', 'block', 'tx_index', 'log_index', 'block_hash', 'transaction_hash',
                    'pre_size_raw', 'post_size_raw', 'delta_size_raw', 'kind', 'full_close', 'valid', 'issue',
                    'source_pre_collateral_raw', 'source_post_collateral_raw', 'collateral_unit',
                    'collateral_token', 'collateral_usd', 'source_ratio', 'gross_input_usd',
                    'source_event_name', 'is_primary_source_action', 'raw_evidence_json')])
    pq.write_table(pa.Table.from_pylist(result['records'], schema=record_schema), destination/'records.parquet', compression='zstd')
    for name in ('anchors', 'diagnostics', 'inputs'):
        (destination/(name+'.json')).write_text(json.dumps(result[name], indent=2, sort_keys=True)+'\n')


def extract(root: Path, manifest: dict, windows: list[dict], out: Path, *, limits=None) -> dict:
    """Extract all V1 BTC/ETH actions for bounded account windows, plus carry-in anchors.

    ``collateral_usd``/``source_ratio`` describe the post-operation source state;
    exact pre/post amounts and the mixed-phase terminal raw values stay separate.
    Only adapter audit files under ``out/v1`` are written. No source/network calls.
    """
    import duckdb
    import pyarrow.parquet as pq
    from .limits import adapter_limits
    caps = adapter_limits(limits)
    # Whole account histories (study profile) can hold far more state rows per window than the pilot.
    selected_cap = MAX_SELECTED_ROWS if caps['profile'] != 'study' else max(MAX_SELECTED_ROWS, 8*caps['primary_actions_per_window'])
    root, out = Path(root).resolve(), Path(out).resolve()
    if out == root or root in out.parents:
        raise ValueError('Pilot output must be outside the source dataset')
    if (out/'v1').exists():
        raise FileExistsError('Refusing to replace prior V1 pilot outputs')
    if len({w['account'].lower() for w in windows}) > caps['accounts'] or len(windows) > caps['accounts']*caps['windows_per_account']:
        raise ValueError('Pilot account/window bounds exceeded')
    ids = set(); per_account = defaultdict(int)
    for w in windows:
        if w['id'] in ids or not ADDRESS.fullmatch(w['account'].lower()):
            raise ValueError('Invalid or duplicate pilot window identity')
        ids.add(w['id']); per_account[w['account'].lower()] += 1
        if per_account[w['account'].lower()] > caps['windows_per_account'] or any(type(w[k]) is not int for k in ('start_ms', 'end_ms')) or not 0 < w['end_ms']-w['start_ms'] <= caps['days_per_window']*86400000:
            raise ValueError('Pilot window time/count bounds exceeded')
    inputs=[]
    for part in manifest['files']:
        if part.get('protocol') != 'v1' or part.get('table') != 'vault_events':
            continue
        path = (root/part['path']).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError('Manifest input escapes dataset or is absent')
        if _sha(path) != part['sha256'] or pq.ParquetFile(path).metadata.num_rows != part['rows']:
            raise ValueError('V1 prepared input hash/row count differs')
        inputs.append({**part, 'hash_verified': True})
    result={'records':[], 'anchors':[], 'diagnostics':[], 'inputs':inputs}
    if not inputs:
        for w in windows:
            result['diagnostics'].append({'window_id':w['id'],'issue':'no_manifest_listed_v1_parts','severity':'error'})
        _write_outputs(out/'v1', result)
        return result
    connection=duckdb.connect()
    connection.execute("SET memory_limit=?", [str(caps['memory_gib'])+'GB'])
    connection.execute('SET threads=4')
    connection.execute("SET max_temp_directory_size='0B'")
    connection.read_parquet([str(root/x['path']) for x in inputs], hive_partitioning=False).create_view('v1')
    # One batch scan of primary/state fields and carry-in candidates. This
    # preserves per-window equations while avoiding 64 repeated population reads.
    connection.execute('CREATE TEMP TABLE windows(window_id VARCHAR,account VARCHAR,start_ms BIGINT,end_ms BIGINT)')
    if windows:
        connection.executemany('INSERT INTO windows VALUES (?,?,?,?)', [(w['id'],w['account'].lower(),w['start_ms'],w['end_ms']) for w in windows])
    connection.execute('''CREATE TEMP TABLE selected_all AS SELECT w.window_id,p.* FROM v1 p JOIN windows w
         ON p.account=w.account AND ((p.timestamp_seconds*1000>=w.start_ms AND p.timestamp_seconds*1000<w.end_ms) OR p.timestamp_seconds IS NULL)
         WHERE p.asset IN ('BTC','ETH') AND p.event_name IN ('IncreasePosition','DecreasePosition','LiquidatePosition','UpdatePosition','ClosePosition','UpdatePnl')
         ORDER BY w.window_id''')
    connection.execute('''CREATE TEMP TABLE prior_all AS SELECT * EXCLUDE(rn) FROM (
         SELECT w.window_id,p.*,row_number() OVER(PARTITION BY w.window_id,json_extract_string(p.source_values_json,'$.contract'),p.position_key
           ORDER BY p.block_number DESC,p.transaction_index DESC,p.log_index DESC) rn
         FROM v1 p JOIN windows w ON p.account=w.account AND p.timestamp_seconds*1000<w.start_ms
         WHERE p.asset IN ('BTC','ETH') AND p.event_name IN ('UpdatePosition','ClosePosition','LiquidatePosition')) WHERE rn=1
         ORDER BY window_id''')
    connection.execute('''CREATE TEMP TABLE fee_all AS SELECT * FROM v1 WHERE
         transaction_hash IN (SELECT DISTINCT transaction_hash FROM selected_all WHERE event_name IN ('IncreasePosition','DecreasePosition','LiquidatePosition'))
         AND event_name IN ('CollectMarginFees','CollectSwapFees')''')
    total=0
    try:
        for w0 in windows:
            w={**w0,'account':w0['account'].lower()}
            first_record, first_anchor = len(result['records']), len(result['anchors'])
            selected=_rows(connection, 'SELECT * EXCLUDE(window_id) FROM selected_all WHERE window_id=? LIMIT ?',
                           (w['id'],selected_cap+1))
            if len(selected)>selected_cap:
                raise ValueError('Bounded V1 selected-row cap exceeded')
            selected,conflicts,variants=_unique(selected)
            primary=[r for r in selected if r['event_name'] in PRIMARY]
            total+=len(primary)
            window_cap = MAX_PRIMARY_PER_WINDOW if limits is None else caps['primary_actions_per_window']
            total_cap = MAX_PRIMARY_TOTAL if limits is None else caps['primary_actions_total']
            if len(primary)>window_cap or total>total_cap:
                raise ValueError('V1 primary action cap exceeded, before scenario replication')
            anchor_rows=_rows(connection, 'SELECT * EXCLUDE(window_id) FROM prior_all WHERE window_id=? LIMIT ?',
                             (w['id'],MAX_ANCHORS_PER_WINDOW+1))
            if len(anchor_rows)>MAX_ANCHORS_PER_WINDOW:
                raise ValueError('Bounded V1 anchor cap exceeded')
            previous={}
            for row in anchor_rows:
                try:
                    if (row.get('value_versions') or 1)>1:
                        raise ValueError('conflicting_anchor_versions')
                    slot,size,collateral=_state(row)
                    anchor={'window_id':w['id'],'account':w['account'],'protocol':'v1','slot':slot,
                            'size_raw':str(size),'collateral_raw':str(collateral) if collateral is not None else None,
                            'source_id':row['source_identity'],'time_ms':row['timestamp_seconds']*1000,
                            'block':row['block_number'],'tx_index':row['transaction_index'],'log_index':row['log_index'],
                            'raw_evidence_json':_canonical(row),'basis':'latest observed pre-window same-slot state'}
                    result['anchors'].append(anchor)
                    previous[slot]={'size':size,'collateral':collateral,'source_id':row['source_identity'],
                                    'time_ms':row['timestamp_seconds']*1000,'raw':row}
                except (ValueError,TypeError,KeyError) as exc:
                    result['diagnostics'].append({'window_id':w['id'],'source_id':row['source_identity'],
                                                  'issue':'unusable_pre_window_anchor:'+str(exc),'severity':'warning'})
            txs=sorted({r['transaction_hash'] for r in primary if r.get('transaction_hash')})
            fee_rows=[]
            if txs:
                fee_rows=_rows(connection, '''SELECT * FROM fee_all WHERE transaction_hash IN (SELECT unnest(?))
                    AND event_name IN ('CollectMarginFees','CollectSwapFees') LIMIT ?''', (txs,selected_cap+1))
                if len(fee_rows)>selected_cap:
                    raise ValueError('Bounded V1 fee-context cap exceeded')
            fee_rows,_,_=_unique(fee_rows)
            by_tx=defaultdict(list)
            for row in selected+fee_rows:
                by_tx[row.get('transaction_hash')].append(row)
            paired_states=set()
            for row in primary:
                try: slot=_slot(row)
                except ValueError: slot=None
                record=_record(w,row,by_tx[row.get('transaction_hash')],previous.get(slot),conflicts,variants)
                support=json.loads(record['raw_evidence_json'])
                if support['state']:
                    paired_states.add(support['state']['source_identity'])
                result['records'].append(record)
                if record['valid']:
                    previous[record['slot']]={'size':int(record['post_size_raw']),
                        'collateral':int(record['source_post_collateral_raw']) if record['source_post_collateral_raw'] is not None else None,
                        'source_id':row['source_identity'],'time_ms':record['source_time_ms'],
                        'raw':support['state'] or row}
                else:
                    previous.pop(slot,None)
                    result['diagnostics'].append({'window_id':w['id'],'source_id':record['source_id'],
                        'source_time_ms':record['source_time_ms'],'issue':record['issue'],'severity':'error'})
                for issue in support['context_issues']:
                    result['diagnostics'].append({'window_id':w['id'],'source_id':record['source_id'],
                                                  'issue':issue,'severity':'context_warning'})
            for row in selected:
                if row['event_name'] in ('UpdatePosition','ClosePosition') and row['source_identity'] not in paired_states:
                    orphan=_record(w,row,[],None,conflicts,variants)
                    orphan.update(kind='context',valid=False,issue='unpaired_state_without_primary',is_primary_source_action=False)
                    result['records'].append(orphan)
                    result['diagnostics'].append({'window_id':w['id'],'source_id':row['source_identity'],
                        'source_time_ms':orphan['source_time_ms'],'issue':orphan['issue'],'severity':'error'})
            # This window's anchors and records are the ones appended during its iteration.
            anchors=result['anchors'][first_anchor:]
            result['diagnostics'].append({'window_id':w['id'],'severity':'info','issue':'window_source_summary',
                'primary_actions':len(primary),'zero_delta_context_actions':sum(r['kind']=='context' and r['is_primary_source_action'] for r in result['records'][first_record:]),
                'pre_window_observed_slots':len(anchors),'pre_window_positive_slots':sum(int(a['size_raw'])>0 for a in anchors),
                'source_account_flatness':'unknown; absence of positive anchors does not prove complete account flatness'})
    finally:
        connection.close()
    result['records'].sort(key=lambda r:(r['window_id'],r['source_time_ms'] if r['source_time_ms'] is not None else -1,
                                         r['block'] if r['block'] is not None else -1,
                                         r['tx_index'] if r['tx_index'] is not None else -1,
                                         r['log_index'] if r['log_index'] is not None else -1,r['source_id']))
    result['anchors'].sort(key=lambda a:(a['window_id'],a['slot']))
    _write_outputs(out/'v1',result)
    return result
