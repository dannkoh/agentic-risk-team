"""Check the capital-invariance identity and the margin bounds against the real Decimal Engine.

Synthetic BTC/ETH minute paths (with jumps) and random GMX-like instruction streams (pyramiding,
hedged two-asset books, partial and full reductions, source liquidations, 8h funding).
For each stream: one unconstrained reference replay, then exact replays at capital = peak_gross / L
for L in {1,2,3,5,10,20} and IM in {10%,5%,1%}; compare against the shortcut's predictions.
"""
import sys, random, math
from decimal import Decimal as D, getcontext
getcontext().prec = 60
sys.path.insert(0, '/Users/daniel.koh/agentic-risk-team/scripts')
from gmx_pilot.engine import Engine

MIN = 60_000
LEGS = [('BTC', 1), ('BTC', -1), ('ETH', 1), ('ETH', -1)]


def make_market(rng, n):
    p = {'BTC': 40000.0, 'ETH': 2500.0}
    path = []
    for i in range(n):
        path.append({a: f'{v:.2f}' for a, v in p.items()})
        z = rng.gauss(0, 1)
        jump = rng.random() < 0.002
        for a, s in (('BTC', 0.0012), ('ETH', 0.0016)):
            r = s * (0.8 * z + 0.6 * rng.gauss(0, 1))
            if jump:
                r += rng.choice([-1, 1]) * rng.uniform(0.01, 0.04)
            p[a] *= math.exp(r)
    return path


def make_stream(rng, n):
    rows, times = [], sorted(rng.sample(range(1, n - 1), rng.randint(5, 40)))
    held = {k: 0 for k in LEGS}
    for t in times:
        leg = rng.choice(LEGS)
        if held[leg] == 0 or rng.random() < 0.6:
            kind = 'increase'
            notional = round(math.exp(rng.gauss(math.log(20000), 1.2)), 2)
            held[leg] += 1
            rows.append(dict(t=t, leg_id=f'{leg[0]}{leg[1]}', asset=leg[0], side=leg[1], kind=kind, notional=str(notional)))
        else:
            r = rng.random()
            if r < 0.15:
                rows.append(dict(t=t, leg_id=f'{leg[0]}{leg[1]}', asset=leg[0], side=leg[1], kind='source_liquidation'))
                held[leg] = 0
            elif r < 0.5:
                rows.append(dict(t=t, leg_id=f'{leg[0]}{leg[1]}', asset=leg[0], side=leg[1], kind='decrease', full_close=True))
                held[leg] = 0
            else:
                rows.append(dict(t=t, leg_id=f'{leg[0]}{leg[1]}', asset=leg[0], side=leg[1], kind='decrease',
                                 fraction=str(round(rng.uniform(0.05, 0.95), 4))))
    return rows


def replay(market, stream, funding, capital, im, mm='0.005'):
    """Mirror of replay.py's order: funding (previous close) -> mark (open) -> instructions; observe every step."""
    e = Engine(str(capital), str(im), mm)
    by_t = {}
    for r in stream:
        by_t.setdefault(r['t'], []).append(r)
    obs = []           # (minute, equity, gross) after every engine step
    incs = []          # per increase: (minute, status, equity_before_mark, commission, gross_post)
    first_rej = first_forced = None
    for t, prices in enumerate(market):
        if t in funding:
            e.funding_batch([dict(asset=a, rate=funding[t][a], valuation_price=market[t - 1][a], source_id=f'{a}{t}')
                             for a in ('BTC', 'ETH')], t * MIN)
        before = e.forced_exits
        s = e.mark(t * MIN, prices)
        obs.append((t, s['equity'], s['gross']))
        for r in by_t.get(t, []):
            pre = e.snapshot()
            out = e.instruction(dict(r, notional=r.get('notional')), t * MIN)
            for ev in out:
                if ev['event_type'] == 'instruction' and ev.get('kind') == 'increase':
                    incs.append((t, ev['status'], pre['equity'], D(r['notional']) * D('0.0005'), pre['gross'] + D(r['notional'])))
                    if ev['status'] == 'rejected' and first_rej is None:
                        first_rej = t
            s = e.snapshot()
            obs.append((t, s['equity'], s['gross']))
        if e.forced_exits > before and first_forced is None:
            first_forced = t
    return obs, incs, first_rej, first_forced


