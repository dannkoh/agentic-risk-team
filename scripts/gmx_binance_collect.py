#!/usr/bin/env python3
"""Resumable public Binance USD-M 1m trade candles and funding, no simulation.

Owns only market_data/, funding_and_fees/funding/, and binance-* control files.
Original ZIP/checksum versions stay immutable; completed task pointers are atomic.
"""
from __future__ import annotations
import argparse, concurrent.futures, csv, email.utils, fcntl, gzip, hashlib, io, json, os
from pathlib import Path
import math, re, shutil, signal, tempfile, threading, time, urllib.error, urllib.parse, urllib.request, zipfile
from collections import Counter
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation

VERSION=1
BASE='https://data.binance.vision/data/futures/um/'
FUNDING='https://fapi.binance.com/fapi/v1/fundingRate'
START='2021-08-01'; END='2026-09-14'; STUDY='2021-09-13'; STUDY_END='2026-09-13'
SYMBOLS=('BTCUSDT','ETHUSDT'); RESERVE=399043633152
DECIMAL=re.compile(r'-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z')
KLINE_FIELDS=('open_time','open','high','low','close','volume','close_time','quote_volume','count','taker_buy_volume','taker_buy_quote_volume','ignore')

def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def sha(data):return hashlib.sha256(data).hexdigest()
def file_sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def merge_committed_files(existing, additions):
    """Keep additive history when a collector owns only part of the time range."""
    indexed={entry['path']:entry for entry in existing}
    if len(indexed)!=len(existing):raise ValueError('Existing manifest contains repeated paths')
    for entry in additions:
        if entry['path'] in indexed and indexed[entry['path']]!=entry:
            raise ValueError('Attempt to replace established source identity')
        indexed[entry['path']]=entry
    return sorted(indexed.values(),key=lambda entry:entry['path'])
def now():return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
def ms(date):return int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp()*1000)
def iso(value):return datetime.fromtimestamp(value/1000,timezone.utc).isoformat().replace('+00:00','Z')
def phase(value):return 'prehistory' if value<ms(STUDY) else 'study' if value<ms(STUDY_END) else 'followup'
def next_month(d):return d.replace(year=d.year+(d.month==12),month=d.month%12+1,day=1)
def identifier(task):return sha(canonical(task).encode())[:24]

def inventory():
    result=[];start=datetime.fromisoformat(START);end=datetime.fromisoformat(END)
    for symbol in SYMBOLS:
        d=start
        while d<end:
            following=next_month(d)
            for stream in ('klines','fundingRate'):
                if following<=end:
                    period=d.strftime('%Y-%m');kind='monthly';lo=ms(d.isoformat());hi=ms(following.isoformat())
                    name=f'{symbol}-'+('1m' if stream=='klines' else 'fundingRate')+f'-{period}.zip'
                    url=BASE+f'monthly/{stream}/{symbol}/'+('1m/' if stream=='klines' else '')+name
                    result.append(dict(symbol=symbol,stream=stream,kind=kind,period=period,start_ms=lo,end_ms=hi,url=url))
                elif stream=='klines':
                    day=d
                    while day<end:
                        period=day.strftime('%Y-%m-%d');name=f'{symbol}-1m-{period}.zip'
                        result.append(dict(symbol=symbol,stream=stream,kind='daily',period=period,
                            start_ms=ms(day.isoformat()),end_ms=ms((day+timedelta(days=1)).isoformat()),
                            url=BASE+f'daily/klines/{symbol}/1m/{name}'))
                        day+=timedelta(days=1)
                else:
                    result.append(dict(symbol=symbol,stream=stream,kind='rest',period=d.strftime('%Y-%m'),
                        start_ms=ms(d.isoformat()),end_ms=ms(end.isoformat()),url=FUNDING))
            d=following
    for task in result:task['id']=identifier(task)
    return result


def exact_int(raw,name):
    if not isinstance(raw,str) or not re.fullmatch(r'(?:0|[1-9][0-9]*)',raw):raise ValueError(f'Noncanonical {name}: {raw!r}')
    return int(raw)
def decimal(raw,name,positive=False,nonnegative=False):
    if not isinstance(raw,str) or not DECIMAL.fullmatch(raw):raise ValueError(f'Invalid decimal {name}: {raw!r}')
    try:value=Decimal(raw)
    except InvalidOperation as exc:raise ValueError(name) from exc
    if not value.is_finite() or positive and value<=0 or nonnegative and value<0:raise ValueError(f'Invalid {name} sign/value')
    return value

def validate_checksum(text,filename):
    lines=text.strip().splitlines()
    if len(lines)!=1:raise ValueError('Expected one official checksum entry')
    parts=lines[0].split()
    if len(parts)!=2 or not re.fullmatch('[0-9a-fA-F]{64}',parts[0]) or parts[1].lstrip('*')!=filename:
        raise ValueError('Checksum filename or digest differs')
    return parts[0].lower()

def common(task,source_ref,source_sha,line):
    return {'exchange':'binance','product':'USD-M perpetual','symbol':task['symbol'],
        'source_url':task['url'],'source_ref':source_ref,'source_sha256':source_sha,
        'source_row_number':line,'timestamp_unit':'milliseconds','publication_time_known':False,
        'source_kind':task['kind'],'task_id':task['id']}

