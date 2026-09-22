"""Persistent, time-eligible research evidence; no trading decisions live here.

The writer owns the on-disk SQLite connection. Model-authored SQL only reaches a
separate in-memory database containing already eligible rows, with an authorizer
that permits SELECT and built-in calculations. Timestamps are simulated UTC epoch
milliseconds. Money/quantity values retain decimal text; SQLite arithmetic is
floating point and must not replace the Decimal accounting engine.
"""
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import time


class EvidenceError(ValueError):
    """Invalid evidence identity, chronology, scope or query."""


def _json_default(value):
    if isinstance(value, (Decimal, Path)):
        return str(value)
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f'Cannot persist {type(value).__name__} as ordinary JSON')


def _json(value):
    return json.dumps(value, default=_json_default, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _ms(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise EvidenceError('Times must be nonnegative integer UTC epoch milliseconds')
    return value


def _identity(value, name):
    if not isinstance(value, str) or not value:
        raise EvidenceError(f'{name} must be a nonempty string')
    return value


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
 run_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL, policy_id TEXT NOT NULL,
 scenario_id TEXT NOT NULL, account TEXT NOT NULL, condition TEXT NOT NULL,
 metadata_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews (
 review_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
 observation_time_ms INTEGER NOT NULL, availability_time_ms INTEGER NOT NULL,
 reason_json TEXT NOT NULL, equity TEXT, drawdown TEXT, room TEXT,
 full_state_json TEXT NOT NULL, state_reference TEXT);
CREATE INDEX IF NOT EXISTS review_time ON reviews(run_id, availability_time_ms);
CREATE TABLE IF NOT EXISTS review_positions (
 review_id TEXT NOT NULL REFERENCES reviews(review_id), position_id TEXT NOT NULL,
 asset TEXT, direction TEXT, quantity TEXT, dollar_size TEXT, entry_price TEXT,
 unrealised_pnl TEXT, position_json TEXT NOT NULL,
 PRIMARY KEY(review_id, position_id));
CREATE TABLE IF NOT EXISTS requests (
 request_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
 review_id TEXT NOT NULL REFERENCES reviews(review_id), submission_time_ms INTEGER NOT NULL,
 effective_time_ms INTEGER NOT NULL, request_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS actions (
 action_id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES requests(request_id),
 availability_time_ms INTEGER NOT NULL, status TEXT NOT NULL,
 receipt_json TEXT NOT NULL, sequence INTEGER NOT NULL UNIQUE);
CREATE INDEX IF NOT EXISTS action_time ON actions(request_id, availability_time_ms, sequence);
CREATE TABLE IF NOT EXISTS outcomes (
 outcome_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
 review_id TEXT REFERENCES reviews(review_id), request_id TEXT REFERENCES requests(request_id),
 measurement TEXT NOT NULL, value_json TEXT NOT NULL, units TEXT NOT NULL,
 period_start_ms INTEGER NOT NULL, period_end_ms INTEGER NOT NULL,
 availability_time_ms INTEGER NOT NULL, evidence_json TEXT NOT NULL,
 provenance TEXT NOT NULL, alternative_run_id TEXT REFERENCES runs(run_id),
 incomplete_follow_up INTEGER NOT NULL, evidence_refs_json TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS outcome_time ON outcomes(run_id, availability_time_ms);
CREATE TABLE IF NOT EXISTS notes (
 note_id TEXT NOT NULL, revision INTEGER NOT NULL, run_id TEXT NOT NULL REFERENCES runs(run_id),
 text TEXT NOT NULL, availability_time_ms INTEGER NOT NULL, evidence_refs_json TEXT NOT NULL,
 supersedes_revision INTEGER, tags_json TEXT NOT NULL, status TEXT,
 PRIMARY KEY(note_id, revision));
CREATE INDEX IF NOT EXISTS note_time ON notes(run_id, availability_time_ms);
CREATE TABLE IF NOT EXISTS tool_traces (
 trace_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
 review_id TEXT REFERENCES reviews(review_id), tool_name TEXT NOT NULL,
 started_time_ms INTEGER NOT NULL, availability_time_ms INTEGER NOT NULL,
 arguments_json TEXT NOT NULL, result_json TEXT NOT NULL, error TEXT,
 evidence_refs_json TEXT NOT NULL DEFAULT '[]', interpretation INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS checkpoints (
 run_id TEXT PRIMARY KEY REFERENCES runs(run_id), revision INTEGER NOT NULL,
 state_json TEXT NOT NULL);
"""


FIELD_DESCRIPTIONS = {
    'runs': 'Explicit simulation identities. Related capital scenarios and policies are not independent experience.',
    'reviews': 'Observation/availability times are simulated UTC epoch ms; equity and room are USDT decimal text; drawdown is a fraction of the preserved running peak. full_state_json contains only the state recorded at this review.',
    'review_positions': 'Signed quantity in underlying asset units; dollar_size and unrealised_pnl in USDT; entry_price in USDT per unit. position_json preserves constituent/source links and original collateral when supplied.',
    'requests': 'Immutable submitted request, submission/effective UTC epoch ms. status and receipt_json describe the latest separately available action status, never a future receipt.',
    'actions': 'Append-only request status/receipt history. availability_time_ms governs visibility separately from its earlier review. sequence orders same-time statuses.',
    'outcomes': 'Measured evidence, with explicit units, observed start/end ms and availability ms; incomplete_follow_up flags a partial measurement. observed means the identified simulation trajectory, not original GMX or live trading. alternative_replay explicitly identifies its alternative run.',
    'notes': 'Free-form interpretation, immutable revisions and evidence references. Earlier revisions remain queryable. is_current_revision is relative to this eligible/frozen surface. Explicit frozen selections retain approved note content after private time/scope validation of their support; references to hidden interpretations remain opaque and do not grant query access.',
    'tool_traces': 'Completed investigation/tool results become available at their availability time; failed calls retain errors. Arguments/results are JSON, not executed code. Supporting references govern visibility. interpretation=1 marks proposed/learned interpretation, excluded from frozen and no-note readers even when no note was successfully saved.',
    'evidence_refs': 'Only references to records present in this eligible snapshot. Ref syntax: review:id, request:id, action:id, outcome:id, note:id:revision, tool:id.',
}


class EvidenceStore:
    """One ordinary persistent SQLite store, with transactional/idempotent writers."""

    def __init__(self, path):
        self.path = str(path)
        if self.path != ':memory:':
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute('PRAGMA foreign_keys=ON')
        self._connection.execute('PRAGMA journal_mode=WAL')
        self._connection.execute('PRAGMA synchronous=FULL')
        self._connection.enable_load_extension(False)
        self._connection.executescript(_SCHEMA)
        if 'evidence_refs_json' not in {row['name'] for row in self._connection.execute('PRAGMA table_info(tool_traces)')}:
            self._connection.execute("ALTER TABLE tool_traces ADD COLUMN evidence_refs_json TEXT NOT NULL DEFAULT '[]'")
        if 'interpretation' not in {row['name'] for row in self._connection.execute('PRAGMA table_info(tool_traces)')}:
            self._connection.execute('ALTER TABLE tool_traces ADD COLUMN interpretation INTEGER NOT NULL DEFAULT 0')
        self._depth = 0

    def close(self):
        self._connection.close()

    @property
    def connection(self):
        """Trusted runner's writer connection, never a model-facing tool.

        A runner may add its numerical-history outbox to this same transaction.
        EligibleEvidence never retains a reference to this connection.
        """
        return self._connection

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()

    @contextmanager
    def transaction(self):
        """Group ledger checkpoint, request statuses and evidence atomically."""
        depth = self._depth
        savepoint = f'evidence_transaction_{depth}'
        self._connection.execute('BEGIN IMMEDIATE' if depth == 0 else f'SAVEPOINT {savepoint}')
        self._depth += 1
        try:
            yield self
        except BaseException:
            self._connection.execute('ROLLBACK' if depth == 0 else f'ROLLBACK TO {savepoint}')
            if depth:
                self._connection.execute(f'RELEASE {savepoint}')
            raise
        else:
            self._connection.execute('COMMIT' if depth == 0 else f'RELEASE {savepoint}')
        finally:
            self._depth -= 1

    def _insert(self, table, values, keys):
        # Table/column names are private constants; no model SQL reaches here.
        where = ' AND '.join(f'{key}=?' for key in keys)
        row = self._connection.execute(f'SELECT * FROM {table} WHERE {where}',
                                       [values[key] for key in keys]).fetchone()
        if row is not None:
            if any(row[key] != value for key, value in values.items()):
                raise EvidenceError(f'Conflicting retry for {table} identity {tuple(values[k] for k in keys)}')
            return dict(row)
        columns = ','.join(values)
        self._connection.execute(f'INSERT INTO {table} ({columns}) VALUES ({",".join("?" for _ in values)})',
                                 list(values.values()))
        return dict(values)

    def _run(self, run_id):
        row = self._connection.execute('SELECT * FROM runs WHERE run_id=?', (run_id,)).fetchone()
        if row is None:
            raise EvidenceError(f'Unknown run: {run_id}')
        return dict(row)

    def register_run(self, run_id, experiment_id, policy_id, scenario_id, account,
                     condition='development', metadata=None):
        values = dict(run_id=run_id, experiment_id=experiment_id, policy_id=policy_id,
                      scenario_id=scenario_id, account=account, condition=condition)
        for key, value in values.items():
            _identity(value, key)
        with self.transaction():
            return self._insert('runs', dict(values, metadata_json=_json(metadata or {})), ['run_id'])

    def record_review(self, review_id, run_id, observation_time_ms, reason, state,
                      *, availability_time_ms=None, state_reference=None):
        _identity(review_id, 'review_id')
        at = _ms(observation_time_ms)
        available = at if availability_time_ms is None else _ms(availability_time_ms)
        if available < at:
            raise EvidenceError('A review cannot be available before its observation')
        self._run(run_id)
        account = state.get('account', state)
        if not isinstance(account, dict):
            account = state
        risk = state.get('risk', account)
        pick = lambda obj, *keys: next((str(obj[k]) for k in keys if obj.get(k) is not None), None)
        values = dict(review_id=review_id, run_id=run_id, observation_time_ms=at,
                      availability_time_ms=available, reason_json=_json(reason),
                      equity=pick(account, 'equity'), drawdown=pick(risk, 'drawdown', 'drawdown_fraction'),
                      room=pick(risk, 'room', 'remaining_room', 'remaining_drawdown_room'),
                      full_state_json=_json(state), state_reference=state_reference)
        positions = state.get('positions', account.get('positions', []))
        if isinstance(positions, dict):
            positions = [dict(value, position_id=key) for key, value in positions.items()]
        with self.transaction():
            result = self._insert('reviews', values, ['review_id'])
            for i, position in enumerate(positions):
                key = position.get('position_id', position.get('leg_id', str(i)))
                direction = position.get('direction', position.get('side'))
                if direction in (1, -1):
                    direction = 'long' if direction == 1 else 'short'
                self._insert('review_positions', dict(
                    review_id=review_id, position_id=str(key), asset=position.get('asset'),
                    direction=direction, quantity=pick(position, 'quantity', 'qty'),
                    dollar_size=pick(position, 'dollar_size', 'notional', 'marked_notional'),
                    entry_price=pick(position, 'entry_price', 'entry'),
                    unrealised_pnl=pick(position, 'unrealised_pnl', 'unrealised'),
                    position_json=_json(position)), ['review_id', 'position_id'])
            return result

    def _require_ref(self, reference):
        prefix, separator, identifier = reference.partition(':')
        if not separator:
            raise EvidenceError(f'Invalid evidence reference: {reference}')
        tables = {'review': ('reviews', 'review_id', 'availability_time_ms'),
                  'request': ('requests', 'request_id', 'submission_time_ms'),
                  'action': ('actions', 'action_id', 'availability_time_ms'),
                  'outcome': ('outcomes', 'outcome_id', 'availability_time_ms'),
                  'tool': ('tool_traces', 'trace_id', 'availability_time_ms')}
        if prefix == 'note':
            note_id, sep, revision = identifier.rpartition(':')
            if not sep or not revision.isdigit():
                raise EvidenceError(f'Invalid note reference: {reference}')
            row = self._connection.execute('SELECT availability_time_ms FROM notes WHERE note_id=? AND revision=?',
                                           (note_id, int(revision))).fetchone()
        elif prefix in tables:
            table, key, clock = tables[prefix]
            row = self._connection.execute(f'SELECT {clock} FROM {table} WHERE {key}=?', (identifier,)).fetchone()
        else:
            raise EvidenceError(f'Unknown evidence reference kind: {prefix}')
        if row is None:
            raise EvidenceError(f'Missing supporting evidence: {reference}')
        return row[0]

    def _validate_references(self, references, at):
        refs = tuple(dict.fromkeys(references))
        for reference in refs:
            if self._require_ref(reference) > at:
                raise EvidenceError(f'Supporting evidence is not available yet: {reference}')
        return refs

    def record_request(self, request_id, run_id, review_id, submission_time_ms,
                       effective_time_ms, request):
        _identity(request_id, 'request_id')
        start, effective = _ms(submission_time_ms), _ms(effective_time_ms)
        review = self._connection.execute('SELECT * FROM reviews WHERE review_id=?', (review_id,)).fetchone()
        if review is None or review['run_id'] != run_id:
            raise EvidenceError('Request must refer to a review in its own run')
        if start < review['availability_time_ms'] or effective < start:
            raise EvidenceError('Request submission/effective times precede available review/submission')
        with self.transaction():
            return self._insert('requests', dict(request_id=request_id, run_id=run_id, review_id=review_id,
                submission_time_ms=start, effective_time_ms=effective, request_json=_json(request)), ['request_id'])

    def record_action(self, action_id, request_id, availability_time_ms, status, receipt):
        _identity(action_id, 'action_id')
        _identity(status, 'status')
        at = _ms(availability_time_ms)
        submitted = self._require_ref(f'request:{request_id}')
        if at < submitted:
            raise EvidenceError('Request status cannot precede submission')
        with self.transaction():
            old = self._connection.execute('SELECT sequence FROM actions WHERE action_id=?', (action_id,)).fetchone()
            sequence = old[0] if old else self._connection.execute('SELECT COALESCE(MAX(sequence),0)+1 FROM actions').fetchone()[0]
            return self._insert('actions', dict(action_id=action_id, request_id=request_id,
                availability_time_ms=at, status=status, receipt_json=_json(receipt), sequence=sequence), ['action_id'])

    def record_outcome(self, outcome_id, run_id, *, measurement, value, units,
                       period_start_ms, period_end_ms, availability_time_ms, evidence,
                       review_id=None, request_id=None, provenance='observed',
                       alternative_run_id=None, incomplete_follow_up=False, evidence_refs=()):
        _identity(outcome_id, 'outcome_id')
        _identity(measurement, 'measurement')
        _identity(units, 'units')
        run = self._run(run_id)
        start, end, at = map(_ms, (period_start_ms, period_end_ms, availability_time_ms))
        if not start <= end <= at:
            raise EvidenceError('Outcome period must end before it is available')
        if provenance not in ('observed', 'alternative_replay'):
            raise EvidenceError('Outcome provenance must be observed or alternative_replay')
        if (provenance == 'alternative_replay') != (alternative_run_id is not None):
            raise EvidenceError('Alternative outcomes must identify the alternative simulation run')
        if alternative_run_id is not None:
            alternative = self._run(alternative_run_id)
            if alternative_run_id == run_id or alternative['experiment_id'] != run['experiment_id']:
                raise EvidenceError('Alternative evidence must identify another run in this experiment')
        references = list(evidence_refs)
        for kind, identifier in (('review', review_id), ('request', request_id)):
            if identifier is not None:
                table, key = ('reviews', 'review_id') if kind == 'review' else ('requests', 'request_id')
                row = self._connection.execute(f'SELECT run_id FROM {table} WHERE {key}=?', (identifier,)).fetchone()
                if row is None or row[0] != run_id:
                    raise EvidenceError('Outcome links must belong to its own run')
                references.append(f'{kind}:{identifier}')
        refs = self._validate_references(references, at)
        with self.transaction():
            return self._insert('outcomes', dict(outcome_id=outcome_id, run_id=run_id,
                review_id=review_id, request_id=request_id, measurement=measurement,
                value_json=_json(value), units=units, period_start_ms=start, period_end_ms=end,
                availability_time_ms=at, evidence_json=_json(evidence), provenance=provenance,
                alternative_run_id=alternative_run_id, incomplete_follow_up=int(bool(incomplete_follow_up)),
                evidence_refs_json=_json(refs)), ['outcome_id'])

    def add_note(self, note_id, revision, run_id, text, availability_time_ms,
                 evidence_refs=(), supersedes_revision=None, tags=None, status=None):
        _identity(note_id, 'note_id')
        if not isinstance(text, str):
            raise EvidenceError('Note text must be a string')
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise EvidenceError('Note revision must be a positive integer')
        self._run(run_id)
        at = _ms(availability_time_ms)
        refs = self._validate_references(evidence_refs, at)
        with self.transaction():
            prior = self._connection.execute('SELECT * FROM notes WHERE note_id=? ORDER BY revision DESC LIMIT 1',
                                             (note_id,)).fetchone()
            retry = self._connection.execute('SELECT 1 FROM notes WHERE note_id=? AND revision=?', (note_id, revision)).fetchone()
            if not retry:
                if prior is None:
                    if revision != 1 or supersedes_revision is not None:
                        raise EvidenceError('First note revision must be 1 with no predecessor')
                elif (prior['run_id'] != run_id or revision != prior['revision'] + 1 or
                      supersedes_revision != prior['revision'] or at < prior['availability_time_ms']):
                    raise EvidenceError('Revision must supersede the latest revision in its run without travelling backward in time')
            return self._insert('notes', dict(note_id=note_id, revision=revision, run_id=run_id,
                text=text, availability_time_ms=at, evidence_refs_json=_json(refs),
                supersedes_revision=supersedes_revision, tags_json=_json(tags), status=status), ['note_id', 'revision'])

    def record_tool_trace(self, trace_id, run_id, tool_name, started_time_ms,
                          availability_time_ms, arguments, result, *, review_id=None,
                          error=None, evidence_refs=(), interpretation=False):
        self._run(run_id)
        _identity(trace_id, 'trace_id')
        start, at = _ms(started_time_ms), _ms(availability_time_ms)
        if at < start:
            raise EvidenceError('Tool completion cannot precede its start')
        refs = self._validate_references(evidence_refs, at)
        if type(interpretation) is not bool:
            raise EvidenceError('Interpretation must be an explicit boolean flag')
        if review_id is not None:
            row = self._connection.execute('SELECT run_id,availability_time_ms FROM reviews WHERE review_id=?', (review_id,)).fetchone()
            if row is None or row['run_id'] != run_id or row['availability_time_ms'] > start:
                raise EvidenceError('Tool trace must follow its own available review')
        with self.transaction():
            return self._insert('tool_traces', dict(trace_id=trace_id, run_id=run_id,
                review_id=review_id, tool_name=tool_name, started_time_ms=start,
                availability_time_ms=at, arguments_json=_json(arguments), result_json=_json(result),
                error=error, evidence_refs_json=_json(refs), interpretation=int(interpretation)), ['trace_id'])

    def save_checkpoint(self, run_id, state, *, expected_revision=None):
        self._run(run_id)
        with self.transaction():
            old = self._connection.execute('SELECT revision FROM checkpoints WHERE run_id=?', (run_id,)).fetchone()
            previous = old[0] if old else 0
            if expected_revision is not None and previous != expected_revision:
                raise EvidenceError('Checkpoint revision changed; refusing stale writer')
            revision = previous + 1
            self._connection.execute('INSERT INTO checkpoints VALUES (?,?,?) ON CONFLICT(run_id) DO UPDATE SET revision=excluded.revision,state_json=excluded.state_json',
                                     (run_id, revision, _json(state)))
            return revision

    def load_checkpoint(self, run_id):
        row = self._connection.execute('SELECT revision,state_json FROM checkpoints WHERE run_id=?', (run_id,)).fetchone()
        return None if row is None else dict(revision=row['revision'], state=json.loads(row['state_json']))

    def eligible(self, run_id, at_ms, *, shared_run_ids=(), alternative_run_ids=(),
                 learning=True, note_freeze=None, query_timeout_seconds=30):
        """Copy only eligible rows, never expose this store to model-authored SQL.

        Shared raw experience is deliberately allowlisted and must match the
        experiment/policy/capital scenario. Conditions may differ, allowing both
        formal comparison agents the same raw evidence. Only `learning` controls
        access to learned notes. A freeze maps note ids to their maximum permitted
        revisions; omitted notes are excluded, while ordinary evidence keeps aging.
        Selected note content is approved independently of supporting trace text:
        its entire support graph must still satisfy time/run permissions, but
        hidden interpretation text is never copied into the query surface.
        """
        at = _ms(at_ms)
        current = self._run(run_id)
        allowed = list(dict.fromkeys((run_id, *shared_run_ids)))
        identities = [self._run(identity) for identity in allowed]
        for other in identities:
            if any(other[key] != current[key] for key in ('experiment_id', 'policy_id', 'scenario_id')):
                raise EvidenceError('Shared raw history must match experiment, policy and capital scenario')
            if other['run_id'] != run_id and other['account'] == current['account']:
                raise EvidenceError('Other runs of this account are related simulations, not shared independent experience')
        alternatives = set(alternative_run_ids)
        for identity in alternatives:
            if self._run(identity)['experiment_id'] != current['experiment_id']:
                raise EvidenceError('Alternative evidence must belong to this experiment')
        if note_freeze is not None:
            for identity, revision in note_freeze.items():
                _identity(identity, 'frozen note id')
                if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
                    raise EvidenceError('Frozen revisions must be positive integers')
        placeholders = ','.join('?' for _ in allowed)
        rows = {'runs': identities}
        for table, clock in (('reviews', 'availability_time_ms'), ('requests', 'submission_time_ms'),
                             ('outcomes', 'availability_time_ms'), ('tool_traces', 'availability_time_ms')):
            rows[table] = [dict(row) for row in self._connection.execute(
                f'SELECT * FROM {table} WHERE run_id IN ({placeholders}) AND ({clock}<? OR ({clock}=? AND run_id=?))', (*allowed, at, at, run_id))]
        review_ids = {row['review_id'] for row in rows['reviews']}
        rows['requests'] = [row for row in rows['requests'] if row['review_id'] in review_ids]
        request_ids = {row['request_id'] for row in rows['requests']}
        rows['review_positions'] = []
        rows['actions'] = []
        if review_ids:
            rows['review_positions'] = [dict(row) for row in self._connection.execute(
                f'SELECT p.* FROM review_positions p JOIN reviews r USING(review_id) WHERE r.run_id IN ({placeholders}) AND (r.availability_time_ms<? OR (r.availability_time_ms=? AND r.run_id=?))', (*allowed, at, at, run_id))]
        if request_ids:
            rows['actions'] = [dict(row) for row in self._connection.execute(
                f'SELECT a.* FROM actions a JOIN requests q USING(request_id) WHERE q.run_id IN ({placeholders}) AND (a.availability_time_ms<? OR (a.availability_time_ms=? AND q.run_id=?)) ORDER BY a.availability_time_ms,a.sequence', (*allowed, at, at, run_id))
                if row['request_id'] in request_ids]
        rows['tool_traces'] = [row for row in rows['tool_traces']
                              if row['review_id'] is None or row['review_id'] in review_ids]
        refs = {}
        def add_ref(ref, row, clock='availability_time_ms'):
            refs[ref] = dict(evidence_ref=ref, availability_time_ms=row[clock])
        for kind, table, key, clock in [('review','reviews','review_id','availability_time_ms'),
                                      ('request','requests','request_id','submission_time_ms'),
                                      ('action','actions','action_id','availability_time_ms')]:
            for row in rows[table]:
                add_ref(f'{kind}:{row[key]}', row, clock)
        candidates = [('outcomes', f'outcome:{row["outcome_id"]}', row) for row in rows['outcomes']
                      if row['provenance'] == 'observed' or row['alternative_run_id'] in alternatives]
        candidates.extend(('tool_traces', f'tool:{row["trace_id"]}', row) for row in rows['tool_traces'])
        rows['outcomes'] = []
        rows['tool_traces'] = []
        rows['notes'] = []
        if learning:
            candidates.extend(('notes', f'note:{row["note_id"]}:{row["revision"]}', dict(row))
                for row in self._connection.execute(
                    f'SELECT * FROM notes WHERE run_id IN ({placeholders}) AND (availability_time_ms<? OR (availability_time_ms=? AND run_id=?)) ORDER BY revision', (*allowed, at, at, run_id)))
        # A frozen revision is an explicit content selection. Validate its full
        # provenance privately, including supporting interpretation records that
        # are deliberately not readable in the frozen comparison. This is not an
        # exception for arbitrary queries/outcomes copied from those hidden rows.
        permitted_support = set(refs)
        if learning and note_freeze is not None:
            unchecked = list(candidates)
            while unchecked:
                ready = [candidate for candidate in unchecked
                         if all(ref in permitted_support for ref in json.loads(candidate[2]['evidence_refs_json']))]
                if not ready:
                    break
                for candidate in ready:
                    permitted_support.add(candidate[1])
                    unchecked.remove(candidate)
        candidates = [candidate for candidate in candidates
                      if not (candidate[0] == 'tool_traces' and candidate[2]['interpretation']
                              and (not learning or note_freeze is not None))
                      and not (candidate[0] == 'notes' and note_freeze is not None
                               and candidate[2]['revision'] > note_freeze.get(candidate[2]['note_id'], 0))]
        # Dependency closure also protects notes/outcomes supported by other runs
        # or alternative evidence that the current reader was not permitted to see.
        while candidates:
            ready = [candidate for candidate in candidates
                     if (candidate[0] == 'notes' and note_freeze is not None
                         and candidate[1] in permitted_support)
                     or all(ref in refs for ref in json.loads(candidate[2]['evidence_refs_json']))]
            if not ready:
                break
            for candidate in ready:
                table, reference, row = candidate
                rows[table].append(row)
                add_ref(reference, row)
                candidates.remove(candidate)
        rows['evidence_refs'] = list(refs.values())
        return EligibleEvidence(rows, at, query_timeout_seconds=query_timeout_seconds)


class EligibleEvidence:
    """Isolated SELECT/calculation surface; contains no base-store connection."""

    def __init__(self, rows, at_ms, *, query_timeout_seconds=30):
        if query_timeout_seconds is not None and query_timeout_seconds <= 0:
            raise EvidenceError('Query timeout must be positive or explicitly disabled with None')
        self.at_ms = at_ms
        self.query_timeout_seconds = query_timeout_seconds
        self._connection = sqlite3.connect(':memory:')
        self._connection.row_factory = sqlite3.Row
        self._connection.enable_load_extension(False)
        self._connection.executescript(_SCHEMA)
        self._connection.execute('DROP TABLE checkpoints')
        self._connection.execute('ALTER TABLE requests ADD COLUMN status TEXT')
        self._connection.execute('ALTER TABLE requests ADD COLUMN receipt_json TEXT')
        self._connection.execute('ALTER TABLE notes ADD COLUMN is_current_revision INTEGER')
        self._connection.execute('CREATE TABLE evidence_refs(evidence_ref TEXT PRIMARY KEY, availability_time_ms INTEGER NOT NULL)')
        statuses = {}
        for row in rows['actions']:
            statuses[row['request_id']] = row
        latest_revision = {}
        for row in rows['notes']:
            latest_revision[row['note_id']] = max(row['revision'], latest_revision.get(row['note_id'], 0))
        for table, records in rows.items():
            for source in records:
                row = dict(source)
                if table == 'requests':
                    action = statuses.get(row['request_id'])
                    row.update(status=action['status'] if action else 'submitted',
                               receipt_json=action['receipt_json'] if action else None)
                elif table == 'notes':
                    row['is_current_revision'] = int(row['revision'] == latest_revision[row['note_id']])
                self._connection.execute(f'INSERT INTO {table} ({",".join(row)}) VALUES ({",".join("?" for _ in row)})', tuple(row.values()))
        self._connection.commit()
        self._field_info = {table: dict(description=description, fields=[dict(name=row['name'], type=row['type'])
                for row in self._connection.execute('SELECT name,type FROM pragma_table_info(?)', (table,))])
                for table, description in FIELD_DESCRIPTIONS.items()}
        # Capturing dependencies is deliberately conservative: a SQL calculation
        # over notes may return no ids (e.g. COUNT). The resulting saved tool trace
        # then cites all eligible notes from the consulted table, including note
        # dependencies inherited through previously saved tool/outcome results.
        self._restricted_dependencies = {table: set() for table in FIELD_DESCRIPTIONS}
        dependency_rows = []
        dependencies = {}
        for table, kind, key in [('notes','note','note_id'), ('outcomes','outcome','outcome_id'),
                                 ('tool_traces','tool','trace_id')]:
            for row in rows[table]:
                reference = f'{kind}:{row[key]}' + (f':{row["revision"]}' if kind == 'note' else '')
                dependencies[reference] = {reference} if kind == 'note' or row.get('interpretation') else set()
                dependency_rows.append((table, reference, json.loads(row['evidence_refs_json'])))
        changed = True
        while changed:
            changed = False
            for table, reference, support in dependency_rows:
                previous = len(dependencies[reference])
                for ref in support:
                    dependencies[reference].update(dependencies.get(ref, ()))
                changed |= previous != len(dependencies[reference])
        for table, reference, support in dependency_rows:
            self._restricted_dependencies[table].update(dependencies[reference])
        self._restricted_dependencies['evidence_refs'].update(set().union(*self._restricted_dependencies.values()))
        self.last_query_evidence_refs = []
        self._queried_tables = set()
        self._connection.execute('PRAGMA query_only=ON')
        self._connection.set_authorizer(self._authorize)

    def _authorize(self, action, arg1, arg2, database, trigger):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            # SQLite reports database=None for the synthetic empty-column read
            # used by COUNT(*). There are no attached or temporary databases.
            if database in ('main', None) and arg1 in FIELD_DESCRIPTIONS:
                self._queried_tables.add(arg1)
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            name = (arg2 or arg1 or '').lower()
            return sqlite3.SQLITE_DENY if name in {'load_extension', 'readfile', 'writefile', 'fts3_tokenizer'} else sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    def query(self, sql, parameters=()):
        """Run a single read-only SQLite statement, including CTEs/aggregates/math."""
        if not isinstance(sql, str):
            raise EvidenceError('SQL must be text')
        self._queried_tables = set()
        self.last_query_evidence_refs = []
        # sqlite caches prepared statements, whose authorizer otherwise would not
        # run on a repeat query. Resetting it expires those cached authorizations.
        self._connection.set_authorizer(self._authorize)
        deadline = None if self.query_timeout_seconds is None else time.monotonic() + self.query_timeout_seconds
        if deadline is not None:
            self._connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        try:
            cursor = self._connection.execute(sql, parameters)
            if cursor.description is None:
                raise EvidenceError('Only a read-only query is permitted')
            return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as exc:
            raise EvidenceError(f'Eligible evidence query rejected: {exc}') from exc
        finally:
            self.last_query_evidence_refs = sorted(set().union(
                *(self._restricted_dependencies[table] for table in self._queried_tables)))
            self._connection.set_progress_handler(None, 0)

    def field_descriptions(self):
        # Explicit table info is supplied by application code; model PRAGMAs are
        # rejected and cannot open paths or inspect a hidden database.
        return json.loads(_json(self._field_info))

    def search_notes(self, text):
        """Literal case-insensitive substring search with no imposed memory count."""
        return self.query('SELECT * FROM notes WHERE instr(lower(text),lower(?))>0 ORDER BY availability_time_ms,note_id,revision', (text,))

    def full_case(self, review_id):
        inspected_refs = set()
        def query(sql, parameters=()):
            result = self.query(sql, parameters)
            inspected_refs.update(self.last_query_evidence_refs)
            return result
        reviews = query('SELECT * FROM reviews WHERE review_id=?', (review_id,))
        if not reviews:
            raise EvidenceError('Review is unavailable in this eligible surface')
        case = dict(review=reviews[0], positions=query('SELECT * FROM review_positions WHERE review_id=?', (review_id,)),
                    requests=query('SELECT * FROM requests WHERE review_id=?', (review_id,)),
                    actions=query('SELECT a.* FROM actions a JOIN requests q USING(request_id) WHERE q.review_id=? ORDER BY a.availability_time_ms,a.sequence', (review_id,)),
                    outcomes=query('SELECT o.* FROM outcomes o LEFT JOIN requests q USING(request_id) WHERE o.review_id=? OR q.review_id=?', (review_id, review_id)),
                    tool_traces=query('SELECT * FROM tool_traces WHERE review_id=?', (review_id,)))
        references = {f'review:{review_id}'}
        for table, kind, key in [('requests','request','request_id'), ('actions','action','action_id'), ('outcomes','outcome','outcome_id')]:
            references.update(f'{kind}:{row[key]}' for row in case[table])
        case['notes'] = [row for row in query('SELECT * FROM notes')
                         if references.intersection(json.loads(row['evidence_refs_json']))]
        self.last_query_evidence_refs = sorted(inspected_refs)
        return case

    def freeze_notes(self):
        return {row['note_id']: row['revision'] for row in self.query('SELECT note_id,MAX(revision) AS revision FROM notes GROUP BY note_id')}

    def close(self):
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()
