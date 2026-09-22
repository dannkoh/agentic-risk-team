import copy
import gzip
import json
from pathlib import Path
import unittest
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
import gmx_local_indexed_rules as m


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = HERE / 'data/gmx_local_indexed_config_control.json'
        cls.response = json.loads(json.loads(path.read_bytes())['body'])
        cls.task = m.tasks(116704839, 116704840, event_names=['SetUint'])[0]

    def test_five_separate_name_queries_no_cursor_or_topic0(self):
        tasks = m.tasks(116000000, 117000000)
        self.assertEqual(len(tasks), 5)
        self.assertEqual(len({t['topic1'] for t in tasks}), 5)
        for task in tasks:
            url = m.query(task)
            self.assertIn('toBlock=116999999', url)
            for forbidden in ('topic0=', 'page=', 'offset=', 'cursor=', 'paging_options='):
                self.assertNotIn(forbidden, url)

    def test_actual_indexed_two_rows_values_and_absent_fields(self):
        rows = m.parse(self.task, self.response)
        self.assertEqual(len(rows), 2)
        for row in rows:
            normalized = m.normalise_row(self.task, row)
            self.assertRegex(normalized['value_raw'], r'^[0-9]+$')
            self.assertIsNone(normalized['indexed_block_hash'])
            self.assertIsNone(normalized['indexed_removed'])
            self.assertFalse(normalized['native_log_order_verified'])
            self.assertFalse(normalized['effective_state_write_verified'])
            self.assertIsNone(normalized['timestamp'])

    def test_retained_bool_and_synthetic_max_uint_remain_exact(self):
        fixture=json.loads(gzip.decompress((HERE.parent / 'scripts/data/gmx_local_config_bool_fixture.json.gz').read_bytes()))
        native=fixture['log'];lo=int(native['blockNumber'],16)
        indexed={k:copy.deepcopy(v) for k,v in native.items() if k not in ('blockHash','removed','blockTimestamp')}
        task=m.tasks(lo,lo+1,event_names=['SetBool'])[0]
        row=m.parse(task,{'status':'1','message':'OK','result':[indexed]})[0]
        normalized=m.normalise_row(task,row)
        self.assertIs(normalized['value_bool'],True)
        self.assertEqual(normalized['value_raw'],'true')
        self.assertEqual(normalized['value_type'],'bool')
        response=copy.deepcopy(self.response)
        value=m.parse(self.task,response)[0]['decoded_event']['items']['value']
        word=format(int(value),'064x')
        self.assertEqual(response['result'][0]['data'].count(word),1)
        response['result'][0]['data']=response['result'][0]['data'].replace(word,'f'*64)
        normalized=m.normalise_row(self.task,m.parse(self.task,response)[0])
        self.assertEqual(normalized['value_raw'],str(2**256-1))
        self.assertIsNone(normalized['value_bool'])

    def test_deterministic_split_preserves_parent_and_partitions_exactly(self):
        task = m.tasks(10, 15, event_names=['SetBool'])[0]; old = copy.deepcopy(task)
        first = m.split_tasks(task); second = m.split_tasks(task)
        self.assertEqual(task, old)
        self.assertEqual(first, second)
        self.assertEqual([(t['from_block'], t['to_block_exclusive']) for t in first], [(10,12),(12,15)])
        self.assertEqual(len({task['id'], *(t['id'] for t in first)}), 3)
        self.assertTrue(all(t['event_name']=='SetBool' for t in first))

    def saturated(self):
        raw = copy.deepcopy(self.response['result'][0])
        raw['topics'][0] = '0x'+'99'*32
        return {'status':'1','message':'OK','result':[{**raw,'logIndex':hex(i)} for i in range(1000)]}

    def test_saturated_range_requires_children_before_exhaustion(self):
        task = m.tasks(116704839, 116704845, event_names=['SetUint'])[0]
        rows = m.parse(task, self.saturated()); result = m.outcome(task, rows)
        self.assertTrue(result['split_required'])
        self.assertEqual(len(result['children']), 2)
        self.assertFalse(result['source_query_exhausted_below_cap'])
        self.assertFalse(result['native_range_complete'])

    def test_saturated_single_block_stays_source_limited(self):
        rows = m.parse(self.task, self.saturated()); result = m.outcome(self.task, rows)
        self.assertEqual(result['status'], 'source_limited')
        self.assertTrue(result['single_block_saturation'])
        self.assertEqual(result['children'], [])
        self.assertFalse(result['source_query_exhausted_below_cap'])

    def test_empty_source_listing_has_no_historical_absence_claim(self):
        rows = m.parse(self.task, {'status':'0','message':'No logs found','result':[]})
        result = m.outcome(self.task, rows)
        self.assertTrue(result['source_reported_empty'])
        self.assertTrue(result['source_query_exhausted_below_cap'])
        self.assertFalse(result['indexer_historical_completeness_verified'])

    def test_unknown_topic0_keeps_raw_without_fake_decode(self):
        response = copy.deepcopy(self.response); response['result'][0]['topics'][0] = '0x'+'99'*32
        row = m.parse(self.task, response)[0]; normalized = m.normalise_row(self.task, row)
        self.assertEqual(normalized['decode_status'], 'unknown_topic0_raw_retained')
        self.assertIsNone(normalized['value_raw'])
        self.assertIsNotNone(normalized['source_raw_json'])

    def test_duplicate_order_scope_and_identity_conflicts_rejected(self):
        for change in ('duplicate','reverse','wrongblock','wrongname','foreignaddress','txindex'):
            response = copy.deepcopy(self.response)
            if change=='duplicate':response['result'][1]=response['result'][0]
            if change=='reverse':response['result'].reverse()
            if change=='wrongblock':response['result'][0]['blockNumber']=hex(116704838)
            if change=='wrongname':response['result'][0]['topics'][1]=m.rules.EVENT_TOPICS['SetInt']
            if change=='foreignaddress':response['result'][0]['address']='0x'+'77'*20
            if change=='txindex':response['result'][1]['transactionIndex']='0x4'
            with self.assertRaises(ValueError,msg=change):m.parse(self.task,response)

    def test_strict_bounds_fingerprint_and_error_shapes(self):
        for lo,hi in [(True,2),(1,1),(2,1),(-1,2),(1.0,3)]:
            with self.assertRaises(ValueError):m.tasks(lo,hi)
        task=copy.deepcopy(self.task);task['from_block']-=1
        with self.assertRaises(ValueError):m.query(task)
        task=copy.deepcopy(self.task);task['planner_version']=True
        with self.assertRaises(ValueError):m.query(task)
        for response in [{'status':'0','message':'NOTOK','result':'rate limit'}, {'status':'1','message':'Index incomplete','result':[]}]:
            self.assertIsNotNone(m.response_validation_error(self.task,None,response))

    def test_more_than_cap_and_null_holes_rejected(self):
        response=self.saturated();response['result'].append(response['result'][0])
        with self.assertRaises(ValueError):m.parse(self.task,response)
        response=copy.deepcopy(self.response);response['result'][0]['topics'][1]=None
        with self.assertRaises(ValueError):m.parse(self.task,response)


if __name__ == '__main__':
    unittest.main()
