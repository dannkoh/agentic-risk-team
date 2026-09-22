"""The ordered 128-slot market contract shared by assessment and monitoring.

There are 120 asset definitions and eight shared ETH/BTC relationships. Each
symbol's 128-slot view references the same eight pair values; a compact two-asset
observation therefore carries 248 distinct numbers, not 128 or 256 definitions.
"""
from math import ceil, log

MINUTE = 60_000
HOUR = 60 * MINUTE
FOUR_HOUR = 4 * HOUR
DAY = 24 * HOUR
WEEK = 7 * DAY
MARKET = 'binance_usdm_perpetual_trade'
CADENCE_MS = dict(minute=MINUTE, hour=HOUR, four_hour=FOUR_HOUR,
                  day=DAY, week=WEEK, pair=HOUR)
CADENCE_OFFSET_MS = dict(week=4 * DAY)  # Monday 00:00 UTC, epoch was Thursday.
CADENCE_OFFSETS = CADENCE_OFFSET_MS
FEATURES = []


def add(name, cadence, family, operation, formula, purpose, unit='fraction', *,
        bars=1, input_cadence=None, fields=('close',), recursive_periods=(),
        source='candles', **parameters):
    """Record a recipe and the complete input history its first value needs.

    ``bars`` includes the current completed bar. Return-based windows explicitly
    include their prior close. Input cadence can differ from update cadence,
    e.g. minute-return variation sampled hourly. Recursive indicators retain all
    observations from the first valid seed in the current uninterrupted segment.
    """
    input_cadence = input_cadence or cadence
    duration = CADENCE_MS.get(input_cadence)
    window_ms = parameters.get('window_ms')
    required_ms = (bars * duration) if duration is not None else (window_ms or 0)
    seeds = []
    for kind, period in recursive_periods:
        alpha = 2 / (period + 1) if kind == 'ema' else 1 / period
        seeds.append(dict(kind=kind, period=period, alpha=alpha,
                          seed='arithmetic mean of the first period consecutive valid inputs',
                          extra_updates_for_seed_weight_below_one_percent=ceil(log(.01) / log(1-alpha))))
    item = dict(name=name, cadence=cadence, family=family, operation=operation,
                parameters=parameters, meaning=purpose, formula=formula, unit=unit,
                required_history_ms=required_ms, required_bars=bars if duration else None,
                lookback_interval=input_cadence, source_fields=list(fields), source=source,
                source_resolution='1m' if source == 'candles' else 'observed settlement',
                update_interval_ms=CADENCE_MS.get(cadence),
                alignment_offset_ms=CADENCE_OFFSET_MS.get(cadence, 0),
                scope='pair' if cadence == 'pair' else 'asset', default=True,
                history_requirement=(f'{bars} consecutive complete {input_cadence} bars including current; '
                                     'aggregate bars require every constituent minute'
                                     if duration else ('latest recorded settlement' if not window_ms
                                     else f'complete settlement-source coverage over preceding {window_ms // DAY} day(s)')),
                initialisation=dict(recursive=bool(seeds), seeds=seeds,
                    readiness='first valid seed and all nested seeds completed; no hidden burn-in',
                    recurrence_origin='first complete valid source segment; continue through all prior observations',
                    gap_policy='a missing required input resets that recursive state; seed again from consecutive valid inputs',
                    stability='a published seed is initialized, not converged; residual weight after k updates is (1-alpha)^k; nested states retain their own initialization sensitivity') if seeds else None)
    FEATURES.append(item)


# Price and candle shape: economically distinct horizons, not a grid of periods.
add('close_1m', 'minute', 'Price and candle shape', 'field', 'C',
    'Latest completed perpetual trade price', 'USDT per base asset', field='close')
for suffix, cadence, n in [('1m','minute',1), ('5m','minute',5), ('15m','minute',15),
                            ('1h','hour',1), ('4h','hour',4), ('24h','hour',24),
                            ('7d','hour',168), ('30d','day',30), ('90d','day',90), ('365d','day',365)]:
    add(f'log_return_{suffix}', cadence, 'Price and candle shape', 'log_return',
        f'ln(C_t / C_(t-{n} bars))', f'Price movement over {suffix}', 'log return', bars=n+1, lag=n)
