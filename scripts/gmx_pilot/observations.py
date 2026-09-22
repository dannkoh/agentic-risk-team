"""Time-eligible market reads and observations of the evolving accounting ledger.

History intervals refer to exclusive candle-end timestamps, [start_ms, end_ms).
The availability convention is nominal end + configured delay <= observation;
the delay is an assumption, not a measured publication latency. Numerical history
is shared across accounts and referenced by asset/time, not copied into reviews.
All money and position arithmetic delegates to Engine or its Decimal context.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from copy import deepcopy
from decimal import Decimal
import json
import math
from pathlib import Path
import re
from datetime import datetime, timezone

from .accounting_context import accounting_context
from .data import serial, sha

D = Decimal
MINUTE_MS = 60_000
ZERO = D(0)


def _integer(value, name, *, positive=False):
    if type(value) is not int or (positive and value <= 0):
        raise ValueError(f'{name} must be an integer' + (' greater than zero' if positive else '') + '.')
    return value


def _asset(value):
    value = value.removesuffix('USDT') if isinstance(value, str) else value
    if value not in ('BTC', 'ETH'):
        raise ValueError('asset must be BTC, ETH, BTCUSDT or ETHUSDT.')
    return value


def _decimal(value, name):
    if isinstance(value, (float, bool)):
        raise ValueError(f'{name} must be finite decimal text, Decimal or an integer.')
    try:
        result = D(value)
    except (ValueError, TypeError, ArithmeticError) as error:
        raise ValueError(f'{name} must be finite decimal text, Decimal or an integer.') from error
    if not result.is_finite():
        raise ValueError(f'{name} must be finite.')
    return result


def clone_ledger(engine):
    """Clone financial state without copying potentially large historical arrays.

    Hypotheticals start from the current ledger and create their own journal;
    original Engine accounting, admission, fee and maintenance code is reused.
    """
    return deepcopy(engine, {id(engine.journal): [], id(engine.fills): []})


class SharedMarketHistory:
    """One reusable read-only history service for all account/policy instances.

    Supplying canonical_root enables arbitrary local-history queries, including
    volume omitted by Market.load's minimal accounting projection. Files are
    selected from and authenticated against the existing collection manifest.
    Without it, only the provided Market's loaded coverage is available.
    No acquisition, forward filling, or hidden fallback to spot data occurs.
    """
    FIELDS = ('open_time_ms', 'completed_at_ms', 'open', 'high', 'low', 'close',
              'base_volume', 'quote_volume', 'trade_count', 'source_id', 'source_ref')
    RAW_FIELDS = dict(open='open_raw', high='high_raw', low='low_raw', close='close_raw',
                      base_volume='base_volume_raw', quote_volume='quote_volume_raw')

    def __init__(self, market, *, canonical_root=None, feature_reader=None,
                 shared_feature_reader=None, availability_delay_ms=0):
        self.market = market
        self.feature_reader = feature_reader
        self.shared_feature_reader = shared_feature_reader
        if feature_reader is not None and shared_feature_reader is not None:
            raise ValueError('Choose one feature source; legacy and shared features cannot be mixed implicitly.')
        self.availability_delay_ms = _integer(availability_delay_ms, 'availability_delay_ms')
        if self.availability_delay_ms < 0:
            raise ValueError('availability_delay_ms cannot be negative.')
        self.root = Path(canonical_root).expanduser().resolve() if canonical_root is not None else None
        self._files, self._funding_files, self._authenticated, self._connection = [], [], {}, None
        self._indexes = {}
        for asset, candles in market.candles.items():
            times = sorted(candles)
            self._indexes[asset] = times
        self._funding = sorted(market.funding, key=lambda r: (r['time_ms'], r['asset']))
        self._funding_times = [r['time_ms'] for r in self._funding]
        self.manifest_reference = None
        if self.root is not None:
            manifest = self.root / '_control/manifests/binance-files.json'
            content = json.loads(manifest.read_text())
            self.manifest_reference = dict(path=str(manifest), sha256=sha(manifest))
            for entry in content['files']:
                path = entry['path']
                candle = path.startswith('market_data/tables/candles/') and '/interval=1m/' in path
                funding = path.startswith('funding_and_fees/funding/tables/')
                found = re.search(r'symbol=(BTCUSDT|ETHUSDT)/(?:interval=1m/)?year=(\d+)/month=(\d+)/', path)
                if not (candle or funding) or not path.endswith('.parquet') or not found:
                    continue
                symbol, year, month = found.groups()
                year, month = int(year), int(month)
                lo = int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp() * 1000)
                hi = int(datetime(year + (month == 12), 1 if month == 12 else month + 1,
                                  1, tzinfo=timezone.utc).timestamp() * 1000)
                target = self._files if candle else self._funding_files
                target.append(dict(entry, asset=symbol.removesuffix('USDT'), start_ms=lo, end_ms=hi))
        if shared_feature_reader is not None:
            if shared_feature_reader.availability_delay_ms != self.availability_delay_ms:
                raise ValueError('Shared features and canonical history must use the same availability delay.')
            source = shared_feature_reader.provenance.get('source_manifest')
            if (self.manifest_reference is None or not isinstance(source, dict)
                    or source.get('sha256') != self.manifest_reference['sha256']):
                raise ValueError('Shared feature source manifest does not match the canonical replay source.')

    def close(self):
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        close_features = getattr(self.shared_feature_reader, 'close', None)
        if close_features is not None:
            close_features()

    @property
    def provenance(self):
        return dict(product='binance_usdm_perpetual', interval='1m', price_family='trade',
                    source='canonical_manifest' if self.root else 'loaded_market',
                    manifest=self.manifest_reference, availability_delay_ms=self.availability_delay_ms,
                    availability_rule='completed_at_ms + availability_delay_ms <= observation_time_ms',
                    publication_latency='unknown; delay is an explicit assumption',
                    numerical_histories_shared=True)

    def _authenticate(self, entry):
        path = (self.root / entry['path']).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError('Canonical manifest path leaves its dataset root.')
        stat = path.stat()
        signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if path not in self._authenticated:
            if sha(path) != entry['sha256']:
                raise ValueError(f'Canonical candle checksum mismatch: {path}')
            after = path.stat()
            if signature != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ValueError(f'Canonical input changed while authenticating: {path}')
            self._authenticated[path] = signature
        elif self._authenticated[path] != signature:
            raise ValueError(f'Authenticated candle file changed: {path}')
        return path

    def _database(self):
        if self._connection is None:
            import duckdb
            self._connection = duckdb.connect()
            self._connection.execute("SET memory_limit='2GB'")
            self._connection.execute('SET threads=2')
        return self._connection

    def _canonical_rows(self, asset, start, stop, columns):
        # A candle ending at the first instant of a month belongs to the
        # preceding month. Select by open time, then filter exact end times.
        entries = [f for f in self._files if f['asset'] == asset
                   and f['start_ms'] < stop and f['end_ms'] > start - MINUTE_MS]
        paths = [str(self._authenticate(f)) for f in entries]
        if not paths:
            return [], []
        fields = [f'{self.RAW_FIELDS.get(field, field)} AS {field}' for field in columns]
        rel = self._database().read_parquet(paths, hive_partitioning=False)
        rel = rel.filter(f"symbol = '{asset}USDT' AND completed_at_ms >= {start} AND completed_at_ms < {stop}")
        cursor = rel.project(','.join(fields)).order('completed_at_ms').execute()
        names = [c[0] for c in cursor.description]
        rows = [dict(zip(names, row)) for row in cursor.fetchall()]
        for entry in entries:
            self._authenticate(entry)
        return rows, [dict(path=f['path'], sha256=f['sha256']) for f in entries]

    def _aggregated_rows(self, asset, first_end, last_end, interval_minutes, columns):
        """Aggregate authenticated minutes before materializing a long query.

        Bars are aligned to the UTC Unix epoch. Incomplete bars keep their
        identifiers/coverage diagnostics, but no partial OHLC/activity value is
        presented as a completed observation.
        """
        step = interval_minutes * MINUTE_MS
        start_open, stop_open = first_end-step, last_end
        fields = [c for c in columns if c not in ('open_time_ms', 'completed_at_ms', 'source_id', 'source_ref')]
        entries = []
        if self.root:
            entries = [f for f in self._files if f['asset'] == asset
                       and f['start_ms'] < stop_open and f['end_ms'] > start_open]
            paths = [str(self._authenticate(f)) for f in entries]
            if not paths:
                return [], []
            source = self._database().read_parquet(paths, hive_partitioning=False)
            names = set(source.columns)
            projection = ['open_time_ms', 'completed_at_ms'] + [
                (self.RAW_FIELDS.get(c, c) if self.RAW_FIELDS.get(c, c) in names else 'NULL') + ' AS ' + c
                for c in fields]
            source = source.filter(f"symbol = '{asset}USDT' AND open_time_ms >= {start_open} AND open_time_ms < {stop_open}").project(','.join(projection))
        else:
            import pyarrow as pa
            index, candles = self._indexes.get(asset, []), self.market.candles.get(asset, {})
            material = [{c: candles[t].get(c) for c in ('open_time_ms', 'completed_at_ms', *fields)}
                        for t in index[bisect_left(index, start_open):bisect_left(index, stop_open)]]
            if not material:
                return [], []
            source = self._database().from_arrow(pa.Table.from_pylist(material))
        aggregates = []
        expressions = dict(open='arg_min(open,open_time_ms)', close='arg_max(close,open_time_ms)',
            high='max(CAST(high AS DECIMAL(38,18)))', low='min(CAST(low AS DECIMAL(38,18)))',
            base_volume='sum(CAST(base_volume AS DECIMAL(38,18)))',
            quote_volume='sum(CAST(quote_volume AS DECIMAL(38,18)))', trade_count='sum(trade_count)')
        for field in fields:
            aggregates += [expressions[field]+' AS '+field,
                           f'count(*) FILTER (WHERE {field} IS NULL) AS {field}__missing']
        query = f'''SELECT (floor(open_time_ms / {step})+1)::BIGINT * {step} AS completed_at_ms,
            count(*) AS source_candle_count, count(DISTINCT open_time_ms) AS distinct_minutes,
            count(*) FILTER (WHERE open_time_ms IS NULL OR completed_at_ms IS NULL OR open_time_ms % {MINUTE_MS} != 0
                OR completed_at_ms != open_time_ms + {MINUTE_MS}) AS invalid_timestamps
            {(',' + ','.join(aggregates)) if aggregates else ''}
            FROM source GROUP BY 1 ORDER BY 1'''
        cursor = source.query('source', query).execute()
        names = [c[0] for c in cursor.description]
        rows = []
        for values in cursor.fetchall():
            group = dict(zip(names, values))
            count = group.pop('source_candle_count')
            if group.pop('distinct_minutes') != count or group.pop('invalid_timestamps'):
                raise ValueError('Duplicate or unaligned canonical source minute in aggregate.')
            if count > interval_minutes:
                raise ValueError('Aggregated candle has too many source minutes.')
            at = group['completed_at_ms']
            missing_fields = {field: group.pop(field+'__missing') for field in fields
                              if group.get(field+'__missing')}
            for key in list(group):
                if key.endswith('__missing'):
                    del group[key]
            missing = interval_minutes-count
            for field in fields:
                if missing or field in missing_fields:
                    group[field] = None
            group.update(open_time_ms=at-step,
                source_coverage=dict(expected_minutes=interval_minutes, returned_minutes=count,
                    missing_minutes=missing, missing_fields=missing_fields,
                    status='incomplete_source' if missing else 'complete'),
                interval_minutes=interval_minutes)
            if 'source_id' in columns:
                group['source_id'] = f'binance_usdm_trade:{asset}USDT:{interval_minutes}m:{at}'
            if 'source_ref' in columns:
                group['source_ref'] = 'calculated from authenticated canonical 1m candles' if self.root else 'calculated from loaded 1m candles'
            rows.append(group)
        for entry in entries:
            self._authenticate(entry)
        return rows, [dict(path=f['path'], sha256=f['sha256']) for f in entries]

    def history(self, asset, start_ms, end_ms, observation_time_ms, columns=None, *, interval_minutes=1):
        asset = _asset(asset)
        start = _integer(start_ms, 'start_ms')
        end = _integer(end_ms, 'end_ms')
        observed = _integer(observation_time_ms, 'observation_time_ms')
        if end <= start:
            raise ValueError('history end_ms must exceed start_ms.')
        interval = _integer(interval_minutes, 'interval_minutes', positive=True)
        step = interval * MINUTE_MS
        if isinstance(columns, (str, bytes)):
            raise ValueError('columns must be a sequence of field names.')
        selected = list(self.FIELDS if columns is None else columns)
        if len(set(selected)) != len(selected) or any(c not in self.FIELDS for c in selected):
            raise ValueError('Unknown or duplicated history columns.')
        selected = list(dict.fromkeys(('open_time_ms', 'completed_at_ms', *selected)))
        cutoff = observed - self.availability_delay_ms
        stop = min(end, cutoff + 1)
        first = -(-start // step) * step
        last = (stop - 1) // step * step
        expected = max(0, (last - first) // step + 1) if stop > start else 0
        files = []
        if not expected:
            rows = []
        elif interval > 1:
            rows, files = self._aggregated_rows(asset, first, last, interval, selected)
        elif self.root:
            rows, files = self._canonical_rows(asset, start, stop, selected)
        else:
            candles, index = self.market.candles.get(asset, {}), self._indexes.get(asset, [])
            rows = []
            for open_time in index[bisect_left(index, start - MINUTE_MS):bisect_left(index, stop)]:
                row = candles[open_time]
                if start <= row['completed_at_ms'] < stop:
                    rows.append({c: row.get(c) for c in selected})
            rows.sort(key=lambda row: row['completed_at_ms'])
        times = [r['completed_at_ms'] for r in rows]
        if len(set(times)) != len(times) or any(t % step for t in times):
            raise ValueError('Duplicate or unaligned canonical completed candle.')
        if any(r['open_time_ms'] + step != r['completed_at_ms'] for r in rows):
            raise ValueError('A candle has inconsistent open/completion timestamps.')
        complete_times = [r['completed_at_ms'] for r in rows if not r.get('source_coverage', {}).get('missing_minutes')]
        gaps = []
        if expected:
            boundaries = [first - step, *complete_times, last + step]
            gaps = [dict(start_ms=a + step, end_ms=b, count=(b - a) // step - 1)
                    for a, b in zip(boundaries, boundaries[1:]) if b - a > step]
        return serial(dict(
            rows=rows,
            reference=dict(asset=asset, start_ms=start, end_ms=end, observation_time_ms=observed,
                           interval=f'{interval}m', interval_minutes=interval,
                           alignment='UTC epoch-aligned; only complete interval ends are eligible',
                           time_bounds='exclusive candle end in [start_ms,end_ms)',
                           source_manifest=self.manifest_reference),
            coverage=dict(expected_eligible_rows=expected, returned_rows=len(rows), missing_candles=expected-len(complete_times),
                          incomplete_source_rows=len(rows)-len(complete_times),
                          missing_candle_ranges=gaps, future_excluded=end > cutoff + 1,
                          unavailable_fields=[c for c in selected if rows and all(r[c] is None for r in rows)],
                          status='available' if expected and len(complete_times) == expected else
                                 'partial' if rows else 'no_eligible_candles' if not expected else 'unavailable'),
            provenance=dict(self.provenance, files=files)))

    def funding_history(self, asset, start_ms, end_ms, observation_time_ms):
        """Published historical settlements; never prospective funding rates.

        These are market settlement records, not payments on this policy's
        positions. ObservationService exposes actual ledger payments separately.
        """
        asset = _asset(asset)
        start, end, observed = (_integer(v, n) for v, n in
                                ((start_ms, 'start_ms'), (end_ms, 'end_ms'),
                                 (observation_time_ms, 'observation_time_ms')))
        if end <= start:
            raise ValueError('funding history end_ms must exceed start_ms.')
        cutoff = observed-self.availability_delay_ms
        files = []
        if self.root:
            stop = min(end, cutoff+1)
            entries = [f for f in self._funding_files if f['asset']==asset
                       and f['start_ms'] < stop and f['end_ms'] > start]
            paths = [str(self._authenticate(f)) for f in entries]
            if paths and stop > start:
                rel = self._database().read_parquet(paths, hive_partitioning=False)
                rel = rel.filter(f"symbol = '{asset}USDT' AND settlement_time_ms >= {start} AND settlement_time_ms < {stop}")
                cursor = rel.project('settlement_time_ms AS time_ms,funding_rate_raw AS rate,source_id,source_ref,'
                                     'associated_price_raw,associated_price_source_label,rate_known_before_settlement').order('time_ms').execute()
                names = [field[0] for field in cursor.description]
                rows = [dict(asset=asset, **dict(zip(names,row))) for row in cursor.fetchall()]
                for entry in entries:
                    self._authenticate(entry)
                if len({row['time_ms'] for row in rows}) != len(rows):
                    raise ValueError('Duplicate canonical funding settlement.')
            else:
                rows = []
            files = [dict(path=f['path'],sha256=f['sha256']) for f in entries]
        else:
            rows = self._funding[bisect_left(self._funding_times, start):
                                 bisect_right(self._funding_times, min(end-1, cutoff))]
            rows = [dict(row) for row in rows if row['asset'] == asset]
        return serial(dict(rows=rows, asset=asset, start_ms=start, end_ms=end, observation_time_ms=observed,
                           coverage_scope='authenticated local canonical settlements' if self.root else 'provided Market loaded settlement history',
                           source_files=files, source_manifest=self.manifest_reference,
                           future_excluded=end > cutoff + 1,
                           availability_delay_ms=self.availability_delay_ms,
                           meaning='historical market rates at settlement; not account payments',
                           availability_rule='settlement time + configured availability delay <= observation; no pre-settlement forecast'))

    @accounting_context
    def indicators(self, asset, observation_time_ms, lookback_minutes=60, *, interval_minutes=1):
        """On-demand descriptive calculations on caller-selected completed bars.

        Lookback is elapsed minutes, calculation interval is minutes per bar.
        N returns need N+1 consecutive closes; the average/activity need N bars.
        No interpolation, annualisation or prediction horizon is inferred.
        """
        lookback = _integer(lookback_minutes, 'lookback_minutes', positive=True)
        interval = _integer(interval_minutes, 'interval_minutes', positive=True)
        if lookback % interval:
            raise ValueError('lookback_minutes must be divisible by interval_minutes; specify a whole number of bars.')
        bars, step = lookback//interval, interval*MINUTE_MS
        latest = (observation_time_ms-self.availability_delay_ms) // step * step
        read = self.history(asset, latest-lookback*MINUTE_MS, latest+1, observation_time_ms,
                            columns=('close', 'base_volume', 'quote_volume'), interval_minutes=interval)
        rows = read['rows']
        complete = len(rows) == bars+1 and not read['coverage']['missing_candles']
        window = [r for r in rows if r['completed_at_ms'] > latest-lookback*MINUTE_MS]
        complete_window = (len(window) == bars
            and all(not r.get('source_coverage', {}).get('missing_minutes') for r in window))
        volatility_field = 'log_return_volatility_per_minute' if interval == 1 else 'log_return_volatility_per_bar'
        values = dict(return_fraction=None, close_to_mean_fraction=None,
                      base_volume_sum=None, quote_volume_sum=None)
        values[volatility_field] = None
        if interval > 1:
            values['sma_close'] = None
        flags = []
        if not complete or any(r['close'] is None for r in rows):
            flags.append('insufficient_contiguous_close_history')
        else:
            closes = [D(r['close']) for r in rows]
            if any(c <= 0 or not c.is_finite() for c in closes):
                raise ValueError('Indicator history has invalid close prices.')
            values['return_fraction'] = closes[-1]/closes[0]-1
            logs = [math.log(float(b/a)) for a,b in zip(closes, closes[1:])]
            mean = math.fsum(logs)/len(logs)
            values[volatility_field] = math.sqrt(math.fsum((r-mean)**2 for r in logs)/len(logs))
        if complete_window and all(r['close'] is not None for r in window):
            closes = [D(r['close']) for r in window]
            if any(c <= 0 or not c.is_finite() for c in closes):
                raise ValueError('Indicator history has invalid close prices.')
            average = sum(closes, ZERO)/bars
            values['close_to_mean_fraction'] = closes[-1]/average-1
            if interval > 1:
                values['sma_close'] = average
        else:
            flags.append('insufficient_contiguous_average_history')
        for name in ('base_volume', 'quote_volume'):
            if complete_window and all(row[name] is not None for row in window):
                values[name+'_sum'] = sum((D(row[name]) for row in window), ZERO)
            else:
                flags.append('insufficient_'+name+'_history')
        return serial(dict(asset=_asset(asset), values=values, insufficient_history_flags=flags,
                           reference=read['reference'], coverage=read['coverage'],
                           settings=dict(lookback_minutes=lookback, calculation_interval_minutes=interval,
                                         lookback_bars=bars, required_completed_closes=bars+1,
                                         required_average_closes=bars,
                                         return_formula='last_close / close_at_start_of_elapsed_lookback - 1',
                                         volatility_formula='population stddev(log(C[t]/C[t-1]))',
                                         volatility_units=f'fraction per {interval}-minute bar; not annualised',
                                         trend_formula='last_close / mean(last_N_completed_closes) - 1',
                                         volume_formula='sum(last_N_completed_bar_volume)',
                                         base_volume_units=_asset(asset), quote_volume_units='USDT',
                                         sma_close_units='USDT per base asset',
                                         gap_policy='no filling or bridging; incomplete summaries are null')))

    def features(self, asset, *, observation_time_ms, start_ms=None, end_ms=None, columns=None):
        if self.shared_feature_reader is not None:
            symbol = asset if asset == 'ETH_BTC' else _asset(asset)+'USDT'
            return self.shared_feature_reader.read(symbol, observation_time_ms=observation_time_ms,
                start_ms=start_ms, end_ms=end_ms, columns=columns)
        if self.feature_reader is None:
            return dict(status='unavailable', reason='completed_external_feature_bundle_not_configured')
        arguments = dict(observation_time_ms=observation_time_ms, columns=columns)
        if start_ms is None and end_ms is None:
            result = self.feature_reader.latest(_asset(asset)+'USDT', **arguments)
        elif start_ms is not None and end_ms is not None:
            result = self.feature_reader.history(_asset(asset)+'USDT', start_ms=start_ms, end_ms=end_ms, **arguments)
        else:
            raise ValueError('Feature history needs both start_ms and end_ms.')
        rows = result.rows.to_pylist()
        for row in rows:
            row['candle_end_utc'] = row['candle_end_utc'].isoformat()
        return dict(rows=rows, coverage=result.coverage, provenance=result.provenance)

    def feature_catalog(self):
        """Definitions are discoverable without adding every feature to a prompt."""
        if self.shared_feature_reader is not None:
            return self.shared_feature_reader.catalog()
        if self.feature_reader is not None:
            return dict(source='legacy_external_bundle', columns=list(self.feature_reader.feature_names),
                        provenance=self.feature_reader.provenance,
                        definitions='See the pinned external feature manifest.')
        return dict(status='unavailable', reason='feature_source_not_configured')

    def market_observation(self, observation_time_ms, *, lookback_minutes=60):
        """One account-independent market surface for pre-trade and monitoring.

        Shared snapshots contain compact selected context and stable references;
        full selected feature history remains accessible through ``features``.
        The legacy path remains readable for reproduction of prior outputs.
        """
        if self.shared_feature_reader is not None:
            return self.shared_feature_reader.snapshot(observation_time_ms)
        return {asset: dict(indicators=self.indicators(asset, observation_time_ms, lookback_minutes),
                            features=self.features(asset, observation_time_ms=observation_time_ms))
                for asset in ('BTC', 'ETH')}


class ObservationService:
    """Current policy ledger, safe market access and counterfactual calculations.

    Bind clock to the ExecutionTool (or a callable returning its current time)
    to enforce exact current-state observations. It never reconstructs an earlier
    ledger from a later engine. pre_trade must run immediately before the arriving
    normalized instruction is passed to Engine.instruction by the event loop.
    """
    def __init__(self, engine, history, *, account, run_id, scenario, policy,
                 allowance='0.10', source_links=None, clock=None):
        self.engine, self.history = engine, history
        self.identity = dict(account_id=account, run_id=run_id, scenario=scenario, policy=policy)
        self.allowance = _decimal(allowance, 'allowance')
        if not 0 < self.allowance < 1:
            raise ValueError('allowance must be between zero and one.')
        self.source_links, self.clock = source_links or {}, clock

    def _check_time(self, time_ms):
        _integer(time_ms, 'time_ms')
        now = self.clock() if callable(self.clock) else getattr(self.clock, 'current_time_ms', None)
        if now is not None and time_ms != now:
            raise ValueError('Observation must use the current evolving ledger time.')
        if self.engine.price_time_ms is not None and self.engine.price_time_ms > time_ms:
            raise ValueError('Cannot expose future ledger marks as an earlier observation.')
        if any(row['time_ms'] > time_ms for row in self.engine.journal):
            raise ValueError('Cannot expose future ledger events as an earlier observation.')

    def _links(self, leg_id, time_ms):
        # Derive execution links from known ledger events. Optional richer
        # source metadata must carry its own availability timestamp; an
        # untimed link cannot safely be assumed already known.
        links = []
        seen = set()
        for event in self.engine.journal:
            if event.get('leg_id') == leg_id and event.get('source_id') and event['time_ms'] <= time_ms:
                if event['event_type'] != 'instruction':
                    continue
                key = (str(event['source_id']), event['time_ms'])
                if key not in seen:
                    links.append(dict(source_id=event['source_id'], available_at_ms=event['time_ms'],
                                      source_execution_time_ms=event.get('source_time_ms'),
                                      source_kind='retrospective_gmx_instruction'))
                    seen.add(key)
        for supplied in self.source_links.get(leg_id, ()):
            if (isinstance(supplied, dict) and type(supplied.get('available_at_ms')) is int
                    and supplied['available_at_ms'] <= time_ms):
                links.append(deepcopy(supplied))
        return links

    @accounting_context
    def _state(self, engine, time_ms, *, links=True):
        state = dict(engine.snapshot())
        peak = engine.peak_equity
        state.update(peak_equity=peak, drawdown_dollars=peak-state['equity'],
                     drawdown_fraction=(peak-state['equity'])/peak,
                     allowance_fraction=self.allowance, allowance_dollars=peak*self.allowance,
                     allowance_boundary=peak*(1-self.allowance),
                     remaining_room=state['equity']-peak*(1-self.allowance),
                     initial_margin_rate=engine.initial, maintenance_margin_rate=engine.maintenance,
                     commission_rate=engine.rate,
                     cash_reconciliation_error=state['cash']-(engine.capital+state['realised']+
                                                             state['funding']-state['commission']))
        positions = []
        for row in engine.position_rows(time_ms):
            if not row['qty']:
                continue
            position = dict(row, direction='long' if row['side'] == 1 else 'short',
                            quantity_abs=abs(row['qty']), position_id=row['leg_id'],
                            constituent_leg_ids=[row['leg_id']],
                            cumulative_cost_scope='all simulated episodes of this source leg',
                            original_collateral_scope='separate source evidence; never simulated account capital')
            if links:
                position['source_links'] = self._links(row['leg_id'], time_ms)
            positions.append(position)
        # Keep individual legs visible even when a combined view is useful.
        groups = {}
        for p in positions:
            key = (p['asset'], p['side'])
            group = groups.setdefault(key, dict(asset=p['asset'], direction=p['direction'],
                quantity=ZERO, marked_notional=ZERO, entry_notional=ZERO, unrealised=ZERO,
                initial_margin=ZERO, maintenance_margin=ZERO, constituent_leg_ids=[]))
            group['constituent_leg_ids'].append(p['leg_id'])
            group['quantity'] += p['qty']
            for field in ('marked_notional', 'entry_notional', 'unrealised', 'initial_margin', 'maintenance_margin'):
                group[field] += p[field]
        for group in groups.values():
            group['entry'] = group['entry_notional']/abs(group['quantity'])
        valuations = {asset: dict(price=price, time_ms=engine.price_time_ms) for asset,price in engine.prices.items()}
        if engine is self.engine and self.clock is not None and hasattr(self.clock, '_valuations'):
            valuations = self.clock._valuations()
        return serial(dict(account=state, positions=positions, combined_positions=list(groups.values()),
                           valuations=valuations, units=dict(money='USDT', quantity='base asset; signed long positive',
                           ratios='fractions, not percentages', time='UTC epoch milliseconds', age='milliseconds')))

    def _market_observation(self, time_ms, lookback_minutes):
        return self.history.market_observation(time_ms, lookback_minutes=lookback_minutes)

    def observe(self, time_ms, *, review_reason=None, lookback_minutes=60):
        self._check_time(time_ms)
        state = self._state(self.engine, time_ms)
        market = self._market_observation(time_ms, lookback_minutes)
        settled = [serial({key: row[key] for key in ('event_sequence','time_ms','asset','leg_id',
                    'source_id','funding_rate','funding_valuation_price','funding_delta') if key in row})
                   for row in self.engine.journal
                   if row['event_type'] == 'funding' and row['time_ms'] <= time_ms]
        return dict(**self.identity, observation_time_ms=time_ms, review_reason=deepcopy(review_reason),
                    **state, settled_funding=dict(total=state['account']['funding'], postings=settled,
                        meaning='signed actual cash payments on this evolving ledger; positive is received'),
                    market=market, information_boundary='current ledger and market data available by observation time')

    @accounting_context
    def pre_trade(self, instruction, time_ms, *, lookback_minutes=60):
        self._check_time(time_ms)
        if instruction.get('decision_time_ms', time_ms) != time_ms:
            raise ValueError('Pre-trade snapshot must coincide with this instruction arrival.')
        if instruction.get('source_time_ms') is not None and instruction['source_time_ms'] > time_ms:
            raise ValueError('Source execution time lies after instruction arrival.')
        before = self._state(self.engine, time_ms)
        candidate = clone_ledger(self.engine)
        events = candidate.instruction(deepcopy(instruction), time_ms)
        after = self._state(candidate, time_ms, links=False)
        fields = ('source_id', 'source_time_ms', 'decision_time_ms', 'source_sequence', 'leg_id', 'asset',
                  'side', 'kind', 'notional', 'fraction', 'fraction_numerator_raw', 'fraction_denominator_raw',
                  'full_close', 'pre_size_raw', 'post_size_raw', 'order_quality')
        arriving = {key: instruction[key] for key in fields if key in instruction}
        deltas = {key: D(after['account'][key])-D(before['account'][key]) for key in
                  ('cash', 'equity', 'gross', 'unrealised', 'realised', 'commission', 'funding',
                   'initial_margin', 'maintenance_margin', 'available_margin')}
        return serial(dict(**self.identity, observation_time_ms=time_ms,
            record_kind='pre_trade_input_not_training_label', source_instruction=arriving,
            arrival_convention='source execution is a retrospective instruction arrival; earlier trader intention is unknown',
            before=before, market=self._market_observation(time_ms,lookback_minutes),
            hypothetical=dict(provenance='same_engine_immediate_instruction_calculation',
                events=events, after=after, account_changes=deltas,
                accepted=any(e.get('status') in ('accepted', 'filled') and e['event_type']=='instruction' for e in events)),
            information_boundary='arriving instruction and current ledger only; no later instructions or outcomes'))

    @accounting_context
    def stress(self, time_ms, shocks):
        """Immediate simultaneous price shocks; no forecast or selected horizon.

        Fractions are user-chosen (e.g. {'BTC':'-0.10','ETH':'0.05'}). First
        expose mark-to-market, then apply existing maintenance/close fees on the
        clone. No duration, funding accrual, liquidity or price impact is implied.
        """
        self._check_time(time_ms)
        if not isinstance(shocks, dict) or not shocks:
            raise ValueError('shocks must be a nonempty asset-to-fraction mapping.')
        normalized = {}
        for asset, value in shocks.items():
            asset = _asset(asset)
            if asset in normalized:
                raise ValueError('Duplicate asset in shock mapping.')
            value = _decimal(value, 'shock')
            if value <= -1:
                raise ValueError('A price shock must leave a strictly positive price.')
            if asset not in self.engine.prices:
                raise ValueError('No current ledger valuation for shocked asset.')
            normalized[asset] = value
        clone = clone_ledger(self.engine)
        prices = {asset: price*(1+normalized.get(asset, ZERO)) for asset,price in clone.prices.items()}
        before = self._state(self.engine, time_ms)
        clone.mark(time_ms, prices, check_maintenance=False)
        marked = self._state(clone, time_ms, links=False)
        clone._maintenance(time_ms)
        after = self._state(clone, time_ms, links=False)
        return serial(dict(**self.identity, observation_time_ms=time_ms, shocks=normalized,
                           provenance='counterfactual_same_engine_stress_not_observed_outcome',
                           before=before, after_mark=marked, after_maintenance=after, events=clone.journal,
                           assumptions='instant simultaneous marks; existing maintenance and commission; no elapsed funding or impact'))
