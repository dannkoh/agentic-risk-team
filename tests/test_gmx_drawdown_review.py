import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.drawdown_review import PathMetrics, analyze_path, load_saved_path, summarize, D


def point(i,t,e,gross='100',**extra):
    return dict(observation_index=i,time_ms=t,equity=str(e),gross=str(gross),
                observation_kind='snapshot',event_sequence=None,valuation_time_ms=t,**extra)


def summary(final='1000',**kw):
    row=dict(window_id='test',account='0xabc',scenario_id='A_1000',capital='1000',regime='A',
             censored=False,start_ms=0,end_ms=180001,equity=final,cash=final,unrealised='0',gross='100',
             peak_gross='100',forced_exits=0,exhausted=False,admissions=1,rejections=0,commission='0',
             funding='0',starting_convention='simulated_flat_reset',end_valuation_time_ms=180000)
    row.update(kw);return row


class DrawdownTests(unittest.TestCase):
    def calc(self,points,**s):
        return analyze_path(points,summary(points[-1]['equity'],**s))[0]

    def test_running_peak_not_global_peak_or_start(self):
        rows=self.calc([point(0,0,1000),point(1,60000,800),point(2,120000,2000),point(3,180000,1700)])
        self.assertEqual(D(rows[0]['max_drawdown_fraction']),D('.2'))
        self.assertEqual(rows[0]['max_drawdown_preceding_peak'],'1000')
        self.assertFalse(rows[2]['strict_breach'])

    def test_peak_and_loss_persist_after_closure(self):
        rows=self.calc([point(0,0,1000),point(1,60000,1200),point(2,120000,1000,gross='0'),point(3,180000,1000,gross='0')],gross='0')
        self.assertTrue(rows[0]['strict_breach']);self.assertTrue(rows[0]['ended_beyond'])
        self.assertEqual(rows[0]['observed_beyond_ms'],60000)

    def test_exact_boundary_is_exhausted_not_strict(self):
        rows=self.calc([point(0,0,1000),point(1,60000,900)])
        self.assertFalse(rows[0]['strict_breach']);self.assertEqual(rows[0]['exact_boundary_observations'],1)
        rows=self.calc([point(0,0,1000),point(1,60000,'899.99999999999999999999999999999')])
        self.assertTrue(rows[0]['strict_breach'])

    def test_negative_equity_above_100_percent(self):
        rows=self.calc([point(0,0,1000),point(1,60000,-200)],exhausted=True)
        self.assertEqual(D(rows[0]['max_drawdown_fraction']),D('1.2'))
        self.assertTrue(all(r['strict_breach'] for r in rows))

    def test_left_hold_same_time_and_return_are_distinct_from_peak_recovery(self):
        rows=self.calc([point(0,0,1000),point(1,60000,800),point(2,60000,850),point(3,120000,950),point(4,180000,900)])
        r=rows[0];self.assertEqual(r['observed_beyond_ms'],60000)
        self.assertTrue(r['returned_within_allowance']);self.assertFalse(r['recovered_first_breach_peak'])
        self.assertFalse(r['ended_beyond']);self.assertEqual(r['breach_periods'],1)

    def test_gap_not_bridged_but_known_flat_interval_is(self):
        rows=self.calc([point(0,0,800),point(1,180000,800)])
        self.assertEqual(rows[0]['unresolved_gap_ms'],180000);self.assertEqual(rows[0]['observed_beyond_ms'],0)
        rows=self.calc([point(0,0,800,gross=0),point(1,180000,800,gross=0)],peak_gross='0',gross='0')
        self.assertEqual(rows[0]['observed_beyond_ms'],180000)

    def test_atomic_funding_substate_sensitivity_preserves_primary(self):
        points=[point(0,0,1000),point(1,60000,1200,atomic_funding_intermediate=True),point(2,60000,1000),point(3,120000,1000)]
        rows=self.calc(points)
        self.assertTrue(rows[0]['strict_breach']);self.assertFalse(rows[0]['stable_atomic_strict_breach'])
        self.assertEqual(D(rows[0]['stable_atomic_max_drawdown_fraction']),0)

    def test_file_boundary_and_native_same_time_prepost(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);parts={}
            def write(table,batch,rows):
                target=root/table/f'part-00000-{batch:05}.parquet';target.parent.mkdir(exist_ok=True)
                pq.write_table(pa.Table.from_pylist(rows),target)
                parts.setdefault(table,[]).append(dict(path=str(target.relative_to(root)),rows=len(rows),bytes=target.stat().st_size,sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
            ident=dict(window_id='test',scenario_id='A_1000')
            write('account_snapshots',0,[dict(ident,time_ms=0,equity='1000',gross='0',observation=None),dict(ident,time_ms=60000,equity='1100',gross='100',observation=None)])
            write('account_snapshots',1,[dict(ident,time_ms=120000,equity='890',gross='100',observation=None),dict(ident,time_ms=180000,equity='890',gross='100',observation='segment_end')])
            write('execution_journal',0,[dict(ident,time_ms=120000,event_sequence=0,event_type='instruction',source_id='z',equity='890',gross='100',valuation_time_ms=120000,pre_decision_json=json.dumps(dict(account=dict(equity='1200',gross='100'),valuation_time_ms=120000)))])
            job=dict(parts=parts,summary=summary('890',end_valuation_time_ms=120000))
            path=load_saved_path(root,job)
            same=[p for p in path if p['time_ms']==120000]
            self.assertEqual([p['observation_kind'] for p in same],['journal_pre','journal_post','snapshot'])
            self.assertEqual(path[-1]['valuation_time_ms'],120000)
            r=analyze_path(path,job['summary'])[0][0]
            self.assertEqual(r['max_drawdown_preceding_peak'],'1200')
            self.assertEqual(D(r['max_drawdown_fraction']),D(310)/1200)
            target=root/parts['account_snapshots'][0]['path'];target.write_bytes(target.read_bytes()+b'x')
            with self.assertRaises(ValueError):load_saved_path(root,job)

    def test_summary_denominators_include_zero_exposure(self):
        a=self.calc([point(0,0,1000,gross=0),point(1,60000,1000,gross=0)],peak_gross='0',gross='0')
        b=self.calc([point(0,0,1000),point(1,60000,700)],window_id='other',account='0xdef')
        rows=summarize(a+b)
        row=next(r for r in rows if r['scope']=='uncensored_all' and r['allowance']=='0.10')
        self.assertEqual(row['related_runs'],2);self.assertEqual(row['no_exposure_runs'],1)
        self.assertEqual(D(row['strict_breach_proportion']),D('.5'))


if __name__=='__main__':unittest.main()
