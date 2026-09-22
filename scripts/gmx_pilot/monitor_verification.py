"""Clearly labelled, deterministic software driver for the real monitor runtime.

It deliberately exercises tools, arbitrary reductions, closures, hold and note
revisions. It is not a model, trading policy, historical decision or learned
lesson. Production uses OpenAIModel through exactly the same runtime/tool path.
"""
from decimal import Decimal, localcontext
import json


class MechanicsFixture:
    actual_model = False

    def usage(self):
        return dict(actual_model_requests=0,input_tokens=0,output_tokens=0,actual_cost_usd='0',
                    evidence_class='deterministic software fixture; no language-model calls')

    def respond(self, call_id, messages, tools, instructions):
        turn = int(call_id.rsplit(':',1)[1])
        reflection = ':reflection:' in call_id
        initial = json.loads(messages[0]['content'])
        run_id = initial['run_id']
        tool_results = {}
        calls = {item['call_id']:item['name'] for item in messages if item.get('type')=='function_call'}
        for item in messages:
            if item.get('type')=='function_call_output':
                tool_results[calls[item['call_id']]] = json.loads(item['output'])
        name,args = 'finish_reflection' if reflection else 'finish_review',dict(explanation='Deterministic mechanics fixture completed; no empirical lesson or model judgment.')
        if not reflection:
            if turn==0: name,args='current_state',{}
            elif turn==1:
                name,args='query',dict(sql='SELECT run_id,COUNT(*) AS prior_reviews,MIN(observation_time_ms) AS first_ms,MAX(observation_time_ms) AS latest_ms FROM reviews GROUP BY run_id')
            elif turn==2: name,args='search_notes',dict(text='')
            elif turn==3: name,args='stress',dict(shocks={'BTC':'-0.0237','ETH':'0.0182'})
            elif turn==4:
                positions=tool_results.get('current_state',{}).get('positions',[])
                sequence=int(call_id.split(':review:')[1].split(':')[0])
                if positions and sequence%3:
                    position=positions[0]
                    name,args='execute',dict(request_id='fixture-'+str(sequence),leg_id=position['leg_id'])
                    if sequence%3==1:
                        with localcontext() as ctx:
                            ctx.prec=60
                            args['quantity']=str(abs(Decimal(position['qty']))*Decimal('.173827'))
                    else: args['full_close']=True
                else: args['disposition']='fixture_hold'
            elif turn==5 and 'execute' in tool_results:
                request=next(json.loads(x['arguments']) for x in messages if x.get('type')=='function_call' and x['name']=='execute')
                name,args='request_status',dict(request_id=request['request_id'])
        else:
            if turn==0:
                name,args='query',dict(sql='SELECT r.review_id,r.observation_time_ms FROM reviews r WHERE r.run_id=? AND EXISTS (SELECT 1 FROM review_positions p WHERE p.review_id=r.review_id) ORDER BY r.observation_time_ms LIMIT 1',parameters=[run_id])
            elif turn==1:
                cases=tool_results.get('query',[])
                if isinstance(cases,list) and cases: name,args='case',dict(review_id=cases[0]['review_id'])
            elif turn==2 and 'case' in tool_results:
                case=tool_results['case']
                review=case['review']
                position=case['positions'][0]
                with localcontext() as ctx:
                    ctx.prec=60
                    qty=str(abs(Decimal(position['quantity']))*Decimal('.217391'))
                name,args='alternative_replay',dict(review_id=review['review_id'],end_ms=review['observation_time_ms']+3600000,
                    actions=[dict(request_id='fixture-alternative',leg_id=position['position_id'],offset_ms=37,quantity=qty)])
            elif turn==3: name,args='search_notes',dict(text='DETERMINISTIC FIXTURE')
            elif turn==4:
                note_id=run_id+':mechanics-note'
                previous=[row for row in tool_results.get('search_notes',[]) if row.get('note_id')==note_id]
                revision=max((r['revision'] for r in previous),default=0)+1
                replay=tool_results.get('alternative_replay',{})
                refs=[replay['evidence_ref']] if 'evidence_ref' in replay else []
                name,args='write_note',dict(note_id=note_id,revision=revision,
                    text='DETERMINISTIC FIXTURE: this revision verifies storage and eligible retrieval, not a learned trading principle.',
                    evidence_refs=refs,tags=['software_fixture'],status='fixture')
                if revision>1: args['supersedes_revision']=revision-1
            elif turn==5: name,args='search_notes',dict(text='DETERMINISTIC FIXTURE')
        return dict(output=[dict(type='function_call',call_id=call_id+':function',name=name,arguments=json.dumps(args))],
                    elapsed_ms=120,fixture=True)
