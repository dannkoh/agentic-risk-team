"""Plan candidate account/GMX token boundaries from evidenced monthly exposures.

No wallet-wide token scan. Only observed eligible account/token/GMX-counterparty
combinations become filters. Query completion remains separate from cash roles,
historical deployments, initial balances and native ETH delivery.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import gzip
import json
import re

from gmx_local_store import canonical, digest, read_json, utcnow

ADDRESS = re.compile(r'0x[0-9a-fA-F]{40}')


def epoch(value):
    return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())


def checked_file(root, item):
    file = (Path(root) / item['path']).resolve()
    if not file.is_relative_to(Path(root).resolve()):
        raise ValueError('Transfer planning source escapes dataset root')
    if digest(file.read_bytes()) != item['sha256']:
        raise ValueError('Transfer planning source checksum mismatch: ' + item['path'])
    return file


def scope_month(config, timestamp):
    if isinstance(timestamp, bool) or not isinstance(timestamp, int) or timestamp < 0:
        return None
    stop = epoch(config['followup_end_exclusive_utc'])
    if timestamp >= stop:
        raise ValueError('Transfer exposure outside frozen followup')
    when = datetime.fromtimestamp(timestamp, timezone.utc)
    lo = int(when.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())
    hi = int(datetime(when.year + (when.month == 12), when.month % 12 + 1, 1, tzinfo=timezone.utc).timestamp())
    for cut in (epoch(config['study_start_utc']), epoch(config['study_end_exclusive_utc']), stop):
        if lo < cut <= timestamp: lo = cut
        if timestamp < cut < hi: hi = cut
    return lo, hi


def block_bound(root, timestamp):
    if timestamp == 0:
        return 0, None
    path = Path(root) / f'checkpoints/blocks/{timestamp}.json'
    item = read_json(path)
    if not item:
        return None, str(path)
    if item.get('timestamp') != timestamp or type(item.get('block')) is not int or item['block'] < 0:
        raise ValueError('Invalid verified timestamp/block boundary')
    from gmx_local_v1 import RPC_URL
    proofs = []
    def header(field, number):
        ref = item.get(field)
        if not ref:
            return None
        if not isinstance(ref, str):
            raise ValueError('Invalid block boundary proof reference')
        file = (Path(root) / ref).resolve()
        if not file.is_relative_to(Path(root).resolve()):
            raise ValueError('Block boundary proof escapes dataset root')
        if not file.exists():
            return None
        raw = file.read_bytes()
        try:
            envelope = json.loads(gzip.decompress(raw))
        except (OSError, ValueError) as exc:
            raise ValueError('Invalid retained block boundary envelope') from exc
        request = {'jsonrpc':'2.0', 'id':1, 'method':'eth_getBlockByNumber', 'params':[hex(number), False]}
        fingerprint = digest(canonical({'url':RPC_URL, 'method':'POST', 'payload':request}).encode())
        if (envelope.get('success') is not True or envelope.get('status') != 200
                or envelope.get('truncated') is not False or envelope.get('method') != 'POST'
                or envelope.get('url') != RPC_URL or canonical(envelope.get('request')) != canonical(request)
                or envelope.get('request_fingerprint') != fingerprint):
            raise ValueError('Block boundary proof request binding differs')
        body = envelope.get('body')
        if (not isinstance(body, str) or digest(body.encode()) != envelope.get('body_sha256')
                or len(body.encode()) != envelope.get('response_bytes')):
            raise ValueError('Block boundary proof response checksum/size differs')
        response = json.loads(body)
        if (not isinstance(response, dict) or response.get('jsonrpc') != '2.0'
                or type(response.get('id')) is not int or response['id'] != 1
                or 'error' in response or not isinstance(response.get('result'), dict)):
            raise ValueError('Invalid block boundary RPC result envelope')
        value = response['result']
        for key in ('number','timestamp'):
            if not isinstance(value.get(key), str) or not re.fullmatch(r'0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)', value[key]):
                raise ValueError('Invalid block boundary header quantity')
        for key in ('hash','parentHash'):
            if not isinstance(value.get(key), str) or not re.fullmatch(r'0x[0-9a-fA-F]{64}', value[key]):
                raise ValueError('Invalid block boundary header hash')
        if int(value['number'], 16) != number:
            raise ValueError('Block boundary header height differs from request')
        proofs.append({'source_ref':ref, 'source_sha256':digest(raw)})
        return value
    current = header('header_ref', item['block'])
    previous = header('preceding_header_ref', item['block'] - 1) if item['block'] else None
    if current is None or (item['block'] and previous is None):
        return None, str(path)
    if (int(current['timestamp'],16) < timestamp
            or previous is not None and (int(previous['timestamp'],16) >= timestamp
                 or current['parentHash'].lower() != previous['hash'].lower())):
        raise ValueError('Block boundary header linkage/timestamp proof differs')
    return item['block'], {'source_ref':str(path.relative_to(root)), 'source_sha256':digest(path.read_bytes()),
                          'header_proofs':proofs}


def members(store, tasks):
    """Read committed position evidence and return unique eligible query members."""
    import pyarrow.parquet as pq
    from gmx_local_v1 import VAULT
    from gmx_local_v2 import market_definitions, _resolve
    cohort = read_json(store.root / 'manifests/cohort-discovery.json', {})
    if cohort.get('journal_status') != 'complete':
        raise ValueError('Transfer planner requires completed cohort discovery manifest')
    account_part = cohort['accounts_table']
    account_file = checked_file(store.root, account_part)
    cohort_ref = {'source_ref':account_part['path'], 'source_sha256':account_part['sha256'],
                  'evidence_role':'observed_cohort_membership', 'cohort_snapshot_id':cohort['snapshot_id']}
    pf = pq.ParquetFile(account_file)
    account_field = next((name for name in ('account_canonical','account') if name in pf.schema_arrow.names), None)
    if account_field is None:
        raise ValueError('Cohort account table lacks canonical account identity')
    eligible = {row[account_field].lower() for batch in pf.iter_batches(columns=[account_field]) for row in batch.to_pylist()}
    mapping = market_definitions(store.config, store.root / 'manifests/schemas/v2-preflight')
    markets = {row['id'].lower(): row for row in mapping}
    mapping_refs = []
    if markets:
        mapping_paths = [_resolve(store.root / 'manifests/schemas/v2-preflight', 'market-status.response.json.gz',
                                  store.config.get('v2_market_mapping_path'))]
        mapping_paths += [Path(value).expanduser().resolve() for value in store.config.get('v2_historical_market_paths', [])]
        for file in mapping_paths:
            file = Path(file).resolve()
            if not file.is_relative_to(store.root.resolve()):
                raise ValueError('Transfer market mapping must be retained inside dataset root')
            mapping_refs.append({'source_ref':str(file.relative_to(store.root)), 'source_sha256':digest(file.read_bytes()),
                                 'evidence_role':'candidate_v2_market_mapping_not_deployment_proof'})
    found, gaps, scanned = {}, Counter(), Counter()
    source_inputs = {}
    boundaries = {}
    def boundary(timestamp):
        if timestamp not in boundaries:
            boundaries[timestamp] = block_bound(store.root, timestamp)
        return boundaries[timestamp]
    wanted = ('account','account_canonical','collateralToken','collateralTokenAddress','collateral_token',
              'market','marketAddress','market_canonical','timestamp','source_timestamp_seconds',
              'source_entity_id','source_id','id','event_name','abi_status')
    for task in tasks:
        if (task.get('protocol'), task.get('entity')) not in (('v1','vaultLogs'),('v2','positionChanges')):
            continue
        cp = read_json(store.root / store.checkpoint_path(task), {})
        if cp.get('pages') and cp.get('task_fingerprint') != digest(canonical(task).encode()):
            raise ValueError('Transfer source checkpoint task fingerprint differs')
        for page in cp.get('pages', []):
            for part in page.get('parquet_parts', []):
                if part['path'] in source_inputs:
                    continue
                file = checked_file(store.root, part)
                source_inputs[part['path']] = part['sha256']
                pf = pq.ParquetFile(file)
                columns = [name for name in wanted if name in pf.schema_arrow.names]
                for batch in pf.iter_batches(columns=columns, batch_size=8192):
                    for row in batch.to_pylist():
                        scanned[task['protocol']] += 1
                        account = row.get('account_canonical') or row.get('account')
                        if not isinstance(account, str) or account.lower() not in eligible:
                            continue
                        account = account.lower()
                        token = row.get('collateralToken') or row.get('collateralTokenAddress') or row.get('collateral_token')
                        if not isinstance(token, str) or not ADDRESS.fullmatch(token):
                            gaps['eligible_rows_without_collateral_token'] += 1; continue
                        token = token.lower()
                        if task['protocol'] == 'v1':
                            if row.get('abi_status') != 'matched-retained-historical-signature':
                                gaps['v1_unverified_decoding'] += 1; continue
                            counterparty = VAULT.lower()
                            # This source query is already an exact native monthly
                            # interval. Its dates are scope, not fabricated row time.
                            lo, hi = task.get('start'), task.get('end')
                        else:
                            counterparty = row.get('market_canonical') or row.get('market') or row.get('marketAddress')
                            if not isinstance(counterparty, str) or counterparty.lower() not in markets:
                                gaps['unmapped_v2_market'] += 1; continue
                            counterparty = counterparty.lower()
                            bounds = scope_month(store.config, row.get('timestamp') or row.get('source_timestamp_seconds'))
                            if bounds is None:
                                gaps['v2_missing_native_or_source_time'] += 1; continue
                            lo, hi = bounds
                        if type(lo) is not int or type(hi) is not int or not 0 <= lo < hi:
                            gaps['missing_source_scope_bounds'] += 1; continue
                        a, a_ref = boundary(lo)
                        b, b_ref = boundary(hi)
                        if a is None or b is None:
                            gaps['missing_verified_month_block_boundaries'] += 1; continue
                        key = (task['protocol'], token, counterparty, lo, hi, a, b, account)
                        if key in found:
                            continue
                        evidence = {'source_ref':part['path'], 'source_sha256':part['sha256'],
                                    'source_id':row.get('source_id') or row.get('source_entity_id') or row.get('id')}
                        found[key] = {'protocol':task['protocol'], 'token':token, 'counterparty':counterparty,
                            'account':account, 'start':lo, 'end':hi, 'from_block':a, 'to_block_exclusive':b,
                            'evidence_refs':[evidence,cohort_ref] + [ref for ref in (a_ref,b_ref) if ref]
                                + [proof for ref in (a_ref,b_ref) if ref for proof in ref.get('header_proofs',[])]
                                + (mapping_refs if task['protocol']=='v2' else []),
                            'account_role':'observed_gmx_position_account',
                            'counterparty_role':'candidate_v1_vault' if task['protocol']=='v1' else 'candidate_v2_market',
                            'source_timestamp_is_not_native_header_time':True}
    return list(found.values()), {'cohort_snapshot':cohort['snapshot_id'], 'canonical_accounts':len(eligible),
        'cohort_source':account_part, 'scanned_rows':dict(scanned), 'input_parts':source_inputs,
        'v2_market_mapping_sources':mapping_refs,
        'missing_inputs':dict(gaps), 'candidate_account_token_counterparty_month_members':len(found),
        'complete_cash_history':False, 'historical_deployment_applicability_verified':False}


def group_key(value):
    return tuple(value[key] for key in ('protocol','token','counterparty','start','end','from_block','to_block_exclusive'))


def extend(store, tasks):
    """Freeze only previously unassigned monthly account members into <=100 batches."""
    import gmx_local_transfers as transfers
    stop = epoch(store.config['followup_end_exclusive_utc'])
    upper, _ = block_bound(store.root, stop)
    if upper is None:
        raise ValueError('Transfer planner requires verified frozen end block')
    config = {**store.config, 'frozen_end_block_exclusive':upper}
    from gmx_local_store import read_journal
    path = 'manifests/transfer-boundary-anchors.jsonl'
    anchors = {}
    verified_refs = {}
    for item in read_journal(store.root / path, store):
        anchor = item['anchor']
        ident = digest(canonical({k:v for k,v in anchor.items() if k != 'evidence_refs'}).encode())
        if item['id'] != ident or ident in anchors and canonical(anchors[ident]) != canonical(item):
            raise ValueError('Transfer frozen anchor identity differs')
        # Authenticate the entire durable replay set before any task assignment.
        for ref in anchor.get('evidence_refs', []):
            pair = (ref['source_ref'],ref['source_sha256'])
            if pair not in verified_refs:
                checked_file(store.root, {'path':pair[0], 'sha256':pair[1]})
                verified_refs[pair] = True
        anchors[ident] = item
    known = {task['id']:task for task in tasks}
    added = 0
    def schedule(anchor):
        nonlocal added
        for task in transfers.tasks(config, [anchor]):
            if task['id'] not in known:
                store.append('manifests/related-tasks.jsonl', task)
                tasks.append(task); known[task['id']] = task; added += 1
    # Recover each original frozen batch before assigning any newly discovered
    # accounts. A partial two-direction write must never trigger regrouping.
    for item in anchors.values():
        schedule(item['anchor'])
    candidates, summary = members(store, tasks)
    prior = defaultdict(set)
    for task in tasks:
        if task.get('source_module') != 'gmx_local_transfers':
            continue
        anchor = {**task, 'token':task['address']}
        prior[(group_key(anchor), task['direction'])].update(anchor['accounts'])
    groups = defaultdict(list)
    for member in candidates:
        groups[group_key(member)].append(member)
    proposals = []
    for key, values in sorted(groups.items()):
        by_account = {item['account']:item for item in values}
        # Assign both directions together. A crash before the second task is
        # durable is recovered by replaying that original frozen batch below.
        assigned = set.intersection(*(prior[(key, direction)] for direction in transfers.DIRECTIONS))
        fresh = sorted(set(by_account) - assigned)
        for offset in range(0, len(fresh), 100):
            accounts = fresh[offset:offset+100]
            anchor = {k:v for k,v in by_account[accounts[0]].items() if k not in ('account','evidence_refs')}
            anchor['accounts'] = accounts
            refs = {canonical(ref):ref for account in accounts for ref in by_account[account]['evidence_refs']}
            anchor['evidence_refs'] = [refs[name] for name in sorted(refs)]
            proposals.append(anchor)
    # Frozen anchor journal precedes both task writes, enabling exact crash replay.
    for anchor in proposals:
        ident = digest(canonical({k:v for k,v in anchor.items() if k != 'evidence_refs'}).encode())
        if ident not in anchors:
            item = {'id':ident, 'anchor':anchor}
            store.append(path, item); anchors[ident] = item
        schedule(anchors[ident]['anchor'])
    summary.update(planned_at_utc=utcnow(), journalled_anchor_batches=len(anchors), newly_journalled_queries=added,
                   query_scope='observed_position_account_token_counterparty_months_only',
                   broader_escrow_custody_claim_refund_and_native_delivery_coverage=False)
    store.save('manifests/transfer-boundary-plan.json', summary)
    return tasks, summary
