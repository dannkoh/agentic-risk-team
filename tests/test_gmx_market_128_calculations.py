"""Numerical and causal checks of the 128-slot market preparation contract."""
import math
from pathlib import Path
import sys
import unittest

import numpy as np
import pyarrow as pa

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.market_feature_specs import BY_NAME, FEATURES, MINUTE, HOUR, DAY, WEEK, catalogue
from gmx_pilot.market_feature_math import Signal, REASON_CODES
from gmx_pilot.market_feature_calculations import Calculations, calculate, calculate_pair
from gmx_pilot.market_feature_build import build_tables


def reference_smoothing(values, period, alpha):
    """Independent list implementation for valid segments, including nested seeds."""
    output, recent, state = [], [], None
    for value in values:
        if value is None or not math.isfinite(value):
            recent, state = [], None
            output.append(None)
        elif state is None:
            recent.append(value)
            if len(recent) < period:
                output.append(None)
            else:
                state = math.fsum(recent) / period
                output.append(state)
        else:
            state += alpha * (value - state)
            output.append(state)
    return output


def frame(size=800, *, cadence_ms=HOUR, closes=None):
    i = np.arange(size, dtype=float)
    close = np.asarray(closes if closes is not None else 100 + .02*i + 2*np.sin(i*.37) + .4*np.cos(i*.091))
    high = close + .6 + .2*(1+np.sin(i*.7))
    low = close - .7 - .2*(1+np.cos(i*.43))
    base = 10 + i%17 + .3*np.cos(i*.13)
    quote = base*(close + .15*np.sin(i*.9))
    values = dict(open=close + .1*np.sin(i*.17), close=close, high=high, low=low,
                  base=base, quote=quote, trades=10 + i%11, taker=quote*(.5+.2*np.sin(i*.23)),
                  variation=.0001 + .00002*(1+np.sin(i)), downside=.00003+.000005*(1+np.cos(i)))
    columns = dict(end_ms=pa.array((np.arange(size, dtype=np.int64)+1)*cadence_ms),
                   source_gap=pa.array([False]*size))
    for name,value in values.items():
        columns[name] = pa.array(value)
        columns[name+'_reason'] = pa.array([None]*size, type=pa.string())
    return pa.table(columns)


def minute_candles(days, *, start=MINUTE):
    count = days*1440
    i = np.arange(count, dtype=float)
    close = 100 + .00005*i + .8*np.sin(i/317) + .1*np.cos(i/19)
    base = 2 + (i%101)/100
    return pa.table(dict(end_ms=start+np.arange(count,dtype=np.int64)*MINUTE,
        open=close-.03, high=close+.15, low=close-.16, close=close,
        base_volume=base, quote_volume=base*(close+.02*np.sin(i)),
        trade_count=(5+(i%8)).astype(np.int64), taker_buy_quote_volume=base*close*.55))


