"""Implemented catalogue recipes over validated complete candle bars.

This module contains no account state or choice of trading action. Windows are
backward and recursive state starts at the fixed available source origin.
"""
import numpy as np
import pandas as pd
import pyarrow as pa
from .market_feature_math import Signal, REASON_CODES, maximum, correlation
from .market_feature_specs import FEATURES, CADENCE_MS, MINUTE, HOUR

ALIASES = dict(open='open', close='close', high='high', low='low', base_volume='base',
               quote_volume='quote', trade_count='trades', taker_buy_quote_volume='taker',
               variation='variation', downside='downside')


def log_return(close, lag):
    answer = (close/close.shift(lag)).log()
    return Signal(answer.v, np.maximum(answer.r,close.rolling(lag+1).r))


def positive(signal): return signal.clip(lower=0)


def mask_value(signal, mask):
    return Signal(np.where(mask,signal.v,0.),signal.r)


class Calculations:
    def __init__(self, frame, cadence):
        self.frame, self.cadence, self.cache = frame, cadence, {}
        self.fields = {}
        for key,alias in ALIASES.items():
            values = frame[alias].to_numpy(zero_copy_only=False) if alias in frame.column_names else np.full(len(frame),np.nan)
            reasons = [REASON_CODES.get(r,3) for r in frame[alias+'_reason'].to_pylist()] if alias+'_reason' in frame.column_names else [2]*len(frame)
            self.fields[key] = Signal(values,reasons)

    def compute(self, item):
        operation,p=item['operation'],item['parameters']
        cachekey=(operation,str(p))
        if cachekey in self.cache: return self.cache[cachekey]
        f=self.fields; c,h,l,o=f['close'],f['high'],f['low'],f['open']
        q,b,t,taker=f['quote_volume'],f['base_volume'],f['trade_count'],f['taker_buy_quote_volume']
        n=p.get('window',1)
        r=log_return(c,1)
        tp=(h+l+c)/3
        if operation=='field': value=f[p['field']]
        elif operation=='log_return': value=log_return(c,p['lag'])
        elif operation=='candle_shape':
            shapes=dict(body=c-o,range=h-l,upper_wick=h-maximum(o,c),lower_wick=-maximum(-o,-c)-l)
            value=shapes[p['part']]/c.shift()
        elif operation=='sma_distance': value=c/c.rolling(n)-1
        elif operation=='sma_separation':
            value=c.rolling(p['fast'])/c.rolling(p['slow'])-1
            if p['change']: value=value-value.shift(p['change'])
        elif operation=='ema_distance': value=c/c.smooth(n)-1
        elif operation=='ema_change':
            ema=c.smooth(n);value=ema/ema.shift(p['lag'])-1
        elif operation=='log_regression':
            logged=c.log(); weights=np.arange(n)-(n-1)/2; raw=np.full(len(c),np.nan)
            if len(c)>=n: raw[n-1:]=np.convolve(logged.v.to_numpy(),weights[::-1],mode='valid')/np.sum(weights**2)
            value=Signal(raw,logged.rolling(n).r)
            if p['output']=='r2': value=(value*value*(np.sum(weights**2)/n)/logged.rolling(n,'var',ddof=0)).clip(0,1)
        elif operation=='efficiency': value=(c-c.shift(n)).abs()/(c-c.shift()).abs().rolling(n,'sum')
        elif operation=='rsi':
            delta=c-c.shift(); gains=positive(delta).smooth(n,wilder=True);losses=positive(-delta).smooth(n,wilder=True)
            value=100*gains/(gains+losses)
        elif operation=='stochastic':
            value=100*(c-l.rolling(n,'min'))/(h.rolling(n,'max')-l.rolling(n,'min'))
            if p['output']=='d':value=value.rolling(p['smooth'])
        elif operation=='macd':
            line=c.smooth(p['fast'])-c.smooth(p['slow'])
            if p['output']=='line':value=line/c
            else:
                signal=line.smooth(p['signal'])
                value=(signal if p['output']=='signal' else line-signal)/c
        elif operation=='cci':
            average=tp.rolling(n)
            deviation=Signal(tp.v.rolling(n,min_periods=n).apply(lambda x:np.abs(x-x.mean()).mean(),raw=True),average.r)
            value=(tp-average)/(deviation*.015)
        elif operation=='directional_movement':
            up=h-h.shift();down=l.shift()-l
            dependency=np.maximum(up.r,down.r)
            plus=Signal(np.where((up.v>down.v)&(up.v>0),up.v,0),dependency).smooth(n,wilder=True)
            minus=Signal(np.where((down.v>up.v)&(down.v>0),down.v,0),dependency).smooth(n,wilder=True)
            # TR cancels in normalized DI balance, but remains a real input
            # dependency (including the prior close) of Wilder's DI definition.
            tr=maximum(h-l,(h-c.shift()).abs(),(l-c.shift()).abs()).smooth(n,wilder=True)
            plus_di=plus/tr;minus_di=minus/tr
            value=(plus_di-minus_di)/(plus_di+minus_di)
            if p['output']=='adx':value=(100*value.abs()).smooth(n,wilder=True)
        elif operation in ('realized_variation','variance_ratio','downside_share'):
            minutes=CADENCE_MS[self.cadence]//MINUTE
            def total(window,field='variation'):
                if window%minutes:raise ValueError('Variation window must contain complete update bars.')
                return f[field].rolling(window//minutes,'sum')
            if operation=='realized_variation': value=total(n).sqrt()
            elif operation=='variance_ratio':value=(total(p['short'])/p['short'])/(total(p['long'])/p['long'])
            else:value=total(n,'downside')/total(n)
        elif operation=='atr_fraction': value=maximum(h-l,(h-c.shift()).abs(),(l-c.shift()).abs()).smooth(n,wilder=True)/c
        elif operation=='bollinger':
            mean=c.rolling(n);std=c.rolling(n,'std',ddof=0);width=std*(2*p['deviations'])
            value=(c-(mean-p['deviations']*std))/width if p['output']=='position' else width/mean
        elif operation=='range':
            high=h.rolling(n,'max');low=l.rolling(n,'min')
            value=(c-low)/(high-low) if p['output']=='location' else c/(high if p['output']=='high' else low)-1
        elif operation=='rolling_sum':value=f[p['field']].rolling(n,'sum')
        elif operation=='relative_activity':value=q/q.shift().rolling(n)
        elif operation=='activity_zscore':value=(q-q.shift().rolling(n))/q.shift().rolling(n,'std',ddof=0)
        elif operation=='taker_imbalance':value=2*taker.rolling(n,'sum')/q.rolling(n,'sum')-1
        elif operation=='vwap_distance':value=c/(q.rolling(n,'sum')/b.rolling(n,'sum'))-1
        elif operation=='obv_balance':value=((c-c.shift()).map(np.sign)*b).rolling(n,'sum')/b.rolling(n,'sum')
        elif operation=='mfi':
            delta=tp-tp.shift();flow=tp*b
            flow=Signal(flow.v,np.maximum(flow.r,delta.r))
            pos=mask_value(flow,delta.v>0).rolling(n,'sum');neg=mask_value(flow,delta.v<0).rolling(n,'sum')
            value=100*pos/(pos+neg)
        elif operation=='cmf':value=(((2*c-h-l)/(h-l))*b).rolling(n,'sum')/b.rolling(n,'sum')
        elif operation=='mean_trade_size':value=q.rolling(n,'sum')/t.rolling(n,'sum')
        elif operation=='activity_change':
            current=q.rolling(n,'sum');value=current/current.shift(n)-1
        elif operation=='return_moment':
            variance=r.rolling(n,'var',ddof=0);causes=variance.r.copy()
            causes[(variance.v<=0)&(causes==0)]=6
            if p['output']=='skew':raw=r.v.rolling(n,min_periods=n).skew()*(n-2)/np.sqrt(n*(n-1))
            else:raw=(r.v.rolling(n,min_periods=n).kurt()*(n-2)*(n-3)/(n-1)-6)/(n+1)
            causes[(~np.isfinite(raw))&(causes==0)]=6
            value=Signal(raw,causes)
        elif operation=='return_autocorrelation':value=correlation(r,r.shift(p['lag']),n)
        elif operation=='return_volume_correlation':value=correlation(r,(1+b).log(),n)
        elif operation=='adjacent_returns':
            if p['output']=='mean_change':
                average=r.rolling(n);value=average-average.shift(n)
            else:
                variance=r.rolling(n,'var',ddof=0);prior=variance.shift(n)
                value=(variance/prior).log()
                causes=np.maximum(variance.r,prior.r)
                causes[((variance.v<=0)|(prior.v<=0))&(causes==0)]=6
                value=Signal(value.v,causes)
        else:raise ValueError('Unknown market calculation: '+operation)
        self.cache[cachekey]=value
        return value


def calculate(frame,*,symbol,cadence):
    calc=Calculations(frame,cadence)
    columns={'symbol':pa.array([symbol]*len(frame),type=pa.string()),'end_ms':frame['end_ms'].cast(pa.int64()),'source_gap':frame['source_gap']}
    for item in FEATURES:
        if item['cadence']!=cadence:continue
        columns[item['name']],columns[item['name']+'__reason']=calc.compute(item).as_arrow()
    # Private complete-hour close supports longer pair returns without adding
    # an extra counted asset feature or reconstructing prices from rounded returns.
    if cadence=='hour':
        columns['_close'],columns['_close__reason']=calc.fields['close'].as_arrow()
    return pa.table(columns)


def calculate_pair(btc,eth):
    sources={}
    for symbol,table in [('btc',btc),('eth',eth)]:
        frame=table.to_pandas().set_index('end_ms')
        if frame.index.duplicated().any() or (frame.index%HOUR!=0).any():raise ValueError('Duplicate or unaligned paired hour candles.')
        sources[symbol]=frame
    alltimes=sources['btc'].index.union(sources['eth'].index)
    times=np.arange(alltimes.min(),alltimes.max()+HOUR,HOUR,dtype=np.int64) if len(alltimes) else np.array([],dtype=np.int64)
    fields={};gaps=np.zeros(len(times),dtype=bool)
    for symbol,frame in sources.items():
        source=frame.reindex(times)
        absent=~np.isin(times,frame.index)
        before_source=times<frame.index.min() if len(frame) else np.ones(len(times),dtype=bool)
        gaps|=(absent|source['source_gap'].astype('boolean').fillna(True).to_numpy(dtype=bool)) & ~before_source
        for name in ('log_return_1h','log_return_24h','log_return_7d','_close'):
            vals=source[name].to_numpy(dtype=float)
            causes=np.array([REASON_CODES.get(x,0 if pd.isna(x) else 3) for x in source[name+'__reason']],dtype=np.uint8)
            causes[absent]=4
            causes[before_source]=1
            fields[(symbol,name)]=Signal(vals,causes)
    columns=dict(symbol=pa.array(['ETH_BTC']*len(times),type=pa.string()),end_ms=pa.array(times,type=pa.int64()),source_gap=pa.array(gaps))
    br,er=fields['btc','log_return_1h'],fields['eth','log_return_1h']
    for item in FEATURES:
        if item['cadence']!='pair':continue
        p=item['parameters']
        if item['operation']=='pair_return_difference':
            if p['lag'] in (24,168):
                field='log_return_24h' if p['lag']==24 else 'log_return_7d'
                value=fields['eth',field]-fields['btc',field]
            else:value=log_return(fields['eth','_close'],p['lag'])-log_return(fields['btc','_close'],p['lag'])
        elif p['output']=='volatility_ratio':value=(er.rolling(p['window'],'var',ddof=0)/br.rolling(p['window'],'var',ddof=0)).sqrt()
        else:value=correlation(br,er,p['window'],beta=p['output']=='beta')
        columns[item['name']],columns[item['name']+'__reason']=value.as_arrow()
    return pa.table(columns)
