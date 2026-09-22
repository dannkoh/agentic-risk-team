"""Count deterministic reviews on authenticated saved paths; never replay economics."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal, getcontext
import hashlib
import itertools
import json
import multiprocessing
import os
from pathlib import Path
import signal
import subprocess
import sys
from time import perf_counter
import pyarrow as pa
import pyarrow.parquet as pq
from .data import sha, save_json
from .drawdown_review import build_jobs, load_saved_path, utc, write_csv, quantile

getcontext().prec = 90
D = Decimal
HOUR = 3_600_000
DAY = 24 * HOUR
ALLOWANCE = D('.10')
CANDIDATES = [
    dict(id='scheduled_only', entry='0.08', step=None, recovery='0.06', alerts=False),
    dict(id='early_6_2_4', entry='0.06', step='0.02', recovery='0.04', alerts=True),
    dict(id='middle_8_1_6', entry='0.08', step='0.01', recovery='0.06', alerts=True),
    dict(id='late_9_half_8', entry='0.09', step='0.005', recovery='0.08', alerts=True),
]


def definitions():
    return dict(candidates=CANDIDATES, flat_modes=['keep_flat','skip_flat'], allowance='0.10',
        units='Fractions of the current running peak equity; step differences are drawdown percentage points, not percentages of remaining room.',
        anchor='UTC even hours 00:00,02:00,...; first schedule is the first grid point strictly after episode start; end is exclusive.',
        observations='Original native order from verified drawdown reader, omitting intermediate atomic funding postings. Process stable native observations in order. Scheduled reviews at a saved timestamp use the last native state at that timestamp.',
        same_time='Merge scheduled and all triggered reasons sharing account/run/candidate/time into one review, retaining first triggering state and final review state. An intratimestamp recovery does not cancel an already requested review. No model actually runs.',
        flat_intervals='Only known-flat gaps may carry the last unchanged equity to a scheduled grid point. Active gaps >1 minute are unresolved and never bridged.',
        acknowledgement='Every emitted low-room review acknowledges max(previous acknowledged drawdown,current drawdown). Scheduled reviews never lower that severity or reset the peak. A further alert requires at least one step beyond this worst acknowledged severity.',
        rearm='A stable observation at or below recovery clears concern acknowledgement/warning history; entry can alert again. No reset at review, closure or file boundary.',
        skip_flat='Skip every candidate call if its observation has zero gross exposure; recovery still updates and peak persists. Keep-flat is separately reported, including17no-exposure runs.',
        crossings='Strict drawdown >10%, entered from <=10%, on stable native observations; same-timestamp warnings have no positive lead and are counted separately. Prior warning must be a review in this candidate warning region since its latest recovery. The scheduled-only baseline uses8%warning region for coverage.',
        development_status='Exploratory: no designated development split found. All existing windows inspected for setting selection must not later be called untouched test data.',
        intervention='None. These counts describe unchanged saved paths; acting changes later states/calls. No return optimisation or model cost estimate.')


class CounterState:
    def __init__(self, candidate, skip_flat):
        self.cfg=candidate; self.skip_flat=skip_flat
        self.entry=D(candidate['entry']); self.step=D(candidate['step']) if candidate['step'] else None
        self.recovery=D(candidate['recovery']); self.ack=None
        self.last_warning=None; self.previous_warning=None; self.first_warning=None
        self.previous_beyond=False; self.calls={}; self.crossings=[]; self.events=[]
        self.recoveries=0; self.unchanged_recorded=False; self.cycle=0
        self.scheduled_grid=0; self.skipped_flat_schedules=0

    def observe(self, p, scheduled=False, native=True):
        t=p['time_ms']; dd=p['_dd']; exposed=p['_gross']>0
        if dd<=self.recovery and self.ack is not None:
            self.events.append(dict(p,event='recovery_rearmed',acknowledged_before=str(self.ack)))
            self.ack=None; self.last_warning=self.previous_warning=self.first_warning=None
            self.recoveries+=1; self.cycle+=1; self.unchanged_recorded=False
        if native:
            beyond=dd>ALLOWANCE
            if beyond and not self.previous_beyond:
                prior=self.last_warning if self.last_warning is not None and self.last_warning<t else self.previous_warning
                first=self.first_warning if self.first_warning is not None and self.first_warning<t else None
                self.crossings.append(dict(time_ms=t,time_utc=utc(t),observation_index=p.get('observation_index'),
                    part=p.get('part'),row_index=p.get('row_index'),equity=p['equity'],running_peak=p['running_peak'],
                    drawdown_fraction=str(dd),gross=p['gross'],cycle=self.cycle,
                    prior_warning_ms=prior,first_prior_warning_ms=first,
                    lead_ms=t-prior if prior is not None else None,
                    first_warning_lead_ms=t-first if first is not None else None))
            self.previous_beyond=beyond
        eligible=exposed or not self.skip_flat
        if scheduled:
            self.scheduled_grid+=1
            if not eligible:self.skipped_flat_schedules+=1
        reasons=[]
        if eligible and self.cfg['alerts'] and dd>=self.entry:
            if self.ack is None:reasons.append('entry')
            elif dd>=self.ack+self.step:reasons.append('deterioration')
        if scheduled and eligible:reasons.append('scheduled')
        if reasons:
            if t not in self.calls:
                self.calls[t]=dict(time_ms=t,time_utc=utc(t),reasons=set(),first_observation_index=p.get('observation_index'),
                    first_part=p.get('part'),first_row_index=p.get('row_index'),
                    first_drawdown_fraction=str(dd),first_equity=p['equity'],first_peak=p['running_peak'])
            call=self.calls[t];call['reasons'].update(reasons)
            call.update(last_observation_index=p.get('observation_index'),last_part=p.get('part'),last_row_index=p.get('row_index'),
                equity=p['equity'],running_peak=p['running_peak'],drawdown_fraction=str(dd),gross=p['gross'],
                signed_room=str(D(p['equity'])-D('.90')*D(p['running_peak'])),
                valuation_time_ms=p.get('valuation_time_ms'),observation_kind=p['observation_kind'])
            if dd>=self.entry:
                if self.first_warning is None:self.first_warning=t
                if self.last_warning!=t:
                    self.previous_warning=self.last_warning; self.last_warning=t
                self.ack=max(self.ack if self.ack is not None else dd,dd)
                self.unchanged_recorded=False
            self.events.append(dict(p,event='+'.join(reasons),acknowledged_after=str(self.ack) if self.ack is not None else None))
        elif eligible and self.ack is not None and dd>=self.entry and not self.unchanged_recorded and t>self.last_warning:
            self.events.append(dict(p,event='unchanged_concern_suppressed',acknowledged_after=str(self.ack)))
            self.unchanged_recorded=True
        if t in self.calls:
            call=self.calls[t]
            call.update(last_observation_index=p.get('observation_index'),last_part=p.get('part'),last_row_index=p.get('row_index'),
                equity=p['equity'],running_peak=p['running_peak'],drawdown_fraction=str(dd),gross=p['gross'],
                signed_room=str(D(p['equity'])-D('.90')*D(p['running_peak'])),
                valuation_time_ms=p.get('valuation_time_ms'),observation_kind=p['observation_kind'],
                max_review_timestamp_drawdown=str(max(dd,D(call.get('max_review_timestamp_drawdown',call['first_drawdown_fraction'])))))

    def result(self, summary, common):
        ident=dict(window_id=summary['window_id'],account=summary['account'],scenario_id=summary['scenario_id'],
            regime=summary['regime'],capital=summary['capital'],censored=summary['censored'],
            candidate=self.cfg['id'],flat_mode='skip_flat' if self.skip_flat else 'keep_flat')
        calls=[]
        for call in self.calls.values():
            call=dict(call); reasons=call.pop('reasons');scheduled='scheduled' in reasons;triggered=bool(reasons&{'entry','deterioration'})
            calls.append(dict(ident,**call,scheduled=scheduled,triggered=triggered,entry='entry' in reasons,
                deterioration='deterioration' in reasons,reasons='|'.join(sorted(reasons))))
        cross=[dict(ident,**c,same_timestamp_warning=(c['time_ms'] in self.calls and
            D(self.calls[c['time_ms']]['max_review_timestamp_drawdown'])>=self.entry)) for c in self.crossings]
        first=cross[:1];count=Counter()
        for c in calls:
            key='overlap' if c['scheduled'] and c['triggered'] else 'scheduled_only' if c['scheduled'] else 'triggered_only'
            count[key]+=1;count['entry']+=c['entry'];count['deterioration']+=c['deterioration']
        lead=[c['lead_ms'] for c in cross if c['lead_ms'] is not None]
        metrics=dict(ident,**common,reviews=len(calls),scheduled_only=count['scheduled_only'],triggered_only=count['triggered_only'],
            overlaps=count['overlap'],entry_warning_reviews=count['entry'],deterioration_reviews=count['deterioration'],
            scheduled_grid=self.scheduled_grid,skipped_flat_schedules=self.skipped_flat_schedules,recoveries=self.recoveries,
            crossing_episodes=len(cross),crossings_with_prior_warning=len(lead),crossings_without_prior_warning=len(cross)-len(lead),
            missed_with_same_time_warning=sum(c['lead_ms'] is None and c['same_timestamp_warning'] for c in cross),
            first_crossing_with_prior_warning=bool(first and first[0]['lead_ms'] is not None),
            first_crossing_without_prior_warning=bool(first and first[0]['lead_ms'] is None),
            median_lead_minutes=str(quantile(lead,'.5')/60_000) if lead else None,
            reviews_per_active_account_day=str(D(len(calls))*DAY/common['active_ms']) if common['active_ms'] else None)
        assert metrics['reviews']==metrics['scheduled_only']+metrics['triggered_only']+metrics['overlaps']
        return metrics,calls,cross


def analyze(path, summary, candidates=CANDIDATES):
    states=[CounterState(c,skip) for c in candidates for skip in (False,True)]
    peak=D(summary['capital']);next_schedule=(summary['start_ms']//(2*HOUR)+1)*2*HOUR
    last=None;active_ms=0;known_flat_ms=0;gap_ms=0;gaps=0;atomic=0;native_count=0
    active_days=set();saved=[]
    for t,group in itertools.groupby(path,key=lambda p:p['time_ms']):
        group=list(group);stable=[p for p in group if not p.get('atomic_funding_intermediate',False)];atomic+=len(group)-len(stable)
        if not stable:continue
        if last is not None:
            dt=t-last['time_ms']
            if last['_gross']>0:
                if dt>60_000:gap_ms+=dt;gaps+=1
                else:
                    active_ms+=dt
                    if dt:active_days.update(range(last['time_ms']//DAY,(t-1)//DAY+1))
            else:known_flat_ms+=dt
        while next_schedule<t and next_schedule<summary['end_ms']:
            if last is not None:
                if last['_gross']>0:raise ValueError('Cannot bridge an active observation gap to scheduled review')
                point=dict(last,time_ms=next_schedule,observation_kind='known_flat_schedule',observation_index=None)
                for state in states:state.observe(point,scheduled=True,native=False)
            next_schedule+=2*HOUR
        for index,p in enumerate(stable):
            e=D(p['equity']);peak=max(peak,e);dd=(peak-e)/peak
            point=dict(p,running_peak=str(peak),_dd=dd,_gross=D(p['gross']))
            scheduled=next_schedule==t and index==len(stable)-1
            for state in states:state.observe(point,scheduled=scheduled)
            if scheduled:next_schedule+=2*HOUR
            last=point;native_count+=1
    # The saved terminal snapshot is at end-1ms; account state is known for that last millisecond.
    if last:
        dt=summary['end_ms']-last['time_ms']
        if last['_gross']>0 and dt<=60_000:
            active_ms+=dt
            if dt:active_days.update(range(last['time_ms']//DAY,(summary['end_ms']-1)//DAY+1))
        elif last['_gross']==0:known_flat_ms+=dt
        elif dt:gap_ms+=dt;gaps+=1
    common=dict(start_ms=summary['start_ms'],end_ms=summary['end_ms'],start_utc=utc(summary['start_ms']),end_utc=utc(summary['end_ms']),
        active_ms=active_ms,active_account_days=str(D(active_ms)/DAY),active_calendar_dates=len(active_days),
        episode_days=str(D(summary['end_ms']-summary['start_ms'])/DAY),no_exposure=D(summary['peak_gross'])==0,
        native_observations=native_count,atomic_intermediates_excluded=atomic,unresolved_gap_ms=gap_ms,unresolved_gaps=gaps)
    results=[s.result(summary,common) for s in states]
    return results,states


def clean_point(p):
    result={k:v for k,v in p.items() if not k.startswith('_') and k!='native_order'}
    result.setdefault('acknowledged_before',None);result.setdefault('acknowledged_after',None)
    return result


def _worker(args):
    root,out,job=args;path=load_saved_path(root,job,authenticate=True)
    results,states=analyze(path,job['summary']);metrics=[];calls=[];crossings=[]
    for m,c,b in results:metrics.append(m);calls+=c;crossings+=b
    artifacts=[]
    for name,rows in [('calls',calls),('crossings',crossings)]:
        if rows:
            target=Path(out)/name/f"part-{job['job_number']:05d}.parquet"
            pq.write_table(pa.Table.from_pylist(rows),target,compression='zstd')
            artifacts.append(dict(path=str(target.relative_to(out)),rows=len(rows),bytes=target.stat().st_size,sha256=sha(target)))
    daily=Counter((c['candidate'],c['flat_mode'],c['time_ms']//DAY) for c in calls)
    # Bounded diagnostic timeline: first cycle with a recovery and later re-entry.
    chosen=next(s for s in states if s.cfg['id']=='early_6_2_4' and s.skip_flat)
    events=chosen.events;types={e['event'] for e in events}
    good=all(any(kind in x for x in types) for kind in ('entry','deterioration','recovery_rearmed','unchanged_concern_suppressed'))
    timeline=[]
    if good and not job['summary']['censored']:
        for i,e in enumerate(events):
            if e['event']=='recovery_rearmed' and any('entry' in v['event'] for v in events[i+1:]):
                before=events[:i];take=[]
                for kind in ('entry','unchanged_concern_suppressed','deterioration'):
                    found=next((v for v in before if kind in v['event']),None)
                    if found:take.append(found)
                take.append(e);take.append(next(v for v in events[i+1:] if 'entry' in v['event']))
                if len(take)==5:
                    timeline=[clean_point(v) for v in sorted(take,key=lambda x:(x['time_ms'],x.get('observation_index') or -1))];break
    return dict(metrics=metrics,artifacts=artifacts,
        daily=[dict(window_id=job['summary']['window_id'],scenario_id=job['summary']['scenario_id'],censored=job['summary']['censored'],candidate=c,flat_mode=f,date=utc(day*DAY)[:10],reviews=n) for (c,f,day),n in daily.items()],
        timeline=dict(window_id=job['summary']['window_id'],account=job['summary']['account'],scenario_id=job['summary']['scenario_id'],events=timeline) if timeline else None)


def aggregate(metrics,daily,crossings):
    groups=defaultdict(list)
    for row in metrics:
        scope='censored_prefix' if row['censored'] else 'uncensored'
        groups[(scope,row['candidate'],row['flat_mode'],'ALL_CORRELATED_SCENARIOS')].append(row)
        groups[(scope,row['candidate'],row['flat_mode'],row['scenario_id'])].append(row)
    out=[]
    for (scope,candidate,flat,scenario),group in sorted(groups.items()):
        active=sum(r['active_ms'] for r in group);ids={(r['window_id'],r['scenario_id']) for r in group}
        counts=defaultdict(int)
        for r in daily:
            if (r['window_id'],r['scenario_id']) in ids and r['candidate']==candidate and r['flat_mode']==flat:counts[r['date']]+=r['reviews']
        cross=[r for r in crossings if (r['window_id'],r['scenario_id']) in ids and r['candidate']==candidate and r['flat_mode']==flat]
        lead=[r['lead_ms'] for r in cross if r['lead_ms'] is not None]
        r=dict(scope=scope,candidate=candidate,flat_mode=flat,scenario_id=scenario,
            related_runs=len(group),windows=len({v['window_id'] for v in group}),source_addresses=len({v['account'] for v in group}),
            no_exposure_runs=sum(v['no_exposure'] for v in group),active_account_days=str(D(active)/DAY),
            active_calendar_account_scenario_days=sum(v['active_calendar_dates'] for v in group),episode_days=str(sum(D(v['episode_days']) for v in group)))
        for k in ('reviews','scheduled_only','triggered_only','overlaps','entry_warning_reviews','deterioration_reviews','scheduled_grid','skipped_flat_schedules','recoveries','crossing_episodes','crossings_with_prior_warning','crossings_without_prior_warning','missed_with_same_time_warning','first_crossing_with_prior_warning','first_crossing_without_prior_warning'):
            r[k]=sum(v[k] for v in group)
        r.update(reviews_per_active_account_day=str(D(r['reviews'])*DAY/active) if active else None,
            median_reviews_per_run=str(quantile([v['reviews'] for v in group],'.5')),p90_reviews_per_run=str(quantile([v['reviews'] for v in group],'.9')),
            max_reviews_per_run=max(v['reviews'] for v in group),peak_calendar_daily_demand=max(counts.values(),default=0),
            peak_calendar_day=min((day for day,n in counts.items() if n==max(counts.values(),default=0)),default=None),
            median_warning_lead_minutes=str(quantile(lead,'.5')/60_000) if lead else None,
            p10_warning_lead_minutes=str(quantile(lead,'.1')/60_000) if lead else None,
            p90_warning_lead_minutes=str(quantile(lead,'.9')/60_000) if lead else None)
        out.append(r)
    return out


def run(run_root,output,workers=16):
    begin=perf_counter();run_root=Path(run_root).resolve();output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    if (output/'analysis-manifest.json').exists():raise ValueError('Completed outputs preserved; use another directory')
    for name in ('calls','crossings'):(output/name).mkdir(exist_ok=True)
    manifest=json.loads((run_root/'run-manifest.json').read_text());prior=run_root.parent/'expanded-verification/verification.json'
    verified=json.loads(prior.read_text())
    if manifest['status']!='complete' or verified['status']!='passed' or verified['run_manifest_sha256']!=sha(run_root/'run-manifest.json'):raise ValueError('Unverified input run')
    for artifact in manifest['source_artifacts']:
        if sha(run_root/artifact['path'])!=artifact['sha256']:raise ValueError('Changed source artifact')
    jobs=build_jobs(run_root,manifest,authenticate=True)
    if len(jobs)!=1110:raise ValueError('Unexpected run population')
    save_json(output/'candidate-configurations.json',definitions())
    save_json(output/'input-manifest.json',dict(run_root=str(run_root),run_manifest_sha256=sha(run_root/'run-manifest.json'),
        config_sha256=sha(run_root/'config.json'),prior_verification=dict(path=str(prior),sha256=sha(prior)),
        authenticated_parts=[p for j in jobs for t in ('scenario_summary','execution_journal','account_snapshots') for p in j['parts'].get(t,[])],source_artifacts=manifest['source_artifacts']))
    previous=signal.signal(signal.SIGUSR1,lambda *args:(_ for _ in ()).throw(MemoryError('128GiB process-tree ceiling')))
    monitor=subprocess.Popen([sys.executable,'-m','gmx_pilot.memory_watch','--pid',str(os.getpid()),'--out',str(output),'--ceiling',str(128*1024**3)])
    metrics=[];daily=[];artifacts=[];timeline=None
    try:
        with ProcessPoolExecutor(max_workers=workers,mp_context=multiprocessing.get_context('fork')) as pool:
            for i,res in enumerate(pool.map(_worker,[(str(run_root),str(output),j) for j in jobs],chunksize=1)):
                metrics+=res['metrics'];daily+=res['daily'];artifacts+=res['artifacts']
                if timeline is None and res['timeline']:timeline=res['timeline']
                if (i+1)%150==0:print(json.dumps(dict(completed_runs=i+1,seconds=perf_counter()-begin)),flush=True)
    except BaseException:
        (output/'memory-monitor.stop').touch();monitor.wait(timeout=10);signal.signal(signal.SIGUSR1,previous)
        raise
    metrics.sort(key=lambda x:(x['window_id'],x['scenario_id'],x['candidate'],x['flat_mode']))
    base=[r for r in metrics if r['candidate']=='scheduled_only' and r['flat_mode']=='keep_flat']
    assert len(base)==1110 and sum(not r['censored'] for r in base)==1080
    assert sum(r['no_exposure'] for r in base if not r['censored'])==17
    assert sum(r['atomic_intermediates_excluded'] for r in base)==18387
    assert not sum(r['unresolved_gaps'] for r in base)
    cross=[]
    for p in artifacts:
        if p['path'].startswith('crossings/'):
            cross+=pq.read_table(output/p['path'],use_threads=False).to_pylist()
    summaries=aggregate(metrics,daily,cross)
    write_csv(output/'per-run-counts.csv',metrics);write_csv(output/'trigger-comparison.csv',summaries)
    write_csv(output/'daily-demand.csv',daily);write_csv(output/'crossing-diagnostics.csv',cross)
    write_csv(output/'censored-prefix-counts.csv',[r for r in metrics if r['censored']])
    save_json(output/'example-timeline.json',timeline)
    if timeline:write_csv(output/'example-timeline.csv',timeline['events'])
    codes=[Path(__file__).resolve(),Path(__file__).with_name('drawdown_review.py'),Path(__file__).with_name('memory_watch.py')]
    (output/'memory-monitor.stop').touch();monitor.wait(timeout=10);signal.signal(signal.SIGUSR1,previous)
    elapsed=perf_counter()-begin
    save_json(output/'analysis-manifest.json',dict(status='complete',elapsed_seconds=elapsed,workers=workers,command=sys.argv,
        runs=1110,uncensored_runs=1080,censored_prefix_runs=30,no_exposure_uncensored_runs=17,
        comparisons=len(metrics),native_observations=sum(r['native_observations'] for r in base),atomic_intermediates_excluded=18387,
        run_date_min=utc(min(r['start_ms'] for r in base)),run_date_max_exclusive=utc(max(r['end_ms'] for r in base)),
        development_status=definitions()['development_status'],input_manifest_sha256=sha(output/'input-manifest.json'),
        candidate_config_sha256=sha(output/'candidate-configurations.json'),code=[dict(path=str(p),sha256=sha(p)) for p in codes],
        memory=json.loads((output/'memory-summary.json').read_text()),parquet_parts=artifacts,
        output_files=[dict(path=p.name,bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(output.iterdir()) if p.suffix in ('.csv','.json') and p.name!='analysis-manifest.json']))
    print(json.dumps(dict(status='complete',seconds=elapsed,comparisons=len(metrics),calls=sum(r['reviews'] for r in metrics))),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--output',required=True);p.add_argument('--workers',type=int,default=16)
    a=p.parse_args();run(a.run,a.output,a.workers)
