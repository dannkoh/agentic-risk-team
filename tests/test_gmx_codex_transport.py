"""Offline auth/SSE/ledger checks. No real credentials, refreshes or model calls."""
import base64
from copy import deepcopy
from decimal import Decimal
from email.message import Message
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from gmx_pilot.codex_auth import (CodexAuthStore, CodexSubscriptionAuthError,
    CodexSubscriptionCredentials, NoRedirects, CODEX_RESPONSES_URL, CODEX_OAUTH_TOKEN_URL)
from gmx_pilot.codex_transport import (CodexSubscriptionTransport, CodexTransportError,
    prepare_codex_payload, response_from_sse, response_from_json)
from gmx_pilot.evidence import EvidenceStore
from gmx_pilot.model_runtime import OpenAIModel, ModelUnavailable


def jwt(**claims):
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    return 'fixture.'+payload+'.not-a-real-token'


def terminal(**changes):
    return dict(dict(id='fixture-response', status='completed',
        output=[{'type':'function_call','call_id':'fixture-tool','name':'current_state','arguments':'{}'}],
        usage={'input_tokens':100,'output_tokens':10,'total_tokens':110}), **changes)


def sse(*events):
    return (': heartbeat\r\n\r\n'+''.join('event: response\r\ndata: '+json.dumps(event)+'\r\n\r\n' for event in events)).encode()


class Response(io.BytesIO):
    def __init__(self, data, content_type='text/event-stream'):
        super().__init__(data)
        self.status = 200
        self.headers = Message()
        self.headers['Content-Type'] = content_type


