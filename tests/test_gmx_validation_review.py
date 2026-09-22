"""Independent adversarial checks of cached accounting and output drains."""
from decimal import Decimal as D
from pathlib import Path
import sys
import tempfile
import unittest
import copy
import json
import pyarrow.parquet as pq

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.engine import Engine
from gmx_pilot.streaming import PartSink
from gmx_pilot.replay import replay_window
from gmx_pilot.sources import normalize
from gmx_pilot.data import serial
from test_gmx_accounting_pilot import action
from test_gmx_pilot_clock import source,window,market,funding
import gmx_accounting_validation as runner


class WithoutCaches(Engine):
    def _active_legs(self):
        return tuple(v for v in self.legs.values() if v['qty'])

    def _money_totals(self):
        return tuple(sum((v[k] for v in self.legs.values()),D(0))
                     for k in ('realised','commission','funding'))


class ValidationReviewTests(unittest.TestCase):
    def test_closed_history_reopen_rejection_and_multiasset_funding_match_uncached(self):
        engines=[Engine('50000','.01','.005'),WithoutCaches('50000','.01','.005')]
        def both(fn):
            for e in engines:fn(e)
            self.assertEqual(engines[0].snapshot(),engines[1].snapshot())
            self.assertEqual(engines[0].position_rows(),engines[1].position_rows())
            self.assertEqual(engines[0].journal,engines[1].journal)
        both(lambda e:e.mark(0,{'BTC':'100','ETH':'50'}))
        both(lambda e:e.instruction(action('b0',notional='1000'),60000))
        both(lambda e:e.instruction(action('e0',leg='eth-short',asset='ETH',side=-1,notional='2000'),60001))
        both(lambda e:e.mark(120000,{'BTC':'110','ETH':'45'}))
        both(lambda e:e.funding_batch([
            dict(asset='BTC',rate='.001',valuation_price='109',source_id='fb'),
            dict(asset='ETH',rate='.002',valuation_price='46',source_id='fe')],120005))
        both(lambda e:e.close_leg('btc-long',180000))
        closed=engines[0].snapshot();self.assertEqual(closed['realised'],D('100'))
        self.assertEqual(closed['funding'],D('2.590'))
        # A closed leg's historical PnL and charges remain when only ETH is active.
        both(lambda e:e.mark(240000,{'BTC':'500','ETH':'48'}))
        self.assertEqual(engines[0].snapshot()['realised'],D('100'))
        both(lambda e:e.instruction(action('reopen',notional='500'),300000))
        self.assertEqual(engines[0].legs['btc-long']['simulated_episodes'],2)
        both(lambda e:e.instruction(action('too-large',notional='100000000'),360000))
        self.assertEqual(engines[0].journal[-1]['status'],'rejected')
        both(lambda e:e.instruction(action('later-source-reduction',kind='decrease',fraction='.25'),420000))
        self.assertEqual(engines[0].legs['btc-long']['qty'],D('.75'))
        both(lambda e:e.funding_batch([
            dict(asset='BTC',rate='-.001',valuation_price='495',source_id='fb2'),
            dict(asset='ETH',rate='.001',valuation_price='48',source_id='fe2')],420005))
        both(lambda e:e.close_leg('eth-short',480000))
        for e in engines:
            s=e.snapshot();self.assertEqual(s['cash'],D(50000)+s['realised']+s['funding']-s['commission'])

    def test_drains_keep_forced_exit_sequence_and_exhaustion_without_reset(self):
        w=window(stop=360000)
        raw=[source('open',0,1000),source('source-close',1000,0,time=121000,block=2),
             source('later-increase',0,100,time=181000,block=3)]
        _,instructions,segments,_=normalize(raw,[],[w])
        prices={('BTC',t):'1' for t in range(120000,660000,60000)}
        m=market(opens=prices,funding=[funding('BTC',120005,'.01')])
        expected=replay_window(w,segments[0],instructions,m,'101','A',dict(initial='.1',maintenance='.005'))
        self.assertTrue(expected['summary']['exhausted']);self.assertEqual(expected['summary']['forced_exits'],1)
        with tempfile.TemporaryDirectory() as tmp:
            sink=PartSink(tmp,7,1)
            actual=replay_window(w,segments[0],instructions,m,'101','A',dict(initial='.1',maintenance='.005'),sink=sink)
            info=sink.close();rows=[]
            for part in info['parts']:
                if part['table']=='execution_journal':rows.extend(pq.ParquetFile(Path(tmp)/part['path']).read().to_pylist())
            reference=serial(expected['journal'])
            self.assertEqual([{k:r.get(k) for k in e} for r,e in zip(rows,reference)],reference)
            self.assertEqual(len(rows),len(reference))
            self.assertEqual([r['event_sequence'] for r in rows],list(range(len(rows))))
            self.assertEqual(actual['summary']['cash'],expected['summary']['cash'])
            self.assertLess(actual['summary']['cash'],0)
            by_id={r.get('source_id'):r for r in rows}
            self.assertEqual(by_id['source-close']['status'],'noop')
            self.assertEqual(by_id['later-increase']['reason'],'exhausted')
            self.assertEqual(by_id['later-increase']['commission_delta'],'0')
            self.assertEqual(info['peak_buffered_rows'],1)

    def test_global_buffer_bound_across_tables_and_part_sequences(self):
        with tempfile.TemporaryDirectory() as tmp:
            sink=PartSink(tmp,42,7);expected={k:[] for k in ('one','two','three')}
            for i in range(101):
                table=list(expected)[i%3];r={'identity':i,'exact':'9'*77};expected[table].append(r)
                sink.append(table,r)
                self.assertLess(sink.pending,7)
            info=sink.close();self.assertLessEqual(info['peak_buffered_rows'],7)
            self.assertEqual(sum(info['rows'].values()),101)
            for table,rows in expected.items():
                actual=[]
                parts=[p for p in info['parts'] if p['table']==table]
                self.assertEqual(len({p['path'] for p in parts}),len(parts))
                for part in parts:actual.extend(pq.ParquetFile(Path(tmp)/part['path']).read().to_pylist())
                self.assertEqual(actual,rows)
            self.assertFalse(list(Path(tmp).rglob('*.pending')))


