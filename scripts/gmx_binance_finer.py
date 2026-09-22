#!/usr/bin/env python3
"""Four explicitly approved USD-M aggTrades days and exact derived 1-second bars.

No baseline writer, whole-history tick expansion, second interpolation or models.
Original compressed archives are canonical; each derived bar names its row/ID span.
"""
from __future__ import annotations
import argparse,csv,email.utils,fcntl,gzip,io,json,os,re,shutil,time,urllib.error,urllib.parse,urllib.request,zipfile
from datetime import datetime,timezone,timedelta
from decimal import Decimal,localcontext,Inexact,Rounded
from pathlib import Path
from gmx_binance_collect import canonical,sha,file_sha,now,ms,iso,validate_checksum

VERSION=1
RESERVE=399_043_633_152
SYMBOLS=('BTCUSDT','ETHUSDT');DAYS=('2021-09-13','2026-09-13')
BASE='https://data.binance.vision/data/futures/um/daily/aggTrades/'
HEADERS=('agg_trade_id','price','quantity','first_trade_id','last_trade_id','transact_time','is_buyer_maker')
DOC='https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data'
NATIVE_URL='https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1s&startTime=1631491200000&endTime=1631491200999&limit=1'
INT=re.compile(r'(0|[1-9][0-9]*)')
DEC=re.compile(r'(?:0|[1-9][0-9]*)(?:\.[0-9]+)?')


def inventory():
    return [dict(symbol=symbol,date=day,stream='aggTrades',product='binance_usdm_perpetual',
        start_ms=ms(day),end_ms=ms(day)+86_400_000,
        url=BASE+f'{symbol}/{symbol}-aggTrades-{day}.zip') for symbol in SYMBOLS for day in DAYS]


def integer(value,name):
    if not isinstance(value,str) or len(value)>24 or not INT.fullmatch(value):raise ValueError('Invalid exact integer '+name)
    return int(value)


def dec(value,name):
    if not isinstance(value,str) or len(value)>80 or not DEC.fullmatch(value):raise ValueError('Invalid decimal '+name)
    result=Decimal(value)
    if result<=0:raise ValueError('Nonpositive '+name)
    return result


def parse(row,task,line):
    if len(row)!=7:raise ValueError('Expected seven USD-M aggregate-trade columns')
    ident,first,last,t= [integer(row[i],HEADERS[i]) for i in (0,3,4,5)]
    price,quantity=dec(row[1],'price'),dec(row[2],'quantity')
    if first>last:raise ValueError('Reversed underlying trade ID range')
    if not task['start_ms']<=t<task['end_ms']:raise ValueError('Aggregate timestamp outside exact UTC day; milliseconds required')
    if row[6].lower() not in ('true','false'):raise ValueError('Invalid buyer-maker flag')
    return dict(id=ident,price=price,price_raw=row[1],quantity=quantity,quantity_raw=row[2],first=first,last=last,
        time_ms=t,buyer_maker=row[6].lower()=='true',line=line)


def archive_rows(path,task):
    expected=task['url'].rsplit('/',1)[1][:-4]+'.csv'
    with zipfile.ZipFile(path) as archive:
        if archive.namelist()!=[expected]:raise ValueError('Unexpected ZIP members')
        info=archive.getinfo(expected)
        if info.file_size>1024**3:raise ValueError('Expanded daily archive exceeds one GiB cap')
        with archive.open(expected) as raw:
            for line,row in enumerate(csv.reader(io.TextIOWrapper(raw,encoding='utf-8-sig',newline='')),1):
                if line==1 and row and not INT.fullmatch(row[0]):
                    if tuple(row)!=HEADERS:raise ValueError('Unexpected aggregate-trade CSV header')
                    continue
                yield parse(row,task,line)


