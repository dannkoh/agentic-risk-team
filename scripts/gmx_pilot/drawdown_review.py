"""Describe drawdown on saved pilot states; never run or alter the trading engine."""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext, getcontext
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from time import perf_counter

import pyarrow as pa
import pyarrow.parquet as pq

from .data import sha, save_json

D = Decimal
ALLOWANCES = (D('0.10'), D('0.15'), D('0.20'))
getcontext().prec = 90
MINUTE = 60_000


def utc(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).isoformat() if t is not None else None


def job_number(path):
    match = re.fullmatch(r'part-(\d+)-(\d+)\.parquet', Path(path).name)
    if not match:
        raise ValueError(f'Unsupported producer part naming: {path}')
    return tuple(map(int, match.groups()))


def authenticated_read(root, part, columns=None, authenticate=True):
    path = Path(root) / part['path']
    if path.stat().st_size != part['bytes']:
        raise ValueError(f'Part byte-size changed: {path}')
    if authenticate and sha(path) != part['sha256']:
        raise ValueError(f'Part content changed: {path}')
    table = pq.read_table(path, columns=columns, use_threads=False)
    if table.num_rows != part['rows']:
        raise ValueError(f'Part row count changed: {path}')
    return table.to_pylist()


def build_jobs(run_root, manifest, authenticate=True):
    """Job/batch numbers are producer append order, not a historical tie-break."""
    by_job = defaultdict(lambda: defaultdict(list))
    for table, parts in manifest['tables'].items():
        for part in parts:
            by_job[job_number(part['path'])[0]][table].append(part)
    jobs = []
    for number, tables in sorted(by_job.items()):
        for parts in tables.values():
            parts.sort(key=lambda p: job_number(p['path'])[1])
        summaries = []
        for part in tables['scenario_summary']:
            summaries += authenticated_read(run_root, part, authenticate=authenticate)
        if len(summaries) != 1:
            raise ValueError(f'Expected one run summary for producer job {number}')
        jobs.append(dict(job_number=number, parts=dict(tables), summary=summaries[0]))
    return jobs


