import copy
import sys
import unittest
from pathlib import Path
import tempfile
from unittest import mock
from collections import namedtuple
import json
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot import selection as m


def candidate(account, start=1, year=2021, tier='high', protocol='v1', structure=True):
    return dict(account='0x'+format(account,'040x'),start_ms=start,end_ms=start+m.DAY,
        year=year,activity_tier=tier,protocol_mix=protocol,assets=2 if structure else 1,
        directions=2 if structure else 1,positions=2 if structure else 1,
        increases=3 if structure else 1,reductions=2 if structure else 0,closes=1 if structure else 0)


class SelectionTests(unittest.TestCase):
    def test_original_limits_unchanged_and_expansion_explicit(self):
        x=m.adapter_limits();self.assertEqual((x['accounts'],x['primary_actions_per_window'],x['primary_actions_total']),(8,2000,20000))
        y=m.adapter_limits(m.EXPANDED_LIMITS);self.assertEqual((y['accounts'],y['windows_per_account'],y['primary_actions_per_window'],y['primary_actions_total']),(64,1,5000,100000))

    def test_bad_caps_fail_closed(self):
        for value in [True,0,-1,1.5,'64']:
            with self.assertRaises(ValueError):m.adapter_limits({'accounts':value})
        for field,value in [('accounts',73),('days_per_window',31),('primary_actions_total',120001),('primary_actions_per_window',5001)]:
            with self.assertRaises(ValueError):m.adapter_limits({field:value})
        with self.assertRaises(ValueError):m.adapter_limits({'silent_new_flag':1})

    def test_deterministic_shuffle_invariant_selection(self):
        rows=[candidate(i,year=2021+i%6,protocol='v2' if i%2 else 'v1') for i in range(1,100)]
        a=m.choose(rows,quotas={'high':30});b=m.choose(list(reversed(rows)),quotas={'high':30})
        self.assertEqual(a,b);self.assertEqual(len({r['account'] for r in a}),30)
        self.assertEqual({r['year'] for r in a},set(range(2021,2027)))

    def test_exclude_original_and_one_window_per_new_account(self):
        rows=[candidate(1,start=1),candidate(1,start=2),candidate(2),candidate(3)]
        picked=m.choose(rows,quotas={'high':3},excluded=[candidate(3)['account']])
        self.assertEqual(len(picked),2);self.assertEqual(len({r['account'] for r in picked}),2)

    def test_activity_quotas_and_deterministic_shortfall(self):
        rows=[candidate(i,tier='high') for i in range(1,5)]+[candidate(6,tier='medium')]+[candidate(7,tier='low')]
        result=m.choose(rows,quotas={'high':1,'medium':2,'low':1})
        self.assertEqual(len(result),4);self.assertEqual([r['activity_tier'] for r in result[:3]],['high','medium','low'])
        self.assertEqual(result[-1]['activity_tier'],'high')

    def test_no_economic_fields_affect_rank_or_choice(self):
        rows=[candidate(i) for i in range(1,20)];changed=copy.deepcopy(rows)
        for i,r in enumerate(changed):r.update(pnl=(-1)**i*10**10,fees=10**20,simulated_liquidation=i%2==0)
        a=[x['account'] for x in m.choose(rows,quotas={'high':5})]
        b=[x['account'] for x in m.choose(changed,quotas={'high':5})]
        self.assertEqual(a,b)

    def test_source_structure_precedes_seed_tie_break(self):
        rows=[candidate(1,structure=False),candidate(2,structure=True)]
        self.assertEqual(m.choose(rows,quotas={'high':1})[0]['account'],candidate(2)['account'])

    def test_actual_sql_complete_timestamp_prefix_and_both_protocols(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);root=base/'dataset';root.mkdir();account=candidate(100)['account']
            start=1633046400000
            native=[]
            for i in range(2007):
                native.append(dict(account=account,protocol='v1' if i%2 else 'v2',asset='BTC' if i%2 else 'ETH',
                    is_long=bool(i%2),source_identity=str(i),position_key=str(i%4),market='m',
                    event_name='IncreasePosition' if i%2 else 'increase', timestamp_seconds=start//1000+i//3,
                    size_delta_usd_raw='1',source_size_usd_raw='1',value_versions=1,payload_sha256=str(i)))
            files=[]
            for protocol,table in [('v1','vault_events'),('v2','position_changes')]:
                path=root/(protocol+'.parquet');rs=[r for r in native if r['protocol']==protocol]
                pq.write_table(pa.Table.from_pylist(rs),path)
                files.append(dict(protocol=protocol,table=table,path=path.name,sha256=m.sha(path),rows=len(rs),year='2021',month='10'))
            usage=namedtuple('usage','total used free')(2*1024**4,1024**4,1024**4)
            with mock.patch.object(m.shutil,'disk_usage',return_value=usage):
                result=m.select(root,{'generation':'test','files':files},{'windows':[{'account':candidate(1)['account']}]},base/'out')
            self.assertEqual(result['summary']['selected_accounts'],1)
            w=result['windows'][0]
            self.assertEqual(w['end_ms'],start+666000)
            self.assertEqual(w['primary_actions'],1998)
            self.assertEqual(w['v1_primary']+w['v2_primary'],1998)
            self.assertEqual(w['candidate_protocol_mix'],'both')
            self.assertTrue(w['shortened_contiguous_prefix'])
            rules=json.loads((base/'out/rules.json').read_text())
            self.assertLess(rules['frozen_at_utc'],result['frozen_at_utc'])
            self.assertEqual(result['rules_sha256'],m.sha(base/'out/rules.json'))
            self.assertEqual(result['candidate_sha256'],m.sha(base/'out/candidates.parquet'))


if __name__=='__main__':unittest.main()
