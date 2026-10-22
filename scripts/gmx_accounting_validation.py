#!/usr/bin/env python3
"""Offline bounded validation runner with worker-local incremental Parquet output."""
import argparse
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
from datetime import datetime,timezone
import json
import multiprocessing
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time

import pyarrow.parquet as pq
from gmx_pilot.data import Market,save_json,write_parquet,sha
from gmx_pilot.sources import normalize
from gmx_pilot.replay import replay_window
from gmx_pilot.streaming import PartSink

_MARKET=_CONFIG=_INSTRUCTIONS=_SEGMENTS=None
EFFECTIVE_LIMITS={
    'original':dict(accounts=8,windows_per_account=2,days_per_window=30,primary_actions_per_window=2000,primary_actions_total=20000),
    'additional':dict(accounts=64,windows_per_account=1,days_per_window=30,primary_actions_per_window=5000,primary_actions_total=100000)}
# The pilot's five capitals plus intermediate and larger levels (added 22 Oct 2026 for the pre-trade
# real-book rows): the same source trades at more starting capitals give more leverage/room states.
CAPITALS=['500','1000','2500','5000','10000','25000','50000','100000','250000','1000000']


def load_config(path):
    c=json.loads(Path(path).read_text());seen=defaultdict(list)
    for w in c['windows']:
        w['account']=w['account'].lower()
        for key in ('start','end'):
            w[key+'_ms']=int(datetime.fromisoformat(w[key]).replace(tzinfo=timezone.utc).timestamp()*1000)
        if not 0<w['end_ms']-w['start_ms']<=30*86400000:raise ValueError('Window duration')
        seen[w['account']].append(w)
    originals={w['account'] for w in c['windows'] if w.get('cohort','original')=='original'}
    added={w['account'] for w in c['windows'] if w.get('cohort')=='additional'}
    if originals&added or len(originals)>8 or len(added)>64:raise ValueError('Account bounds')
    if any(len(v)>(1 if k in added else 2) for k,v in seen.items()):raise ValueError('Window count')
    if len({w['id'] for w in c['windows']})!=len(c['windows']):raise ValueError('Duplicate window')
    if c['commission']!='0.0005' or c['slippage']!='0' or c['extra_forced_exit_charge']!='0':raise ValueError('Fixed costs changed')
    if c['regimes']!={'A':{'initial':'0.10','maintenance':'0.005'},'B':{'initial':'0.05','maintenance':'0.005'},'C':{'initial':'0.01','maintenance':'0.005'}}:raise ValueError('Margin conventions changed')
    if not set(c['capitals'])<=set(CAPITALS):raise ValueError('Capital conventions')
    return c


def job_task(spec):
    job,wi,capital,regime,out,buffer=spec
    window=_CONFIG['windows'][wi]
    sink=PartSink(out,job,buffer)
    res=replay_window(window,_SEGMENTS[wi],_INSTRUCTIONS[window['id']],_MARKET,
        capital,regime,_CONFIG['regimes'][regime],sink=sink,capture_predecision=True)
    for name,key in [('position_summary','positions'),('combined_positions','combined')]:
        for row in res[key]:sink.append(name,row)
    sink.append('scenario_summary',res['summary'])
    info=sink.close();info.update(job=job,summary=res['summary'])
    return info


def authenticated_cache(folder,root):
    inv=[]
    for label in ('source-inputs.json','market-inputs.json'):
        p=folder/label
        if p.exists():inv+=json.loads(p.read_text())
    checked=[];seen={}
    for item in inv:
        p=Path(item['path']);p=p if p.is_absolute() else root/p
        expected=item['sha256']
        if str(p) in seen:
            if seen[str(p)]!=expected:raise ValueError('Conflicting input pins')
            continue
        actual=sha(p)
        if actual!=expected:raise ValueError('Input checksum mismatch '+str(p))
        seen[str(p)]=expected
        checked.append(dict(path=str(p),expected_sha256=expected,actual_sha256=actual,status='verified'))
    return checked


def validate_source_cache(folder,config):
    manifest=json.loads((folder/'run-manifest.json').read_text())
    if manifest.get('status')!='complete':raise ValueError('Source cache is not a completed run')
    pins=manifest.get('source_artifacts',[])
    delivery=folder/'delivery-manifest.json'
    if delivery.exists():pins+=json.loads(delivery.read_text())['files']
    by_path={}
    for pin in pins:
        if pin['path'] in by_path and by_path[pin['path']]!=pin['sha256']:
            raise ValueError('Conflicting source cache artifact pins '+pin['path'])
        by_path[pin['path']]=pin['sha256']
    required=['config.json','source_records.parquet','source-anchors.json',
              'source-inputs.json','source-diagnostics.json']
    checked=[]
    for name in required:
        if name not in by_path:raise ValueError('Unpinned source cache artifact '+name)
        actual=sha(folder/name)
        if actual!=by_path[name]:raise ValueError('Source cache artifact checksum mismatch '+name)
        checked.append(dict(path=str(folder/name),expected_sha256=by_path[name],actual_sha256=actual,status='verified'))
    prior=json.loads((folder/'config.json').read_text())
    for key in ('generation','account_manifest_sha256','dataset_root'):
        if prior[key]!=config[key]:raise ValueError('Source cache provenance mismatch '+key)
    windows={w['id']:w for w in prior['windows']}
    for w in config['windows']:
        old=windows.get(w['id'])
        if old is None:raise ValueError('Source cache lacks window '+w['id'])
        if any(old[k]!=w[k] for k in ('account','start_ms','end_ms')):
            raise ValueError('Source cache window definition changed '+w['id'])
    return checked