def load_saved_path(run_root, job, authenticate=True):
    """Merge explicit saved states, without reconstructing missing mark states.

    Keys: initial anchor, native journal pre/post, then post-loop snapshot.
    Original files supply time, native event sequence and writer append order.
    No source identifier is used to order economically different observations.
    """
    s = job['summary']
    records = [dict(time_ms=s['start_ms'], equity=s['capital'], gross='0',
                    observation_kind='initial', event_sequence=None,
                    valuation_time_ms=s['start_ms'], native_order=(s['start_ms'], -1, -1),
                    part='config.json', row_index=None, event_type='episode_initial_equity',
                    source_id=None, atomic_funding_intermediate=False,
                    applied_through_event_sequence=-1)]
    journal = []
    for part in job['parts'].get('execution_journal', []):
        for index, row in enumerate(authenticated_read(run_root, part, authenticate=authenticate)):
            if (row['window_id'], row['scenario_id']) != (s['window_id'], s['scenario_id']):
                raise ValueError('Producer job contains mixed run identities')
            row['_part'], row['_row_index'] = part['path'], index
            journal.append(row)
    journal.sort(key=lambda r: r['event_sequence'])
    if [r['event_sequence'] for r in journal] != list(range(len(journal))):
        raise ValueError('Missing or duplicate native journal sequence')
    if any(a['time_ms'] > b['time_ms'] for a, b in zip(journal, journal[1:])):
        raise ValueError('Journal native sequence is not chronological')
    for i, row in enumerate(journal):
        if row['event_type'] not in ('instruction', 'funding', 'margin_breach', 'forced_exit'):
            raise ValueError(f"Unexpected event / possible external cash flow: {row['event_type']}")
        t, seq = row['time_ms'], row['event_sequence']
        common = dict(time_ms=t, event_sequence=seq, part=row['_part'],
                      row_index=row['_row_index'], event_type=row['event_type'],
                      source_id=row.get('source_id'))
        pre = row.get('pre_decision_json')
        if pre:
            pre = json.loads(pre)
            records.append(dict(common, equity=pre['account']['equity'], gross=pre['account']['gross'],
                                observation_kind='journal_pre', native_order=(t, 0, 2 * seq),
                                valuation_time_ms=pre['valuation_time_ms'],
                                atomic_funding_intermediate=False, applied_through_event_sequence=seq - 1))
        intermediate = (row['event_type'] == 'funding' and i + 1 < len(journal)
                        and journal[i + 1]['event_type'] == 'funding'
                        and journal[i + 1]['time_ms'] == t)
        records.append(dict(common, equity=row['equity'], gross=row['gross'],
                            observation_kind='journal_post', native_order=(t, 0, 2 * seq + 1),
                            valuation_time_ms=row['valuation_time_ms'],
                            atomic_funding_intermediate=intermediate, applied_through_event_sequence=seq))
    snap_index, cursor, applied = 0, 0, -1
    last_time = None
    for part in job['parts']['account_snapshots']:
        columns = ['time_ms', 'equity', 'gross', 'observation', 'window_id', 'scenario_id']
        for row_index, row in enumerate(authenticated_read(run_root, part, columns, authenticate)):
            t = row['time_ms']
            if (row['window_id'], row['scenario_id']) != (s['window_id'], s['scenario_id']):
                raise ValueError('Snapshot identity differs from producer job')
            if last_time is not None and t < last_time:
                raise ValueError('Snapshot append order is not chronological')
            last_time = t
            while cursor < len(journal) and journal[cursor]['time_ms'] <= t:
                applied = journal[cursor]['event_sequence']
                cursor += 1
            valuation = (s['end_valuation_time_ms'] if row['observation'] == 'segment_end'
                         else t if t % MINUTE == 0
                         else journal[applied]['valuation_time_ms'] if applied >= 0 else s['start_ms'])
            records.append(dict(time_ms=t, equity=row['equity'], gross=row['gross'],
                                observation_kind='snapshot', event_sequence=None,
                                valuation_time_ms=valuation, native_order=(t, 1, snap_index),
                                part=part['path'], row_index=row_index,
                                event_type=row['observation'] or 'post_clock_step', source_id=None,
                                atomic_funding_intermediate=False, applied_through_event_sequence=applied))
            snap_index += 1
    records.sort(key=lambda r: r['native_order'])
    for index, row in enumerate(records):
        row['observation_index'] = index
        if not s['start_ms'] <= row['time_ms'] < s['end_ms']:
            raise ValueError('Observation lies outside retained episode')
        if row['valuation_time_ms'] > row['time_ms']:
            raise ValueError('Future valuation in saved state')
    return records


def annotate_path(path, capital):
    peak = D(capital)
    for point in path:
        equity = D(point['equity'])
        peak = max(peak, equity)
        yield dict(point, running_peak=str(peak), drawdown_fraction=str((peak - equity) / peak))