for part, formula in [('body','(C-O)/C_previous'), ('range','(H-L)/C_previous'),
                      ('upper_wick','(H-max(O,C))/C_previous'), ('lower_wick','(min(O,C)-L)/C_previous')]:
    add(f'candle_{part}_1h', 'hour', 'Price and candle shape', 'candle_shape', formula,
        f'Completed-hour {part.replace("_", " ")} relative to prior close', bars=2,
        fields=('open','high','low','close'), part=part)

# Trend: within-day, weekly, monthly, annual context and direction/fit distinction.
for suffix, cadence, n in [('24h','hour',24), ('7d','hour',168), ('20d','day',20),
                           ('50d','day',50), ('200d','day',200), ('52w','week',52)]:
    add(f'distance_sma_{suffix}', cadence, 'Trend', 'sma_distance', f'C / SMA({n}, C) - 1',
        f'Price extension from the {suffix} mean', bars=n, window=n)
for name, cadence, fast, slow, change in [('sma_separation_24h_7d','hour',24,168,0),
        ('sma_separation_change_24h','hour',24,168,24),
        ('sma_separation_20d_50d','day',20,50,0), ('sma_separation_50d_200d','day',50,200,0)]:
    formula=f'SMA({fast}, C)/SMA({slow}, C)-1'
    if change:
        formula=f'[{formula}]_t - [same separation]_(t-{change} bars)'
    add(name, cadence, 'Trend', 'sma_separation', formula,
        'Average-level alignment' if not change else 'Change in short/weekly trend alignment over one day',
        bars=slow+change, fast=fast, slow=slow, change=change)
for suffix, cadence, n in [('20h','hour',20), ('20_4h','four_hour',20),
                           ('20d','day',20), ('50d','day',50), ('26w','week',26)]:
    add(f'distance_ema_{suffix}', cadence, 'Trend', 'ema_distance', f'C/EMA({n}, C)-1',
        f'Extension from a responsive {n}-bar trend on {cadence} bars', bars=n,
        recursive_periods=(('ema',n),), window=n)
for name, cadence, lag in [('ema_20_4h_change_24h','four_hour',6), ('ema_20d_change_5d','day',5)]:
    add(name, cadence, 'Trend', 'ema_change', f'EMA(20,C)_t/EMA(20,C)_(t-{lag} bars)-1',
        'Direction and pace of the smoothed trend', bars=20+lag,
        recursive_periods=(('ema',20),), window=20, lag=lag)
for suffix, cadence, n in [('7d','hour',168), ('30d','day',30), ('90d','day',90)]:
    add(f'log_slope_{suffix}', cadence, 'Trend', 'log_regression', f'OLS slope of ln(C) on 0..{n-1}',
        f'Trend rate across {suffix}', 'log return per bar', bars=n, window=n, output='slope')
    add(f'log_r2_{suffix}', cadence, 'Trend', 'log_regression', f'OLS R-squared of ln(C) on 0..{n-1}',
        f'Consistency of the {suffix} trend, separate from its direction', bars=n, window=n, output='r2')
add('efficiency_ratio_20d', 'day', 'Trend', 'efficiency', '|C_t-C_(t-20)|/sum(last20 |delta C|)',
    'Directed movement relative to total daily path length', bars=21, window=20)

# Momentum: conventional periods evaluated on different meaningful candle scales.
for cadence, suffix in [('hour','1h'), ('four_hour','4h'), ('day','1d'), ('week','1w')]:
    add(f'rsi_14_{suffix}', cadence, 'Momentum', 'rsi',
        '100 - 100/(1 + Wilder14(positive delta C)/Wilder14(negative delta C magnitude))',
        f'Balance of gains and losses on {cadence} bars', 'oscillator [0,100]', bars=15,
        recursive_periods=(('wilder',14),), window=14)
