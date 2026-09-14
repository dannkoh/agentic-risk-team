#!/usr/bin/env python3
"""Bounded public GMX coverage reads, cached with exact response bytes."""
import argparse
from datetime import datetime, timezone
import csv
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'.local/gmx-audit/coverage'
V1='https://api.goldsky.com/api/public/project_cmgptuc4qhclc01rh9s4q554a/subgraphs/gmx-arbitrum-stats/synts-stats-230627214534-0265e1f/gn'
V2='https://gmx.squids.live/gmx-synthetics-arbitrum:prod/api/graphql'
OFFLINE=False


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2)+'\n')


def read(url,payload,tag,cap=1024*1024):
    request_bytes=json.dumps(payload,sort_keys=True).encode()
    key=hashlib.sha256(url.encode()+b'\n'+request_bytes).hexdigest()
    path=OUT/'responses'/key
    meta_path=path.with_suffix('.meta.json')
    if meta_path.exists():
        meta=json.loads(meta_path.read_text())
        if not path.exists():raise RuntimeError(f'Cached request failed: {meta}')
        raw=path.read_bytes()
        assert hashlib.sha256(raw).hexdigest()==meta['sha256']
    else:
        if OFFLINE:raise RuntimeError(f'Offline response absent for {tag}')
        lp=OUT/'request-ledger.json'
        ledger=json.loads(lp.read_text()) if lp.exists() else {'attempts':0,'response_bytes':0}
        if ledger['attempts']>=150 or ledger['response_bytes']+cap+1>30*1024*1024:raise RuntimeError('Coverage probe budget reached')
        ledger['attempts']+=1;save(lp,ledger)
        meta={'url':url,'request':payload,'tag':tag,'time_utc':datetime.now(timezone.utc).isoformat(),'cap':cap}
        started=time.monotonic()
        try:
            req=urllib.request.Request(url,data=request_bytes,headers={'Content-Type':'application/json','User-Agent':'bounded-historical-data-research/1.0'})
            try: response=urllib.request.urlopen(req,timeout=25)
            except urllib.error.HTTPError as exc:response=exc
            with response:
                raw=response.read(cap+1);meta['status']=response.status
            ledger['response_bytes']+=len(raw);save(lp,ledger)
            meta.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),truncated=len(raw)>cap,elapsed_seconds=time.monotonic()-started)
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        except Exception as exc:
            meta['error']=str(exc);save(meta_path,meta);raise
        save(meta_path,meta)
        time.sleep(1)
    if meta.get('truncated') or meta.get('status')!=200:raise RuntimeError(f'Request did not succeed: {meta_path}')
    parsed=json.loads(raw)
    if isinstance(parsed,dict) and parsed.get('errors'):raise RuntimeError(parsed['errors'])
    return parsed


def gql(url,query,tag):return read(url,{'query':query},tag)['data']


def schemas():
    spec={
      V1:['TradingStat','VolumeStat','HourlyVolume','HourlyFee','UserStat'],
      V2:['TradeActionConnection','VolumeStat','VolumeStatConnection','Position','PositionChange','AccountStat'],
    }
    for label,url in [('v1',V1),('v2',V2)]:
        query='{'+ ' '.join(f't{i}:__type(name:"{n}"){{name fields{{name type{{name kind ofType{{name kind}}}}}}}}' for i,n in enumerate(spec[url]))+' q:__schema{queryType{fields{name}}}}'
        data=gql(url,query,label+' schemas')
        save(OUT/(label+'-schema.json'),data)
        print(label, 'schema saved',flush=True)


def stamp(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp())


END=stamp('2026-09-13')  # Exclude the incomplete current UTC day.
START=stamp('2021-09-13')