class PathMetrics:
    def __init__(self, capital):
        self.capital = D(capital)
        if self.capital <= 0:
            raise ValueError('Episode initial equity must be positive')
        self.peak = self.capital
        self.max_dd = D(0)
        self.max_point = None
        self.previous = None
        self.last = None
        self.observations = 0
        self.gap_count = self.gap_ms = self.observed_ms = 0
        self.no_exposure = True
        self.allowance = {a: dict(first=None, exact_boundary_observations=0, strict_breach_observations=0,
                                 duration_ms=0, episodes=0, returns=0, first_return=None,
                                 first_peak_recovery=None, ended=False, min_headroom=None)
                          for a in ALLOWANCES}

    def add(self, point):
        e, gross, t = D(point['equity']), D(point['gross']), point['time_ms']
        if self.previous:
            old_t, old_gross, old_beyond = self.previous
            dt = t - old_t
            if dt < 0:
                raise ValueError('Path is not chronological')
            if dt and old_gross > 0 and dt > MINUTE:
                self.gap_count += 1
                self.gap_ms += dt
            else:
                self.observed_ms += dt
                for a, beyond in old_beyond.items():
                    if beyond:
                        self.allowance[a]['duration_ms'] += dt
        self.peak = max(self.peak, e)
        dd = (self.peak - e) / self.peak
        compact = dict(time_ms=t, valuation_time_ms=point.get('valuation_time_ms'),
                       observation_index=point['observation_index'], observation_kind=point['observation_kind'],
                       event_sequence=point.get('event_sequence'), equity=str(e), peak=str(self.peak),
                       native_order=point.get('native_order'), part=point.get('part'), row_index=point.get('row_index'))
        if self.max_point is None or dd > self.max_dd:
            self.max_dd, self.max_point = dd, compact
        beyond = {}
        for a, metrics in self.allowance.items():
            headroom = e - (1 - a) * self.peak
            is_beyond = headroom < 0
            beyond[a] = is_beyond
            if headroom == 0:
                metrics['exact_boundary_observations'] += 1
            if metrics['min_headroom'] is None or headroom < metrics['min_headroom']:
                metrics['min_headroom'] = headroom
            if is_beyond:
                metrics['strict_breach_observations'] += 1
                if not metrics['ended']:
                    metrics['episodes'] += 1
                if metrics['first'] is None:
                    metrics['first'] = dict(compact, headroom=str(headroom))
            elif metrics['ended']:
                metrics['returns'] += 1
                if metrics['first_return'] is None:
                    metrics['first_return'] = compact
            if metrics['first'] and metrics['first_peak_recovery'] is None and e >= D(metrics['first']['peak']):
                metrics['first_peak_recovery'] = compact
            metrics['ended'] = is_beyond
        self.no_exposure &= gross == 0
        self.observations += 1
        self.previous = t, gross, beyond
        self.last = compact

    def rows(self, summary, convention='all_saved_states'):
        result = []
        for a, stats in self.allowance.items():
            first = stats['first'] or {}
            peak_recovery = stats['first_peak_recovery'] or {}
            first_return = stats['first_return'] or {}
            maximum = self.max_point
            r = dict(window_id=summary['window_id'], account=summary['account'],
                     scenario_id=summary['scenario_id'], capital=summary['capital'], regime=summary['regime'],
                     cohort='additional' if summary['window_id'].startswith('expanded_') else 'original',
                     censored=summary['censored'], start_ms=summary['start_ms'], end_ms=summary['end_ms'],
                     window_days=str(D(summary['end_ms']-summary['start_ms'])/D(86_400_000)),
                     exactly_30_days=(summary['end_ms']-summary['start_ms']==30*86_400_000),
                     allowance=str(a), convention=convention, no_exposure=self.no_exposure,
                     observations=self.observations, strict_breach=bool(first),
                     strict_breach_observations=stats['strict_breach_observations'],
                     exact_boundary_observations=stats['exact_boundary_observations'],
                     max_drawdown_fraction=str(self.max_dd), max_drawdown_time_ms=maximum['time_ms'],
                     max_drawdown_observation_index=maximum['observation_index'],
                     max_drawdown_equity=maximum['equity'], max_drawdown_preceding_peak=maximum['peak'],
                     max_drawdown_signed_headroom=str(D(maximum['equity'])-(1-a)*D(maximum['peak'])),
                     largest_exceedance_percentage_points=str(max(D(0),self.max_dd-a)*100),
                     first_breach_time_ms=first.get('time_ms'), first_breach_time_utc=utc(first.get('time_ms')),
                     first_breach_observation_index=first.get('observation_index'),
                     first_breach_observation_kind=first.get('observation_kind'),
                     first_breach_event_sequence=first.get('event_sequence'),
                     first_breach_equity=first.get('equity'), first_breach_peak=first.get('peak'),
                     first_breach_signed_headroom=first.get('headroom'),
                     min_signed_headroom=str(stats['min_headroom']), observed_beyond_ms=stats['duration_ms'],
                     observed_beyond_hours=str(D(stats['duration_ms'])/D(3_600_000)),
                     valid_observed_ms=self.observed_ms, unresolved_gap_count=self.gap_count,
                     unresolved_gap_ms=self.gap_ms, breach_periods=stats['episodes'],
                     returns_within_allowance=stats['returns'], returned_within_allowance=stats['returns']>0,
                     first_return_time_ms=first_return.get('time_ms'), recovered_first_breach_peak=bool(peak_recovery),
                     first_peak_recovery_time_ms=peak_recovery.get('time_ms'), ended_beyond=stats['ended'],
                     ongoing_breach_at_endpoint=stats['ended'], final_equity=summary['equity'],
                     final_net_return=str((D(summary['equity'])-self.capital)/self.capital),
                     final_cash=summary['cash'], final_unrealised=summary['unrealised'],
                     final_gross=summary['gross'], open_lifecycle_at_boundary=D(summary['gross'])>0,
                     maintenance_events=summary['forced_exits'], exhausted=summary['exhausted'],
                     admissions=summary['admissions'], rejections=summary['rejections'],
                     commission=summary['commission'], signed_funding=summary['funding'],
                     starting_convention=summary['starting_convention'])
            result.append(r)
        return result