class Opener:
    def __init__(self, response):
        self.response, self.calls = response, []
    def open(self, request, timeout):
        self.calls.append((request,timeout))
        if isinstance(self.response, BaseException):
            raise self.response
        return self.response(request) if callable(self.response) else self.response


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.home = Path(self.directory.name)
        self.path = self.home/'auth.json'
        self.payload = {'auth_mode':'chatgpt','tokens':{'access_token':jwt(exp=4000000000),
            'account_id':'fixture-private-account','refresh_token':'fixture-private-refresh',
            'id_token':jwt(**{'https://api.openai.com/auth':{'chatgpt_account_is_fedramp':True}})}}
        self.path.write_text(json.dumps(self.payload))
    def tearDown(self):
        self.directory.cleanup()
    def store(self, response=None):
        return CodexAuthStore(self.home,opener=Opener(response))
    def test_construction_does_not_read_write_or_refresh_credentials(self):
        self.path.unlink()
        store = self.store()
        self.assertEqual(list(self.home.iterdir()), [])
        with self.assertRaises(CodexSubscriptionAuthError): store.credentials()
        self.assertEqual(store._opener.calls, [])
    def test_unexpired_credentials_are_redacted_and_read_without_writes(self):
        original = self.path.read_bytes()
        store = self.store()
        result = store.credentials()
        self.assertEqual(result.access_token,self.payload['tokens']['access_token'])
        self.assertTrue(result.fedramp)
        self.assertNotIn('fixture',repr(result))
        self.assertEqual(store._opener.calls,[])
        self.assertEqual(self.path.read_bytes(),original)
        self.assertFalse(store.lock_path.exists())
    def test_non_chatgpt_invalid_types_and_invalid_jwt_fail_without_secret_diagnostic(self):
        variants = [{'auth_mode':'api_key'}, {'auth_mode':'chatgpt','tokens':{}},
                    dict(self.payload,tokens=dict(self.payload['tokens'],id_token=True)),
                    dict(self.payload,tokens=dict(self.payload['tokens'],access_token='fixture-secret'))]
        for item in variants:
            self.path.write_text(json.dumps(item))
            with self.subTest(item_keys=list(item)),self.assertRaises(CodexSubscriptionAuthError) as error:
                self.store().credentials()
            self.assertNotIn('fixture-secret',str(error.exception))
    def expired(self):
        self.payload['tokens']['access_token']=jwt(exp=1)
        self.path.write_text(json.dumps(self.payload))
    def test_refresh_requires_new_token_in_response_and_preserves_original_on_missing_token(self):
        self.expired(); original=self.path.read_bytes()
        store=self.store(Response(b'{"refresh_token":"new-refresh-only"}','application/json'))
        with self.assertRaisesRegex(CodexSubscriptionAuthError,'new access token'):store.credentials()
        self.assertEqual(self.path.read_bytes(),original)
        self.assertEqual(len(store._opener.calls),1)
    def test_successful_refresh_preserves_unrelated_data_and_writes_private_atomic_file(self):
        self.expired()
        self.payload['unrelated']={'preserve':True};self.path.write_text(json.dumps(self.payload))
        new_access=jwt(exp=4100000000)
        store=self.store(Response(json.dumps({'access_token':new_access,'refresh_token':'new-refresh'}).encode(),'application/json'))
        result=store.credentials();stored=json.loads(self.path.read_text())
        self.assertEqual(result.access_token,new_access)
        self.assertEqual(stored['unrelated'],{'preserve':True})
        self.assertEqual(stored['tokens']['refresh_token'],'new-refresh')
        self.assertIn('last_refresh',stored)
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        request,timeout=store._opener.calls[0]
        self.assertEqual(request.full_url,CODEX_OAUTH_TOKEN_URL)
        self.assertEqual(timeout,30)
        self.assertEqual(json.loads(request.data)['grant_type'],'refresh_token')
    def test_refresh_does_not_overwrite_a_concurrent_app_authentication_change(self):
        self.expired(); replacement={'new_app_auth':'preserve'}
        def changed(request):
            self.path.write_text(json.dumps(replacement))
            return Response(json.dumps({'access_token':jwt(exp=4100000000)}).encode(),'application/json')
        with self.assertRaisesRegex(CodexSubscriptionAuthError,'changed during refresh'):
            self.store(changed).credentials()
        self.assertEqual(json.loads(self.path.read_text()),replacement)
    def test_refresh_http_and_lost_responses_are_not_retried_or_logged(self):
        self.expired();original=self.path.read_bytes()
        for failure in (HTTPError(CODEX_OAUTH_TOKEN_URL,401,'fixture-secret',{},io.BytesIO(b'fixture-private-refresh')),
                        URLError('fixture-secret')):
            store=self.store(failure)
            with self.assertRaises(CodexSubscriptionAuthError) as error:store.credentials()
            self.assertNotIn('fixture-secret',str(error.exception))
            self.assertEqual(len(store._opener.calls),1)
            self.assertEqual(self.path.read_bytes(),original)
    def test_refresh_rejects_expired_replacement_and_invalid_expiration(self):
        self.expired();original=self.path.read_bytes()
        with self.assertRaisesRegex(CodexSubscriptionAuthError,'already-expiring'):
            self.store(Response(json.dumps({'access_token':jwt(exp=1)}).encode(),'application/json')).credentials()
        self.assertEqual(self.path.read_bytes(),original)
        self.payload['tokens']['access_token']=jwt(exp='not-a-number');self.path.write_text(json.dumps(self.payload))
        with self.assertRaisesRegex(CodexSubscriptionAuthError,'expiration'):self.store().credentials()
    def test_authenticated_redirects_are_never_followed(self):
        self.assertIsNone(NoRedirects().redirect_request(None,None,307,'',{},'https://untrusted.invalid'))


