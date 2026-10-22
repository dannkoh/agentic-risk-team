"""Manifest-pinned local reads and deterministic Parquet outputs."""
import hashlib
import json
import re
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def serial(value):
    if isinstance(value,Decimal): return str(value)
    if isinstance(value,Path): return str(value)
    if isinstance(value,dict): return {k:serial(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [serial(v) for v in value]
    return value


def save_json(path,value):
    Path(path).write_text(json.dumps(serial(value),sort_keys=True,indent=2,allow_nan=False)+'\n')


def write_parquet(path,rows):
    rows=[serial(r) for r in rows]
    keys=sorted(set().union(*(r.keys() for r in rows))) if rows else ['_empty']
    table=pa.Table.from_pylist([{k:r.get(k) for k in keys} for r in rows]) if rows else pa.table({'_empty':pa.array([],type=pa.bool_())})
    pq.write_table(table,path,compression='zstd')


def load_config(path):
    config=json.loads(Path(path).read_text())
    windows=config['windows']
    by_account={}
    for w in windows:
        w['account']=w['account'].lower()
        for key in ('start','end'):
            w[key+'_ms']=int(datetime.fromisoformat(w[key]).replace(tzinfo=timezone.utc).timestamp()*1000)
        if not 0 < w['end_ms']-w['start_ms'] <= 30*86400000:
            raise ValueError('Window exceeds30days or is empty')
        by_account.setdefault(w['account'],[]).append(w)
    if len(by_account)>8 or any(len(v)>2 for v in by_account.values()) or len({w['id'] for w in windows})!=len(windows):
        raise ValueError('Pilot account/window bounds violated')
    if config['commission']!='0.0005' or Decimal(config['slippage'])!=0 or Decimal(config['extra_forced_exit_charge'])!=0:
        raise ValueError('Pilot cost configuration differs from authorized baseline')
    return config


class Market:
    def __init__(self,candles,funding,inputs=None):
        self.candles=candles
        self.funding=funding
        self.inputs=inputs or []

    def opens(self,t):
        return {a:self.candles[a][t]['open'] for a in ('BTC','ETH')}

    def completed(self,asset,t):
        start=(t//60000)*60000-60000
        row=self.candles[asset][start]
        if row['completed_at_ms']>t:
            raise ValueError('Future candle selected')
        return row

    @classmethod
    def load(cls,root,windows):
        manifest=root/'_control/manifests/binance-files.json'
        inv=json.loads(manifest.read_text())
        # Only months touched by the bounded windows plus one preceding minute.
        ranges=[(w['start_ms']-60000,w['end_ms']) for w in windows]
        selected=[]
        for f in inv['files']:
            p=f['path']
            if not p.endswith('.parquet'): continue
            m=re.search(r'year=(\d+)/month=(\d+)',p)
            if not m:continue
            y,mo=map(int,m.groups())
            begin=int(datetime(y,mo,1,tzinfo=timezone.utc).timestamp()*1000)
            end=int(datetime(y+(mo==12),1 if mo==12 else mo+1,1,tzinfo=timezone.utc).timestamp()*1000)
            if any(begin<=hi and end>lo for lo,hi in ranges):
                if sha(root/p)!=f['sha256']:raise ValueError('Market input checksum mismatch: '+p)
                selected.append(f)
        con=duckdb.connect();con.execute("SET memory_limit='2GB'");con.execute('SET threads=2')
        def read(paths,fields,timefield):
            if not paths:return []
            pred=' OR '.join(f'({timefield}>={lo} AND {timefield}<={hi})' for lo,hi in ranges)
            rel=con.read_parquet([str(root/p) for p in paths],hive_partitioning=False)
            cur=rel.filter(pred).project(fields).execute()
            names=[d[0] for d in cur.description]
            return [dict(zip(names,r)) for r in cur.fetchall()]
        cs=read([f['path'] for f in selected if f['path'].startswith('market_data/tables/candles/')],
                'symbol,open_time_ms,completed_at_ms,open_raw,close_raw,source_id,source_ref,source_sha256','open_time_ms')
        fs=read([f['path'] for f in selected if f['path'].startswith('funding_and_fees/funding/tables/')],
                'symbol,settlement_time_ms,funding_rate_raw,source_id','settlement_time_ms')
        candles={'BTC':{},'ETH':{}}
        for r in cs:
            a=r['symbol'].removesuffix('USDT');t=r['open_time_ms']
            if t in candles[a]: raise ValueError('Duplicate canonical candle')
            candles[a][t]=dict(open=Decimal(r['open_raw']),close=Decimal(r['close_raw']),
                completed_at_ms=r['completed_at_ms'],open_time_ms=t,source_id=r['source_id'],
                source_ref=r['source_ref'],source_sha256=r['source_sha256'])
        funding=[];seen=set()
        for r in fs:
            key=(r['symbol'],r['settlement_time_ms'])
            if key in seen: raise ValueError('Duplicate canonical funding event')
            seen.add(key)
            funding.append(dict(asset=r['symbol'].removesuffix('USDT'),time_ms=r['settlement_time_ms'],
                rate=r['funding_rate_raw'],source_id=str(r['source_id'])+':'+str(r['settlement_time_ms']),
                parent_source_id=r['source_id']))
        con.close()
        return cls(candles,sorted(funding,key=lambda x:(x['time_ms'],x['asset'])),
                   [dict(path=str(manifest),sha256=sha(manifest))]+selected)