for cadence, suffix in [('hour','1h'), ('day','1d')]:
    for output, bars in [('k',14), ('d',16)]:
        add(f'stoch_{output}_14_{suffix}', cadence, 'Momentum', 'stochastic',
            '100*(C-min14(L))/(max14(H)-min14(L))' if output=='k' else 'SMA3 of fast stochastic %K14',
            'Position within the recent range' if output=='k' else 'Smoothed recent-range position',
            'oscillator [0,100]', bars=bars, fields=('high','low','close'), window=14, smooth=3, output=output)
for cadence, suffix in [('four_hour','4h'), ('day','1d')]:
    for output, bars in [('line',26), ('signal',34), ('histogram',34)]:
        recursive = (('ema',12),('ema',26)) + ((('ema',9),) if output!='line' else ())
        formulas=dict(line='(EMA12(C)-EMA26(C))/C',
                      signal='EMA9(EMA12(C)-EMA26(C))/C',
                      histogram='[(EMA12(C)-EMA26(C))-EMA9(EMA12(C)-EMA26(C))]/C')
        add(f'macd_{output}_{suffix}', cadence, 'Momentum', 'macd', formulas[output],
            f'MACD12/26/9 {output}, scaled by current price for asset comparability',
            bars=bars, recursive_periods=recursive, fast=12, slow=26, signal=9, output=output)
for cadence, suffix in [('hour','1h'), ('day','1d')]:
    add(f'cci_20_{suffix}', cadence, 'Momentum', 'cci',
        '(TP-SMA20(TP))/(0.015*mean(last20 |TP_i-SMA20(TP)_current|)); TP=(H+L+C)/3',
        'Typical-price extension measured in mean deviations', 'oscillator', bars=20,
        fields=('high','low','close'), window=20)
add('adx_14_1d', 'day', 'Momentum', 'directional_movement',
    'Wilder14(100*|DI_plus-DI_minus|/(DI_plus+DI_minus)); DI=100*Wilder14(DM)/Wilder14(TR)',
    'Daily directional-trend strength without prescribing its direction', 'oscillator [0,100]', bars=28,
    fields=('high','low','close'), recursive_periods=(('wilder',14),('wilder',14)), window=14, output='adx')
add('directional_balance_14_1d', 'day', 'Momentum', 'directional_movement',
    '(DI_plus-DI_minus)/(DI_plus+DI_minus); mutually exclusive positive/negative directional movement',
    'Direction corresponding to daily trend strength', bars=15, fields=('high','low','close'),
    recursive_periods=(('wilder',14),), window=14, output='balance')

# Variation uses actual minute returns; longer horizons do not need trade downloads.
for suffix, cadence, minutes in [('1h','minute',60), ('24h','hour',1440),
                                ('7d','hour',10080), ('30d','day',43200)]:
    add(f'realized_variation_{suffix}', cadence, 'Volatility and range', 'realized_variation',
        f'sqrt(sum(last{minutes} squared one-minute log returns))',
        f'Observed {suffix} path variation, unannualized and not a forecast',
        'log-return variation', bars=minutes+1, input_cadence='minute', window=minutes)
for name,cadence,short,long in [('variance_ratio_24h_7d','hour',1440,10080),
                               ('variance_ratio_7d_30d','day',10080,43200)]:
    add(name,cadence,'Volatility and range','variance_ratio',
        f'(sum(last{short} minute r^2)/{short})/(sum(last{long} minute r^2)/{long})',
        'Recent variation intensity relative to the longer background', 'ratio',
        bars=long+1,input_cadence='minute',short=short,long=long)
for suffix, minutes in [('24h',1440),('7d',10080)]:
    add(f'downside_variation_share_{suffix}','hour','Volatility and range','downside_share',
        f'sum(last{minutes} minute r^2 where r<0)/sum(last{minutes} minute r^2)',
        'Fraction of realized variation associated with negative returns',
        bars=minutes+1,input_cadence='minute',window=minutes)