class Market128CalculationTests(unittest.TestCase):
    def test_count_mapping_and_required_nested_history(self):
        counts=catalogue()['counting']
        self.assertEqual((len(FEATURES), len(BY_NAME)),(128,128))
        self.assertEqual((counts['asset_definitions'],counts['shared_relationship_definitions']), (120,8))
        self.assertEqual(counts['distinct_two_symbol_numeric_inputs'],2*120+8)
        for name,bars in [('macd_signal_1d',34),('macd_histogram_1d',34),('adx_14_1d',28),
                          ('rsi_14_1d',15),('atr_14_fraction_1d',15),('stoch_d_14_1d',16),
                          ('return_autocorrelation_7d',170),('log_return_365d',366)]:
            self.assertEqual(BY_NAME[name]['required_bars'],bars,name)
        self.assertEqual(BY_NAME['realized_variation_24h']['required_history_ms'],1441*MINUTE)
        self.assertEqual(BY_NAME['distance_sma_52w']['alignment_offset_ms'],4*DAY)
        self.assertTrue(all(f['default'] for f in FEATURES))

    def test_ema_seed_carries_older_history_and_restarts_after_gap(self):
        values=[2.,4.,8.,16.,32.,64.,128.,256.]
        got=Signal(values).smooth(3)
        want=reference_smoothing(values,3,.5)
        self.assertEqual(list(got.r[:2]),[1,1])
        np.testing.assert_allclose(got.v[2:],want[2:],rtol=1e-14)
        changed=Signal([20.,4.,8.,16.,32.,64.,128.,256.]).smooth(3)
        self.assertAlmostEqual(changed.v.iloc[-1]-got.v.iloc[-1],6*(.5**5))
        gaps=Signal([2.,4.,8.,0.,10.,20.,40.,80.],[0,0,0,4,0,0,0,0]).smooth(3)
        self.assertEqual(list(gaps.r[3:6]),[4,4,4])
        self.assertAlmostEqual(gaps.v.iloc[6],70/3)
        self.assertAlmostEqual(gaps.v.iloc[7],(70/3+80)/2)

    def test_rsi_limiting_cases_and_wilder_reference(self):
        for direction,want in [(1,100.),(-1,0.)]:
            source=frame(30,closes=100+direction*np.arange(30)*.1)
            got=Calculations(source,'day').compute(BY_NAME['rsi_14_1d'])
            self.assertTrue(np.all(got.r[:14]!=0))
            np.testing.assert_allclose(got.v[14:],want)
        flat=Calculations(frame(30,closes=np.ones(30)*100),'day').compute(BY_NAME['rsi_14_1d'])
        self.assertEqual(flat.r[14],REASON_CODES['undefined_zero_denominator'])
        source=frame(70)
        closes=source['close'].to_pylist()
        delta=[None]+[b-a for a,b in zip(closes,closes[1:])]
        gains=reference_smoothing([None if x is None else max(x,0) for x in delta],14,1/14)
        losses=reference_smoothing([None if x is None else max(-x,0) for x in delta],14,1/14)
        got=Calculations(source,'day').compute(BY_NAME['rsi_14_1d'])
        for i in range(14,70): self.assertAlmostEqual(got.v.iloc[i],100*gains[i]/(gains[i]+losses[i]),places=11)

    def test_macd_nested_seed_and_histogram_relation(self):
        source=frame(90)
        closes=source['close'].to_pylist()
        fast=reference_smoothing(closes,12,2/13)
        slow=reference_smoothing(closes,26,2/27)
        line=[None if a is None or b is None else a-b for a,b in zip(fast,slow)]
        signal=reference_smoothing(line,9,2/10)
        calc=Calculations(source,'day')
        values={kind:calc.compute(BY_NAME[f'macd_{kind}_1d']) for kind in ('line','signal','histogram')}
        self.assertNotEqual(values['line'].r[24],0)
        self.assertEqual(values['line'].r[25],0)
        self.assertNotEqual(values['signal'].r[32],0)
        self.assertEqual(values['signal'].r[33],0)
        for i in range(33,90):
            self.assertAlmostEqual(values['line'].v.iloc[i],line[i]/closes[i],places=13)
            self.assertAlmostEqual(values['signal'].v.iloc[i],signal[i]/closes[i],places=13)
            self.assertAlmostEqual(values['histogram'].v.iloc[i],(line[i]-signal[i])/closes[i],places=13)

    def test_adx_nested_seed_and_direction_reference(self):
        source=frame(90)
        highs,lows,closes=[source[name].to_pylist() for name in ('high','low','close')]
        plus,minus,tr=[None],[None],[None]
        for i in range(1,90):
            up,down=highs[i]-highs[i-1],lows[i-1]-lows[i]
            plus.append(up if up>0 and up>down else 0.)
            minus.append(down if down>0 and down>up else 0.)
            tr.append(max(highs[i]-lows[i],abs(highs[i]-closes[i-1]),abs(lows[i]-closes[i-1])))
        p,m,t=[reference_smoothing(x,14,1/14) for x in (plus,minus,tr)]
        balance=[None if a is None else (a-b)/(a+b) for a,b in zip(p,m)]
        adx=reference_smoothing([None if x is None else 100*abs(x) for x in balance],14,1/14)
        calc=Calculations(source,'day')
        got=calc.compute(BY_NAME['adx_14_1d'])
        self.assertTrue(np.all(got.r[:27]!=0));self.assertEqual(got.r[27],0)
        np.testing.assert_allclose(got.v[27:],adx[27:],atol=2e-12,rtol=0)
        got_balance=calc.compute(BY_NAME['directional_balance_14_1d'])
        np.testing.assert_allclose(got_balance.v[14:],balance[14:],atol=2e-14,rtol=0)
        atr=calc.compute(BY_NAME['atr_14_fraction_1d'])
        np.testing.assert_allclose(atr.v[14:],np.array(t[14:])/closes[14:],atol=2e-14,rtol=0)

    def test_population_moments_and_adjacent_windows(self):
        source=frame(400);calc=Calculations(source,'hour')
        closes=np.array(source['close']);returns=np.log(closes[1:]/closes[:-1])
        for name,power in [('return_skew_24h',3),('return_excess_kurtosis_24h',4)]:
            got=calc.compute(BY_NAME[name]);window=returns[-24:];centered=window-window.mean()
            expected=np.mean(centered**power)/np.mean(centered**2)**(power/2)-(3 if power==4 else 0)
            self.assertAlmostEqual(got.v.iloc[-1],expected,places=10)
        current,previous=returns[-24:],returns[-48:-24]
        self.assertAlmostEqual(calc.compute(BY_NAME['mean_change_24h']).v.iloc[-1],current.mean()-previous.mean(),places=14)
        self.assertAlmostEqual(calc.compute(BY_NAME['log_variance_ratio_24h']).v.iloc[-1],math.log(current.var()/previous.var()),places=11)
        expected=np.corrcoef(returns[-168:],returns[-169:-1])[0,1]
        self.assertAlmostEqual(calc.compute(BY_NAME['return_autocorrelation_7d']).v.iloc[-1],expected,places=11)

    def test_adjacent_variance_ratio_rejects_zero_in_either_window(self):
        moving=100+np.sin(np.arange(25)*.7)
        cases={
            'flat_current':np.concatenate([moving,np.repeat(moving[-1],24)]),
            'flat_previous':np.concatenate([np.repeat(100.,25),100+np.sin(np.arange(1,25)*.7)]),
        }
        for label,closes in cases.items():
            with self.subTest(label=label):
                got=Calculations(frame(len(closes),closes=closes),'hour').compute(
                    BY_NAME['log_variance_ratio_24h'])
                self.assertEqual(got.r[-1],REASON_CODES['undefined_zero_variance'])
                self.assertTrue(math.isnan(got.v.iloc[-1]))
                # Flat prices are real data; the ordinary return remains available.
                price_return=Calculations(frame(len(closes),closes=closes),'hour').compute(
                    BY_NAME['log_return_24h'])
                self.assertEqual(price_return.r[-1],0)

    def test_range_bands_stochastic_cci_and_regression(self):
        source=frame(300);calc=Calculations(source,'hour')
        c,h,l=[np.array(source[name]) for name in ('close','high','low')]
        mean,std=c[-20:].mean(),c[-20:].std()
        self.assertAlmostEqual(calc.compute(BY_NAME['bollinger_width_20_1h']).v.iloc[-1],4*std/mean,places=12)
        self.assertAlmostEqual(calc.compute(BY_NAME['bollinger_position_20_1h']).v.iloc[-1],(c[-1]-mean+2*std)/(4*std),places=11)
        ks=[]
        for end in (298,299,300):
            ks.append(100*(c[end-1]-l[end-14:end].min())/(h[end-14:end].max()-l[end-14:end].min()))
        self.assertAlmostEqual(calc.compute(BY_NAME['stoch_d_14_1h']).v.iloc[-1],np.mean(ks),places=12)
        tp=(h[-20:]+l[-20:]+c[-20:])/3
        self.assertAlmostEqual(calc.compute(BY_NAME['cci_20_1h']).v.iloc[-1],(tp[-1]-tp.mean())/(.015*np.abs(tp-tp.mean()).mean()),places=11)
        y=np.log(c[-168:]);x=np.arange(168);slope=np.sum((x-x.mean())*(y-y.mean()))/np.sum((x-x.mean())**2)
        fit=y.mean()+slope*(x-x.mean());r2=1-np.sum((y-fit)**2)/np.sum((y-y.mean())**2)
        self.assertAlmostEqual(calc.compute(BY_NAME['log_slope_7d']).v.iloc[-1],slope,places=13)
        self.assertAlmostEqual(calc.compute(BY_NAME['log_r2_7d']).v.iloc[-1],r2,places=10)
        self.assertAlmostEqual(calc.compute(BY_NAME['range_location_24h']).v.iloc[-1],(c[-1]-l[-24:].min())/(h[-24:].max()-l[-24:].min()),places=13)

    def test_volume_vwap_flow_and_previous_baselines(self):
        source=frame(240);calc=Calculations(source,'hour')
        c,h,l,b,q,t,k=[np.array(source[name]) for name in ('close','high','low','base','quote','trades','taker')]
        values={name:calc.compute(BY_NAME[name]).v.iloc[-1] for name in (
            'distance_vwap_24h','taker_buy_quote_imbalance_24h','relative_quote_volume_1h',
            'mean_trade_quote_size_24h','quote_volume_change_24h','obv_balance_24h','mfi_14_1h','cmf_20_1h')}
        self.assertAlmostEqual(values['distance_vwap_24h'],c[-1]/(q[-24:].sum()/b[-24:].sum())-1,places=13)
        self.assertNotAlmostEqual(values['distance_vwap_24h'],c[-1]/np.average(c[-24:],weights=b[-24:])-1,places=7)
        self.assertAlmostEqual(values['taker_buy_quote_imbalance_24h'],2*k[-24:].sum()/q[-24:].sum()-1,places=13)
        self.assertAlmostEqual(values['relative_quote_volume_1h'],q[-1]/q[-25:-1].mean(),places=13)
        self.assertAlmostEqual(values['mean_trade_quote_size_24h'],q[-24:].sum()/t[-24:].sum(),places=12)
        self.assertAlmostEqual(values['quote_volume_change_24h'],q[-24:].sum()/q[-48:-24].sum()-1,places=13)
        self.assertAlmostEqual(values['obv_balance_24h'],np.sum(np.sign(np.diff(c)[-24:])*b[-24:])/b[-24:].sum(),places=13)
        tp=(h+l+c)/3;direction=np.diff(tp)[-14:];flow=tp[-14:]*b[-14:]
        positive=flow[direction>0].sum();negative=flow[direction<0].sum()
        self.assertAlmostEqual(values['mfi_14_1h'],100*positive/(positive+negative),places=12)
        expected=np.sum((2*c[-20:]-h[-20:]-l[-20:])/(h[-20:]-l[-20:])*b[-20:])/b[-20:].sum()
        self.assertAlmostEqual(values['cmf_20_1h'],expected,places=12)

    def test_new_pair_long_horizon_and_directionality(self):
        btc=frame(800);b=np.array(btc['close']);e=50*np.exp(1.7*np.log(b/100))
        eth=frame(800,closes=e)
        btable=calculate(btc,symbol='BTCUSDT',cadence='hour')
        etable=calculate(eth,symbol='ETHUSDT',cadence='hour')
        paired=calculate_pair(btable,etable).to_pylist()
        self.assertIsNone(paired[719]['eth_btc_correlation_30d'])
        self.assertIsNotNone(paired[720]['eth_btc_correlation_30d'])
        final=paired[-1]
        self.assertAlmostEqual(final['eth_on_btc_beta_30d'],1.7,places=11)
        self.assertAlmostEqual(final['eth_btc_volatility_ratio_7d'],1.7,places=11)
        self.assertAlmostEqual(final['eth_minus_btc_log_return_30d'],.7*math.log(b[-1]/b[-721]),places=12)

    def test_missing_required_fields_affect_only_dependencies(self):
        source=frame(50)
        q=source.schema.get_field_index('quote_reason')
        source=source.set_column(q,'quote_reason',pa.array([None]*35+['missing_source_field']+[None]*14,type=pa.string()))
        calc=Calculations(source,'hour')
        self.assertEqual(calc.compute(BY_NAME['distance_vwap_24h']).r[-1],2)
        self.assertEqual(calc.compute(BY_NAME['rsi_14_1h']).r[-1],0)
        self.assertEqual(calc.compute(BY_NAME['atr_14_fraction_1h']).r[-1],0)
        self.assertEqual(calc.compute(BY_NAME['obv_balance_24h']).r[-1],0)

    def test_annual_and_weekly_readiness_without_short_feature_loss(self):
        source=frame(400,cadence_ms=DAY);calc=Calculations(source,'day')
        yearly=calc.compute(BY_NAME['log_return_365d'])
        self.assertTrue(np.all(yearly.r[:365]!=0));self.assertEqual(yearly.r[365],0)
        weekly=Calculations(frame(60,cadence_ms=WEEK),'week')
        long=weekly.compute(BY_NAME['distance_sma_52w']);short=weekly.compute(BY_NAME['rsi_14_1w'])
        self.assertNotEqual(long.r[50],0);self.assertEqual(long.r[51],0)
        self.assertEqual(short.r[14],0)

    def test_declared_first_readiness_matches_each_direct_candle_recipe(self):
        checked=0
        for cadence in ('minute','hour','four_hour','day','week'):
            calc=Calculations(frame(800),cadence)
            for item in FEATURES:
                if item['cadence']!=cadence or item['lookback_interval']!=cadence:
                    continue
                # These receive minute-return aggregates whose first value also
                # depends on the preceding minute; the full-builder test checks it.
                if item['operation'] in ('realized_variation','variance_ratio','downside_share'):
                    continue
                observed=np.flatnonzero(calc.compute(item).r==0)
                self.assertGreater(len(observed),0,item['name'])
                self.assertEqual(observed[0],item['required_bars']-1,item['name'])
                checked+=1
        self.assertEqual(checked,104)

    def test_aggregated_source_gap_resets_ema_but_not_independent_activity(self):
        source=minute_candles(4)
        missing=pa.concat_tables([source.slice(0,30*60+10),source.slice(30*60+11)])
        got=build_tables(missing,symbol='BTCUSDT',start_ms=MINUTE,end_ms=4*DAY)['hour'].to_pylist()
        # The missing minute invalidates hour31. EMA20 reseeds on hours32..51.
        self.assertEqual(got[30]['distance_ema_20h__reason'],'source_gap')
        self.assertTrue(all(row['distance_ema_20h'] is None for row in got[31:50]))
        self.assertIsNotNone(got[50]['distance_ema_20h'])
        self.assertIsNotNone(got[31]['quote_volume_1h'])
        original=np.array(source['close'])
        seed=np.mean([original[(hour+1)*60-1] for hour in range(31,51)])
        self.assertAlmostEqual(got[50]['distance_ema_20h'],original[51*60-1]/seed-1,places=13)

    def test_initialized_weekly_recursions_are_prefix_stable(self):
        source=frame(60,cadence_ms=WEEK)
        prefix=calculate(source.slice(0,40),symbol='BTCUSDT',cadence='week')
        extended=calculate(source,symbol='BTCUSDT',cadence='week').slice(0,40)
        self.assertEqual(prefix.to_pylist(),extended.to_pylist())
        last=prefix.to_pylist()[-1]
        self.assertIsNotNone(last['distance_ema_26w'])
        self.assertIsNotNone(last['rsi_14_1w'])
        self.assertIsNone(last['distance_sma_52w'])

    def test_completed_utc_bars_variation_and_future_prefix(self):
        # Thursday source start deliberately exercises a partial first Monday week.
        source=minute_candles(62)
        end=60*DAY
        prefix=build_tables(source,symbol='BTCUSDT',start_ms=MINUTE,end_ms=end)
        extended=build_tables(source,symbol='BTCUSDT',start_ms=MINUTE,end_ms=62*DAY)
        self.assertEqual(prefix['four_hour']['end_ms'].to_pylist(),list(range(4*HOUR,end+1,4*HOUR)))
        weeks=prefix['week'].to_pylist()
        self.assertTrue(all((row['end_ms']-4*DAY)%WEEK==0 for row in weeks))
        self.assertEqual(weeks[0]['distance_ema_26w__reason'],'insufficient_history')
        self.assertTrue(weeks[0]['source_gap'])
        for cadence,table in prefix.items():
            before=table.to_pydict();after=extended[cadence].slice(0,len(table)).to_pydict()
            for name in before:
                if pa.types.is_floating(table[name].type):
                    a=np.array([np.nan if v is None else v for v in before[name]])
                    b=np.array([np.nan if v is None else v for v in after[name]])
                    np.testing.assert_allclose(a,b,rtol=0,atol=0,equal_nan=True,err_msg=f'{cadence}:{name}')
                else:self.assertEqual(before[name],after[name],f'{cadence}:{name}')
        hourly=prefix['hour'].to_pylist()
        self.assertIsNone(hourly[23]['realized_variation_24h'])
        self.assertIsNotNone(hourly[24]['realized_variation_24h'])
        prices=np.array(source['close']);values=np.log(prices[1:]/prices[:-1])
        expected=math.sqrt(math.fsum(x*x for x in values[59:1499]))
        self.assertAlmostEqual(hourly[24]['realized_variation_24h'],expected,places=13)
        day=prefix['day'].to_pylist()[33]
        self.assertIsNotNone(day['macd_signal_1d'])


if __name__=='__main__': unittest.main()
