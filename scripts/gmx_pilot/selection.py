"""Predeclared, outcome-independent source-activity sampling for validation.

This scans source metadata, not portfolios or economic outcomes. Rules and input
pins are saved before the candidate query; candidates before final selection.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import time

DAY = 86400000
SEED = 'gmx-accounting-validation-20260918-v1'
STUDY_START = 1631491200000
STUDY_END = 1789257600000
DEFAULT_LIMITS = dict(accounts=8, windows_per_account=2, days_per_window=30,
                      primary_actions_per_window=2000, primary_actions_total=20000,
                      memory_gib=4)
EXPANDED_LIMITS = dict(accounts=64, windows_per_account=1, days_per_window=30,
                       primary_actions_per_window=5000, primary_actions_total=100000,
                       memory_gib=16)


def adapter_limits(value=None):
    """Expanded bounds must be explicit; original no-argument defaults remain."""
    result = dict(DEFAULT_LIMITS)
    for k, v in (value or {}).items():
        if k not in result:
            raise ValueError('unknown_adapter_limit:' + k)
        if type(v) is not int or v <= 0:
            raise ValueError('invalid_adapter_limit:' + k)
        result[k] = v
    # Combined runner may include original eight accounts/20k observations in
    # addition to the separately enforced 64-account/100k expanded sample.
    hard = dict(accounts=72, windows_per_account=2, days_per_window=30,
                primary_actions_per_window=5000, primary_actions_total=120000, memory_gib=32)
    if any(result[k] > hard[k] for k in hard):
        raise ValueError('adapter_limit_exceeds_authorized_expansion')
    return result


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024**2), b''): h.update(b)
    return h.hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n')


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


def candidate_rank(row, seed=SEED):
    structural = (row['assets'] == 2, row['directions'] == 2, row['positions'] >= 2,
                  row['increases'] > 0 and row['reductions'] > 0,
                  row['closes'] > 0 and row['increases'] > row['positions'])
    digest = hashlib.sha256(f"{seed}|{row['account']}|{row['start_ms']}".encode()).hexdigest()
    return (-sum(structural), digest)


def choose(candidates, seed=SEED, quotas=None, excluded=()):
    """Round-robin calendar year/protocol cells; one window per new account."""
    quotas = quotas or {'high': 40, 'medium': 16, 'low': 8}
    used = set(excluded); selected = []
    for tier, quota in quotas.items():
        cells = defaultdict(list)
        for row in candidates:
            if row['activity_tier'] == tier:
                cells[(row['year'], row['protocol_mix'])].append(row)
        cells = {k: deque(sorted(v, key=lambda r: candidate_rank(r, seed))) for k, v in cells.items()}
        keys = sorted(cells)
        accepted = 0
        while accepted < quota:
            changed = False
            for key in keys:
                q = cells[key]
                while q and q[0]['account'] in used: q.popleft()
                if q and accepted < quota:
                    row = q.popleft(); used.add(row['account']); selected.append(row)
                    accepted += 1; changed = True
            if not changed: break
    # A missing tier quota is filled by the same deterministic source ranking,
    # never by economic outcomes or later reconstruction success.
    target = sum(quotas.values())
    remaining = sorted((r for r in candidates if r['account'] not in used),
                       key=lambda r: ({'high': 0, 'medium': 1, 'low': 2}[r['activity_tier']], candidate_rank(r, seed)))
    for row in remaining:
        if len(selected) >= target: break
        if row['account'] not in used:
            selected.append(row); used.add(row['account'])
    return selected


def select(root, manifest, original_config, out, *, seed=SEED):
    import duckdb
    import pyarrow.parquet as pq
    root, out = Path(root).resolve(), Path(out).resolve()
    if out == root or root in out.parents: raise ValueError('selection_output_inside_dataset')
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    excluded = sorted({w['account'].lower() for w in original_config['windows']})
    rules = {'schema_version': 1, 'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
             'seed': seed, 'excluded_original_accounts': excluded,
             'study_start_ms': STUDY_START, 'study_end_ms': STUDY_END,
             'candidate_windows': 'Calendar month start (clipped to study start), ending at earliest next month, 30 days, or study end. No source action inside retained bounds is discarded.',
             'activity_tiers_nonzero_source_actions': {'high': '>=300', 'medium': '50..299', 'low': '5..49'},
             'tier_quotas': {'high': 40, 'medium': 16, 'low': 8},
             'ranking': 'Within each tier: round-robin ascending (year, protocol mix); descending count of five structural booleans, then SHA256(seed|account|start_ms). One distinct account; quotas lacking candidates use deterministic ranked spillover.',
             'structural_booleans': ['both BTC and ETH', 'both directions', 'at least two protocol/market/position-key slots', 'increases and reductions', 'close evidence plus more increases than slots (reopen opportunity, not a verified lifecycle)'],
             'shortening': 'If over 2000 primary observations, end immediately before timestamp of 2001st primary, preserving whole timestamp groups. This conservative work target is below the authorized 5000 hard bound.',
             'overall_bound': 'Stop accepting selected windows if their combined exact primary counts would exceed 100000; report any selected unusable/budget-limited window, do not replace it.',
             'reconstruction_failures': 'Selected difficult windows remain selected and are reported; no outcome-dependent replacements.',
             'forbidden_selection_inputs': ['PnL', 'fees', 'collateral amounts', 'price returns', 'capital/admission/maintenance results', 'simulated outcomes'],
             'generation': manifest['generation'], 'implementation_sha256': sha(Path(__file__)),
             'limits': EXPANDED_LIMITS,
             'resources': {'duckdb_memory_gib': 16, 'threads': 4, 'maximum_spill_bytes': 4 * 1024**3}}
    save(out/'rules.json', rules)  # Before reading activity or any outcomes.
    inputs = []
    for f in manifest['files']:
        if (f.get('protocol'), f.get('table')) not in (('v1','vault_events'), ('v2','position_changes')): continue
        path = (root/f['path']).resolve()
        if root not in path.parents or sha(path) != f['sha256'] or pq.ParquetFile(path).metadata.num_rows != f['rows']:
            raise ValueError('selection_source_integrity_failure:' + f['path'])
        inputs.append(dict(f, hash_verified=True))
    save(out/'inputs.json', inputs)
    disk = shutil.disk_usage(out)
    spill = min(4*1024**3, disk.free-max(399043633152, disk.total//5)-1024**3)
    if spill <= 0: raise ValueError('insufficient_selection_spill_reserve')
    con = duckdb.connect()
    try:
        con.execute("SET memory_limit='16GB'"); con.execute('SET threads=4')
        con.execute("SET TimeZone='UTC'")
        con.execute('SET temp_directory=?', [str(out/'spill')]); con.execute('SET max_temp_directory_size=?', [str(spill)+'B'])
        con.read_parquet([str(root/f['path']) for f in inputs], hive_partitioning=False).create_view('source')
        con.execute('CREATE TEMP TABLE excluded(account VARCHAR)')
        con.executemany('INSERT INTO excluded VALUES (?)', [(a,) for a in excluded])
        # Only structural columns are read. Size strings are used solely to
        # distinguish zero-delta context, never to select profitable positions.
        sql = '''CREATE TEMP TABLE base AS
          SELECT account,protocol,asset,is_long,source_identity,position_key,market,event_name,
                 timestamp_seconds*1000 AS t,
                 greatest(epoch_ms(date_trunc('month',to_timestamp(timestamp_seconds))), ?)::BIGINT AS start_ms,
                 least(epoch_ms(date_trunc('month',to_timestamp(timestamp_seconds))+INTERVAL 1 MONTH),
                       greatest(epoch_ms(date_trunc('month',to_timestamp(timestamp_seconds))),?)+30::BIGINT*86400000,?)::BIGINT AS end_ms,
                 (protocol='v2' OR event_name IN ('IncreasePosition','DecreasePosition','LiquidatePosition')) AS primary_action,
                 (event_name='LiquidatePosition' OR (size_delta_usd_raw IS NOT NULL AND size_delta_usd_raw<>'0')) AS exposure,
                 event_name IN ('IncreasePosition','increase') AS increase_action,
                 event_name IN ('DecreasePosition','decrease','LiquidatePosition') AS reduction_action,
                 (event_name IN ('ClosePosition','LiquidatePosition') OR (protocol='v2' AND event_name='decrease' AND source_size_usd_raw='0')) AS close_evidence,
                 coalesce(value_versions,1)>1 AS conflicting_versions
          FROM source WHERE account NOT IN (SELECT account FROM excluded) AND asset IN ('BTC','ETH')
             AND timestamp_seconds*1000>=? AND timestamp_seconds*1000<?
             AND ((protocol='v1' AND event_name IN ('IncreasePosition','DecreasePosition','LiquidatePosition','ClosePosition')) OR protocol='v2')
          QUALIFY row_number() OVER(PARTITION BY protocol,source_identity ORDER BY payload_sha256)=1'''
        con.execute(sql, [STUDY_START,STUDY_START,STUDY_END,STUDY_START,STUDY_END])
        con.execute('DELETE FROM base WHERE t>=end_ms')
        candidate_sql = '''SELECT account,start_ms,end_ms,year(to_timestamp(start_ms/1000)) AS year,
           count(*) FILTER(WHERE primary_action) AS primary_actions,
           count(*) FILTER(WHERE primary_action AND exposure) AS exposure_actions,
           count(DISTINCT asset) AS assets,count(DISTINCT is_long) AS directions,
           count(DISTINCT protocol||':'||coalesce(market,'vault')||':'||position_key) AS positions,
           count(*) FILTER(WHERE increase_action) AS increases,count(*) FILTER(WHERE reduction_action) AS reductions,
           count(*) FILTER(WHERE close_evidence) AS closes,
           count(*) FILTER(WHERE conflicting_versions) AS conflicting_observations,
           count(*) FILTER(WHERE primary_action AND protocol='v1') AS v1_primary,
           count(*) FILTER(WHERE primary_action AND protocol='v2') AS v2_primary,
           CASE WHEN count(DISTINCT protocol)=2 THEN 'both' ELSE min(protocol) END AS protocol_mix,
           CASE WHEN count(*) FILTER(WHERE primary_action AND exposure)>=300 THEN 'high'
                WHEN count(*) FILTER(WHERE primary_action AND exposure)>=50 THEN 'medium' ELSE 'low' END AS activity_tier
          FROM base GROUP BY account,start_ms,end_ms HAVING count(*) FILTER(WHERE primary_action AND exposure)>=5'''
        con.execute('CREATE TEMP TABLE candidates AS '+candidate_sql)
        con.execute('COPY candidates TO ? (FORMAT PARQUET, COMPRESSION ZSTD)', [str(out/'candidates.parquet')])
        cur=con.execute('SELECT * FROM candidates'); names=[c[0] for c in cur.description]
        candidates=[dict(zip(names,r)) for r in cur.fetchall()]
        proposed=choose(candidates,seed,excluded=excluded)
        save(out/'proposed-source-windows.json', proposed)  # Before shortened scope counts.
        windows=[]; rejected=[]; total=0
        for rank,c in enumerate(proposed):
            end=c['end_ms'];shortened=False
            if c['primary_actions']>2000:
                ticks=con.execute('SELECT t FROM base WHERE account=? AND start_ms=? AND primary_action ORDER BY t LIMIT 2001', [c['account'],c['start_ms']]).fetchall()
                end=ticks[2000][0];shortened=True
            counts=con.execute('''SELECT count(*) FILTER(WHERE primary_action),count(*) FILTER(WHERE primary_action AND exposure),
                 count(*) FILTER(WHERE primary_action AND protocol='v1'),count(*) FILTER(WHERE primary_action AND protocol='v2'),
                 count(DISTINCT asset),count(DISTINCT is_long),count(DISTINCT protocol||':'||coalesce(market,'vault')||':'||position_key)
                 FROM base WHERE account=? AND t>=? AND t<?''',[c['account'],c['start_ms'],end]).fetchone()
            if end<=c['start_ms'] or counts[0]==0 or total+counts[0]>100000:
                rejected.append(dict(c, reason='no_nonempty_whole_timestamp_prefix_or_overall_budget', proposed_end_ms=end));continue
            w={'id':f"expanded_{rank+1:02d}_{c['year']}_{c['account'][2:10]}", 'account':c['account'],
               'start':iso(c['start_ms']), 'end':iso(end),'start_ms':c['start_ms'],'end_ms':end,
               'selection_rank':rank,'activity_tier':c['activity_tier'],'candidate_protocol_mix':c['protocol_mix'],
               'primary_actions':counts[0],'nonzero_source_actions':counts[1], 'v1_primary':counts[2],'v2_primary':counts[3],
               'assets':counts[4],'directions':counts[5],'positions':counts[6], 'shortened_contiguous_prefix':shortened,
               'original_candidate_end_ms':c['end_ms'], 'starting_convention':'simulated_flat_with_source_carry_in_diagnostics'}
            windows.append(w);total+=counts[0]
        # Exact manifest files that adapters may read: all V1 parts (carry-in),
        # V2 position+metadata months preceding the latest retained window end.
        last=max((w['end_ms'] for w in windows),default=STUDY_START)
        extraction_inputs=[]
        for f in manifest['files']:
            pair=(f.get('protocol'),f.get('table'))
            if pair==('v1','vault_events'): extraction_inputs.append(f)
            elif pair in (('v2','position_changes'),('v2','trade_actions')):
                month=int(datetime(int(f['year']),int(f['month']),1,tzinfo=timezone.utc).timestamp()*1000)
                if month<last:extraction_inputs.append(f)
        selected={'schema_version':1,'rules_sha256':sha(out/'rules.json'),'candidate_sha256':sha(out/'candidates.parquet'),
                  'frozen_at_utc':datetime.now(timezone.utc).isoformat(),'generation':manifest['generation'],
                  'limits':EXPANDED_LIMITS,'windows':windows,'selected_but_unusable':rejected,
                  'summary':{'candidate_account_windows':len(candidates),'candidate_accounts':len({c['account'] for c in candidates}),
                    'selected_accounts':len(windows),'primary_observations':total,'nonzero_source_actions':sum(w['nonzero_source_actions'] for w in windows),
                    'by_year':dict(Counter(str(datetime.fromtimestamp(w['start_ms']/1000,timezone.utc).year) for w in windows)),
                    'by_tier':dict(Counter(w['activity_tier'] for w in windows)),
                    'by_protocol_mix':dict(Counter(w['candidate_protocol_mix'] for w in windows)),
                    'both_assets':sum(w['assets']==2 for w in windows),'both_directions':sum(w['directions']==2 for w in windows),
                    'multiple_positions':sum(w['positions']>1 for w in windows),'shortened':sum(w['shortened_contiguous_prefix'] for w in windows)},
                  'selection_has_not_examined_simulated_outcomes':True,
                  'source_action_count_is_not_reconstructed_exposure_instruction_count':True,
                  'elapsed_seconds':round(time.monotonic()-started,3)}
        save(out/'selected-windows.json',selected);save(out/'extraction-inputs.json',extraction_inputs)
        save(out/'query-scope.json',{'source_scan_sql':sql,'candidate_sql':candidate_sql,
          'timestamp_missing_or_outside_study_not_assigned_to_calendar_windows':True,
          'primary_counts_include_zero_delta':True,'selection_reopen_field_is_structural_opportunity_only':True,
          'no_source_validity_or_economic_outcome_filter':True,'input_parts':len(inputs)})
        return selected
    finally:
        con.close()


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--original-config',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();mf=a.root/'_control/manifests/account-preparation.json';config=json.loads(a.original_config.read_text())
    if sha(mf)!=config['account_manifest_sha256']:raise ValueError('original_manifest_pin_mismatch')
    result=select(a.root,json.loads(mf.read_text()),config,a.out);print(json.dumps(result['summary'],sort_keys=True))