for cadence,suffix in [('hour','1h'),('four_hour','4h'),('day','1d')]:
    add(f'atr_14_fraction_{suffix}',cadence,'Volatility and range','atr_fraction',
        'Wilder14(max(H-L, |H-C_previous|, |L-C_previous|))/C',
        'Range and gap variation relative to price',bars=15,fields=('high','low','close'),
        recursive_periods=(('wilder',14),),window=14)
for cadence,suffix in [('hour','1h'),('day','1d')]:
    for output in ['position','width']:
        add(f'bollinger_{output}_20_{suffix}',cadence,'Volatility and range','bollinger',
            '(C-(SMA20(C)-2*std_pop20(C)))/(4*std_pop20(C))' if output=='position' else '4*std_pop20(C)/SMA20(C)',
            'Location relative to two-standard-deviation bands' if output=='position' else 'Width of two-standard-deviation bands relative to their mean',
            bars=20,window=20,deviations=2,output=output)
for name,cadence,n,output in [('range_location_24h','hour',24,'location'),
        ('range_location_7d','hour',168,'location'),('distance_from_high_24h','hour',24,'high'),
        ('distance_from_low_24h','hour',24,'low'),('distance_from_high_365d','day',365,'high')]:
    formulas=dict(location=f'(C-min{n}(L))/(max{n}(H)-min{n}(L))',high=f'C/max{n}(H)-1',low=f'C/min{n}(L)-1')
    add(name,cadence,'Volatility and range','range',formulas[output],
        'Position within or distance from an observed traded range',bars=n,
        fields=('high','low','close'),window=n,output=output)

# Activity and flow: Binance instrument-local measurements, not market-wide flows.
for field,stem,unit in [('quote_volume','quote_volume','USDT'),('trade_count','trade_count','count')]:
    for suffix,n in [('1h',1),('24h',24)]:
        add(f'{stem}_{suffix}','hour','Activity and flow','rolling_sum',f'sum(last{n} hourly {field})',
            f'Observed Binance perpetual {stem.replace("_"," ")} over {suffix}',unit,bars=n,fields=(field,),field=field,window=n)
for name,cadence,n in [('relative_quote_volume_1h','hour',24),('relative_quote_volume_1d','day',20)]:
    add(name,cadence,'Activity and flow','relative_activity',f'current QV/mean(previous{n} QV excluding current)',
        'Current activity relative to its preceding baseline','ratio',bars=n+1,fields=('quote_volume',),window=n)
for suffix,cadence,n in [('1h','hour',168),('1d','day',20)]:
    add(f'quote_volume_zscore_{suffix}',cadence,'Activity and flow','activity_zscore',
        f'(QV-mean(previous{n} QV))/std_pop(previous{n} QV)',
        'Size of the current volume surprise versus the preceding baseline','standard deviations',bars=n+1,fields=('quote_volume',),window=n)
for suffix,n in [('1h',1),('24h',24),('7d',168)]:
    add(f'taker_buy_quote_imbalance_{suffix}','hour','Activity and flow','taker_imbalance',
        f'2*sum(last{n} taker_buy_quote_volume)/sum(last{n} quote_volume)-1',
        'Aggressive buying versus selling by quote volume','fraction [-1,1]',bars=n,
        fields=('quote_volume','taker_buy_quote_volume'),window=n)
for suffix,n in [('24h',24),('7d',168)]:
    add(f'distance_vwap_{suffix}','hour','Activity and flow','vwap_distance',
        f'C/(sum(last{n} quote_volume)/sum(last{n} base_volume))-1',
        'Price relative to actual traded-volume-weighted price',bars=n,fields=('close','quote_volume','base_volume'),window=n)
    add(f'obv_balance_{suffix}','hour','Activity and flow','obv_balance',
        f'sum(last{n} sign(delta C)*base_volume)/sum(last{n} base_volume)',
        'Signed close-to-close volume balance, normalized and bounded',bars=n+1,fields=('close','base_volume'),window=n)
