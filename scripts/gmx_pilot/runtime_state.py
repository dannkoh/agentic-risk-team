"""Durable local simulation state and bounded numerical-history output."""
from copy import deepcopy
from decimal import Decimal, localcontext
import hashlib
import json
import math
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .data import serial, sha
from .monitor_triggers import CounterState


def encode(value):
    """Explicit value types; checkpoints never deserialize executable objects."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError('Checkpoint decimals must be finite.')
        return {'type': 'decimal', 'value': str(value)}
    if isinstance(value, (tuple, set)):
        return {'type': type(value).__name__, 'value': [encode(x) for x in value]}
    if isinstance(value, list):
        return {'type': 'list', 'value': [encode(x) for x in value]}
    if isinstance(value, dict):
        return {'type': 'dict', 'value': [[encode(k), encode(v)] for k, v in value.items()]}
    if value is None or isinstance(value, (str, bool, int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError('Checkpoint floats must be finite.')
        return {'type': 'scalar', 'value': value}
    raise TypeError(f'Unsupported checkpoint type: {type(value).__name__}')


def decode(value):
    if not isinstance(value, dict) or set(value) != {'type', 'value'}:
        raise ValueError('Malformed checkpoint value.')
    kind, body = value['type'], value['value']
    if kind == 'decimal':
        result = Decimal(body)
        if not isinstance(body, str) or not result.is_finite():
            raise ValueError('Checkpoint decimals must be finite decimal text.')
        return result
    if kind == 'scalar':
        if body is not None and not isinstance(body, (str, bool, int, float)):
            raise ValueError('Malformed checkpoint scalar.')
        if isinstance(body, float) and not math.isfinite(body):
            raise ValueError('Checkpoint floats must be finite.')
        return body
    if not isinstance(body, list):
        raise ValueError('Checkpoint collections must contain an encoded list.')
    if kind == 'dict':
        result = {}
        for key, item in body:
            key = decode(key)
            if key in result:
                raise ValueError('Duplicate checkpoint mapping key.')
            result[key] = decode(item)
        return result
    if kind == 'list': return [decode(x) for x in body]
    if kind == 'tuple': return tuple(decode(x) for x in body)
    if kind == 'set': return set(decode(x) for x in body)
    raise ValueError('Unknown checkpoint value type')


TOOL_STATE = ('current_time_ms', '_cursor', '_sequence', 'source_links', 'receipts',
              '_fingerprints', '_pending', 'price_times', 'price_sources')


def execution_checkpoint(tool):
    engine = {k: v for k, v in vars(tool.engine).items()
              if k not in ('_active_cache', '_money_cache')}
    return dict(account=tool.account, run_id=tool.run_id, start_ms=tool.start_ms, end_ms=tool.end_ms,
                engine=encode(engine), tool=encode({k: getattr(tool, k) for k in TOOL_STATE}))


def restore_execution(tool, checkpoint):
    expected = dict(account=tool.account, run_id=tool.run_id, start_ms=tool.start_ms, end_ms=tool.end_ms)
    if any(checkpoint[k] != v for k, v in expected.items()):
        raise ValueError('Checkpoint belongs to different account/run/native coverage.')
    # Decode/validate both before changing either live object. A broken pending
    # queue must not leave the caller with a half-restored financial ledger.
    engine_state, tool_state = decode(checkpoint['engine']), decode(checkpoint['tool'])
    if not isinstance(engine_state, dict) or not isinstance(tool_state, dict) or set(tool_state) != set(TOOL_STATE):
        raise ValueError('Checkpoint is missing required execution state.')
    expected_engine = set(vars(tool.engine)) - {'_active_cache', '_money_cache'}
    if set(engine_state) != expected_engine:
        raise ValueError('Checkpoint is missing required accounting state or uses a different engine schema.')
    if not tool.start_ms <= tool_state['current_time_ms'] <= tool.end_ms:
        raise ValueError('Checkpoint clock is outside native coverage.')
    if type(tool_state['_cursor']) is not int or not 0 <= tool_state['_cursor'] <= len(tool._event_times):
        raise ValueError('Checkpoint cursor is outside the native event calendar.')
    tool.engine.__dict__.update(engine_state)
    tool.engine._active_cache = tool.engine._money_cache = None
    tool.__dict__.update(tool_state)
    return tool


class ReviewSchedule:
    """Use the verified concern acknowledgement algorithm on the evolving path."""
    def __init__(self, start_ms, capital, *, interval_ms=7200000, entry='0.06',
                 step='0.02', recovery='0.04', skip_flat=True, reflection_anchor_ms=0):
        if type(start_ms) is not int or start_ms < 0:
            raise ValueError('Start must be nonnegative integer epoch milliseconds.')
        if type(interval_ms) is not int or interval_ms <= 0:
            raise ValueError('Review interval must be positive integer milliseconds.')
        if type(reflection_anchor_ms) is not int or not 0 <= reflection_anchor_ms < 86400000:
            raise ValueError('Reflection anchor must be milliseconds into the UTC day.')
        if not Decimal(capital).is_finite() or Decimal(capital) <= 0:
            raise ValueError('Initial peak must be finite and positive.')
        if not Decimal(0) <= Decimal(recovery) < Decimal(entry) or Decimal(step) <= 0:
            raise ValueError('Require 0 <= recovery < entry and positive deterioration step.')
        self.counter = CounterState(dict(id='configured', entry=entry, step=step,
                                        recovery=recovery, alerts=True), skip_flat)
        self.peak = Decimal(capital)
        self.interval_ms = interval_ms
        self.next_schedule = (start_ms // interval_ms + 1) * interval_ms
        day = (start_ms - reflection_anchor_ms) // 86400000 + 1
        self.next_reflection = day * 86400000 + reflection_anchor_ms
        self.pending = {}
        self.reflections = []
        self.delivered = set()

    def observe(self, time_ms, state, kind, *, scheduled=False, engine_peak=None):
        with localcontext() as context:
            context.prec = 90
            equity, gross = Decimal(state['equity']), Decimal(state['gross'])
            self.peak = max(self.peak, equity, Decimal(engine_peak) if engine_peak is not None else self.peak)
            point = dict(time_ms=time_ms, equity=str(equity), gross=str(gross),
                         running_peak=str(self.peak), _dd=(self.peak-equity)/self.peak,
                         _gross=gross, observation_kind=kind,
                         valuation_time_ms=state.get('valuation_time_ms'))
            self.counter.observe(point, scheduled=scheduled, native=not scheduled)
            if time_ms in self.counter.calls and time_ms not in self.delivered:
                self.pending[time_ms] = deepcopy(self.counter.calls[time_ms])

    def timers(self, time_ms, state, engine_peak):
        if time_ms == self.next_schedule:
            self.observe(time_ms, state, 'scheduled', scheduled=True, engine_peak=engine_peak)
            self.next_schedule += self.interval_ms
        if time_ms == self.next_reflection:
            self.reflections.append(time_ms)
            self.next_reflection += 86400000

    def take_review(self, time_ms):
        times = sorted(t for t in self.pending if t <= time_ms)
        if not times: return None
        calls = [dict(self.pending.pop(t)) for t in times]
        for call in calls:
            call['reasons'] = sorted(call['reasons'])
        self.delivered.update(times)
        return dict(requested_times_ms=times, reasons=sorted(set().union(*(x['reasons'] for x in calls))),
                    delayed_or_coalesced=len(times) > 1 or times[0] < time_ms,
                    original_triggers=serial(calls))

    def checkpoint(self):
        return encode({**{k: v for k, v in vars(self).items() if k != 'counter'},
                       'counter_state': vars(self.counter)})

    def restore(self, checkpoint):
        state = decode(checkpoint)
        self.counter.__dict__.update(state.pop('counter_state'))
        self.__dict__.update(state)


class HistoryWriter:
    """SQLite outbox + immutable Parquet parts; a crash cannot lose a committed row.

    Outbox/checkpoint writes share EvidenceStore.transaction(). Part names depend
    on durable row IDs: a crash after file publication safely reuses that part.
    """
    def __init__(self, store, directory, batch_rows=2048):
        if type(batch_rows) is not int or batch_rows <= 0:
            raise ValueError('History batch_rows must be a positive integer.')
        self.store, self.root, self.batch_rows = store, Path(directory).resolve(), batch_rows
        self.root.mkdir(parents=True, exist_ok=True)
        # execute(), unlike executescript(), never implicitly commits a caller's
        # transaction while installing the outbox tables.
        for statement in ['''CREATE TABLE IF NOT EXISTS history_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
                family TEXT NOT NULL, record_key TEXT NOT NULL UNIQUE, row_json TEXT NOT NULL)''',
            '''CREATE TABLE IF NOT EXISTS history_parts (
                path TEXT PRIMARY KEY, family TEXT NOT NULL, first_id INTEGER, last_id INTEGER,
                rows INTEGER NOT NULL, sha256 TEXT NOT NULL)''',
            '''CREATE TABLE IF NOT EXISTS history_keys (
                record_key TEXT PRIMARY KEY, run_id TEXT NOT NULL,
                family TEXT NOT NULL, payload_sha256 TEXT NOT NULL)''']:
            store.connection.execute(statement)

    def append(self, family, run_id, record_key, row):
        if family not in ('accounts', 'pre_trade', 'journal', 'fills'):
            raise ValueError('Unknown numerical-history family.')
        if not isinstance(record_key, str) or not record_key:
            raise ValueError('History rows require a stable nonempty record key.')
        at = row.get('time_ms', row.get('observation_time_ms'))
        if type(at) is not int or at < 0:
            raise ValueError('History rows require integer UTC epoch milliseconds.')
        payload = json.dumps(serial(dict(row, run_id=run_id)), sort_keys=True, allow_nan=False)
        fingerprint = hashlib.sha256(payload.encode()).hexdigest()
        con = self.store.connection
        with self.store.transaction():
            previous = con.execute('SELECT run_id,family,payload_sha256 FROM history_keys WHERE record_key=?', (record_key,)).fetchone()
            if previous:
                if tuple(previous) != (run_id, family, fingerprint):
                    raise ValueError('History record key conflicts with its previously committed contents.')
                return False
            con.execute('INSERT INTO history_keys VALUES(?,?,?,?)', (record_key, run_id, family, fingerprint))
            con.execute('INSERT INTO history_outbox(run_id,family,record_key,row_json) VALUES(?,?,?,?)',
                        (run_id, family, record_key, payload))
            return True

    def flush(self, force=False):
        con = self.store.connection
        if con.in_transaction:
            raise ValueError('Publish history only after its outbox/checkpoint transaction commits.')
        for family in ('accounts', 'pre_trade', 'journal', 'fills'):
            while True:
                rows = con.execute('SELECT id,row_json FROM history_outbox WHERE family=? ORDER BY id LIMIT ?',
                                   (family, self.batch_rows)).fetchall()
                if not rows or (not force and len(rows) < self.batch_rows): break
                first, last = rows[0][0], rows[-1][0]
                folder = self.root / family
                folder.mkdir(exist_ok=True)
                path = folder / f'part-{first:012d}-{last:012d}.parquet'
                # JSON keeps heterogeneous event/state fields exact; useful IDs
                # and time are projected columns for predicate pushdown.
                records = []
                for index, payload in rows:
                    r = json.loads(payload)
                    records.append(dict(record_id=index, run_id=r['run_id'],
                        time_ms=r.get('time_ms', r.get('observation_time_ms')),
                        record_json=payload))
                table = pa.Table.from_pylist(records)
                if path.exists():
                    if not pq.ParquetFile(path).read().equals(table):
                        raise ValueError('Published history part conflicts with durable outbox.')
                else:
                    temp = path.with_suffix('.parquet.tmp')
                    pq.write_table(table, temp, compression='zstd')
                    with temp.open('rb') as written:
                        os.fsync(written.fileno())
                    temp.replace(path)
                    directory_fd = os.open(folder, os.O_RDONLY)
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
                with self.store.transaction():
                    con.execute('INSERT OR IGNORE INTO history_parts VALUES(?,?,?,?,?,?)',
                                (str(path), family, first, last, len(rows), sha(path)))
                    con.executemany('DELETE FROM history_outbox WHERE id=?', [(r[0],) for r in rows])

    def records(self, family, run_id, *, through_ms):
        """Trusted bounded reader; never expose arbitrary paths to model SQL."""
        result = []
        for part in self.store.connection.execute('SELECT path,sha256 FROM history_parts WHERE family=? ORDER BY first_id', (family,)):
            path = Path(part[0])
            if sha(path) != part[1]: raise ValueError('Numerical history checksum mismatch.')
            for row in pq.ParquetFile(path).read().to_pylist():
                if row['run_id'] == run_id and row['time_ms'] <= through_ms:
                    result.append(json.loads(row['record_json']))
        for payload, in self.store.connection.execute('SELECT row_json FROM history_outbox WHERE family=? AND run_id=? ORDER BY id', (family, run_id)):
            row = json.loads(payload)
            if row.get('time_ms', row.get('observation_time_ms')) <= through_ms: result.append(row)
        return result
