import sys
from pathlib import Path
import tempfile
import unittest
from decimal import Decimal

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.execution_verification import numeric_equal, compare_records, verify_file, ordinary_events, verify_historical_receipt
from gmx_pilot.data import sha


class VerificationDriverTests(unittest.TestCase):
    def test_exact_decimal_equivalence_only(self):
        self.assertTrue(numeric_equal('123.4500','123.45'))
        self.assertFalse(numeric_equal('123.45000000000000000000000001','123.45'))
        self.assertFalse(numeric_equal('source1','source2'))

    def test_omitted_rows_and_changed_identity_fail(self):
        self.assertFalse(compare_records([{'source_id':'a'}],[])['pass_'])
        self.assertFalse(compare_records([{'source_id':'a'}],[{'source_id':'b'}])['pass_'])

    def test_every_emitted_field_is_required(self):
        self.assertFalse(compare_records([{'quantity':Decimal('1')}],[{'price':'1'}])['pass_'])
        self.assertTrue(compare_records([{'quantity':Decimal('1')}],[{'quantity':'1.0','annotation':'extra'}])['pass_'])

    def test_hash_failure_is_not_silently_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source';p.write_text('one')
            expected=sha(p);verify_file(p,expected);p.write_text('two')
            with self.assertRaisesRegex(ValueError,'checksum'):
                verify_file(p,expected)

    def test_ordinary_grid_retains_flat_spans_and_exclusive_stop(self):
        class MarketFixture:
            funding=[]
            def opens(self,t): return {'BTC':'100','ETH':'10'}
        e=ordinary_events({'start_ms':0},{'effective_end_ms':180000},[],MarketFixture())
        self.assertEqual([x['time_ms'] for x in e],[0,60000,120000])

    def test_funding_uses_completed_quote_source_order_retained(self):
        class MarketFixture:
            funding=[{'time_ms':60000,'asset':'ETH','rate':'.001','source_id':'fund'}]
            def opens(self,t): return {'BTC':'100','ETH':'10'}
            def completed(self,a,t): return {'close':'9'}
        instructions=[dict(fill_eligible=True,decision_time_ms=60000,source_sequence=2),
                      dict(fill_eligible=True,decision_time_ms=60000,source_sequence=1),
                      dict(fill_eligible=False,decision_time_ms=60000,source_sequence=0)]
        e=ordinary_events({'start_ms':0},{'effective_end_ms':120000},instructions,MarketFixture())
        fund=next(x for x in e if x['kind']=='funding')
        self.assertEqual(fund['events'][0]['valuation_price'],'9')
        self.assertEqual(sorted(x['source_sequence'] for x in e if x['kind']=='source'),[1,2])

    def test_independent_receipt_check_rejects_broken_account_identity(self):
        case={'id':'source_closes_while_pending'}
        request=dict(observation_time_ms=100,submission_time_ms=200,decision_tool_elapsed_ms=100,additional_execution_delay_ms=0)
        account=dict(cash='10000',equity='10000',realised='0',funding='0',commission='0',unrealised='0',gross='0',initial_margin='0',maintenance_margin='0')
        receipt=dict(effective_submission_time_ms=200,status='rejected',error_code='position_closed_while_pending',
                     filled_quantity='0',remaining_position={'qty':'0'},account_state=account)
        self.assertTrue(all(verify_historical_receipt(case,request,{},receipt,{},[]).values()))
        account['cash']='10001'
        with self.assertRaisesRegex(AssertionError,'independent checks'):
            verify_historical_receipt(case,request,{},receipt,{},[])


if __name__=='__main__':unittest.main()