for cadence,suffix in [('hour','1h'),('day','1d')]:
    add(f'mfi_14_{suffix}',cadence,'Activity and flow','mfi',
        '100*positive_flow14/(positive_flow14+negative_flow14); flow=TP*base_volume; direction=sign(delta TP)',
        'Volume-weighted typical-price momentum','oscillator [0,100]',bars=15,
        fields=('high','low','close','base_volume'),window=14)
    add(f'cmf_20_{suffix}',cadence,'Activity and flow','cmf',
        'sum20(((2*C-H-L)/(H-L))*base_volume)/sum20(base_volume)',
        'Volume-weighted closing location inside each traded range',bars=20,
        fields=('high','low','close','base_volume'),window=20)
for suffix,n in [('1h',1),('24h',24)]:
    add(f'mean_trade_quote_size_{suffix}','hour','Activity and flow','mean_trade_size',
        f'sum(last{n} quote_volume)/sum(last{n} trade_count)',
        'Average recorded trade quote size; not order size','USDT per trade',bars=n,
        fields=('quote_volume','trade_count'),window=n)
add('quote_volume_change_24h','hour','Activity and flow','activity_change',
    'sum(current24 hourly QV)/sum(previous nonoverlapping24 hourly QV)-1',
    'Change in daily trading activity',bars=48,fields=('quote_volume',),window=24)

# Distribution and regime: path shape and changes over nonoverlapping windows.
for suffix,cadence,n in [('24h','hour',24),('7d','hour',168),('30d','day',30)]:
    for output in ['skew','excess_kurtosis']:
        add(f'return_{output}_{suffix}',cadence,'Distribution and regime','return_moment',
            'm3/(m2^1.5)' if output=='skew' else 'm4/(m2^2)-3; m_k=mean((r-mean(r))^k)',
            'Asymmetry of returns' if output=='skew' else 'Tail concentration relative to a Gaussian benchmark',
            'standardized central moment',bars=n+1,window=n,output=output)
add('return_autocorrelation_7d','hour','Distribution and regime','return_autocorrelation',
    'Pearson correlation of168 paired hourly returns (r_t, r_(t-1))',
    'Serial association across a week of hourly returns','correlation',bars=170,window=168,lag=1)
add('return_volume_correlation_7d','hour','Distribution and regime','return_volume_correlation',
    'Pearson correlation of168 pairs (hourly log return, ln(1+hourly base_volume))',
    'Association of return direction and trading activity','correlation',bars=169,fields=('close','base_volume'),window=168)
for suffix,n in [('24h',24),('7d',168)]:
    for output in ['mean_change','log_variance_ratio']:
        add(f'{output}_{suffix}','hour','Distribution and regime','adjacent_returns',
            f'mean(current{n} hourly r)-mean(previous nonoverlapping{n} hourly r)' if output=='mean_change' else
            f'ln(var_pop(current{n} hourly r)/var_pop(previous nonoverlapping{n} hourly r))',
            'Return-mean shift across adjacent equal-duration windows' if output=='mean_change' else 'Variance shift across adjacent equal-duration windows',
            'log return' if output=='mean_change' else 'log ratio',bars=2*n+1,window=n,output=output)
add('efficiency_ratio_7d','hour','Distribution and regime','efficiency',
    '|C_t-C_(t-168)|/sum(last168 |delta C|)',
    'Hourly path efficiency over one week, distinct from daily20-bar efficiency',bars=169,window=168)

# Settled funding facts, never predictions of future settlement or account cash.
add('last_settled_funding_rate','funding','Settled funding','funding','last recorded settled rate',
    'Latest historical funding rate; positive rates mean longs pay', 'fraction per recorded settlement interval',
    source='funding',fields=('funding_rate',),aggregation='last',window_ms=None)
for suffix,window in [('24h',DAY),('7d',7*DAY),('30d',30*DAY)]:
    add(f'settled_funding_sum_{suffix}','funding','Settled funding','funding',
        f'sum(recorded rates with t-{suffix}<settlement<=t)',
        'Historical constant-notional rate sum, not realized account cash','fraction',
        source='funding',fields=('funding_rate',),aggregation='sum',window_ms=window)
