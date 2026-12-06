"""Minute/funding event clock; no future candle components are accessed."""
from collections import defaultdict
from time import perf_counter
from .engine import Engine
from .data import serial
import json


def replay_window(window,segment,instructions,market,capital,regime,rates, *, sink=None, capture_predecision=False):
    began=perf_counter()
    scenario_id=f'{regime}_{capital}'
    ids=dict(window_id=window['id'],account=window['account'],scenario_id=scenario_id,capital=capital,regime=regime)
    engine=Engine(capital,rates['initial'],rates['maintenance'])
    start,stop=window['start_ms'],segment['effective_end_ms']
    queued=defaultdict(list)
    for r in instructions:
        if r['window_id']==window['id'] and r['fill_eligible']:
            queued[r['decision_time_ms']].append(r)
    for group in queued.values():group.sort(key=lambda r:r['source_sequence'])
    settlements=defaultdict(list)
    for e in market.funding:
        if start<=e['time_ms']<stop:
            settlements[e['time_ms']].append(e)
    # Only iterate minute-by-minute while positions are open; skip flat spans.
    external=sorted(set(queued)|set(settlements))
    cursor=0;t=start
    account_rows=[]
    counts=dict(admissions=0,rejections=0,noops=0,executions=0,funding_postings=0,
                increase_requests=0,executed_reductions=0,source_liquidation_instructions=0)
    def drain():
        for event in engine.journal:
            if event['event_type']=='instruction':
                counts['increase_requests']+=event.get('kind')=='increase'
                counts['source_liquidation_instructions']+=event.get('kind')=='source_liquidation'
                counts['admissions']+=event.get('status')=='accepted'
                counts['rejections']+=event.get('status')=='rejected'
                counts['noops']+=event.get('status')=='noop'
                counts['executed_reductions']+=event.get('status')=='filled'
            counts['funding_postings']+=event['event_type']=='funding'
            sink.append('execution_journal',dict(ids,**event))
        for event in engine.fills:sink.append('simulated_fills',dict(ids,**event))
        counts['executions']+=len(engine.fills)
        engine.journal.clear();engine.fills.clear()
    def account(row):
        if sink:sink.append('account_snapshots',row)
        else:account_rows.append(row)
    active_minutes=0
    engine.mark(start,market.opens(start))
    while t<stop:
        is_boundary=t%60000==0
        before=len(engine.journal)
        if t in settlements:
            batch=[]
            for e in settlements[t]:
                p=market.completed(e['asset'],t)
                batch.append(dict(e,valuation_price=str(p['close'])))
            engine.funding_batch(batch,t)
        if is_boundary:
            engine.mark(t,market.opens(t))
            for r in queued.get(t,[]):
                old=len(engine.journal)
                pre=(json.dumps(serial(dict(account=engine.snapshot(),prices=engine.prices,
                    valuation_time_ms=engine.price_time_ms)),sort_keys=True) if capture_predecision else None)
                engine.instruction(r,t)
                # Trailing context is the latest completed candle: no extra bar embargo.
                for ev in engine.journal[old:]:
                    if ev['event_type']=='instruction':
                        if pre is not None:ev['pre_decision_json']=pre
                        trail=market.completed(r['asset'],t)
                        ev.update(order_quality=r['order_quality'],source_sequence=r['source_sequence'],
                            source_size_before_raw=r['pre_size_raw'],source_size_after_raw=r['post_size_raw'],
                            latest_completed_at_ms=trail['completed_at_ms'],trailing_close=trail['close'],
                            fill_candle_source_id=market.candles[r['asset']][t]['source_id'])
        snapshot=engine.snapshot()
        if is_boundary and snapshot['gross']:
            active_minutes+=1
        if snapshot['gross'] or len(engine.journal)!=before or t==start:
            account(dict(ids,time_ms=t,**snapshot))
        if sink:drain()
        while cursor<len(external) and external[cursor]<=t:cursor+=1
        nxt=external[cursor] if cursor<len(external) else stop
        if snapshot['gross']:
            nxt=min(nxt,(t//60000+1)*60000)
        if nxt<=t:raise ArithmeticError('Nonadvancing event clock')
        t=nxt
    # Do not execute at the exclusive end or invent a source close.
    final_time=max(start,stop-1)
    final=engine.snapshot()
    account(dict(ids,time_ms=final_time,observation='segment_end',**final))
    journal=[dict(ids,**r) for r in engine.journal]
    fills=[dict(ids,**r) for r in engine.fills]
    source_events=[r for r in journal if r['event_type']=='instruction']
    summary=dict(ids,**final,admissions=sum(r.get('status')=='accepted' for r in source_events),
        rejections=sum(r.get('status')=='rejected' for r in source_events),
        noops=sum(r.get('status')=='noop' for r in source_events),executions=len(fills),
        funding_postings=sum(r['event_type']=='funding' for r in journal),
        peak_equity=engine.peak_equity,min_equity=engine.min_equity,max_drawdown=engine.max_drawdown,
        peak_gross=engine.peak_gross,peak_leverage=engine.peak_leverage,peak_initial=engine.peak_initial,
        max_reconciliation_error=engine.max_reconciliation_error,
        active_minutes=active_minutes,elapsed_seconds=perf_counter()-began,
        start_ms=start,end_ms=stop,censored=bool(segment['censor_reasons']),
        end_valuation_time_ms=engine.price_time_ms,
        starting_convention=segment['starting_convention'])
    if sink:summary.update(counts)
    return dict(journal=journal,fills=fills,accounts=account_rows,summary=summary,
        positions=[dict(ids,time_ms=final_time,**r) for r in engine.position_rows(final_time)],
        combined=[dict(ids,time_ms=final_time,**r) for r in engine.combined_rows(final_time)])