def collect():
    """Keyset-pagination avoids offset drift and fixes the upper time boundary."""
    for label,url,entity,period,fields in [
        ('v1',V1,'userStats','daily','id timestamp period actionCount actionMarginCount uniqueMarginCount'),
        ('v2',V2,'volumeInfos','1d','id timestamp period marginVolumeUsd volumeUsd'),
    ]:
        rows=[];cursor=stamp('2021-08-01')-1
        for page in range(20):
            if label=='v1':
                spec=f'first:250,orderBy:timestamp,orderDirection:asc,where:{{period:{period},timestamp_gt:{cursor},timestamp_lt:{END}}}'
            else:
                spec=f'limit:250,orderBy:timestamp_ASC,where:{{period_eq:"{period}",timestamp_gt:{cursor},timestamp_lt:{END}}}'
            items=gql(url,'{rows:'+entity+'('+spec+'){'+fields+'}}',f'{label} daily page {page}')['rows']
            assert all(x['period']==period and cursor<x['timestamp']<END for x in items)
            assert len({x['timestamp'] for x in items})==len(items), 'Daily timestamp collision would invalidate this cursor'
            assert items==sorted(items,key=lambda x:x['timestamp'])
            rows.extend(items)
            if len(items)<250:break
            cursor=items[-1]['timestamp']
        else:raise RuntimeError('Daily pagination bound reached before terminal page')
        assert len({x['id'] for x in rows})==len(rows)
        save(OUT/(label+'-daily.json'),rows)
        print(label,'daily rows',len(rows),flush=True)
    counts={}
    periods=[(str(year),stamp(f'{year}-01-01'),min(END,stamp(f'{year+1}-01-01'))) for year in range(2023,2027)]
    periods += [('trailing_year',stamp('2025-09-13'),END)]
    for label,begin,end in periods:
        q='{n:positionChangesConnection(orderBy:[id_ASC],where:{timestamp_gte:'+str(begin)+',timestamp_lt:'+str(end)+'}){totalCount}}'
        counts[label]={'from':begin,'to_exclusive':end,'position_changes':gql(V2,q,'v2 count '+label)['n']['totalCount']}
        print(label,'position changes',counts[label]['position_changes'],flush=True)
    save(OUT/'v2-counts.json',counts)
    # The same fixed field selection for each year makes byte comparisons meaningful.
    fields='id type orderKey positionKey account market collateralToken isLong sizeInUsd sizeInTokens sizeDeltaUsd sizeDeltaInTokens collateralAmount collateralTokenPriceMin collateralDeltaAmount executionPrice priceImpactUsd basePnlUsd feesAmount block timestamp'
    samples={}
    for label,begin,end in periods[:4]:
        q='{rows:positionChanges(limit:100,orderBy:[timestamp_ASC,id_ASC],where:{timestamp_gte:'+str(begin)+',timestamp_lt:'+str(end)+'}){'+fields+'}}'
        samples[label]=gql(V2,q,'v2 standard row bytes '+label)['rows']
    save(OUT/'v2-row-samples.json',samples)
    analyse()


def analyse():
    v1=json.loads((OUT/'v1-daily.json').read_text())
    v2=json.loads((OUT/'v2-daily.json').read_text())
    daily={}
    for ts in range(START,END,86400):
        daily[ts]={'date_utc':datetime.fromtimestamp(ts,timezone.utc).date().isoformat(),'v1_row_present':False,'v1_margin_actions':None,'v2_row_present':False,'v2_margin_volume_usd_raw':None}
    for label,rows in [('v1',v1),('v2',v2)]:
        for row in rows:
            ts=row['timestamp']
            assert ts%86400==0
            if ts not in daily:continue
            daily[ts][label+'_row_present']=True
            daily[ts]['v1_margin_actions' if label=='v1' else 'v2_margin_volume_usd_raw']=row['actionMarginCount' if label=='v1' else 'marginVolumeUsd']
    rows=list(daily.values())
    def active(row):return (row['v1_margin_actions'] or 0)>0 or int(row['v2_margin_volume_usd_raw'] or 0)>0
    # Explicit missing and observed zero remain different values in the CSV.
    with (OUT/'daily-coverage.csv').open('w') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0])+['either_has_positive_margin_activity'])
        writer.writeheader()
        for row in rows:writer.writerow(dict(row,either_has_positive_margin_activity=active(row)))
    years={}
    for year in range(2021,2027):
        subset=[x for x in rows if x['date_utc'].startswith(str(year))]
        years[str(year)]={'days':len(subset),'v1_rows':sum(x['v1_row_present'] for x in subset),'v1_reported_margin_actions':sum(x['v1_margin_actions'] or 0 for x in subset),'v2_rows':sum(x['v2_row_present'] for x in subset),'days_with_positive_activity':sum(active(x) for x in subset)}
    counts=json.loads((OUT/'v2-counts.json').read_text())
    samples=json.loads((OUT/'v2-row-samples.json').read_text())
    byte_stats={year:{'rows':len(items),'compact_json_bytes_per_row':sum(len(json.dumps(x,separators=(',',':')).encode()) for x in items)/len(items)} for year,items in samples.items() if items}
    summary={'window_utc':['2021-09-13','2026-09-13 exclusive'],'days':len(rows),'days_with_positive_activity':sum(active(x) for x in rows),'days_without_activity_evidence':[x['date_utc'] for x in rows if not active(x)],'years':years,'v2_position_counts':counts,'v2_row_bytes':byte_stats,'daily_aggregate_rows':{'v1':len(v1),'v2':len(v2)},'interpretation':'Daily activity aggregates are a gap screen, not proof of complete individual trades, cash transfers, market prices or historical risk rules. V1 margin-action aggregates and V2 position-change rows are different counting units. Samples are early-year convenience samples, not random estimates.'}
    save(OUT/'summary.json',summary)
    print(json.dumps(summary,indent=2),flush=True)