for name,aggregation,formula,purpose,unit in [
    ('settled_funding_mean_30d','mean','mean(rates settled in (t-30d,t])','Typical recorded settlement rate','fraction per recorded settlement interval'),
    ('settled_funding_std_30d','std_population','population std(rates settled in (t-30d,t])','Variability of recorded settlement rates','fraction per recorded settlement interval'),
    ('settled_funding_positive_share_30d','positive_share','count(rate>0)/count(rates) in (t-30d,t]','Share of recorded settlements at which longs paid','fraction'),
    ('settled_funding_deviation_30d','deviation_from_mean','last rate - mean(rates settled in (t-30d,t])','Latest settlement rate relative to its monthly background','fraction-point difference')]:
    add(name,'funding','Settled funding','funding',formula,purpose,unit,source='funding',
        fields=('funding_rate',),aggregation=aggregation,window_ms=30*DAY)

# Shared relationships occupy eight slots in each asset view, stored only once.
for suffix,n in [('7d',168),('30d',720)]:
    for output,stem in [('correlation','eth_btc_correlation'),('beta','eth_on_btc_beta')]:
        add(f'{stem}_{suffix}','pair','Shared BTC/ETH relationships','pair_returns',
            f'Pearson corr(last{n} paired hourly ETH/BTC log returns)' if output=='correlation' else
            f'sample covariance(ETH,BTC)/sample variance(BTC), last{n} paired hourly log returns',
            'Contemporaneous co-movement, not causal prediction' if output=='correlation' else 'ETH return sensitivity relative to BTC',
            'correlation' if output=='correlation' else 'ratio',bars=n+1,input_cadence='hour',window=n,output=output)
for suffix,n in [('24h',24),('7d',168),('30d',720)]:
    add(f'eth_minus_btc_log_return_{suffix}','pair','Shared BTC/ETH relationships','pair_return_difference',
        f'ln(ETH_t/ETH_(t-{n}h))-ln(BTC_t/BTC_(t-{n}h))',
        'Relative market strength; named convenience derived from each asset return','log-return difference',
        bars=n+1,input_cadence='hour',lag=n)
add('eth_btc_volatility_ratio_7d','pair','Shared BTC/ETH relationships','pair_returns',
    'sqrt(var_pop(last168 ETH hourly returns)/var_pop(last168 BTC hourly returns))',
    'Relative hourly-return variability of ETH and BTC','ratio',bars=169,input_cadence='hour',window=168,output='volatility_ratio')

BY_NAME = {item['name']: item for item in FEATURES}
assert len(FEATURES) == len(BY_NAME) == 128
assert sum(item['scope'] == 'asset' for item in FEATURES) == 120


def catalogue():
    return dict(market=MARKET, price_family='perpetual trade price', features=FEATURES,
        counting=dict(definitions=128, asset_definitions=120, shared_relationship_definitions=8,
            slots_per_symbol=128, symbols=['BTCUSDT','ETHUSDT'], materialized_two_symbol_slots=256,
            distinct_two_symbol_numeric_inputs=248,
            consumer_mapping='assets.BTC and assets.ETH each provide the120 asset slots; cross_asset.pair provides8 shared slots referenced by both symbol vectors',
            metadata_excluded=['timestamps','missing reasons','availability and initialization metadata','account balances','positions','proposed-trade effects']),
        time_basis='UTC; exclusive completed candle ends; weeks Monday00:00 UTC',
        history_basis='required_history_ms includes all complete source bars, prior closes, nested seeds and prior-window comparisons. Recursive values continue from the fixed first valid source seed; minimum readiness is not convergence. All history must precede observation availability.',
        recursive_initialisation='EMA alpha=2/(n+1), Wilder alpha=1/n; initial seed is the arithmetic mean of n consecutive valid inputs; missing inputs reset state. MACD signal seeds from9 valid MACD differences; ADX seeds from14 valid DX values. No extra hidden burn-in or future observations.',
        denominator_policy='Zero denominators and constant-series correlations are unavailable; no epsilon, zero, or neutral fill. RSI with positive gains and zero losses is100, all-flat RSI is undefined.',
        research_status='interpretable descriptive design using established families and practical scales; not optimized and no claim of predictive improvement',
        unavailable=['order book','open interest','market-wide crypto volume','future funding rates','prices before instrument/source history exists'],
        outcome_or_account_fields=False)


