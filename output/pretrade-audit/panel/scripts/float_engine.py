"""Float64 port of the replay: event loop in Python, minute marks vectorised between events.

Faithful to replay.py's order at a minute boundary: funding batch (valued at the completed
candle's close), then mark at the open with a maintenance check, then instructions (each
followed by a maintenance check). Between events the book is constant, so equity and gross are
affine in the two price paths and the maintenance test is one vectorised comparison.
"""
import numpy as np

MIN = 60000
A = {'BTC': 0, 'ETH': 1}


def replay(instr, funding, opens, closes, start, n, capital, im, mm, rate=5e-4, unconstrained=False):
    cash = float(capital)
    legs = {}                      # leg_id -> [asset, side, qty, entry]
    q = np.zeros(2); lng = np.zeros(2); sht = np.zeros(2); qe = 0.0   # aggregates
    forced = 0
    times = sorted({r['decision_time_ms'] for r in instr if r['fill_eligible']} | {f['time_ms'] for f in funding})
    by_t = {}
    for r in instr:
        by_t.setdefault(r['decision_time_ms'], []).append(r)
    fund_t = {}
    for f in funding:
        fund_t.setdefault(f['time_ms'], []).append(f)
    out_i, out_eq, out_gross = [], [], []
    held = lambda: bool(lng.any() or sht.any())

    def rebuild():
        nonlocal qe
        q[:] = 0; lng[:] = 0; sht[:] = 0; qe = 0.0
        for a, s, qty, e in legs.values():
            q[a] += qty; qe += qty * e
            (lng if s > 0 else sht)[a] += abs(qty)

    def equity_gross(i):
        p = opens[i]
        return cash - qe + q @ p, (lng + sht) @ p

    def close_all(i):
        nonlocal cash, forced
        forced += 1
        p = opens[i]
        for k, (a, s, qty, e) in list(legs.items()):
            if qty:
                cash += qty * (p[a] - e) - abs(qty) * p[a] * rate
                legs[k][2] = 0.0; legs[k][3] = 0.0
        rebuild()

    def maintenance(i):
        if unconstrained:
            return
        eq, g = equity_gross(i)
        if g > 0 and eq <= mm * g:
            close_all(i)

    def segment(i0, i1):
        """Mark minutes i0..i1-1 (no events inside); stop at the first maintenance breach."""
        if i1 <= i0 or not held():
            return i1
        p = opens[i0:i1]
        eq = cash - qe + p @ q
        g = p @ (lng + sht)
        if not unconstrained:
            hit = np.flatnonzero(eq <= mm * g)
            if hit.size:
                j = i0 + int(hit[0])
                out_i.append(np.arange(i0, j)); out_eq.append(eq[:j - i0]); out_gross.append(g[:j - i0])
                close_all(j)
                e2, g2 = equity_gross(j)
                out_i.append(np.array([j])); out_eq.append(np.array([e2])); out_gross.append(np.array([g2]))
                return j + 1
        out_i.append(np.arange(i0, i1)); out_eq.append(eq); out_gross.append(g)
        return i1

    i = 0
    for t in times:
        if t >= start + n * MIN:
            break
        k = (t - start) // MIN
        i = segment(i, k)
        if i > k:
            continue
        for f in fund_t.get(t, []):
            a = A[f['asset']]
            price = closes[k - 1, a] if k > 0 else opens[0, a]
            for leg in legs.values():
                if leg[0] == a and leg[2]:
                    cash += -leg[2] * price * float(f['rate'])
        if t in fund_t:
            # funding_batch checks maintenance at the previous mark's prices
            if not unconstrained and held():
                eq, g = equity_gross(k - 1 if k > 0 else 0)
                if g > 0 and eq <= mm * g:
                    close_all(k - 1 if k > 0 else 0)
        maintenance(k)
        for r in by_t.get(t, []):
            if not r['fill_eligible']:
                continue
            a = A[r['asset']]; s = int(r['side']); p = opens[k, a]
            leg = legs.setdefault(r['leg_id'], [a, s, 0.0, 0.0])
            if r['kind'] == 'increase':
                notional = float(r['notional']); fee = notional * rate
                eq, g = equity_gross(k)
                if not unconstrained and eq - fee < im * (g + notional):
                    continue  # rejected
                dq = s * notional / p
                leg[3] = (abs(leg[2]) * leg[3] + notional) / abs(leg[2] + dq)
                leg[2] += dq; cash -= fee
            else:
                if not leg[2]:
                    continue
                frac = 1.0 if r.get('full_close') else float(r['fraction_numerator_raw']) / float(r['fraction_denominator_raw'])
                dq = leg[2] * frac
                cash += dq * (p - leg[3]) - abs(dq) * p * rate
                leg[2] = 0.0 if frac == 1.0 else leg[2] - dq
                if not leg[2]:
                    leg[3] = 0.0
            rebuild()
            maintenance(k)
        e, g = equity_gross(k)
        if held() or t in by_t or t in fund_t:
            out_i.append(np.array([k])); out_eq.append(np.array([e])); out_gross.append(np.array([g]))
        i = k + 1
    i = segment(i, n)
    idx = np.concatenate(out_i) if out_i else np.array([], int)
    return idx, np.concatenate(out_eq) if out_eq else np.array([]), np.concatenate(out_gross) if out_gross else np.array([]), forced
