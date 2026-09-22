"""Runner preflight catches consequential input/configuration failures before calls."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot import monitor_run as m
from gmx_pilot.evidence import EvidenceStore
from gmx_pilot import development_market


class FakeHistory:
    def __init__(self,*args,**kwargs):self.closed=False
    @property
    def provenance(self):return dict(numerical_histories_shared=True)
    def close(self):self.closed=True


class FakeTape:
    def __init__(self,*args,**kwargs):self.closed=False
    def close(self):self.closed=True


class MonitorRunInputTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.expanded=self.root/'expanded';self.expanded.mkdir()
        self.windows=[dict(id='first',account='account-a',start_ms=0,end_ms=60000),
                      dict(id='second',account='account-b',start_ms=120000,end_ms=180000)]
        self.source=dict(windows=self.windows,commission='0.0005',slippage='0',extra_forced_exit_charge='0',
            capitals=['10000'],regimes=dict(A=dict(initial='.1',maintenance='.005')))
        self.write(self.expanded/'config.json',self.source)
        self.write(self.expanded/'segments.json',[dict(window_id=w['id'],effective_end_ms=w['end_ms'],censor_reasons=[]) for w in self.windows])
        (self.expanded/'source_instructions.parquet').write_bytes(b'fixture source only; parser separately tested')
        artifacts=[dict(m.pin(self.expanded/n),path=n) for n in ('config.json','segments.json','source_instructions.parquet')]
        self.write(self.expanded/'run-manifest.json',dict(source_artifacts=artifacts))
        self.selection=self.root/'selection.json';self.coverage=self.root/'coverage.json'
        self.selection_value=dict(status='frozen_before_new_policy_outcomes',windows=deepcopy(self.windows),
            inputs=[m.pin(self.expanded/'config.json')])
        self.write(self.selection,self.selection_value)
        self.coverage_value=dict(status='complete',selection=m.pin(self.selection),partitions=[
            dict(asset=a,start_ms=0,end_ms=180000,verified=True) for a in ('BTC','ETH')])
        self.write(self.coverage,self.coverage_value)
        self.args=SimpleNamespace(expanded=self.expanded,data_root=self.root,selection=self.selection,
            coverage=self.coverage,config=None,model_config=None,driver='fixture')
        self.market=SimpleNamespace(inputs=[])
    def tearDown(self):self.temp.cleanup()
    def write(self,path,value):path.write_text(json.dumps(value))
    def configuration(self,value):
        path=self.root/'config.json';self.write(path,value);self.args.config=path
    def prepare(self,stack):
        stack.enter_context(patch.object(m.Market,'load',return_value=self.market))
        stack.enter_context(patch.object(m,'SharedMarketHistory',FakeHistory))
        stack.enter_context(patch.object(m,'ParquetTradeTape',FakeTape))
        stack.enter_context(patch.object(m,'rows',return_value=[]))
        stack.enter_context(patch.object(m,'ordinary_events',return_value=[]))
        return m.prepare(self.args,stack)

    def test_coverage_selection_mismatch_fails_before_market_load(self):
        self.coverage_value['selection']['sha256']='0'*64;self.write(self.coverage,self.coverage_value)
        with patch.object(m.Market,'load',side_effect=AssertionError('preflight must finish first')):
            with ExitStack() as stack,self.assertRaisesRegex(ValueError,'exact frozen selection'):
                m.prepare(self.args,stack)

    def test_every_selected_asset_interval_must_be_covered(self):
        for parts in ([dict(asset='BTC',start_ms=0,end_ms=180000,verified=True)],
            [dict(asset=a,start_ms=start,end_ms=end,verified=True) for a in ('BTC','ETH')
                for start,end in ((0,60000),(120000,150000))]):
            with self.subTest(parts=parts):
                self.coverage_value['partitions']=parts;self.write(self.coverage,self.coverage_value)
                with patch.object(m.Market,'load',side_effect=AssertionError('preflight must finish first')):
                    with ExitStack() as stack,self.assertRaisesRegex(ValueError,'Missing finer'):
                        m.prepare(self.args,stack)

    def test_changed_pinned_source_is_rejected(self):
        self.write(self.expanded/'config.json',dict(self.source,commission='0.1'))
        with ExitStack() as stack,self.assertRaisesRegex(ValueError,'dependency changed'):
            self.prepare(stack)

    def test_frozen_window_metadata_must_match_prepared_source(self):
        self.selection_value['windows'][0]['end_ms']=30000
        self.write(self.selection,self.selection_value);self.coverage_value['selection']=m.pin(self.selection)
        self.write(self.coverage,self.coverage_value)
        with ExitStack() as stack,self.assertRaisesRegex(ValueError,'no longer matches'):
            self.prepare(stack)

    def test_shared_market_tape_and_independent_ledgers(self):
        with ExitStack() as stack:
            config,condition,factories,history,windows=self.prepare(stack)
            first,second=(factory() for factory in factories)
            self.assertIs(first.tape,second.tape)
            self.assertIsNot(first.engine,second.engine)
            first.engine.cash+=1
            self.assertNotEqual(first.engine.cash,second.engine.cash)
            self.assertEqual(condition,'deterministic_fixture')
            self.assertEqual(config['input_identity']['history'],history.provenance)
            self.assertEqual(windows,self.windows)
        self.assertTrue(history.closed);self.assertTrue(first.tape.closed)

    def test_feature_manifest_and_data_are_resume_pinned(self):
        feature=self.root/'features.parquet';feature.write_bytes(b'fixture features')
        registry=self.root/'feature-registry.json';registry.write_text('{}')
        provenance=dict(files=[m.pin(feature),m.pin(registry)],product='binance_usdm_perpetual')
        reader=SimpleNamespace(provenance=provenance)
        self.configuration(dict(feature_bundle=str(self.root),feature_manifest=str(registry)))
        with patch.object(m,'MarketFeatures',return_value=reader):
            with ExitStack() as stack:
                config,_,_,_,_=self.prepare(stack)
                self.assertEqual(config['feature_input_identity'],provenance)
                self.assertTrue(all(p in config['input_identity']['files'] for p in provenance['files']))

    def test_ambiguous_shared_and_external_feature_sources_are_rejected(self):
        self.configuration(dict(shared_market_features='shared', feature_bundle='legacy', feature_manifest='registry'))
        with ExitStack() as stack, self.assertRaisesRegex(ValueError, 'do not mix feature sources'):
            self.prepare(stack)

    def test_model_configuration_pin_and_missing_dependency(self):
        self.args.driver='model'
        with ExitStack() as stack,self.assertRaisesRegex(ValueError,'model-config'):
            self.prepare(stack)
        path=self.root/'model.json';self.write(path,dict(model='declared-test-model',budget_usd='1'))
        self.args.model_config=path
        with ExitStack() as stack:
            config,_,_,_,_=self.prepare(stack)
            self.assertEqual(config['model_configuration_pin'],m.pin(path))

    def test_invalid_clock_and_measurement_config_rejected_early(self):
        variants=[dict(execution_delay_ms=True),dict(fixture_tool_elapsed_ms=-1),
            dict(feature_availability_delay_ms=-1),dict(indicator_lookback_minutes=0),
            dict(daily_reflection='false'),dict(schedule=dict(skip_flat='false')),
            dict(schedule=dict(entry='Infinity')),dict(schedule=dict(step='NaN')),
            dict(measurement_horizons_ms=[1000,1000]),dict(measurement_horizons_ms=[0])]
        for value in variants:
            with self.subTest(value=value):
                self.configuration(value)
                with ExitStack() as stack,self.assertRaises(ValueError):self.prepare(stack)

    def test_frozen_note_mapping_is_explicit_and_validated(self):
        for value in (dict(notes_mode='frozen'),dict(notes_mode='frozen',note_freeze={'n':0}),
                      dict(notes_mode='none',note_freeze={'n':1})):
            with self.subTest(value=value):
                self.configuration(value)
                with ExitStack() as stack,self.assertRaises(ValueError):self.prepare(stack)
        self.configuration(dict(notes_mode='frozen',note_freeze={'n':2}))
        with ExitStack() as stack:
            config,_,_,_,_=self.prepare(stack)
            self.assertEqual(config['note_freeze'],{'n':2})

    def test_defaults_are_not_mutated_and_partial_schedule_keeps_settings(self):
        before=deepcopy(m.DEFAULTS);self.configuration(dict(schedule=dict(entry='0.07')))
        with ExitStack() as stack:
            config,_,_,_,_=self.prepare(stack)
            self.assertEqual(config['schedule']['step'],before['schedule']['step'])
            self.assertEqual(config['schedule']['entry'],'0.07')
        self.assertEqual(m.DEFAULTS,before)

    def test_explicit_run_label_distinguishes_runs_without_claiming_model_behavior(self):
        self.configuration(dict(run_label='frozen_fixture',notes_mode='frozen',note_freeze={},shared_run_ids=[]))
        with ExitStack() as stack:
            config,condition,factories,_,_=self.prepare(stack)
            self.assertEqual(condition,'deterministic_fixture')
            self.assertIn('/frozen_fixture/',factories[0]().run_id)


class EvidenceSeedTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.source=self.root/'source.sqlite';self.output=self.root/'output';self.output.mkdir()
        with EvidenceStore(self.source) as store:
            store.register_run('prior','experiment','policy','A_10000','earlier-account','learning')
            store.record_review('case','prior',100,{},dict(equity='100',drawdown='0',room='10'))
            store.add_note('n',1,'prior','Fixture first revision',200,evidence_refs=['review:case'])
            store.add_note('n',2,'prior','Fixture later revision',300,evidence_refs=['review:case'],supersedes_revision=1)
            store.record_outcome('later','prior',review_id='case',measurement='example',value='1',units='USDT',
                period_start_ms=100,period_end_ms=1000,availability_time_ms=1000,evidence={})
            store.connection.execute('CREATE TABLE model_calls (call_id TEXT)')
            store.connection.execute("INSERT INTO model_calls VALUES ('not-imported-spend')")
        self.original_pin=m.pin(self.source)
    def tearDown(self):self.temp.cleanup()

    def test_seed_preserves_source_and_strips_runtime_spend_state(self):
        metadata=m.seed_evidence(self.source,self.output)
        self.assertEqual(m.pin(self.source),self.original_pin)
        self.assertEqual(metadata['snapshot'],m.pin(self.output/'seed-evidence.sqlite'))
        with EvidenceStore(self.output/'evidence.sqlite') as working:
            tables={r[0] for r in working.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn('model_calls',tables)
            self.assertEqual(working.connection.execute('SELECT COUNT(*) FROM notes').fetchone()[0],2)
            self.assertEqual(working.connection.execute('SELECT COUNT(*) FROM checkpoints').fetchone()[0],0)

    def test_seed_freeze_retains_eligible_raw_evidence_without_later_note_revision(self):
        m.seed_evidence(self.source,self.output)
        with EvidenceStore(self.output/'evidence.sqlite') as working:
            working.register_run('comparison','experiment','policy','A_10000','later-account','frozen')
            with working.eligible('comparison',500,shared_run_ids=['prior'],note_freeze={'n':1}) as view:
                self.assertEqual([r['revision'] for r in view.query('SELECT revision FROM notes')],[1])
                self.assertEqual(len(view.query('SELECT * FROM reviews')),1)
                self.assertEqual(len(view.query('SELECT * FROM outcomes')),0)
            with working.eligible('comparison',1001,shared_run_ids=['prior'],note_freeze={'n':1}) as view:
                self.assertEqual([r['revision'] for r in view.query('SELECT revision FROM notes')],[1])
                self.assertEqual(len(view.query('SELECT * FROM outcomes')),1)
            with working.eligible('comparison',1001,shared_run_ids=['prior'],learning=False) as view:
                self.assertEqual(len(view.query('SELECT * FROM notes')),0)
                self.assertEqual(len(view.query('SELECT * FROM outcomes')),1)

    def test_resume_uses_frozen_snapshot_even_when_source_store_advances(self):
        metadata=m.seed_evidence(self.source,self.output)
        with EvidenceStore(self.source) as source:
            source.add_note('n',3,'prior','A later fixture revision',2000,evidence_refs=['review:case'],supersedes_revision=2)
        self.assertEqual(m.seed_evidence(self.source,self.output),metadata)
        with EvidenceStore(self.output/'evidence.sqlite') as working:
            self.assertEqual(working.connection.execute('SELECT MAX(revision) FROM notes').fetchone()[0],2)
        snapshot=self.output/'seed-evidence.sqlite';snapshot.write_bytes(b'corrupt snapshot')
        with self.assertRaisesRegex(ValueError,'identity changed'):
            m.seed_evidence(self.source,self.output)

    def test_interrupted_working_copy_resumes_from_same_frozen_snapshot(self):
        def interrupted_copy(source,target):
            Path(target).write_bytes(b'partial')
            raise OSError('simulated interruption during working copy')
        with patch.object(m.shutil,'copyfile',side_effect=interrupted_copy):
            with self.assertRaisesRegex(OSError,'interruption'):
                m.seed_evidence(self.source,self.output)
        self.assertFalse((self.output/'evidence.sqlite').exists())
        snapshot=m.pin(self.output/'seed-evidence.sqlite')
        with EvidenceStore(self.source) as source:
            source.add_note('n',3,'prior','Later revision after interruption',2000,
                evidence_refs=['review:case'],supersedes_revision=2)
        saved=m.seed_evidence(self.source,self.output)
        self.assertEqual(saved['snapshot'],snapshot)
        with EvidenceStore(self.output/'evidence.sqlite') as working:
            self.assertEqual(working.connection.execute('SELECT MAX(revision) FROM notes').fetchone()[0],2)
        self.assertFalse((self.output/'seed-evidence.pending.json').exists())

    def test_interrupted_publication_after_target_recovers_without_replacement(self):
        write=development_market.atomic_json
        def interrupted_metadata(path,value):
            if Path(path).name=='seed-evidence.json':raise OSError('simulated metadata publication interruption')
            return write(path,value)
        with patch.object(development_market,'atomic_json',side_effect=interrupted_metadata):
            with self.assertRaisesRegex(OSError,'publication interruption'):
                m.seed_evidence(self.source,self.output)
        target=m.pin(self.output/'evidence.sqlite')
        self.assertFalse((self.output/'seed-evidence.json').exists())
        m.seed_evidence(self.source,self.output)
        self.assertEqual(m.pin(self.output/'evidence.sqlite'),target)
        self.assertEqual(m.pin(self.source),self.original_pin)

    def test_arbitrary_existing_target_is_never_replaced(self):
        target=self.output/'evidence.sqlite';target.write_bytes(b'owned by another run')
        original=target.read_bytes()
        with self.assertRaisesRegex(ValueError,'existing evidence database'):
            m.seed_evidence(self.source,self.output)
        self.assertEqual(target.read_bytes(),original)
        self.assertFalse((self.output/'seed-evidence.pending.json').exists())

    def test_invalid_seed_schema_does_not_publish_working_database(self):
        import sqlite3
        invalid=self.root/'invalid.sqlite'
        with sqlite3.connect(invalid) as con:con.execute('CREATE TABLE unrelated(value TEXT)')
        before=m.pin(invalid)
        with self.assertRaisesRegex(ValueError,'complete monitor evidence store'):
            m.seed_evidence(invalid,self.output)
        self.assertFalse((self.output/'evidence.sqlite').exists())
        self.assertFalse((self.output/'seed-evidence.sqlite').exists())
        self.assertEqual(m.pin(invalid),before)


if __name__=='__main__':unittest.main()
