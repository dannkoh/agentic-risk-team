"""Offline reduction/close adapter over the existing Decimal accounting engine.

The event clock preserves the pilot order: atomic funding batch (and existing
maintenance), ordinary atomic minute mark (and maintenance), ordered source
instructions (each with maintenance), then discretionary executions in local submission order at equal timestamps.
Cross-symbol aggregate IDs never imply global exchange order. At a finer
execution only its asset is refreshed; other assets keep their most recent ledger
quotes (usually ordinary minute opens, possibly an earlier intraminute execution).
We never rewind a known quote. Per-asset timestamps/sources make this explicit;
the next ordinary minute refreshes all assets.
That mixed-price mark runs maintenance BEFORE the request is revalidated. No
ordinary tick, feature or trigger clock is introduced. Quotes from future trades
are private execution candidates until their event time is actually advanced to.

Coverage is an input assertion authenticated by the caller's inventory. A verified
interval means the supplied tape contains ALL trades in that interval; absence of
records within it is quiet trading, not a license to bridge an unknown partition.
"""
from bisect import bisect_right
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import heapq
from .data import serial
from .accounting_context import accounting_context

D = Decimal


class ExecutionError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ExecutionError('invalid_' + name, f'{name} must be an integer >= {minimum}.')
    return value


def _positive(value, name):
    # Decimal text is the public interface; do not silently accept binary floats.
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ExecutionError('invalid_' + name, f'{name} must be positive finite decimal text or an integer.')
    try:
        n = D(value)
    except (InvalidOperation, ValueError):
        raise ExecutionError('invalid_' + name, f'{name} must be a valid decimal.') from None
    if not n.is_finite() or n <= 0:
        raise ExecutionError('invalid_' + name, f'{name} must be finite and strictly positive.')
    return n


class AggregateTradeTape:
    """Bounded, immutable-enough recorded-price tape with explicit coverage.

    Records: asset, time_ms, aggregate_id, price (decimal text). Coverage: asset,
    start_ms inclusive, end_ms exclusive, verified=True, source_id. Suspect gaps
    use the same half-open bounds. Equal timestamps sort by aggregate_id.
    """
    @accounting_context
    def __init__(self, records, coverage, suspect_gaps=()):
        self.records, self.times, self.coverage, self.gaps = {}, {}, defaultdict(list), defaultdict(list)
        for c in coverage:
            if c.get('verified') is not True:
                raise ExecutionError('unverified_coverage', 'Tape coverage must be explicitly verified by the inventory.')
            a, b = _integer(c['start_ms'], 'coverage_start'), _integer(c['end_ms'], 'coverage_end')
            if b <= a:
                raise ExecutionError('invalid_coverage', 'Coverage end must follow its start.')
            if not c.get('source_id'):
                raise ExecutionError('missing_coverage_source', 'Coverage requires a provenance source_id.')
            self.coverage[c['asset']].append((a, b, c['source_id']))
        for asset in self.coverage:
            self.coverage[asset].sort()
        for c in suspect_gaps:
            a, b = _integer(c['start_ms'], 'gap_start'), _integer(c['end_ms'], 'gap_end')
            if b <= a:
                raise ExecutionError('invalid_gap', 'Gap end must follow its start.')
            self.gaps[c['asset']].append((a, b))
        grouped = defaultdict(list)
        seen = {}
        for r in records:
            asset = r['asset']
            t, aid = _integer(r['time_ms'], 'trade_time'), _integer(r['aggregate_id'], 'aggregate_id')
            price = _positive(r['price'], 'trade_price')
            key = (asset, aid)
            old = seen.get(key)
            if old is not None:
                if old != (t, price):
                    raise ExecutionError('conflicting_trade_id', 'An aggregate trade ID has conflicting timestamp/price.')
                continue
            seen[key] = (t, price)
            if not any(a <= t < b for a, b, _ in self.coverage.get(asset, ())):
                raise ExecutionError('trade_outside_coverage', 'A supplied trade is outside authenticated tape coverage.')
            grouped[asset].append(dict(asset=asset, time_ms=t, aggregate_id=aid, price=price,
                                      source_id=r.get('source_id')))
        for asset, rows in grouped.items():
            rows.sort(key=lambda r: (r['time_ms'], r['aggregate_id']))
            self.records[asset] = rows
            self.times[asset] = [r['time_ms'] for r in rows]

    def first_after(self, asset, effective_ms):
        """Private execution selection; callers must not expose this to decisions."""
        _integer(effective_ms, 'effective_time')
        regions = self.coverage.get(asset, ())
        matching = [c for c in regions if c[0] <= effective_ms < c[1]]
        if not matching:
            code = 'sample_boundary' if regions and effective_ms >= max(c[1] for c in regions) else 'missing_partition'
            raise ExecutionError(code, f'No verified {asset} tape covers effective submission; use an overlapping recorded sample.')
        rows = self.records.get(asset, ())
        index = bisect_right(self.times.get(asset, ()), effective_ms)
        if index >= len(rows):
            raise ExecutionError('sample_boundary', 'No later trade is available before the recorded sample ends; no minute fallback is permitted.')
        row = rows[index]
        # Merge only touching/overlapping verified intervals. A quiet interval in
        # such coverage is admissible; any uncovered interval remains an error.
        reached = max(c[1] for c in matching)
        sources = {c[2] for c in matching}
        for a, b, source in regions:
            if a <= reached and b > reached:
                reached = b
                sources.add(source)
        if row['time_ms'] >= reached:
            raise ExecutionError('unknown_interval', 'The next trade lies beyond an unknown interval; do not bridge missing data.')
        if any(a <= row['time_ms'] and b > effective_ms for a, b in self.gaps.get(asset, ())):
            raise ExecutionError('suspect_gap', 'The effective-submission-to-fill interval intersects a suspect data gap.')
        return dict(row, coverage_source_ids=sorted(sources))


