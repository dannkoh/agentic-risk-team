"""Verify real start-window availability and causality of the shared catalogue."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from .market_feature_build import build_store, build_tables, build_pair, sha
from .market_feature_specs import FEATURES, CADENCE_MS, CADENCE_OFFSETS, MINUTE
from .shared_market_features import SharedMarketFeatures
from .feature_diagnostics import compare_development_stores, WINDOWS, epoch


def compare_entire_prefix(prefix, store):
    """Equality only, not outcome/selection statistics, across all earlier rows."""
    first=json.loads((prefix/'manifest.json').read_text())
    later=json.loads((store/'manifest.json').read_text())
    mapping={(f['symbol'],f['cadence']):f for f in later['files']}
    db=duckdb.connect();checks=[]
    for entry in first['files']:
        key=(entry['symbol'],entry['cadence']);other=mapping[key]
        db.read_parquet(str(prefix/entry['path'])).create_view('earlier',replace=True)
        db.read_parquet(str(store/other['path'])).create_view('later',replace=True)
        fields=[f['name'] for f in first['catalogue']['features'] if f['cadence']==entry['cadence']]
        numeric=' + '.join(f'CAST(a."{n}" IS DISTINCT FROM b."{n}" AS BIGINT)' for n in fields)
        reasons=' + '.join(f'CAST(a."{n}__reason" IS DISTINCT FROM b."{n}__reason" AS BIGINT)' for n in fields)
        finite=' + '.join(f'CAST(a."{n}" IS NOT NULL AS BIGINT)' for n in fields)
        rows,matched,different,reason_changes,finite_count=db.execute(f'SELECT count(*),count(b.end_ms),coalesce(sum({numeric}),0),coalesce(sum({reasons}),0),coalesce(sum({finite}),0) FROM earlier a LEFT JOIN later b USING(symbol,end_ms)').fetchone()
        check=dict(symbol=key[0],cadence=key[1],rows=rows,matched_rows=matched,feature_cells=rows*len(fields),finite_values=finite_count,
            exact_numeric_or_null_changes=different,reason_changes=reason_changes)
        checks.append(check)
        if rows!=matched or different or reason_changes:raise AssertionError(check)
    db.close()
    return dict(status='passed',scope='Every feature cell before2023-08-02 cutoff, including prehistory; exact equality only, no feature selection or outcome inspection',
                feature_cells=sum(c['feature_cells'] for c in checks),finite_values=sum(c['finite_values'] for c in checks),series=checks)


def recursive_seed_examples(store):
    records=[]
    for symbol in ('BTCUSDT','ETHUSDT'):
        rows=pq.ParquetFile(store/symbol/'week.parquet').read(columns=['end_ms','distance_ema_26w']).to_pylist()
        first=next((r['end_ms'] for r in rows if r['distance_ema_26w'] is not None),None)
        for name,lo,hi in WINDOWS:
            eligible=[r['end_ms'] for r in rows if r['end_ms']<=epoch(lo)]
            last=max(eligible) if eligible else None
            updates=(last-first)//(7*86400000) if first is not None and last is not None and last>=first else None
            records.append(dict(symbol=symbol,window=name,feature='distance_ema_26w',seed_at_ms=first,updates_after_seed=updates,
                remaining_weight_of_initial_seed=(25/27)**updates if updates is not None else None,
                interpretation='Own-state seed coefficient only; not an error bound or a claim of predictive quality. All valid historical weekly inputs consumed.'))
    return records


def run(root,store,out):
    out.mkdir(parents=True,exist_ok=False)
    final=SharedMarketFeatures(store)
    endpoint=epoch('2023-08-02')
    prefix=out/'prefix-store'
    prefix_manifest=build_store(root,prefix,end_ms=endpoint)
    comparison=compare_development_stores(prefix,store)
    entire_prefix=compare_entire_prefix(prefix,store)
    if comparison['null_pattern_changes'] or comparison['reason_changes'] or comparison['finite_values_compared']!=comparison['exactly_equal_numeric_values']:
        raise AssertionError('Future extension changed an already available feature.')
    original_start=epoch('2021-08-01')
    source=json.loads((root/'_control/manifests/binance-files.json').read_text())
    db=duckdb.connect();db.execute("SET threads=8");db.execute("SET memory_limit='16GB'")
    baseline={}
    for symbol in ('BTCUSDT','ETHUSDT'):
        paths=[str(root/f['path']) for f in source['files'] if f['path'].startswith(f'market_data/tables/candles/symbol={symbol}/interval=1m/') and f['path'].endswith('.parquet')]
        db.read_parquet(paths,hive_partitioning=False).create_view('baseline_source',replace=True)
        funds=[str(root/f['path']) for f in source['files'] if f['path'].startswith(f'funding_and_fees/funding/tables/symbol={symbol}/') and f['path'].endswith('.parquet')]
        funding=db.read_parquet(funds,hive_partitioning=False).filter(f'settlement_time_ms>={original_start} AND settlement_time_ms<={endpoint}').to_arrow_table()
        baseline[symbol]=build_tables('baseline_source',funding,symbol=symbol,start_ms=original_start+MINUTE,end_ms=endpoint,connection=db,
            funding_coverage=[dict(start_ms=original_start,end_ms=endpoint+1)])
    baseline['ETH_BTC']={'pair':build_pair(baseline['BTCUSDT']['hour'],baseline['ETHUSDT']['hour'])}
    before={};requirements=[]
    for symbol,tables in baseline.items():
        before[symbol]={}
        for cadence,table in tables.items():
            times=table['end_ms'].to_numpy()
            for label,lo,hi in WINDOWS:
                t=epoch(lo);eligible=(times<=t).nonzero()[0]
                row=table.slice(int(eligible[-1]),1).to_pylist()[0] if len(eligible) else {}
                before[symbol].setdefault(label,{}).update({f['name']:dict(value=row.get(f['name']),reason=row.get(f['name']+'__reason','insufficient_history')) for f in FEATURES if f['cadence']==cadence})
    windows=[]
    for label,lo,hi in WINDOWS:
        t=epoch(lo);items=[]
        for symbol in ('BTCUSDT','ETHUSDT','ETH_BTC'):
            now=final.read(symbol,observation_time_ms=t)
            delivered={name:dict(value=value,reason=row['missing'].get(name)) for group in now['groups'].values() for row in group['rows'] for name,value in row['values'].items()}
            old=before[symbol][label]
            resolved=[name for name,v in old.items() if v['reason'] and delivered[name]['reason'] is None]
            still={name:v['reason'] for name,v in delivered.items() if v['reason']}
            items.append(dict(symbol=symbol,total=len(delivered),before_finite=sum(v['reason'] is None for v in old.values()),
                after_finite=sum(v['reason'] is None for v in delivered.values()),resolved=resolved,unavailable=still,
                before_missing={name:v['reason'] for name,v in old.items() if v['reason']}))
            for f in FEATURES:
                if (symbol=='ETH_BTC') != (f['scope']=='pair'):continue
                interval=f['update_interval_ms']; offset=f['alignment_offset_ms']
                asof=(t-offset)//interval*interval+offset if interval else t
                requirements.append(dict(window=label,symbol=symbol,feature=f['name'],observation_ms=t,calculation_end_ms=asof,
                    minimum_source_start_ms=asof-f['required_history_ms'],history_requirement=f['history_requirement'],
                    recursive=f['initialisation'],available=delivered[f['name']]['reason'] is None,missing_reason=delivered[f['name']]['reason']))
        windows.append(dict(window=label,t0_utc=lo+'T00:00:00+00:00',series=items))
    result=dict(status='complete',before_source_start_utc='2021-08-01T00:00:00+00:00',
        baseline='Same128 recipes recalculated with only original source coverage; not the superseded25-feature catalogue. This does not change any account start or capital.',
        windows=windows,future_extension=comparison,entire_prefix=entire_prefix,prefix_build_seconds=prefix_manifest['build_seconds'],
        source_manifest=final.manifest['source_manifest'],store_manifest=dict(path=str(store/'manifest.json'),sha256=sha(store/'manifest.json')),
        unavailable_policy='Never forward/zero fill; gaps and mathematical undefinedness remain explicit. Initial readiness is not recursive convergence.')
    (out/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
    (out/'feature-history-requirements.json').write_text(json.dumps(requirements,indent=2)+'\n')
    (out/'recursive-initialisation.json').write_text(json.dumps(recursive_seed_examples(store),indent=2)+'\n')
    print(json.dumps(result,indent=2))
    db.close()
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--canonical-root',type=Path,required=True);p.add_argument('--store',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.canonical_root.resolve(),a.store.resolve(),a.output.resolve())

if __name__=='__main__':main()
