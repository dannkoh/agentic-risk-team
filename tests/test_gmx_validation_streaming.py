"""Economic equivalence across output drains, including rejection and funding."""
from pathlib import Path
import sys
import tempfile
import unittest
import pyarrow.parquet as pq
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.streaming import PartSink
from gmx_pilot.replay import replay_window
from gmx_pilot.sources import normalize
from gmx_pilot.data import serial
from test_gmx_pilot_clock import source,window,market,funding


class StreamingTests(unittest.TestCase):
    def test_buffer_bound_and_all_economic_records_survive_drains(self):
        w=window();raw=[source('open',0,100),source('rejected',100,1100,time=61000,block=2),
            source('partial',1100,550,time=121000,block=3),source('close',550,0,time=181000,block=4),
            source('flat-after-close',0,0,time=241000,block=5)]
        _,instructions,segments,_=normalize(raw,[],[w])
        m=market(funding=[funding('BTC',120005,'.01'),funding('BTC',240000,'-.02')])
        reference=replay_window(w,segments[0],instructions,m,'100','A',dict(initial='.1',maintenance='.005'))
        for batch in (1,3,1000):
            with self.subTest(batch=batch),tempfile.TemporaryDirectory() as tmp:
                sink=PartSink(tmp,0,batch)
                actual=replay_window(w,segments[0],instructions,m,'100','A',dict(initial='.1',maintenance='.005'),sink=sink,capture_predecision=True)
                info=sink.close()
                self.assertLessEqual(info['peak_buffered_rows'],batch)
                for name,key in [('account_snapshots','accounts'),('execution_journal','journal'),('simulated_fills','fills')]:
                    rows=[]
                    for part in info['parts']:
                        if part['table']==name:rows.extend(pq.read_table(Path(tmp)/part['path']).to_pylist())
                    expected=serial(reference[key])
                    # Null columns can vary by Parquet part; project original populated keys.
                    self.assertEqual([{k:r.get(k) for k in e} for r,e in zip(rows,expected)],expected)
                    self.assertEqual(len(rows),len(expected))
                self.assertEqual({k:v for k,v in actual['summary'].items() if k in reference['summary'] and k!='elapsed_seconds'},
                                 {k:v for k,v in reference['summary'].items() if k!='elapsed_seconds'})
                self.assertEqual(actual['summary']['rejections'],1)
                self.assertEqual(actual['positions'],reference['positions'])


if __name__=='__main__':unittest.main()