class ExecutionTool:
    """Direct, local request/status interface; no approval or network layer.

    submit() records intent at the CURRENT observation time and returns pending.
    submission_time_ms MUST equal observation_time_ms + decision_tool_elapsed_ms;
    effective time adds additional_execution_delay_ms exactly once. advance_to()
    progresses both historical events and pending fills. Delays here are scripted
    verification inputs, never claimed as measured model latency.

    A stable request ID belongs to this one account/run. Identical repeats return
    existing status, including errors; conflicting contents never alter it. This
    in-process store supports uncertain response/status lookup; cross-process
    crash durability is intentionally not a production claim.
    """
    def __init__(self, engine, *, account, run_id, tape, start_ms, end_ms, events=(), source_links=None,
                 before_source=None, native_observer=None, execution_label='scripted_monitor_reduction'):
        self.engine, self.account, self.run_id, self.tape = engine, account, run_id, tape
        self.start_ms = start_ms
        self.current_time_ms = _integer(start_ms, 'start_time')
        self.end_ms = _integer(end_ms, 'end_time')
        if self.end_ms <= start_ms:
            raise ExecutionError('invalid_native_coverage', 'end_ms is the exclusive end of verified native source/funding/minute data and must exceed start_ms.')
        self.source_links = deepcopy(source_links or {})
        self.before_source, self.native_observer = before_source, native_observer
        self.execution_label = execution_label
        self.receipts, self._fingerprints, self._pending = {}, {}, []
        self._sequence = 0
        self._events = defaultdict(list)
        self._event_times = []
        self.price_times = {a: engine.price_time_ms for a in engine.prices}
        self.price_sources = {a: 'ordinary_minute_or_seed' for a in engine.prices}
        for event in events:
            t = _integer(event['time_ms'], 'event_time')
            if t < start_ms or t >= end_ms or event['kind'] not in ('funding', 'mark', 'source'):
                raise ExecutionError('invalid_event', 'Events must be funding/mark/source inside [start_ms, end_ms).')
            if event['kind'] == 'mark' and t % 60000:
                raise ExecutionError('invalid_mark_clock', 'Ordinary marks must stay on the existing minute clock.')
            self._events[t].append(deepcopy(event))
        # Supply a complete minute calendar, including initially flat spans:
        # an intervention can prevent a baseline liquidation and keep exposure
        # alive there. Skip unused flat marks only at runtime.
        expected = set(range((start_ms // 60000 + 1) * 60000, end_ms, 60000))
        available = {t for t, group in self._events.items() if any(e['kind'] == 'mark' for e in group)}
        if expected - available:
            raise ExecutionError('incomplete_minute_calendar', f'Missing {len(expected-available)} ordinary minute marks inside native coverage.')
        if any(sum(e['kind'] == 'mark' for e in group) > 1 for group in self._events.values()):
            raise ExecutionError('duplicate_minute_mark', 'Provide one atomic all-asset minute mark per timestamp.')
        self._event_times = sorted(self._events)
        self._cursor = 0

    @accounting_context
    def _state(self):
        s = dict(self.engine.snapshot(), peak_equity=self.engine.peak_equity)
        s.update(boundary=self.engine.peak_equity * D('.9'),
                 signed_room=s['equity'] - self.engine.peak_equity * D('.9'),
                 drawdown=(self.engine.peak_equity-s['equity'])/self.engine.peak_equity)
        return serial(s)

    def _valuations(self):
        return {a: dict(price=str(p), time_ms=self.price_times.get(a), source=self.price_sources.get(a))
                for a, p in self.engine.prices.items()}

    def _position(self, leg_id):
        l = self.engine.legs.get(leg_id)
        if l is None:
            return None
        return serial(dict(l, source_links=self.source_links.get(leg_id, [])))

    def status(self, request_id):
        if not isinstance(request_id, str) or request_id not in self.receipts:
            return dict(status='error', error_code='unknown_request', message='No request with that ID exists in this account/run.')
        return deepcopy(self.receipts[request_id])

    @accounting_context
    def submit(self, *, request_id, account, run_id, leg_id, observation_time_ms,
               submission_time_ms, decision_tool_elapsed_ms, additional_execution_delay_ms=0,
               quantity=None, full_close=False, latency_kind='scripted_verification_delay'):
        raw = dict(account=account, run_id=run_id, leg_id=leg_id, observation_time_ms=observation_time_ms,
                   submission_time_ms=submission_time_ms, decision_tool_elapsed_ms=decision_tool_elapsed_ms,
                   additional_execution_delay_ms=additional_execution_delay_ms,
                   quantity=quantity, full_close=full_close)
        # repr supports malformed objects without JSON encoding errors and is
        # exact about submitted types. Decimal text spellings are intentionally
        # part of request identity, so a conflicting retry is actionable.
        fingerprint = repr(tuple((k, type(v).__name__, repr(v)) for k, v in raw.items()))
        if not isinstance(request_id, str) or not request_id.strip():
            return dict(status='error', error_code='invalid_request_id', message='Supply a nonempty stable string request_id.')
        if request_id in self.receipts:
            if self._fingerprints[request_id] == fingerprint:
                return self.status(request_id)
            return dict(status='error', request_id=request_id, error_code='request_id_conflict',
                        message='This ID already names different contents. Retrieve its status or use a new ID.')
        receipt = dict(request_id=request_id, account=account, run_id=run_id, leg_id=leg_id,
                       status='pending', requested_quantity=str(quantity) if quantity is not None else None,
                       full_close=full_close, filled_quantity='0', fee='0', observation_time_ms=observation_time_ms,
                       submission_time_ms=submission_time_ms, decision_tool_elapsed_ms=decision_tool_elapsed_ms,
                       additional_execution_delay_ms=additional_execution_delay_ms,
                       latency_kind=latency_kind, additional_slippage='0',
                       commission_rate=str(self.engine.rate), execution_price_approximation='first_recorded_aggregate_trade_full_fill')
        self._fingerprints[request_id], self.receipts[request_id] = fingerprint, receipt
        try:
            if account != self.account or run_id != self.run_id:
                raise ExecutionError('wrong_account_run', 'Use the account/run bound to this tool instance.')
            if not isinstance(leg_id, str) or not leg_id:
                raise ExecutionError('invalid_position_id', 'leg_id must identify an existing constituent position.')
            if type(full_close) is not bool or (full_close and quantity is not None) or (not full_close and quantity is None):
                raise ExecutionError('invalid_action', 'Supply positive quantity OR full_close=True, exclusively.')
            q = None if full_close else _positive(quantity, 'quantity')
            observed = _integer(observation_time_ms, 'observation_time')
            submitted = _integer(submission_time_ms, 'submission_time')
            elapsed = _integer(decision_tool_elapsed_ms, 'decision_tool_elapsed')
            delay = _integer(additional_execution_delay_ms, 'execution_delay')
            if observed != self.current_time_ms:
                raise ExecutionError('stale_observation', 'Advance to and observe the current clock; retrospective submissions are unsupported.')
            if submitted != observed + elapsed:
                raise ExecutionError('inconsistent_timing', 'submission_time_ms must equal observation_time_ms + decision_tool_elapsed_ms; count latency once.')
            if self._cursor < len(self._event_times) and self._event_times[self._cursor] <= observed:
                raise ExecutionError('clock_not_advanced', 'Call advance_to(observation_time_ms) to process ordinary events before observing.')
            l = self.engine.legs.get(leg_id)
            if l is None:
                raise ExecutionError('unknown_position', 'The constituent position does not exist in this account/run.')
            if not l['qty']:
                raise ExecutionError('position_already_closed', 'The matching position is already flat; there is nothing to reduce.')
            if q is not None and q > abs(l['qty']):
                raise ExecutionError('quantity_exceeds_holding', 'Requested quantity exceeds this constituent holding; request its available quantity or full_close.')
            receipt.update(effective_submission_time_ms=submitted+delay, side=l['side'], asset=l['asset'],
                           observed_position=self._position(leg_id), decision_account=self._state(),
                           decision_valuations=self._valuations(), constituent_source_links=self.source_links.get(leg_id, []))
            candidate = self.tape.first_after(l['asset'], submitted+delay)
            if candidate['time_ms'] >= self.end_ms:
                raise ExecutionError('native_sample_boundary', 'The fill would outlive verified source/funding/minute coverage; extend those existing inputs before execution.')
            # Candidate price/time are deliberately absent from the pending
            # receipt. They enter the output only after the clock reaches fill.
            heapq.heappush(self._pending, (candidate['time_ms'], self._sequence,
                                         request_id, candidate, q))
            self._sequence += 1
        except ExecutionError as exc:
            receipt.update(status='rejected', error_code=exc.code, message=str(exc),
                           completed_at_ms=self.current_time_ms, account_state=self._state())
        return self.status(request_id)

    def _notify_native(self, time_ms, kind, journal_start=None):
        if self.native_observer is None:
            return
        rows = self.engine.journal[journal_start:] if journal_start is not None else []
        # A settlement batch is atomic. Later maintenance records remain in
        # their existing native order, but intermediate funding rows do not.
        funding = [i for i, row in enumerate(rows) if row['event_type'] == 'funding']
        for i, row in enumerate(rows):
            if row['event_type'] == 'funding' and i != funding[-1]:
                continue
            self.native_observer(time_ms, deepcopy(row), row['event_type'])
        self.native_observer(time_ms, deepcopy(self.engine.snapshot()), kind)

    def _ordinary(self, time_ms):
        events = self._events[time_ms]
        if (time_ms != self.start_ms and not self.engine.snapshot()['gross']
                and all(e['kind'] == 'mark' for e in events)):
            return  # exactly the pilot's isolated flat-minute optimization
        funding = [f for e in events if e['kind'] == 'funding' for f in e['events']]
        if funding:
            before = len(self.engine.journal)
            self.engine.funding_batch(funding, time_ms)
            self._notify_native(time_ms, 'funding_batch', before)
        marks = [e for e in events if e['kind'] == 'mark']
        if len(marks) > 1:
            raise ExecutionError('duplicate_minute_mark', 'Provide one atomic all-asset minute mark, not independent asset marks.')
        for e in marks:
            before = len(self.engine.journal)
            self.engine.mark(time_ms, e['prices'], check_maintenance=self.native_observer is None)
            for asset in e['prices']:
                self.price_times[asset] = time_ms
                self.price_sources[asset] = 'ordinary_minute_open'
            if self.native_observer is not None:
                self._notify_native(time_ms, 'minute_mark')
                self.engine._maintenance(time_ms)
                self._notify_native(time_ms, 'post_maintenance', before)
        for e in sorted((e for e in events if e['kind'] == 'source'), key=lambda x: x.get('source_sequence', x['instruction'].get('source_sequence', 0))):
            if self.before_source is not None:
                self.before_source(time_ms, deepcopy(e['instruction']))
            before = len(self.engine.journal)
            self.engine.instruction(e['instruction'], time_ms)
            self._notify_native(time_ms, 'source_instruction', before)

    @accounting_context
    def _fill(self, request_id, candidate, quantity):
        receipt = self.receipts[request_id]
        time_ms, leg_id, asset = candidate['time_ms'], receipt['leg_id'], candidate['asset']
        l = self.engine.legs[leg_id]
        before = self._position(leg_id)
        # If source/maintenance has already closed it, do not manufacture a
        # discretionary quote refresh or execution for the stale target.
        if not l['qty']:
            receipt.update(status='rejected', error_code='position_closed_while_pending',
                           message='Source action or maintenance closed the target while this request waited.',
                           completed_at_ms=time_ms, remaining_position=before, account_state=self._state())
            return
        if l['simulated_episodes'] != receipt['observed_position']['simulated_episodes']:
            receipt.update(status='rejected', error_code='position_episode_changed',
                           message='The original position closed and a new episode opened while pending; submit a fresh request.',
                           completed_at_ms=time_ms, remaining_position=before, account_state=self._state())
            return
        if quantity is not None and quantity > abs(l['qty']):
            receipt.update(status='rejected', error_code='quantity_exceeds_current_holding',
                           message='Holdings shrank while pending; no clipping, reversal or over-close was performed. Submit a new request.',
                           completed_at_ms=time_ms, remaining_position=before, account_state=self._state())
            return
        prices = dict(self.engine.prices)
        prices[asset] = candidate['price']
        self.price_times[asset] = time_ms
        self.price_sources[asset] = f"aggregate_trade:{candidate['aggregate_id']}"
        self.engine.mark(time_ms, prices)  # existing maintenance has priority
        receipt['execution_valuations'] = self._valuations()
        receipt['mixed_valuation_times'] = len({v['time_ms'] for v in self._valuations().values()}) > 1
        if not l['qty']:
            receipt.update(status='rejected', error_code='maintenance_closed_at_execution_mark',
                           message='Existing maintenance closed holdings at the execution quote before discretionary execution.',
                           completed_at_ms=time_ms, remaining_position=self._position(leg_id), account_state=self._state())
            return
        fraction = D(1) if quantity is None or quantity == abs(l['qty']) else quantity/abs(l['qty'])
        row = self.engine._reduce(l, fraction, time_ms, 'intervention', self.execution_label,
                                  dict(request_id=request_id, source_links=receipt['constituent_source_links']))
        self.engine._maintenance(time_ms)
        receipt.update(status='filled', filled_quantity=str(abs(row['quantity_delta'])),
                       execution_time_ms=time_ms, execution_price=str(candidate['price']),
                       aggregate_id=candidate['aggregate_id'], recorded_trade_source_id=candidate['source_id'],
                       coverage_source_ids=candidate['coverage_source_ids'], fee=str(row['commission_delta']),
                       realised_pnl=str(row['realised_delta']), position_before_execution=before,
                       remaining_position=self._position(leg_id), account_state=self._state(),
                       effective_to_fill_ms=time_ms-receipt['effective_submission_time_ms'],
                       observation_to_fill_ms=time_ms-receipt['observation_time_ms'],
                       completed_at_ms=time_ms)

    @accounting_context
    def advance_to(self, time_ms):
        _integer(time_ms, 'advance_time')
        if time_ms > self.end_ms:
            raise ExecutionError('native_sample_boundary', 'Cannot advance beyond the declared native source/funding/minute coverage.')
        if time_ms < self.current_time_ms:
            raise ExecutionError('nonmonotonic_clock', 'The accounting clock cannot move backwards.')
        while True:
            ordinary = self._event_times[self._cursor] if self._cursor < len(self._event_times) else None
            pending = self._pending[0][0] if self._pending else None
            times = [t for t in (ordinary, pending) if t is not None]
            if not times or min(times) > time_ms:
                break
            t = min(times)
            self.current_time_ms = t
            if ordinary == t:
                self._ordinary(t)
                self._cursor += 1
            while self._pending and self._pending[0][0] == t:
                _, _, request_id, candidate, quantity = heapq.heappop(self._pending)
                self._fill(request_id, candidate, quantity)
        self.current_time_ms = time_ms
        return self._state()
