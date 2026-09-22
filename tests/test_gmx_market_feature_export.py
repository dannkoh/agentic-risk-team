"""Minute export preserves native-reader values, missingness and time boundaries."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.market_feature_export import export_store,minute_batches,timestamp
from gmx_pilot.shared_market_features import SharedMarketFeatures
from gmx_pilot.data import sha
from test_gmx_shared_market_features import make_store,current_catalogue,MINUTE,HOUR,DAY


class MarketFeatureExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)/'native'
        self.root.mkdir()
    def tearDown(self):self.temp.cleanup()
    def check_native(self,reader,symbol,start,end,chunk_rows=2):
        for values,reasons in minute_batches(reader,symbol,start,end,chunk_rows=chunk_rows):
            for row,missing in zip(values.to_pylist(),reasons.to_pylist()):
                snapshot=reader.snapshot(row['timestamp_ms'])
                groups=[*snapshot['assets'][symbol[:3]].values(),*snapshot['cross_asset'].values()]
                expected={name:value for group in groups for name,value in group['values'].items()}
                expected_missing={name:reason for group in groups for name,reason in group['missing'].items()}
                self.assertEqual({name:value for name,value in row.items() if name!='timestamp_ms'},expected)
                self.assertEqual({name:value for name,value in missing.items() if name!='timestamp_ms' and value is not None},expected_missing)
    def test_all128_exactly_match_reader_across_completed_boundaries_and_delay(self):
        manifest=make_store(self.root,catalog=current_catalogue())
        manifest['end_ms']=12*DAY
        (self.root/'manifest.json').write_text(json.dumps(manifest))
        for delay in (0,100):
            reader=SharedMarketFeatures(self.root,availability_delay_ms=delay)
            for boundary in (MINUTE,2*HOUR,8*HOUR,2*DAY,4*DAY,11*DAY):
                for symbol in ('BTCUSDT','ETHUSDT'):
                    self.check_native(reader,symbol,boundary-MINUTE,boundary+2*MINUTE)
            reader.close()
    def test_funding_expiration_without_new_event_and_source_coverage_transition(self):
        make_store(self.root,funding_gap=True)
        reader=SharedMarketFeatures(self.root,availability_delay_ms=100)
        for boundary in (DAY,32*HOUR,40*HOUR,44*HOUR,3*DAY):
            self.check_native(reader,'BTCUSDT',boundary-MINUTE,boundary+MINUTE)
        # At40h+5ms a24h-window event expires even though no new event arrives.
        values=[row for t,_ in minute_batches(reader,'BTCUSDT',40*HOUR,40*HOUR+2*MINUTE) for row in t.to_pylist()]
        self.assertIsNone(values[0]['settled_funding_sum_24h'])  # Source gap remains until44h.
        reader.close()
        manifest=json.loads((self.root/'manifest.json').read_text())
        manifest['funding_coverage']={s:[dict(start_ms=0,end_ms=3*DAY)] for s in ('BTCUSDT','ETHUSDT')}
        (self.root/'manifest.json').write_text(json.dumps(manifest))
        reader=SharedMarketFeatures(self.root)
        values=[row for t,_ in minute_batches(reader,'BTCUSDT',40*HOUR,40*HOUR+2*MINUTE) for row in t.to_pylist()]
        self.assertAlmostEqual(values[0]['settled_funding_sum_24h'],.012)
        self.assertAlmostEqual(values[1]['settled_funding_sum_24h'],.009)
        self.check_native(reader,'BTCUSDT',40*HOUR,40*HOUR+2*MINUTE)
        reader.close()
    def test_missing_current_cadence_and_native_nulls_are_not_filled(self):
        manifest=make_store(self.root,missing_hour=True)
        item=next(i for i in manifest['files'] if i['symbol']=='BTCUSDT' and i['cadence']=='minute')
        path=self.root/item['path'];rows=pq.read_table(path).to_pylist()
        rows[1]['close_1m']=None;rows[1]['close_1m__reason']='missing_source_field'
        pq.write_table(pa.Table.from_pylist(rows),path);item.update(sha256=sha(path),bytes=path.stat().st_size)
        (self.root/'manifest.json').write_text(json.dumps(manifest))
        reader=SharedMarketFeatures(self.root)
        self.check_native(reader,'BTCUSDT',MINUTE,4*MINUTE)
        self.check_native(reader,'BTCUSDT',2*HOUR-MINUTE,2*HOUR+MINUTE)
        reader.close()
    def test_output_is_portable_ordered_and_preserves_existing_results(self):
        make_store(self.root,catalog=current_catalogue())
        copied=Path(self.temp.name)/'copied';shutil.copytree(self.root,copied);shutil.rmtree(self.root)
        out=Path(self.temp.name)/'flat';result=export_store(copied,out,MINUTE,4*MINUTE,chunk_rows=2)
        self.assertEqual(result['status'],'complete');self.assertEqual(result['feature_count'],128)
        names=json.loads((out/'feature_columns.json').read_text())
        for symbol in ('BTCUSDT','ETHUSDT'):
            values=pq.read_table(out/(symbol+'-features.parquet'))
            self.assertEqual(values.column_names,['timestamp_ms',*names]);self.assertEqual(values.num_rows,3)
            missing=pq.read_table(out/(symbol+'-missing.parquet'))
            self.assertEqual(missing.column_names,values.column_names)
        self.assertEqual(sha(out/'source-manifest.json'),result['source_store_manifest']['sha256'])
        with self.assertRaisesRegex(ValueError,'fresh output'):
            export_store(copied,out,MINUTE,4*MINUTE)
    def test_invalid_bounds_future_extension_and_timezone_are_explicit(self):
        make_store(self.root);reader=SharedMarketFeatures(self.root)
        for start,end,chunk in ((1,MINUTE,2),(MINUTE,MINUTE,2),(0,MINUTE,0),(3*DAY,3*DAY+2*MINUTE,2)):
            with self.assertRaises(ValueError):list(minute_batches(reader,'BTCUSDT',start,end,chunk_rows=chunk))
        with self.assertRaises(ValueError):list(minute_batches(reader,'BNBUSDT',0,MINUTE))
        self.assertEqual(timestamp('2021-09-13T00:00:00Z'),1631491200000)
        self.assertEqual(timestamp('1631491200000'),1631491200000)
        with self.assertRaisesRegex(ValueError,'timezone'):timestamp('2021-09-13T00:00:00')
        reader.close()
    def test_source_origin_uses_each_assets_own_first_minute(self):
        manifest=make_store(self.root)
        item=next(i for i in manifest['files'] if i['symbol']=='ETHUSDT' and i['cadence']=='minute')
        path=self.root/item['path'];table=pq.read_table(path).slice(1)
        pq.write_table(table,path)
        item.update(sha256=sha(path),bytes=path.stat().st_size,rows=2,first_ms=2*MINUTE)
        (self.root/'manifest.json').write_text(json.dumps(manifest))
        out=Path(self.temp.name)/'source-origin'
        result=export_store(self.root,out,None,4*MINUTE)
        self.assertEqual(result['per_symbol_ranges']['BTCUSDT']['start_ms'],MINUTE)
        self.assertEqual(result['per_symbol_ranges']['ETHUSDT']['start_ms'],2*MINUTE)
        self.assertEqual(pq.read_table(out/'BTCUSDT-features.parquet').num_rows,3)
        self.assertEqual(pq.read_table(out/'ETHUSDT-features.parquet').num_rows,2)
    def test_modified_native_file_aborts_an_in_progress_export(self):
        make_store(self.root);reader=SharedMarketFeatures(self.root)
        batches=minute_batches(reader,'BTCUSDT',MINUTE,4*MINUTE,chunk_rows=1)
        next(batches)
        path=self.root/'BTCUSDT/minute.parquet';table=pq.read_table(path);pq.write_table(table,path,compression='none')
        with self.assertRaisesRegex(ValueError,'changed'):next(batches)
        reader.close()

if __name__=='__main__':unittest.main()