def candle(row,task,ref,digest,line):
    if len(row)!=12:raise ValueError('USD-M candle requires 12 fields')
    t=exact_int(row[0],'open time');close=exact_int(row[6],'close time')
    if t%60000 or close!=t+59999 or not task['start_ms']<=t<task['end_ms']:
        raise ValueError('Candle timestamp unit/grid/range mismatch')
    o,h,l,c=[decimal(row[i],KLINE_FIELDS[i],positive=True) for i in (1,2,3,4)]
    if not l<=min(o,c)<=max(o,c)<=h:raise ValueError('Candle OHLC bounds mismatch')
    for i in (5,7,9,10):decimal(row[i],KLINE_FIELDS[i],nonnegative=True)
    count=exact_int(row[8],'trade count');decimal(row[11],'ignore')
    return {**common(task,ref,digest,line),'source_id':f'binance:usdm:{task["symbol"]}:1m:{t}',
        'interval':'1m','price_family':'perpetual_trade_price','open_time_raw':row[0],
        'close_time_raw':row[6],'open_time_ms':t,'close_time_ms':close,'completed_at_ms':t+60000,
        'open_raw':row[1],'high_raw':row[2],'low_raw':row[3],'close_raw':row[4],
        'base_volume_raw':row[5],'quote_volume_raw':row[7],'trade_count_raw':row[8],'trade_count':count,
        'taker_buy_base_volume_raw':row[9],'taker_buy_quote_volume_raw':row[10],'ignore_raw':row[11],
        'phase':phase(t),'completed_values_are_predecision_data_only_after_ms':t+60000}

def funding(row,task,ref,digest,line,rest=False):
    if rest:
        if row.get('symbol')!=task['symbol']:raise ValueError('Funding response symbol differs')
        raw=str(row['fundingTime']) if type(row.get('fundingTime')) is int else row.get('fundingTime')
        rate=row.get('fundingRate');interval=None;price=row.get('markPrice')
    else:
        if len(row)!=3:raise ValueError('Funding archive requires three fields')
        raw,interval,rate=row;hours=decimal(interval,'funding interval',positive=True)
        price=None
    t=exact_int(raw,'funding time')
    if not task['start_ms']<=t<task['end_ms']:raise ValueError('Funding timestamp unit/range mismatch')
    decimal(rate,'funding rate')
    if price is not None:decimal(price,'supplied associated price',nonnegative=True)
    return {**common(task,ref,digest,line),'source_id':f'binance:usdm:{task["symbol"]}:funding:{t}',
        'settlement_time_raw':raw,'settlement_time_ms':t,'funding_rate_raw':rate,
        'rate_interpretation':'signed decimal fraction, not percentage','funding_interval_hours_raw':interval,
        'associated_price_raw':price,'associated_price_source_label':'markPrice' if price is not None else None,
        'phase':phase(t),'rate_known_before_settlement':False,'hypothetical_payment_calculated':False}

def schema(stream):
    import pyarrow as pa
    sample_task={'symbol':'BTCUSDT','stream':stream,'kind':'monthly','id':'fixture','url':BASE,
                 'start_ms':ms('2021-08-01'),'end_ms':ms('2021-09-01')}
    if stream=='klines':sample=candle([str(ms('2021-08-01')),'1','1','1','1','0',str(ms('2021-08-01')+59999),'0','0','0','0','0'],sample_task,'ref','sha',1)
    else:sample=funding([str(ms('2021-08-01')),'8','0'],sample_task,'ref','sha',1)
    return pa.schema([(key,pa.bool_() if type(value)is bool else pa.int64() if type(value)is int else pa.string()) for key,value in sample.items()])

