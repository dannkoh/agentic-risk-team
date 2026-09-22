from pathlib import Path
import copy,gzip,io,json,sys,tempfile,unittest,zipfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_binance_collect as b

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.c=b.Collector(self.root)
        self.c.guard=lambda additional=0:None
        self.task=next(t for t in self.c.tasks if t['symbol']=='BTCUSDT' and t['stream']=='klines')
    def tearDown(self):self.tmp.cleanup()
    def row(self,offset=0):
        t=self.task['start_ms']+offset*60000
        return [str(t),'123456789012345678901.001','123456789012345678902.002','123456789012345678900.000','123456789012345678901.009','0.00000001',str(t+59999),'1.00000000000001','1','0.00000001','1.00000000000001','0']
    def test_inventory_exact_nonoverlap_symbols_streams_and_cutoff(self):
        tasks=b.inventory();self.assertEqual(len(tasks),272)
        self.assertEqual(len({t['id'] for t in tasks}),len(tasks))
        for symbol in b.SYMBOLS:
            for stream in ('klines','fundingRate'):
                selected=sorted([t for t in tasks if t['symbol']==symbol and t['stream']==stream],key=lambda t:t['start_ms'])
                self.assertEqual(selected[0]['start_ms'],b.ms(b.START));self.assertEqual(selected[-1]['end_ms'],b.ms(b.END))
                for x,y in zip(selected,selected[1:]):self.assertEqual(x['end_ms'],y['start_ms'])
                self.assertEqual(sum(t['kind']=='monthly' for t in selected),61)
        self.assertFalse(any('markPrice' in t['url'] or 'spot' in t['url'] for t in tasks))
    def test_checksum_filename_binding(self):
        self.assertEqual(b.validate_checksum('a'*64+'  x.zip\n','x.zip'),'a'*64)
        for text in ('a'*64+'  y.zip','a'*64,'bad x.zip'):
            with self.assertRaises(ValueError):b.validate_checksum(text,'x.zip')
    def test_exact_decimals_time_units_and_no_lookahead(self):
        row=b.candle(self.row(),self.task,'raw','hash',1)
        self.assertEqual(row['open_raw'],self.row()[1]);self.assertEqual(row['completed_at_ms'],row['close_time_ms']+1)
        self.assertFalse(row['publication_time_known']);self.assertEqual(row['phase'],'prehistory')
        for change in ('unit','offgrid','ohlc','negative'):
            raw=self.row()
            if change=='unit':raw[0]=str(int(raw[0])*1000)
            if change=='offgrid':raw[0]=str(int(raw[0])+1)
            if change=='ohlc':raw[2]='1'
            if change=='negative':raw[5]='-1'
            with self.assertRaises(ValueError,msg=change):b.candle(raw,self.task,'r','h',1)
    def test_stream_table_exact_grid_gaps_and_duplicate_rejection(self):
        import pyarrow.parquet as pq
        task={**self.task,'end_ms':self.task['start_ms']+3*60000}
        rows=[b.candle(self.row(i),task,'raw','hash',i+1) for i in (0,2)]
        result=self.c.write_table(task,iter(rows),[])
        self.assertEqual(result['missing_minutes'],1);self.assertEqual(result['rows'],2)
        got=pq.ParquetFile(self.root/result['parquet_ref']).read().to_pylist()
        self.assertEqual(got,rows)
        with self.assertRaisesRegex(ValueError,'Duplicate'):self.c.write_table(task,iter([rows[0],rows[0]]),[])
    def test_funding_zero_signed_irregular_and_raw_associated_field(self):
        task={**self.task,'stream':'fundingRate'};t=task['start_ms']
        a=b.funding([str(t),'4','0'],task,'r','h',1)
        c=b.funding([str(t+4*3600000+5),'4','-0.00012'],task,'r','h',2)
        result=self.c.write_table(task,iter([a,c]),[])
        self.assertEqual(result['funding_interval_deltas_ms'],{'14400005':1});self.assertEqual(result['funding_long_intervals'],[])
        self.assertFalse(a['hypothetical_payment_calculated']);self.assertFalse(a['rate_known_before_settlement'])
        d=b.funding({'symbol':'BTCUSDT','fundingTime':t,'fundingRate':'0','markPrice':'2.20'},task,'r','h',3,True)
        self.assertIsNone(d['funding_interval_hours_raw']);self.assertEqual(d['associated_price_raw'],'2.20')
        with self.assertRaises(ValueError):b.funding({'symbol':'ETHUSDT','fundingTime':t,'fundingRate':'0'},task,'r','h',3,True)
    def test_complete_resume_no_requests_and_hash_tamper_rejected(self):
        task={**self.task,'end_ms':self.task['start_ms']+60000}
        result=self.c.write_table(task,iter([b.candle(self.row(),task,'r','h',1)]),[])
        self.c.write_cp(task,result)
        with patch.object(self.c,'request',side_effect=AssertionError('network')):
            self.assertEqual(self.c.process(task)['rows'],1)
        (self.root/result['parquet_ref']).write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'changed'):self.c.load_cp(task)
    def test_failed_publish_can_resume_from_immutable_table(self):
        task={**self.task,'end_ms':self.task['start_ms']+60000}
        row=b.candle(self.row(),task,'r','h',1)
        first=self.c.write_table(task,iter([row]),[])
        second=self.c.write_table(task,iter([row]),[])
        self.assertEqual(first['parquet_ref'],second['parquet_ref']);self.assertEqual(len(list(self.root.rglob('*.parquet'))),1)
        self.assertEqual(list(self.root.rglob('*.tmp')),[])
    def test_rest_pagination_empty_tail_retained_and_millisecond_jitter_kept(self):
        task=next(t for t in self.c.tasks if t['kind']=='rest');t=task['start_ms'];files=[]
        responses=[[{'symbol':task['symbol'],'fundingTime':t+5,'fundingRate':'0.0001'}],[]]
        urls=[]
        def request(url,limit):
            urls.append(url);body=b.canonical(responses.pop(0)).encode();return body,{'url':url,'response_sha256':b.sha(body),'status':200}
        with patch.object(self.c,'request',side_effect=request):rows=list(self.c.rest_rows(task,files))
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['settlement_time_ms'],t+5)
        self.assertIn('startTime='+str(t+6),urls[1]);self.assertEqual(len(files),2)
    def test_disk_reserve_guard_before_write(self):
        from collections import namedtuple
        volume=namedtuple('V','total used free')(2*10**12,0,b.RESERVE+9)
        c=b.Collector(self.root)
        with patch.object(b.shutil,'disk_usage',return_value=volume):
            with self.assertRaises(RuntimeError):c.atomic('_control/reports/binance-test',b'x'*10)
        self.assertFalse((self.root/'_control/reports/binance-test').exists())
    def test_429_shared_retry_after_is_durable_before_next_attempt(self):
        import urllib.error
        url=b.BASE+'monthly/klines/BTCUSDT/1m/test.zip'
        error=urllib.error.HTTPError(url,429,'rate limited',{'Retry-After':'123'},io.BytesIO(b'rate limited'))
        class Response:
            status=200;headers={}
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def geturl(self):return url
            def read(self,*args):return b'ok'
        admissions=[]
        def admission(host):
            admissions.append(dict(self.c.cooldown))
            if len(admissions)>1:
                saved=json.loads((self.root/'_control/checkpoints/binance-cooldown.json').read_text())
                self.assertEqual(saved[host],1123)
        with patch.object(b.urllib.request,'urlopen',side_effect=[error,Response()]),patch.object(b.time,'time',return_value=1000),patch.object(self.c,'wait_admission',side_effect=admission),patch.object(self.c.stop,'wait',return_value=False):
            body,_=self.c.request(url,100)
        self.assertEqual(body,b'ok');self.assertEqual(len(admissions),2)
        restarted=b.Collector(self.root)
        self.assertEqual(restarted.cooldown['data.binance.vision'],1123)
if __name__=='__main__':unittest.main()
