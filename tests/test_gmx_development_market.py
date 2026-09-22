"""Consequential disk-tape and resumable acquisition boundaries, no network."""
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_binance_finer as finer
from gmx_pilot.development_market import (ParquetTradeTape, atomic_json,
    audit_archives, build_trade_partition, collect, file_pin, tasks_for, DAY)
from gmx_pilot.execution_tool import ExecutionError
import pyarrow as pa
import pyarrow.parquet as pq


class DevelopmentMarketTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):
        self.tmp.cleanup()
    def partition(self,asset,start,end,records,gaps=()):
        path=self.root/f'{asset}-{start}.parquet'
        pq.write_table(pa.Table.from_pylist([dict(time_ms=t,aggregate_id=i,price_raw=p,archive_csv_line=n+1)
            for n,(t,i,p) in enumerate(records)]),path)
        return dict(asset=asset,start_ms=start,end_ms=end,source_id=f'{asset}-{start}',verified=True,
            trades=file_pin(path),suspect_gaps=list(gaps),first_aggregate_id=records[0][1],
            last_aggregate_id=records[-1][1],first_timestamp_ms=records[0][0],last_timestamp_ms=records[-1][0])
    def tape(self,parts):
        path=self.root/'manifest.json';atomic_json(path,dict(status='complete',partitions=parts))
        return ParquetTradeTape(path,data_root=self.root)
    def test_strict_after_skips_equal_timestamps_and_retains_exact_price(self):
        tape=self.tape([self.partition('BTC',0,100,[(10,8,'0.100000000000000001'),(10,9,'0.2'),(15,10,'0.3')])])
        self.assertEqual(tape.first_after('BTC',9)['aggregate_id'],8)
        self.assertEqual(str(tape.first_after('BTC',9)['price']),'0.100000000000000001')
        self.assertEqual(tape.first_after('BTC',10)['aggregate_id'],10)
        tape.close()
    def test_verified_quiet_period_is_allowed_without_invented_prices(self):
        tape=self.tape([self.partition('ETH',0,10000,[(1,10,'100'),(9000,11,'101')])])
        self.assertEqual(tape.first_after('ETH',2000)['time_ms'],9000)
        tape.close()
    def test_missing_partition_is_not_quiet(self):
        tape=self.tape([self.partition('BTC',0,100,[(90,1,'100')]),self.partition('BTC',200,300,[(210,2,'101')])])
        for t,code in ((150,'missing_partition'),(95,'unknown_interval'),(300,'sample_boundary')):
            with self.assertRaises(ExecutionError) as error:tape.first_after('BTC',t)
            self.assertEqual(error.exception.code,code)
        tape.close()
    def test_contiguous_archive_boundary_and_id_gap_are_distinct(self):
        a=self.partition('BTC',0,100,[(90,10,'100')])
        b=self.partition('BTC',100,200,[(110,11,'101')])
        tape=self.tape([a,b]);self.assertEqual(tape.first_after('BTC',95)['aggregate_id'],11);tape.close()
        b=self.partition('BTC',100,200,[(110,12,'101')]);tape=self.tape([a,b])
        with self.assertRaises(ExecutionError) as error:tape.first_after('BTC',95)
        self.assertEqual(error.exception.code,'suspect_gap');tape.close()
    def test_suspect_gap_rejects_only_intersecting_selection(self):
        p=self.partition('ETH',0,100,[(10,1,'100'),(30,4,'101'),(40,5,'102')],
            [dict(start_ms=10,end_ms=31)])
        tape=self.tape([p])
        with self.assertRaises(ExecutionError) as error:tape.first_after('ETH',15)
        self.assertEqual(error.exception.code,'suspect_gap')
        self.assertEqual(tape.first_after('ETH',31)['aggregate_id'],5);tape.close()
    def test_manifest_corruption_overlap_and_incomplete_fail_closed(self):
        p=self.partition('BTC',0,100,[(10,1,'100')])
        Path(p['trades']['path']).write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError,'changed'):self.tape([p])
        p=self.partition('BTC',0,100,[(10,1,'100')]);q=self.partition('BTC',50,150,[(60,2,'101')])
        with self.assertRaisesRegex(ValueError,'Overlapping'):self.tape([p,q])
        path=self.root/'incomplete.json';atomic_json(path,dict(status='incomplete',partitions=[p]))
        with self.assertRaisesRegex(ValueError,'not complete'):ParquetTradeTape(path)
    def test_input_time_requires_nonnegative_integer(self):
        tape=self.tape([self.partition('ETH',0,100,[(10,1,'100')])])
        for value in (True,-1,1.5,'1'):
            with self.assertRaises(ExecutionError):tape.first_after('ETH',value)
        tape.close()
    def archive(self,task):
        out=io.StringIO();writer=csv.writer(out);writer.writerow(finer.HEADERS)
        for i,t in enumerate((task['start_ms']+15000,task['start_ms']+DAY//2+1000),10):
            writer.writerow([str(i),'100.125','0.02',str(2*i),str(2*i+1),str(t),'false'])
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr(task['url'].rsplit('/',1)[1][:-4]+'.csv',out.getvalue())
        return raw.getvalue()
    def test_resumed_download_partition_and_raw_query_evidence(self):
        task=finer.inventory()[0];collector=finer.Collector(self.root);body=self.archive(task);requests=[]
        def request(url,limit):
            requests.append(url)
            value=(finer.sha(body)+'  '+task['url'].rsplit('/',1)[1]+'\n').encode() if url.endswith('.CHECKSUM') else body
            return value,dict(status=200,error=None)
        with patch.object(collector,'request',side_effect=request),patch.object(collector,'guard'):
            cp=collector.process(task);p=build_trade_partition(collector,cp)
        self.assertEqual(len(requests),2);self.assertEqual(p['aggregate_records'],2)
        self.assertEqual(p['raw_checked_queries'][1]['expected_from_raw']['aggregate_id'],11)
        with patch.object(collector,'request',side_effect=AssertionError('unexpected network')),patch.object(collector,'guard'):
            again=build_trade_partition(collector,collector.process(task))
        self.assertEqual(p,again)
        tape=self.tape([p]);self.assertEqual(tape.first_after('BTC',task['start_ms'])['aggregate_id'],10);tape.close()
        manifest=self.root/'manifest.json'
        self.assertEqual(audit_archives(manifest,self.root)['aggregate_records'],2)
        # Even if a bad producer supplies a matching file hash, the independent
        # original-source audit must detect a changed price or quantity.
        trade_path=Path(p['trades']['path'])
        rows=pq.read_table(trade_path).to_pylist();rows[0]['quantity_raw']='999'
        pq.write_table(pa.Table.from_pylist(rows),trade_path)
        p['trades']=file_pin(trade_path);atomic_json(manifest,dict(status='complete',partitions=[p]))
        with self.assertRaisesRegex(ValueError,'differ from decoded'):
            audit_archives(manifest,self.root)
    def test_failed_checksum_never_publishes_coverage(self):
        collector=finer.Collector(self.root);task=finer.inventory()[0];body=self.archive(task)
        def request(url,limit):
            value=('0'*64+'  '+task['url'].rsplit('/',1)[1]).encode() if url.endswith('.CHECKSUM') else body
            return value,dict(status=200,error=None)
        with patch.object(collector,'request',side_effect=request),patch.object(collector,'guard'):
            with self.assertRaisesRegex(ValueError,'SHA256 mismatch'):collector.process(task)
        self.assertFalse((self.root/collector.task_ref(task)).exists())
    def test_interrupted_conversion_resumes_from_authenticated_raw_download(self):
        task=finer.inventory()[0];collector=finer.Collector(self.root);body=self.archive(task)
        def request(url,limit):
            value=(finer.sha(body)+'  '+task['url'].rsplit('/',1)[1]).encode() if url.endswith('.CHECKSUM') else body
            return value,dict(status=200,error=None)
        with patch.object(collector,'request',side_effect=request),patch.object(collector,'guard'):
            cp=collector.process(task)
        with patch('gmx_pilot.development_market.pq.ParquetWriter',side_effect=OSError('interrupted disk write')):
            with self.assertRaises(OSError):build_trade_partition(collector,cp)
        with patch.object(collector,'request',side_effect=AssertionError('repeat download')),patch.object(collector,'guard'):
            result=build_trade_partition(collector,collector.process(task))
        self.assertEqual(result['aggregate_records'],2)
    def test_inventory_deduplicates_shared_account_dates(self):
        tasks=tasks_for(dict(windows=[dict(start_ms=0,end_ms=2*DAY),dict(start_ms=DAY,end_ms=2*DAY)]))
        self.assertEqual(len(tasks),4)
        self.assertTrue(all('/futures/um/daily/aggTrades/' in t['url'] for t in tasks))
    def test_complete_rerun_preserves_manifest_and_uses_no_network(self):
        task=finer.inventory()[0];body=self.archive(task);out=self.root/'output';out.mkdir()
        selection=dict(windows=[dict(start_ms=task['start_ms'],end_ms=task['end_ms'])])
        atomic_json(out/'selection.json',selection)
        def request(url,limit):
            value=(finer.sha(body)+'  '+task['url'].rsplit('/',1)[1]).encode() if url.endswith('.CHECKSUM') else body
            return value,dict(status=200,error=None)
        with patch('gmx_pilot.development_market.tasks_for',return_value=[task]),patch.object(finer.Collector,'request',side_effect=request),patch.object(finer.Collector,'guard'):
            first=collect(selection,self.root,out,workers=1)
        before=(out/'coverage-manifest.json').read_bytes()
        with patch('gmx_pilot.development_market.tasks_for',return_value=[task]),patch.object(finer.Collector,'request',side_effect=AssertionError('rerun must not download')),patch.object(finer.Collector,'guard'):
            second=collect(selection,self.root,out,workers=1)
        self.assertEqual(first['status'],'complete');self.assertEqual(second['network_requests'],0)
        self.assertEqual(before,(out/'coverage-manifest.json').read_bytes())
        self.assertTrue((out/'resume-verification.json').exists())


if __name__=='__main__':unittest.main()
