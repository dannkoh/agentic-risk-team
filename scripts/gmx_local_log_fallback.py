"""Narrow, request-bound recovery for a proven single-block Config log timeout.

The owning writer alone invokes recover. Both requests use its existing service
bucket and cache; this module does not create tasks, advance cursors, or claim
historical rule/chain completeness. verify_page is entirely local.
"""
from __future__ import annotations

import gzip
import importlib
import json
import re

from gmx_local_store import Deferred, canonical, digest

ALLOWED_URLS = frozenset({'https://arbitrum.drpc.org'})
STRATEGY = 'exact_block_hash_fallback'


def _trigger(value):
    if isinstance(value, BaseException):
        if not isinstance(value,Deferred):
            return None
        value = str(value)
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if (not isinstance(value, dict) or not set(value).issubset({'code','message','data'})
            or type(value.get('code')) is not int
            or value['code'] != -32000 or value.get('message') != 'log query timed out'):
        return None
    return canonical(value)


def eligible(task, trigger):
    return (task.get('source_module') == 'gmx_local_rules' and task.get('entity') == 'configWrites'
            and task.get('dialect') == 'rpc_logs' and task.get('protocol') == 'v2'
            and _trigger(trigger) is not None)


def _url(value):
    if not isinstance(value,str) or value not in ALLOWED_URLS:
        raise ValueError('Exact-block fallback URL is not an explicitly evidenced HTTPS endpoint')
    return value


def _integer(value, label):
    if type(value) is not int or value < 0:
        raise ValueError('Expected nonnegative integer ' + label)
    return value


def _quantity(value, label):
    if not isinstance(value, str) or not re.fullmatch(r'0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)', value):
        raise ValueError('Invalid native hexadecimal ' + label)
    return int(value,16)


def _hash(value):
    if not isinstance(value,str) or not re.fullmatch(r'0x[0-9a-fA-F]{64}',value):
        raise ValueError('Invalid native block hash')
    return value.lower()


def _request(method, params):
    return {'jsonrpc':'2.0','id':1,'method':method,'params':params}


def _range(task, lo, hi):
    _integer(lo,'from block'); _integer(hi,'exclusive end block')
    if lo >= hi:
        raise ValueError('Invalid native log block interval')
    if task.get('from_block') is not None and lo < _integer(task['from_block'],'task from block'):
        raise ValueError('Log interval precedes task scope')
    if task.get('to_block_exclusive') is not None and hi > _integer(task['to_block_exclusive'],'task end block'):
        raise ValueError('Log interval exceeds task scope')


def _payload(task, *, lo=None, hi=None, block_hash=None):
    query = {'address':task['address']}
    if block_hash is not None:
        query['blockHash'] = _hash(block_hash)
    else:
        query.update(fromBlock=hex(lo),toBlock=hex(hi-1))
    if task.get('topics'):
        query['topics'] = task['topics']
    return _request('eth_getLogs',[query])


def _read(store, ref, expected_sha=None):
    if not isinstance(ref,str):
        raise ValueError('Missing retained fallback evidence reference')
    file = (store.root/ref).resolve()
    if not file.is_relative_to(store.root.resolve()):
        raise ValueError('Fallback evidence escapes dataset root')
    raw = file.read_bytes()
    sha = digest(raw)
    if expected_sha is not None and sha != expected_sha:
        raise ValueError('Retained fallback evidence raw checksum differs')
    try:
        envelope = json.loads(gzip.decompress(raw))
    except (OSError,ValueError) as exc:
        raise ValueError('Invalid retained fallback evidence envelope') from exc
    return envelope, sha


def _validate_envelope(envelope, url, payload, service):
    fingerprint = digest(canonical({'url':url,'method':'POST','payload':payload}).encode())
    if (not isinstance(envelope,dict) or envelope.get('success') is not True
            or envelope.get('status') != 200 or envelope.get('truncated') is not False
            or envelope.get('method') != 'POST' or envelope.get('url') != url
            or envelope.get('service') != service
            or canonical(envelope.get('request')) != canonical(payload)
            or envelope.get('request_fingerprint') != fingerprint):
        raise ValueError('Retained log/header request binding differs')
    body = envelope.get('body')
    if (not isinstance(body,str) or digest(body.encode()) != envelope.get('body_sha256')
            or len(body.encode()) != envelope.get('response_bytes')):
        raise ValueError('Retained log/header body checksum or size differs')
    response = json.loads(body)
    if (not isinstance(response,dict) or response.get('jsonrpc') != '2.0'
            or type(response.get('id')) is not int or response['id'] != 1
            or 'error' in response or response.get('result') is None):
        raise ValueError('Invalid retained log/header RPC result')
    return response


