"""Exact aggregation, scope, provenance and offline replay without network."""
import csv,io,json,sys,tempfile,unittest,zipfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_binance_finer as m

class FinerTests(unittest.TestCase):
    def setUp(self):self.task=m.inventory()[0];self.lo=self.task['start_ms']
    def row(self,ident=10,t=None,price='100.10',qty='0.01',buyer='false'):
        return [str(ident),price,qty,str(ident*2),str(ident*2+1),str(self.lo if t is None else t),buyer]
    def bars(self,rows):
        stats={};records=[m.parse(row,self.task,i+1) for i,row in enumerate(rows)]
        return list(m.aggregate(records,self.task,'raw.zip','a'*64,stats)),stats
    def test_only_four_approved_futures_aggregate_archives(self):
        tasks=m.inventory();self.assertEqual(len(tasks),4)
        self.assertEqual({(t['symbol'],t['date']) for t in tasks},{(s,d) for s in m.SYMBOLS for d in m.DAYS})
        self.assertTrue(all('/futures/um/daily/aggTrades/' in t['url'] for t in tasks))
    def test_decimal_ohlc_volume_and_native_id_tie_order_exact(self):
        rows=[self.row(10,price='0.1',qty='0.2'),self.row(11,price='0.3',qty='0.4',buyer='true'),
            self.row(12,t=self.lo+999,price='0.2',qty='0.3')]
        bars,stats=self.bars(rows);bar=bars[0]
        self.assertEqual([bar[k] for k in ('open_raw','high_raw','low_raw','close_raw')],['0.1','0.3','0.1','0.2'])
        self.assertEqual(bar['base_volume_raw'],'0.9');self.assertEqual(bar['quote_volume_raw'],'0.20')
        self.assertEqual(bar['taker_buy_base_volume_raw'],'0.5');self.assertEqual(bar['taker_buy_quote_volume_raw'],'0.08')
        self.assertEqual(bar['first_agg_trade_id'],'10');self.assertEqual(bar['last_agg_trade_id'],'12')
        self.assertEqual(bar['source_row_first'],1);self.assertEqual(bar['source_row_last'],3)
        self.assertEqual(stats['timestamp_ties'],1)
    def test_empty_seconds_not_filled_and_end_exclusive(self):
        bars,stats=self.bars([self.row(t=self.lo+1100),self.row(11,t=self.lo+3900)])
        self.assertEqual([b['open_time_ms'] for b in bars],[self.lo+1000,self.lo+3000])
        self.assertEqual(stats['no_observed_trade_seconds'],86400-2)
        self.assertEqual(bars[0]['completed_interval_usable_at_ms'],self.lo+2000)
        self.assertFalse(bars[0]['interpolated']);self.assertFalse(bars[0]['provider_native_candle'])
    def test_duplicate_ids_regressions_and_time_units_rejected(self):
        for rows in ([self.row(),self.row()], [self.row(11),self.row(10)],
                     [self.row(t=self.lo+1),self.row(11,t=self.lo)]):
            with self.assertRaises(ValueError):self.bars(rows)
        for t in (self.lo//1000,self.lo*1000,self.task['end_ms']):
            with self.assertRaises(ValueError):m.parse(self.row(t=t),self.task,1)
    def test_id_gap_is_a_gap_not_silently_a_zero_trade(self):
        bars,stats=self.bars([self.row(10),self.row(15,t=self.lo+1000)])
        self.assertEqual(stats['missing_aggregate_ids'],4);self.assertFalse(stats['aggregate_id_continuity_observed'])
        self.assertEqual(len(bars),2)
    def test_invalid_decimal_shape_and_flags_rejected(self):
        for price in ('nan','Infinity','1e3','-1','0','0.0','1,000'):
            with self.assertRaises(ValueError):m.parse(self.row(price=price),self.task,1)
        with self.assertRaises(ValueError):m.parse(self.row(buyer='1'),self.task,1)
        with self.assertRaises(ValueError):m.parse(self.row()+['spot_extra'],self.task,1)
    def test_large_precision_survives_above_default_decimal_context(self):
        price='123456789012345678901234567890.123456789';quantity='0.000000001'
        bars,_=self.bars([self.row(price=price,qty=quantity)])
        self.assertEqual(bars[0]['quote_volume_raw'],'123456789012345678901.234567890123456789')
    def archive(self,task):
        out=io.StringIO();writer=csv.writer(out);writer.writerow(m.HEADERS)
        lo=task['start_ms'];writer.writerow(['10','100.1','0.2','1','1',str(lo+12),'false'])
        writer.writerow(['11','100.2','0.1','2','2',str(lo+1012),'true'])
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(task['url'].rsplit('/',1)[1][:-4]+'.csv',out.getvalue())
        return buffer.getvalue()
    def test_four_day_end_to_end_restart_and_exact_offline_replay(self):
        with tempfile.TemporaryDirectory() as root:
            collector=m.Collector(root);requests=[];archives={t['url']:self.archive(t) for t in m.inventory()}
            def fake(url,limit):
                requests.append(url)
                if url==m.NATIVE_URL:body=b'{"code":-1120,"msg":"Invalid interval."}';status=400;error='HTTP400'
                elif url.endswith('.CHECKSUM'):
                    target=url[:-9];body=(m.sha(archives[target])+'  '+target.rsplit('/',1)[1]+'\n').encode();status=200;error=None
                else:body=archives[url];status=200;error=None
                return body,{'url':url,'status':status,'error':error,'sha256':m.sha(body),'response_bytes':len(body)}
            with patch.object(collector,'request',side_effect=fake),patch.object(collector,'guard'):
                result=collector.run()
            self.assertEqual(len(requests),9);self.assertEqual(result['derived_observed_seconds'],8)
            self.assertEqual(collector.verify()['status'],'passed')
            with patch.object(collector,'request',side_effect=AssertionError('repeat network')),patch.object(collector,'guard'):
                again=collector.run()
            self.assertEqual(again['source_aggregate_records'],8)
            cp=json.loads((Path(root)/collector.task_ref(self.task)).read_text())
            parquet=Path(root)/cp['parquet_ref'];parquet.write_bytes(b'corrupt')
            with self.assertRaises(ValueError):collector.verify()
    def test_source_zip_member_validation(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/'bad.zip'
            with zipfile.ZipFile(p,'w') as z:z.writestr('../other.csv','1,2')
            with self.assertRaises(ValueError):list(m.archive_rows(p,self.task))
    def test_existing_cooldown_prevents_request(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/'_control/checkpoints/binance-cooldown.json';p.parent.mkdir(parents=True)
            p.write_text(json.dumps({'data.binance.vision':m.time.time()+100}))
            with patch('urllib.request.build_opener',side_effect=AssertionError('network')):
                with self.assertRaisesRegex(RuntimeError,'cooldown'):m.Collector(root).request(self.task['url'],100)
    def test_shared_disk_reserve_checked_before_write(self):
        with tempfile.TemporaryDirectory() as root:
            from collections import namedtuple
            U=namedtuple('U','total used free')
            with patch.object(m.shutil,'disk_usage',return_value=U(2*10**12,1800*10**9,200*10**9)):
                with self.assertRaisesRegex(RuntimeError,'reserve'):m.Collector(root).atomic('x',b'a')
            self.assertFalse((Path(root)/'x').exists())

if __name__=='__main__':unittest.main()