class CacheGuardReviewTests(unittest.TestCase):
    def fixture(self,folder):
        # Authentication-only fixture: the guard hashes the Parquet bytes;
        # normal preparation remains responsible for parsing their schema.
        config={'generation':'g','account_manifest_sha256':'a'*64,'dataset_root':'/immutable/data',
                'windows':[{'id':'a','account':'0x'+'1'*40,'start_ms':0,'end_ms':86400000},
                           {'id':'b','account':'0x'+'2'*40,'start_ms':86400000,'end_ms':172800000}],
                'capitals':['10000']}
        values={'config.json':json.dumps(config),'source_records.parquet':'synthetic bytes for hash guard',
                'source-anchors.json':'[]','source-inputs.json':'[]','source-diagnostics.json':'[]'}
        for name,value in values.items():(folder/name).write_text(value)
        pins=[{'path':name,'sha256':runner.sha(folder/name)} for name in values]
        (folder/'run-manifest.json').write_text(json.dumps({'status':'complete','source_artifacts':pins}))
        return config,pins

    def test_valid_cache_allows_window_subset_and_new_capital_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);config,_=self.fixture(p);config['windows']=config['windows'][:1];config['capitals']=['500','2500']
            checked=runner.validate_source_cache(p,config)
            self.assertEqual(len(checked),5);self.assertTrue(all(x['status']=='verified' for x in checked))

    def test_each_required_cached_file_is_authenticated(self):
        for name in ('config.json','source_records.parquet','source-anchors.json','source-inputs.json','source-diagnostics.json'):
            with self.subTest(name=name),tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp);config,_=self.fixture(p)
                with (p/name).open('a') as f:f.write('tampered')
                with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                    runner.validate_source_cache(p,config)

    def test_incomplete_run_or_missing_artifact_pin_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);config,pins=self.fixture(p)
            (p/'run-manifest.json').write_text(json.dumps({'status':'failed','source_artifacts':pins}))
            with self.assertRaisesRegex(ValueError,'completed run'):runner.validate_source_cache(p,config)
            (p/'run-manifest.json').write_text(json.dumps({'status':'complete','source_artifacts':pins[:-1]}))
            with self.assertRaisesRegex(ValueError,'Unpinned'):runner.validate_source_cache(p,config)

    def test_new_window_cannot_silently_be_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);config,_=self.fixture(p);config['windows'].append({**config['windows'][0],'id':'new-expanded-account'})
            with self.assertRaisesRegex(ValueError,'lacks window'):runner.validate_source_cache(p,config)

    def test_window_account_or_either_boundary_change_is_rejected(self):
        for key,value in [('account','0x'+'3'*40),('start_ms',1),('end_ms',86400001)]:
            with self.subTest(key=key),tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp);config,_=self.fixture(p);config['windows'][0][key]=value
                with self.assertRaisesRegex(ValueError,'window definition changed'):runner.validate_source_cache(p,config)

    def test_generation_dataset_or_source_manifest_change_is_rejected(self):
        for key in ('generation','dataset_root','account_manifest_sha256'):
            with self.subTest(key=key),tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp);config,_=self.fixture(p);config[key]='different'
                with self.assertRaisesRegex(ValueError,'provenance mismatch'):runner.validate_source_cache(p,config)

    def test_legacy_completed_delivery_pins_are_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);config,pins=self.fixture(p)
            (p/'run-manifest.json').write_text(json.dumps({'status':'complete'}))
            (p/'delivery-manifest.json').write_text(json.dumps({'files':pins}))
            self.assertEqual(len(runner.validate_source_cache(p,config)),5)

    def test_conflicting_duplicate_pins_are_not_last_writer_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);config,pins=self.fixture(p)
            wrong=copy.deepcopy(pins);wrong[0]['sha256']='0'*64
            (p/'run-manifest.json').write_text(json.dumps({'status':'complete','source_artifacts':wrong}))
            (p/'delivery-manifest.json').write_text(json.dumps({'files':pins}))
            with self.assertRaisesRegex(ValueError,'[Cc]onflicting'):
                runner.validate_source_cache(p,config)


if __name__=='__main__':unittest.main()