def _header(store, task, number, ref, expected_sha=None):
    envelope, sha = _read(store,ref,expected_sha)
    response = _validate_envelope(envelope,task['url'],_request('eth_getBlockByNumber',[hex(number),False]),task['service'])
    header = response['result']
    if not isinstance(header,dict) or _quantity(header.get('number'),'header number') != number:
        raise ValueError('Fallback header height differs from requested block')
    block_hash = _hash(header.get('hash'))
    _hash(header.get('parentHash'))
    timestamp = _quantity(header.get('timestamp'),'header timestamp')
    for key in ('start','end'):
        if task.get(key) is not None:
            _integer(task[key],'task '+key)
    if (task.get('start') is not None and timestamp < task['start']
            or task.get('end') is not None and timestamp >= task['end']):
        raise ValueError('Fallback header time lies outside frozen task interval')
    return header, block_hash, timestamp, sha, response


def _logs(task, response, lo, hi, block_hash=None, timestamp=None):
    logs = response['result']
    module = importlib.import_module(task.get('source_module','gmx_local_'+task['protocol']))
    module.validate_logs(task,logs,lo,hi)
    for log in logs:
        if log.get('removed') is not False:
            raise ValueError('Removed status must be explicitly false')
        if block_hash is not None and (_hash(log.get('blockHash')) != block_hash
                or _quantity(log.get('blockNumber'),'log block number') != lo):
            raise ValueError('Fallback log differs from verified header number/hash')
        if timestamp is not None and log.get('blockTimestamp') is not None:
            if _quantity(log['blockTimestamp'],'log timestamp') != timestamp:
                raise ValueError('Fallback log time differs from verified header')
        for index,wanted in enumerate(task.get('topics') or []):
            if wanted is None:
                continue
            allowed = wanted if isinstance(wanted,list) else [wanted]
            if index >= len(log['topics']) or log['topics'][index].lower() not in {v.lower() for v in allowed}:
                raise ValueError('Returned log does not match original topic filter')
    return logs


def recover(store, task, number, trigger):
    """Return None if ineligible; otherwise (logs, raw_ref, page_metadata).

    Caller must invoke only after the original failed range is exactly one block.
    Errors/deferrals from either request propagate without advancing that block.
    """
    configured = store.config.get('exact_block_log_fallback_url')
    if configured is None or not eligible(task,trigger):
        return None
    fallback_url = _url(configured)
    _integer(number,'fallback block')
    _range(task,number,number+1)
    response, header_ref = store.request(task,_request('eth_getBlockByNumber',[hex(number),False]),method='POST')
    _,block_hash,timestamp,header_sha,retained = _header(store,task,number,header_ref)
    if canonical(response) != canonical(retained):
        raise ValueError('Header request result differs from retained evidence')
    # Same immutable logical task and service bucket; only this HTTP route differs.
    routed = {**task,'url':fallback_url}
    payload = _payload(task,block_hash=block_hash)
    response, raw_ref = store.request(routed,payload,method='POST')
    envelope,_ = _read(store,raw_ref)
    retained = _validate_envelope(envelope,fallback_url,payload,task['service'])
    if canonical(response) != canonical(retained):
        raise ValueError('Fallback result differs from retained evidence')
    logs = _logs(task,retained,number,number+1,block_hash,timestamp)
    return logs,raw_ref,{'log_query_strategy':STRATEGY,'fallback_url':fallback_url,
        'fallback_header_ref':header_ref,'fallback_header_sha256':header_sha,
        'fallback_block_hash':block_hash,'fallback_trigger':_trigger(trigger)}


def verify_page(store, task, page, envelope):
    """Replay exact normal/fallback request binding and return validated raw logs."""
    lo,hi = page['from_block'],page['to_block_exclusive']
    _range(task,lo,hi)
    retained,_ = _read(store,page['raw_ref'],page['raw_sha256'])
    if canonical(retained) != canonical(envelope):
        raise ValueError('Page envelope differs from retained original')
    strategy = page.get('log_query_strategy')
    if strategy in (None,'numeric_block_range'):
        response = _validate_envelope(envelope,task['url'],_payload(task,lo=lo,hi=hi),task['service'])
        return _logs(task,response,lo,hi)
    if strategy != STRATEGY or hi != lo+1 or not eligible(task,page.get('fallback_trigger')):
        raise ValueError('Invalid single-block fallback strategy/scope/trigger')
    fallback_url = _url(page.get('fallback_url'))
    if not page.get('fallback_header_sha256'):
        raise ValueError('Fallback page lacks pinned header checksum')
    _,block_hash,timestamp,_,_ = _header(store,task,lo,page['fallback_header_ref'],page['fallback_header_sha256'])
    if page.get('fallback_block_hash') != block_hash:
        raise ValueError('Fallback page block hash differs from retained header')
    response = _validate_envelope(envelope,fallback_url,_payload(task,block_hash=block_hash),task['service'])
    return _logs(task,response,lo,hi,block_hash,timestamp)