def prepare(c,out,cache=None):
    root=Path(c['dataset_root']);mp=root/'_control/manifests/account-preparation.json'
    if sha(mp)!=c['account_manifest_sha256']:raise ValueError('Account manifest pin mismatch')
    verification=[dict(path=str(mp),expected_sha256=c['account_manifest_sha256'],actual_sha256=sha(mp),status='verified')]
    if cache:
        cache=Path(cache);verification+=validate_source_cache(cache,c)
        verification+=authenticated_cache(cache,root)
        ids={w['id'] for w in c['windows']}
        raw=[r for r in pq.read_table(cache/'source_records.parquet').to_pylist() if r['window_id'] in ids]
        anchors=[r for r in json.loads((cache/'source-anchors.json').read_text()) if r['window_id'] in ids]
        inputs=json.loads((cache/'source-inputs.json').read_text())
        diagnostics=json.loads((cache/'source-diagnostics.json').read_text())
    else:
        from gmx_pilot import source_v1,source_v2
        manifest=json.loads(mp.read_text())
        if manifest['generation']!=c['generation']:raise ValueError('Generation mismatch')
        limits=dict(accounts=72,windows_per_account=2,days_per_window=30,
                    primary_actions_per_window=5000,primary_actions_total=120000,memory_gib=16)
        a=source_v1.extract(root,manifest,c['windows'],out,limits=limits)
        b=source_v2.extract(root,manifest,c['windows'],out,limits=limits)
        raw=a['records']+b['records'];anchors=a['anchors']+b['anchors'];inputs=a['inputs']+b['inputs']
        diagnostics=[]
        for label,r in [('v1',a),('v2',b)]:
            d=r['diagnostics'];diagnostics.extend(d if isinstance(d,list) else [dict(protocol=label,details=d)])
        save_json(out/'source-inputs.json',inputs)
        verification+=authenticated_cache(out,root)
    counts=Counter(r['window_id'] for r in raw)
    added=sum(counts[w['id']] for w in c['windows'] if w.get('cohort')=='additional')
    original=sum(counts[w['id']] for w in c['windows'] if w.get('cohort','original')=='original')
    if added>100000 or original>20000:raise ValueError('Primary total bound')
    if any(counts[w['id']]>(5000 if w.get('cohort')=='additional' else 2000) for w in c['windows']):raise ValueError('Primary window bound')
    records,instructions,segments,complications=normalize(raw,anchors,c['windows'])
    write_parquet(out/'source_records.parquet',records);write_parquet(out/'source_instructions.parquet',instructions)
    for name,value in [('source-anchors',anchors),('source-inputs',inputs),('source-diagnostics',diagnostics),('segments',segments),('complications',complications),('input-verification',verification)]:save_json(out/(name+'.json'),value)
    return records,instructions,segments,verification


