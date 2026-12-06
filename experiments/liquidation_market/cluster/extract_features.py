"""DANA job: cut the per-symbol 128 market features (and the shared minute-aligned features, for the ETH/BTC
correlations and the longer-horizon indicators) to the development window.

Keeps rows whose candle end (by_symbol: candle_end_utc; shared: timestamp_ms, the observation time) lies in
[2024-06-28T00:00Z, 2025-01-01T00:00Z]. Nothing later is written. Prints schemas, row counts and gap checks.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import datetime as dt
import hashlib
import json
import os

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq

SRC = DATA_ROOT + '/MarketData/features/market_128_by_symbol'
SH = DATA_ROOT + '/MarketData/features/shared_market_128/minute_aligned'
OUT = DATA_ROOT + '/census/features'
LO = dt.datetime(2024, 6, 28, tzinfo=dt.timezone.utc)
HI = dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc)
LO_MS, HI_MS = int(LO.timestamp() * 1000), int(HI.timestamp() * 1000)
os.makedirs(OUT, exist_ok=True)
report = {}


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 24), b''):
            h.update(b)
    return h.hexdigest()


names = json.load(open(f'{SRC}/feature_columns.json'))
for sym in ('BTCUSDT', 'ETHUSDT'):
    path = f'{SRC}/{sym}-features.parquet'
    d = ds.dataset(path, format='parquet')
    print(sym, 'schema:', d.schema, flush=True)
    meta = pq.ParquetFile(path).metadata
    print(sym, 'rows', meta.num_rows, 'row groups', meta.num_row_groups, flush=True)
    ftype = d.schema.field('candle_end_utc').type
    if pa.types.is_timestamp(ftype):
        lo, hi = pa.scalar(LO, type=pa.timestamp('us', tz='UTC')).cast(ftype), pa.scalar(HI, type=pa.timestamp('us', tz='UTC')).cast(ftype)
    else:
        raise SystemExit(f'unexpected candle_end_utc type {ftype}')
    t = d.to_table(filter=(ds.field('candle_end_utc') >= lo) & (ds.field('candle_end_utc') <= hi))
    t = t.sort_by('candle_end_utc')
    ce = t.column('candle_end_utc').cast(pa.timestamp('ms', tz='UTC')).cast(pa.int64()).to_numpy()
    diffs = np.unique(np.diff(ce))
    extra = [c for c in t.column_names if c not in names and c != 'candle_end_utc']
    nulls = {c: int(t.column(c).null_count) for c in t.column_names}
    nan = {c: int(np.isnan(t.column(c).to_numpy(zero_copy_only=False).astype(float)).sum()) for c in names}
    out = f'{OUT}/{sym}-features-2024H2.parquet'
    pq.write_table(t, out, compression='zstd')
    report[sym] = dict(rows=t.num_rows, first=int(ce[0]), last=int(ce[-1]), diffs_ms=[int(x) for x in diffs], extra_columns=extra,
                       columns=t.column_names, nulls_nonzero={k: v for k, v in nulls.items() if v}, nan_nonzero={k: v for k, v in nan.items() if v},
                       sha256=sha(out), bytes=os.path.getsize(out), candle_end_type=str(ftype))
    print(sym, json.dumps({k: v for k, v in report[sym].items() if k != 'columns'}), flush=True)

# shared minute-aligned set (observation time timestamp_ms)
for sym in ('BTCUSDT', 'ETHUSDT'):
    path = f'{SH}/{sym}-features.parquet'
    d = ds.dataset(path, format='parquet')
    print('shared', sym, 'schema:', d.schema, flush=True)
    t = d.to_table(filter=(ds.field('timestamp_ms') >= LO_MS) & (ds.field('timestamp_ms') <= HI_MS)).sort_by('timestamp_ms')
    ts = t.column('timestamp_ms').to_numpy()
    out = f'{OUT}/shared-{sym}-features-2024H2.parquet'
    pq.write_table(t, out, compression='zstd')
    m = ds.dataset(f'{SH}/{sym}-missing.parquet', format='parquet')
    tm = m.to_table(filter=(ds.field('timestamp_ms') >= LO_MS) & (ds.field('timestamp_ms') <= HI_MS)).sort_by('timestamp_ms')
    outm = f'{OUT}/shared-{sym}-missing-2024H2.parquet'
    pq.write_table(tm, outm, compression='zstd')
    report['shared_' + sym] = dict(rows=t.num_rows, first=int(ts[0]), last=int(ts[-1]), diffs_ms=[int(x) for x in np.unique(np.diff(ts))],
                                   columns=t.column_names, nulls_nonzero={c: int(t.column(c).null_count) for c in t.column_names if t.column(c).null_count},
                                   sha256=sha(out), bytes=os.path.getsize(out), missing_rows=tm.num_rows, missing_sha256=sha(outm))
    print('shared', sym, json.dumps({k: v for k, v in report['shared_' + sym].items() if k != 'columns'}), flush=True)

json.dump(report, open(f'{OUT}/extract_report.json', 'w'), indent=1)
print('done', flush=True)
