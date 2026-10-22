"""Time the pilot's Decimal replay on a toy window, and size its snapshot output."""
import sys, types, time, io, json, tracemalloc
sys.modules.setdefault('duckdb', types.ModuleType('duckdb'))  # data.py imports it; unused here
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from decimal import Decimal
import numpy as np
import pyarrow as pa, pyarrow.parquet as pq
from gmx_pilot.replay import replay_window
from gmx_pilot.data import serial
import toy

N = int(sys.argv[1]) if len(sys.argv) > 1 else 43200
ACTIONS = int(sys.argv[2]) if len(sys.argv) > 2 else 300


class M:
    def __init__(self, candles, funding):
        self.candles, self.funding = candles, funding
    def opens(self, t):
        return {a: self.candles[a][t]['open'] for a in ('BTC', 'ETH')}
    def completed(self, asset, t):
        row = self.candles[asset][(t // 60000) * 60000 - 60000]
        assert row['completed_at_ms'] <= t
        return row


candles, funding, o, c = toy.market(N)
instr = toy.stream(N, ACTIONS)
mk = M(candles, funding)
window = dict(id='w', account='0xabc', start_ms=toy.START)
segment = dict(effective_end_ms=toy.START + N * 60000, censor_reasons=[], starting_convention='flat')
out = {}
for capital, regime in (('1000000', 'A'), ('25000', 'C')):
    rates = dict(A=dict(initial='0.10', maintenance='0.005'), C=dict(initial='0.01', maintenance='0.005'))[regime]
    t0 = time.perf_counter()
    res = replay_window(window, segment, instr, mk, capital, regime, rates, sink=None, capture_predecision=True)
    dt = time.perf_counter() - t0
    s = res['summary']
    rows = res['accounts']
    t1 = time.perf_counter()
    table = pa.Table.from_pylist([serial(r) for r in rows])
    buf = io.BytesIO(); pq.write_table(table, buf, compression='zstd')
    wt = time.perf_counter() - t1
    jt = pa.Table.from_pylist([serial(r) for r in res['journal']])
    jb = io.BytesIO(); pq.write_table(jt, jb, compression='zstd')
    out[f'{regime}_{capital}'] = dict(
        seconds=round(dt, 3), active_minutes=s['active_minutes'], snapshot_rows=len(rows),
        journal_rows=len(res['journal']), admissions=s['admissions'], rejections=s['rejections'],
        forced_exits=s['forced_exits'], minutes_per_core_second=round(s['active_minutes'] / dt),
        snapshot_columns=table.num_columns, snapshot_parquet_bytes=buf.tell(),
        snapshot_bytes_per_row=round(buf.tell() / len(rows), 1), journal_parquet_bytes=jb.tell(),
        serialize_write_seconds=round(wt, 3),
        minutes_per_core_second_incl_write=round(s['active_minutes'] / (dt + wt)),
        final_equity=str(s['equity']))
    Path(Path(__file__).parent / f'decimal_{regime}_{capital}.json').write_text(json.dumps(
        [dict(time_ms=r['time_ms'], equity=str(r['equity']), gross=str(r['gross'])) for r in rows]))
print(json.dumps(out, indent=1))

# Memory of the Decimal candle cache as Market.load builds it (per candle dict).
tracemalloc.start()
snap0 = tracemalloc.take_snapshot()
cm, _, _, _ = toy.market(20000, seed=5)
snap1 = tracemalloc.take_snapshot()
size = sum(st.size_diff for st in snap1.compare_to(snap0, 'filename'))
per = size / (2 * 20001)
print(json.dumps(dict(bytes_per_candle=round(per), full_2021_2026_GB=round(per * 2 * 2979360 / 1e9, 2))))
