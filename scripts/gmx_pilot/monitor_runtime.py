"""Resumable account reviews and daily reflection on the existing ledger.

Static source events and the forward execution tape are private. All agent
retrieval is bound to this run's current simulated clock and eligible SQLite
snapshot. Model calls happen outside transactions; tool effects, history and
the advanced ledger checkpoint commit together before another call is made.
"""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import sqlite3
import time

from .accounting_context import accounting_context
from .data import serial
from .model_runtime import ModelUnavailable, MONITOR_MANDATE, REFLECTION_MANDATE, tool_definitions
from .observations import ObservationService
from .reflection import ledger_measurement_state, measure_period, replay_alternative
from .runtime_state import ReviewSchedule, execution_checkpoint, restore_execution, encode, decode


def digest(value):
    return hashlib.sha256(json.dumps(serial(value), sort_keys=True, allow_nan=False).encode()).hexdigest()


class AccountRuntime:
    def __init__(self, *, tool_factory, history, store, writer, model, config,
                 experiment_id, policy_id, scenario_id, condition, shared_run_ids=()):
        self.factory, self.history, self.store, self.writer = tool_factory, history, store, writer
        self.model, self.config = model, deepcopy(config)
        self.tool = tool_factory()
        self.run_id = self.tool.run_id
        self.policy_id, self.scenario_id, self.condition = policy_id, scenario_id, condition
        self.shared_run_ids = list(shared_run_ids)
        self.experiment_id = experiment_id
        store.register_run(self.run_id, experiment_id, policy_id, scenario_id, self.tool.account, condition)
        store.connection.execute('''CREATE TABLE IF NOT EXISTS review_checkpoints (
            review_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, time_ms INTEGER NOT NULL,
            payload TEXT NOT NULL)''')
        self.schedule = ReviewSchedule(self.tool.start_ms, self.tool.engine.capital, **config.get('schedule', {}))
        self.observations = ObservationService(self.tool.engine, history, account=self.tool.account,
            run_id=self.run_id, scenario=scenario_id, policy=policy_id, clock=self.tool)
        self.tool.before_source, self.tool.native_observer = self._before_source, self._native
        self.session = None
        self.pending_measurements = []
        self.receipt_versions = {}
        self.request_arguments = {}
        self.journal_written = self.fills_written = self.history_sequence = 0
        self.session_sequence = 0
        self.revision = 0
        self.status = 'ready'
        self.error = None
        self.metrics = dict(reviews=0, reflections=0, model_responses=0, tool_calls=0,
                            model_elapsed_ms=0, tool_elapsed_ms=0, coalesced_reviews=0)
        self.identity_hash = digest(dict(config=config, experiment_id=experiment_id,
            policy_id=policy_id, scenario_id=scenario_id, condition=condition,
            shared_run_ids=self.shared_run_ids, actual_model=bool(model.actual_model)))
        checkpoint = store.load_checkpoint(self.run_id)
        if checkpoint:
            saved = checkpoint['state']
            if saved['identity_hash'] != self.identity_hash:
                raise ValueError('Run configuration/input identity changed; use a separate output/run instead of rewriting history.')
            restore_execution(self.tool, saved['execution'])
            self.schedule.restore(saved['schedule'])
            self.__dict__.update(decode(saved['runtime']))
            self.revision = checkpoint['revision']
        else:
            self.commit()

    @property
    def now(self):
        return self.tool.current_time_ms

    def checkpoint(self):
        keys = ('session','pending_measurements','receipt_versions','request_arguments',
                'journal_written','fills_written','history_sequence','session_sequence',
                'status','error','metrics')
        return dict(identity_hash=self.identity_hash, execution=execution_checkpoint(self.tool),
                    schedule=self.schedule.checkpoint(), runtime=encode({k:getattr(self,k) for k in keys}))

    def commit(self):
        self.revision = self.store.save_checkpoint(self.run_id, self.checkpoint(), expected_revision=self.revision)

    def _before_source(self, at, instruction):
        record = self.observations.pre_trade(instruction, at,
                    lookback_minutes=self.config.get('indicator_lookback_minutes',60))
        self.writer.append('pre_trade',self.run_id,
            f'{self.run_id}:source:{instruction["source_sequence"]}', record)

    def _native(self, at, state, kind):
        self.schedule.observe(at,state,kind,engine_peak=self.tool.engine.peak_equity)
        self.history_sequence += 1
        self.writer.append('accounts',self.run_id,f'{self.run_id}:point:{self.history_sequence}',
            dict(state,time_ms=at,observation_kind=kind,peak_equity=str(self.tool.engine.peak_equity)))

    def _collect(self):
        engine = self.tool.engine
        for family, field, count in (('journal','journal','journal_written'),('fills','fills','fills_written')):
            items = getattr(engine,field)
            for i in range(getattr(self,count),len(items)):
                self.writer.append(family,self.run_id,f'{self.run_id}:{family}:{i}',items[i])
            setattr(self,count,len(items))
        for request_id, receipt in self.tool.receipts.items():
            fingerprint = digest(receipt)
            if (self.receipt_versions.get(request_id) == fingerprint
                    or receipt.get('submission_time_ms',self.now) > self.now
                    or request_id not in self.request_arguments):
                continue
            at = max(receipt['submission_time_ms'],receipt.get('completed_at_ms',self.now))
            self.store.record_action(f'{request_id}:{fingerprint}',request_id,at,receipt['status'],receipt)
            self.receipt_versions[request_id] = fingerprint

    def next_time(self):
        if self.status in ('complete','paused'): return None
        if self.session or self.schedule.pending or self.schedule.reflections: return self.now
        values = [self.tool.end_ms-1,self.schedule.next_schedule,self.schedule.next_reflection]
        if self.tool._cursor < len(self.tool._event_times): values.append(self.tool._event_times[self.tool._cursor])
        if self.tool._pending: values.append(self.tool._pending[0][0])
        values.extend(m['due_ms'] for m in self.pending_measurements)
        return min(t for t in values if t >= self.now)

    def advance(self, target):
        """Advance native accounting and timers without starting nested reviews."""
        target = min(target,self.tool.end_ms-1)
        if target < self.now: raise ValueError('Cannot reverse the runtime clock.')
        while True:
            times = [target]
            if self.tool._cursor < len(self.tool._event_times):
                t = self.tool._event_times[self.tool._cursor]
                if t <= target: times.append(t)
            if self.tool._pending and self.tool._pending[0][0] <= target: times.append(self.tool._pending[0][0])
            times.extend(t for t in (self.schedule.next_schedule,self.schedule.next_reflection) if t <= target)
            times.extend(m['due_ms'] for m in self.pending_measurements if m['due_ms'] <= target)
            at = min(times)
            self.tool.advance_to(at)
            self.schedule.timers(at,self.tool.engine.snapshot(),self.tool.engine.peak_equity)
            self._collect()
            self._measure_due(at)
            if at == target: break

    def _measure_due(self, at, *, final=False):
        remaining = []
        for item in self.pending_measurements:
            if item['due_ms'] > at and not final:
                remaining.append(item)
                continue
            evidence = measure_period(item['before'],ledger_measurement_state(self.tool.engine),
                start_ms=item['start_ms'],end_ms=at,requested_end_ms=item['due_ms'],available_at_ms=at,
                provenance='observed_policy_ledger' if self.model.actual_model else 'deterministic_fixture',
                evidence_refs=[f'review:{item["review_id"]}'])
            self.store.record_outcome(item['id'],self.run_id,review_id=item['review_id'],
                measurement='account_endpoint_changes',value=evidence['account_changes'],units='USDT',
                period_start_ms=item['start_ms'],period_end_ms=at,availability_time_ms=at,evidence=evidence,
                incomplete_follow_up=evidence['period']['incomplete_followup'])
        self.pending_measurements = remaining

    def eligible(self):
        # Counterfactuals computed from this run's cases become eligible only
        # when their outcomes mature. Never take this allowlist from model SQL
        # or share another account/policy's alternatives implicitly.
        alternatives = [row[0] for row in self.store.connection.execute(
            '''SELECT DISTINCT alternative_run_id FROM outcomes
               WHERE run_id=? AND provenance='alternative_replay'
               AND alternative_run_id IS NOT NULL AND availability_time_ms<=?''',
            (self.run_id,self.now))]
        alternatives = sorted(set(alternatives).union(self.config.get('shared_alternative_run_ids',())))
        return self.store.eligible(self.run_id,self.now,shared_run_ids=self.shared_run_ids,
            alternative_run_ids=alternatives,
            learning=self.config.get('notes_mode','learning') != 'none',
            note_freeze=self.config.get('note_freeze'))

    def _begin(self, kind, reason):
        self.session_sequence += 1
        identifier = f'{self.run_id}:{kind}:{self.session_sequence}'
        observation = self.observations.observe(self.now,review_reason=reason,
            lookback_minutes=self.config.get('indicator_lookback_minutes',60))
        observation['experiment'] = dict(condition=self.condition,actual_model=self.model.actual_model,
            execution='first aggregate trade strictly after effective submission; commission on filled notional',
            additional_execution_delay_ms=self.config.get('execution_delay_ms',0))
        self.store.record_review(identifier,self.run_id,self.now,dict(kind=kind,**reason),observation)
        self.store.connection.execute('INSERT INTO review_checkpoints VALUES(?,?,?,?)',
            (identifier,self.run_id,self.now,json.dumps(execution_checkpoint(self.tool))))
        self.session = dict(id=identifier,kind=kind,turn=0,messages=[dict(role='user',content=json.dumps(observation))],
            evidence_refs=[],started_ms=self.now,finished=False)
        self.metrics['reviews' if kind == 'review' else 'reflections'] += 1
        if reason.get('delayed_or_coalesced'): self.metrics['coalesced_reviews'] += 1
        if kind == 'review':
            for duration in self.config.get('measurement_horizons_ms',[]):
                if type(duration) is not int or duration <= 0: raise ValueError('Measurement horizons must be explicit positive durations.')
                self.pending_measurements.append(dict(id=f'{identifier}:after:{duration}',review_id=identifier,
                    start_ms=self.now,due_ms=self.now+duration,before=ledger_measurement_state(self.tool.engine)))

    def _context_refs(self):
        return list(self.session['evidence_refs']) if self.session else []

    @accounting_context
    def _execute(self, arguments, elapsed):
        if not isinstance(arguments,dict):
            raise ValueError('Execution arguments must be a JSON object.')
        original = deepcopy(arguments)
        request_id = arguments.get('request_id')
        if not isinstance(request_id,str) or not request_id.strip():
            return dict(status='error',error_code='invalid_request_id',message='Provide a stable nonempty request_id.')
        # Scope the public ID to this run. Retried public contents return their
        # original receipt even though the current clock has since advanced.
        scoped = self.run_id+':request:'+request_id
        prior = self.request_arguments.get(scoped)
        if prior is not None:
            if prior['arguments'] != original:
                return dict(status='error',error_code='request_id_conflict',message='ID already names different arguments.')
            return self.tool.status(scoped)
        request = dict(request_id=scoped,account=self.tool.account,run_id=self.run_id,
            leg_id=arguments.get('leg_id'),quantity=arguments.get('quantity'),full_close=arguments.get('full_close',False),
            observation_time_ms=self.now,submission_time_ms=self.now+elapsed,decision_tool_elapsed_ms=elapsed,
            additional_execution_delay_ms=self.config.get('execution_delay_ms',0),
            latency_kind='measured_model_and_tools' if self.model.actual_model else 'scripted_fixture_delay')
        if request['submission_time_ms'] >= self.tool.end_ms:
            return dict(status='error',error_code='window_ended_during_decision',message='No submission is admitted beyond verified native coverage.')
        receipt = self.tool.submit(**request)
        self.request_arguments[scoped] = dict(arguments=original,request=request)
        self.store.record_request(scoped,self.run_id,self.session['id'],request['submission_time_ms'],
            request['submission_time_ms']+request['additional_execution_delay_ms'],
            dict(request,public_request_id=request_id,context_evidence_refs=self._context_refs()))
        return receipt

    def _tool(self, name, args):
        if not isinstance(args,dict): raise ValueError('Tool arguments must be a JSON object.')
        if name == 'current_state':
            return self.observations.observe(self.now,review_reason='requested_by_agent',
                lookback_minutes=self.config.get('indicator_lookback_minutes',60))
        if name in ('fields','query','case','search_notes'):
            with self.eligible() as view:
                if name == 'fields': result = view.field_descriptions()
                elif name == 'query': result = view.query(args['sql'],args.get('parameters',()))
                elif name == 'case': result = view.full_case(args['review_id'])
                else: result = view.search_notes(args['text'])
                refs = getattr(view,'last_query_evidence_refs',())
                self.session['evidence_refs'] = sorted(set(self._context_refs()).union(refs))
                return result
        if name == 'market_history':
            return self.history.history(args['asset'],args['start_ms'],args['end_ms'],self.now,args.get('columns'),
                interval_minutes=args.get('interval_minutes',1))
        if name == 'market_features':
            return self.history.features(args['asset'], observation_time_ms=self.now,
                start_ms=args.get('start_ms'), end_ms=args.get('end_ms'), columns=args.get('columns'))
        if name == 'feature_catalog': return self.history.feature_catalog()
        if name == 'funding_history':
            return self.history.funding_history(args['asset'],args['start_ms'],args['end_ms'],self.now)
        if name == 'indicators':
            return self.history.indicators(args['asset'],self.now,args.get('lookback_minutes',60),
                interval_minutes=args.get('interval_minutes',1))
        if name == 'stress': return self.observations.stress(self.now,args['shocks'])
        if name == 'request_status': return self.tool.status(self.run_id+':request:'+args['request_id'])
        if name in ('finish_review','finish_reflection'):
            expected = 'finish_review' if self.session['kind'] == 'review' else 'finish_reflection'
            if name != expected: raise ValueError('Finish tool does not match the current opportunity.')
            self.session['finished'] = True
            return dict(status='finished',explanation=args.get('explanation'),disposition=args.get('disposition'))
        if self.session['kind'] != 'reflection': raise ValueError('Unknown review tool.')
        if name == 'write_note':
            if self.config.get('notes_mode','learning') != 'learning': raise ValueError('This condition does not update learned notes.')
            refs = sorted(set(args.get('evidence_refs',())).union(self._context_refs()))
            with self.eligible() as view:
                eligible_refs = {row['evidence_ref'] for row in view.query('SELECT evidence_ref FROM evidence_refs')}
                if set(refs)-eligible_refs: raise ValueError('Note references include evidence outside this eligible surface.')
            result = self.store.add_note(args['note_id'],args['revision'],self.run_id,args['text'],self.now,
                evidence_refs=refs,supersedes_revision=args.get('supersedes_revision'),tags=args.get('tags'),status=args.get('status'))
            reference=f'note:{args["note_id"]}:{args["revision"]}'
            self.session['evidence_refs']=sorted(set(self._context_refs()).union([reference]))
            return dict(status='stored',evidence_ref=reference,record=result)
        if name == 'alternative_replay':
            review_id = args['review_id']
            with self.eligible() as view:
                case = view.full_case(review_id)
                if not case.get('review'): raise ValueError('Case is unavailable at this time/in this scope.')
                self.session['evidence_refs'] = sorted(set(self._context_refs()).union(view.last_query_evidence_refs))
            # Account-specific native inputs are needed; current factory must
            # never be silently used for another account's counterfactual.
            row = self.store.connection.execute('SELECT run_id,payload FROM review_checkpoints WHERE review_id=?',(review_id,)).fetchone()
            if row is None or row['run_id'] != self.run_id:
                raise ValueError('Alternative replay requires this account/run case and its saved native inputs.')
            result = replay_alternative(self.factory,json.loads(row['payload']),args['actions'],
                                        available_until_ms=self.now,requested_end_ms=args['end_ms'])
            alternative_id = self.session['id']+':alternative:'+digest(args)
            self.store.register_run(alternative_id,self.experiment_id,self.policy_id,self.scenario_id,
                                    self.tool.account,'alternative_replay')
            outcome_id = alternative_id+':measurement'
            # The returned replay has an explicit measured interval; no later
            # discretionary actions from the actual policy are replayed.
            period = result['measurements']['period']
            self.store.record_outcome(outcome_id,self.run_id,review_id=review_id,
                measurement='alternative_account_endpoint_changes',value=result['measurements']['account_changes'],units='USDT',
                period_start_ms=period['start_ms'],period_end_ms=period['end_ms'],availability_time_ms=self.now,
                evidence=result,provenance='alternative_replay',alternative_run_id=alternative_id,
                incomplete_follow_up=period['incomplete_followup'],evidence_refs=self._context_refs())
            reference='outcome:'+outcome_id
            self.session['evidence_refs']=sorted(set(self._context_refs()).union([reference]))
            return dict(result,evidence_ref=reference)
        raise ValueError('Unknown tool.')

    def _latency(self, began):
        return (time.monotonic_ns()-began+999999)//1000000 if self.model.actual_model else self.config.get('fixture_tool_elapsed_ms',0)

    def _response(self):
        session = self.session
        identifier = session['id']+':response:'+str(session['turn'])
        began = time.monotonic_ns()
        try:
            response = self.model.respond(identifier,session['messages'],tool_definitions(session['kind']=='reflection'),
                REFLECTION_MANDATE if session['kind']=='reflection' else MONITOR_MANDATE)
        except Exception as error:
            elapsed = self._latency(began)
            with self.store.transaction():
                self.advance(self.now+elapsed)
                self.status,self.error = 'paused',dict(type=type(error).__name__,message=str(error),call_id=identifier,
                    meaning='No decision was fabricated. Reload after resolving the dependency; uncertain paid calls are not automatically retried.')
                self.commit()
            raise
        elapsed = response.get('elapsed_ms',0)
        if type(elapsed) is not int or elapsed < 0: raise ValueError('Model adapter must return nonnegative elapsed milliseconds.')
        with self.store.transaction():
            response_started=self.now
            self.metrics['model_responses'] += 1
            self.metrics['model_elapsed_ms'] += elapsed
            output = response.get('output',[])
            session['messages'].extend(output)
            calls = [item for item in output if item.get('type') == 'function_call']
            messages = [item for item in output if item.get('type') == 'message']
            # Model response text is external explanation, not inferred chain
            # of thought. Encrypted reasoning is retained only for API continuity.
            public_output = [x for x in output if x.get('type') != 'reasoning']
            for i, call in enumerate(calls):
                call_elapsed = elapsed if i == 0 else 0
                start = self.now
                began = time.monotonic_ns()
                error = None
                try:
                    arguments = json.loads(call['arguments'])
                    if session['finished']: raise ValueError('This opportunity already finished; no later action was accepted.')
                    if call['name'] == 'execute' and session['kind'] == 'review':
                        result = self._execute(arguments,call_elapsed)
                        self.advance(start+call_elapsed)
                    else:
                        self.advance(start+call_elapsed)
                        result = self._tool(call['name'],arguments)
                except (ValueError,KeyError,TypeError,sqlite3.Error) as exc:
                    self.advance(start+call_elapsed)
                    arguments = call.get('arguments')
                    result = dict(status='error',error_type=type(exc).__name__,message=str(exc))
                    error = str(exc)
                duration = self._latency(began)
                self.advance(self.now+duration)
                self.metrics['tool_elapsed_ms'] += duration
                self.metrics['tool_calls'] += 1
                self._collect()
                self.store.record_tool_trace(identifier+':tool:'+str(i),self.run_id,call['name'],start,self.now,
                    arguments,serial(result),review_id=session['id'],error=error,evidence_refs=self._context_refs(),
                    interpretation=call['name']=='write_note')
                session['messages'].append(dict(type='function_call_output',call_id=call['call_id'],output=json.dumps(serial(result))))
            if not calls:
                self.advance(self.now+elapsed)
                if messages: session['finished'] = True
                else: raise ValueError('Model returned neither a tool call nor a final message; review remains unresolved.')
            # Function-call arguments can already contain a newly written note.
            # Publish the response only after its calls have established their
            # evidence dependencies; otherwise that text bypasses note freezes.
            self.store.record_tool_trace(identifier,self.run_id,'model_response',response_started,
                self.now,{},public_output,review_id=session['id'],evidence_refs=self._context_refs(),
                interpretation=session['kind']=='reflection')
            session['turn'] += 1
            if session['finished'] or self.now == self.tool.end_ms-1:
                self.session = None
            self.commit()
        self.writer.flush()

    def step(self):
        """One durable event boundary or model response; safe place to stop."""
        if self.status == 'paused': raise ModelUnavailable(str(self.error))
        if self.status == 'complete': return False
        if self.session:
            self._response()
            return True
        with self.store.transaction():
            if self.now == self.tool.end_ms-1:
                self._measure_due(self.now,final=True)
                self.status = 'complete'
                self.commit()
                return False
            self.advance(self.next_time())
            reason = self.schedule.take_review(self.now)
            if reason is not None:
                self._begin('review',reason)
            elif self.schedule.reflections and self.config.get('daily_reflection',True):
                times,self.schedule.reflections = self.schedule.reflections,[]
                self._begin('reflection',dict(requested_times_ms=times,reasons=['daily_reflection'],
                    delayed_or_coalesced=times[0]<self.now or len(times)>1))
            elif self.schedule.reflections:
                self.schedule.reflections.clear()
            self.commit()
        self.writer.flush()
        return True

    def summary(self):
        return serial(dict(run_id=self.run_id,status=self.status,time_ms=self.now,
            end_ms=self.tool.end_ms,account=self.tool.engine.snapshot(),peak_equity=self.tool.engine.peak_equity,
            max_drawdown=self.tool.engine.max_drawdown,metrics=self.metrics,
            requests=len(self.tool.receipts),pending_requests=len(self.tool._pending),error=self.error))


def run_accounts(accounts, *, stop_after_steps=None):
    """Interleave by simulation time; SQL still enforces independent cutoffs."""
    steps = 0
    while True:
        active = [account for account in accounts if account.status not in ('complete','paused')]
        if not active or (stop_after_steps is not None and steps >= stop_after_steps): break
        current = min(active,key=lambda account:(account.next_time(),account.run_id))
        current.step()
        steps += 1
    return dict(steps=steps,runs=[account.summary() for account in accounts])