class StreamTests(unittest.TestCase):
    def test_terminal_full_response_retains_tools_reasoning_and_usage(self):
        result=terminal(output=[{'type':'reasoning','encrypted_content':'opaque-fixture'},*terminal()['output']])
        self.assertEqual(response_from_sse(io.BytesIO(sse({'type':'response.completed','response':result}))),result)
    def test_codex_terminal_without_output_uses_completed_items_in_native_order(self):
        reasoning={'type':'reasoning','encrypted_content':'opaque-fixture'}
        tool=terminal()['output'][0]
        result=response_from_sse(io.BytesIO(sse(
            {'type':'response.output_item.done','output_index':1,'item':tool},
            {'type':'response.output_item.done','output_index':0,'item':reasoning},
            {'type':'response.completed','response':{'id':'fixture','usage':terminal()['usage']}})))
        self.assertEqual(result['output'],[reasoning,tool]);self.assertEqual(result['status'],'completed')
    def test_partial_deltas_eof_done_invalid_events_and_output_conflicts_never_become_decisions(self):
        streams=[sse({'type':'response.output_text.delta','delta':'untrusted partial'}),
                 b'data: [DONE]\n\n',b'data: not JSON\n\n',b'data: []\n\n',b'data: \xff\n\n',
                 sse({'type':'error','message':'private-body'}),
                 sse({'type':'response.output_item.done','output_index':2,'item':terminal()['output'][0]},
                     {'type':'response.completed','response':terminal()}),
                 sse({'type':'response.output_item.done','output_index':0,'item':{'type':'message'}},
                     {'type':'response.completed','response':terminal()}),
                 sse({'type':'response.failed','response':terminal()})]
        for value in streams:
            with self.subTest(bytes=len(value)),self.assertRaises(CodexTransportError):response_from_sse(io.BytesIO(value))
    def test_failed_or_incomplete_terminal_objects_remain_failures_with_recorded_usage(self):
        for status in ('failed','incomplete'):
            value=terminal(status=status)
            self.assertEqual(response_from_sse(io.BytesIO(sse({'type':'response.'+status,'response':value}))),value)
    def test_multiline_data_and_last_event_without_blank_line_are_parsed(self):
        event=json.dumps({'type':'response.completed','response':terminal()},indent=2)
        data='\n'.join('data: '+line for line in event.splitlines())
        self.assertEqual(response_from_sse(io.BytesIO(data.encode())),terminal())
    def test_subscription_payload_normalizes_messages_without_modifying_history_or_tools(self):
        original={'input':[{'role':'user','content':'observation'},terminal()['output'][0]],'tools':[]}
        before=deepcopy(original);result=prepare_codex_payload(original)
        self.assertEqual(original,before)
        self.assertEqual(result['input'][0]['content'],[{'type':'input_text','text':'observation'}])
        self.assertTrue(result['stream']);self.assertFalse(result['store'])
        self.assertEqual(result['tool_choice'],'auto')
        with self.assertRaises(ValueError):prepare_codex_payload({'max_output_tokens':1})
    def test_transport_authenticates_directly_with_sse_no_api_fallback_or_retry(self):
        class Auth:
            calls=0
            def credentials(self):
                self.calls+=1
                return CodexSubscriptionCredentials('fixture-bearer','fixture-account',True)
        auth=Auth();opener=Opener(Response(sse({'type':'response.completed','response':terminal()})))
        transport=CodexSubscriptionTransport(auth_store=auth,opener=opener,request_timeout_seconds=42)
        self.assertEqual(transport({'input':[]}),terminal())
        request,timeout=opener.calls[0]
        headers={key.lower():value for key,value in request.header_items()}
        self.assertEqual(request.full_url,CODEX_RESPONSES_URL);self.assertEqual(timeout,42)
        self.assertEqual(headers['authorization'],'Bearer fixture-bearer')
        self.assertEqual(headers['chatgpt-account-id'],'fixture-account')
        self.assertEqual(headers['x-openai-fedramp'],'true')
        self.assertEqual(auth.calls,1)
        opener.response=HTTPError(CODEX_RESPONSES_URL,429,'fixture-bearer',{},io.BytesIO(b'fixture-account'))
        with self.assertRaises(CodexTransportError) as error:transport({'input':[]})
        self.assertIn('429',str(error.exception));self.assertNotIn('fixture',str(error.exception))
        self.assertEqual(len(opener.calls),2)
    def test_unexpected_json_response_is_not_misread_as_successful_stream(self):
        class Auth:
            def credentials(self):return CodexSubscriptionCredentials('fixture','fixture')
        transport=CodexSubscriptionTransport(auth_store=Auth(),opener=Opener(Response(b'{}','application/json')))
        with self.assertRaisesRegex(CodexTransportError,'not a terminal Responses object') as error:
            transport({'input':[]})
        self.assertIn('HTTP 200, content-type application/json',str(error.exception))
    def test_terminal_json_retains_tool_output_reasoning_and_usage(self):
        class Auth:
            def credentials(self):return CodexSubscriptionCredentials('fixture-token','fixture-account')
        value=terminal(object='response',output=[{'type':'reasoning','encrypted_content':'opaque-fixture'},
                                                *terminal()['output']])
        opener=Opener(Response(json.dumps(value).encode(),'application/json; charset=utf-8'))
        transport=CodexSubscriptionTransport(auth_store=Auth(),opener=opener)
        self.assertEqual(transport({'input':[]}),value)
        self.assertEqual(len(opener.calls),1)
    def test_plain_text_mime_accepts_only_complete_sse_with_usage(self):
        class Auth:
            def credentials(self):return CodexSubscriptionCredentials('private-token','private-account')
        value=terminal()
        good=sse({'type':'response.output_item.done','output_index':0,'item':value['output'][0]},
                 {'type':'response.completed','response':{'id':value['id'],'usage':value['usage']}})
        opener=Opener(Response(good,'text/plain; charset=utf-8'))
        transport=CodexSubscriptionTransport(auth_store=Auth(),opener=opener)
        self.assertEqual(transport({'input':[]}),value)
        for body in (b'private-token plain text',b'<html>private-account</html>',json.dumps(value).encode(),
                     sse({'type':'response.output_text.delta','delta':'private-token'}),
                     sse({'type':'response.completed','response':terminal(usage=None)})):
            opener.response=Response(body,'text/plain')
            with self.assertRaises(CodexTransportError) as error:
                transport({'input':[]})
            self.assertIn('HTTP 200, content-type text/plain',str(error.exception))
            self.assertNotIn('private-token',str(error.exception))
            self.assertNotIn('private-account',str(error.exception))
        self.assertEqual(len(opener.calls),6)
    def test_json_error_partial_invalid_usage_and_malformed_outputs_stay_failures(self):
        values=[{},[],{'error':{'message':'private-fixture'}},terminal(status='in_progress'),
                terminal(id=''),terminal(object='not-response'),terminal(output=[]),
                terminal(output=['private-fixture']),terminal(output=[{}]),
                terminal(usage={'input_tokens':True,'output_tokens':1}),terminal(usage=None)]
        for value in values:
            with self.subTest(value_type=type(value).__name__),self.assertRaises(CodexTransportError) as error:
                response_from_json(io.BytesIO(json.dumps(value).encode()))
            self.assertNotIn('private-fixture',str(error.exception))
        for value in (b'{"private-fixture":',b'\xff'):
            with self.assertRaisesRegex(CodexTransportError,'not valid JSON'):
                response_from_json(io.BytesIO(value))
    def test_json_failed_and_incomplete_keep_known_usage_without_becoming_completed(self):
        for status in ('failed','incomplete'):
            value=terminal(status=status,output=[],error={'code':'fixture_failure'})
            self.assertEqual(response_from_json(io.BytesIO(json.dumps(value).encode())),value)
    def test_non_response_content_diagnostics_do_not_include_body_or_arbitrary_headers(self):
        class Auth:
            def credentials(self):return CodexSubscriptionCredentials('private-token','private-account')
        for content_type,label in (('text/html; private-token=secret','text/html'),
                                   ('application/private-token','unrecognised')):
            opener=Opener(Response(b'<html>private-token private-account</html>',content_type))
            with self.subTest(content_type=content_type),self.assertRaises(CodexTransportError) as error:
                CodexSubscriptionTransport(auth_store=Auth(),opener=opener)({'input':[]})
            self.assertIn('HTTP 200, content-type '+label,str(error.exception))
            self.assertNotIn('private-token',str(error.exception))
            self.assertNotIn('private-account',str(error.exception))
            self.assertEqual(len(opener.calls),1)


class SubscriptionLedgerTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.path=Path(self.directory.name)/'evidence.sqlite'
        self.store=EvidenceStore(self.path);self.calls=[]
    def tearDown(self):self.store.close();self.directory.cleanup()
    def config(self,**changes):
        return dict(dict(auth_mode='codex_subscription',authorised=True,model='fixture-model',
                         max_requests=3,max_total_tokens=300000,model_context_limit=100000),**changes)
    def transport(self,payload):self.calls.append(deepcopy(payload));return terminal()
    def model(self,**changes):return OpenAIModel(self.store,self.config(**changes),transport=self.transport)
    def call(self,model,call_id='call'):
        return model.respond(call_id,[{'role':'user','content':'Fixture observation'}],[],'Fixture mandate')
    def test_authorisation_and_integer_budgets_precede_any_transport(self):
        for change in ({'authorised':False},{'max_requests':None},{'max_total_tokens':True},
                       {'model_context_limit':0},{'max_output_tokens':1000},{'auth_mode':'unknown'}):
            with self.subTest(change=change),self.assertRaises(ModelUnavailable):self.model(**change)
        self.assertEqual(self.calls,[])
    def test_no_api_key_or_authentication_access_required_at_construction(self):
        with patch.dict('os.environ',{},clear=True),patch.object(CodexAuthStore,'credentials',side_effect=AssertionError('must not read')):
            model=OpenAIModel(self.store,self.config())
        self.assertEqual(model.usage()['requests'],0)
    def test_usage_is_tokens_and_requests_with_null_dollars_and_cached_restart(self):
        model=self.model(max_requests=1);result=self.call(model)
        self.assertIsNone(result['usage_cost_usd'])
        self.assertNotIn('max_output_tokens',self.calls[0]);self.assertTrue(self.calls[0]['stream'])
        usage=model.usage();self.assertEqual(usage['total_tokens'],110)
        self.assertIsNone(usage['charged_usd']);self.assertEqual(usage['unresolved_reserved_tokens'],0)
        row=self.store.connection.execute('SELECT reserved_usd,actual_usd,reserved_tokens,auth_mode FROM model_calls').fetchone()
        self.assertEqual(tuple(row),(None,None,100000,'codex_subscription'))
        self.store.close();self.store=EvidenceStore(self.path)
        self.assertTrue(self.call(self.model(max_requests=1))['cached_response']);self.assertEqual(len(self.calls),1)
        with self.assertRaisesRegex(ModelUnavailable,'budget'):self.call(self.model(max_requests=1),'second')
    def test_insufficient_whole_context_reservation_prevents_request(self):
        with self.assertRaisesRegex(ModelUnavailable,'budget'):self.call(self.model(max_total_tokens=99999))
        self.assertEqual(self.calls,[])
        self.call(self.model(max_total_tokens=100000))
        with self.assertRaisesRegex(ModelUnavailable,'budget'):self.call(self.model(max_total_tokens=100000),'second')
    def test_lost_stream_reserves_full_tokens_and_duplicate_submission_stops(self):
        def dropped(payload):self.calls.append(payload);raise CodexTransportError('Fixture lost stream')
        model=OpenAIModel(self.store,self.config(max_total_tokens=150000),transport=dropped)
        with self.assertRaises(ModelUnavailable):self.call(model)
        self.assertEqual(model.usage()['unresolved_reserved_tokens'],100000)
        with self.assertRaisesRegex(ModelUnavailable,'no automatic'):self.call(model)
        with self.assertRaisesRegex(ModelUnavailable,'budget'):self.call(model,'second')
        self.assertEqual(len(self.calls),1)
    def test_total_usage_bound_violation_persists_known_usage_and_stops_new_calls(self):
        model=OpenAIModel(self.store,self.config(),transport=lambda payload:terminal(usage={'input_tokens':99999,'output_tokens':2}))
        with self.assertRaisesRegex(ModelUnavailable,'exceeded'):self.call(model)
        usage=model.usage();self.assertEqual(usage['total_tokens'],100001)
        self.assertTrue(usage['blocked_for_reconciliation']);self.assertEqual(usage['unresolved_reserved_tokens'],0)
        with self.assertRaisesRegex(ModelUnavailable,'reconciliation'):self.call(self.model(),'second')
    def test_failed_completion_records_usage_without_turning_into_decision(self):
        model=OpenAIModel(self.store,self.config(),transport=lambda payload:terminal(status='failed'))
        with self.assertRaisesRegex(ModelUnavailable,'did not complete'):self.call(model)
        self.assertEqual(model.usage()['total_tokens'],110)
        self.assertEqual(self.store.connection.execute('SELECT status FROM model_calls').fetchone()[0],'provider_failed')
    def test_legacy_ledger_migration_preserves_api_rows_and_disallows_mode_switch(self):
        con=self.store.connection
        con.execute('''CREATE TABLE model_calls (call_id TEXT PRIMARY KEY, model TEXT NOT NULL, status TEXT NOT NULL,
            reserved_usd TEXT NOT NULL, actual_usd TEXT, input_tokens INTEGER, output_tokens INTEGER,
            elapsed_ms INTEGER, request_json TEXT NOT NULL, response_json TEXT, error TEXT)''')
        row=('old','fixture','uncertain','.2',None,None,None,3,'{}',None,'old failure')
        con.execute('INSERT INTO model_calls VALUES(?,?,?,?,?,?,?,?,?,?,?)',row)
        with self.assertRaisesRegex(ModelUnavailable,'different authentication'):self.model()
        # Migration and incompatible mode rejection share one transaction.
        self.assertEqual(tuple(con.execute('SELECT * FROM model_calls').fetchone()),row)
        api=dict(authorised=True,model='fixture',budget_usd=1,max_requests=3,max_output_tokens=1000,
                 model_context_limit=100000,input_token_bound=100000,input_usd_per_million=2,
                 output_usd_per_million=10,pricing_reference='fixture')
        OpenAIModel(self.store,api,transport=self.transport)
        migrated=tuple(con.execute('SELECT * FROM model_calls').fetchone())
        self.assertEqual(migrated[:11],row);self.assertEqual(migrated[11:],('api_key',None))
    def test_reserved_subscription_calls_survive_process_interrupt(self):
        def interrupted(payload):raise KeyboardInterrupt('fixture interrupt')
        model=OpenAIModel(self.store,self.config(),transport=interrupted)
        with self.assertRaises(KeyboardInterrupt):self.call(model)
        self.store.close();self.store=EvidenceStore(self.path)
        model=self.model()
        with self.assertRaisesRegex(ModelUnavailable,'inflight'):self.call(model)
        self.assertEqual(model.usage()['unresolved_reserved_tokens'],100000)
    def test_sse_tool_round_trip_reuses_only_caller_history_and_preserves_reasoning(self):
        class Auth:
            def credentials(self):return CodexSubscriptionCredentials('fixture-token','fixture-account')
        reasoning={'type':'reasoning','encrypted_content':'fixture-opaque-reasoning'}
        first=terminal(output=[reasoning,*terminal()['output']])
        second=terminal(id='fixture-final',output=[{'type':'message','role':'assistant',
            'content':[{'type':'output_text','text':'Fixture acknowledgement, not a trading instruction.'}]}])
        responses=iter((first,second))
        opener=Opener(lambda request:Response(sse({'type':'response.completed','response':next(responses)})))
        transport=CodexSubscriptionTransport(auth_store=Auth(),opener=opener)
        model=OpenAIModel(self.store,self.config(),transport=transport)
        messages=[{'role':'user','content':'Fixture observation'}]
        tools=[{'type':'function','name':'current_state','parameters':{'type':'object','properties':{}}}]
        result=model.respond('first',messages,tools,'The caller owns this mandate.')
        messages.extend(result['output'])
        messages.append({'type':'function_call_output','call_id':'fixture-tool','output':'{"equity":"10000"}'})
        final=model.respond('second',messages,tools,'The caller owns this mandate.')
        self.assertEqual(final['output'],second['output'])
        payload=json.loads(opener.calls[1][0].data)
        self.assertEqual(payload['instructions'],'The caller owns this mandate.')
        self.assertEqual(payload['tools'],tools)
        self.assertIn(reasoning,payload['input'])
        self.assertEqual(payload['input'][-1],messages[-1])
        self.assertEqual(model.usage()['requests'],2)
        self.assertEqual(model.usage()['total_tokens'],220)
    def test_account_runtime_handles_sse_tools_accounting_clock_and_durable_restart(self):
        from itertools import count
        from gmx_pilot.data import Market
        from gmx_pilot.engine import Engine
        from gmx_pilot.execution_tool import AggregateTradeTape, ExecutionTool
        from gmx_pilot.monitor_runtime import AccountRuntime
        from gmx_pilot.observations import SharedMarketHistory
        from gmx_pilot.runtime_state import HistoryWriter

        class Auth:
            def credentials(self):return CodexSubscriptionCredentials('fixture-token','fixture-account')
        tools=[terminal()['output'][0],dict(type='function_call',call_id='fixture-finish',
               name='finish_review',arguments='{}')]
        responses=iter(tools)
        def streamed(request):
            # Exercise the Codex terminal format without a repeated output list.
            item=next(responses)
            return Response(sse({'type':'response.output_item.done','output_index':0,'item':item},
                {'type':'response.completed','response':{'id':'fixture-'+item['call_id'],
                    'usage':{'input_tokens':100,'output_tokens':10,'total_tokens':110}}}))
        opener=Opener(streamed)
        model=OpenAIModel(self.store,self.config(),transport=CodexSubscriptionTransport(auth_store=Auth(),opener=opener))
        candles={asset:{at:dict(open_time_ms=at,completed_at_ms=at+60000,open=Decimal(100),close=Decimal(100),
                                  base_volume='1',quote_volume='100',source_id=f'fixture:{asset}:{at}')
                        for at in range(-3600000,180000,60000)} for asset in ('BTC','ETH')}
        history=SharedMarketHistory(Market(candles,[]))
        writer=HistoryWriter(self.store,Path(self.directory.name)/'histories')
        tape=AggregateTradeTape([dict(asset='BTC',time_ms=1100,aggregate_id=1,price='100',source_id='fixture')],
             [dict(asset='BTC',start_ms=0,end_ms=180000,verified=True,source_id='fixture')])
        def factory():
            engine=Engine('10000','.1','.005');engine.mark(0,{'BTC':'100','ETH':'50'})
            engine.instruction(dict(leg_id='btc',asset='BTC',side=1,kind='increase',notional='1000',source_id='fixture-open'),0)
            return ExecutionTool(engine,account='fixture-account',run_id='subscription-integration-fixture',
                tape=tape,start_ms=0,end_ms=180000,events=[dict(kind='funding',time_ms=1005,
                    events=[dict(asset='BTC',rate='.001',valuation_price='100',source_id='fixture-funding')]),
                    dict(kind='mark',time_ms=60000,prices={'BTC':'100','ETH':'50'}),
                    dict(kind='mark',time_ms=120000,prices={'BTC':'100','ETH':'50'})])
        config=dict(schedule=dict(interval_ms=1000,reflection_anchor_ms=2000),execution_delay_ms=100,
                    measurement_horizons_ms=[500],indicator_lookback_minutes=2,daily_reflection=False)
        def runtime():
            return AccountRuntime(tool_factory=factory,history=history,store=self.store,writer=writer,model=model,
                config=config,experiment_id='fixture',policy_id='fixture',scenario_id='A_10000',
                condition='synthetic_subscription_transport_integration')
        try:
            account=runtime();account.step()
            self.assertEqual(account.now,1000)
            # This is a synthetic monotonic clock, explicitly not measured model
            # latency. The ordinary actual-model path must apply each duration once.
            clock=count(0,10000000)
            with patch('gmx_pilot.model_runtime.time.monotonic_ns',side_effect=lambda:next(clock)):
                account.step();account.step()
            self.assertEqual(account.now,1040)
            self.assertEqual(account.metrics['model_elapsed_ms'],20)
            self.assertEqual(account.metrics['tool_elapsed_ms'],20)
            self.assertEqual(account.metrics['model_responses'],2)
            self.assertEqual(account.metrics['tool_calls'],2)
            self.assertIsNone(account.session)
            state=json.loads(self.store.connection.execute("SELECT result_json FROM tool_traces WHERE tool_name='current_state'").fetchone()[0])
            self.assertEqual(state['observation_time_ms'],1010)
            self.assertEqual(Decimal(state['account']['funding']),Decimal('-1'))
            self.assertEqual(Decimal(state['positions'][0]['qty']),Decimal(10))
            sent=json.loads(opener.calls[1][0].data)
            result_item=next(item for item in sent['input'] if item.get('type')=='function_call_output')
            self.assertEqual(result_item['call_id'],'fixture-tool')
            self.assertEqual(json.loads(result_item['output']),state)
            self.assertEqual(self.store.connection.execute('SELECT COUNT(*) FROM requests').fetchone()[0],0)
            self.assertEqual([row[0] for row in self.store.connection.execute('SELECT status FROM model_calls')],['completed','completed'])
            checkpoint=self.store.load_checkpoint(account.run_id)
            restarted=runtime()
            self.assertEqual(restarted.now,1040)
            self.assertEqual(restarted.tool.engine.snapshot(),account.tool.engine.snapshot())
            self.assertEqual(restarted.metrics,account.metrics)
            self.assertEqual(restarted.revision,checkpoint['revision'])
            self.assertEqual(model.usage()['requests'],2)
            self.assertEqual(len(opener.calls),2)
        finally:
            history.close()


if __name__=='__main__':unittest.main()