def run(config,out,workers=8,buffer_rows=65536,max_inflight=None,memory_gib=128,cache=None):
    global _MARKET,_CONFIG,_INSTRUCTIONS,_SEGMENTS
    started=time.perf_counter();c=load_config(config);root=Path(c['dataset_root'])
    out=out.resolve()
    if root==out or root in out.parents:raise ValueError('Never write in dataset')
    if out.exists() and any(out.iterdir()):raise ValueError('Run output must be empty/new')
    out.mkdir(parents=True,exist_ok=True);save_json(out/'config.json',c)
    queue=max_inflight or workers*2
    if workers<1 or workers>24 or queue<workers or buffer_rows<1:raise ValueError('Worker/buffer/queue limits')
    def over_limit(*_):raise MemoryError('Configured simultaneous RSS ceiling exceeded')
    previous_handler=signal.signal(signal.SIGUSR1,over_limit)
    monitor=subprocess.Popen([sys.executable,str(Path(__file__).parent/'gmx_pilot/memory_watch.py'),
        '--pid',str(os.getpid()),'--out',str(out),'--ceiling',str(int(memory_gib*1024**3))])
    pool=None
    try:
        records,instructions,segments,verified=prepare(c,out,cache)
        source_seconds=time.perf_counter()-started
        print(f'Source: {len(records)} primary, {len(instructions)} exposure instructions, {sum(bool(s["censor_reasons"]) for s in segments)} censored windows',flush=True)
        mt=time.perf_counter();_MARKET=Market.load(root,c['windows'])
        save_json(out/'market-inputs.json',_MARKET.inputs)
        for item in _MARKET.inputs:
            p=Path(item['path']);p=p if p.is_absolute() else root/p
            verified.append(dict(path=str(p),expected_sha256=item['sha256'],actual_sha256=sha(p),status='verified'))
        save_json(out/'input-verification.json',verified)
        for w,s in zip(c['windows'],segments):
            for t in range(w['start_ms']-60000,s['effective_end_ms'],60000):
                if any(t not in _MARKET.candles[a] for a in ('BTC','ETH')):raise ValueError(f'Missing candle {w["id"]} {t}')
        market_seconds=time.perf_counter()-mt
        _CONFIG=c;_SEGMENTS=segments;_INSTRUCTIONS=defaultdict(list)
        for r in instructions:_INSTRUCTIONS[r['window_id']].append(r)
        jobs=[]
        for wi in range(len(c['windows'])):
            for capital in c['capitals']:
                for regime in c['regimes']:jobs.append((len(jobs),wi,capital,regime,str(out),buffer_rows))
        # Workers share immutable market/source caches. Only small specs/results cross the bounded queue.
        rt=time.perf_counter();pool=ProcessPoolExecutor(max_workers=workers,mp_context=multiprocessing.get_context('fork'))
        pending={};cursor=0;results=[]
        while cursor<len(jobs) or pending:
            while cursor<len(jobs) and len(pending)<queue:
                future=pool.submit(job_task,jobs[cursor]);pending[future]=cursor;cursor+=1
            completed,_=wait(pending,timeout=1,return_when=FIRST_COMPLETED)
            for future in completed:
                results.append(future.result());del pending[future]
                if len(results)%15==0 or len(results)==len(jobs):print(f'Replay {len(results)}/{len(jobs)}',flush=True)
        pool.shutdown();pool=None;replay_seconds=time.perf_counter()-rt
        results.sort(key=lambda x:x['job']);tables=defaultdict(list);rows=Counter();summaries=[]
        for r in results:
            rows.update(r['rows']);summaries.append(r['summary'])
            for part in r['parts']:tables[part['table']].append(part)
        save_json(out/'scenario-summaries.json',summaries)
        checks=dict(cash_reconciles=all(s['max_reconciliation_error']<=__import__('decimal').Decimal('1e-18') for s in summaries),
            all_scenarios=len(summaries)==len(jobs),queue_bounded=True,
            buffers_bounded=all(r['peak_buffered_rows']<=buffer_rows for r in results),
            authenticated_inputs=all(v['expected_sha256']==v['actual_sha256'] for v in verified))
        if not all(checks.values()):raise AssertionError(checks)
        save_json(out/'verification.json',dict(status='passed',checks=checks,tolerance_usdt='1e-18'))
        (out/'memory-monitor.stop').touch();monitor.wait(timeout=10)
        manifest=dict(status='complete',generation=c['generation'],config_sha256=sha(out/'config.json'),
            effective_limits=EFFECTIVE_LIMITS,
            tables=dict(tables),rows=dict(rows),source_records=len(records),instructions=len(instructions),
            scenarios=len(jobs),workers=workers,buffer_rows=buffer_rows,max_inflight=queue,
            memory_ceiling_gib=memory_gib,source_seconds=source_seconds,market_seconds=market_seconds,
            replay_seconds=replay_seconds,elapsed_seconds=time.perf_counter()-started,
            active_account_scenario_minutes=sum(s['active_minutes'] for s in summaries),
            memory=json.loads((out/'memory-summary.json').read_text()),parent_lifetime_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            output_bytes=sum(p.stat().st_size for p in out.rglob('*') if p.is_file()),
            source_cache=str(cache) if cache else None,
            source_artifacts=[dict(path=p,sha256=sha(out/p)) for p in
                ('config.json','source_records.parquet','source_instructions.parquet','source-anchors.json',
                 'source-inputs.json','source-diagnostics.json','segments.json','complications.json','market-inputs.json')],
            code=[dict(path=str(p),sha256=sha(p)) for p in sorted((Path(__file__).parent/'gmx_pilot').glob('*.py'))]+[dict(path=str(Path(__file__)),sha256=sha(Path(__file__)))])
        save_json(out/'run-manifest.json',manifest)
        return {k:manifest[k] for k in ('status','source_records','instructions','scenarios','elapsed_seconds','replay_seconds','output_bytes','memory')}
    except BaseException as exc:
        if pool:
            for process in list(pool._processes.values()):process.terminate()
            pool.shutdown(wait=True,cancel_futures=True)
        save_json(out/'failure.json',dict(error=repr(exc)))
        raise
    finally:
        (out/'memory-monitor.stop').touch()
        monitor.wait(timeout=10)
        signal.signal(signal.SIGUSR1,previous_handler)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=int,default=8)
    p.add_argument('--buffer-rows',type=int,default=65536);p.add_argument('--max-inflight',type=int)
    p.add_argument('--memory-gib',type=float,default=128);p.add_argument('--source-cache',type=Path)
    a=p.parse_args();print(json.dumps(run(a.config,a.output,a.workers,a.buffer_rows,a.max_inflight,a.memory_gib,a.source_cache),indent=2))