def aggregate(records,task,source_ref,source_sha,stats):
    """Streaming Decimal sums; monotone native IDs settle same-ms OHLC ties."""
    stats.update(aggregate_records=0,observed_seconds=0,timestamp_ties=0,agg_id_gap_count=0,missing_aggregate_ids=0,
        no_observed_trade_seconds=0,no_observed_trade_ranges=[],first_agg_id=None,last_agg_id=None,
        first_timestamp_ms=None,last_timestamp_ms=None)
    previous=None;bar=None;expected=task['start_ms'];base_total=Decimal(0);quote_total=Decimal(0)
    with localcontext() as ctx:
        ctx.prec=256;ctx.traps[Inexact]=True;ctx.traps[Rounded]=True
        def finish(value):
            out={k:v for k,v in value.items() if not k.startswith('_')}
            out.update(base_volume_raw=format(value['_base'],'f'),quote_volume_raw=format(value['_quote'],'f'),
                taker_buy_base_volume_raw=format(value['_taker_base'],'f'),taker_buy_quote_volume_raw=format(value['_taker_quote'],'f'))
            return out
        for row in records:
            if previous is not None:
                if row['id']<=previous['id']:raise ValueError('Duplicate or regressing aggregate ID')
                if row['time_ms']<previous['time_ms']:raise ValueError('Regressing aggregate timestamp')
                if row['time_ms']==previous['time_ms']:stats['timestamp_ties']+=1
                if row['id']>previous['id']+1:
                    stats['agg_id_gap_count']+=1;stats['missing_aggregate_ids']+=row['id']-previous['id']-1
            second=row['time_ms']//1000*1000
            if bar is None or second!=bar['open_time_ms']:
                if bar is not None:yield finish(bar)
                if second>expected:
                    stats['no_observed_trade_ranges'].append({'start_ms':expected,'end_ms':second,'seconds':(second-expected)//1000})
                expected=second+1000;stats['observed_seconds']+=1
                bar=dict(symbol=task['symbol'],product=task['product'],interval='1s',source_kind='derived_aggTrades',
                    price_kind='perpetual_trade_price',open_time_ms=second,close_time_exclusive_ms=second+1000,
                    completed_interval_usable_at_ms=second+1000,open_time_utc=iso(second),
                    open_raw=row['price_raw'],high_raw=row['price_raw'],low_raw=row['price_raw'],close_raw=row['price_raw'],
                    aggregate_record_count=0,first_agg_trade_id=str(row['id']),last_agg_trade_id=str(row['id']),
                    first_underlying_trade_id=str(row['first']),last_underlying_trade_id=str(row['last']),
                    first_trade_time_ms=row['time_ms'],last_trade_time_ms=row['time_ms'],source_row_first=row['line'],source_row_last=row['line'],
                    source_url=task['url'],source_ref=source_ref,source_sha256=source_sha,
                    timestamp_unit='milliseconds',volume_unit=task['symbol'][:-4],quote_volume_unit='USDT',
                    quote_volume_method='sum_exact_price_times_aggregate_quantity',
                    observed_trade=True,provider_native_candle=False,interpolated=False,
                    phase='study' if second<ms('2026-09-13') else 'followup',normalization_version=VERSION,
                    _base=Decimal(0),_quote=Decimal(0),_taker_base=Decimal(0),_taker_quote=Decimal(0),
                    _high=row['price'],_low=row['price'])
            if row['price']>bar['_high']:bar['_high']=row['price'];bar['high_raw']=row['price_raw']
            if row['price']<bar['_low']:bar['_low']=row['price'];bar['low_raw']=row['price_raw']
            quote=row['price']*row['quantity']
            bar['_base']+=row['quantity'];bar['_quote']+=quote;base_total+=row['quantity'];quote_total+=quote
            if not row['buyer_maker']:bar['_taker_base']+=row['quantity'];bar['_taker_quote']+=quote
            bar.update(close_raw=row['price_raw'],aggregate_record_count=bar['aggregate_record_count']+1,
                last_agg_trade_id=str(row['id']),last_underlying_trade_id=str(row['last']),last_trade_time_ms=row['time_ms'],source_row_last=row['line'])
            if previous is None:stats['first_agg_id']=str(row['id']);stats['first_timestamp_ms']=row['time_ms']
            stats['aggregate_records']+=1;stats['last_agg_id']=str(row['id']);stats['last_timestamp_ms']=row['time_ms'];previous=row
        if bar is not None:yield finish(bar)
        if expected<task['end_ms']:
            stats['no_observed_trade_ranges'].append({'start_ms':expected,'end_ms':task['end_ms'],'seconds':(task['end_ms']-expected)//1000})
        stats['no_observed_trade_seconds']=sum(g['seconds'] for g in stats['no_observed_trade_ranges'])
        stats.update(base_volume_total_raw=format(base_total,'f'),quote_volume_total_raw=format(quote_total,'f'),
            source_ids_strictly_increasing=True,timestamps_nondecreasing=True,
            aggregate_id_continuity_observed=stats['missing_aggregate_ids']==0,
            empty_seconds_mean='No retained aggregate-trade observation; no zero-price/volume candle is fabricated')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Source redirect prohibited')


class Collector:
    def __init__(self,root):
        self.root=Path(root).resolve();self.requests=0;self.network_bytes=0;self.started=now();self.tick=time.monotonic()
    def guard(self,additional=0):
        usage=shutil.disk_usage(self.root)
        if usage.free-additional<max(RESERVE,int(usage.total*.2)):raise RuntimeError('Finer collection would breach reserve')
    def atomic(self,relative,body,immutable=False):
        self.guard(len(body)+4096);path=self.root/relative;path.parent.mkdir(parents=True,exist_ok=True)
        if immutable and path.exists():
            if path.read_bytes()!=body:raise ValueError('Changed immutable finer evidence')
            return
        temporary=path.with_name(path.name+'.tmp')
        try:
            with temporary.open('wb') as out:out.write(body);out.flush();os.fsync(out.fileno())
            os.replace(temporary,path)
            fd=os.open(path.parent,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        finally:temporary.unlink(missing_ok=True)
    def save(self,relative,value,immutable=False):self.atomic(relative,(canonical(value)+'\n').encode(),immutable)
    def file(self,path):
        path=Path(path);return {'path':str(path.relative_to(self.root)),'bytes':path.stat().st_size,'sha256':file_sha(path)}
    def request(self,url,limit):
        host=urllib.parse.urlparse(url).hostname
        if host not in ('data.binance.vision','fapi.binance.com') or not url.startswith('https://'):raise ValueError('Unexpected host')
        for ref in ('_control/checkpoints/binance-cooldown.json','_control/checkpoints/binance-finer-cooldown.json'):
            p=self.root/ref
            if p.exists() and json.loads(p.read_text()).get(host,0)>time.time():raise RuntimeError('Existing Binance host cooldown; no attempt made')
        self.guard(limit+1024**2);time.sleep(.3);begin=now();tick=time.monotonic();status=None;body=b'';headers={};error=None
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'GMX-Binance-finer-public-data/1.0'})
            with urllib.request.build_opener(NoRedirect).open(req,timeout=45) as response:
                status=response.status;headers=dict(response.headers.items());body=response.read(limit+1)
                if len(body)>limit:raise ValueError('Source byte cap exceeded')
        except urllib.error.HTTPError as exc:status=exc.code;headers=dict(exc.headers.items());body=exc.read(min(limit+1,32768));error=str(exc)
        except Exception as exc:error=type(exc).__name__+': '+str(exc)
        self.requests+=1;self.network_bytes+=len(body)
        record={'url':url,'method':'GET','started_at_utc':begin,'finished_at_utc':now(),'elapsed_seconds':time.monotonic()-tick,
            'status':status,'headers':headers,'response_bytes':len(body),'sha256':sha(body),'error':error,'attempts':1}
        if status in (429,418):
            retry=next((v for k,v in headers.items() if k.lower()=='retry-after'),None)
            try:delay=max(1,float(retry))
            except (ValueError,TypeError):
                try:delay=max(1,email.utils.parsedate_to_datetime(retry).timestamp()-time.time())
                except Exception:delay=300
            self.save('_control/checkpoints/binance-finer-cooldown.json',{host:time.time()+delay})
        if error or status!=200:
            name=sha(canonical(record).encode());self.atomic(f'_control/manifests/binance-finer/errors/{name}.body',body,True)
            self.save(f'_control/manifests/binance-finer/errors/{name}.json',record,True)
        return body,record
    def capability(self):
        ref='_control/reports/binance-finer-native-1s.json';path=self.root/ref
        if path.exists():return json.loads(path.read_text())
        body,record=self.request(NATIVE_URL,16384)
        raw='_control/manifests/binance-finer/native-1s-'+sha(body)+'.json'
        self.atomic(raw,body,True)
        try:parsed=json.loads(body)
        except Exception:parsed=None
        unsupported=isinstance(parsed,dict) and parsed.get('code')==-1120
        result={'checked_at_utc':now(),'request':record,'raw':self.file(self.root/raw),
            'interpretation':'native USD-M interval=1s rejected as invalid interval' if unsupported else 'native 1s not established by this bounded response',
            'native_1s_confirmed':False,'unsupported_at_checked_endpoint':unsupported,
            'official_usdm_reference':DOC,'spot_1s_does_not_prove_usdm_support':True}
        self.save(ref,result);return result
    def task_ref(self,task):return '_control/checkpoints/binance-finer-'+sha(canonical(task).encode())[:24]+'.json'
    def archive(self,task):
        name=task['url'].rsplit('/',1)[1]
        pointer=self.root/(self.task_ref(task)+'.raw.json')
        if pointer.exists():
            prior=json.loads(pointer.read_text())
            for f in prior['files']:self.verify_file(f)
            return self.root/prior['raw_ref'],prior
        checksum,cmeta=self.request(task['url']+'.CHECKSUM',4096)
        if cmeta['error'] or cmeta['status']!=200:raise ValueError('Checksum request failed')
        wanted=validate_checksum(checksum.decode(),name)
        body,meta=self.request(task['url'],64*1024**2)
        if meta['error'] or meta['status']!=200:raise ValueError('Archive request failed')
        if sha(body)!=wanted:raise ValueError('Archive official SHA256 mismatch')
        prefix=Path('market_data/raw/binance_usdm')/task['symbol']/'aggTrades'/task['date']/wanted
        ref=prefix/name;self.atomic(ref,body,True);self.atomic(prefix/(name+'.CHECKSUM'),checksum,True)
        request_ref=prefix/'requests.json';self.save(request_ref,{'checksum':cmeta,'archive':meta},True)
        result={'raw_ref':str(ref),'sha256':wanted,'files':[self.file(self.root/ref),self.file(self.root/prefix/(name+'.CHECKSUM')),self.file(self.root/request_ref)]}
        self.save(str(pointer.relative_to(self.root)),result)
        return self.root/ref,result
    def verify_file(self,record):
        path=(self.root/record['path']).resolve()
        if not path.is_relative_to(self.root) or path.stat().st_size!=record['bytes'] or file_sha(path)!=record['sha256']:raise ValueError('Finer evidence file changed')
    def process(self,task):
        ref=self.task_ref(task);path=self.root/ref
        if path.exists():
            cp=json.loads(path.read_text())
            if cp['task']!=task or cp['normalization_version']!=VERSION:raise ValueError('Finer checkpoint identity changed')
            for record in cp['files']:self.verify_file(record)
            return cp
        raw,proof=self.archive(task);start=time.monotonic();stats={};rows=aggregate(archive_rows(raw,task),task,proof['raw_ref'],proof['sha256'],stats)
        import pyarrow as pa
        import pyarrow.parquet as pq
        parent=self.root/'market_data/tables/finer_observations'/f'symbol={task["symbol"]}'/'interval=1s'/f'year={task["date"][:4]}'/f'month={task["date"][5:7]}'
        parent.mkdir(parents=True,exist_ok=True);self.guard(128*1024**2)
        tmp=parent/('.'+task['date']+'.tmp');writer=None;schema=None;batch=[];count=0;row_digest=__import__('hashlib').sha256()
        try:
            for row in rows:
                row_digest.update((canonical(row)+'\n').encode());batch.append(row);count+=1
                if len(batch)>=8192:
                    table=pa.Table.from_pylist(batch,schema=schema)
                    if writer is None:schema=table.schema;writer=pq.ParquetWriter(tmp,schema,compression='zstd',compression_level=6)
                    writer.write_table(table);batch=[];self.guard(16*1024**2)
            if not count:raise ValueError('Empty aggregate archive remains a source gap')
            if batch:
                table=pa.Table.from_pylist(batch,schema=schema)
                if writer is None:schema=table.schema;writer=pq.ParquetWriter(tmp,schema,compression='zstd',compression_level=6)
                writer.write_table(table)
            writer.close();writer=None
            with tmp.open('rb') as f:os.fsync(f.fileno())
            digest=file_sha(tmp);target=parent/f'part-{task["date"]}-{digest[:16]}.parquet'
            if target.exists():
                if file_sha(target)!=digest:raise ValueError('Changed immutable finer Parquet')
                tmp.unlink()
            else:os.replace(tmp,target)
            # Independent emitted-Parquet pass checks exact totals and every
            # derived row's deterministic content hash; no float SQL coercion.
            with localcontext() as ctx:
                ctx.prec=256;ctx.traps[Inexact]=True;ctx.traps[Rounded]=True
                base=Decimal(0);quote=Decimal(0);n=0;events=0;check=__import__('hashlib').sha256()
                for batch in pq.ParquetFile(target).iter_batches(batch_size=8192):
                    for row in batch.to_pylist():
                        check.update((canonical(row)+'\n').encode());n+=1;events+=row['aggregate_record_count']
                        base+=Decimal(row['base_volume_raw']);quote+=Decimal(row['quote_volume_raw'])
                if n!=count or events!=stats['aggregate_records'] or base!=Decimal(stats['base_volume_total_raw']) or quote!=Decimal(stats['quote_volume_total_raw']) or check.hexdigest()!=row_digest.hexdigest():raise ValueError('Parquet aggregate accounting differs')
            cp={'status':'complete','task':task,'normalization_version':VERSION,'completed_at_utc':now(),'stats':stats,
                'derived_rows':count,'parquet_ref':str(target.relative_to(self.root)),
                'canonical_row_sha256':row_digest.hexdigest(),'files':proof['files']+[self.file(target)],
                'processing_seconds':time.monotonic()-start,'source_archive_checksum_verified':True,
                'exact_parquet_totals_and_rows_verified':True,'full_five_year_second_history':False}
            self.save(ref,cp);return cp
        finally:
            if writer:writer.close()
            tmp.unlink(missing_ok=True)
    def verify(self):
        results=[]
        import pyarrow.parquet as pq
        for task in inventory():
            cp=json.loads((self.root/self.task_ref(task)).read_text())
            if cp.get('task')!=task or cp.get('normalization_version')!=VERSION or cp.get('status')!='complete':raise ValueError('Finer checkpoint identity/status changed')
            for f in cp['files']:self.verify_file(f)
            raw=self.root/cp['files'][0]['path'];stats={};expected=aggregate(archive_rows(raw,task),task,cp['files'][0]['path'],cp['files'][0]['sha256'],stats)
            observed=(row for batch in pq.ParquetFile(self.root/cp['parquet_ref']).iter_batches(batch_size=8192) for row in batch.to_pylist())
            from itertools import zip_longest
            count=0
            for a,b in zip_longest(expected,observed):
                if a!=b:raise ValueError('Offline original-archive/derived-row replay differs')
                count+=1
            if stats!=cp['stats'] or count!=cp['derived_rows']:raise ValueError('Offline aggregation summary differs')
            results.append({'symbol':task['symbol'],'date':task['date'],'rows':count,'original_archive_replay':'exact'})
        return {'status':'passed','network_requests':0,'days':results}
    def run(self):
        lock=self.root/'_control/.binance-finer.lock';lock.parent.mkdir(parents=True,exist_ok=True)
        with lock.open('a+') as handle:
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('Another finer writer owns these partitions')
            capability=self.capability();completed=[]
            for task in inventory():
                cp=self.process(task);completed.append(cp)
                print(canonical({'symbol':task['symbol'],'date':task['date'],'observed_seconds':cp['derived_rows'],
                    'aggregate_records':cp['stats']['aggregate_records'],'processing_seconds':cp['processing_seconds']}),flush=True)
            report={'status':'collected_awaiting_offline_replay','started_at_utc':self.started,'acquisition_completed_at_utc':now(),
                'wall_seconds':time.monotonic()-self.tick,'actual_requests_this_run':self.requests,'transferred_bytes_this_run':self.network_bytes,
                'compressed_archive_bytes':sum(cp['files'][0]['bytes'] for cp in completed),
                'parquet_bytes':sum(cp['files'][-1]['bytes'] for cp in completed),
                'source_aggregate_records':sum(cp['stats']['aggregate_records'] for cp in completed),
                'derived_observed_seconds':sum(cp['derived_rows'] for cp in completed),
                'no_observed_trade_seconds':sum(cp['stats']['no_observed_trade_seconds'] for cp in completed),
                'native_1s_capability':capability,'days':completed,'full_five_year_second_history':False,
                'minute_baseline_unchanged':True,'provider_spend_usd':0,'volume_reserve_bytes':RESERVE}
            self.save('_control/reports/binance-finer-summary.json',report)
            verification_started=time.monotonic();checked=self.verify()
            checked.update(completed_at_utc=now(),elapsed_seconds=time.monotonic()-verification_started)
            self.save('_control/reports/binance-finer-verification.json',checked)
            report.update(status='complete_four_day_optional_subset',acquisition_conversion_seconds=report['wall_seconds'],
                offline_replay_seconds=checked['elapsed_seconds'],wall_seconds=time.monotonic()-self.tick,completed_at_utc=now())
            self.save('_control/reports/binance-finer-summary.json',report)
            self.dictionary(report)
            return report
    def dictionary(self,report):
        text=f'''# Optional observed one-second trade candles

Exactly four USD-M aggregate-trade days are retained: BTCUSDT and ETHUSDT on 2021-09-13 and 2026-09-13. No full-history tick expansion was attempted. Raw ZIPs and official CHECKSUMs remain under market_data/raw/binance_usdm/<symbol>/aggTrades/<date>/<sha256>/. The derived Zstandard Parquet files are under market_data/tables/finer_observations/symbol=<symbol>/interval=1s/year=<year>/month=09/.

Each row is a nonempty UTC second [open_time_ms, close_time_exclusive_ms). OHLC follows nondecreasing source timestamp, then strictly increasing native aggregate ID for ties. Duplicate IDs or timestamp regressions fail validation. Source row and first/last aggregate IDs permit exact replay from the archive; underlying first/last trade IDs are provenance, not a claim to individual-trade counts. These are derived aggregate-trade candles, not provider-native 1s candles or mark prices.

Price and quantity are exact decimal text. Base volume sums aggregate quantities; quote volume sums price × quantity using Decimal with trapped rounding. Taker-buy totals use records whose buyer-maker flag is false. No empty second is filled. The report distinguishes no-observation seconds and aggregate-ID gaps; missing records are not proven zero activity. Completed candle values become available no earlier than their exclusive interval end; historical publication delay is not established.

Observed source records: {report['source_aggregate_records']:,}; derived rows: {report['derived_observed_seconds']:,}; no-observation seconds: {report['no_observed_trade_seconds']:,}. Coverage is these four symbol-days only. The 2026-09-13 day is follow-up, separate from the study. Existing required minute candles and funding are untouched.

Sources: [official futures aggregate-trade columns](https://github.com/binance/binance-public-data#futures), [USD-M market-data reference]({DOC}). Native 1s capability result is retained separately in _control/reports/binance-finer-native-1s.json; the spot 1s interval list is not evidence of futures support.

Resume only this approved subset: python scripts/gmx_binance_finer.py --data-root {self.root}. Offline exact archive-to-row replay: add --verify. The collector uses its own _control/.binance-finer.lock and preserves at least the larger of {RESERVE:,} bytes or 20% of volume capacity free. No portfolio, fees or strategy are simulated.
'''
        self.atomic('market_data/finer-observations.md',text.encode())


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--data-root',type=Path,default=Path('/Users/daniel/Datasets/gmx-arbitrum'));parser.add_argument('--verify',action='store_true')
    args=parser.parse_args();collector=Collector(args.data_root)
    result=collector.verify() if args.verify else collector.run()
    print(canonical({k:v for k,v in result.items() if k not in ('days','native_1s_capability')}),flush=True)

if __name__=='__main__':main()