class Collector:
    def __init__(self,root,workers=3,reuse_dir=None):
        self.root=Path(root).resolve();self.workers=workers
        if workers not in (1,2,3,4):raise ValueError('Archive worker count must be 1–4')
        self.reuse_dir=Path(reuse_dir).resolve() if reuse_dir else None
        self.mutex=threading.RLock();self.stop=threading.Event();self.cooldown={};self.next_start={}
        self.started=now();self.started_clock=time.monotonic();self.network_bytes=0;self.requests=0;self.errors=Counter()
        self.control=self.root/'_control';self.tasks=inventory();self.states={}
        cooldown_path=self.control/'checkpoints/binance-cooldown.json'
        if cooldown_path.exists():
            saved=json.loads(cooldown_path.read_text())
            for host,deadline in saved.items():
                if host not in ('data.binance.vision','fapi.binance.com') or type(deadline) not in (int,float) or not math.isfinite(deadline):
                    raise ValueError('Invalid persisted Binance cooldown')
            self.cooldown.update(saved)
        self.reuse={}
        if self.reuse_dir and (self.reuse_dir/'report.json').exists():
            for record in json.loads((self.reuse_dir/'report.json').read_text())['samples']:
                if record['checksum_matches'] and '/markPrice' not in record['url']:self.reuse[record['url']]=record
    def guard(self,additional=0):
        volume=shutil.disk_usage(self.root)
        if volume.free-additional<max(RESERVE,int(volume.total*.2)):raise RuntimeError('Binance writer would cross the disk reserve')
    def atomic(self,relative,body,immutable=False):
        self.guard(len(body));path=self.root/relative;path.parent.mkdir(parents=True,exist_ok=True)
        if immutable and path.exists():
            if path.read_bytes()!=body:raise ValueError('Immutable Binance evidence changed')
            return
        tmp=path.with_name(path.name+f'.{os.getpid()}.{threading.get_ident()}.tmp')
        try:
            with open(tmp,'wb') as f:f.write(body);f.flush();os.fsync(f.fileno())
            os.replace(tmp,path)
            fd=os.open(path.parent,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        finally:tmp.unlink(missing_ok=True)
    def save(self,relative,value):self.atomic(relative,(canonical(value)+'\n').encode())
    def ref(self,path):return str(Path(path).relative_to(self.root))
    def file(self,path):return {'path':self.ref(path),'sha256':file_sha(path),'bytes':path.stat().st_size}
    def cp_path(self,task):return f'_control/checkpoints/binance-{task["id"]}.json'
    def write_cp(self,task,cp):
        cp={**cp,'task':task,'task_fingerprint':sha(canonical(task).encode()),'updated_at_utc':now(),'normalization_version':VERSION}
        self.save(self.cp_path(task),cp)
        with self.mutex:self.states[task['id']]=cp
        return cp
    def load_cp(self,task):
        path=self.root/self.cp_path(task)
        if not path.exists():return None
        cp=json.loads(path.read_text())
        if cp.get('task')!=task or cp.get('task_fingerprint')!=sha(canonical(task).encode()):raise ValueError('Binance task identity differs')
        if cp.get('status')=='complete':
            for record in cp['files']:
                p=(self.root/record['path']).resolve()
                if not p.is_relative_to(self.root) or not p.is_file() or p.stat().st_size!=record['bytes'] or file_sha(p)!=record['sha256']:
                    raise ValueError('Committed Binance file is missing or changed')
        return cp
    def wait_admission(self,host):
        spacing=1.0 if host=='fapi.binance.com' else .25
        while not self.stop.is_set():
            with self.mutex:
                now_=time.time();delay=max(self.cooldown.get(host,0),self.next_start.get(host,0))-now_
                if delay<=0:self.next_start[host]=now_+spacing;return
            self.stop.wait(min(delay,1))
        raise InterruptedError('Binance collector stopped')
    def request(self,url,limit):
        host=urllib.parse.urlparse(url).hostname
        if host not in ('data.binance.vision','fapi.binance.com') or not url.startswith('https://'):raise ValueError('Unsupported public source')
        last=None
        for attempt in range(1,5):
            self.wait_admission(host);started=now();tick=time.monotonic();status=None;headers={};body=b''
            try:
                req=urllib.request.Request(url,headers={'User-Agent':'GMX-Binance-public-dataset/1.0'})
                with urllib.request.urlopen(req,timeout=45) as response:
                    status=response.status;headers=dict(response.headers.items())
                    if response.geturl()!=url:raise ValueError('Unexpected source redirect')
                    body=response.read(limit+1)
                    if len(body)>limit:raise ValueError('Source response exceeds bounded size')
                if status!=200:raise ValueError(f'Unexpected HTTP {status}')
                last=None
            except urllib.error.HTTPError as exc:
                status=exc.code;headers=dict(exc.headers.items());body=exc.read(32768);last=exc
            except (OSError,TimeoutError,ValueError) as exc:last=exc
            record={'url':url,'method':'GET','started_at_utc':started,'finished_at_utc':now(),
                'seconds':time.monotonic()-tick,'status':status,'response_headers':headers,'response_bytes':len(body),
                'response_sha256':sha(body),'attempt':attempt,'error':str(last) if last else None}
            with self.mutex:
                self.requests+=1;self.network_bytes+=len(body)
                if last:self.errors[str(status or type(last).__name__)]+=1
                path=self.control/'manifests/binance-requests.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
                self.guard(len(body)+4096)
                with open(path,'a') as f:f.write(canonical(record)+'\n');f.flush();os.fsync(f.fileno())
                if status in (429,418):
                    retry=next((v for k,v in headers.items() if k.lower()=='retry-after'),None)
                    try:delay=float(retry)
                    except (TypeError,ValueError):
                        try:delay=email.utils.parsedate_to_datetime(retry).timestamp()-time.time()
                        except Exception:delay=300
                    if not math.isfinite(delay) or delay<0:delay=300
                    self.cooldown[host]=max(self.cooldown.get(host,0),time.time()+max(1,delay))
                    self.save('_control/checkpoints/binance-cooldown.json',self.cooldown)
            if not last:return body,record
            error_body=gzip.compress(canonical({**record,'body':body.decode('utf-8','replace')}).encode(),mtime=0)
            self.atomic(f'_control/manifests/binance-error-{sha(error_body)}.json.gz',error_body,True)
            if status in (404,400,403,451):raise last
            if attempt<4:self.stop.wait(min(2**attempt,16))
        raise last
    def raw_base(self,task):
        if task['stream']=='klines':return Path('market_data/raw/binance_usdm')/task['symbol']/'klines/1m'/task['period']
        return Path('funding_and_fees/funding/raw/binance_usdm')/task['symbol']/task['period']
    def archive(self,task):
        name=task['url'].rsplit('/',1)[1]
        checksum,request=self.request(task['url']+'.CHECKSUM',4096)
        wanted=validate_checksum(checksum.decode(),name)
        base=self.raw_base(task)/wanted;ref=base/name;path=self.root/ref
        if path.exists():
            if file_sha(path)!=wanted:raise ValueError('Retained archive checksum mismatch')
            body=None;origin='retained_archive'
        elif task['url'] in self.reuse:
            prior=self.reuse[task['url']];old=self.reuse_dir/task['url'].split('data.binance.vision/')[1].replace('/','__')
            if prior['sha256']!=wanted or file_sha(old)!=wanted:raise ValueError('Feasibility archive is not the verified official version')
            body=old.read_bytes();origin='verified_existing_feasibility_zip'
        else:body,record=self.request(task['url'],128*1024**2);origin='downloaded'
        if body is not None:
            if sha(body)!=wanted:raise ValueError('Official archive checksum mismatch')
            self.atomic(ref,body,True)
        self.atomic(base/(name+'.CHECKSUM'),checksum,True)
        self.save(str(base/(name+'.CHECKSUM.request.json')),request)
        return path,wanted,[self.file(path),self.file(self.root/base/(name+'.CHECKSUM')),self.file(self.root/base/(name+'.CHECKSUM.request.json'))],origin
    def write_table(self,task,rows,raw_files):
        import pyarrow as pa
        import pyarrow.parquet as pq
        prefix=Path('market_data/tables/candles')/f'symbol={task["symbol"]}'/'interval=1m' if task['stream']=='klines' else Path('funding_and_fees/funding/tables')/f'symbol={task["symbol"]}'
        parent=self.root/prefix/f'year={task["period"][:4]}'/f'month={task["period"][5:7]}'
        parent.mkdir(parents=True,exist_ok=True);self.guard(64*1024**2)
        tmp=parent/f'.{task["id"]}.{os.getpid()}.tmp';writer=None;batch=[];count=0;previous=None;first=None;last=None
        gaps=[];funding_deltas=Counter();expected=task['start_ms'];prior_hours=None;long_intervals=[]
        try:
            for row in rows:
                t=row['open_time_ms'] if task['stream']=='klines' else row['settlement_time_ms']
                if previous is not None and t<=previous:raise ValueError('Duplicate or unordered source timestamp')
                if task['stream']=='klines':
                    if t>expected:gaps.append({'start_ms':expected,'end_ms':t,'missing_minutes':(t-expected)//60000})
                    expected=t+60000
                elif previous is not None:
                    delta=t-previous;funding_deltas[str(delta)]+=1
                    if prior_hours is not None and delta>int(Decimal(prior_hours)*3600000)+60000:
                        long_intervals.append({'start_ms':previous,'end_ms':t,'observed_delta_ms':delta,'preceding_reported_interval_hours':prior_hours})
                prior_hours=row.get('funding_interval_hours_raw');previous=t;first=t if first is None else first;last=t
                batch.append(row);count+=1
                if len(batch)>=8192:
                    if writer is None:writer=pq.ParquetWriter(tmp,schema(task['stream']),compression='zstd',compression_level=6)
                    writer.write_table(pa.Table.from_pylist(batch,schema=schema(task['stream'])));batch=[];self.guard(16*1024**2)
            if task['stream']=='klines' and expected<task['end_ms']:
                gaps.append({'start_ms':expected,'end_ms':task['end_ms'],'missing_minutes':(task['end_ms']-expected)//60000})
            if writer is None:writer=pq.ParquetWriter(tmp,schema(task['stream']),compression='zstd',compression_level=6)
            if batch:writer.write_table(pa.Table.from_pylist(batch,schema=schema(task['stream'])))
            writer.close();writer=None
            with open(tmp,'rb') as f:os.fsync(f.fileno())
            digest=file_sha(tmp);target=parent/f'part-{task["id"]}-{digest[:16]}.parquet'
            if target.exists():
                if file_sha(target)!=digest:raise ValueError('Immutable Parquet filename collision')
                tmp.unlink()
            else:os.replace(tmp,target)
            if pq.ParquetFile(target).metadata.num_rows!=count:raise ValueError('Parquet row accounting mismatch')
            return {'status':'complete','rows':count,'first_timestamp_ms':first,'last_timestamp_ms':last,
                'files':raw_files+[self.file(target)],'parquet_ref':self.ref(target),'candle_gaps':gaps,
                'missing_minutes':sum(g['missing_minutes'] for g in gaps),'funding_interval_deltas_ms':dict(funding_deltas),
                'funding_long_intervals':long_intervals,'source_file_complete':True,
                'candle_grid_complete':not gaps if task['stream']=='klines' else None,
                'funding_continuity_proven':False if task['stream']=='fundingRate' else None}
        finally:
            if writer is not None:writer.close()
            tmp.unlink(missing_ok=True)
    def archive_rows(self,task,path,digest):
        with zipfile.ZipFile(path) as z:
            names=z.namelist();expected=task['url'].rsplit('/',1)[1][:-4]+'.csv'
            if names!=[expected] or z.getinfo(expected).file_size>1024**3:raise ValueError('Unexpected ZIP contents or expanded size')
            with z.open(expected) as raw:
                for number,row in enumerate(csv.reader(io.TextIOWrapper(raw,encoding='utf-8-sig',newline='')),1):
                    if number==1 and row and row[0] in ('open_time','calc_time'):
                        if task['stream']=='fundingRate' and row!=['calc_time','funding_interval_hours','last_funding_rate']:raise ValueError('Unexpected funding CSV header')
                        if task['stream']=='klines' and tuple(row)!=KLINE_FIELDS:raise ValueError('Unexpected candle CSV header')
                        continue
                    yield (candle if task['stream']=='klines' else funding)(row,task,self.ref(path),digest,number)
    def rest_rows(self,task,files):
        cursor=task['start_ms'];previous=None;page=0
        while cursor<task['end_ms']:
            url=FUNDING+'?'+urllib.parse.urlencode({'symbol':task['symbol'],'startTime':cursor,'endTime':task['end_ms']-1,'limit':1000})
            body,request=self.request(url,4*1024**2)
            data=json.loads(body)
            if not isinstance(data,list) or len(data)>1000:raise ValueError('Invalid funding REST response')
            envelope=gzip.compress(canonical({'request':request,'body':body.decode(),'parsed_response_is_original':True}).encode(),mtime=0)
            ref=self.raw_base(task)/'rest'/f'{sha(envelope)}.json.gz';self.atomic(ref,envelope,True);files.append(self.file(self.root/ref))
            for index,item in enumerate(data,1):
                normalized=funding(item,task,str(ref),sha(envelope),index,rest=True)
                normalized.update(source_url=url,source_kind='rest')
                t=normalized['settlement_time_ms']
                if t<cursor or previous is not None and t<=previous:raise ValueError('Funding pagination duplicate/regression')
                previous=t;yield normalized
            page+=1
            if not data:break
            cursor=previous+1
            if page>32:raise ValueError('Funding interval exceeded bounded page count')
        # Successful empty tail (or reaching the exclusive boundary) is retained.
    def process(self,task):
        old=self.load_cp(task)
        if old and old['status']=='complete':return old
        tick=time.monotonic();self.write_cp(task,{'status':'active','started_at_utc':now()})
        try:
            if task['kind']=='rest':
                files=[];result=self.write_table(task,self.rest_rows(task,files),files);origin='funding_rest'
            else:
                try:path,digest,files,origin=self.archive(task)
                except urllib.error.HTTPError as exc:
                    if task['stream']=='fundingRate' and exc.code==404:
                        files=[];result=self.write_table(task,self.rest_rows(task,files),files);origin='funding_rest_archive_unavailable'
                    else:raise
                else:result=self.write_table(task,self.archive_rows(task,path,digest),files)
            result.update(origin=origin,elapsed_seconds=time.monotonic()-tick,finished_at_utc=now())
            return self.write_cp(task,result)
        except Exception as exc:
            self.write_cp(task,{'status':'interrupted' if isinstance(exc,InterruptedError) else 'failed',
                'error':str(exc),'error_type':type(exc).__name__,'elapsed_seconds':time.monotonic()-tick})
            raise
    def report(self):
        with self.mutex:state_snapshot=dict(self.states)
        states=list(state_snapshot.values())
        counts=Counter(cp['status'] for cp in states);groups=[]
        for symbol in SYMBOLS:
            for stream in ('klines','fundingRate'):
                selected=[cp for cp in states if cp['task']['symbol']==symbol and cp['task']['stream']==stream];good=[cp for cp in selected if cp['status']=='complete']
                groups.append({'symbol':symbol,'stream':stream,'required_tasks':sum(t['symbol']==symbol and t['stream']==stream for t in self.tasks),
                    'complete_tasks':len(good),'source_rows':sum(x['rows'] for x in good),
                    'missing_minutes_in_collected_files':sum(x['missing_minutes'] for x in good),
                    'pending_or_failed_intervals':[{'period':t['period'],'kind':t['kind'],'start_ms':t['start_ms'],'end_ms':t['end_ms'],
                        'status':state_snapshot.get(t['id'],{}).get('status','pending')} for t in self.tasks if t['symbol']==symbol and t['stream']==stream and state_snapshot.get(t['id'],{}).get('status')!='complete'],
                    'funding_long_intervals':[dict(task_id=x['task']['id'],**g) for x in good for g in x.get('funding_long_intervals',[])],
                    'funding_interval_deltas_ms':dict(sum((Counter(x.get('funding_interval_deltas_ms',{})) for x in good),Counter()))})
        files={f['path']:f for cp in states if cp['status']=='complete' for f in cp['files']}
        completed=[cp for cp in states if cp['status']=='complete'];wall=time.monotonic()-self.started_clock
        report={'updated_at_utc':now(),'pid':os.getpid(),'run_started_at_utc':self.started,'status':'stopping' if self.stop.is_set() else 'running',
            'required_tasks':len(self.tasks),'task_status':dict(counts),'workers':self.workers,'groups':groups,
            'rows':sum(cp['rows'] for cp in completed),'stored_bytes':sum(f['bytes'] for f in files.values()),
            'parquet_bytes':sum(f['bytes'] for f in files.values() if f['path'].endswith('.parquet')),
            'zip_bytes':sum(f['bytes'] for f in files.values() if f['path'].endswith('.zip')),
            'network_requests_this_run':self.requests,'transferred_bytes_this_run':self.network_bytes,'errors_this_run':dict(self.errors),
            'wall_seconds_this_run':wall,'free_bytes':shutil.disk_usage(self.root).free,'minimum_free_bytes':RESERVE,
            'usd_spend':0,'all_required_source_intervals_collected':len(completed)==len(self.tasks),
            'all_candle_minutes_present':all(g['complete_tasks']==g['required_tasks'] and g['missing_minutes_in_collected_files']==0 for g in groups if g['stream']=='klines'),
            'funding_events_not_hypothetical_payments':True,'full_gmx_activity_complete':False}
        self.save('_control/reports/binance-progress.json',report)
        manifest_path=self.control/'manifests/binance-files.json'
        established=json.loads(manifest_path.read_text()) if manifest_path.exists() else {'files':[]}
        merged=merge_committed_files(established['files'],files.values())
        if not manifest_path.exists() or merged!=established['files']:
            self.save('_control/manifests/binance-files.json',{**established,'updated_at_utc':now(),'files':merged})
        out=io.StringIO();writer=csv.DictWriter(out,fieldnames=['symbol','stream','period','start_ms','end_ms','missing_minutes','status']);writer.writeheader()
        for task in self.tasks:
            cp=state_snapshot.get(task['id'],{})
            if cp.get('status')!='complete':writer.writerow({**{k:task[k] for k in ('symbol','stream','period','start_ms','end_ms')},'status':cp.get('status','pending')})
            for gap in cp.get('candle_gaps',[]):writer.writerow({'symbol':task['symbol'],'stream':task['stream'],'period':task['period'],**gap,'status':'missing_candle_minutes'})
        self.atomic('_control/reports/binance-gaps.csv',out.getvalue().encode())
        return report
    def run(self):
        self.control.mkdir(parents=True,exist_ok=True);lock=self.control/'checkpoints/binance-collector.lock';lock.parent.mkdir(parents=True,exist_ok=True)
        with open(lock,'a+') as locked:
            try:fcntl.flock(locked,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('A Binance collector already owns these partitions')
            self.save('_control/manifests/binance-inventory.json',{'version':VERSION,'start_utc':START,'end_exclusive_utc':END,'tasks':self.tasks})
            for task in self.tasks:
                cp=self.load_cp(task)
                if cp:self.states[task['id']]=cp
            pending=[t for t in self.tasks if self.states.get(t['id'],{}).get('status')!='complete']
            self.report();errors=[]
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.workers) as pool:
                iterator=iter(pending);active={}
                def fill():
                    while len(active)<self.workers and not self.stop.is_set():
                        task=next(iterator,None)
                        if task is None:break
                        active[pool.submit(self.process,task)]=task
                fill()
                while active:
                    done,_=concurrent.futures.wait(active,timeout=15,return_when=concurrent.futures.FIRST_COMPLETED)
                    for future in done:
                        task=active.pop(future)
                        try:cp=future.result();print(canonical({'at':now(),'task':task['id'],'symbol':task['symbol'],'stream':task['stream'],'period':task['period'],'rows':cp['rows'],'status':'complete'}),flush=True)
                        except Exception as exc:errors.append({'task':task['id'],'error':str(exc)});print(canonical({'at':now(),**errors[-1]}),flush=True)
                    self.report();fill()
            report=self.report();report['status']='interrupted' if self.stop.is_set() else 'complete' if report['all_required_source_intervals_collected'] else 'partial'
            self.save('_control/reports/binance-progress.json',report)
            return report

    def prepare(self):
        """Offline integrity/coverage and useful SQL over the canonical files.

        Reads committed data only, with one bounded DuckDB connection. The
        caller holds the Binance partition lock; there are no source requests.
        """
        import duckdb
        import pyarrow.parquet as pq
        states=[];checked_files={}
        for task in self.tasks:
            cp=self.load_cp(task)
            if cp and cp['status']=='complete':
                if pq.ParquetFile(self.root/cp['parquet_ref']).metadata.num_rows!=cp['rows']:
                    raise ValueError('Committed Parquet row count changed')
                states.append(cp)
                checked_files.update({f['path']:f for f in cp['files']})
        con=duckdb.connect();con.execute("SET memory_limit='512MB'");con.execute('SET threads=2');con.execute("SET max_temp_directory_size='0B'")
        try:
            counts={};tables={};view_statements=[]
            for stream,name in [('klines','candles'),('fundingRate','funding')]:
                paths=[str(self.root/cp['parquet_ref']) for cp in states if cp['task']['stream']==stream]
                if not paths:continue
                tables[name]=paths
                con.read_parquet(paths,union_by_name=True,hive_partitioning=False).create_view(name)
                path_list='['+','.join("'"+p.replace("'","''")+"'" for p in paths)+']'
                view_statements.append(f'CREATE OR REPLACE VIEW {name} AS SELECT * FROM read_parquet({path_list}, union_by_name=true, hive_partitioning=false);')
                field='open_time_ms' if name=='candles' else 'settlement_time_ms'
                sql=f'SELECT symbol,phase,count(*) AS rows,min({field}) AS first_ms,max({field}) AS last_ms FROM {name} GROUP BY symbol,phase ORDER BY symbol,phase'
                result=con.execute(sql).fetchall()
                counts[name]=[dict(zip(('symbol','phase','rows','first_ms','last_ms'),row)) for row in result]
                if sum(row['rows'] for row in counts[name])!=sum(cp['rows'] for cp in states if cp['task']['stream']==stream):
                    raise ValueError('SQL and committed row accounting differ')
            view_sql='\n'.join(view_statements)+'\n'
            con.execute(view_sql)
            self.atomic('_control/reports/binance-views.sql',view_sql.encode())
            intervals=[];funding_rows=[]
            if 'funding' in tables:
                funding_rows=con.execute('SELECT symbol,settlement_time_ms,funding_interval_hours_raw,source_id,source_ref,source_sha256 FROM funding ORDER BY symbol,settlement_time_ms').fetchall()
                previous={}
                for symbol,t,hours,source_id,ref,digest in funding_rows:
                    if symbol in previous:
                        old=previous[symbol];delta=t-old[0]
                        if delta<=0:raise ValueError('Repeated funding identity across source intervals')
                        nominal=int(Decimal(old[1])*3600000) if old[1] is not None else None
                        intervals.append({'symbol':symbol,'previous_settlement_ms':old[0],'settlement_ms':t,'observed_delta_ms':delta,
                            'previous_reported_interval_ms':nominal,'difference_from_reported_ms':delta-nominal if nominal is not None else None,
                            'potential_missing_event':delta>nominal+60000 if nominal is not None else None,
                            'previous_source_id':old[2],'source_id':source_id,'source_ref':ref,'source_sha256':digest})
                    previous[symbol]=(t,hours,source_id)
            text=io.StringIO()
            names=['symbol','previous_settlement_ms','settlement_ms','observed_delta_ms','previous_reported_interval_ms','difference_from_reported_ms','potential_missing_event','previous_source_id','source_id','source_ref','source_sha256']
            writer=csv.DictWriter(text,fieldnames=names);writer.writeheader();writer.writerows(intervals)
            self.atomic('_control/reports/binance-funding-intervals.csv',text.getvalue().encode())
            text=io.StringIO();writer=csv.DictWriter(text,fieldnames=['stream','symbol','phase','rows','first_ms','last_ms']);writer.writeheader()
            for name,rows in counts.items():writer.writerows(dict(stream=name,**row) for row in rows)
            self.atomic('_control/reports/binance-coverage.csv',text.getvalue().encode())
            # An actual bounded preparation join: the completed trade candle
            # immediately preceding a funding settlement, not a future candle.
            join_rows=[]
            if 'funding' in tables and 'candles' in tables:
                sql="""WITH selected AS (SELECT * FROM funding WHERE settlement_time_ms>=1630454400000 AND settlement_time_ms<1630540800000),
                prices AS (SELECT symbol,open_time_ms,completed_at_ms,close_raw,source_id FROM candles WHERE open_time_ms>=1630368000000 AND open_time_ms<1630540800000)
                SELECT f.symbol,f.settlement_time_ms,f.funding_rate_raw,p.open_time_ms,p.completed_at_ms,p.close_raw,p.source_id
                FROM selected f ASOF LEFT JOIN prices p ON f.symbol=p.symbol AND f.settlement_time_ms>=p.completed_at_ms
                ORDER BY f.symbol,f.settlement_time_ms"""
                join_rows=con.execute(sql).fetchall()
                if any(row[4] is not None and row[4]>row[1] for row in join_rows):raise ValueError('Funding joined to an unfinished candle')
                text=io.StringIO();writer=csv.writer(text);writer.writerow(['symbol','settlement_time_ms','funding_rate_raw','candle_open_time_ms','candle_completed_at_ms','candle_close_raw','candle_source_id']);writer.writerows(join_rows)
                self.atomic('_control/reports/binance-funding-candle-example.csv',text.getvalue().encode())
                self.atomic('_control/reports/binance-funding-candle-example.sql',sql.encode())
            # Rebuild one actual ZIP of each family offline into bounded scratch.
            rebuild=[]
            for stream in ('klines','fundingRate'):
                cp=next((x for x in states if x['task']['stream']==stream and any(f['path'].endswith('.zip') for f in x['files'])),None)
                if cp is None:continue
                raw=next(f for f in cp['files'] if f['path'].endswith('.zip'))
                with tempfile.TemporaryDirectory(prefix='binance-offline-rebuild-') as scratch:
                    target=Collector(scratch,workers=1);target.guard=lambda additional=0:None
                    rebuilt=target.write_table(cp['task'],self.archive_rows(cp['task'],self.root/raw['path'],raw['sha256']),[])
                    original=next(f for f in cp['files'] if f['path']==cp['parquet_ref'])
                    actual=next(f for f in rebuilt['files'] if f['path'].endswith('.parquet'))
                    if actual['sha256']!=original['sha256'] or rebuilt['rows']!=cp['rows']:raise ValueError('Offline representative rebuild differs')
                    rebuild.append({'task_id':cp['task']['id'],'stream':stream,'rows':cp['rows'],'parquet_sha256':original['sha256'],'exact_rebuild_match':True})
            result={'verified_at_utc':now(),'normalization_version':VERSION,'implementation_sha256':file_sha(__file__),
                'required_source_scopes':len(self.tasks),'complete_source_scopes':len(states),
                'files_hash_verified':len(checked_files),'file_bytes_verified':sum(x['bytes'] for x in checked_files.values()),
                'rows_verified':sum(x['rows'] for x in states),'counts_by_phase':counts,
                'candle_minutes_missing_in_collected_files':sum(cp['missing_minutes'] for cp in states),
                'funding_interval_observations':len(intervals),'funding_potential_missing_event_intervals':sum(x['potential_missing_event'] is True for x in intervals),
                'funding_unknown_reported_interval_observations':sum(x['previous_reported_interval_ms'] is None for x in intervals),
                'funding_timestamp_jitter_is_retained_not_rounded':True,'funding_candle_example_rows':len(join_rows),
                'representative_offline_rebuilds':rebuild,'network_requests':0,'price_family':'Binance USD-M perpetual trade candles',
                'simulated_payments_or_features_generated':False}
            self.save('_control/reports/binance-integrity.json',result)
            self.atomic('_control/reports/binance-data-dictionary.md',self.dictionary().encode())
            return result
        finally:con.close()

    def dictionary(self):
        return f'''# Binance baseline data dictionary

Root: `{self.root}`. BTCUSDT and ETHUSDT are Binance USD-M perpetuals. Candles are observed trade-price candles; this package does not download spot or separate mark candles. The shared series is stored once per symbol, not per GMX account.

- `market_data/raw/binance_usdm/<symbol>/klines/1m/<period>/<sha256>/`: original monthly/daily ZIP, official CHECKSUM, and checksum retrieval evidence.
- `market_data/tables/candles/symbol=<symbol>/interval=1m/year=YYYY/month=MM/`: Zstandard Parquet. Key `source_id` encodes symbol, interval and exact opening time. Source OHLC, volumes and trade count retain decimal/integer text. Opening/closing times are original milliseconds; `completed_at_ms = open_time_ms + 60000` is the earliest completed-candle boundary, not verified publication latency. It must be no later than a later decision using the completed values.
- `funding_and_fees/funding/raw/binance_usdm/<symbol>/<period>/`: official funding ZIPs/checksums, or retained exact historical REST responses for uncovered archive periods.
- `funding_and_fees/funding/tables/symbol=<symbol>/year=YYYY/month=MM/`: funding settlements. `funding_rate_raw` is a signed decimal fraction (0.0001 means 0.01%), preserved as text. Zero is observed zero; absent records are not filled with zero. `funding_interval_hours_raw` is supplied by archives and remains null when the REST record does not supply it. Supplied REST `markPrice` is preserved only as `associated_price_raw` evidence; no separate mark history is collected and no hypothetical payment is calculated.

All tables include source URL, immutable compressed source reference/SHA256, source row number, product and task identity. Funding millisecond jitter is preserved; `binance-funding-intervals.csv` reports actual within- and between-month event intervals rather than forcing an eight-hour grid. Reported interval differences within one minute are timestamp jitter observations, not asserted missing settlements. Longer differences are flagged for review, and REST intervals without a supplied period remain explicitly unknown.

The immutable inventory uses `[2021-08-01, 2026-09-14)` UTC. `phase` separates prehistory before 2021-09-13, study `[2021-09-13, 2026-09-13)`, and follow-up `[2026-09-13, 2026-09-14)`. Full monthly originals through August 2026 are retained; September uses non-overlapping daily candles and bounded funding history. `binance-gaps.csv` distinguishes uncollected source intervals from exact missing candle minutes within collected files. Funding file acquisition and observed interval checks do not invent an external complete settlement schedule.

Read Parquet directly with DuckDB. Execute `binance-views.sql` first; it pins exactly the committed file list from the checkpoints, so an older retained version or an interrupted uncommitted output cannot enter a canonical query:

```sql
SELECT symbol, phase, count(*) FROM candles GROUP BY symbol, phase;
```

The saved `binance-funding-candle-example.sql` and CSV were actually executed: each selected funding event joins only a candle completed by that event. This is a data-alignment check, not a funding-payment calculation. Coverage CSV and integrity JSON contain actual phase counts, file hashes checked, exact timestamp gaps and representative offline archive-to-Parquet rebuild results. Original arbitrary decimals remain strings; cast to a suitably sized decimal in later analysis, not a binary float by default.

Resume: run `scripts/gmx_binance_collect.py --data-root {self.root} --workers 3`. It hash-verifies committed files, skips completed scopes and takes its own exclusive partition lock. `--verify` is read-only. `--prepare` acquires that same lock and performs offline coverage/SQL/rebuild checks. Ctrl-C drains current bounded work. Public reads have a USD 0 budget; 429/Retry-After creates a shared source-host cooldown that is retained across restart.

Official sources: [archive fields, versions and checksums](https://github.com/binance/binance-public-data), [USD-M market data and funding history](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data). Retrieval evidence is retained with each source version.

Later reconstruction chooses capital, commission, slippage, margin and policy settings. This collector creates no portfolios, indicators, gate outcomes, training examples or simulated PnL. Binance coverage does not establish complete GMX account activity.
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--data-root',required=True);parser.add_argument('--reuse-dir');parser.add_argument('--workers',type=int,default=3)
    parser.add_argument('--verify',action='store_true',help='Hash-check existing committed files only; no network or writes')
    parser.add_argument('--prepare',action='store_true',help='Offline coverage, SQL example and representative rebuild under the writer lock')
    args=parser.parse_args();collector=Collector(args.data_root,args.workers,args.reuse_dir)
    if args.verify:
        result=Counter()
        for task in collector.tasks:
            cp=collector.load_cp(task)
            result[cp['status'] if cp else 'pending']+=1
        print(canonical(dict(result)));return
    if args.prepare:
        lock=collector.control/'checkpoints/binance-collector.lock';lock.parent.mkdir(parents=True,exist_ok=True)
        with open(lock,'a+') as locked:
            try:fcntl.flock(locked,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('Binance collection is active; prepare after its durable completion')
            print(canonical(collector.prepare()))
        return
    for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:collector.stop.set())
    print(canonical(collector.run()),flush=True)
if __name__=='__main__':main()
