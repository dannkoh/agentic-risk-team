"""Bounded, hash-verified native block headers for retained GMX event blocks."""
from gmx_local_store import canonical, digest, Deferred


def related_tasks(task,logs):
    blocks={}
    for log in logs:
        number=int(log['blockNumber'],16)
        block_hash=log['blockHash'].lower()
        if number in blocks and blocks[number]!=block_hash:
            raise ValueError('Conflicting block hashes in a native event response')
        blocks[number]=block_hash
    selected=sorted(blocks.items())
    tasks=[]
    for first in range(0,len(selected),20):
        batch=[{'number':number,'hash':value} for number,value in selected[first:first+20]]
        child={'protocol':'chain','source_module':'gmx_local_headers','dialect':'rpc_headers',
               'entity':'blockHeaders','table':'block_headers','service':task['service'],'url':task['url'],
               'method':'POST','start':None,'end':None,'time_field':'timestamp',
               'scope':'headers_of_retained_gmx_event_blocks','blocks':batch,'max_response_bytes':1048576,
               'priority':15}
        child['id']='chain:blockHeaders:'+digest(canonical(child).encode())
        tasks.append(child)
    return tasks


def payload(task):
    return [{'jsonrpc':'2.0','id':i+1,'method':'eth_getBlockByNumber','params':[hex(block['number']),False]}
            for i,block in enumerate(task['blocks'])]


def parse(task,response):
    if not isinstance(response,list) or len(response)!=len(task['blocks']):
        raise Deferred('RPC batch did not return one result per requested block')
    replies={}
    for reply in response:
        if not isinstance(reply,dict) or reply.get('jsonrpc')!='2.0':
            raise ValueError('RPC header reply is not a JSON-RPC 2.0 envelope')
        ident=reply.get('id')
        if isinstance(ident,bool) or not isinstance(ident,int):
            raise ValueError('RPC header reply ID must be an integer')
        if 'error' in reply or not isinstance(reply.get('result'),dict):
            raise Deferred('RPC batch contains an error or missing header')
        if ident in replies:
            raise ValueError('RPC header batch repeats request identity')
        replies[ident]=reply['result']
    if set(replies)!=set(range(1,len(task['blocks'])+1)):
        raise ValueError('RPC header response IDs differ from requests')
    rows=[]
    for index,block in enumerate(task['blocks'],1):
        header=replies[index]
        if int(header['number'],16)!=block['number'] or header['hash'].lower()!=block['hash']:
            raise ValueError('Header number/hash disagrees with retained native logs')
        rows.append({'id':header['hash'].lower(),'block_number':block['number'],
                     'block_hash':header['hash'].lower(),'timestamp':int(header['timestamp'],16),
                     'parent_hash':header['parentHash'].lower(),'header_matches_event_block_hash':True,
                     'header_json':canonical(header),'transaction_count':len(header.get('transactions',[]))})
    return rows


def coverage(task,rows):
    return {'status':'available_response_collected','requested_blocks':len(task['blocks']),
            'verified_headers':len(rows),'minimum_timestamp':min((r['timestamp'] for r in rows),default=None),
            'maximum_timestamp':max((r['timestamp'] for r in rows),default=None),
            'gaps':[],'all_requested_headers_verified':len(rows)==len(task['blocks'])}
