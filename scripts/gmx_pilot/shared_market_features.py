"""Pinned shared market descriptions with explicit completed-value joins.

Storage is independent of account/scenario. A small Arrow row-group cache is
shared by current summaries and historical investigations. No model outcomes,
account instructions, filling of missing prices, or predictive labels enter it.
"""
from bisect import bisect_right
from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .data import sha
from .market_funding_features import FundingHistory, recipe as funding_recipe

# These are time units, not the currently installed feature specification. Each
# immutable store supplies its own cadence definitions, including older stores.
HOUR = 3_600_000
DAY = 24 * HOUR
_LEGACY_CADENCES = dict(minute=60_000, hour=HOUR, day=DAY, pair=HOUR)


def _integer(value, label):
    if type(value) is not int:
        raise ValueError(label + ' must be integer UTC milliseconds.')
    return value


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _signature(path):
    info = path.stat()
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class SharedMarketFeatures:
    """Read a completed store; the declared availability delay is not measured."""
    def __init__(self, folder, *, availability_delay_ms=0, cache_bytes=256*1024*1024):
        self.root = Path(folder).expanduser().resolve()
        self.availability_delay_ms = _integer(availability_delay_ms, 'availability_delay_ms')
        if self.availability_delay_ms < 0:
            raise ValueError('availability_delay_ms must not be negative.')
        if type(cache_bytes) is not int or cache_bytes <= 0:
            raise ValueError('cache_bytes must be a positive integer.')
        self.cache_bytes = cache_bytes
        self._cache, self._cache_size, self._pins, self._series = OrderedDict(), 0, {}, {}
        path = self.root / 'manifest.json'
        self._pin(path)
        self.manifest = json.loads(path.read_text())
        if self.manifest.get('status') != 'complete':
            raise ValueError('Shared market store must have a completed manifest.')
        self.identity = self._pins[path]['sha256']
        self._catalogue = self.manifest['catalogue']
        definitions = self._catalogue['features']
        self._definitions = {item['name']: item for item in definitions}
        if not definitions or len(definitions) != len(self._definitions):
            raise ValueError('Feature catalogue must contain distinct named definitions.')
        self._cadences = {}
        for definition in definitions:
            cadence = definition['cadence']
            interval = definition.get('update_interval_ms', _LEGACY_CADENCES.get(cadence))
            offset = definition.get('alignment_offset_ms', 0)
            if cadence == 'funding':
                if interval is not None:
                    raise ValueError('Funding cadence must use observed event times.')
                continue
            if type(interval) is not int or interval <= 0 or type(offset) is not int or not 0 <= offset < interval:
                raise ValueError('Feature cadence requires a positive interval and valid UTC alignment offset.')
            timing = (interval, offset)
            if cadence in self._cadences and self._cadences[cadence] != timing:
                raise ValueError('Features disagree about their shared calculation cadence.')
            self._cadences[cadence] = timing
        for item in self.manifest['files']:
            key = (item['symbol'], item['cadence'])
            if key in self._series:
                raise ValueError('Duplicate symbol/cadence in shared feature store.')
            path = (self.root / item['path']).resolve()
            if not path.is_relative_to(self.root):
                raise ValueError('Feature path leaves the shared store.')
            self._pin(path)
            if self._pins[path]['sha256'] != item['sha256']:
                raise ValueError('Shared feature file checksum mismatch: '+str(path))
            parquet = pq.ParquetFile(path)
            names = [name for name, definition in self._definitions.items()
                     if definition['cadence'] == item['cadence']]
            required = ['symbol', 'end_ms', 'source_gap', *names, *(name+'__reason' for name in names)]
            if not set(required).issubset(parquet.schema_arrow.names):
                raise ValueError('Feature file lacks declared values or missingness reasons.')
            groups, last, count = [], None, 0
            for index in range(parquet.num_row_groups):
                keys = parquet.read_row_group(index, columns=['symbol', 'end_ms'])
                times = keys['end_ms'].to_pylist()
                symbols = keys['symbol'].to_pylist()
                if not times or any(symbol != key[0] for symbol in symbols):
                    raise ValueError('Feature file contains empty groups or wrong symbols.')
                if any(type(t) is not int for t in times) or any(b <= a for a,b in zip(times, times[1:])):
                    raise ValueError('Feature times must be unique and increasing.')
                if last is not None and times[0] <= last:
                    raise ValueError('Feature groups overlap in time.')
                timing = self._cadences.get(key[1])
                if timing and any((t-timing[1]) % timing[0] for t in times):
                    raise ValueError('Feature times are not completed UTC candle boundaries.')
                groups.append((times[0], times[-1], index))
                count += len(times)
                last = times[-1]
            if count != item['rows'] or (groups and (groups[0][0], last) != (item['first_ms'], item['last_ms'])):
                raise ValueError('Feature file time/count metadata disagrees with manifest.')
            self._series[key] = dict(path=path, parquet=parquet, groups=groups,
                                     starts=[g[0] for g in groups], names=names)
        self._check_pins()

    def _pin(self, path):
        signature = _signature(path)
        digest = sha(path)
        if signature != _signature(path):
            raise ValueError('Shared market input changed while authenticating.')
        self._pins[path] = dict(path=str(path), sha256=digest, bytes=signature[2], signature=signature)

    def _check_pins(self):
        for path, pin in self._pins.items():
            if _signature(path) != pin['signature']:
                raise ValueError('Pinned shared market file changed; reopen a completed immutable store.')

    def close(self):
        self._cache.clear()
        self._cache_size = 0

    @property
    def provenance(self):
        return dict(store=str(self.root), input_identity=self.identity,
            files=[{k:v for k,v in pin.items() if k != 'signature'} for pin in self._pins.values()],
            source_manifest=deepcopy(self.manifest['source_manifest']),
            market=self._catalogue['market'], price_family=self._catalogue['price_family'],
            availability_delay_ms=self.availability_delay_ms,
            availability_rule='end_ms + declared delay <= observation_time_ms',
            publication_latency='unknown; declared delay is an assumption',
            storage_scope='one shared market store; no account/scenario copies or later outcomes')

    def catalog(self):
        return dict(deepcopy(self._catalogue), input_identity=self.identity,
                    store_cutoff_ms=self.manifest['end_ms'],
                    reader_cadences={name:dict(interval_ms=timing[0],alignment_offset_ms=timing[1])
                                     for name,timing in self._cadences.items()})

    def _group(self, key, index):
        cache_key = (*key, index)
        if cache_key in self._cache:
            self._cache.move_to_end(cache_key)
            return self._cache[cache_key]
        table = self._series[key]['parquet'].read_row_group(index)
        while self._cache and self._cache_size + table.nbytes > self.cache_bytes:
            _, evicted = self._cache.popitem(last=False)
            self._cache_size -= evicted.nbytes
        self._cache[cache_key] = table
        self._cache_size += table.nbytes
        return table

    def _rows(self, key, start, stop):
        series = self._series.get(key)
        if series is None or stop <= start:
            return []
        begin = max(0, bisect_right(series['starts'], start)-1)
        end = bisect_right(series['starts'], stop-1)
        result = []
        for low, high, index in series['groups'][begin:end]:
            if high < start:
                continue
            table = self._group(key, index)
            table = table.filter(pc.and_(pc.greater_equal(table['end_ms'], start), pc.less(table['end_ms'], stop)))
            result.extend(table.to_pylist())
        return result

    def _latest(self, key, cutoff):
        series = self._series.get(key)
        if series is None:
            return None
        index = bisect_right(series['starts'], cutoff)-1
        if index < 0:
            return None
        group = series['groups'][index]
        table = self._group(key, group[2])
        eligible = table.filter(pc.less_equal(table['end_ms'], cutoff))
        return eligible.slice(eligible.num_rows-1, 1).to_pylist()[0] if eligible.num_rows else None

    def _format(self, row, names, observed, *, absent_reason='insufficient_history'):
        values, missing = {}, {}
        for name in names:
            value, reason = (row.get(name), row.get(name+'__reason')) if row else (None, absent_reason)
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise ValueError('Shared feature contains a nonfinite/non-numeric value: '+name)
            if (value is None) != (reason is not None):
                raise ValueError('Feature value and missingness reason disagree: '+name)
            values[name] = value
            if reason is not None:
                missing[name] = reason
        end = row['end_ms'] if row else None
        return dict(observed_at_ms=end,
            available_at_ms=end+self.availability_delay_ms if end is not None else None,
            age_ms=observed-end if end is not None else None,
            status='unavailable' if row is None else 'partial' if missing else 'available',
            source_gap=bool(row and row['source_gap']), values=values, missing=missing)

    def _funding(self, symbol, cutoff, observed, names):
        key = (symbol, 'funding')
        last = self._latest(key, cutoff)
        intervals = self.manifest.get('funding_coverage', {}).get(symbol, [])
        definitions = [self._definitions[name] for name in names]
        maximum = max((funding_recipe(definition)[1] or 0 for definition in definitions),default=0)
        start = min(cutoff-maximum+1,last['end_ms']) if last else cutoff-maximum+1
        eligible = self._rows(key,start,cutoff+1)
        history = FundingHistory(eligible,coverage=intervals,store_end_ms=self.manifest['end_ms'])
        row = history.at(cutoff,definitions)
        result = self._format(row, names, observed)
        interval = row.get('interval_hours')
        latest = row['latest_settlement_ms']
        age = observed-latest if latest is not None else None
        result.update(latest_settlement_ms=latest, latest_settlement_age_ms=age,
            last_nominal_interval_hours=interval,
            beyond_last_nominal_interval=(age > interval*HOUR) if interval is not None and age is not None else None,
            funding_windows=row['window_context'],
            coverage_interpretation='Manifest coverage of recorded settlements; nominal interval totals are not exact elapsed coverage. An old rate is a historical fact, not a current funding quote.')
        day = row['window_context'].get(str(DAY))
        if day is not None:
            result.update(settlement_events_in_window=day['settlement_events'],
                sum_nominal_intervals_hours=day['nominal_interval_hours_sum'],
                rate_sum_window=dict(start_exclusive_ms=cutoff-DAY,end_inclusive_ms=cutoff))
        return result

    def read(self, symbol, *, observation_time_ms, start_ms=None, end_ms=None, columns=None):
        self._check_pins()
        observed = _integer(observation_time_ms, 'observation_time_ms')
        cutoff = observed-self.availability_delay_ms
        if symbol not in {key[0] for key in self._series}:
            raise ValueError('Unknown symbol in shared market store.')
        allowed = [name for name, item in self._definitions.items()
                   if (item['cadence'] == 'pair') == (symbol == 'ETH_BTC')]
        names = allowed if columns is None else list(columns)
        if isinstance(columns, (str, bytes)) or len(names) != len(set(names)) or any(n not in allowed for n in names):
            raise ValueError('Unknown, duplicate or wrong-symbol feature selection.')
        historical = start_ms is not None or end_ms is not None
        if historical:
            start, end = _integer(start_ms, 'start_ms'), _integer(end_ms, 'end_ms')
            if end <= start:
                raise ValueError('Feature history end must exceed start.')
        groups = {}
        for cadence in dict.fromkeys(self._definitions[name]['cadence'] for name in names):
            selected = [name for name in names if self._definitions[name]['cadence'] == cadence]
            key = (symbol, cadence)
            if historical:
                raw = self._rows(key, start, min(end, cutoff+1))
                rows = [self._funding(symbol, row['end_ms'], observed, selected) if cadence == 'funding'
                        else self._format(row, selected, observed) for row in raw]
                timing = self._cadences.get(cadence)
                if timing:
                    step,offset = timing
                    expected = max(0,(min(end-1,cutoff)-offset)//step-(-(-(start-offset)//step))+1)
                else:
                    expected = None
                groups[cadence] = dict(rows=rows, coverage=dict(start_ms=start, end_ms=end,
                    through_ms=cutoff, future_excluded=end-1 > cutoff,
                    returned_rows=len(rows), expected_cadence_rows=expected,
                    missing_cadence_rows=expected-len(rows) if expected is not None else None,
                    interpretation='Rows update at the named cadence; funding rows are settlement-time summaries.'))
            else:
                if cadence == 'funding':
                    row = self._funding(symbol, cutoff, observed, selected)
                else:
                    raw = self._latest(key, cutoff)
                    step,offset = self._cadences[cadence]
                    expected = (cutoff-offset)//step*step+offset
                    stale = raw is not None and raw['end_ms'] != expected
                    row = self._format(raw, selected, observed)
                    if stale:
                        # Keep the age/reference, but never quietly reuse an old
                        # value through absent coverage as a current feature.
                        row.update(status='stale', values={name:None for name in selected},
                                   missing={name:'stale_source_coverage' for name in selected})
                groups[cadence] = dict(rows=[row], coverage=dict(through_ms=cutoff, latest=True))
        return dict(symbol=symbol, observation_time_ms=observed, groups=groups,
            market_observation_id=_digest(dict(store=self.identity, symbol=symbol, at=observed,
                                               start=start_ms, end=end_ms, columns=names)),
            provenance=dict(input_identity=self.identity, market=self._catalogue['market'],
                availability_delay_ms=self.availability_delay_ms,
                publication_latency='unknown; delay is an assumption', catalogue_ref=str(self.root/'manifest.json')))

    def snapshot(self, observation_time_ms, assets=None):
        assets = ['BTC', 'ETH'] if assets is None else list(assets)
        if not assets or len(set(assets)) != len(assets) or any(asset not in ('BTC', 'ETH') for asset in assets):
            raise ValueError('Snapshot assets must be distinct BTC/ETH symbols.')
        selected = [name for name, definition in self._definitions.items() if definition.get('default')]
        single = [name for name in selected if self._definitions[name]['cadence'] != 'pair']
        pair = [name for name in selected if self._definitions[name]['cadence'] == 'pair']
        def compact(result):
            return {cadence:group['rows'][0] for cadence,group in result['groups'].items()}
        values = {asset: compact(self.read(asset+'USDT', observation_time_ms=observation_time_ms, columns=single))
                  for asset in assets}
        relationship = compact(self.read('ETH_BTC', observation_time_ms=observation_time_ms, columns=pair)) if pair else {}
        layout = dict(ordered_vector_columns=selected,asset_specific_columns=single,shared_pair_columns=pair,
            per_asset_vector_width=len(selected),number_of_assets=len(assets),
            materialized_matrix_shape=[len(assets),len(selected)],
            compact_distinct_values=len(assets)*len(single)+len(pair),
            reference_by_asset={asset:dict(asset_groups='assets.'+asset,shared_groups='cross_asset') for asset in assets},
            interpretation='Each asset vector consists of its asset-specific fields plus the shared pair fields; pair values are delivered once and referenced by both vectors.')
        return dict(market_observation_id=_digest(dict(store=self.identity, at=observation_time_ms,
                    assets=assets, columns=selected)), observation_time_ms=observation_time_ms,
            market=self._catalogue['market'], input_identity=self.identity,
            assets=values, cross_asset=relationship,feature_layout=layout,
            catalogue_ref=str(self.root/'manifest.json'),
            interpretation='Shared descriptive market context. Account risk, proposed instructions and subsequent outcomes are separate.',
            availability_delay_ms=self.availability_delay_ms,
            publication_latency='Unknown; availability times use the declared completion-plus-delay convention.')