def benchmark():
    """Five cursor pages measure this narrow field set, without a load test."""
    fields='id type orderKey positionKey account market collateralToken isLong sizeInUsd sizeInTokens sizeDeltaUsd sizeDeltaInTokens collateralAmount collateralTokenPriceMin collateralDeltaAmount executionPrice priceImpactUsd basePnlUsd feesAmount block timestamp'
    cursor='';rows=[];costs=[];failure=None
    for page in range(5):
        q='{rows:positionChanges(limit:500,orderBy:id_ASC,where:{timestamp_gte:'+str(stamp('2025-09-13'))+',timestamp_lt:'+str(END)+',id_gt:'+json.dumps(cursor)+'}){'+fields+'}}'
        payload={'query':q}
        key=hashlib.sha256(V2.encode()+b'\n'+json.dumps(payload,sort_keys=True).encode()).hexdigest()
        try:
            items=read(V2,payload,'v2 throughput page '+str(page))['data']['rows']
        except RuntimeError as exc:
            meta=json.loads((OUT/'responses'/key).with_suffix('.meta.json').read_text())
            costs.append(meta);failure={'page':page,'status':meta.get('status'),'error':str(exc)}
            break
        assert len(items)==500 and items==sorted(items,key=lambda x:x['id'])
        assert all(x['id']>cursor for x in items)
        rows.extend(items);cursor=items[-1]['id']
        costs.append(json.loads((OUT/'responses'/key).with_suffix('.meta.json').read_text()))
        save(OUT/'v2-benchmark-rows.json',rows)
    assert len({x['id'] for x in rows})==len(rows)
    save(OUT/'v2-benchmark-rows.json',rows)
    seconds=sum(x['elapsed_seconds']+1 for x in costs)
    count=len(rows);raw_bytes=sum(x['bytes'] for x in costs)
    result={'attempted_pages':len(costs),'successful_pages':count//500,'failure':failure,'rows':count,'response_bytes':raw_bytes,'http_seconds_plus_one_second_pause_per_call':seconds,'rows_per_second_in_this_probe':count/seconds,'response_bytes_per_second_in_this_probe':raw_bytes/seconds,'mechanical_one_hour_rows':3600*count/seconds,'mechanical_one_hour_bytes':3600*raw_bytes/seconds,'scope':'500-row public GraphQL pages, 21 PositionChange fields, ID order in a fixed trailing-year window. Five-attempt sequential convenience benchmark, not sustained capacity or a service guarantee. Excludes joins, raw verification, local conversion and retries. If a page fails, retain previous pages, count its time/bytes and stop without claiming complete pagination.'}
    save(OUT/'throughput.json',result);print(json.dumps(result,indent=2))


def crypto_coverage():
    """One actual ETH execution per day; narrow date filters after volume timeouts."""
    market='0x70d95587d40A2caf56bd97485aB3Eec10Bee6336'
    begin=stamp('2023-08-03');dates=list(range(begin,END,86400));rows=[]
    def query_for(subset):
        aliases=[]
        for i,ts in enumerate(subset):
            aliases.append(f'd{i}:tradeActions(limit:1,orderBy:timestamp_ASC,where:{{marketAddress_eq:"{market}",eventName_eq:"OrderExecuted",executionPrice_gt:"0",timestamp_gte:{ts},timestamp_lt:{ts+86400}}}){{id timestamp transactionHash marketAddress eventName sizeDeltaUsd executionPrice}}')
        return '{'+''.join(aliases)+'}'
    start=0
    while start<len(dates):
        # Reuse successful 30-day responses; subsequent calls use smaller groups
        # after a 30-day query timed out. Failed requests remain immutable evidence.
        subset=dates[start:start+30];query=query_for(subset)
        key=hashlib.sha256(V2.encode()+b'\n'+json.dumps({'query':query},sort_keys=True).encode()).hexdigest()
        meta_path=(OUT/'responses'/key).with_suffix('.meta.json')
        cached=json.loads(meta_path.read_text()) if meta_path.exists() else {}
        if cached.get('status')!=200:
            subset=dates[start:start+15];query=query_for(subset)
        data=gql(V2,query,f'ETH daily execution screen offset {start}')
        for i,ts in enumerate(subset):
            items=data[f'd{i}'];assert len(items)<=1
            for row in items:
                assert ts<=row['timestamp']<ts+86400 and row['marketAddress']==market and row['eventName']=='OrderExecuted' and int(row['executionPrice'])>0
            rows.append({'date_utc':datetime.fromtimestamp(ts,timezone.utc).date().isoformat(),'rows':items})
        save(OUT/'v2-eth-daily-executions.json',rows)
        print('ETH execution days examined',len(rows),flush=True)
        start+=len(subset)
    assert len({x['date_utc'] for x in rows})==len(dates)
    missing=[x['date_utc'] for x in rows if not x['rows']]
    result={'market':market,'index_token':'0x82aF49447D8a07e3bd95BD0d56f35241523fBab1','window_utc':['2023-08-03','2026-09-13 exclusive'],'days_examined':len(rows),'days_with_executed_ETH_position_action':len(rows)-len(missing),'days_without_example':missing,'scope':'One indexed ETH executed-position action per complete UTC day in the original ETH/USD pool, selected earliest in that day. This excludes non-crypto market activity as an explanation for V2 daily coverage. These daily rows have not each received independent raw-receipt validation and are not a full ETH event ledger. Two earlier PositionVolumeInfo probes timed out and remain in the response manifest.'}
    save(OUT/'crypto-coverage.json',result);print(json.dumps(result,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['schemas','collect','analyse','benchmark','crypto_coverage'])
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args();OFFLINE=args.offline
    globals()[args.command]()
