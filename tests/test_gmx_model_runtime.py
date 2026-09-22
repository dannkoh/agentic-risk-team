"""Injected provider transport only. These tests make no model or network calls."""
from copy import deepcopy
from decimal import Decimal, localcontext
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.evidence import EvidenceStore
from gmx_pilot.model_runtime import OpenAIModel,ModelUnavailable


def config(**changes):
    return dict(dict(authorised=True,model='injected-fixture',budget_usd='1',max_requests=5,
        max_output_tokens=1000,input_token_bound=100000,model_context_limit=100000,
        input_usd_per_million='2',output_usd_per_million='10',pricing_reference='deterministic fixture prices'),**changes)


def response(**changes):
    return dict(dict(id='fixture-response',status='completed',output=[dict(type='message',content=[dict(type='output_text',text='Fixture output; no requested trading decision.')])],
                     usage=dict(input_tokens=100,output_tokens=10)),**changes)


class ModelRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.path=Path(self.directory.name)/'evidence.sqlite'
        self.store=EvidenceStore(self.path)
        self.calls=[]

    def tearDown(self):
        self.store.close();self.directory.cleanup()

    def transport(self,payload):
        self.calls.append(deepcopy(payload))
        return response()

    def model(self,**kwargs):
        return OpenAIModel(self.store,config(**kwargs),transport=self.transport)

    def call(self,model,identity='call',messages=None):
        return model.respond(identity,messages or [{'role':'user','content':'Inspect current state.'}],[],'Fixture mandate')

    def test_explicit_authorisation_prices_context_budget_and_integer_bounds_required(self):
        for change in ({'authorised':False},{'authorised':'yes'},{'model_context_limit':None},
                       {'input_token_bound':99999},{'budget_usd':'NaN'},{'input_usd_per_million':'Infinity'},
                       {'output_usd_per_million':'-1'},{'max_requests':True},{'pricing_reference':''},
                       {'max_output_tokens':100001},{'request_timeout_seconds':0}):
            with self.subTest(change=change),self.assertRaises(ModelUnavailable):self.model(**change)
        self.assertEqual(self.calls,[])

    def test_missing_api_key_is_not_silently_replaced_or_called(self):
        with patch.dict('os.environ',{},clear=True),self.assertRaisesRegex(ModelUnavailable,'OPENAI_API_KEY'):
            OpenAIModel(self.store,config())

    def test_successful_charge_timing_and_identical_cached_retry_survive_restart(self):
        model=self.model(max_requests=1)
        with patch('gmx_pilot.model_runtime.time.monotonic_ns',side_effect=[1000000,5000000]):
            result=self.call(model)
        self.assertEqual(result['elapsed_ms'],4)
        self.assertEqual(Decimal(result['usage_cost_usd']),Decimal('.0003'))
        self.assertFalse(result['cached_response'])
        self.store.close();self.store=EvidenceStore(self.path)
        model=self.model(max_requests=1)
        cached=self.call(model)
        self.assertTrue(cached['cached_response'])
        self.assertEqual(cached['elapsed_ms'],4)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(model.usage()['requests'],1)
        self.assertEqual(model.usage()['unresolved_reserved_usd'],'0')

    def test_cached_call_identifier_cannot_be_reused_for_changed_request(self):
        model=self.model();self.call(model)
        with self.assertRaisesRegex(ModelUnavailable,'conflicts'):
            self.call(model,messages=[{'role':'user','content':'Different observation'}])
        self.assertEqual(len(self.calls),1)

    def test_reservation_hard_dollar_and_request_limits_precede_transport(self):
        model=self.model(budget_usd='.209999')
        with self.assertRaisesRegex(ModelUnavailable,'budget'):self.call(model)
        self.assertEqual(model.usage()['requests'],0)
        self.assertEqual(self.calls,[])
        model=self.model(budget_usd='1',max_requests=1)
        self.call(model)
        with self.assertRaisesRegex(ModelUnavailable,'budget'):self.call(model,'second')
        self.assertEqual(len(self.calls),1)

    def test_exact_bound_is_chargeable_and_reservation_arithmetic_ignores_global_precision(self):
        def exact(payload):
            self.calls.append(payload)
            return response(usage={'input_tokens':100000,'output_tokens':1000})
        model=OpenAIModel(self.store,config(budget_usd='.21'),transport=exact)
        with localcontext() as context:
            context.prec=3
            result=self.call(model)
        self.assertEqual(Decimal(result['usage_cost_usd']),Decimal('.21'))
        self.assertEqual(Decimal(model.usage()['charged_usd']),Decimal('.21'))

    def test_incomplete_failed_and_missing_provider_status_do_not_become_decisions(self):
        for index,status in enumerate(('incomplete','failed','in_progress',None)):
            with self.subTest(status=status):
                model=OpenAIModel(self.store,config(),transport=lambda payload,s=status:
                    response(status=s,incomplete_details={'reason':'output limit'}))
                with self.assertRaisesRegex(ModelUnavailable,'did not complete'):
                    self.call(model,f'bad-{index}')
                row=self.store.connection.execute('SELECT status,actual_usd,response_json FROM model_calls WHERE call_id=?',(f'bad-{index}',)).fetchone()
                self.assertEqual(row[0],'provider_failed')
                self.assertEqual(Decimal(row[1]),Decimal('.0003'))
                self.assertEqual(json.loads(row[2])['status'],status)

    def test_provider_error_field_and_invalid_output_structure_fail_explicitly(self):
        for index,changes in enumerate(({'error':{'code':'server_error'}},{'output':None},{'output':[]})):
            model=OpenAIModel(self.store,config(),transport=lambda payload,c=changes:response(**c))
            with self.subTest(changes=changes),self.assertRaises(ModelUnavailable):
                self.call(model,f'bad-{index}')

    def test_unknown_usage_reserves_full_spend_and_blocks_duplicate_retry(self):
        calls=[]
        def no_usage(payload):
            calls.append(payload);return response(usage=None)
        model=OpenAIModel(self.store,config(budget_usd='.3'),transport=no_usage)
        with self.assertRaisesRegex(ModelUnavailable,'no usage'):self.call(model)
        self.assertEqual(Decimal(model.usage()['unresolved_reserved_usd']),Decimal('.21'))
        with self.assertRaisesRegex(ModelUnavailable,'no automatic paid retry'):self.call(model)
        with self.assertRaisesRegex(ModelUnavailable,'budget'):self.call(model,'different')
        self.assertEqual(len(calls),1)

    def test_provider_usage_violation_persists_actual_charge_and_hard_stop_after_restart(self):
        model=OpenAIModel(self.store,config(),transport=lambda payload:
                          response(usage={'input_tokens':100001,'output_tokens':10}))
        with self.assertRaisesRegex(ModelUnavailable,'exceeded'):self.call(model)
        self.assertTrue(model.usage()['blocked_for_reconciliation'])
        self.assertEqual(Decimal(model.usage()['charged_usd']),Decimal('.200102'))
        self.store.close();self.store=EvidenceStore(self.path)
        model=self.model()
        with self.assertRaisesRegex(ModelUnavailable,'reconciliation'):self.call(model,'another')
        self.assertEqual(self.calls,[])

    def test_usage_fields_require_nonnegative_integers(self):
        for index,usage in enumerate(({'input_tokens':True,'output_tokens':1},
                                     {'input_tokens':2,'output_tokens':-1},
                                     {'input_tokens':'2','output_tokens':1},{})):
            model=OpenAIModel(self.store,config(),transport=lambda payload,u=usage:response(usage=u))
            with self.subTest(usage=usage),self.assertRaisesRegex(ModelUnavailable,'Invalid provider usage'):
                self.call(model,f'bad-{index}')
        self.assertEqual(Decimal(model.usage()['unresolved_reserved_usd']),Decimal('.84'))

    def test_process_interrupt_preserves_inflight_reservation_for_restart(self):
        def interrupted(payload):raise KeyboardInterrupt('simulated process interruption')
        model=OpenAIModel(self.store,config(),transport=interrupted)
        with self.assertRaises(KeyboardInterrupt):self.call(model)
        self.store.close();self.store=EvidenceStore(self.path)
        model=self.model()
        with self.assertRaisesRegex(ModelUnavailable,'inflight'):self.call(model)
        self.assertEqual(Decimal(model.usage()['unresolved_reserved_usd']),Decimal('.21'))
        self.assertEqual(self.calls,[])

    def test_http_completion_error_is_durable_uncertain_failure_not_a_hold(self):
        def http_error(payload):
            raise HTTPError('https://fixture.invalid',503,'Service unavailable',{},io.BytesIO(b'failure'))
        model=OpenAIModel(self.store,config(),transport=http_error)
        with self.assertRaisesRegex(ModelUnavailable,'503'):self.call(model)
        row=self.store.connection.execute('SELECT status,error,response_json FROM model_calls').fetchone()
        self.assertEqual(row[0],'uncertain')
        self.assertIn('HTTPError',row[1])
        self.assertIsNone(row[2])

    def test_oversized_input_is_rejected_without_truncation_or_reservation(self):
        model=self.model()
        with self.assertRaisesRegex(ModelUnavailable,'input bound'):
            self.call(model,messages=[{'role':'user','content':'a'*100000}])
        self.assertEqual(self.calls,[])
        self.assertEqual(model.usage()['requests'],0)

    def test_paid_call_cannot_hide_its_reservation_in_rollbackable_outer_transaction(self):
        model=self.model()
        with self.store.transaction(),self.assertRaisesRegex(ModelUnavailable,'reservation must commit'):
            self.call(model)
        self.assertEqual(self.calls,[])
        self.assertEqual(model.usage()['requests'],0)


if __name__=='__main__':unittest.main()