def write_catalogue(output):
    """Export the exact executable catalogue; no independently maintained list."""
    import csv
    import json
    from pathlib import Path
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    data = catalogue()
    (output / 'catalogue.json').write_text(json.dumps(data, indent=2) + '\n')
    columns = ['slot', 'name', 'scope', 'family', 'cadence', 'formula', 'unit',
               'required_bars', 'lookback_interval', 'required_history_ms',
               'history_requirement', 'initialisation', 'meaning']
    with (output / 'feature-catalogue.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for slot, feature in enumerate(FEATURES, 1):
            row = {key: feature.get(key) for key in columns}
            row['slot'] = slot
            row['initialisation'] = json.dumps(feature['initialisation']) if feature['initialisation'] else ''
            writer.writerow(row)
    lines = [
        '# Shared market-feature catalogue', '',
        'The original export had 128 numeric feature columns per symbol. This catalogue retains 128 ordered slots: 120 asset measurements plus eight shared ETH/BTC relationships. Both BTC and ETH reference the same final eight slots. A materialized pair of vectors has 256 numeric slots; the compact two-asset consumer observation has 248 distinct numeric inputs (120 BTC + 120 ETH + 8 shared). Missing values retain their slots and explicit reasons. Timestamps, provenance, initialization status, account balances, positions and proposed-trade effects are not counted.', '',
        'All 128 definitions are in the default assessment and monitor context. The agent can request additional history or calculations with the existing tools. These are descriptive inputs, not mandated signals or restrictions on reasoning.', '',
        'Bars are completed Binance USD-M perpetual trade-price bars. Hour, four-hour and day boundaries are UTC; weeks end Monday 00:00 UTC. Every aggregate requires all constituent minute candles. No incomplete bars, spot substitutions, interpolation or future observations enter a value.', '',
        'The history column counts complete input bars including the current bar, not merely the nominal indicator period. Returns need a prior close; stochastic %D14/3 needs 16 bars; MACD12/26 signal9 needs 34 bars; RSI14 and ATR14 need 15; ADX14 needs 28; adjacent n-return comparisons need 2n+1 closes. Funding windows require verified source coverage, with actual settlement timestamps and no inferred future rates.', '',
        'EMA and Wilder recurrences start with the arithmetic mean of their first n consecutive valid inputs, then consume all earlier available observations in that uninterrupted segment. A missing required input resets that state. Values are published once all seeds exist; there is no extra hidden burn-in. This is initialization, not convergence. For each recurrence, seed influence decays as (1-alpha)^k; the JSON/CSV give alpha and the additional updates needed for its own initial-state weight to fall below 1%. Nested indicators have multiple states. Longer history can change initialized values; adding future data cannot change past values. The source origin and resulting store identity are therefore pinned.', '',
        'A zero denominator is explicitly undefined, without epsilon or neutral-value substitution. All-flat RSI is undefined; positive gains with zero losses give RSI=100 and negative losses with zero gains give RSI=0 by the standard limiting cases. Recorded funding-rate statistics are per recorded settlement interval, not forecasts or actual account cash flows.', '',
        '| Slot | Definition | Interval | Complete input history | Formula | Purpose |',
        '|---:|---|---|---|---|---|'
    ]
    for slot, feature in enumerate(FEATURES, 1):
        history = feature['history_requirement']
        if feature['initialisation']:
            history += '; then retain recursive state from source origin'
        values = [str(slot), feature['name'], feature['cadence'], history,
                  feature['formula'], feature['meaning']]
        lines.append('| ' + ' | '.join(value.replace('|', '&#124;') for value in values) + ' |')
    (output / 'catalogue.md').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    write_catalogue(parser.parse_args().output)
