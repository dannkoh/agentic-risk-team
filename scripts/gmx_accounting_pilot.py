#!/usr/bin/env python3
"""Offline bounded pilot. See configs/gmx-accounting-pilot.json and its runbook."""
import argparse
from collections import Counter
import hashlib
import json
import platform
from pathlib import Path
import resource
import time
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import pyarrow.parquet as pq

from gmx_pilot import source_v1,source_v2
from gmx_pilot.data import Market,load_config,save_json,write_parquet,sha,serial
from gmx_pilot.sources import normalize
from gmx_pilot.replay import replay_window


_MARKET=None


def task(args):
    return replay_window(*args[:3],_MARKET,*args[3:])


def run(config_path,out,replay_only=False,workers=1,resume=False):
    global _MARKET
    started=time.perf_counter()
    config=load_config(config_path)
    root=Path(config['dataset_root'])
    if root==out or root in out.parents:
        raise ValueError('Output must be outside source dataset')
    if out.exists() and not replay_only and not resume:
        raise ValueError('Output already exists; use a new output or --replay-only')
    if resume and out.exists():
        if (out/'run-manifest.json').exists() or json.loads((out/'config.json').read_text())!=config:
            raise ValueError('Resume only an unfinished run with identical configuration')
    out.mkdir(parents=True,exist_ok=True)
    manifest_path=root/'_control/manifests/account-preparation.json'
    if sha(manifest_path)!=config['account_manifest_sha256']:
        raise ValueError('Account manifest checksum mismatch')
    manifest=json.loads(manifest_path.read_text())
    if manifest['generation']!=config['generation']:
        raise ValueError('Account generation mismatch')
    preserved={str(p):sha(p) for p in [manifest_path,root/'_control/manifests/binance-files.json']}
    windows=config['windows']
    reused_source_adapters=[]
    if replay_only:
        if json.loads((out/'config.json').read_text())!=config:
            raise ValueError('Replay configuration changed')
        records=pq.read_table(out/'source_records.parquet').to_pylist()
        instructions=pq.read_table(out/'source_instructions.parquet').to_pylist()
        segments=json.loads((out/'segments.json').read_text())
        anchors=json.loads((out/'source-anchors.json').read_text())
        complications=json.loads((out/'complications.json').read_text())
        source_inputs=json.loads((out/'source-inputs.json').read_text())
        diagnostics=json.loads((out/'source-diagnostics.json').read_text())
    else:
        save_json(out/'config.json',config)
        def extract_or_resume(label,module):
            dest=out/label
            rec=dest/('records.parquet' if label=='v1' else 'records.jsonl')
            if resume and rec.exists():
                reused_source_adapters.append(label)
                result={}
                for name in ('records','anchors','diagnostics','inputs'):
                    path=dest/(name+('.parquet' if label=='v1' and name=='records' else
                                    '.jsonl' if label=='v2' and name in ('records','anchors') else '.json'))
                    result[name]=(pq.read_table(path).to_pylist() if path.suffix=='.parquet' else
                                  [json.loads(x) for x in path.read_text().splitlines()] if path.suffix=='.jsonl' else
                                  json.loads(path.read_text()))
                return result
            return module.extract(root,manifest,windows,out)
        first=extract_or_resume('v1',source_v1)
        second=extract_or_resume('v2',source_v2)
        raw=first['records']+second['records']
        counts=Counter(r['window_id'] for r in raw)
        if len(raw)>20000 or any(n>2000 for n in counts.values()):
            raise ValueError('Primary source action cap exceeded before replication')
        anchors=first['anchors']+second['anchors']
        source_inputs=first['inputs']+second['inputs']
        diagnostics=[]
        for label,result in [('v1',first),('v2',second)]:
            d=result['diagnostics']
            diagnostics.extend(d if isinstance(d,list) else [dict(protocol=label,details=d)])
        records,instructions,segments,complications=normalize(raw,anchors,windows)
        write_parquet(out/'source_records.parquet',records)
        write_parquet(out/'source_instructions.parquet',instructions)
        save_json(out/'source-anchors.json',anchors)
        save_json(out/'segments.json',segments)
        save_json(out/'complications.json',complications)
        save_json(out/'source-inputs.json',source_inputs)
        save_json(out/'source-diagnostics.json',diagnostics)
    source_seconds=time.perf_counter()-started
    print(f'Source ready: {len(records)} primary records; {len(instructions)} candidate instructions; '+
          f'{sum(bool(s["censor_reasons"]) for s in segments)} censored windows',flush=True)
    market_start=time.perf_counter()
    _MARKET=Market.load(root,windows)
    save_json(out/'market-inputs.json',_MARKET.inputs)
    # Assert continuity on the bounded admitted intervals, including trailing context.
    for w,s in zip(windows,segments):
        for t in range(w['start_ms']-60000,s['effective_end_ms'],60000):
            for a in ('BTC','ETH'):
                if t not in _MARKET.candles[a]:
                    raise ValueError(f'Missing required bounded price {w["id"]} {a} {t}')
    market_seconds=time.perf_counter()-market_start
    jobs=[]
    for w,s in zip(windows,segments):
        for capital in config['capitals']:
            for regime,rates in config['regimes'].items():
                jobs.append((w,s,[r for r in instructions if r['window_id']==w['id']],capital,regime,rates))
    replay_start=time.perf_counter()
    journal=[];fills=[];accounts=[];positions=[];combined=[];summaries=[]
    # Fork shares immutable market input on this local Mac; worker count is bounded.
    pool=ProcessPoolExecutor(max_workers=workers,mp_context=multiprocessing.get_context('fork')) if workers>1 else None
    results=pool.map(task,jobs,chunksize=1) if pool else map(task,jobs)
    for i,res in enumerate(results):
        journal.extend(res['journal']);fills.extend(res['fills']);accounts.extend(res['accounts'])
        positions.extend(res['positions']);combined.extend(res['combined']);summaries.append(res['summary'])
        if (i+1)%9==0:
            print(f'Replayed {i+1}/{len(jobs)} scenarios; latest window {res["summary"]["window_id"]}',flush=True)
    if pool:pool.shutdown()
    replay_seconds=time.perf_counter()-replay_start
    tables={'execution_journal':journal,'simulated_fills':fills,'account_snapshots':accounts,
            'position_summary':positions,'combined_positions':combined,'scenario_summary':summaries}
    for name,rows in tables.items():write_parquet(out/(name+'.parquet'),rows)
    # Stable economic digests support a separately executed repeat comparison;
    # producing a digest alone is not evidence that a repeat passed.
    replay_digests=[]
    for job,summary in zip(jobs,summaries):
        replay_digests.append(dict(window_id=summary['window_id'],scenario_id=summary['scenario_id'],
            economic_sha256=hashlib.sha256(json.dumps(serial({k:v for k,v in summary.items() if k!='elapsed_seconds'}),sort_keys=True).encode()).hexdigest()))
    save_json(out/'economic-digests.json',replay_digests)
    checks={
        'source_manifest_unchanged':all(sha(Path(p))==v for p,v in preserved.items()),
        'bounds_accounts':len({w['account'] for w in windows})<=8,
        'bounds_primary_actions':len(records)<=20000 and all(s['primary_actions']<=2000 for s in segments),
        'all_nine_scenarios_per_window':len(summaries)==len(windows)*9,
        'cash_reconciles':all(s['max_reconciliation_error']<=__import__('decimal').Decimal('1e-18') for s in summaries),
        'no_future_completed_candle':all(r.get('latest_completed_at_ms',r['time_ms'])<=r['time_ms'] for r in journal),
        'strictly_next_minute_fills':all(r['time_ms']==(r['source_time_ms']//60000+1)*60000 for r in journal if r['event_type']=='instruction'),
        'rejected_and_noop_have_no_commission':all(r['commission_delta']==0 for r in journal if r.get('status') in ('rejected','noop')),
        'source_history_not_scenario_replicated':all('scenario_id' not in r for r in records),
        'margin_not_cash_spending':all(abs(s['cash']-(__import__('decimal').Decimal(s['capital'])+s['realised']+s['funding']-s['commission']))<=__import__('decimal').Decimal('1e-18') for s in summaries),
    }
    if not all(checks.values()):raise ArithmeticError(checks)
    save_json(out/'verification.json',dict(checks=checks,status='passed',tolerance_usdt='1e-18',
        decimal_precision=60,repeat_verification='pending explicit repeat',
        note='Source checks, scenario invariants and separate unit/integration tests; no wallet-cash replication claim.'))
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if platform.system()!='Darwin':rss*=1024
    child=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    if platform.system()!='Darwin':child*=1024
    code=Path(__file__).parent
    codepins=[dict(path=str(p),sha256=sha(p)) for p in sorted((code/'gmx_pilot').glob('*.py'))]+[dict(path=str(Path(__file__)),sha256=sha(Path(__file__)))]
    output_size=sum(p.stat().st_size for p in out.rglob('*') if p.is_file())
    run_manifest=dict(status='complete',generation=config['generation'],config_sha256=sha(out/'config.json'),
        code=codepins,rows={k:len(v) for k,v in tables.items()},source_records=len(records),
        instructions=len(instructions),source_seconds=source_seconds,market_seconds=market_seconds,
        source_stage_mode='stored_normalized_sources' if replay_only else ('resumed_adapter_extracts' if reused_source_adapters else 'fresh_offline_extraction'),
        reused_source_adapters=reused_source_adapters,
        replay_seconds=replay_seconds,elapsed_seconds=time.perf_counter()-started,
        workers=workers,peak_rss_bytes=rss,max_child_rss_bytes=child,
        memory_measurement='peak parent RSS and maximum child RSS, not concurrent aggregate',
        output_bytes=output_size,active_account_scenario_minutes=sum(s['active_minutes'] for s in summaries),
        scope='8 accounts at most, each separately reset window across9 related scenarios; no population replay',
        source_manifest_sha256=config['account_manifest_sha256'],
        ancillary_untimed_unallocated_swap_fee_records=1932,
        funding_boundary_convention='Exact-boundary funding before new opening quotes/fills; funding-triggered maintenance uses the latest already-established minute-open valuation snapshot. Between boundaries it uses the current minute-open snapshot.',
        observations='Whole fills at minute opening prices, sufficient liquidity assumed; latest completed candle immediately available; no current-minute future HLC/volume.',
        authoritative_brief='/Users/daniel/.codex/attachments/5266acf5-fdf6-442b-8606-8a1520ea4cb6/pasted-text.txt')
    save_json(out/'run-manifest.json',run_manifest)
    try:
        from gmx_pilot.report import build
        build(out)
    except ImportError:
        print('Reporter not yet installed; invoke after available.',flush=True)
    return run_manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=Path(__file__).parents[1]/'configs/gmx-accounting-pilot.json')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--replay-only',action='store_true')
    parser.add_argument('--resume',action='store_true',help='Resume an unfinished run with identical config')
    parser.add_argument('--workers',type=int,default=1)
    args=parser.parse_args()
    if not 1<=args.workers<=8:parser.error('workers must be1..8')
    result=run(args.config.resolve(),args.output.resolve(),args.replay_only,args.workers,args.resume)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
