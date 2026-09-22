"""Portable snapshots and chunked minute-aligned views of a shared feature store.

This materializes the reader's completed-cadence joins, not new indicators.
Funding calculations use the same FundingHistory helper as the live reader.
The exported column meanings come from this store; they are not interchangeable
with another 128-column feature package merely because the width is the same.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import resource
import sys
import time

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .data import sha
from .market_funding_features import FundingHistory, recipe
from .shared_market_features import SharedMarketFeatures

MINUTE = 60_000


def timestamp(value):
    """Parse explicit UTC milliseconds or an ISO timestamp carrying a timezone."""
    try:
        return int(value)
    except (ValueError, TypeError):
        at = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if at.tzinfo is None:
            raise ValueError('ISO timestamps must include a timezone, for example Z.')
        return int(at.astimezone(timezone.utc).timestamp()*1000)


def _selected(reader):
    return [item for item in reader.catalog()['features'] if item.get('default')]


def _range_table(reader, key, start, stop):
    series = reader._series.get(key)
    if series is None:
        return None
    tables = []
    for low, high, index in series['groups']:
        if high < start:
            continue
        if low >= stop:
            break
        table = reader._group(key, index)
        tables.append(table.filter(pc.and_(pc.greater_equal(table['end_ms'],start),pc.less(table['end_ms'],stop))))
    return pa.concat_tables(tables) if tables else pa.Table.from_batches([],schema=series['parquet'].schema_arrow)


def _cadence_columns(reader, symbol, cadence, definitions, times):
    step, offset = reader._cadences[cadence]
    expected = pa.array([((t-reader.availability_delay_ms-offset)//step)*step+offset for t in times],type=pa.int64())
    table = _range_table(reader,(symbol,cadence),expected[0].as_py(),expected[-1].as_py()+1)
    names = [d['name'] for d in definitions]
    if table is None or not table.num_rows:
        indices = pa.nulls(len(times),type=pa.int32())
    else:
        indices = pc.index_in(expected,value_set=table['end_ms'])
    absent = pc.is_null(indices)
    series = reader._series.get((symbol,cadence))
    first = series['groups'][0][0] if series and series['groups'] else None
    before = pa.array([True]*len(times)) if first is None else pc.less(expected,first)
    reason_when_absent = pc.if_else(before,'insufficient_history','stale_source_coverage')
    values, reasons = {}, {}
    for name in names:
        values[name] = pc.take(table[name],indices).cast(pa.float64()) if table is not None else pa.nulls(len(times),pa.float64())
        native = pc.take(table[name+'__reason'],indices).cast(pa.string()) if table is not None else pa.nulls(len(times),pa.string())
        reasons[name] = pc.if_else(absent,reason_when_absent,native)
    return values,reasons


class FundingGrid:
    """Reuse exact funding math at each possible state transition on a grid.

    Rates change on arrivals and rolling-window expirations. Coverage validity
    can change on a source interval edge or when a complete lookback becomes
    covered. Event timestamps remain unrounded inside FundingHistory; only the
    first observation minute affected by a change is aligned here.
    """
    def __init__(self, reader, symbol, definitions, start, end):
        self.definitions=definitions
        if not definitions:
            self.table=None
            return
        table=_range_table(reader,(symbol,'funding'),-(2**63),2**63-1)
        rows=table.to_pylist() if table is not None else []
        coverage=reader.manifest.get('funding_coverage',{}).get(symbol,[])
        history=FundingHistory(rows,coverage=coverage,store_end_ms=reader.manifest['end_ms'])
        windows={recipe(item)[1] for item in definitions}-{None}
        boundaries={reader.manifest['end_ms']+1}
        for row in history.events:
            boundaries.add(row['end_ms'])
            boundaries.update(row['end_ms']+window for window in windows)
        for span in coverage:
            boundaries.update((span['start_ms'],span['end_ms']))
            boundaries.update(span['start_ms']+window for window in windows)
        changes={start}
        for at in boundaries:
            observed=-(-(at+reader.availability_delay_ms)//MINUTE)*MINUTE
            if start<observed<end:
                changes.add(observed)
        result=[]
        for observed in sorted(changes):
            state=history.at(observed-reader.availability_delay_ms,definitions)
            result.append(dict(timestamp_ms=observed,**{key:state[key] for d in definitions
                for key in (d['name'],d['name']+'__reason')}))
        schema=pa.schema([('timestamp_ms',pa.int64()),*[(key,kind) for d in definitions
            for key,kind in ((d['name'],pa.float64()),(d['name']+'__reason',pa.string()))]])
        self.table=pa.Table.from_pylist(result,schema=schema)

    def columns(self,times):
        if self.table is None:
            return {},{}
        # searchsorted computes a last-known *funding state*, including each
        # expiry/coverage transition, rather than carrying an event-time sum.
        import numpy as np
        changes=self.table['timestamp_ms'].to_numpy()
        indices=pa.array(np.searchsorted(changes,times,side='right')-1,type=pa.int64())
        return ({d['name']:pc.take(self.table[d['name']],indices) for d in self.definitions},
                {d['name']:pc.take(self.table[d['name']+'__reason'],indices) for d in self.definitions})


def minute_batches(reader, symbol, start_ms, end_ms, *, chunk_rows=32768):
    """Yield value and missing-reason tables over [start,end), one UTC minute."""
    if symbol not in ('BTCUSDT','ETHUSDT'):
        raise ValueError('Export symbol must be BTCUSDT or ETHUSDT.')
    if (type(start_ms) is not int or type(end_ms) is not int or start_ms%MINUTE or end_ms%MINUTE
            or end_ms<=start_ms):
        raise ValueError('Export bounds must be increasing whole-minute UTC milliseconds.')
    if type(chunk_rows) is not int or chunk_rows<=0:
        raise ValueError('chunk_rows must be a positive integer.')
    if end_ms-MINUTE-reader.availability_delay_ms>reader.manifest['end_ms']:
        raise ValueError('Export would extend past the available feature-store cutoff.')
    selected=_selected(reader)
    names=[d['name'] for d in selected]
    by_cadence={cadence:[d for d in selected if d['cadence']==cadence]
                for cadence in dict.fromkeys(d['cadence'] for d in selected)}
    funding=FundingGrid(reader,symbol,by_cadence.get('funding',[]),start_ms,end_ms)
    for start in range(start_ms,end_ms,chunk_rows*MINUTE):
        reader._check_pins()
        times=list(range(start,min(end_ms,start+chunk_rows*MINUTE),MINUTE))
        values,reasons=funding.columns(times)
        for cadence,definitions in by_cadence.items():
            if cadence=='funding':continue
            v,r=_cadence_columns(reader,'ETH_BTC' if cadence=='pair' else symbol,cadence,definitions,times)
            values.update(v);reasons.update(r)
        for name in names:
            if not pc.all(pc.equal(pc.is_null(values[name]),pc.is_valid(reasons[name]))).as_py():
                raise ValueError('Value/reason consistency failure: '+name)
            if pc.any(pc.fill_null(pc.invert(pc.is_finite(values[name])),False)).as_py():
                raise ValueError('Nonfinite feature value: '+name)
        clock=pa.array(times,pa.int64())
        yield (pa.Table.from_arrays([clock,*[values[name] for name in names]],names=['timestamp_ms',*names]),
               pa.Table.from_arrays([clock,*[reasons[name] for name in names]],names=['timestamp_ms',*names]))
        reader._check_pins()


def export_store(folder, output, start_ms, end_ms, *, availability_delay_ms=0,
                 symbols=('BTCUSDT','ETHUSDT'),chunk_rows=32768):
    began=time.perf_counter();output=Path(output).expanduser().resolve()
    if not symbols or len(set(symbols))!=len(symbols) or any(s not in ('BTCUSDT','ETHUSDT') for s in symbols):
        raise ValueError('Choose distinct BTCUSDT/ETHUSDT symbols.')
    if output.exists():raise ValueError('Choose a fresh output directory; previous results are preserved.')
    reader=SharedMarketFeatures(folder,availability_delay_ms=availability_delay_ms)
    try:
        starts={symbol:start_ms for symbol in symbols}
        if start_ms is None:
            for symbol in symbols:
                series=reader._series.get((symbol,'minute'))
                if not series or not series['groups']:
                    raise ValueError('Source-origin export requires a nonempty native minute series.')
                starts[symbol]=-(-(series['groups'][0][0]+availability_delay_ms)//MINUTE)*MINUTE
        output.mkdir(parents=True)
        metadata=dict(status='building',format='minute_aligned_shared_market_features',
            start_ms=min(starts.values()),end_ms=end_ms,end_exclusive=True,observation_interval_ms=MINUTE,
            per_symbol_ranges={symbol:dict(start_ms=starts[symbol],end_ms=end_ms) for symbol in symbols},
            feature_count=len(_selected(reader)),availability_delay_ms=availability_delay_ms,
            source_store_manifest=dict(sha256=reader.identity,path='source-manifest.json'),
            source_store_original_path=str(reader.root),symbols=list(symbols),files=[],
            semantics='timestamp_ms is the observation time. Completed cadence values require end_ms + delay <= observation. Missing cadence rows remain null; no prices or rates are imputed.',
            compatibility='Names, formulas and units are defined by this copied catalogue; width 128 does not imply compatibility with a different 128-feature bundle.',
            pair_mapping='The same ETH_BTC relationship values appear in both asset files for a 128-column per-asset matrix; the native store retains them once.',
            missingness='Each *-missing.parquet mirrors feature columns; null reason means available, non-null reason accompanies a null numeric value.')
        (output/'manifest.json').write_text(json.dumps(metadata,indent=2)+'\n')
        (output/'source-manifest.json').write_bytes((reader.root/'manifest.json').read_bytes())
        (output/'catalogue.json').write_text(json.dumps(reader.catalog(),indent=2)+'\n')
        names=[d['name'] for d in _selected(reader)]
        (output/'feature_columns.json').write_text(json.dumps(names,indent=2)+'\n')
        for symbol in symbols:
            writers={};counts=0;nulls=0
            try:
                for values,reasons in minute_batches(reader,symbol,starts[symbol],end_ms,chunk_rows=chunk_rows):
                    for kind,table in (('features',values),('missing',reasons)):
                        if kind not in writers:
                            writers[kind]=pq.ParquetWriter(output/(symbol+'-'+kind+'.parquet'),table.schema,compression='zstd')
                        writers[kind].write_table(table,row_group_size=chunk_rows)
                    counts+=values.num_rows
                    nulls+=sum(values[name].null_count for name in names)
            finally:
                for writer in writers.values():writer.close()
            for kind in ('features','missing'):
                path=output/(symbol+'-'+kind+'.parquet')
                metadata['files'].append(dict(symbol=symbol,kind=kind,path=path.name,rows=counts,
                    bytes=path.stat().st_size,sha256=sha(path),null_feature_cells=nulls if kind=='features' else None))
        metadata.update(status='complete',elapsed_seconds=time.perf_counter()-began,
            peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=='darwin' else 1024),
            calculation='Native stored columns joined by completed cadence; funding uses the unchanged shared FundingHistory helper.',
            export_code=dict(path=str(Path(__file__).resolve()),sha256=sha(__file__)))
        reader._check_pins()
        (output/'manifest.json').write_text(json.dumps(metadata,indent=2)+'\n')
        return metadata
    finally:reader.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    snapshot=commands.add_parser('snapshot',help='Print the shared observation at one explicitly supplied time.')
    export=commands.add_parser('export',help='Write minute-aligned per-asset values and missing reasons over an explicit interval.')
    for command in (snapshot,export):
        command.add_argument('--store',type=Path,required=True)
        command.add_argument('--availability-delay-ms',type=int,default=0)
    snapshot.add_argument('--at',type=timestamp,required=True)
    export.add_argument('--start',type=lambda value: None if value=='source' else timestamp(value),required=True,
                        help='UTC time or source to begin each asset at its own first native minute.')
    export.add_argument('--end',type=timestamp,required=True)
    export.add_argument('--out',type=Path,required=True)
    export.add_argument('--symbols',nargs='+',choices=('BTCUSDT','ETHUSDT'),default=['BTCUSDT','ETHUSDT'])
    export.add_argument('--chunk-rows',type=int,default=32768)
    args=parser.parse_args()
    if args.command=='snapshot':
        reader=SharedMarketFeatures(args.store,availability_delay_ms=args.availability_delay_ms)
        try:result=reader.snapshot(args.at)
        finally:reader.close()
    else:
        result=export_store(args.store,args.out,args.start,args.end,
            availability_delay_ms=args.availability_delay_ms,symbols=args.symbols,chunk_rows=args.chunk_rows)
    print(json.dumps(result,indent=2,allow_nan=False))


if __name__=='__main__':main()
