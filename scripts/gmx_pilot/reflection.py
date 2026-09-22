"""Measured evidence and bounded alternative actions for reflection.

This module does not prescribe questions, lessons, action sizes or outcome
horizons. It calculates explicitly requested periods using the existing ledger
and execution adapter. Alternative replay is labelled simulated evidence.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal

from .accounting_context import accounting_context
from .data import serial
from .execution_tool import ExecutionError
from .runtime_state import restore_execution

D = Decimal


def _time(value, name):
    if type(value) is not int:
        raise ValueError(f'{name} must be integer UTC epoch milliseconds.')
    return value


def _duration(value, name):
    _time(value, name)
    if value < 0:
        raise ValueError(f'{name} cannot be negative.')
    return value


@accounting_context
def ledger_measurement_state(engine):
    """Current accounting totals and explicitly run-to-date extrema."""
    return serial(dict(engine.snapshot(), peak_equity=engine.peak_equity,
                       maximum_drawdown_dollars_run_to_date=engine.max_drawdown,
                       minimum_equity_run_to_date=engine.min_equity))


@accounting_context
def measure_period(before, after, *, start_ms, end_ms, requested_end_ms,
                   available_at_ms, provenance, evidence_refs=()):
    """Endpoint changes over a declared interval, with no inferred forecast label.

    before/after may be ledger dictionaries or observation dictionaries carrying
    ``account``. These endpoint values do not reveal the worst path within the
    interval. Extrema are explicitly labelled run-to-date when provided.
    """
    for name,value in (('start_ms',start_ms),('end_ms',end_ms),
                       ('requested_end_ms',requested_end_ms),('available_at_ms',available_at_ms)):
        _time(value,name)
    if not start_ms <= end_ms <= requested_end_ms or available_at_ms < end_ms:
        raise ValueError('Measurement requires start <= measured end <= requested end <= available time, except explicitly missing requested follow-up.')
    if provenance not in ('observed_policy_ledger','alternative_action_replay','deterministic_fixture'):
        raise ValueError('Provide explicit observed, alternative replay, or deterministic fixture provenance.')
    first = before.get('account',before)
    last = after.get('account',after)
    deltas = {}
    for field in ('equity','cash','realised','unrealised','commission','funding','gross',
                  'initial_margin','maintenance_margin'):
        try:
            a,b = D(first[field]),D(last[field])
        except (KeyError,ValueError,TypeError,ArithmeticError) as error:
            raise ValueError(f'Measurement needs finite {field} at both endpoints.') from error
        if not a.is_finite() or not b.is_finite():
            raise ValueError(f'Measurement needs finite {field} at both endpoints.')
        deltas[field] = b-a
    reconciliation = deltas['equity']-(deltas['realised']+deltas['unrealised']+
                                       deltas['funding']-deltas['commission'])
    if abs(reconciliation)>D('1e-18'):
        raise ArithmeticError('Endpoint equity changes do not reconcile to PnL, funding and commission.')
    extrema = {field: dict(start=first.get(field),end=last.get(field)) for field in
               ('peak_equity','maximum_drawdown_dollars_run_to_date','minimum_equity_run_to_date')
               if field in first or field in last}
    return serial(dict(
        provenance=provenance, period=dict(start_ms=start_ms,end_ms=end_ms,
            requested_end_ms=requested_end_ms, duration_ms=end_ms-start_ms,
            incomplete_followup=end_ms<requested_end_ms,
            missing_followup_ms=requested_end_ms-end_ms,
            endpoint_convention='states at start and measured end; no automatic position closure'),
        available_at_ms=available_at_ms, account_changes=deltas,
        equity_change_reconciliation_error=reconciliation,
        extrema=extrema, extrema_scope='run-to-date at each endpoint; not period extrema inferred from endpoints',
        units=dict(account_changes='USDT', time='UTC epoch milliseconds', duration='milliseconds'),
        evidence_refs=deepcopy(list(evidence_refs)),
        interpretation='numerical measurement, not a lesson, forecast target or policy performance claim'))


def _events_since(tool, index):
    """Trace event identity and executed money, without repeating old history."""
    fields = ('event_sequence','event_type','time_ms','source_id','request_id','leg_id','asset',
              'status','reason','quantity_delta','quantity_after','fill_price','executed_notional',
              'realised_delta','commission_delta','funding_delta')
    return serial([{field:row[field] for field in fields if field in row}
                   for row in tool.engine.journal[index:]])


class _EligibleTape:
    """Do not reveal later quotes or later quote-availability failures."""
    def __init__(self,tape,available_until_ms,native_end_ms):
        self.tape,self.cutoff,self.native_end=tape,available_until_ms,native_end_ms

    def first_after(self,asset,effective_ms):
        unavailable=ExecutionError('eligible_quote_unresolved',
            'No confirmed eligible execution quote is available through the reflection time; additional follow-up or data is needed.')
        if effective_ms>=self.cutoff:
            raise unavailable
        try:
            row=self.tape.first_after(asset,effective_ms)
        except ExecutionError:
            # If the whole native interval has matured its data errors are
            # already knowable. Otherwise do not reveal a later missing quote.
            if self.cutoff>=self.native_end-1:
                raise
            raise unavailable
        if row['time_ms']>self.cutoff:
            raise unavailable
        return row


@accounting_context
def replay_alternative(tool_factory, checkpoint, actions, *, available_until_ms, requested_end_ms):
    """Replay caller-selected actions using information eligible at reflection.

    ``tool_factory()`` must create a fresh ExecutionTool with the same immutable
    events/tape/account/run/coverage as the checkpoint. It may share those market
    inputs. Past pending submissions remain part of the checkpoint context; no
    later discretionary policy is copied. Original callbacks are disabled.

    Actions are dictionaries with kind ('reduce', 'close', or 'hold'), offset_ms
    from the checkpoint clock (default zero), and stable request_id (generated
    deterministically if omitted). Reduce supplies quantity; close supplies
    full_close=True or kind='close'. Arbitrary valid quantities pass to the
    existing adapter. Decision/tool elapsed and extra execution delay default to
    zero and are recorded assumptions, never measured model timing here.
    The measured endpoint is inclusive and cannot reach the exclusive native end.
    """
    _time(available_until_ms,'available_until_ms')
    _time(requested_end_ms,'requested_end_ms')
    tool = tool_factory()
    restore_execution(tool,deepcopy(checkpoint))
    tool.before_source = None
    tool.native_observer = None
    tool.execution_label = 'alternative_action_replay'
    tool.tape = _EligibleTape(tool.tape,available_until_ms,tool.end_ms)
    start = tool.current_time_ms
    if available_until_ms < start or requested_end_ms < start:
        raise ValueError('Replay checkpoint must already be available and requested end cannot precede it.')
    stop = min(requested_end_ms,available_until_ms,tool.end_ms-1)
    if stop < start:
        raise ValueError('No verified native coverage remains at checkpoint time.')
    if not isinstance(actions,(list,tuple)):
        raise ValueError('actions must be a sequence of action dictionaries.')
    prepared = []
    for index,action in enumerate(actions):
        if not isinstance(action,dict):
            raise ValueError('Each alternative action must be a dictionary.')
        offset = _duration(action.get('offset_ms',0),'offset_ms')
        elapsed = _duration(action.get('decision_tool_elapsed_ms',0),'decision_tool_elapsed_ms')
        delay = _duration(action.get('additional_execution_delay_ms',0),'additional_execution_delay_ms')
        kind = action.get('kind','close' if action.get('full_close') else 'reduce')
        if kind not in ('reduce','close','hold'):
            raise ValueError('Action kind must be reduce, close or hold.')
        prepared.append((start+offset,index,deepcopy(action),kind,elapsed,delay))
    prepared.sort(key=lambda row:(row[0],row[1]))
    before = ledger_measurement_state(tool.engine)
    journal_start = len(tool.engine.journal)
    inherited_ids = list(tool.receipts)
    inherited_pending = [request for request in inherited_ids if tool.receipts[request]['status']=='pending']
    actions_report = []
    for when,index,action,kind,elapsed,delay in prepared:
        if when>stop:
            actions_report.append(dict(action_index=index,observation_time_ms=when,requested_action=action,
                                       status='not_evaluated',reason='outside_eligible_observed_period'))
            continue
        tool.advance_to(when)
        if kind=='hold':
            actions_report.append(dict(action_index=index,observation_time_ms=when,requested_action=action,
                                       status='hold',meaning='no additional discretionary request'))
            continue
        request_id=action.get('request_id',f'alternative:{start}:{index}')
        # A conflicting or invalid action becomes a real adapter error receipt;
        # never silently clip quantities or manufacture a successful decision.
        full_close=action.get('full_close',kind=='close')
        receipt=tool.submit(request_id=request_id,account=tool.account,run_id=tool.run_id,
            leg_id=action.get('leg_id'),observation_time_ms=when,submission_time_ms=when+elapsed,
            decision_tool_elapsed_ms=elapsed,additional_execution_delay_ms=delay,
            quantity=action.get('quantity'),full_close=full_close)
        if receipt.get('error_code')=='eligible_quote_unresolved':
            # No action is rejected for an unknown future quote. This bounded
            # calculation cannot resolve it yet and does not invent a fill.
            stored=tool.receipts[request_id]
            stored['status']='pending_followup'
            stored.pop('completed_at_ms',None)
            receipt=tool.status(request_id)
        actions_report.append(dict(action_index=index,observation_time_ms=when,requested_action=action,
                                   request_id=request_id,submission_receipt=receipt))
    tool.advance_to(stop)
    after=ledger_measurement_state(tool.engine)
    for action in actions_report:
        if 'request_id' in action:
            initial=action['submission_receipt']
            # A conflicting retry is its own error; status(id) still belongs to
            # the prior request and must not overwrite the rejected call.
            action['receipt']=initial if initial.get('status')=='error' else tool.status(action['request_id'])
    measurements=measure_period(before,after,start_ms=start,end_ms=stop,requested_end_ms=requested_end_ms,
        available_at_ms=available_until_ms,provenance='alternative_action_replay',
        evidence_refs=[dict(kind='execution_checkpoint',account=tool.account,run_id=tool.run_id,time_ms=start)])
    reasons=[]
    if requested_end_ms>available_until_ms:
        reasons.append('future_evidence_unavailable_at_reflection')
    if requested_end_ms>=tool.end_ms:
        reasons.append('exclusive_native_coverage_end')
    return serial(dict(
        provenance='alternative_action_replay',observed_historical_outcome=False,
        origin_account=tool.account,origin_run_id=tool.run_id,checkpoint_time_ms=start,
        available_until_ms=available_until_ms,requested_end_ms=requested_end_ms,measured_end_ms=stop,
        incomplete_followup=stop<requested_end_ms,missing_followup_reasons=reasons,
        settings=dict(actions=actions,action_offsets='milliseconds relative to checkpoint clock',
            inherited_pending_request_ids=inherited_pending,
            continuation='native source instructions, funding, maintenance and requests already pending at checkpoint; no later original-policy decisions',
            execution='first recorded aggregate trade strictly after effective submission; full-fill approximation',
            commission_rate=str(tool.engine.rate),initial_margin_rate=str(tool.engine.initial),
            maintenance_margin_rate=str(tool.engine.maintenance),additional_slippage='0',
            timing='caller-declared decision/tool elapsed and extra delay counted once; omitted values are zero'),
        before=before,after=after,positions=tool.engine.position_rows(stop),
        measurements=measurements,actions=actions_report,
        inherited_pending_receipts=[tool.status(request) for request in inherited_pending],
        execution_followup_incomplete=any(receipt['status'] in ('pending','pending_followup') for receipt in tool.receipts.values()),
        pending_request_ids=[request for request,receipt in tool.receipts.items() if receipt['status'] in ('pending','pending_followup')],
        event_refs=_events_since(tool,journal_start)))
