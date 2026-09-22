"""One definition of historical funding statistics for storage and live reads.

Only actual eligible settlements are used. Source request coverage determines
whether a window is known; nominal settlement intervals never fill missing rates
or substitute for elapsed coverage. No future funding quote is reconstructed.
"""
from bisect import bisect_right
import math

HOUR = 3_600_000
DAY = 24 * HOUR


def covered(start, end, intervals):
    cursor = start
    for interval in sorted(intervals, key=lambda item: item['start_ms']):
        if interval['end_ms'] <= cursor:
            continue
        if interval['start_ms'] > cursor:
            return False
        cursor = max(cursor, interval['end_ms'])
        if cursor >= end:
            return True
    return cursor >= end


def numeric(value, *, positive=False, reason=None):
    if value is None:
        return None, reason or 'missing_source_field'
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None, 'invalid_source_value'
    if not math.isfinite(result) or (positive and result <= 0):
        return None, 'invalid_source_value'
    if reason is not None:
        raise ValueError('A valid funding value cannot have a missingness reason.')
    return result, None


def recipe(definition):
    """Read explicit metadata, with narrow support for preserved older stores."""
    parameters = definition.get('parameters',{}) if definition.get('operation')=='funding' else {}
    aggregation = definition.get('aggregation',parameters.get('aggregation'))
    window = definition.get('window_ms',parameters.get('window_ms'))
    if aggregation is None:
        name = definition['name']
        legacy = {
            'last_settled_funding_rate': ('last', None),
            'settled_funding_sum_24h': ('sum', DAY),
        }
        if name not in legacy:
            raise ValueError('Funding feature lacks an explicit aggregation recipe: '+name)
        aggregation, window = legacy[name]
    allowed = {'last','sum','mean','std_population','positive_share','deviation_from_mean'}
    if aggregation not in allowed or (aggregation != 'last' and (type(window) is not int or window <= 0)):
        raise ValueError('Invalid funding aggregation recipe: '+definition['name'])
    return aggregation, window


class FundingHistory:
    def __init__(self, rows, *, coverage, store_end_ms):
        self.coverage = list(coverage)
        self.store_end_ms = store_end_ms
        self.events = []
        for source in rows:
            at = source.get('end_ms',source.get('settlement_time_ms'))
            if type(at) is not int:
                raise ValueError('Funding settlement times must be integer milliseconds.')
            rate, rate_reason = numeric(source.get('last_settled_funding_rate',source.get('funding_rate_raw',source.get('funding_rate'))),
                                        reason=source.get('last_settled_funding_rate__reason'))
            interval, interval_reason = numeric(source.get('interval_hours',source.get('funding_interval_hours_raw')),
                positive=True,reason=source.get('interval_hours__reason'))
            self.events.append(dict(end_ms=at,last_settled_funding_rate=rate,
                last_settled_funding_rate__reason=rate_reason,interval_hours=interval,
                interval_hours__reason=interval_reason))
        self.events.sort(key=lambda row: row['end_ms'])
        self.times = [row['end_ms'] for row in self.events]
        if len(self.times)!=len(set(self.times)):
            raise ValueError('Duplicate funding settlement timestamp.')
        self.source_start_ms = min((row['start_ms'] for row in self.coverage),default=None)

    def at(self, cutoff_ms, definitions):
        """Return statistics over (cutoff-window, cutoff], never rounded times."""
        if type(cutoff_ms) is not int:
            raise ValueError('Funding cutoff must be integer milliseconds.')
        stop = bisect_right(self.times,cutoff_ms)
        latest = self.events[stop-1] if stop else None
        output = dict(end_ms=cutoff_ms,source_gap=False,window_context={},
            latest_settlement_ms=latest['end_ms'] if latest else None,
            interval_hours=latest['interval_hours'] if latest else None,
            interval_hours__reason=latest['interval_hours__reason'] if latest else 'insufficient_history')
        cache = {}
        for definition in definitions:
            name = definition['name']
            aggregation, window = recipe(definition)
            if aggregation == 'last':
                value = latest['last_settled_funding_rate'] if latest else None
                reason = latest['last_settled_funding_rate__reason'] if latest else 'insufficient_history'
            else:
                if window not in cache:
                    rows = self.events[bisect_right(self.times,cutoff_ms-window):stop]
                    rates = [row['last_settled_funding_rate'] for row in rows]
                    reasons = [row['last_settled_funding_rate__reason'] for row in rows]
                    if self.source_start_ms is not None and cutoff_ms-window < self.source_start_ms:
                        reason = 'insufficient_history'
                    elif self.source_start_ms is None or cutoff_ms>self.store_end_ms or not covered(cutoff_ms-window,cutoff_ms+1,self.coverage):
                        reason = 'source_gap'
                    elif any(reasons):
                        reason = 'invalid_source_value' if 'invalid_source_value' in reasons else next(r for r in reasons if r)
                    else:
                        reason = None
                    total = math.fsum(rates) if reason is None else None
                    mean = total/len(rates) if total is not None and rates else None
                    nominal = [row['interval_hours'] for row in rows]
                    context = dict(start_exclusive_ms=cutoff_ms-window,end_inclusive_ms=cutoff_ms,
                        settlement_events=len(rows),nominal_interval_hours_sum=math.fsum(nominal) if all(v is not None for v in nominal) else None,
                        coverage_reason=reason)
                    cache[window] = (rates,total,mean,reason)
                    output['window_context'][str(window)] = context
                rates,total,mean,reason = cache[window]
                value = None
                if reason is None:
                    if aggregation=='sum':
                        value = total  # Empty but fully observed window has zero cash-rate sum.
                    elif not rates:
                        reason = 'undefined_no_settlements'
                    elif aggregation=='mean':
                        value = mean
                    elif aggregation=='std_population':
                        value = math.sqrt(math.fsum((rate-mean)**2 for rate in rates)/len(rates))
                    elif aggregation=='positive_share':
                        value = sum(rate>0 for rate in rates)/len(rates)
                    elif aggregation=='deviation_from_mean':
                        if latest is None:
                            reason = 'insufficient_history'
                        elif latest['last_settled_funding_rate__reason']:
                            reason = latest['last_settled_funding_rate__reason']
                        else:
                            value = latest['last_settled_funding_rate']-mean
                output['source_gap'] = output['source_gap'] or reason=='source_gap'
            output[name],output[name+'__reason'] = value,reason
        day = output['window_context'].get(str(DAY))
        if day is not None:
            output.update(event_count_24h=day['settlement_events'],
                          nominal_interval_hours_sum_24h=day['nominal_interval_hours_sum'])
        return output
