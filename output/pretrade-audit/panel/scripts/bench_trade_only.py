"""How often a trade-time-only breach check misses or delays the minute-level first breach (toy paths)."""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import numpy as np
import toy, float_engine

N = 43200
caps = np.geomspace(500, 2e6, 400)
agg = dict(capitals=0, breach_minute_level=0, missed_trade_only=0, late_trade_only=0, delays_min=[])
for seed in range(12):
    _, funding, o, c = toy.market(N, seed=seed + 10)
    instr = toy.stream(N, 300 if seed % 2 else 3000, seed=seed + 100)
    idx, pnl, g, _ = float_engine.replay(instr, funding, o, c, toy.START, N, 0.0, 0.0, 0.005, unconstrained=True)
    order = np.argsort(idx, kind='stable'); idx, pnl = idx[order], pnl[order]
    trade_min = np.array(sorted({(r['decision_time_ms'] - toy.START) // 60000 for r in instr}))
    at_trade = np.isin(idx, trade_min)
    for cap in caps:
        eq = cap + pnl
        peak = np.maximum.accumulate(np.maximum(eq, cap))
        hit = np.flatnonzero(eq <= 0.9 * peak)
        et = eq[at_trade]
        pt = np.maximum.accumulate(np.maximum(et, cap))
        ht = np.flatnonzero(et <= 0.9 * pt)
        agg['capitals'] += 1
        if hit.size:
            agg['breach_minute_level'] += 1
            first = idx[hit[0]]
            if not ht.size:
                agg['missed_trade_only'] += 1
            else:
                late = idx[at_trade][ht[0]] - first
                if late > 0:
                    agg['late_trade_only'] += 1; agg['delays_min'].append(int(late))
d = np.array(agg.pop('delays_min'))
agg['median_delay_minutes'] = float(np.median(d)) if d.size else None
agg['p90_delay_minutes'] = float(np.percentile(d, 90)) if d.size else None
print(json.dumps(agg))