def first_breach(obs, capital):
    peak = D(capital)
    for i, (t, eq, g) in enumerate(obs):
        peak = max(peak, eq)
        if eq <= D('0.9') * peak:
            return t, i
    return None, None


def main(seeds=150, n=3000):
    stats = dict(streams=0, runs=0, identity_violations=0, shortcut_breach_mismatch=0, shortcut_reject_mismatch=0,
                 forced_before_breach=0, reject_before_breach={}, max_lev_before_breach={})
    for seed in range(seeds):
        rng = random.Random(seed)
        market = make_market(rng, n)
        stream = make_stream(rng, n)
        funding = {t: {a: f'{rng.gauss(0.0001, 0.0004):.6f}' for a in ('BTC', 'ETH')} for t in range(480, n, 480)}
        BIG = 10 ** 12
        ref_obs, ref_incs, _, _ = replay(market, stream, funding, BIG, '0.000001', '0.000001')
        pnl = [(t, eq - BIG, g) for t, eq, g in ref_obs]
        peak_gross = max(g for _, _, _, _, g in ref_incs) if ref_incs else D(0)
        if not peak_gross:
            continue
        stats['streams'] += 1
        for im in ('0.10', '0.05', '0.01'):
            for L in (1, 2, 3, 5, 10, 20):
                c = peak_gross / D(L)
                obs, incs, rej, forced = replay(market, stream, funding, c, im)
                stats['runs'] += 1
                tb, ib = first_breach(obs, c)
                # identity: before the first capital-dependent event, equity == c + reference PnL
                stop = min(x for x in (rej, forced, n) if x is not None)
                for (t, eq, g), (t2, p, g2) in zip(obs, pnl):
                    if t >= stop:
                        break
                    if abs(eq - (c + p)) > D('1e-40') or g != g2:
                        stats['identity_violations'] += 1
                        break
                # shortcut breach: first obs with 0.9*max(0, max PnL) - PnL >= 0.1 c
                M, pred_tb = D(0), None
                for t, p, g in pnl:
                    M = max(M, p)
                    if D('0.9') * M - p >= D('0.1') * c:
                        pred_tb = t
                        break
                # shortcut rejection: c + PnL_pre - commission < IM * G_post
                pred_rej = None
                for (t, st, eqpre, comm, gpost) in ref_incs:
                    if c + (eqpre - BIG) - comm < D(im) * gpost:
                        pred_rej = t
                        break
                key = (im, L)
                valid_until = min(x for x in (rej, forced, n) if x is not None)
                if tb is not None and tb < valid_until and pred_tb != tb:
                    stats['shortcut_breach_mismatch'] += 1
                if (rej is not None) != (pred_rej is not None) or (rej is not None and rej != pred_rej):
                    if not (forced is not None and forced < (rej or n)):
                        stats['shortcut_reject_mismatch'] += 1
                if forced is not None and (tb is None or forced < tb):
                    stats['forced_before_breach'] += 1
                rb = rej is not None and (tb is None or rej < tb)
                stats['reject_before_breach'][key] = stats['reject_before_breach'].get(key, 0) + rb
                end = ib if ib is not None else len(obs)
                lev = max((g / eq for _, eq, g in obs[:end] if eq > 0), default=D(0))
                stats['max_lev_before_breach'][key] = max(stats['max_lev_before_breach'].get(key, D(0)), lev)
    print('streams', stats['streams'], 'runs', stats['runs'])
    print('identity violations before first capital-dependent event:', stats['identity_violations'])
    print('shortcut breach-time mismatches (breach before any rejection/forced exit):', stats['shortcut_breach_mismatch'])
    print('shortcut first-rejection mismatches:', stats['shortcut_reject_mismatch'])
    print('forced exits before breach:', stats['forced_before_breach'])
    print('runs with a rejection before the breach, by (IM, L):')
    for k in sorted(stats['reject_before_breach'], key=lambda k: (-float(k[0]), k[1])):
        print('   IM', k[0], 'L', k[1], 'reject_before_breach', stats['reject_before_breach'][k],
              'max G/E before breach %.1f' % float(stats['max_lev_before_breach'][k]),
              'bound 0.9/(IM+5bp) = %.2f' % (0.9 / (float(k[0]) + 0.0005)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 150)
