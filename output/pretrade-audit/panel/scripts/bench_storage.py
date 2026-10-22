"""Bytes per episode-minute for capital-independent per-minute paths, and for the event/segment table."""
import sys, io, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np, pyarrow as pa, pyarrow.parquet as pq
import toy

rng = np.random.default_rng(7)
o, c = toy.prices(400000, seed=3)        # ~9 months of shared minute opens
episodes, minutes, seg_rows = 400, 0, 0
cols = {k: [] for k in ('episode', 'minute', 'pnl', 'gross', 'btc_long', 'btc_short', 'eth_long', 'eth_short')}
segs = {k: [] for k in ('episode', 'minute', 'q_btc_long', 'q_btc_short', 'q_eth_long', 'q_eth_short', 'cash_less_cost')}
for e in range(episodes):
    n = int(rng.integers(500, 20000))                 # open minutes of this episode
    t0 = int(rng.integers(0, len(o) - n))
    k = max(2, n // int(rng.integers(30, 600)))       # events
    cuts = np.unique(np.r_[0, np.sort(rng.integers(1, n, size=k))])
    qty = np.zeros((len(cuts), 4)); cash = np.zeros(len(cuts))
    for j in range(len(cuts)):
        on = rng.random(4) < 0.4
        qty[j] = np.where(on, rng.lognormal(0.0, 1.5, 4), 0) * np.array([1, 1, 20, 20])
        cash[j] = (cash[j - 1] if j else 0) + rng.normal(0, 200)
    lens = np.diff(np.r_[cuts, n]); idx = np.repeat(np.arange(len(cuts)), lens)
    p = o[t0:t0 + n]
    nl = qty[idx] * np.repeat(p, 2, axis=1)            # btc_long, btc_short, eth_long, eth_short notionals
    pnl = cash[idx] + nl[:, 0] - nl[:, 1] + nl[:, 2] - nl[:, 3] - (qty[idx] * np.repeat(o[t0], 2)).sum(1)
    cols['episode'].append(np.full(n, e, np.int32)); cols['minute'].append(np.arange(t0, t0 + n, dtype=np.int32))
    cols['pnl'].append(pnl); cols['gross'].append(nl.sum(1))
    for j, name in enumerate(('btc_long', 'btc_short', 'eth_long', 'eth_short')):
        cols[name].append(nl[:, j])
    segs['episode'].append(np.full(len(cuts), e, np.int32)); segs['minute'].append((t0 + cuts).astype(np.int32))
    for j, name in enumerate(('q_btc_long', 'q_btc_short', 'q_eth_long', 'q_eth_short')):
        segs[name].append(qty[:, j])
    segs['cash_less_cost'].append(cash)
    minutes += n; seg_rows += len(cuts)
full = {k: np.concatenate(v) for k, v in cols.items()}
sg = {k: np.concatenate(v) for k, v in segs.items()}


def size(table, **kw):
    b = io.BytesIO(); pq.write_table(table, b, compression='zstd', **kw); return b.tell()


out = dict(episode_minutes=minutes, segment_rows=seg_rows)
for dtype in ('float64', 'float32'):
    t = pa.table({k: (v.astype(dtype) if v.dtype.kind == 'f' else v) for k, v in full.items()})
    raw = sum(col.nbytes for col in t.columns)
    out[dtype] = dict(raw_bytes_per_minute=round(raw / minutes, 1),
                      zstd_bytes_per_minute=round(size(t) / minutes, 1),
                      zstd_bss_bytes_per_minute=round(size(t, use_byte_stream_split=[k for k in full if full[k].dtype.kind == 'f']) / minutes, 1),
                      zstd9_bss_bytes_per_minute=round(size(t, compression_level=9, use_byte_stream_split=[k for k in full if full[k].dtype.kind == 'f']) / minutes, 1))
mixed = pa.table({'episode': full['episode'], 'minute': full['minute'], 'pnl': full['pnl'],
                  **{k: full[k].astype('float32') for k in ('gross', 'btc_long', 'btc_short', 'eth_long', 'eth_short')}})
out['pnl64_rest32'] = dict(zstd_bss_bytes_per_minute=round(size(mixed, use_byte_stream_split=['pnl', 'gross', 'btc_long', 'btc_short', 'eth_long', 'eth_short']) / minutes, 1))
st = pa.table(sg)
out['segment_table'] = dict(bytes_per_segment=round(size(st) / seg_rows, 1), bytes_per_minute_equivalent=round(size(st) / minutes, 3))
print(json.dumps(out, indent=1))
