"""Float64 engine vs the Decimal replay on the same toy window: speed and per-minute equity error."""
import sys, json, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np
import toy, float_engine

N = int(sys.argv[1]) if len(sys.argv) > 1 else 43200
ACTIONS = int(sys.argv[2]) if len(sys.argv) > 2 else 300
_, funding, o, c = toy.market(N)
instr = toy.stream(N, ACTIONS)
here = Path(__file__).parent
res = {}
for capital, regime, im in (('1000000', 'A', 0.10), ('25000', 'C', 0.01)):
    ref = json.loads((here / f'decimal_{regime}_{capital}.json').read_text())
    t_ref = np.array([r['time_ms'] for r in ref]); e_ref = np.array([float(r['equity']) for r in ref])
    reps = 20
    t0 = time.perf_counter()
    for _ in range(reps):
        idx, eq, g, forced = float_engine.replay(instr, funding, o, c, toy.START, N, float(capital), im, 0.005)
    dt = (time.perf_counter() - t0) / reps
    tm = toy.START + idx * 60000
    # The Decimal journal also writes the post-event state at event minutes; take the last value per minute.
    last = {}
    for t, e in zip(tm, eq):
        last[int(t)] = e
    lr = {}
    for t, e in zip(t_ref, e_ref):
        lr[int(t)] = e
    common = sorted(set(last) & set(lr))
    err = np.array([abs(last[t] - lr[t]) for t in common])
    res[f'{regime}_{capital}'] = dict(seconds=round(dt, 4), minutes=int(len(set(idx.tolist()))),
        minutes_per_core_second=round(len(set(idx.tolist())) / dt), compared_minutes=len(common),
        missing_in_float=len(set(lr) - set(last)), extra_in_float=len(set(last) - set(lr)),
        max_abs_equity_error_usd=float(err.max()), max_rel_error=float((err / np.abs([lr[t] for t in common])).max()))
print(json.dumps(res, indent=1))

# Unconstrained pass plus the analytic expansion for many capitals (first breach by searchsorted).
t0 = time.perf_counter()
idx, eq, g, _ = float_engine.replay(instr, funding, o, c, toy.START, N, 0.0, 0.0, 0.005, unconstrained=True)
pnl = eq
M = np.maximum.accumulate(np.maximum(pnl, 0.0))
D = 0.9 * M - pnl                      # breach at capital c iff D >= 0.1 c
R = np.maximum.accumulate(D)
caps = np.geomspace(500, 1e6, 1000)
first = np.searchsorted(R, 0.1 * caps)   # first minute index of breach per capital (len(R) = never)
dt = time.perf_counter() - t0
records = int((np.diff(R) > 0).sum()) + 1
brute = []
for cap in caps[::100]:
    hit = np.flatnonzero(cap + pnl <= 0.9 * np.maximum.accumulate(np.maximum(cap + pnl, cap)))
    brute.append(int(hit[0]) if hit.size else len(pnl))
print(json.dumps(dict(unconstrained_plus_1000_capitals_seconds=round(dt, 4), path_minutes=len(pnl),
    staircase_records=records, staircase_matches_brute_force=brute == first[::100].tolist())))