def analyze_path(path, summary):
    main = PathMetrics(summary['capital'])
    stable = PathMetrics(summary['capital'])
    counts = defaultdict(int)
    for point in path:
        main.add(point)
        counts[point['observation_kind']] += 1
        if not point.get('atomic_funding_intermediate', False):
            stable.add(point)
        else:
            counts['atomic_funding_intermediate'] += 1
    rows = main.rows(summary)
    sensitivity = stable.rows(summary, 'exclude_intermediate_atomic_funding')
    for primary, alternate in zip(rows, sensitivity):
        primary['stable_atomic_max_drawdown_fraction'] = alternate['max_drawdown_fraction']
        primary['stable_atomic_strict_breach'] = alternate['strict_breach']
        primary['stable_atomic_first_breach_time_ms'] = alternate['first_breach_time_ms']
        primary['stable_atomic_beyond_ms'] = alternate['observed_beyond_ms']
    if D(main.last['equity']) != D(summary['equity']):
        raise ValueError('Final observed equity differs from completed run summary')
    if not (rows[2]['strict_breach'] <= rows[1]['strict_breach'] <= rows[0]['strict_breach']):
        raise AssertionError('Breach nesting invariant failed')
    if rows[0]['no_exposure'] != (D(summary['peak_gross'])==0):
        raise AssertionError('No-exposure population differs from saved peak gross')
    return rows, dict(counts)


def _worker(args):
    root, job = args
    path = load_saved_path(root, job, authenticate=True)
    rows, counts = analyze_path(path, job['summary'])
    return dict(rows=rows, counts=counts, job_number=job['job_number'])


