"""Finite native GMX chart reads; no network, forward cursor or price interpolation.

Queries are grounded in the frozen handoff's actual successful requests. The
primary endpoint returns newest-first OHLC strings in milliseconds; the Oracle
chart endpoint returns numeric OHLC arrays in seconds. A successful response is
not a claim that the requested historical interval is covered.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

PERIODS = {'1m': 60, '1h': 3600, '4h': 14400, '1d': 86400}
MAX_LIMIT = 10000
TOKEN_SOURCE = '.local/gmx-audit/v2/evidence/051-official-token-config.response'
MARKET_SOURCE = '.local/gmx-access-clarification/markets/01-gmx-api-markets.response'
PRIMARY_REQUEST = '.local/gmx-access-clarification/market-history/11-btc-daily-2021.request.json'
ORACLE_REQUEST = '.local/gmx-access-clarification/market-history/08-oracle-eth-candles.request.json'


def _epoch(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('Chart configuration times must include UTC timezone')
    return int(stamp.timestamp())


def _iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat().replace('+00:00', 'Z')


def _json(path):
    return json.loads(Path(path).read_text())


def _tokens(reference):
    """Read simple token metadata from retained official TypeScript, never execute it.

    Only the Arbitrum section is parsed. Symbol/display multipliers are kept apart:
    e.g. kPEPE is a display convention; the token's actual query symbol is PEPE.
    """
    path = reference / TOKEN_SOURCE
    text = path.read_text()
    start = text.index('  [ARBITRUM]: [')
    end = text.index('\n  ],', start)
    output = {}
    for body in re.findall(r'    \{\n(.*?)\n    \},', text[start:end], re.S):
        string_fields = dict(re.findall(r'^      (\w+): "([^"\n]*)",?$', body, re.M))
        address = string_fields.get('address')
        symbol = string_fields.get('baseSymbol', string_fields.get('symbol'))
        if not address or not symbol:
            continue
        decimals = re.search(r'^      decimals: (\d+),?$', body, re.M)
        output[address.lower()] = {'address': address, 'symbol': symbol,
            'token_symbol': string_fields.get('symbol'),
            'token_decimals': int(decimals.group(1)) if decimals else None,
            'is_stable_reference': bool(re.search(r'^      isStable: true,?$', body, re.M)),
            'source_reference': str(path), 'historical_token_regime_verified': False}
    if len(output) < 20:
        raise ValueError('Retained Arbitrum token source layout was not recognized')
    return output


def requirements(config):
    """Resolve chart symbols for decision markets and recovered concurrent holdings.

    Unknown addresses are reported rather than mapped by a collateral ticker.
    Dynamic account expansion may add config.chart_token_addresses and rerun this
    finite planner; task IDs remain stable for already planned symbol/resolutions.
    """
    reference = Path(config['reference_root'])
    tokens = _tokens(reference)
    markets = _json(reference / MARKET_SOURCE)
    by_market = {row['marketTokenAddress'].lower(): row for row in markets}
    needed = set()
    reasons = {}
    def add(address, reason):
        key = address.lower()
        needed.add(key)
        reasons.setdefault(key, set()).add(reason)
    decision_index_tokens = {'0x47904963fc8b2340414262125af798b9655e58cd',
                             '0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f',
                             '0x82af49447d8a07e3bd95bd0d56f35241523fbab1'}
    for market in markets:
        if market['indexTokenAddress'].lower() in decision_index_tokens:
            for field in ('indexTokenAddress', 'longTokenAddress', 'shortTokenAddress'):
                add(market[field], 'decision_market_' + field)
    history = reference / '.local/gmx-recovery/experiment/position-history.csv'
    unresolved_markets = set()
    if history.exists():
        with history.open() as stream:
            for row in csv.DictReader(stream):
                market = by_market.get(row['market'].lower())
                if market:
                    add(market['indexTokenAddress'], 'recovered_concurrent_index')
                else:
                    unresolved_markets.add(row['market'])
                add(row['collateralToken'], 'recovered_position_collateral')
    for address in config.get('chart_token_addresses', []):
        add(address, 'expanded_account_dependency')
    symbols = {}
    unresolved = []
    for address in sorted(needed):
        token = tokens.get(address)
        if not token:
            unresolved.append({'token_address': address, 'reason': 'no_verified_token_symbol_mapping'})
            continue
        record = {**token, 'required_by': sorted(reasons[address])}
        symbols.setdefault(token['symbol'], []).append(record)
    for market in sorted(unresolved_markets):
        unresolved.append({'market_address': market, 'reason': 'no_verified_market_index_mapping'})
    return {'symbols': symbols, 'unresolved': unresolved,
            'reference_scope': 'BTC_ETH_decision_markets_and_recovered_four_account_portfolios',
            'future_account_dependencies_require_expansion': True}


def _task(config, source, symbol, period, token_references, template):
    requested_start = _epoch(config['study_start_utc']) - int(config.get('chart_prehistory_days', 1)) * 86400
    end = _epoch(config['followup_end_exclusive_utc'])
    url = urlsplit(template['url'])
    params = {'symbol': symbol, 'timeframe': period, 'limit': MAX_LIMIT,
              'since': requested_start * 1000} if source == 'gmx_http_ohlc' else {
              'tokenSymbol': symbol, 'period': period, 'limit': MAX_LIMIT}
    target = urlunsplit((url.scheme, url.netloc, url.path, urlencode(params), ''))
    identity = hashlib.sha256((target + '\n' + str(end)).encode()).hexdigest()[:24]
    return {'id': 'shared:charts:' + source + ':' + identity,
        'protocol': 'shared', 'source_module': 'gmx_local_charts', 'entity': 'candles',
        'table': 'candles', 'service': 'gmx-market-http', 'url': target,
        'dialect': 'http_charts', 'method': 'GET', 'payload': None,
        'fields': [], 'page_size': MAX_LIMIT, 'limit': MAX_LIMIT,
        'time_field': 'bar_start_timestamp', 'start': requested_start, 'end': end,
        'study_start': _epoch(config['study_start_utc']),
        'study_end': _epoch(config['study_end_exclusive_utc']),
        'scope': 'shared_native_chart_availability', 'asset': symbol,
        'source_family': source, 'period': period, 'period_seconds': PERIODS[period],
        'native_timestamp_unit': 'milliseconds' if source == 'gmx_http_ohlc' else 'seconds',
        'source_request_template': template,
        'token_references': token_references,
        'priority': 2 if symbol in ('BTC', 'ETH') else 12,
        'max_response_bytes': 8 * 1024 * 1024,
        'pagination': 'single_bounded_response_no_verified_historical_cursor',
        'completion_status': 'available_response_collected',
        'complete_requested_coverage': False,
        'price_interpretation': 'GMX_chart_context_not_certified_contract_oracle_or_token_specific_price',
        'limitations': ['newest_first_after_lower_bound' if source == 'gmx_http_ohlc' else 'no_absolute_historical_selector',
                       'native_limit_10000_may_truncate_requested_history',
                       'symbol_chart_does_not_verify_wrapped_token_peg_or_collateral_valuation',
                       'original_publication_time_unknown',
                       'no_volume_field_in_verified_source_schema']}


def initial_tasks(config):
    reference = Path(config['reference_root'])
    primary = _json(reference / PRIMARY_REQUEST)
    oracle = _json(reference / ORACLE_REQUEST)
    if urlsplit(primary['url']).path != '/v1/prices/ohlcv' or urlsplit(oracle['url']).path != '/prices/candles':
        raise ValueError('Frozen chart request paths do not match verified API families')
    wanted = requirements(config)
    tasks = []
    for symbol, tokens in wanted['symbols'].items():
        for period in PERIODS:
            tasks.append(_task(config, 'gmx_http_ohlc', symbol, period, tokens, primary))
        # Small family comparison; avoid downloading every peer duplicate. Only
        # these Oracle period names are actually exercised in the retained evidence.
        if symbol in ('BTC', 'ETH'):
            for period in ('1h', '4h'):
                tasks.append(_task(config, 'gmx_oracle_candles', symbol, period, tokens, oracle))
    return sorted(tasks, key=lambda task: (task['priority'], task['asset'],
                                           task['source_family'], -task['period_seconds']))


def _decimal(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def parse(task, response):
    """Preserve every returned row, including cutoff-excluded and flagged candles.

    Price strings are left unchanged. Numeric Oracle response values keep their
    parsed values plus a precision flag; exact original JSON lexemes remain in
    the caller's compressed original response and must not be claimed recovered
    from an already-decoded binary float.
    """
    source = task['source_family']
    if source == 'gmx_http_ohlc':
        if not isinstance(response, list):
            raise ValueError('Expected native OHLC row list; API error objects are not empty coverage')
        raw_rows = response
    elif source == 'gmx_oracle_candles':
        if not isinstance(response, dict) or not isinstance(response.get('candles'), list):
            raise ValueError('Expected Oracle candles object with candle rows')
        if response.get('period') != task['period']:
            raise ValueError('Oracle chart returned a different resolution')
        raw_rows = response['candles']
    else:
        raise ValueError('Unknown chart source family')
    if len(raw_rows) > MAX_LIMIT:
        raise ValueError('Native chart response exceeds planned maximum rows')
    output = []
    seen = set()
    for index, raw in enumerate(raw_rows):
        if source == 'gmx_http_ohlc':
            if not isinstance(raw, dict) or 'timestamp' not in raw:
                raise ValueError('Malformed native OHLC row')
            original_time = raw['timestamp']
            values = {field: raw.get(field) for field in ('open', 'high', 'low', 'close')}
            unit = 1000
        else:
            if not isinstance(raw, list) or len(raw) != 5:
                raise ValueError('Oracle chart row must contain timestamp and four prices; no assumed volume')
            original_time = raw[0]
            values = dict(zip(('open', 'high', 'low', 'close'), raw[1:]))
            unit = 1
        if isinstance(original_time, bool) or not isinstance(original_time, int) or original_time % unit:
            raise ValueError('Chart timestamp does not match the verified integer source unit')
        timestamp = original_time // unit
        if timestamp in seen:
            raise ValueError('Duplicate native candle timestamp; retain raw and resolve before accepting')
        seen.add(timestamp)
        end = timestamp + task['period_seconds']
        decimals = {field: _decimal(value) for field, value in values.items()}
        valid_numbers = all(value is not None and value > 0 for value in decimals.values())
        low, high, opening, close = (decimals[f] for f in ('low', 'high', 'open', 'close'))
        bounds_valid = valid_numbers and low <= high
        outside_open = bounds_valid and not low <= opening <= high
        ident = f"{source}:{task['asset']}:{task['period']}:{timestamp}"
        output.append({'id': ident, 'chain_id': 42161, 'protocol_version': None,
            'source_family': source, 'symbol': task['asset'], 'period': task['period'],
            'period_seconds': task['period_seconds'], 'source_row_index': index,
            'native_timestamp': original_time, 'native_timestamp_unit': task['native_timestamp_unit'],
            'bar_start_timestamp': timestamp, 'bar_end_timestamp': end,
            'bar_start_utc': _iso(timestamp), 'bar_end_utc': _iso(end),
            **values, 'price_unit': 'USD_per_unscaled_source_symbol',
            'numeric_prices_valid': valid_numbers, 'high_low_bounds_valid': bounds_valid,
            'open_outside_current_high_low': outside_open,
            'close_within_current_high_low': bounds_valid and low <= close <= high,
            'source_numeric_values_exact_in_normalized_strings': not any(isinstance(v, float) for v in values.values()),
            'raw_original_numeric_lexemes_retained_in_response': True,
            'interval_aligned': timestamp % task['period_seconds'] == 0,
            'earliest_completed_feature_time': end,
            'completed_by_frozen_followup': end <= task['end'],
            'within_requested_interval': task['start'] <= timestamp < task['end'],
            'within_study_interval': task['study_start'] <= timestamp < task['study_end'],
            'source_publication_timestamp': None,
            'price_interpretation': task['price_interpretation'],
            'token_specific_valuation_verified': False,
            'source_query_url': task['url'],
            'retained_despite_conventional_ohlc_anomaly': outside_open,
            'historical_backend_construction_verified': False})
    by_time = {row['bar_start_timestamp']: row for row in output}
    for row in output:
        previous = by_time.get(row['bar_start_timestamp'] - task['period_seconds'])
        row['previous_completed_candle_present'] = previous is not None
        row['open_equals_previous_close'] = (_decimal(row['open']) == _decimal(previous['close'])
            if previous and _decimal(row['open']) is not None and _decimal(previous['close']) is not None else None)
    return output


def coverage(task, rows):
    """Compact gap intervals, not millions of synthetic missing minute rows."""
    step = task['period_seconds']
    begin = ((task['start'] + step - 1) // step) * step
    stop = task['end']
    timestamps = sorted({row['bar_start_timestamp'] for row in rows
                         if begin <= row['bar_start_timestamp'] < stop and row['interval_aligned']})
    gaps = []
    next_expected = begin
    for stamp in timestamps:
        if stamp > next_expected:
            gaps.append({'start': next_expected, 'end_exclusive': stamp,
                         'reason': 'no_returned_candle_at_requested_cadence'})
        next_expected = stamp + step
    if next_expected < stop:
        gaps.append({'start': next_expected, 'end_exclusive': stop,
                     'reason': 'no_returned_candle_at_requested_cadence'})
    return {'task_id': task['id'], 'source_family': task['source_family'],
        'symbol': task['asset'], 'period': task['period'],
        'status': 'available_response_collected', 'requested_start': task['start'],
        'requested_end_exclusive': stop, 'response_rows': len(rows),
        'rows_inside_requested_interval': len(timestamps),
        'actual_first_bar_start': min((r['bar_start_timestamp'] for r in rows), default=None),
        'actual_last_bar_end': max((r['bar_end_timestamp'] for r in rows), default=None),
        'native_limit_reached': len(rows) >= task['limit'], 'gaps': gaps,
        'requested_candle_interval_covered': bool(timestamps) and not gaps,
        'complete_research_price_path': False,
        'cutoff_excluded_rows': sum(not row['completed_by_frozen_followup'] for row in rows),
        'flagged_open_rows_retained': sum(row['open_outside_current_high_low'] for row in rows),
        'numeric_invalid_rows_retained': sum(not row['numeric_prices_valid'] for row in rows),
        'no_matching_candle_does_not_mean_constant_price': True,
        'public_availability_timing_verified': False,
        'limitations': task['limitations']}


def self_check(config):
    """Exercise retained real responses without making a request or writing files."""
    tasks = initial_tasks(config)
    reference = Path(config['reference_root'])
    selected = [
        ('.local/gmx-access-clarification/market-history/11-btc-daily-2021.response', 'BTC', '1d', 'gmx_http_ohlc'),
        ('.local/gmx-recovery/market-paths/09-avax-4h-since.response', 'AVAX', '4h', 'gmx_http_ohlc'),
        ('.local/gmx-recovery/market-paths/concurrent-avax-doge-4h.response', 'DOGE', '4h', 'gmx_http_ohlc'),
        ('.local/gmx-recovery/market-paths/06-btc-1m-since.response', 'BTC', '1m', 'gmx_http_ohlc'),
        ('.local/gmx-access-clarification/market-history/08-oracle-eth-candles.response', 'ETH', '1h', 'gmx_oracle_candles'),
    ]
    checks = []
    for relative, symbol, period, source in selected:
        task = next(t for t in tasks if (t['asset'], t['period'], t['source_family']) == (symbol, period, source))
        response = _json(reference / relative)
        rows = parse(task, response)
        count = len(response) if isinstance(response, list) else len(response['candles'])
        assert len(rows) == count
        assert all('volume' not in row for row in rows)
        assert all(row['bar_end_timestamp'] - row['bar_start_timestamp'] == PERIODS[period] for row in rows)
        checks.append({'source_file': relative, 'rows': count,
                       'flagged_open_rows_retained': sum(r['open_outside_current_high_low'] for r in rows),
                       'open_flags_matching_previous_close': sum(r['open_outside_current_high_low'] and r['open_equals_previous_close'] is True for r in rows)})
    return {'tasks': len(tasks), 'symbols': len(requirements(config)['symbols']),
            'unresolved_requirements': requirements(config)['unresolved'],
            'checked_responses': checks, 'network_requests': 0}
