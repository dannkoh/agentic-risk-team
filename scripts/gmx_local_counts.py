"""Monthly count observations for sizing target-market V2 extraction, not data rows."""
from datetime import datetime, timezone
from pathlib import Path
from gmx_local_store import canonical, digest, gql
import gmx_local_v2 as v2


def initial_tasks(config):
    schema_dir=Path(config['v2_schema_path']).parent
    mapping=v2.market_definitions(config,schema_dir)
    start=max(v2._epoch(config['study_start_utc']),v2._epoch(v2.FIRST_ACTIVITY_DAY))
    end=v2._epoch(config['followup_end_exclusive_utc'])
    tasks=[]
    for first,last in v2._periods(start,end,monthly=True):
        specifications=[]
        for asset in config['decision_assets']:
            markets=sorted(r['id'] for r in mapping if r['asset']==asset)
            for entity,field in [('positionChanges','market_in'),('tradeActions','marketAddress_in')]:
                child=v2._task(config['v2_schema_path'],entity,{field:markets},start=first,end=last,
                              asset=asset,scope='count_observation')
                specifications.append({'asset':asset,'entity':entity,'where':child['where'],
                                       'count_field':child['count_field']})
        task={'protocol':'v2','source_module':'gmx_local_counts','dialect':'squid_counts',
              'entity':'inventory_counts','table':'inventory_counts','service':v2.SERVICE,'url':v2.ENDPOINT,
              'method':'POST','start':first,'end':last,'time_field':'interval_start_timestamp',
              'scope':'monthly_indexer_count_observation','specifications':specifications,'priority':3,
              'max_response_bytes':1048576}
        task['id']='v2:inventory_counts:'+digest(canonical(task).encode())
        tasks.append(task)
    return tasks


def payload(task):
    return {'query':'{'+ ' '.join('c'+str(i)+':'+spec['count_field']+
        '(orderBy:id_ASC,first:1,where:'+gql(spec['where'])+'){totalCount}'
        for i,spec in enumerate(task['specifications']))+'}'}


def parse(task,response):
    if not isinstance(response,dict) or response.get('errors') or not isinstance(response.get('data'),dict):
        raise ValueError('Missing count response')
    rows=[]
    for i,spec in enumerate(task['specifications']):
        count=response['data'].get('c'+str(i),{}).get('totalCount')
        if not isinstance(count,int) or isinstance(count,bool) or count<0:
            raise ValueError('Missing exact indexer count')
        rows.append({'id':task['id']+':'+str(i),'decision_asset':spec['asset'],
                     'counted_entity':spec['entity'],'indexed_row_count':count,
                     'interval_start_timestamp':task['start'],'interval_end_exclusive_timestamp':task['end'],
                     'filter_json':canonical(spec['where']),'count_is_unique_accounts':False,
                     'count_is_chain_completeness_proof':False})
    return rows


def coverage(task,rows):
    return {'status':'available_response_collected','count_observations':len(rows),
            'indexed_entity_rows':sum(r['indexed_row_count'] for r in rows),
            'requested_start':task['start'],'requested_end_exclusive':task['end'],
            'full_entity_rows_downloaded_by_this_task':False,
            'gaps':[],'limitations':['Count query consistency does not prove complete chain indexing.']}