def write_csv(path, rows):
    if not rows:
        return
    with Path(path).open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def quantile(values, fraction):
    values = sorted(D(str(v)) for v in values)
    if not values:
        return None
    index = D(len(values)-1)*D(str(fraction))
    lower = int(index)
    return values[lower] if lower==len(values)-1 else values[lower]+(index-lower)*(values[lower+1]-values[lower])


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        scopes = ['censored_prefix'] if row['censored'] else ['uncensored_all', f"uncensored_{row['cohort']}"]
        if not row['censored'] and row['exactly_30_days']:
            scopes += ['uncensored_exactly_30_days']
        for scope in scopes:
            groups[(scope,row['scenario_id'],row['allowance'])].append(row)
    results=[]
    for (scope, scenario, allowance), group in sorted(groups.items()):
        breaches = [r for r in group if r['strict_breach']]
        observed = sum(r['observed_beyond_ms'] for r in group)
        values=[r['max_drawdown_fraction'] for r in group]
        results.append(dict(scope=scope, scenario_id=scenario, capital=group[0]['capital'], regime=group[0]['regime'],
                            allowance=allowance, related_runs=len(group), windows=len({r['window_id'] for r in group}),
                            source_addresses=len({r['account'] for r in group}),
                            no_exposure_runs=sum(r['no_exposure'] for r in group),
                            censored_runs=sum(r['censored'] for r in group),
                            strict_breach_runs=len(breaches), strict_breach_proportion=str(D(len(breaches))/len(group)),
                            max_dd_median=str(quantile(values,'.5')), max_dd_p90=str(quantile(values,'.9')),
                            max_dd_p95=str(quantile(values,'.95')), max_dd_max=str(max(map(D,values))),
                            earliest_first_breach_ms=min((r['first_breach_time_ms'] for r in breaches),default=None),
                            median_hours_from_start_to_first_breach=(str(quantile([(D(r['first_breach_time_ms'])-r['start_ms'])/D(3_600_000) for r in breaches],'.5')) if breaches else None),
                            max_exceedance_pp=str(max(D(r['largest_exceedance_percentage_points']) for r in group)),
                            minimum_signed_headroom=str(min(D(r['min_signed_headroom']) for r in group)),
                            median_first_breach_headroom=str(quantile([r['first_breach_signed_headroom'] for r in breaches],'.5')) if breaches else None,
                            observed_beyond_hours_sum=str(D(observed)/D(3_600_000)),
                            median_beyond_hours_among_breaches=str(quantile([r['observed_beyond_hours'] for r in breaches],'.5')) if breaches else None,
                            returned_within_runs=sum(r['returned_within_allowance'] for r in group),
                            recovered_first_breach_peak_runs=sum(r['recovered_first_breach_peak'] for r in group),
                            ended_beyond_runs=sum(r['ended_beyond'] for r in group),
                            open_lifecycles_at_boundary_runs=sum(r['open_lifecycle_at_boundary'] for r in group),
                            exhausted_runs=sum(r['exhausted'] for r in group), maintenance_events=sum(r['maintenance_events'] for r in group),
                            median_final_equity=str(quantile([r['final_equity'] for r in group],'.5')),
                            median_final_net_return=str(quantile([r['final_net_return'] for r in group],'.5')),
                            unresolved_gap_count=sum(r['unresolved_gap_count'] for r in group),
                            stable_atomic_breach_runs=sum(r['stable_atomic_strict_breach'] for r in group)))
    return results


