#!/usr/bin/env python3
"""Read-only, bounded Perp v1 historical pilot. Raw responses remain local."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '.local/perp-v1-pilot'
CH = '0x5d9593586b4b5edbd23e7eba8d88fd8f09d83ebd'
START, END = 13508000, 13542559
RPC_URL = 'https://rpc.gnosischain.com/'
OFFLINE = False
EVENTS = {
    'PositionChanged': ('address,address,uint256,uint256,int256,uint256,int256,int256,int256,uint256,uint256,uint256,int256', ['margin','positionNotional','exchangedPositionSize','fee','positionSizeAfter','realizedPnl','unrealizedPnlAfter','badDebt','liquidationPenalty','spotPrice','fundingPayment']),
    'MarginChanged': ('address,address,int256,int256', ['amount','fundingPayment']),
    'PositionLiquidated': ('address,address,uint256,uint256,uint256,address,uint256', ['positionNotional','positionSize','liquidationFee','liquidator','badDebt']),
    'PositionAdjusted': ('address,address,int256,uint256,uint256', ['newPositionSize','oldLiquidityIndex','newLiquidityIndex']),
    'PositionSettled': ('address,address,uint256', ['valueTransferred']),
}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def rpc(calls, tag):
    """Cache exact requests; bound cumulative network work, including failures."""
    OUT.mkdir(parents=True, exist_ok=True)
    payload = [{'jsonrpc':'2.0','id':i+1,'method':method,'params':params}
               for i,(method,params) in enumerate(calls)]
    request_bytes = json.dumps(payload, sort_keys=True).encode()
    key = hashlib.sha256(request_bytes).hexdigest()
    path = OUT / 'rpc' / (key+'.json')
    if path.exists():
        cached = json.loads(path.read_text())
        if 'response' not in cached:
            raise RuntimeError(f'Cached failed request {path}: {cached.get("error")}')
        assert cached['request'] == payload, 'Cached request identity differs'
        response = cached['response']
    else:
        if OFFLINE:
            raise RuntimeError(f'Offline evidence missing for {tag}: {path}')
        ledger_path = OUT / 'root-ledger.json'
        ledger = json.loads(ledger_path.read_text()) if ledger_path.exists() else {'http_attempts':0,'logical_methods':0,'bytes':0}
        if ledger['http_attempts'] >= 64 or ledger['logical_methods']+len(calls)>400 or ledger['bytes']>=32*1024*1024:
            raise RuntimeError('Local read-only pilot budget reached')
        ledger['http_attempts']+=1
        ledger['logical_methods']+=len(calls)
        save(ledger_path,ledger)
        record = {'url':RPC_URL,'tag':tag,'at':datetime.now(timezone.utc).isoformat(),'request':payload}
        try:
            req=urllib.request.Request(RPC_URL,data=request_bytes,headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=30) as r:
                raw=r.read(min(4*1024*1024,32*1024*1024-ledger['bytes'])+1)
                record['http_status']=r.status
            ledger['bytes']+=len(raw)
            save(ledger_path,ledger)
            record['bytes']=len(raw)
            record['sha256']=hashlib.sha256(raw).hexdigest()
            if len(raw)>4*1024*1024 or ledger['bytes']>32*1024*1024:
                raise RuntimeError('Response exceeds pilot read cap')
            response=json.loads(raw)
            if not isinstance(response,list):
                raise ValueError('Expected JSON-RPC batch response')
            record['response']=response
        except Exception as exc:
            record['error']=str(exc)
            save(path,record)
            raise
        save(path,record)
        time.sleep(0.2)
    indexed={x['id']:x for x in response}
    return [indexed[i+1] for i in range(len(calls))]


def result(item):
    if 'error' in item:
        raise RuntimeError(item['error'])
    return item['result']


def decode(log, topics):
    event=topics.get(log['topics'][0])
    base={'block':int(log['blockNumber'],16),'transaction_index':int(log['transactionIndex'],16),'log_index':int(log['logIndex'],16),'transaction_hash':log['transactionHash'],'block_hash':log['blockHash'],'event':event or 'unknown','topic0':log['topics'][0]}
    if not event:
        return base
    assert len(log['topics'])==3
    types=EVENTS[event][0].split(',')[2:]
    words=[log['data'][i:i+64] for i in range(2,len(log['data']),64)]
    assert len(words)==len(types), (event,len(words),len(types))
    addresses=['0x'+x[-40:] for x in log['topics'][1:]]
    base['trader'],base['amm'] = addresses[::-1] if event in ('PositionAdjusted','PositionSettled') else addresses
    values={}
    for name,kind,word in zip(EVENTS[event][1],types,words):
        n=int(word,16)
        values[name]='0x'+word[-40:] if kind=='address' else str(n-2**256 if kind=='int256' and n>=2**255 else n)
    base['values']=values
    return base


def collect():
    hashes=rpc([('web3_sha3',['0x'+f'{name}({spec[0]})'.encode().hex()]) for name,spec in EVENTS.items()], 'event signatures')
    topics={result(r):name for name,r in zip(EVENTS,hashes)}
    save(OUT/'event-topics.json',topics)
    headers=rpc([('eth_getBlockByNumber',[hex(b),False]) for b in (START-1,START,END)],'period boundaries')
    save(OUT/'boundaries.json',[result(x) for x in headers])
    logs=[]
    for a in range(START,END+1,4320):
        b=min(a+4319,END)
        chunk=result(rpc([('eth_getLogs',[{'address':CH,'fromBlock':hex(a),'toBlock':hex(b)}])],f'CH {a}-{b}')[0])
        assert isinstance(chunk,list)
        assert len(chunk)<10000, 'Possible provider result cap; split the range'
        assert all(a<=int(x['blockNumber'],16)<=b and x['address'].lower()==CH and not x.get('removed',False) for x in chunk)
        logs.extend(chunk)
        print(f'{a}-{b}: {len(chunk)} logs',flush=True)
    logs.sort(key=lambda x: tuple(int(x[k],16) for k in ('blockNumber','transactionIndex','logIndex')))
    identities=[(x['blockHash'],x['transactionHash'],x['logIndex']) for x in logs]
    assert len(identities)==len(set(identities))
    save(OUT/'clearinghouse-logs.json',logs)
    decoded=[decode(x,topics) for x in logs]
    save(OUT/'clearinghouse-decoded.json',decoded)
    summary={'start_block':START,'end_block':END,'log_count':len(logs),'event_counts':dict(Counter(x['event'] for x in decoded)),'trader_count':len({x['trader'] for x in decoded if 'trader' in x}),'market_addresses':sorted({x['amm'] for x in decoded if 'amm' in x})}
    save(OUT/'collection-summary.json',summary)
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['collect'])
    args=parser.parse_args()
    collect()
