"""Independent arithmetic and exact restart comparisons for completed runs."""
import argparse
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import sqlite3
import time

import pyarrow.parquet as pq

from .data import save_json, sha
from .development_market import ParquetTradeTape

D = Decimal
CORE = ('runs','reviews','review_positions','requests','actions','outcomes','notes','tool_traces')


def read_store(folder):
    con = sqlite3.connect((folder/'evidence.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
    con.row_factory = sqlite3.Row
    return con


def equal_money(left,right):
    left,right=D(left),D(right)
    return left.is_finite() and right.is_finite() and abs(left-right) <= D('1e-18')


def require(condition,message):
    if not condition:
        raise AssertionError(message)


def numeric_history(con):
    """Authenticated published history, with empty outbox required at completion."""
    require(con.execute('SELECT COUNT(*) FROM history_outbox').fetchone()[0]==0,
            'Unflushed history remains.')
    families={}
    parts=0
    for row in con.execute('SELECT family,path,sha256,rows FROM history_parts'):
        require(sha(row['path'])==row['sha256'],'Numeric history checksum mismatch.')
        records=pq.ParquetFile(row['path']).read().to_pylist()
        require(len(records)==row['rows'],'Numeric history part row count differs from its manifest.')
        families.setdefault(row['family'],[]).extend(records)
        parts+=1
    for family,records in families.items():
        identifiers=[row['record_id'] for row in records]
        require(len(identifiers)==len(set(identifiers)),f'Duplicate numerical row identifier in {family}.')
    return families,parts


def verify(folder, coverage):
    if not __debug__:
        raise RuntimeError('Run accounting verification without Python optimization; checks must remain enabled.')
    began = time.perf_counter()
    con, tape = read_store(folder),ParquetTradeTape(coverage)
    summary = json.loads((folder/'summary.json').read_text())
    require(summary['status']=='complete','Run is not complete.')
    current_runs={run['run_id'] for run in summary['runs']}
    counts = dict(review_account_identities=0,position_quantities=0,request_timing=0,
                  filled_receipts=0,persisted_execution_fills=0,outcome_reconciliations=0,note_support_boundaries=0)
    details = []
    try:
        histories,parts=numeric_history(con)
        persisted_fills={}
        for record in histories.get('fills',()):
            fill=json.loads(record['record_json'])
            if fill.get('request_id'):
                persisted_fills.setdefault(fill['request_id'],[]).append(fill)
        checked_fills=set()
        with localcontext() as ctx:
            ctx.prec=90
            for row in con.execute('SELECT * FROM reviews'):
                state=json.loads(row['full_state_json']); a=state['account']
                assert equal_money(a['equity'],D(a['cash'])+D(a['unrealised']))
                assert equal_money(a['remaining_room'],D(a['equity'])-D(a['peak_equity'])*D('.9'))
                assert equal_money(a['initial_margin'],D(a['gross'])*D(a['initial_margin_rate']))
                assert equal_money(a['maintenance_margin'],D(a['gross'])*D(a['maintenance_margin_rate']))
                assert state['observation_time_ms']==row['observation_time_ms']<=row['availability_time_ms']
                require(equal_money(a['gross'],sum((D(p['marked_notional']) for p in state['positions']),D(0))),
                        'Individual positions do not reconcile to account gross exposure.')
                require(equal_money(a['unrealised'],sum((D(p['unrealised']) for p in state['positions']),D(0))),
                        'Individual positions do not reconcile to account unrealised PnL.')
                require(len({p['leg_id'] for p in state['positions']})==len(state['positions']),
                        'Duplicate active position identity at review.')
                for p in state['positions']:
                    price=D(state['valuations'][p['asset']]['price'])
                    require(D(p['qty'])!=0 and D(p['qty'])*D(p['side'])>0,'Position quantity and direction disagree.')
                    require(state['valuations'][p['asset']]['time_ms']<=row['observation_time_ms'],
                            'Review contains a future position valuation.')
                    assert equal_money(p['marked_notional'],abs(D(p['qty']))*price)
                    assert equal_money(p['unrealised'],D(p['qty'])*(price-D(p['entry'])))
                    assert all(ref['available_at_ms']<=row['observation_time_ms'] for ref in p['source_links'])
                    counts['position_quantities']+=1
                counts['review_account_identities']+=1
            for row in con.execute('SELECT * FROM requests'):
                request=json.loads(row['request_json'])
                require(row['submission_time_ms']==request['submission_time_ms'],
                        'Persisted request and row submission times disagree.')
                assert request['submission_time_ms']==request['observation_time_ms']+request['decision_tool_elapsed_ms']
                assert row['effective_time_ms']==row['submission_time_ms']+request['additional_execution_delay_ms']
                counts['request_timing']+=1
                latest=con.execute('SELECT * FROM actions WHERE request_id=? ORDER BY availability_time_ms DESC,sequence DESC LIMIT 1',(row['request_id'],)).fetchone()
                if latest is None: raise AssertionError('Submitted request has no available status.')
                receipt=json.loads(latest['receipt_json'])
                if receipt['status']=='filled':
                    expected=tape.first_after(receipt['asset'],row['effective_time_ms'])
                    assert expected['time_ms']==receipt['execution_time_ms']>row['effective_time_ms']
                    assert expected['aggregate_id']==receipt['aggregate_id']
                    assert D(receipt['execution_price'])==expected['price']
                    qty,price=D(receipt['filled_quantity']),D(receipt['execution_price'])
                    before,after=receipt['position_before_execution'],receipt['remaining_position']
                    require(qty>0 and qty<=abs(D(before['qty'])),'Executed quantity exceeds available holdings.')
                    signed=D(before['side'])*qty
                    assert equal_money(D(before['qty'])-signed,after['qty'])
                    assert equal_money(receipt['realised_pnl'],signed*(price-D(before['entry'])))
                    assert equal_money(receipt['fee'],qty*price*D(receipt['commission_rate']))
                    assert D(receipt['account_state']['equity'])==D(receipt['account_state']['cash'])+D(receipt['account_state']['unrealised']) or equal_money(receipt['account_state']['equity'],D(receipt['account_state']['cash'])+D(receipt['account_state']['unrealised']))
                    if row['run_id'] in current_runs:
                        actual=persisted_fills.get(row['request_id'],[])
                        require(len(actual)==1,'A filled request must have exactly one persisted execution fill.')
                        actual=actual[0]
                        require(actual['time_ms']==receipt['execution_time_ms'] and actual['run_id']==row['run_id']
                                and actual['leg_id']==request['leg_id'],
                                'Execution fill identity/time differs from its request/receipt.')
                        for field,expected_value in (('quantity_delta',-signed),('quantity_after',D(after['qty'])),
                                               ('fill_price',price),('commission_delta',D(receipt['fee'])),
                                               ('realised_delta',D(receipt['realised_pnl']))):
                            require(equal_money(actual[field],expected_value),f'Persisted execution {field} differs from its receipt.')
                        checked_fills.add(row['request_id'])
                        counts['persisted_execution_fills']+=1
                    counts['filled_receipts']+=1
                    details.append(dict(request_id=row['request_id'],aggregate_id=expected['aggregate_id'],
                        source_id=expected['source_id'],execution_time_ms=expected['time_ms'],quantity=str(qty),
                        full_close=receipt['full_close'],fee=receipt['fee']))
            for row in con.execute('SELECT * FROM outcomes'):
                assert row['period_start_ms']<=row['period_end_ms']<=row['availability_time_ms']
                values=json.loads(row['value_json'])
                assert equal_money(values['equity'],D(values['realised'])+D(values['unrealised'])+D(values['funding'])-D(values['commission']))
                evidence=json.loads(row['evidence_json'])
                measured=evidence['measurements'] if row['provenance']=='alternative_replay' else evidence
                period=measured['period']
                require(period['start_ms']==row['period_start_ms'] and period['end_ms']==row['period_end_ms'],
                        'Outcome period differs from recorded measurement evidence.')
                require(bool(row['incomplete_follow_up'])==period['incomplete_followup'] and
                        period['incomplete_followup']==(period['end_ms']<period['requested_end_ms']),
                        'Outcome incomplete-follow-up flag disagrees with its observed period.')
                require(set(values)==set(measured['account_changes']) and
                        all(equal_money(values[key],measured['account_changes'][key]) for key in values),
                        'Outcome value differs from its measured evidence.')
                if row['provenance']=='alternative_replay':
                    assert evidence['provenance']=='alternative_action_replay'
                    assert evidence['observed_historical_outcome'] is False
                    assert evidence['measured_end_ms']<=row['availability_time_ms']
                counts['outcome_reconciliations']+=1
            for row in con.execute('SELECT * FROM notes'):
                for ref in json.loads(row['evidence_refs_json']):
                    kind,identifier=ref.split(':',1)
                    if kind=='note':
                        name,revision=identifier.rsplit(':',1)
                        supported=con.execute('SELECT availability_time_ms FROM notes WHERE note_id=? AND revision=?',(name,int(revision))).fetchone()
                    else:
                        table,key,clock={'review':('reviews','review_id','availability_time_ms'),
                            'request':('requests','request_id','submission_time_ms'),
                            'action':('actions','action_id','availability_time_ms'),
                            'outcome':('outcomes','outcome_id','availability_time_ms'),
                            'tool':('tool_traces','trace_id','availability_time_ms')}[kind]
                        supported=con.execute(f'SELECT {clock} FROM {table} WHERE {key}=?',(identifier,)).fetchone()
                    assert supported is not None and supported[0]<=row['availability_time_ms']
                    counts['note_support_boundaries']+=1
        require(set(persisted_fills)==checked_fills,'Persisted discretionary fill has no matching filled request receipt.')
        errors=[dict(r) for r in con.execute('SELECT trace_id,tool_name,error FROM tool_traces WHERE error IS NOT NULL')]
        families={family:len(records) for family,records in histories.items()}
        actual_model=bool(summary.get('actual_model_run',False))
        return dict(status='passed',evidence_class='real source/market replay with '+
            ('model decisions' if actual_model else 'deterministic software decisions and fixture notes'),
            checks=counts,execution_examples=details,numerical_rows=families,history_parts_verified=parts,
            preserved_tool_errors=errors,tool_error_count=len(errors),
            elapsed_seconds=time.perf_counter()-began,actual_model_calls=summary['model_usage'].get(
                'actual_model_requests',summary['model_usage'].get('requests',0) if actual_model else 0),
            note_retrieval_traces=con.execute("SELECT COUNT(*) FROM tool_traces WHERE tool_name='search_notes' AND result_json<>'[]'").fetchone()[0],
            alternative_outcomes=con.execute("SELECT COUNT(*) FROM outcomes WHERE provenance='alternative_replay'").fetchone()[0],
            incomplete_outcomes=con.execute('SELECT COUNT(*) FROM outcomes WHERE incomplete_follow_up=1').fetchone()[0])
    finally:
        con.close();tape.close()


def logical_digests(folder):
    con=read_store(folder)
    result={}
    try:
        for table in CORE:
            records=[dict(r) for r in con.execute('SELECT * FROM '+table)]
            for row in records:
                for key,value in row.items():
                    if key.endswith('_json') and value is not None:
                        row[key]=json.loads(value)
            lines=sorted(json.dumps(r,sort_keys=True) for r in records)
            result[table]=dict(rows=len(records),sha256=hashlib.sha256('\n'.join(lines).encode()).hexdigest())
        histories,_=numeric_history(con)
        for family,records in histories.items():
            # Partition boundaries/global inter-account interleaving may differ
            # after a flush/restart. Preserve each run's native row ordering.
            records.sort(key=lambda row:(row['run_id'],row['record_id']))
            lines=[json.dumps(dict(run_id=row['run_id'],time_ms=row['time_ms'],
                record=json.loads(row['record_json'])),sort_keys=True) for row in records]
            result['history/'+family]=dict(rows=len(records),sha256=hashlib.sha256('\n'.join(lines).encode()).hexdigest())
        summary=json.loads((folder/'summary.json').read_text())
        require(summary['status']=='complete','Cannot claim completed-run equivalence for a partial summary.')
        result['final_accounts']=sorted(summary['runs'],key=lambda row:row['run_id'])
        return result
    finally: con.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--coverage',type=Path,required=True)
    parser.add_argument('--compare-other',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    result=verify(args.run,args.coverage)
    if args.compare_other:
        other_verification=verify(args.compare_other,args.coverage)
        left,right=logical_digests(args.run),logical_digests(args.compare_other)
        if left!=right:
            raise AssertionError('Interrupted/uninterrupted runs differ: '+str([k for k in set(left)|set(right) if left.get(k)!=right.get(k)]))
        result['restart_equivalence']=dict(exact=True,compared=left,other_run=str(args.compare_other.resolve()),
                                           other_verification=other_verification)
    save_json(args.out,result)
    print(json.dumps({k:v for k,v in result.items() if k not in ('execution_examples','restart_equivalence')}))


if __name__=='__main__': main()
