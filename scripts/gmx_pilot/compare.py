"""Compare actual ordered-identity/economic records across Parquet layouts."""
import argparse
import json
from pathlib import Path
import time
import duckdb
from .data import save_json


def paths(folder,name):
    p=folder/(name+'.parquet')
    if p.exists():return [str(p)]
    manifest=json.loads((folder/'run-manifest.json').read_text())
    return [str(folder/r['path']) for r in manifest['tables'].get(name,[])]


def compare(reference,actual,out,normalize_decimal_text=True):
    started=time.perf_counter();con=duckdb.connect()
    con.execute("SET memory_limit='16GB'");con.execute('SET threads=8')
    names=['source_records','source_instructions','execution_journal','simulated_fills',
           'account_snapshots','position_summary','combined_positions','scenario_summary']
    report=[]
    actual_config=json.loads((actual/'config.json').read_text())
    windows=[w['id'] for w in actual_config['windows']]
    capitals=actual_config['capitals']
    for name in names:
        a=con.read_parquet(paths(reference,name),union_by_name=True,hive_partitioning=False)
        b=con.read_parquet(paths(actual,name),union_by_name=True,hive_partitioning=False)
        columns=[c for c in a.columns if c!='elapsed_seconds']
        missing=set(columns)-set(b.columns)
        if missing:raise ValueError((name,missing))
        # Decimal values are stored as text. Skipping mathematically zero closed
        # exposures can change "0.00" to "0", without changing a value. Remove
        # insignificant fractional zeros exactly, without float/DECIMAL casts.
        types=dict(zip(a.columns,map(str,a.types)))
        def project(column):
            q='"'+column+'"'
            identity=(column.endswith(('_id','_ids','_raw')) or column in
                      ('account','window_id','scenario_id','capital'))
            if not normalize_decimal_text or name.startswith('source_') or types[column]!='VARCHAR' or identity:return q
            return (f"CASE WHEN regexp_full_match({q}, '[+-]?0([.]0+)?([eE][+-]?[0-9]+)?') THEN '0' "
                    f"WHEN regexp_full_match({q}, '-?[0-9]+[.][0-9]+') THEN rtrim(rtrim({q}, '0'), '.') "
                    f'ELSE {q} END AS {q}')
        fields=','.join(project(c) for c in columns)
        a.create_view('a',replace=True);b.create_view('b',replace=True)
        predicate='window_id IN ('+','.join("'"+x.replace("'","''")+"'" for x in windows)+')'
        if 'capital' in columns:predicate+=' AND capital IN ('+','.join("'"+c+"'" for c in capitals)+')'
        aa=f'SELECT {fields} FROM a WHERE {predicate}'
        bb=f'SELECT {fields} FROM b'
        left=con.execute(f'SELECT count(*) FROM (({aa}) EXCEPT ALL ({bb}))').fetchone()[0]
        right=con.execute(f'SELECT count(*) FROM (({bb}) EXCEPT ALL ({aa}))').fetchone()[0]
        count=con.execute(f'SELECT count(*) FROM ({bb})').fetchone()[0]
        report.append(dict(table=name,actual_rows=count,reference_only=left,actual_only=right,
            equal=left==right==0,compared_columns=columns,
            additional_columns=sorted(set(b.columns)-set(columns)-{'elapsed_seconds'})))
    con.close()
    result=dict(status='passed' if all(r['equal'] for r in report) else 'failed',
        reference=str(reference),actual=str(actual),tables=report,elapsed_seconds=time.perf_counter()-started,
        method='Exact multiset equality on every original field except elapsed_seconds; insignificant fractional zeros in economic decimal text normalized without rounding/casts. Source raw records and identities remain exact. Event/source sequence included. Extra diagnostic fields listed separately. No numeric tolerance used.')
    save_json(out,result)
    if result['status']!='passed':raise AssertionError(result)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--actual',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=compare(a.reference,a.actual,a.output)
    print(json.dumps(dict(status=r['status'],tables=len(r['tables']),elapsed_seconds=r['elapsed_seconds'])))