def run(run_root, output, workers=16):
    began=perf_counter(); run_root=Path(run_root).resolve(); output=Path(output).resolve(); output.mkdir(parents=True,exist_ok=True)
    if (output/'analysis-manifest.json').exists():
        raise ValueError('Use a fresh output location; completed analysis is preserved')
    manifest=json.loads((run_root/'run-manifest.json').read_text())
    if manifest['status']!='complete':raise ValueError('Input run is incomplete')
    expected = dict(scenarios=1110, instructions=24233, source_records=27828)
    for k,v in expected.items():
        if manifest[k]!=v:raise ValueError(f'Unexpected input total {k}: {manifest[k]}')
    if manifest['rows']['account_snapshots']!=22232333:raise ValueError('Unexpected snapshot count')
    prior=run_root.parent/'expanded-verification/verification.json'
    verified=json.loads(prior.read_text())
    if verified['status']!='passed' or verified['run_manifest_sha256']!=sha(run_root/'run-manifest.json'):
        raise ValueError('Existing independent verification does not authenticate this manifest')
    for artifact in manifest['source_artifacts']:
        if sha(run_root/artifact['path'])!=artifact['sha256']:raise ValueError('Input/source artifact changed')
    jobs=build_jobs(run_root,manifest)
    cfg=json.loads((run_root/'config.json').read_text())
    if len(jobs)!=1110 or len(cfg['windows'])!=74:raise ValueError('Expected 74 windows and1110 runs')
    monitor=subprocess.Popen([sys.executable,'-m','gmx_pilot.memory_watch','--pid',str(os.getpid()),'--out',str(output),'--ceiling',str(128*1024**3)])
    def ceiling(signum,frame):raise MemoryError('Configured128GiB memory ceiling exceeded')
    previous_handler=signal.signal(signal.SIGUSR1,ceiling)
    metrics=[];counts=defaultdict(int)
    try:
        with ProcessPoolExecutor(max_workers=workers,mp_context=multiprocessing.get_context('fork')) as pool:
            for index,result in enumerate(pool.map(_worker,[(str(run_root),j) for j in jobs],chunksize=1)):
                metrics.extend(result['rows'])
                for k,v in result['counts'].items():counts[k]+=v
                if (index+1)%150==0:print(json.dumps({'completed_runs':index+1,'elapsed_seconds':perf_counter()-began}),flush=True)
    finally:
        (output/'memory-monitor.stop').touch();monitor.wait(timeout=10)
        signal.signal(signal.SIGUSR1,previous_handler)
    metrics.sort(key=lambda r:(r['window_id'],r['scenario_id'],D(r['allowance'])))
    only=[r for r in metrics if r['allowance']=='0.10']
    good=[r for r in only if not r['censored']];bad=[r for r in only if r['censored']]
    if len(good)!=1080 or len(bad)!=30:raise AssertionError('Eligibility totals differ')
    if len({r['window_id'] for r in good})!=72 or len({r['account'] for r in good})!=70:raise AssertionError('Eligible identities differ')
    if sum(r['no_exposure'] for r in good)!=17:raise AssertionError('Expected17 uncensored no-exposure runs')
    if counts['snapshot']!=22232333:raise AssertionError('Not all saved snapshots processed')
    summary=summarize(metrics)
    for r in summary:
        if r['scope']=='uncensored_all' and r['related_runs']!=72:raise AssertionError('Scenario denominator mismatch')
    write_csv(output/'per-run-metrics.csv',metrics);pq.write_table(pa.Table.from_pylist(metrics),output/'per-run-metrics.parquet',compression='zstd')
    write_csv(output/'scenario-allowance-summary.csv',summary)
    write_csv(output/'no-exposure-runs.csv',[r for r in good if r['no_exposure']])
    write_csv(output/'censored-prefix-metrics.csv',[r for r in metrics if r['censored']])
    used_parts=[p for j in jobs for t in ('account_snapshots','execution_journal','scenario_summary') for p in j['parts'].get(t,[])]
    save_json(output/'input-manifest.json',dict(input_run=str(run_root),run_manifest_sha256=sha(run_root/'run-manifest.json'),
        existing_verification=dict(path=str(prior),sha256=sha(prior)),
        source_artifacts=manifest['source_artifacts'],newly_authenticated_parts=used_parts,
        positions_inventory_reused=manifest['tables']['position_summary'],
        config_sha256=sha(run_root/'config.json'),segments_sha256=sha(run_root/'segments.json')))
    save_json(output/'analysis-manifest.json',dict(status='complete',elapsed_seconds=perf_counter()-began,workers=workers,
        output=str(output),run_root=str(run_root),input_manifest_sha256=sha(output/'input-manifest.json'),
        code=dict(path=str(Path(__file__).resolve()),sha256=sha(Path(__file__))),command=sys.argv,
        observations=dict(counts),runs=len(only),uncensored_runs=len(good),censored_runs=len(bad),
        uncensored_no_exposure_runs=sum(r['no_exposure'] for r in good),
        gap_count=sum(r['unresolved_gap_count'] for r in only),
        funding_substate_breach_classification_differences=sum(r['strict_breach']!=r['stable_atomic_strict_breach'] for r in metrics),
        funding_substate_max_dd_differing_runs=sum(D(r['max_drawdown_fraction'])!=D(r['stable_atomic_max_drawdown_fraction']) for r in only),
        unexpected_external_cash_flows='None in authenticated native journal event types and existing whole-table cash identity verification.',
        memory=json.loads((output/'memory-summary.json').read_text()),
        output_files=[dict(path=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in output.iterdir() if p.is_file() and p.suffix in ('.csv','.parquet')]))
    print(json.dumps({'status':'complete','runs':len(only),'elapsed_seconds':perf_counter()-began,'counts':dict(counts)}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',required=True);parser.add_argument('--output',required=True);parser.add_argument('--workers',type=int,default=16)
    args=parser.parse_args();run(args.run,args.output,args.workers)
