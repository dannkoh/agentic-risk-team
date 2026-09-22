"""Reporting checks use hand-built records, without economic-engine imports."""
import json
from decimal import Decimal as D, localcontext
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from gmx_pilot.validation_report import (Tables, aggregate_scenarios, decision_example,
                                        _apply, build, serial)


CONFIG=dict(capitals=['500','10000'],commission='0.0005',
    regimes={'A':dict(initial='0.10',maintenance='0.005')})


def summary(capital='10000', **kwargs):
    return dict(window_id='w',account='account',scenario_id='A_'+capital,capital=capital,regime='A',
        equity=capital,cash=capital,realised='0',unrealised='0',commission='0',funding='0',
        gross='0',admissions=0,rejections=0,noops=0,executions=0,funding_postings=0,forced_exits=0,
        exhausted=False,censored=False,active_minutes=0,min_equity=capital,max_drawdown='0',peak_leverage='0',
        available_margin=capital,maintenance_headroom=capital,**kwargs)


def instruction(capital='10000',accepted=True):
    pre=dict(cash=capital,equity=capital,gross='0',unrealised='0',realised='0',commission='0',funding='0',
        initial_margin='0',maintenance_margin='0',available_margin=capital,maintenance_headroom=capital,
        exhausted=False)
    return dict(window_id='w',scenario_id='A_'+capital,capital=capital,regime='A',account='account',
        event_type='instruction',kind='increase',status='accepted' if accepted else 'rejected',
        reason='hard_constraint_pass' if accepted else 'insufficient_initial_margin_after_commission',
        source_id='source',leg_id='leg',asset='BTC',side=1,time_ms=60000,source_time_ms=59000,
        event_sequence=0,requested_notional='10000',candidate_equity=str(D(capital)-5),
        candidate_initial_margin='1000',quantity_before='0',quantity_after='100' if accepted else '0',
        entry_before='0',entry_after='100' if accepted else '0',realised_delta='0',
        commission_delta='5' if accepted else '0',funding_delta='0',
        fill_price='100' if accepted else None,equity=str(D(capital)-5) if accepted else capital,
        gross='10000' if accepted else '0',available_margin=str(D(capital)-1005) if accepted else capital,
        maintenance_headroom=str(D(capital)-55) if accepted else capital,
        pre_decision_json=json.dumps(dict(account=pre,prices={'BTC':'100','ETH':'10'},valuation_time_ms=60000)))


