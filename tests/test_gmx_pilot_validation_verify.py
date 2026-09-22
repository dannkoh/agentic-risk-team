"""Adversarial independent-verifier checks with bounded local synthetic data."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.data import write_parquet, save_json, serial
from gmx_pilot.engine import Engine
from gmx_pilot.replay import replay_window
from gmx_pilot.sources import normalize
from gmx_pilot.validation_verify import authenticate, check_decimal, digest, scoped, verify
from test_gmx_pilot_clock import source, window, market, funding
from test_gmx_accounting_pilot import action


RATES = dict(initial='.1', maintenance='.005')


def fixture(base, stop=360000):
    root, run, out = (base/x for x in ('dataset','run','review'))
    root.mkdir(); run.mkdir(); (root/'_control/manifests').mkdir(parents=True)
    w=window(stop=stop)
    observations=[source('opening',0,1000), source('rejected',1000,100000,time=61000,block=2),
                  source('partial',100000,50000,time=181000,block=3)]
    records,instructions,segments,complications=normalize(observations,[],[w])
    m=market(stop=360000,funding=[funding('BTC',120005,'.001','upstream:120005')])
    result=replay_window(w,segments[0],instructions,m,'500','A',RATES)
    config=dict(regimes={'A':RATES}, windows=[w],capitals=['500'])
    prepared=root/'account_activity/tables/position_changes/p.parquet'; prepared.parent.mkdir(parents=True)
    write_parquet(prepared,[dict(source_identity=r['source_id'],payload_sha256=r['payload_sha256'],
        account=r['account'],timestamp_seconds=r['source_time_ms']//1000,asset=r['asset'],protocol='v2',event_name='increase') for r in records])
    source_input=dict(path=str(prepared.relative_to(root)),sha256=digest(prepared),table='position_changes',protocol='v2',rows=3)
    save_json(root/'_control/manifests/account-preparation.json',{'files':[source_input]})
    config['account_manifest_sha256']=digest(root/'_control/manifests/account-preparation.json')
    market_inputs=[]
    for name, rows in [('market_data/tables/candles/c.parquet',
        [dict(symbol=a+'USDT',open_time_ms=t,completed_at_ms=r['completed_at_ms'],open_raw=str(r['open']),close_raw=str(r['close']),source_id=r['source_id']) for a,cs in m.candles.items() for t,r in cs.items()]),
        ('funding_and_fees/funding/tables/f.parquet',[dict(symbol='BTCUSDT',settlement_time_ms=120005,funding_rate_raw='.001',source_id='upstream')])]:
        p=root/name;p.parent.mkdir(parents=True);write_parquet(p,rows)
        market_inputs.append(dict(path=name,sha256=digest(p),rows=len(rows)))
    tables={
        'source_records':records,'source_instructions':instructions,
        'execution_journal':result['journal'],'simulated_fills':result['fills'],
        'account_snapshots':result['accounts'],'scenario_summary':[result['summary']],
        'position_summary':result['positions'],'combined_positions':result['combined']}
    inventory={}
    for name,rows in tables.items():
        p=run/(name+'.parquet');write_parquet(p,rows)
        inventory[name]=[dict(path=p.name,sha256=digest(p),rows=len(rows),bytes=p.stat().st_size)]
    save_json(run/'config.json',config)
    save_json(run/'run-manifest.json',dict(status='complete',config_sha256=digest(run/'config.json'),tables=inventory,rows={k:len(v)for k,v in tables.items()}))
    for name,value in [('segments',segments),('complications',complications),('source-inputs',[source_input]),('market-inputs',market_inputs)]:save_json(run/(name+'.json'),value)
    return root,run,out,tables


class ValidationVerifierTests(unittest.TestCase):
    def test_whole_fixture_with_rejection_funding_reduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,run,out,_=fixture(Path(tmp))
            result=verify(root,run,out,samples_per_class=3,reserve_bytes=0)
            self.assertEqual(result['status'],'passed')
            self.assertGreater(len(result['all_row_checks']),30)
            self.assertEqual(result['table_rows']['source_records'],3)
            self.assertIn('rejected',{r['status']for r in result['exact_decimal_samples']})
            self.assertIn('funding',{r['event_type']for r in result['exact_decimal_samples']})
            self.assertIn('no inference',result['funding_coverage_scope'])

    def test_source_bytes_changed_rejected_even_when_marker_says_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,run,out,_=fixture(Path(tmp)); source_input=json.loads((run/'source-inputs.json').read_text())[0]
            source_input['hash_verified']=True
            save_json(run/'source-inputs.json',[source_input])
            with (root/source_input['path']).open('ab') as f:f.write(b'altered')
            with self.assertRaisesRegex(ValueError,'Checksum mismatch'):verify(root,run,out,reserve_bytes=0)

    def test_non_minute_aligned_exclusive_end_counts_final_partial_minute(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,run,out,_=fixture(Path(tmp),stop=360005)
            self.assertEqual(verify(root,run,out,reserve_bytes=0)['status'],'passed')

    def test_censor_no_resume_checked_from_complete_saved_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,run,out,_=fixture(Path(tmp))
            segments=json.loads((run/'segments.json').read_text())
            segments[0]['effective_end_ms']=180000;segments[0]['censor_reasons']=['ambiguous_consequential_order']
            save_json(run/'segments.json',segments)
            with self.assertRaisesRegex(ValueError,'no fills at or after segment censor'):verify(root,run,out,reserve_bytes=0)

    def test_foreign_paths_and_output_mutation_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,run,out,_=fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError,'outside'):scoped(root,'../foreign')
            p=run/'account_snapshots.parquet'
            p.write_bytes(p.read_bytes()+b'x')
            with self.assertRaisesRegex(ValueError,'Checksum mismatch'):verify(root,run,out,reserve_bytes=0)

    def test_exact_decimal_detects_funding_sign_and_fee_corruption(self):
        e=Engine('500','.1','.005');e.mark(0,{'BTC':'100','ETH':'50'})
        e.instruction(action('x',notional='1000'),60000)
        fill=serial(dict(capital='500',**e.journal[-1]));check_decimal(fill,RATES)
        corrupt=deepcopy(fill);corrupt['commission_delta']='.6'
        with self.assertRaisesRegex(ValueError,'commission_delta'):check_decimal(corrupt,RATES)
        e.funding('BTC','.01','100',60005,'f')
        row=serial(dict(capital='500',**e.journal[-1]));check_decimal(row,RATES)
        row['funding_delta']=str(-Decimal(row['funding_delta']))
        with self.assertRaisesRegex(ValueError,'funding_delta'):check_decimal(row,RATES)

    def test_explicit_marker_is_optional_but_matching_hash_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a';p.write_bytes(b'known')
            self.assertEqual(authenticate(Path(tmp),dict(path='a',sha256=digest(p)))['bytes'],5)
            with self.assertRaisesRegex(ValueError,'Checksum mismatch'):
                authenticate(Path(tmp),dict(path='a',sha256='0'*64,hash_verified=True))


if __name__=='__main__':unittest.main()