class ValidationReportTests(unittest.TestCase):
    def test_capital_cohorts_and_resets_are_not_merged_into_one_trader(self):
        a=summary(); a['equity']='10001.0000000000000000000001'
        b=dict(a,window_id='w2')
        low=summary('500')
        with localcontext() as ctx:
            ctx.prec=80
            rows=aggregate_scenarios([a,b,low])
        self.assertEqual(rows[0]['scenario_cohort'],'additional_six')
        self.assertEqual(rows[1]['scenario_cohort'],'original_nine')
        self.assertEqual(rows[1]['window_scenarios'],2)
        self.assertEqual(rows[1]['distinct_account_addresses'],1)
        self.assertEqual(rows[1]['summed_reset_window_equity_change'],D('2.0000000000000000000002'))
        with self.assertRaises(ValueError):aggregate_scenarios([a,a])

    def test_rejected_candidate_has_fee_in_calculation_but_none_charged(self):
        row=instruction('500',False)
        example=decision_example(row,{},CONFIG)
        calc=example['calculated_from_known']
        self.assertEqual(calc['commission_if_accepted'],D(5))
        self.assertEqual(calc['equity_if_accepted'],D(495))
        self.assertEqual(calc['initial_headroom_if_accepted'],D(-505))
        self.assertFalse(calc['hard_constraint_pass'])
        self.assertEqual(example['observed_decision']['commission_charged'],'0')
        self.assertIsNone(example['happened_later'])
        self.assertNotIn('status',example['known_at_decision']['instruction'])

    def test_wrong_candidate_math_and_future_context_fail(self):
        row=instruction();row['candidate_equity']='9996'
        with self.assertRaises(ArithmeticError):decision_example(row,{},CONFIG)
        row=instruction();row['latest_completed_at_ms']=60001
        with self.assertRaises(ValueError):decision_example(row,{},CONFIG)

    def test_candidate_increase_preserves_held_entry_and_unrealised_pnl(self):
        row=instruction();row.update(requested_notional='100',candidate_equity='10039.95',candidate_initial_margin='30')
        pre=json.loads(row['pre_decision_json']);pre['account'].update(gross='200',unrealised='40',equity='10040')
        row['pre_decision_json']=json.dumps(pre)
        leg=dict(leg_id='leg',asset='BTC',side=1,qty=D(2),entry=D(80),realised=D(0),commission=D(0),funding=D(0))
        with localcontext() as ctx:
            ctx.prec=80
            result=decision_example(row,{'leg':leg},CONFIG)['calculated_from_known']
            self.assertEqual(result['quantity_after_if_accepted'],D(3))
            self.assertEqual(result['entry_after_if_accepted'],D(260)/D(3))
        self.assertEqual(result['equity_if_accepted'],D('10039.95'))
        row=instruction();row['source_time_ms']=60000
        with self.assertRaises(ValueError):decision_example(row,{},CONFIG)

    def test_partial_entry_realised_funding_and_zero_quantity_preserved(self):
        legs={}
        _apply(legs,instruction())
        row=dict(instruction(),quantity_before='100',quantity_after='40',entry_after='100',
                 realised_delta='30',commission_delta='3',funding_delta='0')
        _apply(legs,row)
        _apply(legs,dict(row,quantity_before='40',quantity_after='40',entry_after=None,
                         realised_delta='0',commission_delta='0',funding_delta='-2'))
        self.assertEqual(legs['leg']['entry'],D(100))
        self.assertEqual(legs['leg']['realised'],D(30))
        self.assertEqual(legs['leg']['commission'],D(8))
        self.assertEqual(legs['leg']['funding'],D(-2))
        _apply(legs,dict(row,quantity_before='40',quantity_after='0',entry_after='0',
                         realised_delta='-4',commission_delta='1',funding_delta='0'))
        self.assertEqual(legs['leg']['realised'],D(26))
        self.assertEqual(legs['leg']['qty'],D(0))
        with self.assertRaises(ArithmeticError):_apply(legs,row)

    def test_manifest_ignores_orphan_parts_and_rejects_count_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'scenario_summary').mkdir()
            p=root/'scenario_summary/part-0-0.parquet'
            pq.write_table(pa.Table.from_pylist([summary()]),p)
            pq.write_table(pa.Table.from_pylist([summary('500')]),p.with_name('part-orphan.parquet'))
            manifest=dict(status='complete',tables={'scenario_summary':[dict(path=str(p.relative_to(root)),rows=1,bytes=p.stat().st_size)]})
            (root/'run-manifest.json').write_text(json.dumps(manifest))
            self.assertEqual(Tables(root).count('scenario_summary'),1)
            manifest['tables']['scenario_summary'][0]['rows']=2
            (root/'run-manifest.json').write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):Tables(root).count('scenario_summary')

    def test_actual_partitioned_reports_cross_scenario_admission_without_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);run=root/'expanded';run.mkdir()
            config=dict(CONFIG,windows=[dict(id='w',account='account',cohort='additional')])
            (run/'config.json').write_text(json.dumps(config))
            (run/'segments.json').write_text(json.dumps([dict(window_id='w',account='account',censor_reasons=[])]))
            source=[dict(window_id='w',source_id='source',kind='increase',source_time_ms=59000)]
            for name in ('source_records','source_instructions'):
                pq.write_table(pa.Table.from_pylist(source),run/(name+'.parquet'))
            accepted=summary();accepted.update(equity='9995',cash='9995',commission='5',gross='10000',admissions=1,executions=1)
            rejected=summary('500');rejected['rejections']=1
            economic={'scenario_summary':[accepted,rejected],
                'execution_journal':[instruction(),instruction('500',False)],
                'position_summary':[dict(window_id='w',scenario_id='A_10000',capital='10000',regime='A',
                    account='account',leg_id='leg',fills=1,realised='0',unrealised='0',net_pnl='-5',
                    commission='5',funding='0',qty='100')]}
            manifest=dict(status='complete',tables={})
            for name,rows in economic.items():
                (run/name).mkdir();part=run/name/'part-0-0.parquet'
                pq.write_table(pa.Table.from_pylist(rows),part)
                manifest['tables'][name]=[dict(path=str(part.relative_to(run)),rows=len(rows),bytes=part.stat().st_size)]
            (run/'run-manifest.json').write_text(json.dumps(manifest))
            result=build(root)
            self.assertEqual(result['admission_difference_source_increases'],1)
            self.assertEqual(set(result['example_names']),{'proposed_increase','admission_rejection'})
            examples=json.loads((root/'example-pack/examples.json').read_text())['examples']
            self.assertTrue(examples['proposed_increase']['calculated_from_known']['hard_constraint_pass'])
            self.assertFalse(examples['admission_rejection']['calculated_from_known']['hard_constraint_pass'])
            self.assertIn('Original nine',(root/'REPORT.md').read_text())
            self.assertIn('Six additional',(root/'REPORT.md').read_text())
            self.assertIn('never-filled',(root/'REPORT.md').read_text())


if __name__=='__main__':unittest.main()
